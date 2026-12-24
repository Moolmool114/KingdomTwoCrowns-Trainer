"""Bind the six-step welcome to validated local records and the live settings."""
from automatic_diagnostics import REPORTING_PAUSED


def current_receipt(store, prefs, document):
    """The legal text can stay unchanged between two different releases."""
    from domain import APP_DISPLAY_VERSION, BUILD_ID
    receipt = store.current(prefs, document)
    payload = receipt.get('payload') if isinstance(receipt, dict) else None
    if isinstance(payload, dict) and payload.get('software') == dict(version=APP_DISPLAY_VERSION, build=BUILD_ID):
        return receipt
    return None


def setup_complete(prefs, store):
    """A valid receipt leads to the dashboard, or resumes interrupted reading."""
    from release_advisory import KEY, PENDING, READ
    from startup_agreement import agreement_required, agreement_document
    status = prefs.get(KEY)
    if status not in (PENDING, READ) or agreement_required(prefs):
        return False
    try:
        return current_receipt(store, prefs, agreement_document(prefs.get('agreement_language', 'zh'))) is not None
    except (OSError, ValueError, TypeError):
        return False


def bind(dlg, prefs):
    from release_advisory import KEY, READ
    dlg.welcome_preferences = options(prefs)
    # An explicit agreement reminder goes straight to the document.
    dlg.welcome_review = not dlg.required and prefs.get(KEY) == READ
    dlg.welcome_enter = dlg.welcome_review and dlg.manual
    # The first four setup pages are session-local. A closed, unfinished
    # wizard must not turn into a returning visit on the next launch.
    dlg.welcome_step = 4 if dlg.welcome_review else 0
    dlg.welcome_quick = False
    dlg.welcome_changes = {}
    dlg.welcome_replay = False


def reopen(session):
    if not session.started or session.top() is not None or session.sample:
        return {'accepted': False}
    app = session.app
    top = app.show_anti_scalper_notice(manual_click=True)
    dlg = getattr(top, '_agreement_dialog', None)
    if not dlg or not dlg.manual:
        return {'accepted': False}
    dlg.welcome_replay = True
    ui = app._crownwatch_ui
    dlg.welcome_preferences = dict(material=session.material, effect=ui.motion_enabled.get(),
                                   sound=app.sound_enabled.get(), pinned=app.ontop_enabled.get(),
                                   quiet=ui.background_motion_quiet.get())
    return {'accepted': True}


def describe(top):
    if top is None:
        return None
    dlg = getattr(top, '_agreement_dialog', None)
    if dlg is not None and (not dlg.manual or dlg.welcome_replay):
        diagnostic = not REPORTING_PAUSED and dlg.diagnostic_endpoint is not None
        return dict(id=str(top), phase='agreement', required=dlg.required, replay=dlg.welcome_replay,
                    canEnter=dlg.welcome_enter, canReview=dlg.welcome_review, reached=dlg.welcome_step,
                    document=dlg.document, signature=dlg.welcome_signature,
                    noRemind=dlg.no_remind.get(), noHome=dlg.no_home.get(),
                    diagnostics=bool(diagnostic and dlg.required),
                    optIn=bool(diagnostic and dlg.diagnostic_opt_in.get()),
                    preferences=dlg.welcome_preferences)
    if hasattr(top, '_welcome_finish'):
        from release_advisory import SECONDS
        return dict(id=str(top), phase='advisory', seconds=getattr(top, '_welcome_seconds', SECONDS),
                    preferences=top._welcome_preferences)
    return None


def options(prefs):
    from release_advisory import KEY, PENDING
    pending = prefs.get('v5_welcome_pending') if prefs.get(KEY) == PENDING else None
    if not isinstance(pending, dict):
        pending = {}
    material = prefs.get('v5_material')
    if material == 'system':
        from native_session import Session
        material = Session.system_material()
    return dict(effect=prefs.get('ui_motion', True) is not False,
                material=material if material in ('light', 'glass', 'classic') else 'light',
                pinned=pending.get('pinned') is True, sound=pending.get('sound') is True,
                quiet=prefs.get('ui_background_quiet', True) is True)


def handle(top, data):
    current = describe(top)
    if current is None or current['id'] != data.get('id'):
        return {'accepted': False, 'reason': '启动页面已经切换，请查看当前步骤。'}
    op = data.get('action')
    if current['phase'] == 'advisory':
        if op != 'finish':
            return {'accepted': False}
        top._welcome_finish()
        if top.winfo_exists():
            return {'accepted': False, 'reason': top._welcome_error.get() or '请等待阅读倒计时结束。'}
        return {'accepted': True}

    dlg = top._agreement_dialog
    if op == 'cancel' and dlg.welcome_replay:
        dlg.close()
        return {'accepted': True}
    if op == 'language' and data.get('language') in ('zh', 'en'):
        if dlg.language != data['language']:
            dlg.welcome_read = False
        dlg.change_language(data['language'])
        return {'accepted': True}
    if (data.get('language') != dlg.language or data.get('version') != dlg.document['version']
            or dlg.closed):
        return {'accepted': False, 'reason': '协议内容已更新，请重新阅读。'}
    if op == 'rights':
        dlg.welcome_rights()
        return {'accepted': True}
    sequence_error = '请按顺序完成首次设置。' if dlg.language == 'zh' else 'Complete the setup steps in order.'
    if op == 'advance':
        step = data.get('step')
        if type(step) is not int or not 1 <= step <= min(4, dlg.welcome_step + 1):
            return {'accepted': False, 'reason': sequence_error}
        dlg.welcome_step = max(step, dlg.welcome_step)
        return {'accepted': True}
    if dlg.welcome_step < 4 and op in ('enter', 'read', 'confirm'):
        return {'accepted': False, 'reason': sequence_error}
    if op == 'export':
        dlg.message.set('')
        dlg.export()
        return {'accepted': not dlg.message.get(), 'reason': dlg.message.get()}
    if op == 'read':
        if dlg.required and not dlg.read_end:
            dlg._view(0., 1.)
        dlg.welcome_read = dlg.read_end
        return {'accepted': dlg.read_end}
    if op not in ('confirm', 'enter'):
        return {'accepted': False}
    if op == 'enter' and not current['canEnter']:
        return {'accepted': False, 'reason': '请先查看用户协议。'}
    if not dlg.required:
        from startup_agreement import agreement_required, agreement_document
        prefs = dlg.load()
        try:
            valid = not agreement_required(prefs) and current_receipt(
                dlg.store, prefs, agreement_document(prefs.get('agreement_language', 'zh'))) is not None
        except (OSError, ValueError, TypeError):
            valid = False
        if not valid:
            return {'accepted': False, 'reason': '本机确认记录已变化，请重新打开软件。'}
    if dlg.required:
        phrase = data.get('phrase')
        if (not getattr(dlg, 'welcome_read', False) or not dlg.read_end
                or not isinstance(phrase, str) or phrase.strip() != dlg.document['confirmation_phrase']):
            return {'accepted': False, 'reason': '请先读到协议末尾并核对确认文字。'}
        dlg.confirmation.set(phrase)
    if not all(type(data.get(k)) is bool for k in ('noRemind', 'noHome', 'optIn', 'motion')):
        return {'accepted': False}
    if data.get('material') not in ('light', 'glass', 'classic'):
        return {'accepted': False}
    if any(type(data.get(k, False)) is not bool for k in ('pinned','sound')):
        return {'accepted': False}
    dlg.no_remind.set(data['noRemind'])
    dlg.no_home.set(data['noHome'])
    if current['diagnostics']:
        dlg.diagnostic_opt_in.set(data['optIn'])
    dlg.welcome_changes = {'ui_motion': data['motion']}
    # The wizard displays the resolved colour. An unchanged replay must not
    # replace the user's system preference with that momentary colour.
    if ((dlg.load() if dlg.required else prefs).get('v5_material') != 'system'
            or data['material'] != dlg.welcome_preferences['material']):
        dlg.welcome_changes['v5_material'] = data['material']
    dlg.welcome_quick = op == 'enter'
    if not dlg.manual and not dlg.welcome_review:
        from release_advisory import KEY, PENDING, READ
        if dlg.required or dlg.load().get(KEY) != READ:
            dlg.welcome_changes[KEY] = PENDING
            dlg.welcome_changes['v5_welcome_pending'] = {k:data.get(k,False) for k in ('pinned','sound')}
    if not dlg.confirm():
        return {'accepted': False, 'reason': dlg.message.get() or '确认未完成，请重试。'}
    return {'accepted': True}
