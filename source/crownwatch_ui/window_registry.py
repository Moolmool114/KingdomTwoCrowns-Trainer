"""One instance per software page. Gameplay overlays are not registered here."""
from functools import wraps
import tkinter as tk

PAGES = ('open_about_window', 'open_rights_protection_toolbox', 'open_diagnostics_window',
         'open_feature_memory', 'open_campaign_tools',
         'open_patch_manager', 'show_campaign_guide_dialog', 'show_challenge_guide_dialog',
         'show_debug_log_window', 'open_feedback_window', 'show_feedback_dialog',
         'show_new_version_dialog', 'show_game_version_mismatch_dialog', 'open_feedback', 'show_anti_scalper_notice')


def preparing(parent):
    return getattr(parent._root(),'_cw_preparing_page',False)


def prepare(owner, callback):
    root=owner.root
    existing=set(root.winfo_children())
    root._cw_preparing_page=True
    try:
        result=callback()
        from .dialogs import theme
        for top in root.winfo_children():
            if top not in existing and isinstance(top,tk.Toplevel) and getattr(top,'_cw_warmed',False):
                theme(top)
        return result
    finally:
        root._cw_preparing_page=False


def new_page(parent):
    top=tk.Toplevel(parent)
    if preparing(parent):
        top.withdraw()
        top._cw_warmed=True
    return top


def hide_on_close(top):
    """Reuse a fully built, inert settings window."""
    def dismiss():
        top.withdraw()
        return 'break'
    top.protocol('WM_DELETE_WINDOW',dismiss)
    top.bind('<Escape>',lambda _:dismiss())
    return dismiss


def when_opened(top, callback, *, after_paint=False, repeat=False):
    if after_paint:
        from .idle_work import input_waiting

        action=callback
        root=top._root()
        pending=None

        def refresh():
            nonlocal pending
            pending=None
            if not top.winfo_exists() or top.state()!='normal':
                return
            if input_waiting():
                pending=root.after(16,refresh)
            else:
                action()

        def callback():
            nonlocal pending
            if pending is None:
                pending=root.after(16,refresh)
    if repeat:
        top.__dict__.setdefault('_cw_show_tasks',[]).append(callback)
        if not preparing(top):callback()
    elif preparing(top):
        top.__dict__.setdefault('_cw_open_tasks',[]).append(callback)
    else:
        callback()


def show_page(top):
    if preparing(top):
        return top
    showing=top.state() in ('withdrawn','iconic')
    if showing:
        focus = getattr(top._root(), '_crownwatch_game_focus', None)
        if focus is None:
            top.deiconify()
        else:
            focus.reveal(top)
    top.lift()
    top._cw_warmed=False
    for callback in top.__dict__.pop('_cw_open_tasks',()):
        callback()
    if showing:
        for callback in top.__dict__.get('_cw_show_tasks',()):
            callback()
    return top


def schedule_child(top, key, callback):
    def children():
        ui=getattr(top._root(),'_crownwatch_ui',None)
        if ui is not None and hasattr(ui,'idle_work'):
            ui.warm_page(key,callback)
    when_opened(top,children)


def child_page(parent, key, create=False):
    pages = parent.__dict__.setdefault('_software_child_pages', {})
    old = pages.get(key)
    if old is not None and old.winfo_exists():
        return show_page(old)
    pages.pop(key, None)
    if not create:return None
    top = pages[key] = new_page(parent)
    appearance = getattr(getattr(top._root(), '_crownwatch_ui', None), 'appearance', None)
    if appearance is not None:
        appearance.register(top)
    def forget(event):
        if event.widget is top and pages.get(key) is top:pages.pop(key, None)
    top.bind('<Destroy>', forget, add='+')
    return top


def single_page(method):
    @wraps(method)
    def open_page(owner, *args, **kwargs):
        windows = owner.__dict__.setdefault('_software_pages', {})
        results = owner.__dict__.setdefault('_software_page_results', {})
        old = windows.get(method.__name__)
        if old is not None:
            try:
                if old.winfo_exists():
                    show_page(old)
                    if method.__name__=='open_diagnostics_window':
                        diagnostic=getattr(owner,'_troubleshooting_window',None)
                        if diagnostic is not None:diagnostic.set_reason(args[0] if args else kwargs.get('auto_triggered_reason'))
                    return results.get(method.__name__)
            except tk.TclError:pass
            windows.pop(method.__name__, None)
        before = set(owner.root.winfo_children())
        result = method(owner, *args, **kwargs)
        new = [child for child in owner.root.winfo_children()
               if child not in before and isinstance(child, tk.Toplevel)]
        top = result if isinstance(result, tk.Toplevel) else (new[0] if new else None)
        if top is not None:
            if preparing(top):
                top.withdraw()
                top._cw_warmed=True
            appearance = getattr(getattr(owner, '_crownwatch_ui', None), 'appearance', None)
            if appearance is not None:
                appearance.register(top)
            windows[method.__name__] = top
            results[method.__name__] = result
            def forget(event):
                if event.widget is top and windows.get(method.__name__) is top:
                    windows.pop(method.__name__, None)
                    results.pop(method.__name__, None)
            top.bind('<Destroy>', forget, add='+')
        return result
    return open_page


def install_single_pages(cls):
    for name in PAGES:
        method = getattr(cls, name, None)
        if callable(method):setattr(cls, name, single_page(method))
