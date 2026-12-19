"""First-use consent and release information. No game access or background work."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
from datetime import datetime, timezone
from math import pi, sin
from pathlib import Path
import os
import sys
import time
import webbrowser
import logging
import tkinter as tk
from tkinter import filedialog
from dialog_layout import ScrollDialog,GUIDE_REVISION,guide_required
from consent_records import ConsentStore,METHOD,digest,export_bundle
from ui_language import current_language,_english,tr,set_language
from crownwatch_ui.detail_widgets import mix

AGREEMENT_VERSION='2026-11-21.1'
AGREEMENT_TITLE='用户协议与免责声明'
DISCLAIMER_TITLE='免责声明与使用许可条款'
AUTHOR_NAME='如言陌雨'
AUTHOR_HOME='https://space.bilibili.com/310615592'
PHRASES={'zh':'已阅读且知晓软件免费并同意',
         'en':'I have read, understand this software is free, and agree.'}
BG='#12131A';FG='#E2E8F0';MUTED='#94A3B8';GOLD='#F5B800'
ALERT='#FFAA8A';READY='#8FD4AA'
SECTIONS=(
 ('免费发布',(
  '本工具由作者独立维护，面向玩家永久免费分享。',
  '首次确认后打开作者主页。',
  '请勿在闲鱼、淘宝、拼多多或付费群购买本工具。',
  '如果你已经付费购买，可保留订单和付款凭据，向交易平台申请退款或投诉。')),
 ('用户协议',(
  '作者及发布者署名为“如言陌雨”，B站 UID：310615592。',
  'Crownwatch 是《Kingdom Two Crowns》的独立辅助工具，与游戏官方无隶属或授权关系。',
  '官方发行包解压即可运行。发行内容遵循无恶意代码、无第三方推广软件捆绑的发布规范，程序启动时校验可执行文件的发行完整性签名。',
  '请在你有权使用的游戏环境中使用，并遵守适用规则及其他玩家的意愿。',
  '是否使用以及开启哪些辅助功能，由你自愿决定。请适度使用，避免滥用。',
  '辅助功能可能改变游戏原有的剧情体验、美术呈现和游玩节奏。如果你更喜欢原版体验，可以直接退出，继续游玩原版。',
  '本版本自有新增贡献采用 PolyForm Noncommercial 1.0.0，许可原文和范围见随包 LICENSE 与 LICENSE-SCOPE.md。',
  '历史有效授权继续保留；游戏内容及第三方组件的权利归各自权利人。')),
 ('数据与隐私',(
  '设置、存档记忆、回档点和运行日志保存在本机。',
  '启动时会查询版本与公告。反馈正文、截图和日志仅在你选择提交时上传。',
  '确认记录保存在本机，包含本页协议全文、版本、确认文字、软件版本、匿名安装编号和本机时间，可在本页导出，不自动上传。')),
 ('用户体验改善计划',(
  '推荐参加此自愿计划。闪退或异常时，简明诊断能帮助作者优先修复影响较大的问题，让你少花时间复现故障、整理日志和来回沟通。此选项默认关闭。',
  '勾选后，软件会在后台自动发送版本、异常类别和软件内部的函数位置。完整日志、存档、截图、路径和账号信息由你自行保管。可在「关于更新 → 诊断与反馈」随时关闭，并清除待发摘要。')),
 (DISCLAIMER_TITLE,(
  '使用前提示：请用户于下载、安装或使用本工具前仔细阅读本声明。用户下载、安装、复制或以其他方式使用本工具，即视为其已阅读、理解并同意接受本声明全部条款之约束。如用户不同意本声明任何内容，应立即退出、删除本工具并停止使用。',
  '本工具系由个人开发者出于技术学习、研究与交流之目的无偿制作并免费分享。开发者不收取任何费用，不具有任何商业目的，与任何游戏开发商、发行商、运营方或其他相关主体之间不存在关联、合作或授权关系。本工具不包含游戏本体及任何游戏资源，不提供游戏下载，不破解、不规避任何技术保护措施，仅供用户在本地单机、离线环境下个人使用。')),
 ('第一条 使用许可与范围',(
  '开发者授予用户一项有限的、非独占的、不可转让、不可再许可且可撤销的个人使用许可。用户仅可在本地单机、离线环境中，出于个人学习、研究及技术交流之目的使用本工具。',
  '未经开发者明确书面同意，用户不得将本工具用于任何商业目的，包括但不限于出售、出租、收费分发、付费整合、付费教程、网盘引流、捆绑销售，或以任何直接或间接方式换取经济利益。')),
 ('第二条 禁止行为',(
  '用户不得实施下列行为：',
  '1. 对本工具进行篡改、反向工程以外的非法修改、植入恶意代码，或将其与其他程序捆绑后冒名传播；',
  '2. 删除、遮蔽、篡改作者署名、版权标识或本声明；',
  '3. 未经开发者书面同意，将本工具或其衍生版本公开发布、转载、上传至应用商店、电商平台、公开论坛、社交媒体群组或其他公开渠道；',
  '4. 将本工具用于违法违规用途，或用于侵犯他人合法权益之用途。',
  '任何第三方未经授权修改、打包、倒卖、传播或滥用本工具所产生之全部后果，均由该第三方独立承担，与开发者无关。开发者保留依法追究其法律责任之权利。')),
 ('第三条 风险自担',(
  '本工具按“现状”及“现有”基础提供。开发者不就本工具作出任何明示或默示之陈述或保证，包括但不限于对适销性、特定用途适用性、无病毒、不中断、无错误或不侵权的保证。',
  '用户使用本工具之全部风险，由用户自行承担。因使用或无法使用本工具所导致之任何直接或间接后果，包括但不限于游戏存档损坏、设备故障、数据丢失、游戏账号被运营方处罚或封禁等，开发者不承担赔偿责任；但开发者存在故意或重大过失者，不在此限。')),
 ('第四条 第三方责任独立',(
  '用户自任何第三方处获取本工具，或第三方以本工具名义实施任何行为，均与开发者无关。因第三方擅自传播、篡改、倒卖、滥用本工具而产生之投诉、索赔、处罚或法律责任，由该第三方独立承担。',
  '用户因违反本声明致使开发者遭受索赔、投诉、行政处罚或其他损失者，应在其过错范围内依法承担相应责任。')),
 ('第五条 无维护义务与许可终止',(
  '开发者不承诺本工具持续可用，亦不承诺本工具兼容任何特定游戏版本、系统版本或运行环境。开发者不承担提供更新、修复、技术支持或后续维护之义务。',
  '开发者有权随时、无需事先通知地停止分发、下架本工具或撤销本使用许可。')),
 ('第六条 通知与下架',(
  '任何游戏权利人、平台或监管机构如认为本工具侵犯其合法权益，可通过[联系方式]与开发者联系。开发者承诺于收到确有依据之通知后，及时核实并视情况停止分发、下架相关内容。',
  '本条不构成开发者对任何责任之承认。')),
 ('第七条 条款效力与更新',(
  '本声明任何条款被有管辖权之机关认定为无效或不可执行者，不影响其余条款之效力。其余条款仍应在法律允许之最大范围内继续有效。',
  '开发者保留更新本声明之权利。更新后的声明自发布之日起适用于新版本本工具。')),
 ('免费发布渠道',(
  'B站：作者发布视频的置顶评论区',
  'GitHub：项目发布页面',
  'Nexus Mods：模组下载页面')),
)


def agreement_document(language=None):
    language=language or current_language()
    if language not in PHRASES:raise ValueError('unsupported_agreement_language')
    translate=_english if language=='en' else lambda value:value
    return dict(schema=1,product='Crownwatch',title=translate(AGREEMENT_TITLE),version=AGREEMENT_VERSION,
        language=language,author=AUTHOR_NAME,author_home=AUTHOR_HOME,
        author_line=translate('作者：如言陌雨 · B站 UID：310615592'),
        sections=[dict(title=translate(title),paragraphs=[translate(p) for p in paragraphs]) for title,paragraphs in SECTIONS],
        confirmation_label=translate('输入以下文字后确认同意：'),confirmation_phrase=PHRASES[language])


def store_for(owner):
    existing=getattr(owner,'_agreement_store',None)
    if existing is not None:return existing
    path=getattr(owner,'_get_user_preferences_path',None)
    owner._agreement_store=ConsentStore(Path(path()).parent/'Crownwatch/agreements' if path else None)
    return owner._agreement_store


def agreement_required(prefs):
    return (prefs.get('agreement_version')!=AGREEMENT_VERSION or prefs.get('agreement_accepted') is not True or
            prefs.get('agreement_method')!=METHOD or not prefs.get('agreement_receipt_id') or not prefs.get('agreement_sha256'))


def notice_required(prefs,store=None):
    if agreement_required(prefs) or guide_required(prefs):return True
    if store is None:return False
    try:return store.current(prefs,agreement_document(prefs.get('agreement_language','zh'))) is None
    except ValueError:return True


def open_author_homepage():
    try:
        if webbrowser.open(AUTHOR_HOME,new=2):return True
    except (OSError,webbrowser.Error):pass
    try:os.startfile(AUTHOR_HOME);return True
    except (OSError,AttributeError):
        logging.getLogger('KingdomTrainer').warning('[AUTHOR_HOME] Default browser could not be started')
        return False


def signature_snapshot(integrity_ok,compiled=None,executable=None):
    """Describe the existing verifier result; never hash or verify a file again."""
    compiled=(getattr(sys,'frozen',False) or '__compiled__' in globals() or
              hasattr(sys.modules.get('__main__'),'__compiled__')) if compiled is None else compiled
    executable=sys.executable if executable is None else str(executable)
    development=not compiled
    if development:status,label='development','开发环境'
    elif integrity_ok is True:status,label='verified','发行完整性校验通过'
    elif integrity_ok is False:status,label='failed','发行完整性校验未通过'
    elif integrity_ok == 'local':
        from local_build import LABEL as local_label
        status,label='local',local_label
    else:status,label='unknown','发行完整性校验待确认'
    return dict(status=status,label=label,method='development' if development else 'existing_integrity_check',
                signature_type='not_separately_observed',
                windows_publisher='not_configured',source='existing_startup_check')


class AgreementDialog:
    def __init__(self,owner,prefs,save,load,on_done,rights,home,signature=None,manual=False,store=None,software=None,language_owner=None,
                 debug_unlock=None):
        self.owner=owner;self.save=save;self.load=load;self.on_done=on_done;self.home=home
        self.language_owner=language_owner
        self.store=store or ConsentStore();self.document=agreement_document();self.language=self.document['language']
        self.software=software or {};self.started=time.monotonic();self.opened_at=datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        try:self.receipt=self.store.current(prefs,agreement_document(prefs.get('agreement_language','zh')))
        except ValueError:self.receipt=None
        self.manual=manual;self.required=agreement_required(prefs) or self.receipt is None;self.accepted=False;self.closed=False
        self.read_end=not self.required;self._shown=False;self._pending_receipt=None
        self._prompt_errors=set()
        self._copy_job=None
        self.layout=ScrollDialog(owner,AGREEMENT_TITLE,BG,compact=True);self.top=top=self.layout.top
        self.motion=top._root()._review_motion
        if owner.state()=='withdrawn':top.transient('')
        try:top.iconbitmap(str(Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'assets/crownwatch.ico'))
        except tk.TclError:pass
        mast=self.layout.shell.scope
        self.language_bar=tk.Frame(mast,bg=mast.cget('bg'),bd=0,highlightthickness=0)
        self.language_bar.pack(side='right')
        self.language_buttons={}
        for language,label in (('zh','中文'),('en','English')):
            button=desktop_button(self.language_bar,command=lambda value=language:self.change_language(value),
                font=('Microsoft YaHei UI',-14,'bold'),relief='flat',bd=0,highlightthickness=0,
                padx=9,pady=3,cursor='hand2')
            button._i18n_exempt=True;button.configure(text=label)
            button.pack(side='right',padx=(6,0));self.language_buttons[language]=button
        self._paint_languages()
        self.layout.section('免费发布与作者', GOLD, 'crown')
        author=self.layout.label('作者：如言陌雨 · B站 UID：310615592',FG,10,True,pady=(0,6))
        author.configure(cursor='hand2');author.bind('<Button-1>',lambda event:home())
        self.layout.label('免费发布 · 请勿付费购买','#FFAA8A',10,True,pady=(0,6))
        self.first_home=prefs.get('author_home_policy_version')!=1
        sig=signature or signature_snapshot(None)
        color={'verified':'#8FD4AA','failed':'#FF8A80'}.get(sig.get('status'),MUTED)
        self.layout.label(sig.get('label','作者签章待确认'),color,9,pady=(0,12))
        self.layout.end_section()
        from automatic_diagnostics import REPORTING_PAUSED,configured_endpoint,opted_in
        for title,paragraphs in SECTIONS:
            if title:
                self.layout.section(title,'#FFBB87' if title=='第三条 风险自担' else GOLD,'book')
            if REPORTING_PAUSED and title=='用户体验改善计划':
                self.layout.label('自动诊断已暂停。',READY,10,pady=(0,8))
            for paragraph in paragraphs:
                self.layout.label(paragraph,FG,10,pady=(0,8))
                if '[联系方式]' in paragraph:
                    link=self._button(self.layout._section_body,'联系方式 · B站私信',home,False)
                    link.pack(anchor='w',pady=(0,8))
        self.layout.end_section()
        self.layout.label('协议版本：'+AGREEMENT_VERSION,MUTED,9,pady=(10,2))
        self.confirmation=tk.StringVar(master=top,value='')
        self.no_remind=tk.BooleanVar(master=top,value=bool(prefs.get('no_remind',True)))
        self.no_home=tk.BooleanVar(master=top,value=bool(prefs.get('no_open_home',True)))
        self.diagnostic_endpoint=configured_endpoint()
        self.diagnostic_opt_in=tk.BooleanVar(master=top,value=opted_in(prefs,self.diagnostic_endpoint))
        self.diagnostic_option=None
        self.message=tk.StringVar(master=top,value='')
        options=tk.Frame(self.layout.body,bg=BG);options.pack(fill='x',pady=(6,7))
        if self.required:
            confirm_panel=tk.Frame(self.layout.footer,bg=BG);confirm_panel.pack(fill='x',pady=(0,4))
            confirm_panel.columnconfigure(0,weight=3)
            confirm_panel.columnconfigure(1,weight=2)
            phrase_row=tk.Frame(confirm_panel,bg=BG)
            phrase_row.grid(row=0,column=0,sticky='ew',pady=(0,3))
            phrase_row.columnconfigure(0,weight=1)
            phrase=self.phrase_label=tk.Label(phrase_row,text=self.document['confirmation_phrase'],fg=GOLD,bg=BG,
                font=('Microsoft YaHei UI',-13,'bold'),anchor='w',justify='left',wraplength=380)
            phrase._i18n_exempt=True
            phrase.grid(row=0,column=0,sticky='ew',padx=(0,8))
            phrase.bind('<Configure>',lambda e:phrase.configure(wraplength=max(80,e.width)))
            self.copy_button=self._button(phrase_row,'复制',self.copy_phrase,False)
            self.copy_button.configure(width=5,pady=2)
            self.copy_button.grid(row=0,column=1,sticky='e')
            top_status=tk.Frame(confirm_panel,bg=BG)
            top_status.grid(row=0,column=1,sticky='ew',padx=(12,1))
            bottom_status=tk.Frame(confirm_panel,bg=BG)
            bottom_status.grid(row=1,column=1,sticky='ew',padx=(12,1))
            self.input_label=tk.Label(top_status,text='请向下滚动至协议末尾',fg=MUTED,bg=BG,
                font=('Microsoft YaHei UI',-13),anchor='w',justify='left',wraplength=245)
            self.input_label.pack(fill='x',pady=(4,4))
            self.input_label.bind('<Configure>',lambda e:self.input_label.configure(wraplength=max(80,e.width)))
            self.entry=tk.Entry(confirm_panel,textvariable=self.confirmation,font=('Microsoft YaHei UI',-14),width=1,
                fg=FG,bg='#232736',insertbackground=GOLD,relief='flat',bd=0,highlightthickness=1,
                highlightbackground='#3C465A',highlightcolor=GOLD)
            self.entry.grid(row=1,column=0,sticky='ew',ipady=4)
            self.phrase_hint=tk.Label(bottom_status,text='请输入上方的确认文字',fg=MUTED,bg=BG,
                font=('Microsoft YaHei UI',-13),anchor='w',justify='left',wraplength=245)
            self.phrase_hint.pack(fill='x',pady=(4,4))
            self.phrase_hint.bind('<Configure>',lambda e:self.phrase_hint.configure(wraplength=max(80,e.width)))
            self.entry.bind('<Return>',lambda _:self.confirm())
        self._check(options,'下次不再提醒',self.no_remind,MUTED)
        self._check(options,'下次不再打开作者主页',self.no_home,MUTED)
        if self.required and not REPORTING_PAUSED:
            self.diagnostic_option=self._check(options,'参加体验改善计划 · 自动发送简明诊断',self.diagnostic_opt_in,GOLD)
            if self.diagnostic_endpoint is None:
                self.diagnostic_option.configure(state='disabled')
                self.layout.label('自动诊断接收服务尚未配置。',MUTED,9,pady=(0,6))
            else:
                from urllib.parse import urlsplit
                self.layout.label(tr('诊断接收方')+' · '+urlsplit(self.diagnostic_endpoint).hostname,MUTED,9,pady=(0,6))
        links=tk.Frame(self.layout.body,bg=BG);links.pack(fill='x',pady=(0,7))
        for i,(title,command) in enumerate((('维权工具箱',rights),('作者主页',home),
            ('导出协议' if self.required else '导出确认记录',self.export))):
            links.columnconfigure(i,weight=1,uniform='agreement-links')
            def invoke(callback=command):
                try:top.grab_release()
                except tk.TclError:pass
                callback()
            self._button(links,title,invoke,False).grid(row=0,column=i,sticky='ew',padx=(0,8) if i<2 else 0)
        self.status=tk.Label(self.layout.footer,textvariable=self.message,fg='#FFAA8A',bg=BG,
            font=('Microsoft YaHei UI',-13),anchor='w',justify='left',wraplength=560)
        actions=self.actions=tk.Frame(self.layout.footer,bg=BG);actions.pack(fill='x')
        actions.columnconfigure(1,weight=1)
        if self.required or not manual:
            self._button(actions,'关闭' if manual else '退出',self.close,False).grid(row=0,column=0,sticky='w',padx=(0,8))
        title=('同意' if manual else '同意并进入') if self.required else ('关闭' if manual else '进入 Crownwatch')
        self.enter=self._button(actions,title,self.confirm,True)
        self.enter.grid(row=0,column=2,sticky='e',ipadx=30)
        if debug_unlock is not None:
            self._button(actions,'开发者调试模式',lambda:debug_unlock(top,self.close),False).grid(
                row=0,column=1,sticky='w')
        if self.required:
            self._trace=self.confirmation.trace_add('write',lambda *_:self._refresh_confirm())
        else:self._trace=None
        top.protocol('WM_DELETE_WINDOW',self.close)
        top.bind('<Escape>',lambda event:self.close(),add='+')
        top._agreement_dialog=self
        self.layout.canvas.configure(yscrollcommand=self._view)

    def _paint_languages(self):
        for language,button in self.language_buttons.items():
            selected=language==self.language
            button.configure(bg=GOLD if selected else '#232736',fg=BG if selected else FG,
                activebackground='#E5A700' if selected else '#344154',activeforeground=BG if selected else FG)

    def change_language(self,language):
        if self.closed or language==self.language:return
        if language not in PHRASES:raise ValueError('unsupported_agreement_language')
        # Keep this window alive: launch_application is waiting for this exact
        # Toplevel to close. Switching text must never bypass the consent gate.
        self.language=language;self.document=agreement_document(language)
        self._pending_receipt=None
        set_language(self.owner,language,owner=self.language_owner)
        self._paint_languages();self.message.set('');self.status.pack_forget()
        if self.required:
            shown=self._shown
            self._shown=False
            self._prompt_errors.clear()
            self._reset_copy()
            self.read_end=False;self.confirmation.set('')
            self.phrase_label.configure(text=self.document['confirmation_phrase'])
            self.top.update_idletasks()
            self.layout.canvas.yview_moveto(0)
            self._shown=shown
            self._view(*self.layout.canvas.yview())
            self.started=time.monotonic();self.opened_at=datetime.now(timezone.utc).isoformat(timespec='milliseconds')
        try:
            preferences=self.load();preferences['ui_language']=language
            if self.save(preferences) is False:raise OSError('language_preferences_not_saved')
        except (OSError,ValueError,TypeError):
            logging.getLogger('KingdomTrainer').warning('[AGREEMENT_LANGUAGE_SAVE_FAILED]',exc_info=True)
            self._error('语言设置未保存，请重试')

    def _phrase_matches(self):
        return self.confirmation.get().strip()==self.document['confirmation_phrase']

    def _refresh_confirm(self):
        matches=self._phrase_matches()
        if self.read_end:
            self._prompt_errors.discard('read')
        if matches:
            self._prompt_errors.discard('phrase')
        for key,label,valid,title,suggestion in (
                ('read',self.input_label,self.read_end,'已读至协议末尾','请向下滚动至协议末尾'),
                ('phrase',self.phrase_hint,matches,'确认文字正确',
                 '确认文字与上方不一致' if 'phrase' in self._prompt_errors else '请输入上方的确认文字')):
            self.motion.cancel(('agreement-prompt',label))
            error=key in self._prompt_errors
            label.configure(text=title if valid else suggestion,fg=READY if valid else ALERT if error else MUTED)
            label.pack_configure(padx=0,pady=(4,4))
        self.entry.configure(highlightbackground=ALERT if 'phrase' in self._prompt_errors else '#3C465A')

    def _emphasize(self,label):
        def paint(progress):
            pulse=sin(2*pi*progress)**2 if progress<1 else 0
            hop=round(3*pulse)
            label.pack_configure(padx=(hop,0),pady=(4-hop,4+hop))
            label.configure(fg=mix(ALERT,'#FFF1CB',pulse))
        self.motion.animate(('agreement-prompt',label),480,paint,curve=lambda f:f)

    def _reset_copy(self):
        if self._copy_job is not None:
            self.top.after_cancel(self._copy_job)
            self._copy_job=None
        self.copy_button.configure(text='复制')

    def copy_phrase(self):
        try:
            self.top.clipboard_clear()
            self.top.clipboard_append(self.document['confirmation_phrase'])
        except tk.TclError:
            self._error('复制失败，请重试')
            return
        self._reset_copy()
        self.copy_button.configure(text='已复制')
        self._copy_job=self.top.after(1300,self._reset_copy)
        self.entry.focus_set()

    def _view(self,first,last):
        self.layout.scroll.set(first,last)
        if (self.required and self._shown and not self.read_end and self.layout.canvas.winfo_height()>1
                and float(last)>=1.):
            self.read_end=True;self._refresh_confirm()

    def _check(self,parent,text,variable,color,bold=False):
        control=desktop_checkbutton(parent,text=text,variable=variable,font=('Microsoft YaHei UI',-13,'bold' if bold else 'normal'),
            fg=color,bg=BG,activebackground=BG,activeforeground=GOLD,selectcolor='#263346',
            anchor='w',justify='left',wraplength=520,bd=0,highlightthickness=0)
        control.pack(fill='x',anchor='w',pady=2)
        control.bind('<Configure>',lambda event:control.configure(wraplength=max(80,event.width-32)))
        return control

    def _button(self,parent,title,command,primary):
        button=desktop_button(parent,text=title,command=command,font=('Microsoft YaHei UI',-14,'bold' if primary else 'normal'),
            bg=GOLD if primary else '#232736',fg='#12131A' if primary else FG,
            activebackground='#E5A700' if primary else '#344154',activeforeground='#12131A' if primary else FG,
            disabledforeground='#B7B4AE',relief='flat',bd=0,highlightthickness=0,padx=12,pady=4,cursor='hand2',wraplength=300)
        button.bind('<Configure>',lambda event:button.configure(wraplength=max(80,event.width-24)))
        return button

    def show(self,screen=None):
        from crownwatch_ui.window_registry import preparing, when_opened
        if self.manual and preparing(self.top):
            self.layout.show(width=800,height=600,screen=screen,fit_content=False,visible=False)
            def start():
                self._shown=True
                self._view(*self.layout.canvas.yview())
                self.top.grab_set()
            when_opened(self.top,start)
            return self.top
        self.layout.show(width=800,height=600,screen=screen,modal=True,fit_content=False)
        self._shown=True;self._view(*self.layout.canvas.yview())
        if self.owner.state()=='withdrawn':
            sw,sh=screen or (self.top.winfo_screenwidth(),self.top.winfo_screenheight())
            self.top.geometry(f'+{max(8,(sw-self.top.winfo_width())//2)}+{max(8,(sh-self.top.winfo_height())//2-20)}')
        return self.top

    def confirm(self):
        if self.closed:
            return False
        if self.required and (not self.read_end or not self._phrase_matches()):
            errors=tuple((key,label) for key,label,valid in (
                ('read',self.input_label,self.read_end),('phrase',self.phrase_hint,self._phrase_matches())) if not valid)
            self._prompt_errors.update(key for key,_ in errors)
            self._refresh_confirm()
            for _,label in errors:
                self._emphasize(label)
            return False
        if current_language()!=self.language:
            self._error('语言已切换，请重新打开协议');return False
        current=self.load()
        current.update(no_remind=self.no_remind.get(),no_open_home=self.no_home.get(),release_guide_revision=GUIDE_REVISION,ui_language=self.language,
                       author_home_policy_version=1)
        preference_keys=('no_remind','no_open_home','release_guide_revision','author_home_policy_version','ui_language')
        if self.first_home:
            current['author_home_first_request_pending']=True
            preference_keys+=('author_home_first_request_pending',)
        if self.required:
            from release_advisory import KEY as advisory_key, PENDING as advisory_pending, READ as advisory_read
            if not self.manual and current.get(advisory_key) != advisory_read:
                current[advisory_key] = advisory_pending
                preference_keys += (advisory_key,)
            try:
                if self._pending_receipt is None:
                    self._pending_receipt=self.store.record(self.document,self.confirmation.get(),self.software,
                        dict(end_reached=self.read_end,opened_at_utc=self.opened_at,elapsed_ms=round((time.monotonic()-self.started)*1000),
                             scope='confirmation_action_not_proof_of_reading_or_identity'))
                payload=self._pending_receipt['payload']
                current.update(agreement_version=AGREEMENT_VERSION,agreement_accepted=True,agreement_method=METHOD,
                    agreement_language=self.language,agreement_sha256=payload['agreement_sha256'],
                    agreement_receipt_id=payload['record_id'],agreement_accepted_at=payload['accepted_at_utc'])
                keys=preference_keys+('agreement_version','agreement_accepted','agreement_method','agreement_language',
                                      'agreement_sha256','agreement_receipt_id','agreement_accepted_at')
                if self.diagnostic_endpoint is not None:
                    from automatic_diagnostics import KEY,consent_value
                    current[KEY]=consent_value(self.diagnostic_endpoint,self.diagnostic_opt_in.get(),current.get(KEY))
                    keys+=(KEY,)
                self.save(current)
                stored=self.load()
                if any(stored.get(key)!=current[key] for key in keys):raise OSError('preferences_not_saved')
                self.receipt=self._pending_receipt
            except (OSError,ValueError,TypeError):
                logging.getLogger('KingdomTrainer').warning('[CONSENT_SAVE_FAILED] Acknowledgement not committed',exc_info=True)
                self._error('确认记录未保存，请重试');return False
        else:
            try:
                self.save(current);stored=self.load()
                if any(stored.get(key)!=current[key] for key in preference_keys):raise OSError('preferences_not_saved')
            except (OSError,ValueError,TypeError):
                logging.getLogger('KingdomTrainer').warning('[CONSENT_PREFERENCES_SAVE_FAILED]',exc_info=True)
                self._error('设置未保存，请重试');return False
        self.accepted=True
        self.close()
        return True

    def _error(self,message):
        self.message.set(message);self.status.pack(fill='x',before=self.actions,pady=(0,6))

    def export(self):
        path=filedialog.asksaveasfilename(parent=self.top,title=tr('导出确认记录' if self.receipt else '导出协议'),
            defaultextension='.zip',filetypes=[('ZIP','*.zip')],initialfile='Crownwatch_'+(self.receipt['payload']['record_id'] if self.receipt else 'Agreement')+'.zip')
        if not path:return
        try:
            document=self.receipt['payload']['agreement'] if self.receipt else self.document
            export_bundle(path,document,self.receipt)
        except (OSError,ValueError):self._error('导出未完成，请重新选择保存位置')

    def close(self):
        if self.closed:return
        self.closed=True
        if self._trace:
            self.confirmation.trace_remove('write',self._trace);self._trace=None
        if self.required:
            self._reset_copy()
            for label in (self.input_label,self.phrase_hint):
                self.motion.cancel(('agreement-prompt',label))
        try:self.top.grab_release()
        except tk.TclError:pass
        self.top.destroy();self.on_done(self.accepted,not self.manual and (self.first_home or not self.no_home.get()))
