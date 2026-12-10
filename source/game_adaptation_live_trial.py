"""Isolated live AI trials on the installed game's public metadata exports."""
from pathlib import Path

from game_adaptation import AdaptationHistory, check_installation, run_attempt, verified_rule
from game_fingerprint import FingerprintCollector
from game_update_check import _request_review


LIVE_CASES = {'complete': '三项都能找回', 'missing': '两项故意找不到'}
SEED = '实测起始规则'
TARGETS = {
    'image_info': ('il2cpp_assembly_get_image', 'Return the metadata image belonging to a loaded assembly.'),
    'type_lookup': ('il2cpp_class_from_name', 'Find a class by its namespace and type name in an image.'),
    'field_lookup': ('il2cpp_class_get_field_from_name', 'Find metadata for a named field within a class.'),
}
DECOYS = ('il2cpp_domain_get', 'il2cpp_class_get_method_from_name', 'il2cpp_field_get_offset')
PURPOSES = dict(zip((entry[0] for entry in TARGETS.values()), ('程序集映像', '查找类', '查找字段')))


def live_history(data):
    # Never use the player's current rule selection as the write target.
    return AdaptationHistory(Path(data) / 'compatibility-trials')


def lookup_exports(catalog, api, opener=None):
    """Ask for candidate names by purpose; send no addresses or file data."""
    ids = {f'C{index}': name for index, name in enumerate(catalog, 1)}
    evidence = {'targets': [{'id': task, 'purpose': role} for task, (_, role) in TARGETS.items()],
                'catalog': [{'id': label, 'public_export': name} for label, name in ids.items()]}
    answer = _request_review(api['key'],
        'Match the requested Unity IL2CPP public metadata operations to candidates in the catalog. '
        'Use only the catalog IDs. If the exact operation is missing use null, never choose a near match. '
        'Return a JSON object containing one selection per target, for example '
        '{"selections":[{"target":"target_id","candidate":"C1"},{"target":"another_id","candidate":null}]}.',
        evidence, opener, endpoint=api['endpoint'], model=api['model'])
    rows = answer.get('selections') if isinstance(answer, dict) else None
    if not isinstance(rows, list) or len(rows) > len(TARGETS):
        raise ValueError('AI 返回的接口列表有误。')
    choices = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'target', 'candidate'}:
            raise ValueError('AI 返回的接口列表有误。')
        target, label = row['target'], row['candidate']
        if (not isinstance(target, str) or target not in TARGETS or target in choices
                or label is not None and (not isinstance(label, str) or label not in ids)):
            raise ValueError('AI 返回了实测范围外的接口。')
        choices[target] = ids.get(label)
    return {target: choices.get(target) for target in TARGETS}


def run_live_trial(data, directory, case, *, approval_directory, source_build, provider, api, opener=None):
    if case not in LIVE_CASES:
        raise ValueError('请选择要实测的情况。')
    history = live_history(data)
    collector = FingerprintCollector(history.directory / 'checks', approval_directory=approval_directory)
    fingerprint, scan = check_installation(directory, collector, observations=True)
    local_rule = verified_rule(fingerprint)
    exports = scan.get('export_observations') or {}
    if (not local_rule or scan['status'] not in ('verified', 'compatible')
            or any(type(exports.get(symbol)) is not int or exports[symbol] <= 0 for symbol in PURPOSES)):
        raise ValueError('实测需要一个已经适配的游戏版本。请先检查当前安装的游戏。')

    if not history.selection_for(fingerprint):
        seed = history.begin(None, source_build=source_build, provider=SEED)
        history.complete(seed, 'matched', report=fingerprint, check=scan)
        history.choose(seed, 'result', fingerprint)
    previous = history.saved_rule()
    selected = history.selected()
    # The first matcher deliberately has holes in this trial only. The
    # independent matcher still reads the actual installation after the reply.
    missing = set(list(PURPOSES)[1:]) if case == 'missing' else set()
    catalog = [symbol for symbol in sorted((*PURPOSES, *DECOYS))
               if type(exports.get(symbol)) is int and exports[symbol] > 0 and symbol not in missing]
    initial = {**scan, 'status': 'unverified', 'exercise_case': case,
               'entries': [{'symbol': symbol, 'state': 'body_changed_or_missing', 'observed_rva': None}
                           for symbol in PURPOSES],
               'export_observations': {symbol: None for symbol in PURPOSES}, 'exports': []}
    masked = {**fingerprint, 'compatibility': {**fingerprint['compatibility'], 'verified': False}}

    def probe(*, observations=False):
        if not observations:
            return masked, initial
        current, check = check_installation(directory, collector, observations=True)
        return current, {**check, 'exercise_case': case}

    def request(_check):
        choices = lookup_exports(catalog, api, opener)
        resolved = {}
        for task, (expected, _) in TARGETS.items():
            picked = choices[task]
            # Both the export identity and the independent location must agree.
            resolved[expected] = exports[expected] if picked == expected else None if picked is None else 0
        return resolved

    record = run_attempt(history, probe, active=previous, source_build=source_build, provider=provider,
                         request=request, model=api['model'])
    current_selection = history.selected()
    return record, bool(current_selection != selected and (current_selection or {}).get('id') == record['id'])
