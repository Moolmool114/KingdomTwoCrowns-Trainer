"""The AI conversation and its explicitly attached check result."""
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.parse import urlsplit

from game_adaptation_chat import TOOL_NAMES, TURN_LIMIT, ask_about_adaptation
from ui_language import current_language, tr
from .chat_transcript import ChatTranscript, ReplyWait
from .detail_widgets import Flow, watch
from .layout import BLUE, GOLD, INK, INSET, LINE, MUTED, bind_wrap, face
from .modal_shell import Panel, action, text


TOOL_LABELS = {'read_check': '检查结果', 'find_feature': '接口详情', 'read_help': '使用说明',
               'read_plugin_api': '插件接口', 'draft_plugin': '插件定义'}
WELCOME = '想知道哪里没通过，或者怎么换回原来的规则？可以直接问我。'


class AdaptationAssistant:
    def __init__(self, tool, parent):
        self.tool = tool
        self.record = None
        self.destination = None
        self.permission = None
        self.turns = []
        self.pending = ''
        self.proposal = None

        panel = Panel(parent, 'AI 助手', BLUE, 'book')
        panel.pack(fill='both', expand=True)
        panel.header.pack_forget()
        body = panel.content
        commands = tk.Frame(body, bg=body.cget('bg'))
        commands.pack(fill='x', pady=(0, 6))
        self.provider = text(commands, size=12, fg=MUTED)
        self.provider._software_text_scale_limit = 1.25
        self.provider.pack(side='right', padx=(6, 0))
        toolbar = Flow(commands, gap=6, refresh_on_text_change=True)
        toolbar._software_text_scale_limit = 1.25
        toolbar.pack(side='left', fill='x', expand=True)
        toolbar.add(action(toolbar, 'API 设置', tool.open_settings, accent=BLUE, symbol='controls'))
        self.new_button = action(toolbar, '新对话', self.new_conversation, accent=BLUE)
        toolbar.add(self.new_button)
        self.plugins_button = action(toolbar, '插件', tool.open_plugins, accent=BLUE, symbol='panels')
        toolbar.add(self.plugins_button)
        for item in toolbar.controls:
            item.configure(pady=4, padx=8)

        self.record_slot = tk.Frame(body, bg=body.cget('bg'))
        self.record_slot._software_text_scale_limit = 1.25
        self.record_slot.pack(fill='x', pady=(0, 6))
        self.record_copy = tk.Frame(self.record_slot, bg=body.cget('bg'))
        self.record_label = text(self.record_copy, '', fg=MUTED, size=12, justify='left')
        bind_wrap(self.record_label, self.record_copy, 2)
        self.record_label.pack(fill='x')
        self.record_actions = tk.Frame(self.record_slot, bg=body.cget('bg'))
        self.record_actions._software_text_scale_limit = 1.25
        self.add_record = action(self.record_actions, '带上最近的检查', self.attach_latest, accent=BLUE)
        self.remove_record = action(self.record_actions, '移除', lambda: self.attach(None), accent=BLUE)
        self.view_record = action(self.record_actions, '查看记录', self.open_record, accent=BLUE)
        self.adapt = tool.add_job_button(self.record_actions, '用 AI 查找', tool.start_ai,
                                        accent=GOLD, primary=True)
        for item in (self.add_record, self.remove_record, self.view_record, self.adapt):
            item.configure(pady=3, padx=8)

        thread = tk.Frame(body, bg=INSET)
        self.transcript = tk.Text(thread, height=3, width=1, wrap='word', state='disabled', takefocus=True,
                                  bg=INSET, fg=INK, font=face(13), padx=12, pady=9, relief='flat', bd=0,
                                  highlightbackground=LINE, highlightcolor=BLUE, highlightthickness=1)
        bar = ttk.Scrollbar(thread, orient='vertical', command=self.transcript.yview,
                            style='Crownwatch.Vertical.TScrollbar')
        bar.pack(side='right', fill='y')
        self.transcript.pack(side='left', fill='both', expand=True)
        self.transcript.configure(yscrollcommand=bar.set)
        self.conversation = ChatTranscript(self.transcript)
        lower = tk.Frame(body, bg=body.cget('bg'))
        lower.pack(side='bottom', fill='x')
        wait = tk.Frame(lower, bg=lower.cget('bg'))
        wait.pack(fill='x')
        self.wait = ReplyWait(wait)
        self.preview_button = action(lower, '查看插件', lambda: tool.open_plugins(self.proposal), accent=GOLD)
        self.preview_button._software_text_scale_limit = 1.25

        composer = tk.Frame(lower, bg=lower.cget('bg'))
        composer.pack(fill='x', pady=(7, 0))
        prompt = text(composer, '问 AI', fg=MUTED, size=12)
        prompt._software_text_scale_limit = 1.25
        prompt.pack(anchor='w', pady=(0, 3))
        self.draft = tk.Text(composer, height=2, width=1, wrap='word', bg=INSET, fg=INK, insertbackground=BLUE,
                             font=face(13), padx=7, pady=5, relief='flat', bd=0, undo=True,
                             highlightbackground=LINE, highlightcolor=BLUE, highlightthickness=1)
        self.draft.bind('<Control-Return>', self.send)
        self.send_button = tool.add_job_button(composer, '发送', self.send, accent=GOLD, primary=True, symbol='forward')
        self.send_button._software_text_scale_limit = 1.5
        self.send_button.pack(side='right', padx=(6, 0), pady=(0, 2))
        self.draft.pack(side='left', fill='both', expand=True)

        notice = text(lower, '', fg=INK, size=12, justify='left', textvariable=tool.messages['assistant'])
        notice._software_text_scale_limit = 1.35
        bind_wrap(notice, lower, 3)

        def show_notice(*_):
            if tool.messages['assistant'].get():
                notice.pack(fill='x', pady=(5, 0))
            else:
                notice.pack_forget()

        watch(tool.messages['assistant'], notice, show_notice)
        thread.pack(fill='both', expand=True)
        body.bind('<Configure>', self.fit)
        self.render_thread()

    def fit(self, event):
        lines = 1 if event.height < 365 else 2
        if int(self.draft.cget('height')) != lines:
            self.draft.configure(height=lines)

    def attach_latest(self):
        self.attach(self.tool.latest)

    def attach(self, record):
        self.record = record
        self.refresh_context()

    def open_record(self):
        if self.record:
            self.tool.open_history_record(self.record)

    def refresh_context(self):
        if self.record:
            caption = tr('带上的检查结果 · {}').format(self.tool.record_caption(self.record))
            self.record_label.configure(text=caption)
        else:
            self.record_copy.pack_forget()

        controls = (
            (self.view_record, bool(self.record)),
            (self.remove_record, bool(self.record)),
            (self.adapt, bool(self.record and self.tool.can_try_ai(self.record))),
            (self.add_record, bool(self.tool.latest and not self.record)),
        )
        buttons = [button for button, visible in controls if visible]
        pack = tuple(getattr(button, '_rim', button) for button in buttons)
        if tuple(self.record_actions.pack_slaves()) != pack:
            for button, _ in controls:
                button.pack_forget()
            for button in buttons:
                button.pack(side='left', padx=(0, 6))
        if buttons:
            if not self.record_actions.winfo_manager():
                self.record_actions.pack(side='right', padx=(6, 0))
        else:
            self.record_actions.pack_forget()
        if self.record and not self.record_copy.winfo_manager():
            self.record_copy.pack(side='left', fill='x', expand=True)

    def open(self):
        self.refresh_context()
        self.conversation.styles()
        self.provider.configure(text=self.tool.provider.get() if self.tool.key.get().strip() else '先设置 API')
        self.draft.focus_set()

    def new_conversation(self):
        if self.pending:
            return
        self.turns.clear()
        self.destination = self.permission = None
        self.clear_proposal()
        self.draft.delete('1.0', tk.END)
        self.tool.messages['assistant'].set('')
        self.render_thread()
        self.draft.focus_set()

    def clear_proposal(self):
        self.proposal = None
        self.preview_button.pack_forget()

    def render_thread(self):
        self.conversation.reset(tr(WELCOME))
        for question, reply, lookups in self.turns:
            self.conversation.user(question)
            self.render_reply(reply, lookups)
        if self.pending:
            self.conversation.user(self.pending)

    def render_reply(self, reply, lookups):
        caption = tr('已查阅 {}').format(' · '.join(tr(TOOL_LABELS[name]) for name in lookups)) if lookups else ''
        self.conversation.reply(reply, caption, TURN_LIMIT)

    def send(self, _event=None):
        if self.tool.job is not None:
            return 'break'
        message = self.tool.messages['assistant']
        question = self.draft.get('1.0', 'end-1c')
        if not question.strip():
            self.draft.focus_set()
            return 'break'
        try:
            api = self.tool.api_access()
        except ValueError as error:
            self.tool.open_settings(str(error))
            return 'break'
        if api['key'] in question:
            message.set('密钥请填在 API 设置里。')
            return 'break'

        endpoint = api['endpoint']
        use_tools = self.tool.plugins.host.tools(TOOL_NAMES) if self.tool.use_tools.get() else ()
        permission = endpoint, (self.record or {}).get('id'), use_tools
        if self.permission != permission:
            host = urlsplit(endpoint).netloc
            disclosure = ('会把你的提问、最近的对话和带上的检查结果发给 {}。服务商可能收取 API 费用。'
                          if self.record else '会把你的提问和最近的对话发给 {}。服务商可能收取 API 费用。')
            if not messagebox.askyesno(tr('发送给 AI'), tr(disclosure).format(host), parent=self.tool.top):
                return 'break'
            self.permission = permission
        if self.destination != endpoint:
            self.turns.clear()
            self.destination = endpoint
            self.conversation.reset(tr(WELCOME))
        summary, rows = self.tool.chat_context(self.record, 'find_feature' in use_tools)
        history = [(earlier, reply) for earlier, reply, _ in self.turns]
        language = current_language()
        self.pending = question
        self.draft.delete('1.0', tk.END)
        self.draft.configure(state='disabled')
        self.conversation.user(question)
        self.wait.show()

        def finished(response):
            reply, lookups, proposal = response
            self.turns.append((question, reply, lookups))
            del self.turns[:-TURN_LIMIT]
            if proposal:
                self.proposal = proposal
                self.preview_button.pack(anchor='w', pady=(6, 0), before=self.draft.master)
            self.render_reply(reply, lookups)
            self.finish_turn(clear=True)

        self.tool.submit('assistant',
                         lambda: ask_about_adaptation(question, history, summary, **api, language=language,
                                                      tools=use_tools, rows=rows),
                         '', finished, failed=self.finish_turn)
        return 'break'

    def finish_turn(self, *, clear=False):
        sent = self.pending
        self.pending = ''
        self.wait.hide()
        self.draft.configure(state='normal')
        if not clear:
            self.draft.insert('1.0', sent)
            self.conversation.cancel(tr(WELCOME))
        if self.tool.view == 'assistant':
            self.draft.focus_set()

    def paint_buttons(self, ready):
        for button in (self.new_button, self.adapt, self.add_record, self.remove_record):
            button.configure(state='normal' if ready else 'disabled')
