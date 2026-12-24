"""Non-activating confirmation for an exact, short-lived wallet quote."""
from time import monotonic
from math import ceil

import win32gui
import cwmodel as tk
from wallet_modes import MODES

W, H = 312, 120
LIFETIME = 20


def current(owner, quote):
    game = owner.hooker
    if not game.h_process or not owner.running or getattr(owner, '_memory_sampling_paused', False):
        return None
    generation = (game.pid, getattr(game, '_process_generation', 0),
                  getattr(game, '_scene_generation', 0), getattr(game, '_feature_epoch', 0))
    if generation != quote.scope[:4]:
        return None
    rect = game.get_game_window_rect()
    if rect and rect[0] and rect[0] == win32gui.GetForegroundWindow():
        return rect
    return None


class WalletPrompt:
    def __init__(self, owner, quote, accept):
        self.owner, self.quote, self.accept = owner, quote, accept
        self.top = top = tk.Toplevel(owner.root)
        top._advisor_interactive = top._display_layer = True
        top.withdraw()
        top.overrideredirect(True)
        top.attributes('-topmost', True)
        self.art = c = tk.Canvas(top, width=W, height=H, bd=0, highlightthickness=0, takefocus=False)
        c.pack(fill='both', expand=True)
        c.bind('<Button-1>', self.press)
        c.bind('<ButtonRelease-1>', self.release)
        c.bind('<Button-3>', lambda _: self.close())
        self.down = self.rect = None
        self.expires = monotonic() + LIFETIME
        self.seconds = None
        self.draw()
        top.winfo_id()  # allocate the Win32 NOACTIVATE surface before showing it

    def draw(self):
        q, c = self.quote, self.art
        player, amount, keep = q.deposits[0]
        c.create_rectangle(0, 0, W-1, H-1, fill='#101d2c', outline='#ba9253')
        c.create_rectangle(4, 4, W-5, H-5, outline='#314152', fill='#132233')
        def label(x, y, text, color, px=14, anchor='w'):
            return c.create_text(x, y, text=text, fill=color, anchor=anchor, font=('Microsoft YaHei', -px, 'bold'))
        label(16, 20, MODES[q.previous]+'  →  '+MODES[q.target], '#ffda91', 15)
        self.timer = label(W-16, 20, '', '#b5c6d6', 12, 'e')
        label(16, 46, f'P{player}  转存 {amount} 枚金币，钱袋保留 {keep} 枚', '#ffffff')
        label(16, 67, f'国库  {q.bank[2]:,}  →  {q.bank[2]+amount:,}', '#b7d5df', 13)
        c.create_rectangle(15, 82, 104, 109, fill='#2a4056', outline='#53657a')
        label(60, 95, '取消', '#f2f6fd', 14, 'center')
        c.create_rectangle(112, 82, W-16, 109, fill='#f4bd65', outline='#ffe2a3')
        label(204, 95, '确认转存并切换', '#2d210e', 14, 'center')

    def show(self):
        self.owner._wallet_prompt = self
        self.tick()

    def tick(self):
        if self.owner._wallet_prompt is not self:
            return
        rect = current(self.owner, self.quote)
        remaining = self.expires - monotonic()
        if not rect or remaining <= 0 or rect[3] < W or rect[4] < H:
            self.close()
            return
        seconds = ceil(remaining)
        if seconds != self.seconds:
            self.art.itemconfigure(self.timer, text=f'{seconds}s')
            self.seconds = seconds
            if self.rect == rect:
                self.top._surface.draw()
        if self.rect != rect:
            _, x, y, width, height = rect
            self.top.withdraw()
            self.top.geometry(f'{W}x{H}+{x+(width-W)//2}+{y+min(max(44,height//9),height-H)}')
            self.top.deiconify()
            self.rect = rect
        self.owner.root.after(160, self.tick)

    @staticmethod
    def hit(event):
        if 82 <= event.y <= 109:
            if 112 <= event.x <= W-16:
                return 'accept'
            if 15 <= event.x <= 104:
                return 'cancel'
        return None

    def press(self, event):
        self.down = self.hit(event)

    def release(self, event):
        action, self.down = self.down, None
        if not action or self.hit(event) != action or self.owner._wallet_prompt is not self:
            return
        confirmed = (action == 'accept' and monotonic() < self.expires
                     and current(self.owner, self.quote) == self.rect)
        self.close()
        if confirmed:
            self.accept()

    def close(self):
        if self.owner._wallet_prompt is self:
            self.owner._wallet_prompt = None
            self.top.destroy()
