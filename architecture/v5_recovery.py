"""HUD retry policy is sampled only by the active overlay. No background timer."""
def retry_state(overlay,now):
    if getattr(overlay,'_v5_policy','auto')=='compat':return 'explicit_compatibility'
    cause=getattr(overlay,'_native_rejected',None)
    if not cause:return None
    deadline=getattr(overlay,'_v5_retry_due',0.)
    if not deadline:
        n=min(5,1+getattr(overlay,'_v5_failures',0))
        overlay._v5_failures=n
        overlay._v5_retry_due=now+min(60,2**(n+1))
        return cause
    if now<deadline:return cause
    overlay._v5_retry_due=0.
    overlay._native_rejected=None
    return None

REASONS={
'not_started':('连接游戏并开启 HUD 后生效','Connect and enable HUD to start'),
'hud_hidden':('HUD 已隐藏','HUD is hidden'),
'frame_presented':('画面正常','Presenting frames'),
'waiting_for_native_frame':('等待首帧','Waiting for first frame'),
'explicit_compatibility':('已固定兼容模式','Compatibility mode selected'),
'hud_preview':('预览使用兼容绘制','Compatibility preview'),
'fixed_status_only':('只显示固定信息','Fixed elements only'),
'window_or_process_unavailable':('等待游戏窗口','Waiting for game window')}
def report(overlay,language):
    mode,cause=getattr(overlay,'_hud_backend',None) or ('off','not_started')
    reason=REASONS.get(cause)
    if reason is None:reason=('兼容绘制中，条件允许时自动重试','Compatibility active · automatic retry')
    return mode,reason[language=='en']
