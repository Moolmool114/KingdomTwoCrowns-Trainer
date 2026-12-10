"""Exercise the real compact startup dialog without touching the system clipboard."""
from ui_language import current_language, set_language
from startup_agreement import PHRASES, agreement_document
from test_consent_records_r85 import dialog


def test_fixed_dialog_shows_both_click_errors_and_copies_current_phrase(ui_root,tmp_path,monkeypatch):
    d,state,events=dialog(ui_root,tmp_path)
    background=d.motion.background_quiet
    enabled=d.motion.enabled
    locale=current_language()
    try:
        d.motion.set_enabled(True)
        d.motion.set_background_quiet(False)
        assert 450<d.top.winfo_height()<=600
        assert d.top.winfo_width()>=760
        assert d.layout.canvas.winfo_height() >= d.top.winfo_height()*.60
        assert not d.read_end and d.layout.canvas.yview()[1]<1
        d.enter.invoke()
        assert d._prompt_errors=={'read','phrase'}
        assert not d.accepted and not events and not state
        for label in (d.input_label,d.phrase_hint):
            anim=d.motion.tracks['agreement-prompt',label]
            anim.paint(.25)
            assert label.pack_info()['padx'] in ('3 0',(3,0))
            assert label.cget('fg')=='#fff1cb'
        d.layout.canvas.yview_moveto(1.)
        ui_root.update()
        assert d.read_end
        d.enter.invoke()
        assert ('agreement-prompt',d.input_label) not in d.motion.tracks
        assert ('agreement-prompt',d.phrase_hint) in d.motion.tracks
        copied=[]
        monkeypatch.setattr(d.top,'clipboard_clear',lambda:None)
        monkeypatch.setattr(d.top,'clipboard_append',copied.append)
        d.copy_button.invoke()
        assert copied==[PHRASES['zh']] and d.entry.get()==''
        d.change_language('en')
        assert not d.read_end and d.entry.get()=='' and not d._prompt_errors
        d.copy_button.invoke()
        assert copied[-1]==PHRASES['en'] and d.entry.get()==''
        d.confirmation.set(PHRASES['en'])
        d.enter.invoke()
        assert not d.accepted and d._prompt_errors=={'read'}
        d.layout.canvas.yview_moveto(1.)
        ui_root.update()
        d.enter.invoke()
        assert d.accepted and events==[(True,True)]
    finally:
        if not d.closed:d.close()
        d.motion.set_enabled(enabled)
        d.motion.set_background_quiet(background)
        set_language(ui_root,locale)


def test_agreement_text_contains_the_new_terms_in_both_languages():
    zh, en = agreement_document('zh'), agreement_document('en')
    merged = [' '.join(' '.join(row['paragraphs']) for row in r['sections']) for r in (zh,en)]
    assert '不可再许可' in merged[0] and '不承担提供更新' in merged[0]
    assert '[联系方式]' in merged[0] and '重大过失' in merged[0]
    assert 'malicious code' in merged[1] and 'gross negligence' in merged[1]
    assert zh['title']=='用户协议与免责声明'
    assert en['title']=='User agreement & disclaimer'
    assert len(zh['sections'])==len(en['sections'])==13
    assert tuple(row['title'] for row in zh['sections'][:5])==(
        '免费发布','用户协议','数据与隐私','用户体验改善计划','免责声明与使用许可条款')
    assert zh['sections'][-1]['title']=='免费发布渠道'
