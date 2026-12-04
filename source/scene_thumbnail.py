"""Read-only, window-scoped real scenery atlas; never creates Unity objects."""
import ctypes
from ctypes import wintypes
import logging
import math
import os
import threading
import time
from PIL import Image, ImageDraw, ImageStat

log = logging.getLogger('KingdomTrainer')


def capture_game_window(pid, diagnostics=None, viewport=None):
    """Capture the game's own client DC, excluding other desktop windows."""
    if os.name != 'nt':
        return None
    def failed(reason, **facts):
        if diagnostics is not None: diagnostics.update(reason=reason,**facts)
        return None
    # windll caches function objects globally. Assigning GetClientRect.argtypes
    # there breaks the HUD's independently declared RECT and stops its timer.
    # Private loader instances keep capture signatures isolated from the UI.
    user = ctypes.WinDLL('user32', use_last_error=True)
    gdi = ctypes.WinDLL('gdi32', use_last_error=True)
    dwm = ctypes.WinDLL('dwmapi', use_last_error=True)
    user.GetDC.argtypes = [wintypes.HWND]; user.GetDC.restype = wintypes.HDC
    user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]; gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]; gdi.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]; gdi.SelectObject.restype = wintypes.HANDLE
    gdi.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.DWORD)]
    user.GetClientRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.POINT)]
    user.GetWindowRect.argtypes=[wintypes.HWND,ctypes.POINTER(wintypes.RECT)]
    user.GetWindowLongW.argtypes=[wintypes.HWND,ctypes.c_int]
    user.IsWindowVisible.argtypes=[wintypes.HWND]
    user.IsIconic.argtypes=[wintypes.HWND]
    dwm.DwmGetWindowAttribute.argtypes=[wintypes.HWND,wintypes.DWORD,ctypes.c_void_p,wintypes.DWORD]
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes=[callback_type,wintypes.LPARAM]
    @callback_type
    def find(hwnd, unused):
        window_pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
        if window_pid.value == pid and user.IsWindowVisible(hwnd) and not user.IsIconic(hwnd):
            rect = wintypes.RECT()
            user.GetClientRect(hwnd, ctypes.byref(rect))
            if rect.right >= 320 and rect.bottom >= 200:
                found.append((hwnd, rect.right, rect.bottom))
        return True
    user.EnumWindows(find, 0)
    if not found:
        return failed('window_hidden')
    hwnd, w, h = max(found, key=lambda item:item[1]*item[2])
    if w > 8192 or h > 8192:
        return failed('window_size',width=w,height=h)
    vx,vy,vw,vh=viewport or (0.,0.,1.,1.)
    if not all(math.isfinite(v) for v in (vx,vy,vw,vh)) or min(vx,vy)<0 or min(vw,vh)<=0 or vx+vw>1.001 or vy+vh>1.001:
        return failed('viewport_invalid')
    region_left,region_right=round(w*vx),round(w*(vx+vw))
    region_width=region_right-region_left
    region_top,region_bottom=round(h*(vy+vh*.20)),round(h*(vy+vh*.70))
    region_height=region_bottom-region_top
    # A game on another monitor may stay visible while the trainer has focus.
    # Check only the sampled region. A taskbar touching the bottom of the game
    # cannot obstruct this middle strip and must not block the entire capture.
    origin = wintypes.POINT(0,0)
    user.ClientToScreen(hwnd,ctypes.byref(origin))
    blocked = []
    @callback_type
    def occlusion(other, unused):
        if other == hwnd:
            return False
        if user.IsWindowVisible(other) and not user.IsIconic(other):
            cloaked=wintypes.DWORD()
            try:
                if dwm.DwmGetWindowAttribute(other,14,ctypes.byref(cloaked),4)==0 and cloaked.value:
                    return True
            except OSError:pass
            style = user.GetWindowLongW(other,-20)
            if style & 0x80000 and style & 0x20:  # Our layered, click-through HUD.
                return True
            rect = wintypes.RECT()
            user.GetWindowRect(other,ctypes.byref(rect))
            if max(rect.left,origin.x+region_left) < min(rect.right,origin.x+region_right) and max(rect.top,origin.y+region_top) < min(rect.bottom,origin.y+region_bottom):
                blocked.append(other)
        return True
    user.EnumWindows(occlusion,0)
    if blocked:
        return failed('occluded',count=len(blocked),width=w,height=h)
    factor=min(640/region_width,200/region_height)
    out_w,out_h=max(1,round(region_width*factor)),max(1,round(region_height*factor))
    source = user.GetDC(hwnd)
    target = bitmap = previous = desktop = None
    try:
        target = gdi.CreateCompatibleDC(source)
        bitmap = gdi.CreateCompatibleBitmap(source, out_w, out_h)
        if not (source and target and bitmap):
            return failed('capture_resources',error=ctypes.get_last_error())
        gdi.StretchBlt.argtypes = [wintypes.HDC,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,
                                  wintypes.HDC,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_int,wintypes.DWORD]
        gdi.SetStretchBltMode.argtypes=[wintypes.HDC,ctypes.c_int]
        gdi.SetStretchBltMode(target,3)
        class Header(ctypes.Structure):
            _fields_ = [('size',wintypes.DWORD),('width',wintypes.LONG),('height',wintypes.LONG),
                ('planes',wintypes.WORD),('bits',wintypes.WORD),('compression',wintypes.DWORD),
                ('image_size',wintypes.DWORD),('x',wintypes.LONG),('y',wintypes.LONG),
                ('colors',wintypes.DWORD),('important',wintypes.DWORD)]
        header = Header(40,out_w,-out_h,1,32,0,0,0,0,0,0)
        pixels = ctypes.create_string_buffer(out_w*out_h*4)
        gdi.GetDIBits.argtypes = [wintypes.HDC,wintypes.HBITMAP,wintypes.UINT,wintypes.UINT,
            ctypes.c_void_p,ctypes.c_void_p,wintypes.UINT]
        def read_pixels(dc,x,y):
            old=gdi.SelectObject(target,bitmap)
            try:
                # No CAPTUREBLT: do not explicitly include layered HUD windows.
                copied=gdi.StretchBlt(target,0,0,out_w,out_h,dc,x,y,region_width,region_height,0x00CC0020)
            finally:
                gdi.SelectObject(target,old)
            if not copied: return failed('pixel_copy',error=ctypes.get_last_error())
            if gdi.GetDIBits(target,bitmap,0,out_h,pixels,ctypes.byref(header),0)!=out_h:
                return failed('pixel_read',error=ctypes.get_last_error())
            frame=Image.frombuffer('RGB',(out_w,out_h),pixels,'raw','BGRX',0,1)
            return frame if max(ImageStat.Stat(frame).stddev)>=1.5 else failed('uniform_frame')

        image=read_pixels(source,region_left,region_top)
        method='client'
        if image is None:
            # Direct3D windows may return a blank client DC. Read only the same
            # already-checked visible game strip from the composed display;
            # never allocate/copy the surrounding desktop or another window.
            desktop=user.GetDC(None)
            if desktop:
                image=read_pixels(desktop,origin.x+region_left,origin.y+region_top)
                method='visible_game_region'
        if image is not None and diagnostics is not None:
            diagnostics.clear();diagnostics.update(method=method,width=w,height=h)
        return image
    finally:
        if previous and target: gdi.SelectObject(target, previous)
        if bitmap: gdi.DeleteObject(bitmap)
        if target: gdi.DeleteDC(target)
        if source: user.ReleaseDC(hwnd, source)
        if desktop: user.ReleaseDC(None, desktop)


class WorldSceneAtlas:
    """A bounded in-memory panorama of areas actually seen in this scene."""
    def __init__(self, capture=capture_game_window):
        self.capture = capture
        self.scope = None
        self.viewport = None
        self.layout = None
        self.capture_turn = 0
        self.image = None
        self.coverage = None
        self.revision = 0
        self.generation = 0
        self.due = 0
        self.busy = False
        self.lock = threading.Lock()
        self.note = '回到游戏画面后开始采集 · 未经过区域留空'

    def reset(self, scope):
        with self.lock:
            self.generation += 1
            self.scope = scope
            self.viewport = None
            self.layout = None
            self.capture_turn = 0
            self.image = Image.new('RGB',(2048,96),'#111C23') if scope else None
            self.coverage = Image.new('L',(2048,1)) if scope else None
            self.revision += 1
            self.due = 0
            self.note = '回到游戏画面后开始采集 · 未经过区域留空'

    def update(self, scope, bounds, camera_x, camera_width, pid,projection=None,viewport=None,layout=None):
        capture_layout=layout if layout is not None else viewport
        if scope != self.scope or capture_layout != self.layout:
            self.reset(scope)
            self.layout=capture_layout
        self.viewport=viewport
        if not scope or not bounds or not all(isinstance(x,(int,float)) and math.isfinite(x)
                for x in (camera_x,camera_width)) or camera_width <= 0:
            return
        now = time.monotonic()
        if now < self.due or self.busy:
            return
        self.due, self.busy = now+1.0, True
        generation = self.generation
        def work():
            started = time.perf_counter()
            try:
                with self.lock:
                    if generation != self.generation or scope != self.scope:return
                before=projection() if projection else (scope,camera_x,camera_width)
                if not before or before[0]!=scope:return
                with self.lock:
                    if generation != self.generation or scope != self.scope:return
                diagnostics={}
                frame = self.capture(pid,diagnostics,viewport) if self.capture is capture_game_window else self.capture(pid)
                after=projection() if projection else before
                with self.lock:
                    if generation != self.generation or scope != self.scope or not after or after[0]!=scope:
                        return
                    if frame is None:
                        reason=diagnostics.get('reason','unavailable')
                        self.note = {
                            'window_hidden':'游戏窗口未显示 · 恢复游戏后继续采集',
                            'occluded':'游戏画面被窗口遮挡 · 移开遮挡窗口后继续采集',
                            'uniform_frame':'当前显示方式无法读取画面 · 请尝试游戏窗口化',
                        }.get(reason,'暂时无法读取画面 · 稍后重试，可切换其他样式')
                        if reason!=getattr(self,'_last_wait_reason',None):
                            log.info('[SCENE_CAPTURE_WAIT] %s',diagnostics)
                            self._last_wait_reason=reason
                        return
                    if len(before)>3 and (before[3]!=viewport or after[3]!=viewport):return
                    if any(v is None or not math.isfinite(v) for v in before[1:3]+after[1:3]) or before[2]<=0:
                        return
                    if abs(before[1]-after[1])>before[2]*.025 or abs(before[2]-after[2])>before[2]*.025:
                        self.note='镜头移动较快 · 稳定后继续采集'
                        return
                    lo,hi = bounds
                    center=(before[1]+after[1])/2
                    left,right = center-before[2]/2,center+before[2]/2
                    view_width=before[2]
                    a,b = max(lo,left),min(hi,right)
                    if a >= b or hi <= lo:
                        return
                    # One uniform world scale; crop both edges when outside island bounds.
                    frame = frame.crop((round((a-left)/view_width*frame.width),0,
                                        round((b-left)/view_width*frame.width),frame.height))
                    x1,x2 = round((a-lo)/(hi-lo)*2048),round((b-lo)/(hi-lo)*2048)
                    if x2 <= x1 or frame.width <= 0:
                        return
                    new = self.image.copy()
                    new.paste(frame.resize((x2-x1,96),Image.Resampling.BILINEAR),(x1,0))
                    self.image = new
                    ImageDraw.Draw(self.coverage).rectangle((x1,0,x2-1,0),fill=255)
                    percent = round(sum(self.coverage.getdata())/255/2048*100)
                    self.note = f'实景已采集 {percent}% · 灰色区域尚未经过'
                    self._last_wait_reason=None
                    self.revision += 1
                if self.revision==2 or self.revision % 15 == 0:
                    log.info('[SCENE_CAPTURE] revision=%d elapsed_ms=%.2f coverage=%d%% method=%s',
                             self.revision,(time.perf_counter()-started)*1000,percent,diagnostics.get('method','custom'))
            except Exception:
                log.exception('[SCENE_CAPTURE_FAILED]')
                with self.lock:
                    if generation == self.generation:
                        self.note = '此显示模式暂不可采集 · 可切换其他地图样式'
            finally:
                self.busy = False
        threading.Thread(target=work,name='SceneryCapture',daemon=True).start()
        self.capture_turn += 1
        return True

    def snapshot(self):
        with self.lock:
            return {'_scene_image':self.image,'scene_revision':self.revision,'scene_note':self.note}
