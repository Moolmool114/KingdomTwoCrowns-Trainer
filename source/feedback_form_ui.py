"""Event-opened native feedback composer. No process reads or network calls."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont
from ui_language import tr
from advisor_hud import QuietScrollbar

BG='#080E1C';SURFACE='#11182C';FIELD='#0C1426';INK='#E6EDF7';MUTED='#8CA5C7';GOLD='#F5B800';RULE='#273853';GREEN='#42DA94'
FACE='Microsoft YaHei UI'

def font(w,size=14,bold=False):return (FACE,-round(size*w.ui_scale),'bold' if bold else 'normal')

def label(w,parent,text,color=INK,**kw):
 return tk.Label(parent,text=text,bg=parent.cget('bg'),fg=color,font=font(w),**kw)

def button(w,parent,text,command,**kw):
 return desktop_button(parent,text=text,command=command,bg=FIELD,fg=INK,activebackground='#3A484C',activeforeground=INK,
  relief='flat',bd=0,highlightthickness=0,padx=round(12*w.ui_scale),pady=round(8*w.ui_scale),font=font(w),cursor='hand2',**kw)

from crownwatch_ui.dialogs import Menubutton as DesktopChoice

class Choice(DesktopChoice):
 def __init__(self,w,parent,variable,values,command):
  super().__init__(parent,textvariable=variable,bg=FIELD,fg=INK,activebackground='#35434A',activeforeground=INK,
   highlightbackground='#14C7C3',highlightcolor='#14C7C3',font=font(w),relief='flat',anchor='w',padx=10,pady=8,indicatoron=True,direction='below',width=1)
  self.variable=variable;self.callback=command;self.owner=w;self.set_values(values)
  self.bind('<Configure>',lambda e:self.configure(wraplength=max(40,e.width-round(40*w.ui_scale))))
 def set_values(self,values):
  previous=getattr(self,'menu',None)
  if previous is not None:previous.destroy()
  self.choices=tuple(values);self._i18n_choices={tr(str(value)):value for value in self.choices}
  self.menu=tk.Menu(self,tearoff=False,bg=SURFACE,fg=INK,activebackground=FIELD,activeforeground=GOLD,font=font(self.owner))
  for value in self.choices:self.menu.add_radiobutton(label=value,value=value,variable=self.variable,command=self.callback)
  self.configure(menu=self.menu)

def shell(w):
 from crownwatch_ui.feedback_pages import shell as build
 return build(w)

def entry(w,parent,variable):
 return tk.Entry(parent,textvariable=variable,width=1,bg=FIELD,fg=INK,insertbackground=GOLD,relief='flat',highlightthickness=0,font=font(w,15))

def section(w,parent,title):
 frame=tk.Frame(parent,bg=SURFACE);frame.pack(fill='x',pady=(0,14))
 cap=label(w,frame,title,GOLD);cap.configure(font=font(w,14,True));cap.pack(anchor='w',padx=14,pady=(12,9))
 return frame

def description(w,parent,caption):
 from crownwatch_ui.feedback_pages import description as build
 return build(w,parent,caption)

def attachments(w):
 from crownwatch_ui.feedback_pages import attachments as build
 return build(w)

def actions(w,rating=False):
 from crownwatch_ui.feedback_pages import actions as build
 return build(w,rating)

def columns(w):
 from crownwatch_ui.feedback_pages import columns as build
 return build(w)

def problem(w):
 from crownwatch_ui.feedback_pages import problem as build
 return build(w)

def change_kind(w,value):
 w.kind.set(value)
 for name,b,mark in w.kind_buttons:b.configure(fg=GOLD if name==value else MUTED);mark.configure(bg=GOLD if name==value else BG)
 w.description_label.configure(text='问题描述' if value=='问题反馈' else '建议内容')
 if value=='问题反馈':w.incident_row.pack(fill='x',pady=(12,0),before=w.description_label)
 else:w.incident_row.pack_forget()

 if hasattr(w,'kind_tabs'):w.kind_tabs.select(value)

def select_group(w):
 from feedback import CATEGORIES
 w.subtype.set(CATEGORIES[w.group.get()][0]);w.sub_choices.set_values(CATEGORIES[w.group.get()])

def search(w):
 from feedback import CATEGORIES
 from map_search import normalize,terms
 q=normalize(w.query.get()[:120]);w.matches.delete(0,'end');w._topic_matches=[]
 if not q:w.matches.pack_forget();return
 scores=[]
 for group,values in CATEGORIES.items():
  for name in values:
   direct,phonetic=terms(group+' '+name)
   shown=normalize(tr(group)+' '+tr(name))
   score=0 if q==normalize(name) else 1 if q in normalize(name) or q in normalize(tr(name)) else 2 if q in shown or any(q in x for x in direct) else 3 if any(q in x for x in phonetic) else None
   if score is not None:scores.append((score,group,name))
 w._topic_matches=[(g,n) for _,g,n in sorted(scores)[:8]]
 for group,name in w._topic_matches:w.matches.insert('end',tr(name)+'  /  '+tr(group))
 if not w._topic_matches:w.matches.insert('end',tr('未找到功能'))
 w.matches.configure(height=min(5,max(1,len(w._topic_matches))));w.matches.pack(fill='x',after=w.search_entry,pady=(4,0))

def focus_matches(w):
 if w._topic_matches:w.matches.focus_set();w.matches.selection_set(0)
 return 'break'

def select_match(w):
 selected=w.matches.curselection()
 if not selected or selected[0]>=len(w._topic_matches):return
 group,name=w._topic_matches[selected[0]];w.group.set(group);select_group(w);w.subtype.set(name);w.query.set('');w.title_entry.focus_set()

def rating(w,value):
 from crownwatch_ui.feedback_pages import rating as build
 return build(w,value)

def screenshots(w):
 from PIL import Image,ImageTk
 for child in w.attachments.winfo_children():child.destroy()
 w.thumbnails=[];w.shot_count.configure(text=str(len(w.screenshots))+' / 4')
 for i,path in enumerate(w.screenshots):
  tile=tk.Frame(w.attachments,bg=SURFACE);tile.grid(row=i//2,column=i%2,sticky='nw',padx=(0,8),pady=(0,10))
  try:
   with Image.open(path) as image:image.thumbnail((112,64));photo=ImageTk.PhotoImage(image.copy(),master=w.top)
   w.thumbnails.append(photo);tk.Label(tile,image=photo,bg=SURFACE).pack()
   label(w,tile,Path(path).name,MUTED,wraplength=round(112*w.ui_scale),justify='left').pack(anchor='w')
  except (OSError,ValueError):label(w,tile,'截图无法读取',MUTED).pack()

def receipt(w,report):
 from feedback import CLAIM_CODES_PAUSED
 for child in w.receipt.winfo_children():child.destroy()
 for title,key in (('报告编号','report_id'),('认领码','claim_code')):
  if key=='claim_code' and CLAIM_CODES_PAUSED:continue
  if not report.get(key):continue
  label(w,w.receipt,title,MUTED).pack(anchor='w',pady=(4,4))
  value=tk.StringVar(w.top,value=report[key]);e=entry(w,w.receipt,value);e.configure(state='readonly',readonlybackground=FIELD,font=('Consolas',-round(13*w.ui_scale)))
  if key=='claim_code':e.configure(show='•')
  e.pack(fill='x',ipady=6)
  button(w,w.receipt,'复制编号' if key=='report_id' else '复制认领码',lambda key=key:w.copy(report[key],claim=(key=='claim_code'))).pack(anchor='e',pady=(4,8))

def preview(w,report):
 import zipfile
 from feedback import CLAIM_CODES_PAUSED, redact
 from crownwatch_ui.window_registry import child_page
 key=('report_preview',report.get('report_id',''))
 if child_page(w.top,key) is not None:return
 top=child_page(w.top,key,True);top.title('查看反馈内容');top.configure(bg=BG)
 top.geometry(f'{min(round(920*w.ui_scale),top.winfo_screenwidth()-48)}x{min(round(620*w.ui_scale),top.winfo_screenheight()-80)}')
 top.minsize(min(round(680*w.ui_scale),top.winfo_screenwidth()-48),min(round(400*w.ui_scale),top.winfo_screenheight()-80))
 from crownwatch_ui.modal_shell import Shell,Panel,action
 from crownwatch_ui.layout import TEAL
 workspace=Shell(top,'查看反馈内容',TEAL,'book')
 workspace.badge(report.get('report_id',''))
 footer=workspace.actions
 for title,command in (('复制完整正文',lambda:w.copy(report['body'])),('打开反馈包文件夹',lambda:__import__('os').startfile(report['folder']))):button(w,footer,title,command).pack(side='left',padx=(0,8))
 if not CLAIM_CODES_PAUSED and report.get('claim_code'):button(w,footer,'复制认领码',lambda:w.copy(report['claim_code'],claim=True)).pack(side='left')
 action(footer,'关闭',top.destroy,accent=TEAL).pack(side='right')
 panel=Panel(workspace.body,'包内文件与内容',TEAL,'book');panel.pack(fill='both',expand=True)
 body=panel.content
 files=tk.Listbox(body,width=23,exportselection=False,bg=SURFACE,fg=INK,selectbackground=FIELD,selectforeground=GOLD,relief='flat',highlightthickness=0,font=font(w));files.pack(side='left',fill='y',padx=(0,12))
 area=tk.Text(body,width=1,bg=FIELD,fg=INK,wrap='word',font=font(w),relief='flat',padx=12,pady=10);area.pack(side='left',fill='both',expand=True)
 bar=QuietScrollbar(body,area.yview);bar.pack(side='right',fill='y');area.configure(yscrollcommand=bar.set)
 with zipfile.ZipFile(report['zip_path']) as z:names=z.namelist()
 for name in names:files.insert('end',name)
 def show(event=None):
  selected=files.curselection()
  if not selected:return
  name=names[selected[0]]
  with zipfile.ZipFile(report['zip_path']) as z:value=z.read(name).decode('utf8',errors='replace') if name.endswith(('.md','.json','.txt')) else tr('截图附件')
  if CLAIM_CODES_PAUSED and (report.get('claim_code') or report.get('claim_verifier')):value=redact(value,w.private_paths)
  area.configure(state='normal');area.delete('1.0','end');area.insert('1.0',value);area.configure(state='disabled')
 files.bind('<<ListboxSelect>>',show);files.selection_set(names.index('诊断摘要.md') if '诊断摘要.md' in names else 0);show()
 top.bind('<MouseWheel>',lambda e:'break')


def history(parent,store):
 """Local receipts and links, read only when opened; no web status polling."""
 import os,webbrowser
 from types import SimpleNamespace
 from tkinter import ttk,messagebox,simpledialog
 from feedback import CLAIM_CODES_PAUSED
 from feedback_claim import PUBLIC_BOARD,PROGRESS_BOARD
 from crownwatch_ui.window_registry import child_page,when_opened
 previous=child_page(parent,'feedback_history')
 if previous is not None:return previous
 top=child_page(parent,'feedback_history',True);top.title('我的反馈');top.configure(bg=BG)
 w=SimpleNamespace(top=top,ui_scale=max(1.,min(2.5,float(top.tk.call('tk','scaling'))/2)))
 s=w.ui_scale;top.geometry(f'{min(round(1120*s),top.winfo_screenwidth()-48)}x{min(round(660*s),top.winfo_screenheight()-80)}')
 top.minsize(min(round(720*s),top.winfo_screenwidth()-48),min(round(460*s),top.winfo_screenheight()-80))
 from crownwatch_ui.modal_shell import Shell,Panel,action
 from crownwatch_ui.layout import TEAL
 workspace=Shell(top,'我的反馈',TEAL,'book')
 button(w,workspace.navigation,'查看反馈进展',lambda:webbrowser.open(PROGRESS_BOARD)).pack(side='right')
 if not CLAIM_CODES_PAUSED:
  button(w,workspace.navigation,'认领反馈',lambda:webbrowser.open(PUBLIC_BOARD)).pack(side='right',padx=8)
 footer=workspace.footer_notice
 selected_id=tk.StringVar(top,value='未选择反馈')
 label(w,footer,'报告编号',MUTED).pack(anchor='w',pady=(0,4))
 value=label(w,footer,'',textvariable=selected_id,anchor='w',justify='left');value.pack(fill='x',pady=(0,4))
 commands=workspace.actions
 records=Panel(workspace.body,'反馈记录',TEAL,'book');records.pack(fill='both',expand=True)
 body=records.content
 style=ttk.Style(top);style.configure('CrownFeedback.Treeview',background=BG,fieldbackground=BG,foreground=INK,borderwidth=0,font=font(w),rowheight=round(38*s))
 style.layout('CrownFeedback.Treeview',[('Treeview.treearea',{'sticky':'nswe'})]);style.map('CrownFeedback.Treeview',background=[('selected',FIELD)],foreground=[('selected',GOLD)])
 cols=('time','title','status');head=tk.Frame(body,bg=BG);head.pack(fill='x')
 for i,(caption,width) in enumerate((('生成时间',160),('标题',340),('本机记录',215))):
  head.columnconfigure(i,weight=1 if i==1 else 0,minsize=1 if i==1 else round(width*s));label(w,head,caption,MUTED,anchor='w').grid(row=0,column=i,sticky='ew',pady=(0,8))
 treeframe=tk.Frame(body,bg=BG);treeframe.pack(fill='both',expand=True)
 tree=ttk.Treeview(treeframe,columns=cols,show='',style='CrownFeedback.Treeview',selectmode='browse')
 for key,width,stretch in (('time',160,False),('title',340,True),('status',215,False)):tree.column(key,width=round(width*s),minwidth=1,stretch=stretch)
 tree.pack(side='left',fill='both',expand=True);bar=QuietScrollbar(treeframe,tree.yview);bar.pack(side='right',fill='y');tree.configure(yscrollcommand=bar.set)
 rows=[];statuses={'prepared':'反馈包已生成','anonymous_browser_opened':'提交页已打开','browser_opened':'GitHub 已打开','issue_link_added':'已登记议题链接'}
 controls=[]
 def selected():return rows[int(tree.selection()[0])] if tree.selection() else None
 def copy(key):
  from feedback import redact
  import re
  if key=='claim_code' and CLAIM_CODES_PAUSED:return
  row=selected()
  if row and row.get(key):
   claim=key=='claim_code' and re.fullmatch(r'KTF-(?:[A-F0-9]{4}-){8}[A-F0-9]{4}',str(row[key]))
   text=row[key] if claim else redact(row[key],(str(store.directory),))
   top.clipboard_clear();top.clipboard_append(text)
 def change(event=None):
  row=selected();selected_id.set(row['report_id'] if row else '未选择反馈')
  for key,b in controls:b.configure(state='normal' if row and (key!='claim_code' or row.get('claim_code')) else 'disabled')
 def folder():
  row=selected()
  if row:os.startfile(row['folder'])
 def link():
  row=selected()
  if not row:return
  value=simpledialog.askstring('登记议题链接','GitHub 议题链接',parent=top)
  if value:
   try:store.record(row,'issue_link_added',value);tree.set(tree.selection()[0],'status',tr('已登记议题链接'))
   except ValueError as error:messagebox.showinfo('链接无效',str(error),parent=top)
 for key,title,command in (('report_id','复制报告编号',lambda:copy('report_id')),('claim_code','复制认领码',lambda:copy('claim_code')),('folder','打开反馈包',folder),('link','登记议题链接',link)):
  if key=='claim_code' and CLAIM_CODES_PAUSED:continue
  b=button(w,commands,title,command);b.pack(side='left',padx=(0,8));controls.append((key,b))
 tree.bind('<<TreeviewSelect>>',change)
 def load():
  rows.extend(store.history())
  for i,row in enumerate(rows):tree.insert('','end',iid=str(i),values=(row['created'][:19].replace('T',' '),row['title'],tr(statuses.get(row['status'],'未知'))))
  if rows:tree.selection_set('0')
  else:label(w,body,'暂无反馈记录',MUTED).place(relx=.5,rely=.5,anchor='center')
  change()
 when_opened(top,load)
 top.bind('<Configure>',lambda e:value.configure(wraplength=max(200,top.winfo_width()-80)) if e.widget is top else None)
 top.bind('<MouseWheel>',lambda e:'break');top.bind('<Escape>',lambda e:top.destroy());change()
 top.tree=tree;top.receipt_controls=controls
 return top
