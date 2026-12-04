"""Back up the selected rule, investigate one feature, and verify the result locally."""
from pathlib import Path

from pefile import PEFormatError

from game_adaptation import check_installation, verified_rule
from game_entry_evidence import CAMP_ENTRY, ENTRY_LABELS, GameEntryEvidence, file_sha256, game_files
from game_entry_search import EntryInvestigation, run_entry_search


def discover_entry(history, directory, collector, *, entry, active, source_build, provider, api,
                   progress=None, opener=None):
    if entry not in ENTRY_LABELS:
        raise ValueError('请选择要查找的功能入口')
    ticket = history.begin(active, source_build=source_build, provider=provider, model=api['model'])
    log = {'entry': entry, 'steps': []}

    def finish(status, **details):
        return history.complete(ticket, status, investigation=log, **details)

    if not directory:
        from compatibility_checks import resolve_game_installation
        directory, _, _ = resolve_game_installation(None, None)
    if not directory:
        return finish('check_failed', error='请选择含 KingdomTwoCrowns.exe 的游戏目录')
    directory = Path(directory).resolve()
    try:
        if progress:
            progress('backup', 0)
        fingerprint, check = check_installation(directory, collector, observations=True)
        if check['status'] in ('incomplete', 'changed_during_check'):
            return finish('check_failed', check=check, error='游戏文件正在变化或不完整。之前的规则已保留。')
        before = game_files(fingerprint)
        local_state = next((row['state'] for row in check.get('entries', ()) if row['symbol'] == entry), 'unavailable')
        with GameEntryEvidence(directory, entry) as evidence:
            investigation = EntryInvestigation(evidence, local_state)
            log['steps'] = investigation.steps
            log['initial_local_check'] = local_state
            try:
                proposal = run_entry_search(investigation, api, opener=opener, progress=progress)
            except ValueError as error:
                log.update(requests=investigation.requests, validation='api_failed')
                return finish('api_failed', check=check, error=str(error), ai_called=bool(investigation.requests))
            log['requests'] = investigation.requests
        if proposal is None:
            log['validation'] = 'no_candidate'
            return finish('candidate_rejected', check=check, candidate_status={entry: 'missing'},
                          error='这次没找到能送去校验的位置。之前的规则已保留。', ai_called=True)
        if progress:
            progress('validate', len(log['steps']))
        current, observed = check_installation(directory, collector, observations=True)
        if game_files(current) != before or observed['status'] in ('incomplete', 'changed_during_check'):
            return finish('check_failed', check=observed, error='检查时游戏文件发生变化。之前的规则已保留。', ai_called=True)
        with GameEntryEvidence(directory, entry) as fresh:
            matches = fresh.locations(entry, 'relocations')
            consistent = len(matches) == 1 and matches[0][0] == proposal
            proof = fresh.camp_proof(proposal) if consistent and entry == CAMP_ENTRY else None
        if not consistent or (entry == CAMP_ENTRY and proof is None):
            log['validation'] = 'rejected'
            return finish('candidate_rejected', check=observed, candidate_status={entry: 'rejected'},
                          error='软件没能确认候选的函数和调用关系。之前的规则已保留。', ai_called=True)
        if any(file_sha256(directory / name) != digest for name, digest in before.items()):
            return finish('check_failed', check=observed, error='检查时游戏文件发生变化。之前的规则已保留。', ai_called=True)
    except (OSError, UnicodeError, ValueError, KeyError, PEFormatError):
        return finish('check_failed', error='无法完成本机游戏文件检查。之前的规则已保留。', ai_called=bool(log['steps']))

    details = {'suggestions': [{'symbol': entry, 'rva': proposal, 'next_check': 'call_targets'}],
               'candidate_status': {entry: 'match'}, 'ai_called': True, 'check': observed}
    if proof is None or not verified_rule(current):
        log['validation'] = 'needs_feature_checks' if not proof else 'needs_base_rules'
        return finish('reviewed', **details, error='位置已找到。还需要核对功能使用的其他接口，之前的规则已保留。')
    log['validation'] = 'verified'
    record = finish('matched', **details, report=current, entry_rule=proof)
    if history.selected() == record.get('previous_selection'):
        history.choose(ticket, 'result', current)
    return record
