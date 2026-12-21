"""Let the AI follow names in verified game files while the runtime is unavailable."""
from collections import defaultdict
from functools import lru_cache
import json
import re
import struct
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import build_opener

from game_adaptation_chat import ModelReplyError, ModelServiceError, chat_key, request_message
from game_adaptation_metadata import GameDeclarations
from game_entry_search import JSON_FENCE
from game_update_check import _NoRedirect, api_endpoint, api_model


GOALS = {
    'scene': 'Active world and game objects',
    'camera': 'Main and split-screen cameras',
    'player': 'First and second monarchs',
    'map': 'Island and navigation data',
}
# Verify known HUD declarations first so the model can spend its requests on missing evidence.
KNOWN_HUD_FIELDS = (
    ('scene', 'Managers', ('game', 'kingdom'), ''),
    ('camera', 'Game', ('_mainCamera', '_secondCamera'), 'camera'),
    ('player', 'Kingdom', ('playerOne', 'playerTwo'), 'player'),
)
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_.`+]{0,95}\Z')
INSTRUCTIONS = """Investigate the Crownwatch HUD on a new Kingdom Two Crowns build using only names
declared in the installed game files. The starting lookups are already done. Reply with one JSON
object with both keys:
{"sources":[{"role":"camera","type":"exact type name","member":"exact declared member"}],
 "queries":[{"type":"type or partial name","contains":"optional member substring"}]}
Submit useful declarations as soon as they appear in the starting or recent lookups. Previously
accepted declarations are carried forward. Use queries to follow up on unresolved goals.
You can request up to four lookups. Exact type names return fields and zero-argument getters,
and partial names suggest type names to look up. Use an empty queries list when further searches
would not provide useful evidence. For the island/navigation goal, evidence should identify the
current island or a collection of world locations. If you find no such declaration, finish with
the evidence already collected instead of repeatedly trying names for generic world bounds.
The software verifies every result. A declaration does not prove a live connection.
Do not supply addresses, offsets, code, commands or changes to the game."""


def _name(value):
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def _observed(result):
    if owner := result.get('type'):
        return {(owner, name) for label in ('fields', 'getters') for name in result[label]}
    return {(name, None) for name in result.get('types', ())}


def investigate_hud(directory, digest, comparison, api, budget, receipt, *, before_request, check_cancelled, opener=None):
    """Look up only named declarations. No code access or rule-selection capability."""
    receipt.update(state='unavailable', checked=0, queries=[], sources=[], rejected=0, unreadable=0)
    try:
        catalog = GameDeclarations.load(directory, digest)
        types = defaultdict(list)
        for index, name, namespace in catalog.type_names():
            short = name.decode('utf-8')
            full = f'{namespace.decode("utf-8")}.{short}' if namespace else short
            if _name(full):
                types[full].append(index)
    except (OSError, ValueError, struct.error):
        return

    @lru_cache(maxsize=32)
    def members(name):
        index, = types[name]
        fields = tuple(value for value, _ in catalog.members(index, fields=True) if _name(value))
        getters = tuple(value for value, count in catalog.members(index, fields=False)
                        if count == 0 and value.startswith('get_') and _name(value))
        return fields, getters

    def lookup(name, term):
        exact = [value for value in types if name.casefold() in (value.casefold(), value.rsplit('.', 1)[-1].casefold())]
        if len(exact) != 1 or len(types[exact[0]]) != 1:
            similar = exact or [value for value in types if name.casefold() in value.casefold()]
            return {'query': name, 'types': similar[:8], 'found': len(similar)}
        owner = exact[0]
        candidates = {'query': name, 'type': owner, 'contains': term}
        for label, values in zip(('fields', 'getters'), members(owner)):
            matches = [value for value in values if term.casefold() in value.casefold()]
            candidates[label] = matches[:18]
            candidates[label + '_count'] = len(matches)
        return candidates

    seen = set()
    answered = set()
    available = set()
    note = ''

    def collect(name, term):
        identity = name.casefold(), term.casefold()
        if identity in seen:
            return None
        seen.add(identity)
        receipt['checked'] += 1
        try:
            result = lookup(name, term)
        except (ValueError, struct.error):
            receipt['unreadable'] += 1
            return {'query': name, 'contains': term, 'unreadable': True}
        if owner := result.get('type'):
            answered.add(owner)
        return result

    starting = []
    for role, owner, fields, term in KNOWN_HUD_FIELDS:
        result = collect(owner, term)
        starting.append(result)
        available.update(_observed(result))
        if result.get('type') == owner:
            receipt['sources'].extend({'role': role, 'type': owner, 'member': member}
                                      for member in fields if member in members(owner)[0])
    receipt['starting'] = starting
    endpoint = api_endpoint(api['endpoint'])
    key, model = chat_key(api['key']), api_model(api['model'])
    transport = opener or build_opener(_NoRedirect())
    options = {}
    if urlsplit(endpoint).hostname == 'api.deepseek.com':
        options = {'thinking': {'type': 'disabled'}, 'response_format': {'type': 'json_object'}}
    retry_used = False
    while True:
        check_cancelled()
        now = monotonic()
        if limit := budget.claim(now):
            receipt['state'] = limit
            return
        before_request()
        covered = {row['role'] for row in receipt['sources']}
        packet = {'remaining_goals': {role: description for role, description in GOALS.items() if role not in covered},
                  'build_comparison': comparison, 'accepted_sources': receipt['sources'],
                  'starting_lookups': starting, 'previous_lookups': receipt['queries'], 'note': note}
        try:
            message = request_message(transport, min(now + 45, budget.deadline), endpoint, key,
                {**options, 'model': model, 'max_tokens': 1600, 'messages': [
                    {'role': 'system', 'content': INSTRUCTIONS},
                    {'role': 'user', 'content': json.dumps(packet, ensure_ascii=True)},
                ]})
            content = message.get('content')
            command = None
            if isinstance(content, str) and len(content) <= 8192:
                fenced = JSON_FENCE.fullmatch(content)
                try:
                    command = json.loads(fenced[1] if fenced else content)
                except (ValueError, RecursionError):
                    pass
            check_cancelled()
            useful = False
            if (isinstance(command, dict) and set(command) == {'queries', 'sources'}
                    and isinstance(command['queries'], list) and isinstance(command['sources'], list)):
                for row in command['sources'][:16]:
                    if not isinstance(row, dict) or set(row) != {'role', 'type', 'member'}:
                        receipt['rejected'] += 1
                        continue
                    role, owner, member = row['role'], row['type'], row['member']
                    if (not isinstance(role, str) or role not in GOALS or not _name(owner) or owner not in answered
                            or not _name(member) or not any(member in values for values in members(owner))):
                        receipt['rejected'] += 1
                    elif row not in receipt['sources'] and sum(
                            value['role'] == role for value in receipt['sources']) < 4:
                        receipt['sources'].append(row)
                        useful = True
                if not command['queries'] or {row['role'] for row in receipt['sources']} == GOALS.keys():
                    if receipt['sources'] or not command['sources']:
                        receipt['state'] = 'declarations_found' if receipt['sources'] else 'no_declarations'
                        return
                for query in command['queries'][:4]:
                    if not isinstance(query, dict) or not query.keys() <= {'type', 'contains'}:
                        continue
                    name, term = query.get('type'), query.get('contains', '')
                    if not _name(name) or (term != '' and not _name(term)):
                        continue
                    result = collect(name, term)
                    if result is None:
                        continue
                    receipt['queries'].append(result)
                    del receipt['queries'][:-5]
                    facts = _observed(result)
                    useful = useful or bool(facts - available)
                    available.update(facts)
        except InterruptedError:
            raise
        except ModelServiceError as error:
            if error.retryable and not retry_used:
                retry_used = True
                note = 'Continue the last unfinished check.'
                continue
            receipt['state'] = 'service_error'
            return
        except ModelReplyError:
            receipt['state'] = 'unreadable_reply'
            return
        except (OSError, ValueError, struct.error):
            receipt['state'] = 'lookup_failed'
            return
        if useful:
            note = ''
        elif note:
            receipt['state'] = 'no_progress'
            return
        else:
            note = 'The last reply added no verified evidence. Query a different type or member filter.'
