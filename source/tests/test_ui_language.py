"""Exercise actual Tk display separately from canonical settings and commands."""
from pathlib import Path
import json,tkinter as tk
from tkinter import ttk,messagebox
import tkinter.font as font
import pytest
import ui_language as lang

@pytest.fixture
def english(ui_root):
    lang.set_language(ui_root,'en')
    yield ui_root
    lang.set_language(ui_root,'zh')

def raw(w,key='text'):return str(w.tk.call(w._w,'cget','-'+key))

def test_labels_and_live_switch_preserve_canonical(english):
    frame=tk.Frame(english);label=tk.Label(frame,text='无限耐力');label.pack()
    assert raw(label)=='Infinite stamina' and label.cget('text')=='无限耐力'
    lang.set_language(english,'zh');assert raw(label)=='无限耐力'
    label.configure(text='游戏内鼠标指针')
    lang.set_language(english,'en');assert raw(label)=='In-game mouse pointer'
    lang.set_language(english,'zh');assert raw(label)=='游戏内鼠标指针'
    frame.destroy()

def test_original_variables_and_user_text_untouched(english):
    frame=tk.Frame(english);state=tk.StringVar(english,value='等待连接')
    label=tk.Label(frame,textvariable=state)
    proxy=raw(label,'textvariable')
    assert state.get()=='等待连接' and english.tk.globalgetvar(proxy)=='Not connected'
    state.set('已开启');assert english.tk.globalgetvar(proxy)=='On'
    entry=tk.Entry(frame,textvariable=state);text=tk.Text(frame)
    text.insert('1.0','我的意见 / custom report 123')
    assert raw(entry,'textvariable')==str(state) and entry.get()=='已开启'
    lang.set_language(english,'zh');assert english.tk.globalgetvar(proxy)=='已开启'
    lang.set_language(english,'en');assert state.get()=='已开启'
    assert text.get('1.0','end-1c')=='我的意见 / custom report 123'
    frame.destroy();assert str(state) not in lang._bindings

def test_menu_values_commands_and_combo_remain_canonical(english):
    frame=tk.Frame(english);choice=tk.StringVar(english,value='像素全景');events=[]
    button=tk.Menubutton(frame,textvariable=choice);menu=tk.Menu(button,tearoff=0)
    for value in ('像素全景','地点图鉴'):
        menu.add_radiobutton(label=value,variable=choice,value=value,command=lambda:events.append(choice.get()))
    assert menu.entrycget(1,'label')=='Location guide'
    menu.invoke(1);assert events==['地点图鉴'] and choice.get()=='地点图鉴'
    assert english.tk.globalgetvar(raw(button,'textvariable'))=='Location guide'
    combo=ttk.Combobox(frame,textvariable=choice,values=('像素全景','地点图鉴'),state='readonly')
    combo.current(0);assert combo.get()==choice.get()=='像素全景'
    assert tuple(combo.tk.splitlist(combo.tk.call(combo._w,'cget','-values')))==('Pixel panorama','Location guide')
    lang.set_language(english,'zh');assert tuple(combo.cget('values'))==('像素全景','地点图鉴')
    lang.set_language(english,'en');assert combo.get()=='像素全景'
    frame.destroy();assert str(choice) not in lang._bindings

def test_canvas_translation_measurement_and_bounded_metadata(english):
    c=tk.Canvas(english);f=font.Font(english,family='Segoe UI',size=12)
    i=c.create_text(0,0,text='王城');assert c.itemcget(i,'text')=='Keep'
    c.itemconfigure(i,text='流民营');assert c.itemcget(i,'text')=='Vagrant camp'
    assert f.measure('王城')==f.measure('Keep')
    lang.set_language(english,'zh');assert c.itemcget(i,'text')=='流民营'
    lang.set_language(english,'en');assert c.itemcget(i,'text')=='Vagrant camp'
    for _ in range(100):
        j=c.create_text(0,0,text='农夫');c.delete(j)
    assert len(c._i18n_canvas)==1
    c.delete('all');assert not c._i18n_canvas
    c.destroy()

def test_shared_variable_lives_until_last_display_destroyed(english):
    state=tk.StringVar(english,value='未开启');a=tk.Label(english,textvariable=state);b=tk.Label(english,textvariable=state)
    a.destroy();state.set('已关闭');assert english.tk.globalgetvar(raw(b,'textvariable'))=='Off'
    b.destroy();assert str(state) not in lang._bindings

def test_preference_is_separate_from_game_and_other_settings(ui_root,tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path));path=tmp_path/'kingdom_trainer_user_preferences.json'
    path.write_text(json.dumps({'workshop_ack':True,'ui_language':'zh'}),encoding='utf-8')
    try:
        assert lang.bootstrap(ui_root,['--lang','en'])=='en'
        lang.set_language(ui_root,'en',persist=True)
        assert json.loads(path.read_text(encoding='utf-8'))=={'workshop_ack':True,'ui_language':'en'}
    finally:lang.set_language(ui_root,'zh')

def test_chinese_restores_original_tk_methods(ui_root):
    original=tk.Misc._options
    lang.set_language(ui_root,'en');assert tk.Misc._options is not original
    lang.set_language(ui_root,'zh');assert tk.Misc._options is original and not lang._originals

def test_dynamic_values_remain_readable(english):
    assert lang.tr('P1  金币 25  宝石 3')=='P1  Coins 25  Gems 3'
    assert lang.tr('修改器版本 v3.0.0 R63 · 个人独立开源项目')=='Trainer v3.0.0 R63 · Independent open-source project'
    assert lang.tr('匿名设备编号：KTC-abc')=='Anonymous device ID: KTC-abc'

def test_menu_reconfigure_remains_reversible(english):
    menu=tk.Menu(english,tearoff=0);menu.add_command(label='关闭')
    menu.entryconfigure(0,label='好的');assert menu.entrycget(0,'label')=='OK'
    lang.set_language(english,'zh');assert menu.entrycget(0,'label')=='好的'
    lang.set_language(english,'en');assert menu.entrycget(0,'label')=='OK'
    menu.delete(0,'end');menu.add_command(label='关闭')
    lang.set_language(english,'zh');assert menu.entrycget(0,'label')=='关闭'
    menu.destroy()

def test_tree_heading_query_does_not_become_invalid_widget_option(english):
    tree=ttk.Treeview(english,columns=('title',),show='headings');tree.heading('title',text='标题')
    assert tree.heading('title','text')=='Title'
    lang.set_language(english,'zh');assert tree.heading('title','text')=='标题'
    lang.set_language(english,'en');assert tree.heading('title','text')=='Title'
    tree.destroy()

@pytest.mark.parametrize('contents',('[]','null','{bad json'))
def test_invalid_preferences_fall_back_without_blocking_startup(ui_root,tmp_path,monkeypatch,contents):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path))
    (tmp_path/'kingdom_trainer_user_preferences.json').write_text(contents,encoding='utf-8')
    try:assert lang.bootstrap(ui_root,[]) in ('zh','en')
    finally:lang.set_language(ui_root,'zh')
