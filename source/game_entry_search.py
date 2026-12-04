"""Let an API model choose successive read-only game-entry checks."""
import json
import re
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import build_opener

from game_adaptation_chat import chat_key, request_message
from game_entry_evidence import MAX_MATCHES
from game_update_check import _NoRedirect, api_endpoint, api_model


MAX_ROUNDS = 10
JSON_FENCE = re.compile(r'\s*```(?:json)?\s*(.*?)\s*```\s*', re.I | re.S)
SYSTEM = '''Find the entry for this one Crownwatch feature in a local offline game update.
Call the local read-only checks, look at each result, then decide the next action.
Reply with exactly one JSON object per round. Available actions and exact parameters:
{"action":"context"} reads the reviewed game entry, its behaviour, and local evidence.
{"action":"search","mode":"exact"} finds identical function bodies in the current image.
{"action":"search","mode":"relocations"} compares instruction shapes while accounting for relocations.
{"action":"compare","candidate":"c1"} reads the evidence for one returned candidate.
{"action":"submit","candidate":"c1"} proposes a previously compared candidate for local validation.
{"action":"stop"} ends the search without making a proposal.
Start with context. If the initial local check found no exact match, use relocations next.
Use the compare result to determine whether to propose. Treat unresolved ambiguity as failure.
Use only candidate identifiers returned by a local search. Local software handles validation independently.'''


class SearchReplyError(ValueError):
    pass


class EntryInvestigation:
    def __init__(self, evidence, local_state):
        self.evidence = evidence
        self.local_state = local_state
        self.candidates = {}
        self.compared = set()
        self.steps = []
        self.proposal = None
        self.finished = False
        self.requests = 0
        self.context_loaded = False

    def dispatch(self, command):
        if not isinstance(command, dict) or not isinstance(command.get('action'), str):
            raise SearchReplyError('AI 返回的查找操作无法识别')
        action = command['action']
        fields = {'context': {'action'}, 'search': {'action', 'mode'}, 'compare': {'action', 'candidate'},
                  'submit': {'action', 'candidate'}, 'stop': {'action'}}
        if action not in fields or command.keys() != fields[action]:
            raise SearchReplyError('AI 请求了不可用的查找操作')
        if not self.context_loaded and action not in ('context', 'stop'):
            return self.record(action, {'error': 'Read context before searching.'})

        if action == 'context':
            result = self.evidence.context(self.local_state)
            self.context_loaded = True
        elif action == 'search':
            strategy = command['mode']
            if strategy not in ('exact', 'relocations'):
                raise SearchReplyError('AI 选择的查找方式不可用')
            hits = self.evidence.locations(self.evidence.symbol, strategy)
            candidates = []
            for match in hits[:MAX_MATCHES]:
                id_ = next((key for key, old in self.candidates.items() if old[0] == match[0]), None)
                if id_ is None:
                    id_ = f'c{len(self.candidates) + 1}'
                    self.candidates[id_] = match
                candidates.append({'id': id_, 'exact_code': match[1]})
            result = {'mode': strategy, 'candidates': candidates, 'more_matches': len(hits) > MAX_MATCHES}
        elif action in ('compare', 'submit'):
            id_ = command['candidate']
            if not isinstance(id_, str) or id_ not in self.candidates:
                return self.record(action, {'error': 'Use a candidate returned by the local search.'})
            if action == 'compare':
                result = self.evidence.facts(*self.candidates[id_])
                self.compared.add(id_)
            elif id_ in self.compared:
                self.proposal = self.candidates[id_][0]
                self.finished = True
                result = {'submitted': id_}
            else:
                return self.record(action, {'error': 'Compare this candidate before submitting it.'})
        else:
            self.finished = True
            result = {'submitted': None}
        return self.record(action, result)

    def record(self, action, result):
        self.steps.append({'action': action, 'facts': result})
        return result


def run_entry_search(investigation, api, *, opener=None, progress=None):
    endpoint, model = api_endpoint(api['endpoint']), api_model(api['model'])
    key = chat_key(api['key'])
    deepseek = urlsplit(endpoint).hostname == 'api.deepseek.com'
    transport = opener or build_opener(_NoRedirect())
    deadline = monotonic() + 54
    messages = [{'role': 'system', 'content': SYSTEM},
                {'role': 'user', 'content': json.dumps({'entry': investigation.evidence.symbol,
                    'initial_local_check': investigation.local_state}, ensure_ascii=False)}]
    payload = {'model': model, 'max_tokens': 500, 'messages': messages}
    if deepseek:
        payload.update(thinking={'type': 'disabled'}, response_format={'type': 'json_object'})
    for _ in range(MAX_ROUNDS):
        investigation.requests += 1
        message = request_message(transport, min(deadline, monotonic() + 18), endpoint, key, payload)
        try:
            raw = message['content']
            if not isinstance(raw, str) or len(raw) > 2000:
                raise ValueError
            match = JSON_FENCE.fullmatch(raw)
            command = json.loads(match[1] if match else raw)
        except (KeyError, ValueError, RecursionError):
            raise SearchReplyError('AI 没有返回可用的查找操作') from None
        result = investigation.dispatch(command)
        if investigation.finished:
            return investigation.proposal
        if progress and 'error' not in result:
            progress(command['action'], len(investigation.steps))
        messages.append({'role': 'assistant', 'content': raw})
        messages.append({'role': 'user', 'content': 'Local check result: ' + json.dumps(result, ensure_ascii=False)})
    return None
