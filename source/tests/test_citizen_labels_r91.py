"""Original label coverage and bounded warm-path font measurements in real Tk."""
import tkinter as tk
import tkinter.font as tf
import pytest
from citizen_labels import draw_citizen_label
from entity_hud import citizen_record
from test_hud_coverage_r40 import CitizenReader

@pytest.mark.parametrize('armour,threshold,due',[(False,0,True),(False,3,False),(True,0,False)])
def test_only_coins_payable_to_monarch_are_red(armour,threshold,due):
    import struct
    r=CitizenReader('knight' if armour else 'worker');read=r.read_mem
    r.read_mem=lambda p,n: (bytes([armour]) if p==r.character+0x44 else struct.pack('<i',threshold) if p==0x1100000+0x28 else read(p,n))
    assert r.row()['tax_due'] is due


def test_real_tk_keeps_complete_text_and_red_digits_with_bounded_warm_cache(ui_root,monkeypatch):
    import ui_language
    monkeypatch.setattr(ui_language,'_locale','zh')
    canvas=tk.Canvas(ui_root)
    try:
        font=('Arial',12);label='[工匠] 2/2(持币:12)'
        draw_citizen_label(canvas,150,30,label,'white',font,True)
        assert ''.join(canvas.itemcget(i,'text') for i in canvas.find_all())==label
        assert [canvas.itemcget(i,'fill') for i in canvas.find_all()]==['white','#FF5252','white']
        measured=canvas._citizen_font_metrics[font]
        original=measured.measure;calls=[]
        measured.measure=lambda text:calls.append(text) or original(text)
        canvas.delete('all')
        for _ in range(100):draw_citizen_label(canvas,150,30,label,'white',font,True);canvas.delete('all')
        assert not calls
        for i in range(600):
            draw_citizen_label(canvas,150,30,f'[工匠] 2/2(持币:{i})','white',font,True);canvas.delete('all')
        assert len(canvas._citizen_label_widths)==512
        draw_citizen_label(canvas,150,30,label,'white',font,False)
        assert len(canvas.find_all())==1 and canvas.itemcget(canvas.find_all()[0],'text')==label
    finally:canvas.destroy()


def test_warm_tax_rule_cache_has_no_extra_game_reads_and_is_scene_bound():
    r=CitizenReader('worker');r.row();r.calls.clear()
    r.row()
    assert r.calls==[(r.damage+0x58,8),(r.damage+0x100,10)]
    r._scene_generation=1;r.calls.clear();r.row()
    assert len(r.calls)==4 and len(r._hud_tax_terms[1])==1


def test_english_red_digits_are_measured_after_translation(ui_root,monkeypatch):
    import ui_language
    monkeypatch.setattr(ui_language,'_locale','en');canvas=tk.Canvas(ui_root)
    try:
        draw_citizen_label(canvas,150,30,'[工匠] 2/2(持币:12)','white',('Arial',12),True)
        text=''.join(canvas.itemcget(i,'text') for i in canvas.find_all())
        assert text=='[Builder] 2/2(Coins:12)'
        assert canvas.itemcget(canvas.find_all()[1],'fill')=='#FF5252'
        assert list(canvas._citizen_label_widths)[0][1]==text
    finally:canvas.destroy()
