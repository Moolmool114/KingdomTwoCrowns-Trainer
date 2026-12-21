"""Back up the selected rule, investigate one feature, and verify the result locally."""
from contextlib import nullcontext
from pathlib import Path
import struct
from time import monotonic
from types import SimpleNamespace

from pefile import PEFormatError

from game_adaptation import _utc, check_installation, observed_entries, verified_rule
from game_base_recovery import compare_base, confirm_base, eligible, propose_base
from game_compatibility import CORE_GAME_FILES
from game_adaptation_metadata import build_evidence, coverage_evidence, dependency_evidence, metadata_names, workshop_declarations
from game_entry_evidence import ENTRY_LABELS, ENTRY_VALIDATORS, GameEntryEvidence, file_sha256, game_files
from game_entry_search import DEEP_ROUNDS, DEEP_SECONDS, MAX_ROUNDS, SEARCH_SECONDS, EntryInvestigation, SearchBudget, run_entry_search
from game_hud_investigation import investigate_hud
from game_interface_status import BASE, READY, entry_dependencies, interface_rows, inventory_by_key


VERIFICATION_NOTES = {
    'rejected': '独立检查未确认函数或调用关系，仍需该接口的新版验证资料。',
    'needs_feature_checks': '已经确认候选位置，仍需要这项功能的参数、字段和作用验证。',
    'needs_feature_and_base': '已找到候选位置。还缺这项功能的完整校验，也缺适用当前构建的基础规则。',
    'needs_base_rules': '候选通过了接口检查，仍需要适用于这个游戏构建的基础规则。',
    'missing_base_rules': '已核对游戏文件、公开接口和旧版入口。当前构建还缺经过验证的基础规则，HUD 和游戏功能仍无法连接。',
    'dependencies_only': '已核对可用的名称和公开接口，仍需要核对这项功能的完整规则。',
    'ambiguous': '找到多处相符的位置，仍需要能区分它们的接口证据。',
    'review_only': '找到结构相近的位置，仍需要新版对照才能确认接口。',
    'limit': '已达到现有规则的查找范围，仍需要新版对照才能继续。',
    'no_candidate': '已查完可用证据。需要新的接口对照资料才能继续。',
}


def discover_entry(history, directory, collector, *, entry, active, source_build, provider, api,
                   progress=None, opener=None, cancelled=None, deep=False, budget=None, snapshot=None, tested_names=None,
                   local_only=False):
    recipe = entry in ENTRY_LABELS
    names, exports = entry_dependencies(entry)
    if not recipe and (not (deep or entry == BASE) or not (names or exports)):
        raise ValueError('请选择要查找的功能入口')
    verify = ENTRY_VALIDATORS.get(entry)
    ticket = history.begin(active, source_build=source_build, provider=provider, model=api['model'])
    log = {'entry': entry, 'steps': []}

    def finish(status, **details):
        return history.complete(ticket, status, investigation=log, **details)

    def check_cancelled():
        if cancelled and cancelled():
            raise InterruptedError

    check = None
    try:
        check_cancelled()
        if progress:
            progress('backup', 0)
        if not directory:
            from compatibility_checks import resolve_game_installation
            directory, _, _ = resolve_game_installation(None, None)
        if not directory:
            return finish('check_failed', error='请选择含 KingdomTwoCrowns.exe 的游戏目录')
        directory = Path(directory).resolve()
        fingerprint, check = snapshot or check_installation(directory, collector, observations=True)
        if check['status'] in ('incomplete', 'changed_during_check'):
            return finish('check_failed', check=check, error='游戏文件正在变化或不完整。之前的规则已保留。')
        check_cancelled()
        before = game_files(fingerprint)
        if (entry == BASE and check['status'] == 'unverified'
                and isinstance(fingerprint.get('metadata', {}).get('format_version'), int)):
            rows = compare_base(directory, before)
            log['base_comparison'] = rows
            candidates = eligible(rows)
            nominee = candidates[0] if len(candidates) == 1 else None
            log['base_decision'] = 'local'
            if api.get('key') and not local_only and nominee is None:
                hud_evidence = log['hud_investigation'] = {}
                rounds, seconds = (DEEP_ROUNDS, DEEP_SECONDS) if deep else (MAX_ROUNDS, SEARCH_SECONDS)

                def before_request():
                    log['requests'] = log.get('requests', 0) + 1
                    if progress:
                        progress('model', log['requests'])

                investigate_hud(directory, before[CORE_GAME_FILES[-1]], rows, api,
                                budget or SearchBudget(rounds, monotonic() + seconds), hud_evidence,
                                before_request=before_request, check_cancelled=check_cancelled, opener=opener)
                log['base_decision'] = 'hud_research'
            elif api.get('key') and not local_only and not (budget and budget.claim(monotonic())):
                log['requests'] = 1
                if progress:
                    progress('model', 1)
                try:
                    nominee = propose_base(rows, api, opener, budget.deadline if budget else None)
                    if nominee is None:
                        log['base_decision'] = 'declined'
                    elif nominee not in rows:
                        log['base_decision'] = 'invalid'
                    else:
                        log['base_decision'] = 'nominated' if candidates == [nominee] else 'rejected'
                except (OSError, ValueError, RecursionError):
                    log['base_decision'] = 'api_failed'
                    nominee = None
            check_cancelled()
            if nominee is not None and candidates == [nominee]:
                current = confirm_base(directory, fingerprint, nominee)
                if current is None:
                    return finish('check_failed', check=check, error='游戏文件已变化，请重新检查。',
                                  ai_called=bool(log.get('requests')))
                inspection = {**check.get('inspection', {}), 'status': 'compatible', 'binding_family': nominee}
                observed = {**check, 'status': 'compatible', 'binding_family': nominee, 'inspection': inspection}
                log.update(validation='verified', search={'deep': deep, 'end': 'base_verified', 'checked_steps': len(rows)})
                check_cancelled()
                record = finish('matched', report=current, check=observed, ai_called=bool(log.get('requests')))
                history.choose_if_unchanged(record, current)
                return record
        if entry == BASE and check['status'] in ('verified', 'compatible') and verified_rule(fingerprint):
            log.update(requests=0, validation='verified',
                       search={'deep': deep, 'end': 'base_verified', 'checked_steps': 1})
            record = finish('matched', report=fingerprint, check=check)
            selected = history.saved_rule()
            if not (selected and selected.get('entry_rule') and history.selection_for(fingerprint)):
                history.choose_if_unchanged(record, fingerprint)
            return record

        local_state = next((row['state'] for row in check.get('entries', ()) if row['symbol'] == entry), 'unavailable')
        rule_checks = {}
        if entry == BASE or check['status'] == 'unverified':
            rule_checks['build'] = lambda: build_evidence(fingerprint, check)
        if entry == BASE:
            rule_checks['coverage'] = lambda: coverage_evidence(check)
        validation = {}

        def confirm_candidate(address):
            check_cancelled()
            current, observed = check_installation(directory, collector, observations=True)
            validation.update(report=current, check=observed, address=address, proof=None)
            if game_files(current) != before or observed['status'] in ('incomplete', 'changed_during_check'):
                return 'files_changed'
            with GameEntryEvidence(directory, entry) as fresh:
                matches = fresh.locations(entry, 'relocations')
                if len(matches) != 1 or matches[0][0] != address:
                    return 'rejected'
                proof = verify(fresh, address) if verify else None
            if any(file_sha256(directory / name) != digest for name, digest in before.items()):
                return 'files_changed'
            check_cancelled()
            validation['proof'] = proof
            if verify and proof is None:
                return 'rejected'
            base_ready = observed['status'] in ('compatible', 'verified') and verified_rule(current) is not None
            if not proof:
                return 'needs_feature_checks' if base_ready else 'needs_feature_and_base'
            if not base_ready:
                return 'needs_base_rules'
            return 'verified'

        row = inventory_by_key().get(entry)
        source = GameEntryEvidence(directory, entry) if recipe else nullcontext(
            SimpleNamespace(symbol=entry, context=lambda _: {
                'feature': row.title, 'scope': 'base_rules' if entry == BASE else 'dependencies_only'}))
        with source as evidence:
            def read_dependencies():
                facts = dependency_evidence(directory, names, exports, check, tested_names=tested_names)
                if row.group == '工坊入口' and entry.startswith('DebugTools.') and '/' in entry:
                    facts['declaration'] = workshop_declarations(directory, (entry,)).get(entry, 'unavailable')
                return facts

            investigation = EntryInvestigation(evidence, local_state, has_recipe=recipe,
                                               dependency_reader=read_dependencies,
                                               rule_checks=rule_checks, verifier=confirm_candidate if recipe else None)
            log['steps'] = investigation.steps
            log['initial_local_check'] = local_state
            try:
                proposal = run_entry_search(investigation, api, opener=opener, progress=progress, cancelled=cancelled,
                                            deep=deep, budget=budget, local_only=local_only or entry == BASE)
            except InterruptedError:
                investigation.model_end = investigation.end = 'cancelled'
                raise
            finally:
                log.update(requests=log.get('requests', 0) + investigation.requests, search=investigation.summary())
        check_cancelled()
        if proposal is None:
            if entry == BASE:
                pending = 'missing_base_rules'
            elif not recipe:
                pending = 'dependencies_only'
            elif investigation.searches.get('relocations', {}).get('candidates'):
                pending = 'ambiguous'
            elif investigation.searches.get('references', {}).get('candidates'):
                pending = 'review_only'
            elif any(row['limited'] or row['more_matches'] for row in investigation.searches.values()):
                pending = 'limit'
            else:
                pending = 'no_candidate'
            verdict = next((item['verdict'] for item in investigation.validation.values()), pending)
            observed = validation.get('check', check)
            log['validation'] = verdict
            if verdict == 'files_changed' or any(file_sha256(directory / name) != digest for name, digest in before.items()):
                return finish('check_failed', check=observed, error='检查时游戏文件发生变化。之前的规则已保留。',
                              ai_called=bool(log['requests']))
            found = verdict in ('needs_feature_checks', 'needs_feature_and_base', 'needs_base_rules')
            return finish('waiting_evidence', check=observed, candidate_status={entry: 'match' if found else 'missing'},
                          error=VERIFICATION_NOTES[verdict], ai_called=bool(log['requests']))
        current, observed, proof = validation['report'], validation['check'], validation['proof']
        check_cancelled()
    except InterruptedError:
        return finish('cancelled', check=check, error='已停止查找。之前的规则已保留。', ai_called=bool(log.get('requests')))
    except (OSError, UnicodeError, ValueError, KeyError, IndexError, struct.error, PEFormatError):
        return finish('check_failed', check=check, error='无法完成本机游戏文件检查。之前的规则已保留。', ai_called=bool(log.get('requests')))

    details = {'suggestions': [{'symbol': entry, 'rva': proposal, 'next_check': 'call_targets'}],
               'candidate_status': {entry: 'match'}, 'ai_called': bool(log['requests']), 'check': observed}
    log['validation'] = 'verified'
    record = finish('matched', **details, report=current, entry_rule=proof)
    if not cancelled or not cancelled():
        history.choose_if_unchanged(record, current)
    return record


def discover_batch(history, directory, collector, *, active, source_build, provider, api,
                   progress=None, opener=None, cancelled=None, deep=False, official_check=None):
    """Check registered sources once and run each unresolved, supported search."""
    started_at = _utc()
    offline = api is None
    if offline:
        api = {'model': ''}
    batch = {'searches': {}, 'sources': {}, 'items': {}}
    log = {'batch': batch, 'requests': 0, 'search': {'deep': deep, 'checked_steps': 0}}
    check = None

    def finish(status, error=None):
        # Each child backs up before it can choose a rule. Save this read-only
        # summary last so it stays at the top of the history.
        ticket = history.begin(active, source_build=source_build, provider=provider, model=api['model'], started_at=started_at)
        return history.complete(ticket, status, check=check, error=error,
                                investigation=log, ai_called=bool(log['requests']))

    def check_cancelled():
        if cancelled and cancelled():
            raise InterruptedError

    try:
        check_cancelled()
        if not directory:
            from compatibility_checks import resolve_game_installation
            directory, _, _ = resolve_game_installation(None, None)
        if not directory:
            return finish('check_failed', '请选择含 KingdomTwoCrowns.exe 的游戏目录')
        directory = Path(directory).resolve()
        fingerprint, check = check_installation(directory, collector, observations=True)
        if check['status'] in ('incomplete', 'changed_during_check'):
            return finish('check_failed', '游戏文件正在变化或不完整。之前的规则已保留。')
        inventory = {'inspection': {'status': check['status'], **(check.get('inspection') or {})},
                     'observations': observed_entries(check)}
        pending = []
        for entry, state, method in interface_rows(inventory, deep=True):
            # A family can explain a relocation without having verified the feature itself.
            if (state == 'observed' and entry.key in ENTRY_VALIDATORS
                    and inventory['observations'].get(entry.key) == 'moved_exact'
                    and not history.entry_rule_for(fingerprint, entry.key)):
                pending.append((entry, 'repair'))
            elif state not in READY and state != 'reserved':
                pending.append((entry, method))
        batch['items'] = dict.fromkeys((entry.key for entry, _ in pending), 'queued')
        batch['unconfirmed'] = len(pending)
        searches = [entry for entry, method in pending if entry.key == BASE or method in ('repair', 'research')]
        sources = [(entry.key, *entry_dependencies(entry.key)) for entry, _ in pending]
        names = tuple(dict.fromkeys(name for _, registered, _ in sources for name in registered))
        if progress:
            progress('batch_sources', 0, len(searches), '', 0)
        tested_names = metadata_names(directory, names)
        batch['metadata_status'] = tested_names['status']
        workshop = {entry.key for entry, _ in pending if entry.group == '工坊入口' and entry.key.startswith('DebugTools.')
                    and '/' in entry.key}
        declarations = workshop_declarations(directory, workshop)
        batch['declarations'] = declarations
        for key, registered, exports in sources:
            check_cancelled()
            if not (registered or exports):
                batch['items'][key] = 'runtime_check'
                continue
            facts = dependency_evidence(directory, registered, exports, check, tested_names=tested_names)
            metadata, states = facts['metadata'], tuple(facts['exports'].values())
            present = len(metadata.get('present', ())) + states.count(True)
            missing = len(metadata.get('missing', ())) + states.count(False)
            batch['sources'][key] = [present, missing, len(registered) + len(exports) - present - missing]
            batch['items'][key] = 'dependencies'
            if key in declarations:
                batch['items'][key] = 'declaration'
        work_items = {item.key for item in searches}
        batch['no_offline_check'] = [key for key, registered, exports in sources
                                    if key not in work_items and not (registered or exports)]
        rounds, seconds = (DEEP_ROUNDS, DEEP_SECONDS) if deep else (MAX_ROUNDS, SEARCH_SECONDS)
        budget = SearchBudget(rounds, monotonic() + seconds)
        for index, entry in enumerate(searches, 1):
            check_cancelled()

            def publish(stage, step, number=index, title=entry.title):
                if progress:
                    progress(stage, step, len(searches), title, number)

            record = discover_entry(history, directory, collector, entry=entry.key, active=history.saved_rule() or active,
                                    source_build=source_build, provider=provider, api=api,
                                    progress=publish, opener=opener, cancelled=cancelled, deep=deep, budget=budget,
                                    snapshot=(fingerprint, check), tested_names=tested_names,
                                    local_only=offline or (check['status'] == 'unverified' and entry.key != BASE))
            detail = record['investigation']
            if entry.key == BASE and 'base_comparison' in detail:
                log['base_comparison'] = detail['base_comparison']
                log['base_decision'] = detail['base_decision']
                if 'hud_investigation' in detail:
                    log['hud_investigation'] = detail['hud_investigation']
                if record['status'] == 'matched':
                    fingerprint, check = check_installation(directory, collector, observations=True)
            batch['items'][entry.key] = detail.get('validation') or record['status']
            batch['searches'][entry.key] = {'status': record['status'], 'validation': detail.get('validation'),
                                           'position_found': (record.get('candidate_status') or {}).get(entry.key) == 'match'}
            log['requests'] += detail.get('requests', 0)
            log['search']['checked_steps'] += detail.get('search', {}).get('checked_steps', 0)
            if message := detail.get('search', {}).get('model_error'):
                log['search']['model_error'] = message
            if record['status'] == 'matched':
                batch['unconfirmed'] -= 1
        if 'base_comparison' in log and check['status'] in ('verified', 'compatible'):
            after = {'inspection': check.get('inspection') or {'status': check['status']},
                     'observations': observed_entries(check), 'investigation': log}
            ready = {item.key for item, state, _ in interface_rows(after, selected_rule=history.saved_rule(), deep=True)
                     if state in READY}
            batch['unconfirmed'] = sum(key not in ready and batch['searches'].get(key, {}).get('status') != 'matched'
                                       for key in batch['items'])
        check_cancelled()
        if official_check and check['status'] == 'unverified':
            if progress:
                progress('official', 0, len(searches), '', 0)
            try:
                batch['official_rule'] = official_check(directory, collector)
            except (ValueError, OSError):
                batch['official_rule'] = '暂时无法检查官方规则。'
            check_cancelled()
        if any(file_sha256(directory / name) != digest for name, digest in game_files(fingerprint).items()):
            return finish('check_failed', '检查时游戏文件发生变化。请等更新结束后再查。')
    except InterruptedError:
        return finish('cancelled', '已停止批量排查。已完成的项目仍可在记录里查看。')
    except (OSError, UnicodeError, ValueError, KeyError, IndexError, struct.error, PEFormatError):
        return finish('check_failed', '无法完成本机游戏文件检查。已完成的项目仍可在记录里查看。')

    if batch['unconfirmed']:
        return finish('waiting_evidence', '已查完可用线索。仍有接口缺少适用规则或验证资料。')
    return finish('batch_checked')
