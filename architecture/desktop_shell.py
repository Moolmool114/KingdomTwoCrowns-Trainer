"""Crownwatch desktop shell."""
from __future__ import annotations

import ctypes
import webbrowser
from pathlib import Path
import webview


DIST_INDEX = Path(__file__).resolve().parent / "frontend" / "dist" / "index.html"

# Win32 Hit-Test constants for native frameless window dragging & 8-edge resizing
_WM_NCLBUTTONDOWN = 0x00A1
_HTCAPTION = 2
_MIN_SIZE = (760, 560)
_RESIZE_HT = {
    "w": 10,   # HTLEFT
    "e": 11,   # HTRIGHT
    "n": 12,   # HTTOP
    "nw": 13,  # HTTOPLEFT
    "ne": 14,  # HTTOPRIGHT
    "s": 15,   # HTBOTTOM
    "sw": 16,  # HTBOTTOMLEFT
    "se": 17,  # HTBOTTOMRIGHT
}

_ALLOWED_URL_PREFIXES = (
    "https://space.bilibili.com/",
    "https://www.bilibili.com/",
    "https://github.com/Moolmool114/",
    "https://gitee.com/kingdom_two_crowns/",
)


class _MARGINS(ctypes.Structure):
    _fields_ = [
        ("cxLeftWidth", ctypes.c_int),
        ("cxRightWidth", ctypes.c_int),
        ("cyTopHeight", ctypes.c_int),
        ("cyBottomHeight", ctypes.c_int),
    ]


def _apply_dwm_material(hwnd: int, mode: str) -> None:
    """Use rounded corners on an opaque WebView2 host."""
    if not hwnd:
        return
    try:
        dwmapi = ctypes.windll.dwmapi
        set_attr = dwmapi.DwmSetWindowAttribute
        set_attr.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        set_attr.restype = ctypes.c_long

        # DWMWA_WINDOW_CORNER_PREFERENCE = 33 -> 2 (DWMWCP_ROUND)
        set_attr(ctypes.c_void_p(hwnd), 33, ctypes.byref(ctypes.c_int(2)), 4)

        if mode == "light":
            margins = _MARGINS(1, 1, 1, 1)
            dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))
            set_attr(ctypes.c_void_p(hwnd), 20, ctypes.byref(ctypes.c_int(0)), 4)
            set_attr(ctypes.c_void_p(hwnd), 38, ctypes.byref(ctypes.c_int(1)), 4)
        else:  # classic dark
            margins = _MARGINS(1, 1, 1, 1)
            dwmapi.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(margins))
            set_attr(ctypes.c_void_p(hwnd), 20, ctypes.byref(ctypes.c_int(1)), 4)
            set_attr(ctypes.c_void_p(hwnd), 38, ctypes.byref(ctypes.c_int(1)), 4)
    except Exception:
        pass


class CrownwatchBridge:
    """暴露给前端 window.pywebview.api 的 Python 桥接层（内部字段均以 `_` 开头防内省死锁）。"""

    def __init__(self):
        self._window: webview.Window | None = None
        self._hwnd: int = 0
        self._minimum = _MIN_SIZE
        self._resize_gesture = None
        self._appearance: str = "light"
        self._engine = None
        self._finished = False

    def _start_engine(self):
        from native_process import NativeProcess
        import sys
        if not self._hwnd:
            self._capture_hwnd_on_ui_thread()
        self._engine = NativeProcess(shell_hwnd=self._hwnd, on_controller=self._controller, sample='--sample' in sys.argv, on_exit=self._exited)

    def _controller(self, pair):
        import json
        if self._finished or not self._hwnd or ctypes.windll.user32.GetForegroundWindow()!=self._hwnd:
            return
        try:
            self._window.run_js("window.dispatchEvent(new CustomEvent('crownwatch-pad',{detail:"+json.dumps(pair)+"}))")
        except (webview.errors.WebViewException,webview.errors.JavascriptException,RuntimeError):
            pass

    def _exited(self, code):
        self._finished = True
        if self._window and code == 0:
            from threading import Timer
            # Permit the final async WebView reply to settle before WebView2 disposal.
            Timer(.75,self._window.destroy).start()

    def _closing(self):
        if self._finished or not self._engine:
            return True
        from threading import Thread
        Thread(target=self.close_window, daemon=True).start()
        return False

    def native_call(self, method, data=None):
        if not self._engine:
            return {'pending':True}
        if method not in ('state','typing','workspace_key','control','dialog_close','read_end','original','tab','fold',
                          'fold_all','theme','layout','tool','material','system_appearance','scale','close','jump','arrange','catalogue','command','viewport'):
            return {'accepted':False}
        if data is not None and not isinstance(data,dict):
            return {'accepted':False}
        return self._engine.request(method, data or {}, wait=1.2 if method!='state' else 3.)

    def _bind_window(self, window: webview.Window):
        self._window = window

    def _bind_webview_lifetime(self, form):
        """WinForms may restore without activation (HUD button over fullscreen).
        Visibility belongs to the child WebView, not to keyboard focus.
        """
        from System import Action
        from System.Windows.Forms import FormWindowState

        def bind():
            if form.IsDisposed or getattr(self, '_view_bound', False):
                return
            view = form.browser.web_view
            self._view_bound = True
            hidden = False

            def restore():
                if self._finished or form.IsDisposed or view.IsDisposed or hidden:
                    return
                # Let WinForms finish docking after WM_SIZE, including maximized restores.
                view.Bounds = form.ClientRectangle
                view.Visible = True
                view.Invalidate(True)
                if view.CoreWebView2 is not None:
                    view.CoreWebView2.ExecuteScriptAsync("window.dispatchEvent(new Event('cw-window-state'))")

            def resized(sender, event):
                nonlocal hidden
                minimized = form.WindowState == FormWindowState.Minimized
                if minimized == hidden or view.IsDisposed:
                    return
                hidden = minimized
                if hidden:
                    view.Visible = False
                else:
                    form.BeginInvoke(Action(restore))

            form.Resize += resized
            resized(form, None)

        form.BeginInvoke(Action(bind))

    def _capture_hwnd_on_ui_thread(self):
        try:
            from webview.platforms import winforms as wf

            form = wf.BrowserView.instances.get(self._window.uid) if self._window else None
            if form is not None:
                self._hwnd = int(form.Handle.ToInt64())
                self._minimum = (max(_MIN_SIZE[0], int(form.MinimumSize.Width)),
                                 max(_MIN_SIZE[1], int(form.MinimumSize.Height)))
                _apply_dwm_material(self._hwnd, self._appearance)
                self._bind_webview_lifetime(form)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Could not bind WebView window lifecycle")

    # --- Thread-Safe Native Win32 Frameless Window Controls ---
    def preview_mode(self):
        import sys
        return '--sample' in sys.argv

    def move_caption(self, token, dx, dy, anchor, top):
        """Apply deltas from the first frame. Relative anchors survive WebView zoom."""
        from ctypes import wintypes
        if not self._hwnd or not all(type(n) is int and abs(n)<100000 for n in (dx,dy,anchor,top)):
            return {'ok':False}
        hwnd=ctypes.c_void_p(self._hwnd)
        user=ctypes.windll.user32
        if getattr(self, '_gesture', None)!=token:
            rect=wintypes.RECT()
            if not user.GetWindowRect(hwnd,ctypes.byref(rect)):
                return {'ok':False}
            left,upper=rect.left,rect.top
            if user.IsZoomed(hwnd):
                ratio=max(0.,min(1.,anchor/10000))
                row=max(0.,min(1.,top/10000))
                old_width,old_height=rect.right-left,rect.bottom-upper
                user.ShowWindow(hwnd,9)
                if not user.GetWindowRect(hwnd,ctypes.byref(rect)):
                    return {'ok':False}
                left+=round((old_width-(rect.right-rect.left))*ratio)
                if row>.5:
                    upper+=round((old_height-(rect.bottom-rect.top))*row)
            self._gesture,self._origin=token,(left,upper)
        x,y=self._origin
        ok=user.SetWindowPos(hwnd,None,x+dx,y+dy,0,0,0x0015)
        return {'ok':bool(ok),'maximized':bool(user.IsZoomed(hwnd))}

    def resize_window(self, token: int, edge: str, dx: int, dy: int) -> dict:
        """Resize our own frameless host from the original rectangle of this drag."""
        from ctypes import wintypes
        if (not self._hwnd or type(token) is not int or not isinstance(edge, str)
                or edge not in _RESIZE_HT or not all(type(v) is int and abs(v)<100000 for v in (dx,dy))):
            return {'ok': False}
        user = ctypes.windll.user32
        hwnd = ctypes.c_void_p(self._hwnd)
        if user.IsZoomed(hwnd) or user.IsIconic(hwnd):
            self._resize_gesture = None
            return {'ok': False, 'maximized': bool(user.IsZoomed(hwnd))}
        if self._resize_gesture != (token, edge):
            rect = wintypes.RECT()
            if not user.GetWindowRect(hwnd, ctypes.byref(rect)):
                return {'ok': False}
            self._resize_origin = rect.left, rect.top, rect.right, rect.bottom
            self._resize_gesture = token, edge
        left, top, right, bottom = _resize_rect(self._resize_origin, edge, dx, dy, self._minimum)
        # Do not bring the window forward or change the focus of another app.
        ok = user.SetWindowPos(hwnd, None, left, top, right-left, bottom-top, 0x0014)
        return {'ok': bool(ok), 'maximized': False}

    def start_window_resize(self, edge: str) -> dict:
        """原生 Win32 8 方向无边框窗口边缘/四角自由拉伸缩放。"""
        ht = _RESIZE_HT.get(str(edge).lower())
        if self._hwnd and ht:
            try:
                user32 = ctypes.windll.user32
                if user32.IsZoomed(ctypes.c_void_p(self._hwnd)):
                    return {"ok": False, "maximized": True}
                user32.ReleaseCapture()
                user32.PostMessageW(ctypes.c_void_p(self._hwnd), _WM_NCLBUTTONDOWN, ht, 0)
            except Exception:
                pass
        return {"ok": True}

    def minimize_window(self) -> dict:
        if self._hwnd:
            try:
                # SW_MINIMIZE = 6
                ctypes.windll.user32.ShowWindow(ctypes.c_void_p(self._hwnd), 6)
                return {"ok": True}
            except Exception:
                pass
        if self._window is not None:
            self._window.minimize()
        return {"ok": True}

    def toggle_maximize(self) -> dict:
        if self._hwnd:
            try:
                user32 = ctypes.windll.user32
                zoomed = bool(user32.IsZoomed(ctypes.c_void_p(self._hwnd)))
                # SW_RESTORE = 9, SW_MAXIMIZE = 3
                user32.ShowWindow(ctypes.c_void_p(self._hwnd), 9 if zoomed else 3)
                return {"ok": True, "maximized": not zoomed}
            except Exception:
                pass
        return {"ok": False, "maximized": False}

    def is_window_maximized(self) -> dict:
        if self._hwnd:
            try:
                zoomed = bool(ctypes.windll.user32.IsZoomed(ctypes.c_void_p(self._hwnd)))
                return {"ok": True, "maximized": zoomed}
            except Exception:
                pass
        return {"ok": True, "maximized": False}

    def close_window(self) -> dict:
        if self._finished or self._engine is None:
            self._window.destroy()
            return {'ok':True}
        return self.native_call('close')

    def set_ontop(self, enabled: bool) -> dict:
        if self._hwnd:
            try:
                # HWND_TOPMOST = -1, HWND_NOTOPMOST = -2
                # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE = 0x0002 | 0x0001 | 0x0010 = 0x0013
                insert_after = ctypes.c_void_p(-1 if enabled else -2)
                ctypes.windll.user32.SetWindowPos(
                    ctypes.c_void_p(self._hwnd), insert_after, 0, 0, 0, 0, 0x0013
                )
                return {"ok": True, "ontop": bool(enabled)}
            except Exception:
                pass
        if self._window is not None:
            self._window.on_top = bool(enabled)
        return {"ok": True, "ontop": bool(enabled)}

    def open_external_url(self, url: str) -> dict:
        target = str(url or "").strip()
        if any(target.startswith(prefix) for prefix in _ALLOWED_URL_PREFIXES):
            try:
                webbrowser.open(target, new=2)
                return {"ok": True}
            except Exception:
                return {"ok": False}
        return {"ok": False}

    # --- Application State & Theme API ---
    def set_appearance(self, mode: str) -> dict:
        if mode not in ("classic", "glass", "light"):
            mode = "classic"
        self._appearance = mode
        if self._hwnd:
            _apply_dwm_material(self._hwnd, mode)
        labels = {
            "classic": "深邃夜间",
            "glass": "液态玻璃（应用内）",
            "light": "柔和日间",
        }
        return {"ok": True, "mode": mode, "message": f"[窗口材质已切换] {labels[mode]}"}

def _resize_rect(origin, edge, dx, dy, minimum):
    """Keep the opposite side fixed, also on a monitor left of the primary."""
    left, top, right, bottom = origin
    width, height = minimum
    if 'w' in edge:
        left = min(left+dx, right-width)
    elif 'e' in edge:
        right = max(right+dx, left+width)
    if 'n' in edge:
        top = min(top+dy, bottom-height)
    elif 's' in edge:
        bottom = max(bottom+dy, top+height)
    return left, top, right, bottom


def main():
    if not DIST_INDEX.exists():
        raise FileNotFoundError(
            f"未找到前端构建产物：{DIST_INDEX}，请先在 frontend 目录执行 npm run build"
        )
    bridge = CrownwatchBridge()
    window = webview.create_window(
        title="Crownwatch · Source Build",
        url=str(DIST_INDEX),
        js_api=bridge,
        width=1240,
        height=820,
        min_size=_MIN_SIZE,
        frameless=True,
        easy_drag=False,
        # The WinForms transparent host uses a colour key. WebView2 can
        # paint above it even where Windows hit testing sees a hole.
        transparent=False,
        background_color="#162033",
    )
    bridge._bind_window(window)
    window.events.shown += bridge._capture_hwnd_on_ui_thread
    window.events.closing += bridge._closing
    window.events.shown += bridge._start_engine
    webview.start(gui="edgechromium", http_server=True)
