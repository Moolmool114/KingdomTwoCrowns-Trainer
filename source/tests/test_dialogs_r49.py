"""Actual Tk scaling, first-launch persistence and inverse guard control."""
from pathlib import Path
import importlib.machinery
import json
import tkinter as tk
from types import SimpleNamespace as NS
import pytest
from dialog_layout import ScrollDialog,GUIDE_REVISION,guide_required
from feature_memory_ui import FeatureMemoryUI

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def mapped_owner(ui_root):
    # Windows keeps transient children withdrawn while their owner is withdrawn.
    before=set(ui_root.winfo_children());ui_root.geometry('700x500+30+30');ui_root.deiconify();ui_root.update()
    yield
    for child in ui_root.winfo_children():
        if child not in before:child.destroy()
    ui_root.withdraw();ui_root.update_idletasks()


def walk(parent):
    for child in parent.winfo_children():
        yield child;yield from walk(child)


def visible_actions(top):
    top.update()
    scope=top._scroll_dialog.footer if hasattr(top,'_agreement_dialog') else top
    actions=[w for w in walk(scope) if isinstance(w,(tk.Button,tk.Checkbutton))]
    assert actions
    for action in actions:
        assert action.winfo_ismapped(),action.cget('text')
        assert action.winfo_rooty()>=top.winfo_rooty(),action.cget('text')
        assert action.winfo_rooty()+action.winfo_height()<=top.winfo_rooty()+top.winfo_height(),action.cget('text')
        assert action.winfo_rootx()+action.winfo_width()<=top.winfo_rootx()+top.winfo_width(),action.cget('text')


def test_new_guide_does_not_inherit_old_suppression_but_respects_new_choice():
    assert guide_required({})
    assert guide_required({'no_remind':True,'no_open_home':True})
    assert not guide_required({'no_remind':True,'release_guide_revision':GUIDE_REVISION})
    assert guide_required({'no_remind':False,'release_guide_revision':GUIDE_REVISION})


@pytest.mark.parametrize('scale',(1.,1.5,2.,2.5))
@pytest.mark.parametrize('screen',((800,600),(1280,720)))
def test_scaled_long_dialog_keeps_actions_visible_and_body_scrolls(ui_root,scale,screen):
    old=float(ui_root.tk.call('tk','scaling'));ui_root.tk.call('tk','scaling',scale*96/72)
    try:
        layout=ScrollDialog(ui_root,'布局检查')
        layout.label('切换存档。'+('关闭状态尚未确认，请核对。\n'*35))
        tk.Checkbutton(layout.footer,text='关闭此功能').pack(anchor='w')
        for text in ('好的','恢复关闭前'):tk.Button(layout.footer,text=text).pack(side='left')
        top=layout.show(width=650,height=330,screen=screen)
        visible_actions(top)
        assert top.winfo_height()<=screen[1]-80
        assert layout.canvas.yview()[1]<1
        before=layout.canvas.yview()[0];layout._units(9);top.update_idletasks()
        assert layout.canvas.yview()[0]>before
        top.geometry(f'{top.winfo_width()}x{top.minsize()[1]}');top.update_idletasks();visible_actions(top)
        top.destroy()
    finally:ui_root.tk.call('tk','scaling',old)


def test_guard_disable_checkbox_is_inverse_and_linked_to_memory_page(ui_root,tmp_path):
    from test_feature_memory_r37 import owner,drain
    o=owner(tmp_path);o.root=ui_root;o._memory_dialog=None;o.cheat_states={'mouse_pointer':False}
    o._memory_guard_pending=True;o._memory_restore_for_entry=lambda:None
    o._memory_guard_var=tk.BooleanVar(master=ui_root,value=True)
    FeatureMemoryUI.show_memory_transition(o);top=o._memory_dialog
    controls=list(walk(top));switch=next(w for w in controls if isinstance(w,tk.Checkbutton))
    assert switch.cget('text')=='关闭此功能'
    assert not switch.getvar(switch.cget('variable'))==switch.cget('onvalue')
    labels='\n'.join(w.cget('text') for w in controls if isinstance(w,tk.Label))
    assert '“好的”' not in labels and '“恢复关闭前”' not in labels and '右上角' in labels
    visible_actions(top)
    switch.invoke();drain(o)
    assert not o.feature_memory.data['guard'] and not o._memory_guard_var.get()
    # On the memory page, enabling protection must uncheck "disable" here.
    o.memory_setting('guard',True);drain(o)
    assert o._memory_dialog_guard.get() and o._memory_guard_var.get()
    switch.invoke();drain(o)
    next(w for w in controls if isinstance(w,tk.Button) and w.cget('text')=='好的').invoke()
    assert not o._memory_pointer_override and not o.cheat_states['mouse_pointer']
    assert o._memory_dialog is None and not o.feature_memory.data['guard']


@pytest.fixture(scope='module')
def main():
    value=importlib.machinery.SourceFileLoader('dialogs_r49_main',str(ROOT/'KingdomTrainer.pyw')).load_module()
    value.queue_author_homepage=lambda *args:None
    return value


def notice_owner(main,ui_root,tmp_path,prefs):
    path=tmp_path/'preferences.json';path.write_text(json.dumps(prefs),encoding='utf-8')
    o=NS(root=ui_root,_get_user_preferences_path=lambda:str(path),open_rights_protection_toolbox=lambda:None)
    o._load_user_preferences=lambda:main.TrainerGUI._load_user_preferences(o)
    o._save_user_preferences=lambda data:main.TrainerGUI._save_user_preferences(o,data)
    return o,path


@pytest.mark.parametrize('scale',(1.,1.5,2.,2.5))
def test_first_popup_actual_layout_and_confirm_preserve_other_preferences(main,ui_root,tmp_path,scale):
    old=float(ui_root.tk.call('tk','scaling'));ui_root.tk.call('tk','scaling',scale*96/72)
    try:
        o,path=notice_owner(main,ui_root,tmp_path,dict(no_remind=True,no_open_home=True,window_opacity=72,
            minimap_mode='text',workshop_ack=True))
        main.TrainerGUI.show_anti_scalper_notice(o,manual_click=False)
        top=o._release_notice_window;visible_actions(top)
        layout=top._scroll_dialog
        assert top._initial_text_fit_done and layout.scroll.winfo_ismapped()
        # A bullet has its own column; it cannot wrap into an orphan line.
        labels=[w for w in walk(top) if isinstance(w,tk.Label)]
        assert all(not w.cget('text').startswith('• ') for w in labels)
        # Do not overwrite settings changed while the notice was open.
        current=json.loads(path.read_text(encoding='utf-8'));current['new_setting']='keep'
        path.write_text(json.dumps(current),encoding='utf-8')
        agreement=top._agreement_dialog
        button=agreement.enter
        assert button.cget('state')=='normal'
        button.invoke()
        assert not json.loads(path.read_text(encoding='utf-8')).get('agreement_accepted')
        agreement.layout._units(10000);ui_root.update()
        assert agreement.read_end
        agreement.confirmation.set(agreement.document['confirmation_phrase'])
        button.invoke()
        saved=json.loads(path.read_text(encoding='utf-8'))
        assert saved['release_guide_revision']==GUIDE_REVISION and saved['no_remind']
        assert saved['new_setting']=='keep' and saved['window_opacity']==72 and saved['minimap_mode']=='text'
        assert not guide_required(saved)
        main.TrainerGUI.show_anti_scalper_notice(o,manual_click=False)
        assert o._release_notice_window is None
        # The About-page manual entry remains available.
        main.TrainerGUI.show_anti_scalper_notice(o,manual_click=True)
        o._release_notice_window.destroy()
    finally:ui_root.tk.call('tk','scaling',old)


def test_fresh_profile_gets_unchecked_choices_and_repeat_start_rule(main,ui_root,tmp_path):
    o,path=notice_owner(main,ui_root,tmp_path,{})
    main.TrainerGUI.show_anti_scalper_notice(o,manual_click=False)
    top=o._release_notice_window;controls=[w for w in walk(top) if isinstance(w,tk.Checkbutton)]
    assert len(controls)==2 and all(not bool(top.getvar(w.cget('variable'))) for w in controls)
    # Suppress external browser for this isolated test by choosing its UI option.
    top._agreement_dialog.no_home.set(True)
    top._agreement_dialog.layout._units(10000);ui_root.update()
    top._agreement_dialog.confirmation.set(top._agreement_dialog.document['confirmation_phrase'])
    top._agreement_dialog.enter.invoke()
    saved=json.loads(path.read_text(encoding='utf-8'))
    assert saved['release_guide_revision']==GUIDE_REVISION and saved['no_open_home']
    assert guide_required(saved)  # User did not choose "do not remind".
