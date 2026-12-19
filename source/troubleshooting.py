"""Read-only troubleshooting model. Only capture_context may touch UI variables."""
from copy import deepcopy
from datetime import datetime, timezone
import json
import sys
from game_fingerprint import STEAM_25_BATTLE_NOTE, core_entry_counts
from workshop_switches import SWITCH_LABELS


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


REASONS = {
    'state_unavailable': '当前状态无法读取，等待场景稳定后重新检测',
    'restore_execution_pending': '恢复请求已发出，执行结果待确认',
    'restore_pending': '恢复执行待确认',
    'native_readback_mismatch': '执行后的状态与请求不一致',
    'scope_changed_after_write': '操作期间场景已切换，结果待确认',
    'scene_not_ready': '尚未进入可操作的战役场景',
    'game_not_connected': '游戏未连接',
    'game_operation_busy': '另一项游戏操作正在进行',
    'build_not_verified_for_detailed_reads': '构建未验证，详细证据未采集',
    'native_reason_unavailable': '未提供本次失败的具体原因',
    'unclassified_native_message': '原生返回信息尚未分类',
    'restore_execution_unconfirmed': '钱袋恢复结果待确认',
    'restore_wallet_identity_changed': '恢复期间钱袋对象已变化',
    'state_write_failed': '功能状态写入未完成',
    'restore_write_failed': '钱袋恢复写入未完成',
    'restore_code_unverified': '钱袋恢复入口尚未验证',
    'entry_mismatch': '功能入口与当前版本不匹配',
    'metadata_unverified': '钱袋结构尚未验证',
    'async_basic_completed': '基础功能执行完成',
}
ADVISOR_LABELS = {'staff': '经营建议', 'frontline': '前沿预警', 'frontline_effect': '预警波动效',
    'construction': '施工进度', 'construction_list': '左右施工清单', 'facilities': '农庄与马厩',
    'skills': '坐骑技能状态', 'enemy_types': '敌群分型'}
HUD_LABELS = {
    'hud': 'HUD 总开关', 'boss': 'Boss 血条与雷达', 'greed': '敌人血条',
    'citizens': '居民血条', 'structures': '建筑血条', 'stats': '资源统计',
    'information': '王国信息', 'information_background': '王国信息背景',
    'stamina': '坐骑体力', 'map_master': '地图总开关', 'minimap': '小地图',
    'clock': '游戏时钟', 'map_mode': '地图模式', 'map_zoom': '地图缩放',
    'map_icon_layout': '地图图标布局', 'map_icon_pack': '地图图标包',
    'map_workers': '地图工匠', 'map_farmers': '地图农民', 'map_enemies': '地图敌人',
    'map_background': '地图背景', 'map_label_background': '地图标签背景',
    'map_zero_level': '地图零级建筑', 'map_trees': '地图树木',
    'map_categories': '地图显示分类', 'map_levels': '地图建筑等级',
    'map_wall_health': '地图城墙耐久', 'map_fog': '地图迷雾',
    'map_auto_fold': '地图自动收起', 'rate': 'HUD 刷新率', 'refresh_auto': '自动刷新率',
    'advisor_enemy_types': '敌群分型', 'advisor_frontline': '前沿预警',
}


def cached_scope(owner):
    game = getattr(owner, 'hooker', None)
    return (getattr(game, 'pid', None), getattr(game, '_process_generation', 0),
            getattr(game, '_scene_generation', 0))


def capture_context(owner):
    """Call on the Tk thread; no game calls or new file reads."""
    game = getattr(owner, 'hooker', None)
    diary = getattr(game, '_runtime_diagnostics', None)
    module = sys.modules.get(type(owner).__module__)
    fingerprint = getattr(game, 'fingerprint_report', None) or getattr(getattr(game, 'fingerprint_collector', None), 'last_report', None)
    context = dict(captured_at=now(), source='ui_thread_snapshot', scope=cached_scope(owner),
        version=getattr(module, 'APP_DISPLAY_VERSION', getattr(owner, 'version', None)),
        build=getattr(module, 'BUILD_ID', None),
        game_version=deepcopy(getattr(owner, 'detected_game_version', None) or (fingerprint or {}).get('game_version')),
        integrity_ok=getattr(owner, 'integrity_ok', None),
        signature=deepcopy(getattr(owner, 'signature', getattr(owner, '_signature', None))),
        features=deepcopy(getattr(owner, '_feature_configs', ())),
        displayed=deepcopy(getattr(owner, 'cheat_states', {})),
        unknown=list(getattr(owner, '_feature_unknown', ())),
        hud_options=deepcopy(getattr(owner, '_hud_options', {})),
        campaign_options=deepcopy(getattr(owner, '_campaign_options', {})),
        radial_wheel=deepcopy(getattr(owner, '_radial_config', {})),
        workshop_states=deepcopy(getattr(owner, '_workshop_states', {})),
        workshop_controls=deepcopy(getattr(owner, '_workshop_controls', None)),
        workshop_pending=list(getattr(owner, '_workshop_pending', ())),
        feature_scene_scope=deepcopy(getattr(owner, '_feature_observed_scope', None)),
        restore_pending=deepcopy(getattr(owner, '_memory_restore_basic_pending', None)),
        runtime=diary.export(details=True) if diary else {},
        feature_execution=deepcopy(getattr(game, '_feature_execution', {})),
        fingerprint=deepcopy(fingerprint),
        settings={})
    for key in ('monarch_speed', 'npc_speed'):
        value = getattr(owner, key, None)
        context['settings'][key] = value.get() if hasattr(value, 'get') else value
    return context


def build_report(base, context):
    """Pure transformation of legacy diagnostics and one cached UI snapshot."""
    base = deepcopy(base or {})
    context = deepcopy(context or {})
    runtime = context.get('runtime') or {}
    stamp = context.get('captured_at')
    checked = now()
    items = []

    def add(key, category, title, status, detail, source, at=None, **extra):
        row = dict(id=key, category=category, title=title, status=status,
                   detail=detail, source=source, captured_at=at, **extra)
        items.append(row)
        return row

    legacy_connection = next((r for r in base.get('results', ()) if r.get('category') == '游戏连接'), {})
    exited = legacy_connection.get('title') == '游戏已退出'
    phase = runtime.get('phase')
    connected = bool(base.get('connected')) and not exited
    connection = 'exited' if exited else 'playing' if connected and phase == 'playing' else 'menu_or_loading' if connected else 'disconnected'
    title = {'exited': '游戏已退出', 'playing': '游戏连接正常', 'menu_or_loading': '已连接，等待战役场景', 'disconnected': '游戏未连接'}[connection]
    current = context.get('compatibility') or {}
    denied = next((item for item in current.get('checks', ()) if item['id'] == 'game_access' and item['status'] == 'fail'), None)
    if connection == 'disconnected' and denied:
        title = '游戏进程访问受限'
        add('connection', '游戏连接', title, 'fail', denied['detail'] or title,
            denied['source'], current['captured_at'], core_status=base.get('core_status'),
            evidence=denied['evidence'], guide=denied['guide'], advice=denied.get('advice'))
    else:
        add('connection', '游戏连接', title, 'pass' if connection == 'playing' else 'fail' if exited else 'pending',
            title, 'run_diagnostics', checked, core_status=base.get('core_status'))
    hud_only = bool(connected and base.get('hud_only'))
    partial_write = bool(connected and base.get('partial_write'))
    resolved, total, reserved = (None, None, 0) if hud_only or partial_write else core_entry_counts(base.get('core_status'))
    historical = not connected
    detail = ('当前构建仅支持 HUD，修改入口待适配' if hud_only else 'HUD 与部分单人功能可用' if partial_write else
              f'{resolved}/{total}' if total is not None else '未采集')
    if reserved:
        detail += f' 个在用入口 · {reserved} 个保留位'
    add('core', '游戏连接', '核心入口解析' if not historical else '上次核心入口解析',
        'pending' if historical or total is None else 'pass' if total and resolved == total else 'fail',
        detail, 'core_status', checked,
        resolved=resolved, total=total, reserved=reserved, historical=historical)
    integrity = context.get('integrity_ok')
    from local_build import LABEL as local_label
    integrity_status, integrity_detail = (
        ('info', local_label) if integrity == 'local' else
        ('pass', '通过') if integrity is True else
        ('fail', '校验失败') if integrity is False else ('unknown', '未采集'))
    add('integrity', '程序与环境', '程序完整性', integrity_status, integrity_detail, 'cached_integrity_ok', stamp,
        signature=context.get('signature'))
    signature = context.get('signature')
    signature_status = signature.get('status') if isinstance(signature, dict) else None
    add('signature', '程序与环境', '发行校验',
        'pass' if signature_status == 'verified' else 'fail' if signature_status == 'failed' else 'info' if signature_status in ('development', 'local') else 'unknown',
        signature.get('label') or signature_status or '未采集' if isinstance(signature, dict) else signature or '未采集',
        'cached_signature', stamp, signature=signature)
    fingerprint = context.get('fingerprint') or {}
    compatibility = fingerprint.get('compatibility') or {}
    if str(fingerprint.get('game_version') or context.get('game_version')) in ('2.5.1', '2.5.2', '2.5.3', '2.5.4', '2.5.5'):
        add('battle_event_probe_251', '程序与环境', '战斗事件探针', 'info',
            STEAM_25_BATTLE_NOTE, 'cached_fingerprint', stamp)
    if not current:
        add('build', '程序与环境', '游戏构建验证', 'pass' if compatibility.get('verified') else 'pending',
            compatibility.get('message') or '构建尚未验证', 'cached_fingerprint', stamp)
        add('privilege', '程序与环境', '运行权限', 'pass' if base.get('is_admin') else 'info',
            '管理员权限' if base.get('is_admin') else '普通用户权限', 'run_diagnostics', checked)
    av = base.get('found_avs')
    add('security', '程序与环境', '安全软件进程', 'unknown',
        '、'.join(av) + '；是否拦截待确认' if av else '未发现已知安全软件进程；拦截状态未确认', 'run_diagnostics', checked)
    if current:
        from compatibility_checks import REASONS as compatibility_reasons, SOLUTIONS
        for item in current['checks']:
            detail = item['detail'] if item is denied else None
            if not detail:
                detail = '\n'.join(part for part in (item['detail'], compatibility_reasons.get(item['reason'])) if part)
            add(item['id'], '基础兼容性', item['title'], item['status'], detail, item['source'], current['captured_at'],
                evidence=item['evidence'], guide=item['guide'], advice=item.get('advice') or SOLUTIONS[item['id']])
    history = runtime.get('feature_history') or {}
    scope = context.get('scope'); observed_scope = runtime.get('observed_scope')
    valid = bool(connected and runtime.get('observation_valid') is True and phase == 'playing'
        and isinstance(scope,(tuple,list)) and len(scope)==3 and isinstance(observed_scope,dict)
        and observed_scope.get('process_generation') == scope[1] and observed_scope.get('scene_generation') == scope[2])
    failures = runtime.get('native_failures') or []
    latest = runtime.get('last_native_failure')
    if latest and not failures: failures = [latest]
    for feature in context.get('features', ()):
        key = feature.get('id')
        if not key or feature.get('deprecated'): continue
        observed = history.get(key, {})
        action = 'action_currency' in feature or (feature.get('custom_basic') and key.startswith('remote_'))
        same_scope = isinstance(observed.get('observed_scope'),dict) and observed['observed_scope'] == observed_scope
        value = observed.get('last_observed') if valid and same_scope and key not in context.get('unknown', ()) else None
        status = 'info' if action else 'on' if value is True else 'off' if value is False else 'unknown'
        evidence = next((f for f in reversed(failures) if f.get('feature_id') == feature.get('cheat_id') and feature.get('cheat_id') is not None), None)
        executions = context.get('feature_execution') or {}
        execution = executions.get(key, executions.get(str(feature.get('cheat_id'))))
        detail = '按次执行' if action else '观测开启' if value is True else '观测关闭' if value is False else '观测状态未知'
        if evidence:
            reason = evidence.get('reason')
            detail += '\n最近失败：' + REASONS.get(reason, str(reason or '未采集'))
            detail += '\n最近失败时间：' + str(evidence.get('time') or '未采集')
            if evidence.get('reason_attributed_to_request') is False:
                detail += '\n最近底层消息未确认属于本次请求'
        if execution:
            detail += '\n最近请求：' + ('开启' if execution.get('requested') else '关闭')
            detail += ' · ' + ('返回成功' if execution.get('native_success') is True else '返回未完成')
            if execution.get('failure_message'):
                detail += '\n' + execution['failure_message']
        add('feature:' + key, '功能状态', feature.get('name') or key, status, detail,
            'cached_runtime.feature_history', observed.get('observed_at'), value=value,
            displayed=context.get('displayed', {}).get(key), failure=evidence, last_execution=execution)
    controls = context.get('workshop_controls') or {}
    controls_valid = valid and context.get('feature_scene_scope') is not None and controls.get('scope') == context['feature_scene_scope']
    for key, label in SWITCH_LABELS.items():
        pending = key in context.get('workshop_pending', ())
        value = (context.get('workshop_states') or {}).get(key) if controls_valid and not pending else None
        add('workshop:' + key, '功能状态', label,
            'pending' if pending else 'on' if value is True else 'off' if value is False else 'unknown',
            '执行结果待确认' if pending else '观测开启' if value is True else '观测关闭' if value is False else '观测状态未知',
            'cached_workshop_states', None, value=value, evidence_scope=controls.get('scope'))
    for key, label in (('speed', '游戏流速'), ('age_label', '当前时代')):
        value = controls.get(key) if controls_valid else None
        add('workshop:' + key, '功能状态', label, 'info' if value is not None else 'unknown',
            str(value) + ('×' if key == 'speed' else '') if value is not None else '未采集',
            'cached_workshop_controls', None, value=value, evidence_scope=controls.get('scope'))
    for evidence in failures[-8:]:
        feature = next((f for f in context.get('features', ()) if f.get('cheat_id') == evidence.get('feature_id') and f.get('cheat_id') is not None), {})
        key = feature.get('id')
        last = history.get(key, {})
        success_after = last.get('last_native_success') is True and str(last.get('last_native_at') or '') >= str(evidence.get('time') or '')
        scope = context.get('scope')
        current = bool(connected and scope and
            (evidence.get('pid'),evidence.get('process_generation'),evidence.get('scene_generation')) == tuple(scope))
        reason = REASONS.get(evidence.get('reason'), str(evidence.get('reason') or '未采集'))
        add('failure:' + str(evidence.get('sequence',len(items))), '操作记录',
            '最近执行未完成 · ' + (feature.get('name') or str(evidence.get('feature_id','—'))),
            'pending' if current and not success_after else 'info', reason,
            'cached_runtime.native_failures', evidence.get('time'), evidence=evidence,
            historical=not current, superseded=success_after)
    campaign_labels = {'history': '跨岛历史记录', 'battle': '战斗简报记录', 'garrison': '城墙驻军详情',
                       'blessings': '神像与沙漏状态', 'auto_backup': '自动回档点'}
    for key, value in (context.get('campaign_options') or {}).items():
        add('campaign:' + key, '功能状态', campaign_labels.get(key, key),
            'on' if value is True else 'off' if value is False else 'unknown',
            '配置开启' if value is True else '配置关闭' if value is False else '未采集',
            'cached_campaign_options', stamp, evidence_level='configuration_only')
    pending = context.get('restore_pending')
    if isinstance(pending, dict) and pending:
        add('restore', '功能状态', '恢复执行待确认', 'pending',
            str(pending.get('key', '')) + '\n' + REASONS['restore_execution_pending'], 'cached_restore_request', stamp)
    restore_events = [e for e in runtime.get('events', ()) if str(e.get('kind', '')).startswith('memory_restore_')]
    if restore_events:
        event = restore_events[-1]
        add('restore:last', '功能状态', '最近恢复记录',
            'pass' if event.get('kind') == 'memory_restore_feature_confirmed' and event.get('accepted') is True else 'pending',
            REASONS.get(event.get('reason'), str(event.get('reason') or event.get('kind'))),
            'cached_runtime.events', event.get('time'), evidence=event)
    options = dict(context.get('hud_options') or {})
    advisor = options.pop('advisor', ())
    for key, value in options.items():
        status = 'on' if value is True else 'off' if value is False else 'unknown' if value is None else 'info'
        add('hud:' + key, 'HUD 与地图', HUD_LABELS.get(key, key), status,
            '开启' if value is True else '关闭' if value is False else '未采集' if value is None else str(value),
            'cached_hud_options', stamp, value=value)
    for key, value in dict(advisor).items():
        add('advisor:' + key, 'HUD 与地图', ADVISOR_LABELS.get(key, key),
            'on' if value is True else 'off' if value is False else 'unknown',
            '配置开启' if value is True else '配置关闭' if value is False else '未采集',
            'cached_advisor_options', stamp, evidence_level='configuration_only')
    for key, value in context.get('settings', {}).items():
        add('setting:' + key, '功能状态', {'monarch_speed': '君主速度', 'npc_speed': '居民速度'}.get(key, key),
            'info' if value is not None else 'unknown', str(value) if value is not None else '未采集', 'ui_configuration', stamp)
    scans = runtime.get('measured_scans') or {}
    if scans.get('count'):
        add('performance:scan', '性能状态', 'HUD 扫描耗时', 'info',
            '平均 / P95 / 最大（毫秒）\n' + ' / '.join(str(scans.get(k, '—')) for k in ('mean_ms', 'p95_ms', 'max_ms')),
            'cached_runtime.measured_scans', stamp, evidence=scans)
    health = runtime.get('diagnostic_health') or {}
    if health.get('failure_count'):
        add('health', '程序与环境', '诊断采集异常', 'pending',
            str(health.get('last_error_type') or '未采集'), 'cached_runtime.diagnostic_health', stamp, evidence=health)
    for key, receipt in (runtime.get('currency_evidence') or {}).items():
        verified = receipt.get('verified')
        add('receipt:' + str(key), '操作记录', '最近资源操作 · ' + str(key),
            'pass' if verified is True else 'pending' if verified is False else 'unknown',
            '余额变动吻合' if verified is True else '余额变动待核对' if verified is False else '余额证据未确认',
            'cached_runtime.currency_evidence', receipt.get('time'), evidence=receipt)
    # Attention stays first; disabled and uncollected entries remain discoverable.
    rank = {'fail': 0, 'pending': 1, 'unknown': 2, 'on': 3, 'pass': 3, 'off': 4}
    items.sort(key=lambda row: rank.get(row['status'], 2))
    # Retain machine evidence, excluding the old prose conclusions and its default count.
    legacy = {key: value for key, value in base.items() if key not in ('results', 'summary_issues', 'resolved_count', 'total_signatures')}
    legacy.update(resolved_count=resolved, total_signatures=total)
    return dict(schema=1, created_at=checked, captured_at=stamp, version=context.get('version'),
                build=context.get('build'), game_version=context.get('game_version'), connection=connection, items=items,
                attention_count=sum(row['status'] in ('fail', 'pending') for row in items),
                scope=context.get('scope'), runtime=runtime, legacy=legacy)


def report_text(report):
    return json.dumps(report, ensure_ascii=False, indent=2, default=str)
