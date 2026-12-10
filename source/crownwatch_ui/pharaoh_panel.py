"""The seven islands and their current native quest stages."""
import tkinter as tk

from pharaoh_campaign import ISLANDS

from .layout import GREEN, INK, INSET, LINE, MUTED, rgb_mix, text


class PharaohCampaignPanel:
    def __init__(self, parent, accent):
        self.accent = accent
        self.progress = None
        sheet = tk.Frame(parent, bg=INSET, highlightbackground=LINE, highlightthickness=1)
        sheet.pack(fill='x', padx=11, pady=8)
        self.headline = text(sheet, '进入法老之地的存档后显示任务进度', fg=MUTED, size=13,
                             padx=10, pady=8)
        self.headline.pack(fill='x')
        self.rows = []
        for index, (name, _) in enumerate(ISLANDS, 1):
            tk.Frame(sheet, bg=LINE, height=1).pack(fill='x', padx=9)
            row = tk.Frame(sheet, bg=INSET)
            row.pack(fill='x')
            row.columnconfigure(2, weight=1)
            rail = tk.Frame(row, bg=INSET, width=2)
            rail.grid(row=0, column=0, sticky='ns', padx=(6, 5))
            title = text(row, f'第 {index} 岛 · {name}', fg=INK, size=14, padx=4, pady=4)
            title.grid(row=0, column=1, sticky='w')
            stage = text(row, '—', fg=MUTED, size=13, padx=10)
            stage.grid(row=0, column=2, sticky='e')
            self.rows.append((row, rail, title, stage))

    def present(self, progress):
        if progress == self.progress:
            return
        self.progress = progress
        self.headline.configure(text=f'当前在第 {progress.island + 1} 岛' if progress else
                                '进入法老之地的存档后显示任务进度',
                                fg=self.accent if progress else MUTED)
        for index, (row, rail, title, stage) in enumerate(self.rows):
            current = progress is not None and progress.island == index
            state = progress.quests[index] if progress is not None else None
            completed = bool(state and state[1])
            fill = rgb_mix(INSET, self.accent, .11) if current else INSET
            row.configure(bg=fill)
            rail.configure(bg=self.accent if current else fill)
            title.configure(bg=fill, fg=self.accent if current else INK)
            stage.configure(text=progress.label(index) if progress else '—', bg=fill,
                            fg=GREEN if completed else INK if current and state is not None else MUTED)
