"""Readable feedback summaries and a consistent installed Windows version."""
import platform,sys

REASONS={'process_not_detected':'本轮未检测到游戏进程','reattach_preparation':'为重新附加清理旧连接',
    'save_transition':'切档保护清理','engine_switch':'切换架构','app_closing':'关闭修改器',
    'requested_detach':'调用方请求断开，未提供更细原因','feature_memory_transition':'切档使旧缓存失效',
    'hud_scene_changed':'HUD检测到场景对象改变','map_unloaded':'地图对象已卸载','disconnect':'断开后清理缓存'}
CONNECTION_STAGES={'engine_ownership':'连接控制权','process_image':'读取游戏进程','file_fingerprint':'核对游戏文件',
                   'binding_selection':'选择兼容规则','core_attach':'核心连接','live_rule_validation':'运行中规则复核'}
PLAYER_SPEED={'confirmed':'本机已读回','other_controller':'由另一端控制','not_present':'尚未出现',
              'mount_not_ready':'坐骑未就绪','write_unconfirmed':'写入未确认','inactive_slot':'未参加'}
GRANT_RESULTS={'game_wallet_capacity':'原版钱袋空间不足','crownwatch_purse_budget':'到达工具的安全上限',
               'balance_delta_mismatch':'读回余额与预计不符','add_currency_exception':'游戏发放接口返回异常',
               'sync_call_exception':'游戏同步接口返回异常','owner_or_scene_changed_after_add':'发放期间已切换场景或钱袋',
               'balance_unreadable_after_add':'发放后余额读不到','local_balance_confirmed':'本机余额已核对'}


def system_description(raw=None,version=None):
    raw=platform.platform() if raw is None else str(raw)
    result={'raw':raw,'display':raw,'source':'raw_platform_string'}
    installed = None
    if version is None:
        getter=getattr(sys,'getwindowsversion',None)
        if getter is not None:
            try:version=getter()
            except OSError:pass
        if sys.platform == 'win32':
            from compatibility_checks import installed_windows_version
            try:installed=installed_windows_version()
            except (OSError, KeyError, ValueError, TypeError):pass
    if version is None and installed is None:return result
    triple=getattr(version,'platform_version',None)
    kernel=triple if triple and len(triple)==3 else (version.major,version.minor,version.build) if version else None
    product=getattr(version,'product_type',None)
    if installed:
        major,minor,build=(installed[key] for key in ('major','minor','build'))
        product=(product if product in (2,3) else 3) if installed['server'] else 1
    else:
        major,minor,build=kernel
    if product in (2,3):name='Windows Server';release=None
    elif major>=10 and build>=22000 and product==1:
        name='Windows 11';release={22000:'21H2',22621:'22H2',22631:'23H2',26100:'24H2'}.get(build)
    elif major==10 and product==1:name='Windows 10';release={19045:'22H2'}.get(build)
    else:name='Windows';release=None
    if installed and installed['release']:release=installed['release']
    revision=installed['revision'] if installed else None
    full_build=f'{build}.{revision}' if revision is not None else str(build)
    result.update(display=name+(' '+release if release else '')+f'（Build {full_build}）',
        source='windows_current_version' if installed else 'windows_native_version',
        major=major,minor=minor,build=build,product_type=product,release=release,revision=revision,
        kernel_build=kernel[2] if kernel is not None and kernel[2]!=build else None)
    return result


def _text(value,limit=200):
    return str(value).replace('\r',' ').replace('\n',' ').replace('`',"'")[:limit]


def feedback_summary(context):
    diary=context.get('runtime_diagnostics') or {};engine=context.get('engine') or {};mode=engine.get('mode')
    connected=(engine.get('bridge') or {}).get('connected') if mode=='plugin' else context.get('connected')
    lines=['提交时：'+('已连接游戏' if connected is True else '未连接游戏' if connected is False else '连接状态未提供')+('（插件模式）' if mode=='plugin' else '')+'。']
    if mode=='plugin':lines.append('当前连接采用插件桥接状态；下列独立核心历史另行保留。')
    version=context.get('trainer_version') or '未提供';game=context.get('game_version') or '未提供'
    lines.append(f'软件：{_text(version)}；游戏：{_text(game)}；游戏版本来源：{_text(context.get("game_version_source") or "未提供")}。')
    last=diary.get('last_gameplay') or {};age=diary.get('last_gameplay_age_s')
    if last:
        lines.append(('独立模式最后有效场景：' if mode=='plugin' else '最后有效场景：')+_text(last.get('time','时间未提供'))+(f'，约{age:g}秒前' if isinstance(age,(int,float)) else '')+'；与当前状态分开保留。')
    disconnection=diary.get('last_disconnection') or {}
    if disconnection:lines.append('最近断开：'+_text(disconnection.get('time'))+'；'+REASONS.get(disconnection.get('reason'),'原因未细分')+'。')
    ending=diary.get('last_process_end') or {}
    if ending:
        state=ending.get('state')
        lines.append('断开前进程查询：'+('当时仍在运行' if state=='still_active' else '已退出，退出码'+_text(ending.get('exit_code_hex')) if state=='exited' else '未能取得退出状态')+'；退出码本身不能证明由修改器导致。')
    native_failure=diary.get('last_native_failure') or {}
    if native_failure:
        lines.append('最近功能失败：'+_text(native_failure.get('time'))+'，功能ID '+_text(native_failure.get('feature_id'))+'；原因 '+_text(native_failure.get('reason'))+'；'+('已保留失败时证据' if diary.get('details_included') else '详细证据未选择随包提交')+'。')
    failure=diary.get('last_attach_failure') or {};successful=diary.get('last_connected') or {}
    if failure:
        recovered=successful.get('sequence',0)>failure.get('sequence',0)
        lines.append('最近附加失败：'+_text(failure.get('time'))+'；'+('随后已有成功连接记录' if recovered else '尚无后续成功连接记录')+'；'+_text(failure.get('core_status',''))+'。')
    elif 'Executable section snapshot unavailable' in str(context.get('core_status','')):
        lines.append('核心保留了代码段快照读取失败信息；缺少该次失败时间，尚不能判断发生在游玩还是退出阶段。')
    check=diary.get('last_connection_check') or {}
    if check.get('stage') in CONNECTION_STAGES:
        code=check.get('error_code')
        lines.append('最近一次连接停止在'+CONNECTION_STAGES[check['stage']]+(f'（错误码 {code}）' if type(code) is int else '')+'。')
    scene=diary.get('last_scene_change') or {}
    if scene:lines.append('最近缓存失效：'+REASONS.get(scene.get('reason'),_text(scene.get('reason','未提供')))+f'；代次{scene.get("scene_generation","未知")}。代次不是切岛次数。')
    if mode=='external' and engine.get('pending')!='plugin':lines.append('运行架构：独立模式；插件基础库不适用。')
    elif mode:lines.append('运行架构：'+_text(mode)+'；插件依赖状态：'+_text((engine.get('unity_base_libraries') or {}).get('status','未检查'))+'。')
    if diary.get('feature_history'):
        lines.append('功能记录：执行返回、开关观测和实际结果分级保存；开关观测有效性：'+('当前场景有效' if diary.get('observation_valid') else '尚未在当前场景重新确认')+'。')
    evidence=list((diary.get('currency_evidence') or {}).values())
    if evidence:
        verified=sum(row.get('verified') is True for row in evidence);mismatch=sum(row.get('verified') is False for row in evidence)
        lines.append(f'最近操作余额证据：{verified}项变动吻合、{mismatch}项待核对、{len(evidence)-verified-mismatch}项条件不足；未据此验证物品交付或其他联机玩家。')
    speed=diary.get('last_movement_check') or {}
    if speed.get('players'):
        states='，'.join(f'P{row["player"]} '+PLAYER_SPEED.get(row['state'],'待确认') for row in speed['players']
                          if row['state']!='inactive_slot')
        if states:lines.append(('最近一次君主倍速未确认，尝试时的读数为' if speed.get('accepted') is False else
                                '最近一次君主倍速读回为')+states+'。')
    grant=diary.get('last_resource_attempt') or {}
    reason=GRANT_RESULTS.get(grant.get('native_phase')) or GRANT_RESULTS.get(grant.get('result'))
    if reason:
        actual=grant.get('balance_delta')
        lines.append('最近一次领币或返款结果为'+reason+(f'，实际余额变动 {actual:+d}' if type(actual) is int else '')+'。')
    scans=diary.get('measured_scans') or {}
    if scans.get('count'):
        percentile='P95' if scans.get('percentiles_complete') else '保留样本P95'
        lines.append(f'最近至多60秒的实际扫描：{scans["count"]}次；平均{scans.get("mean_ms")}ms，{percentile} {scans.get("p95_ms")}ms，最大{scans.get("max_ms")}ms；超过目标周期{scans.get("over_budget_count")}次。')
        if scans.get('observed_scans_per_second') is not None:lines.append(f'该统计窗口平均扫描约{scans["observed_scans_per_second"]}次/秒；不是游戏FPS。')
    else:lines.append('尚无最近完整扫描统计；单次扫描耗时或刷新设置不能作为游戏帧率结论。')
    health=diary.get('diagnostic_health') or {}
    if health.get('failure_count'):lines.append(f'诊断收集自身出现{health["failure_count"]}次异常，最近类型{_text(health.get("last_error_type"))}；部分证据可能缺失。')
    if (context.get('os_version') or {}).get('display'):lines.append('系统：'+_text(context['os_version']['display'])+'。')
    compatibility = context.get('compatibility') or {}
    if compatibility.get('checks'):
        from compatibility_checks import REASONS as COMPATIBILITY_REASONS
        for check in compatibility['checks']:
            facts = [check.get('detail'), COMPATIBILITY_REASONS.get(check.get('reason'))]
            description = '，'.join(_text(fact) for fact in facts if fact)
            lines.append(f'兼容性 · {check["title"]}：{description or "未采集"}。')
    elif compatibility.get('status') == 'unavailable':
        lines.append('基础兼容性检测未能完成。')
    support=context.get('support_diagnostics') or {};crashes=support.get('game_crash_events') or {}
    loaders=[_text(item['name']) for item in (support.get('known_loader_files') or {}).get('files',()) if item.get('present') is True]
    if loaders:
        modules=support.get('loaded_modules') or {}
        detail='已查询实际加载模块' if modules.get('status')=='captured' else '未完整取得实际加载模块'
        lines.append('磁盘上检测到'+'、'.join(loaders)+'。'+detail+'。')
    if crashes.get('events'):
        lines.append(f'最近48小时取得{len(crashes["events"])}条该游戏的系统异常摘要；按时间对照，不能直接归因于修改器。')
    elif crashes:
        lines.append('游戏系统异常摘要：'+('查询范围内未发现记录；不代表从未崩溃' if crashes.get('status')=='captured' else '未完整取得，状态 '+_text(crashes.get('reason') or crashes.get('status')))+'。')
    return dict(schema=1,scope='cached_evidence_interpretation_not_automatic_bug_verdict',lines=lines,
        caveat='未记录到错误不等于全部功能已验证；历史与当前、未知与关闭分别处理。')


def render_summary(summary):
    return '# 诊断摘要\n\n'+'\n'.join('- '+line for line in summary.get('lines',()))+'\n\n'+summary['caveat']+'\n'
