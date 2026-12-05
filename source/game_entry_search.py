"""Run bounded local checks and give the model the evidence from each step."""
import json
import re
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import build_opener

from game_adaptation_chat import ModelReplyError, ModelServiceError, chat_key, request_message
from game_adaptation_harness import EXTENDED_OUTPUT_LIMIT, OutputExhausted, ResponsesSession, responses_url
from game_entry_evidence import MAX_MATCHES
from game_update_check import _NoRedirect, api_endpoint, api_model


MAX_ROUNDS = 16
SEARCH_SECONDS = 120
QUICK_CALL_SECONDS = 18
DEEP_ROUNDS = 24
DEEP_SECONDS = 480
DEEP_CALL_SECONDS = 60
JSON_FENCE = re.compile(r'\s*```(?:json)?\s*(.*?)\s*```\s*', re.I | re.S)
SYSTEM = '''Help identify one known Crownwatch entry in a local compatibility check.
The software has run local searches. The input includes their results, candidate IDs,
completed comparisons and the next unfinished check. Continue from those results.
Reply with exactly one JSON object. Use only the actions and parameters below:
{"action":"compare","candidate":"c1"} requests more evidence for a listed candidate.
{"action":"submit","candidate":"c1"} submits a compared, unique relocation match for local validation.
{"action":"context"} requests the original reviewed reference.
{"action":"search","mode":"exact"} reads the exact search result.
{"action":"search","mode":"relocations"} reads the relocation search result.
{"action":"search","mode":"references"} reads reference-layout leads if available.
{"action":"dependencies"} checks registered names and public exports.
{"action":"diagnostic","part":"build"} or {"action":"diagnostic","part":"coverage"} performs a listed rule check.
{"action":"stop"} reports that you have no further proposal.
Work through unfinished checks before stopping. Reference-layout leads are for review only.
Use listed candidate IDs and let the software verify any proposal independently.'''
FIELDS = {'context': {'action'}, 'search': {'action', 'mode'}, 'compare': {'action', 'candidate'},
          'submit': {'action', 'candidate'}, 'stop': {'action'}, 'dependencies': {'action'},
          'diagnostic': {'action', 'part'}}
CHECK_ACTIONS = {'search', 'compare', 'dependencies', 'diagnostic', 'validation'}


@dataclass
class SearchBudget:
    remaining: int
    deadline: float
    interrupted: bool = False

    def claim(self, now):
        if self.interrupted:
            return 'batch_service_error'
        if now >= self.deadline:
            return 'time_limit'
        if not self.remaining:
            return 'request_limit'
        self.remaining -= 1
        return None


class SearchReplyError(ValueError):
    pass


class EntryInvestigation:
    def __init__(self, evidence, local_state, *, dependency_reader=None, rule_checks=None, verifier=None, has_recipe=True):
        self.evidence = evidence
        self.local_state = local_state
        self.dependency_reader, self.verifier = dependency_reader, verifier
        self.has_recipe = has_recipe
        self.rule_checks = rule_checks or {}
        self.diagnostics = {}
        self.dependencies = None
        self.validation = {}
        self.compactions = 0
        self.protocol = 'chat'
        self.deep = False
        self.context = None
        self.searches = {}
        self.candidates = {}
        self.compared = {}
        self.steps = []
        self.proposal = None
        self.end = None
        self.model_end = None
        self.model_error = None
        self.requests = 0

    def record(self, action, result):
        self.steps.append({'action': action, 'facts': result})
        return result

    def search(self, mode, cancelled=None):
        if mode in self.searches:
            return self.searches[mode]
        if not self.has_recipe:
            hits, limited = None, False
        elif mode == 'references':
            hits, limited = self.evidence.reference_candidates(cancelled)
        else:
            hits, limited = self.evidence.locations(self.evidence.symbol, mode), False
        rows = []
        for address, exact in (hits or ())[:MAX_MATCHES]:
            candidate = next((key for key, item in self.candidates.items() if item[0] == address), None)
            if candidate is None:
                candidate = f'c{len(self.candidates) + 1}'
                self.candidates[candidate] = (address, exact, mode == 'references')
            rows.append({'id': candidate, 'exact_code': exact, 'review_only': mode == 'references'})
        result = {'mode': mode, 'candidates': rows, 'available': hits is not None,
                  'limited': limited, 'more_matches': len(hits or ()) > MAX_MATCHES}
        self.searches[mode] = result
        return self.record('search', result)

    def dispatch(self, command, cancelled=None):
        if not isinstance(command, dict) or not isinstance(command.get('action'), str):
            raise SearchReplyError('AI 返回的查找操作无法识别')
        action = command['action']
        if action not in FIELDS or command.keys() != FIELDS[action]:
            raise SearchReplyError('AI 请求了不可用的查找操作')
        if self.context is None and action != 'context':
            return {'error': 'Read context before searching.'}
        if action == 'context':
            if self.context is None:
                self.context = self.evidence.context(self.local_state)
                self.record(action, self.context)
            return self.context
        if action == 'search':
            mode = command['mode']
            if mode not in ('exact', 'relocations', 'references'):
                raise SearchReplyError('AI 选择的查找方式不可用')
            return self.search(mode, cancelled)
        if action == 'dependencies':
            if self.dependency_reader is None:
                return {'error': 'This session has no registered dependency check.'}
            if self.dependencies is None:
                self.dependencies = self.record('dependencies', self.dependency_reader())
            return self.dependencies
        if action == 'diagnostic':
            part = command['part']
            if not isinstance(part, str) or part not in self.rule_checks:
                return {'error': 'Use one of the listed rule checks.'}
            if part not in self.diagnostics:
                self.diagnostics[part] = self.record(action, {'part': part, **self.rule_checks[part]()})
            return self.diagnostics[part]
        if action == 'stop':
            return self.record(action, {'requested': True})

        candidate = command['candidate']
        if not isinstance(candidate, str) or candidate not in self.candidates:
            return {'error': 'Use a candidate returned by the local search.'}
        if action == 'compare':
            return self.compare(candidate)
        if candidate not in self.compared or self.unique_match() != candidate:
            return {'error': 'Submitting requires a comparison and one unambiguous relocation match.'}
        if self.verifier:
            if self.dependency_reader and self.dependencies is None:
                return {'error': 'Check the registered dependencies before submitting a candidate.'}
            if self.rule_checks.keys() - self.diagnostics.keys():
                return {'error': 'Finish the listed rule checks before submitting a candidate.'}
            if candidate not in self.validation:
                verdict = self.verifier(self.candidates[candidate][0])
                self.validation[candidate] = self.record('validation', {'id': candidate, 'verdict': verdict})
            result = self.validation[candidate]
            if result['verdict'] != 'verified':
                return result
        self.proposal = self.candidates[candidate][0]
        self.end = 'model_proposal'
        self.model_end = 'submitted'
        return self.record('submit', {'submitted': candidate})

    def compare(self, candidate):
        if candidate not in self.compared:
            address, exact, review_only = self.candidates[candidate]
            facts = self.evidence.reference_facts(address) if review_only else self.evidence.facts(address, exact)
            self.compared[candidate] = self.record('compare', {'id': candidate, **facts})
        return self.compared[candidate]

    def unique_match(self):
        result = self.searches.get('relocations') or {}
        hits = result.get('candidates', ())
        return hits[0]['id'] if len(hits) == 1 and not result.get('more_matches') else None

    def remaining_candidate(self):
        return next((candidate for candidate in self.candidates if candidate not in self.compared), None)

    def next_check(self):
        if any(row['verdict'] == 'files_changed' for row in self.validation.values()):
            return None
        if self.dependency_reader and self.dependencies is None:
            return {'action': 'dependencies'}
        for part in self.rule_checks:
            if part not in self.diagnostics:
                return {'action': 'diagnostic', 'part': part}
        candidate = self.remaining_candidate()
        if candidate:
            return {'action': 'compare', 'candidate': candidate}
        candidate = self.unique_match()
        if candidate and candidate not in self.validation and self.verifier:
            return {'action': 'submit', 'candidate': candidate}
        if self.has_recipe and 'references' not in self.searches:
            return {'action': 'search', 'mode': 'references'}
        return None

    def packet(self, note):
        context = {field: value for field, value in self.context.items() if field not in ('entry', 'initial_local_check')}
        return {'entry': self.evidence.symbol, 'initial_local_check': self.local_state,
                'reference': context, 'searches': list(self.searches.values()), 'comparisons': list(self.compared.values()),
                'next': self.next_check(), 'note': note, 'dependencies': self.dependencies,
                'available_rule_checks': list(self.rule_checks), 'rule_checks': self.diagnostics,
                'verification': list(self.validation.values())}

    def summary(self):
        value = {'routes': [{'mode': mode, 'available': result['available'], 'hits': len(result['candidates']),
                             'limited': result['limited'] or result['more_matches']}
                            for mode, result in self.searches.items()],
                 'checked_candidates': len(self.compared), 'end': self.end, 'model_end': self.model_end,
                 'checked_steps': sum(row['action'] in CHECK_ACTIONS for row in self.steps),
                 'deep': self.deep, 'protocol': self.protocol, 'dependencies': self.dependencies,
                 'rule_checks': self.diagnostics, 'verification': list(self.validation.values()),
                 'context_restarts': self.compactions}
        if self.model_error:
            value['model_error'] = self.model_error
        return value


def _command(message):
    try:
        raw = message['content']
        if not isinstance(raw, str) or len(raw) > 2000:
            raise ValueError
        fenced = JSON_FENCE.fullmatch(raw)
        return json.loads(fenced[1] if fenced else raw)
    except (KeyError, ValueError, RecursionError):
        raise SearchReplyError('AI 没有返回可用的查找操作') from None


def run_entry_search(work, api, *, opener=None, progress=None, cancelled=None, deep=False, budget=None, local_only=False):
    """Use the same completion criteria in both modes, with different model budgets."""
    def check_cancelled():
        if cancelled and cancelled():
            raise InterruptedError

    def update(stage):
        check_cancelled()
        if progress:
            progress(stage, work.requests if stage == 'model' else len(work.steps))

    def do(command):
        check_cancelled()
        action = command['action']
        stage = command.get('mode') if action == 'search' else 'validate' if action == 'submit' else action
        if action == 'diagnostic':
            part = command.get('part')
            stage = f'check_{part}' if part in ('build', 'coverage') else None
        if isinstance(stage, str):
            update(stage)
        return work.dispatch(command, cancelled)

    work.deep = deep
    do({'action': 'context'})
    if work.has_recipe:
        for mode in ('exact', 'relocations'):
            do({'action': 'search', 'mode': mode})
        if not deep and work.unique_match() is None:
            do({'action': 'search', 'mode': 'references'})
    if local_only:
        work.protocol = 'local'
        while (pending := work.next_check()) is not None:
            do(pending)
            if work.proposal is not None:
                work.end = 'local_proposal'
                return work.proposal
        work.end = 'waiting_evidence'
        return None
    use_model = deep or not work.has_recipe or bool(work.candidates)
    if not use_model:
        work.model_end = 'no_candidates'
    endpoint, model, key = api_endpoint(api['endpoint']), api_model(api['model']), chat_key(api['key'])
    transport = opener or build_opener(_NoRedirect())
    native_endpoint = responses_url(endpoint, model) if deep else None
    native = ResponsesSession(transport, native_endpoint, key, model) if native_endpoint else None
    work.protocol = 'responses' if native else 'chat'
    deadline = monotonic() + (DEEP_SECONDS if deep else SEARCH_SECONDS)
    rounds = (DEEP_ROUNDS if deep else MAX_ROUNDS) if use_model else 0
    call_limit = DEEP_CALL_SECONDS if deep else QUICK_CALL_SECONDS
    note = ''
    retry_used = False
    chat_options = {'model': model, 'max_tokens': 1600 if deep else 400}
    if urlsplit(endpoint).hostname == 'api.deepseek.com':
        chat_options.update(thinking={'type': 'disabled'}, response_format={'type': 'json_object'})

    for _ in range(rounds):
        if work.next_check() is None:
            break
        now = monotonic()
        if now >= deadline:
            work.model_end = 'time_limit'
            break
        check_cancelled()
        if budget and (limit := budget.claim(now)):
            work.model_end = limit
            break
        work.requests += 1
        update('model')
        before = len(work.steps)
        try:
            request_deadline = min(deadline, now + call_limit, budget.deadline if budget else deadline)
            if native:
                calls = native.turn(request_deadline, work.packet(note), note)
                work.compactions = native.compactions
            else:
                payload = {**chat_options,
                           'messages': [{'role': 'system', 'content': SYSTEM},
                                        {'role': 'user', 'content': json.dumps(work.packet(note), ensure_ascii=False)}]}
                message = request_message(transport, request_deadline, endpoint, key, payload)
                calls = [(None, _command(message))]
        except OutputExhausted:
            if native and native.output_tokens < EXTENDED_OUTPUT_LIMIT:
                native.output_tokens = EXTENDED_OUTPUT_LIMIT
                work.record('retry', {'reason': 'extended reasoning output allowance'})
                note = 'Continue the next unfinished check with the longer output allowance.'
                continue
            calls = []
        except (ModelReplyError, SearchReplyError):
            calls = []
        except ModelServiceError as error:
            check_cancelled()
            if native and native.calls == 1 and error.status in (400, 404, 405, 501):
                native = None
                work.protocol = 'chat_fallback'
                work.record('retry', {'reason': 'Responses protocol unavailable'})
                continue
            if error.retryable and not retry_used:
                retry_used = True
                work.record('retry', {'reason': 'temporary service failure'})
                continue
            work.model_end = 'service_error'
            work.model_error = str(error)
            if budget and error.status in (401, 403, 429):
                budget.interrupted = True
            break

        for call_id, command in calls:
            check_cancelled()
            try:
                action = command.get('action') if isinstance(command, dict) else None
                result = do(command) if isinstance(action, str) and action in FIELDS else {'error': 'Unavailable tool action.'}
            except SearchReplyError:
                result = {'error': 'Use the registered tool and its documented parameters.'}
            if native:
                native.answer(call_id, result)
            if work.proposal is not None:
                return work.proposal
        useful_steps = work.steps[before:]
        if not any(row['action'] in CHECK_ACTIONS for row in useful_steps):
            pending = work.next_check()
            if pending:
                update('continue')
                facts = do(pending)
                if work.proposal is not None:
                    work.end = 'local_proposal'
                    return work.proposal
                note = 'The program completed another check. ' + json.dumps(
                    {'completed': pending, 'facts': facts, 'next': work.next_check()}, ensure_ascii=False)
        else:
            note = ''
    else:
        if use_model and work.next_check() is not None:
            work.model_end = 'request_limit'

    # A network or model limit only ends remote requests. Finish all remaining
    # deterministic checks before reporting whether evidence is still missing.
    while (pending := work.next_check()) is not None:
        do(pending)
        if work.proposal is not None:
            work.end = 'local_proposal'
            return work.proposal
    work.end = 'waiting_evidence'
    return None
