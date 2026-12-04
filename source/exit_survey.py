"""One voluntary first-exit survey per local installation, with no background work."""
from crownwatch_ui.dialogs import (button as desktop_button, checkbutton as desktop_checkbutton,
                                   radiobutton as desktop_radiobutton, menubutton as desktop_menubutton)
import tkinter as tk

BG='#12131A';PANEL='#1A1C29';TEXT='#E2E8F0';GOLD='#F5C86A';MUTED='#94A3B8'

def rating_prefill(stars,opinion):
    if not isinstance(stars,int) or isinstance(stars,bool) or stars not in range(1,6):raise ValueError('请先选择1～5颗星')
    opinion=str(opinion).strip()
    if len(opinion)>2000:raise ValueError('意见请控制在2000字以内')
    return dict(kind='使用评价',category='使用体验 / 评分与意见',title=f'使用评价 · {stars}星',
        description=f'本次使用：顺利\n评分：{stars}/5 星\n\n意见：\n{opinion or "未填写"}',
        context_extra={'usage_rating':{'smooth':True,'stars':stars,'opinion':opinion}},rating=True)

class ExitSurveyUI:
    def exit_survey_gate(self):
        if getattr(getattr(self,'root',None),'_crownwatch_author_debug',False):return True
        if getattr(self,'_exit_survey_ready',False):return True
        existing=getattr(self,'_exit_survey_window',None)
        if existing is not None and existing.winfo_exists():existing.lift();return False
        prefs=self._load_user_preferences()
        if prefs.get('exit_survey_seen',False):return True
        # Persist before showing: an app restart or abandoned survey must never
        # turn a one-time invitation into an exit loop. No response is invented.
        prefs['exit_survey_seen']=True
        try:self._save_user_preferences(prefs)
        except OSError:self.log('首次退出询问设置暂未能保存；本次仍可正常退出。')
        self.show_exit_survey()
        return False

    def show_exit_survey(self):
        self._exit_survey_ready=False;self._survey_pointer_override=True
        top=tk.Toplevel(self.root);self._exit_survey_window=top
        top.title('本次使用体验');top.configure(bg=BG);top.transient(self.root)
        top.geometry('560x270');top.minsize(500,250);top.resizable(True,True);top.attributes('-topmost',True)
        top.protocol('WM_DELETE_WINDOW',self.dismiss_exit_survey)
        from crownwatch_ui.utility_pages import survey
        survey(self)

    def _survey_button(self,parent,text,command,bg='#253348',fg=TEXT):
        return desktop_button(parent,text=text,command=command,bg=bg,fg=fg,activebackground='#334155',activeforeground='white',
            relief='flat',bd=0,highlightthickness=0,cursor='hand2',font=('Microsoft YaHei UI',11,'bold'),padx=14,pady=12)

    def _survey_clear(self,title):
        from crownwatch_ui.utility_pages import survey_clear
        return survey_clear(self,title)

    def show_exit_rating(self):
        from crownwatch_ui.utility_pages import survey_rating
        return survey_rating(self)

    def set_exit_rating(self,value):
        self._survey_rating.set(value)
        for i,button in enumerate(self._survey_stars):button.configure(text='★' if i<value else '☆',fg=GOLD if i<value else MUTED)

    def submit_exit_rating(self):
        try:prefill=rating_prefill(self._survey_rating.get(),self._survey_opinion.get('1.0','end-1c'))
        except ValueError as error:self._survey_error.set(str(error));return
        self.dismiss_exit_survey();self.open_survey_feedback(prefill)

    def show_exit_problem(self):
        from crownwatch_ui.utility_pages import survey_problem
        return survey_problem(self)

    def dismiss_exit_survey(self):
        top=getattr(self,'_exit_survey_window',None);self._exit_survey_ready=True;self._survey_pointer_override=False
        if top is not None and top.winfo_exists():top.grab_release();top.destroy()
        self._exit_survey_window=None

    def finish_exit_survey(self):self.dismiss_exit_survey();self.on_close()

    def open_survey_feedback(self,prefill=None):
        self.dismiss_exit_survey()
        self.open_about_window()
        launch=getattr(self,'open_feedback',None)
        if launch:launch(prefill)
        else:self.log('请在关于页打开“问题反馈与功能建议”。')
