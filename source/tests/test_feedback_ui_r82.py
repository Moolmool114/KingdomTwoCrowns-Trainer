"""Feedback composer, local receipt and submission compatibility checks."""
import tkinter as tk,urllib.parse,zipfile
from queue import Queue
from time import monotonic, sleep
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
import feedback,feedback_form_ui as form,ui_language as lang
from feedback import FeedbackWindow,FeedbackStore,CATEGORIES


def descendants(w):
    for child in w.winfo_children():
        yield child
        yield from descendants(child)


@pytest.fixture
def window(ui_root,tmp_path):
    context=Mock(side_effect=AssertionError('Opening or navigating must not collect diagnostics'))
    value=FeedbackWindow(ui_root,FeedbackStore(tmp_path),context,Mock(side_effect=AssertionError('No logs before preparation')))
    yield value
    if not value.closed:value.close()


def test_catalog_retains_legacy_classification_and_covers_recent_features():
    old={'启动与游戏连接': ('软件无法启动', '检测不到游戏', '进程读写或权限错误', '不同游戏版本兼容'), '金币、宝石与国库': ('撒币或免费消费', '钱袋溢出与补给', '居民存钱与国库余额', '宝石消费或显示'), '建造与防护': ('快速建造与自动建造', '城墙或建筑耐久', '子民、骑士伤害保护', '城墙摧毁提示'), '坐骑与随行伙伴': ('坐骑体力或技能', '猎犬与狼崽防盗', '隐士保护', '坐骑或伙伴识别'), '传送与位置': ('地点与按钮不对应', '传送后人物或镜头异常', '传送重置与落地', '地图地点缺失'), '小地图与时钟': ('像素全景或地点图鉴', '实景缩略图采集', '文字地图或地点名称', '游戏时钟与日期'), '血条与统计 HUD': ('血条合并或文字重叠', '屏幕边缘位置偏移', 'NPC 名称或颜色', '首领血条与人口统计'), '性能与窗口显示': ('游戏或 HUD 卡顿', '页面滚动或窗口缩放', '高占用与刷新率', '透明度、置顶或多屏'), '速度与快捷键': ('君主或 NPC 速度', '快捷键冲突或失效', '滑条显示与滚轮', '按键状态与开关提示'), '开发者工坊': ('按钮或开关没有效果', '开关状态不同步', '首次提醒或高危遮罩', '原生调试功能异常'), '战役与挑战岛': ('战役专属功能', '恐怖岛', '骷髅岛或瘟疫岛', '贸易商路或失落海岛'), '存档、崩溃与其他': ('切换或加载存档闪退', '正常游玩中崩溃', '更新、签名或误报', '其他问题或新功能建议')}
    for group,names in old.items():assert set(names)<=set(CATEGORIES[group])
    topics=' '.join(name for names in CATEGORIES.values() for name in names)
    for token in ('施工','战报','驻军','祝福','降级','投币','财政官','农庄','马厩','0级','树木','分屏','记忆','回档','跨岛','工匠','农夫','认领'):
        assert token in topics


@pytest.mark.parametrize('query,expected',[('财政官','钱袋容量无限与财政官返币'),('施工','施工进度条与施工清单'),('农庄','农庄与马厩数量上限'),('认领','认领码与反馈进展')])
def test_search_selects_canonical_topic_without_collecting_or_new_timers(window,query,expected):
    before=set(window.top.tk.call('after','info'))
    window.query.set(query)
    assert any(name==expected for group,name in window._topic_matches)
    i=next(i for i,(_,name) in enumerate(window._topic_matches) if name==expected)
    window.matches.selection_clear(0,'end');window.matches.selection_set(i);form.select_match(window)
    assert window.subtype.get()==expected and window.query.get()==''
    assert set(window.top.tk.call('after','info'))==before
    window.context_factory.assert_not_called()


def test_switching_kind_and_classification_keeps_written_description(window):
    window.description.insert('1.0','Written issue / 已写正文')
    window.title.set('My title');form.change_kind(window,'功能建议')
    assert window.description_label.cget('text')=='建议内容' and not window.incident_row.winfo_manager()
    for i in range(40):
        window.group.set(tuple(CATEGORIES)[i%len(CATEGORIES)]);window.select_group()
    assert len([c for c in window.sub_choices.winfo_children() if isinstance(c,tk.Menu)])==1
    form.change_kind(window,'问题反馈')
    assert window.title.get()=='My title' and window.description.get('1.0','end-1c')=='Written issue / 已写正文'
    assert window.incident_row.winfo_manager()=='pack'


@pytest.mark.parametrize('size',['720x460','900x700','1120x830'])
def test_fixed_footer_and_scrollable_body_fit_actual_window(window,size):
    window.top.geometry(size);window.top.update()
    W=window.top.winfo_width();H=window.top.winfo_height()
    assert window.footer.winfo_y()+window.footer.winfo_height()<=H
    for b in window.actions:
        assert b.winfo_rootx()>=window.top.winfo_rootx()
        assert b.winfo_rootx()+b.winfo_width()<=window.top.winfo_rootx()+W
    window.scroll.yview_moveto(1);window.top.update_idletasks()
    assert window.aside.winfo_manager()=='grid'
    assert window.content.winfo_height()>=window.aside.winfo_y()+window.aside.winfo_height()
    assert window.scrollbar.winfo_exists()


def test_english_choices_keep_canonical_payload_and_support_english_search(window,ui_root):
    try:
        lang.set_language(ui_root,'en')
        assert lang.tr('反馈回执') == 'Feedback receipt'
        window.query.set('banker');assert any('财政官' in name for _,name in window._topic_matches)
        window.group.set('战报、驻军与祝福');window.select_group()
        # Radio menu changes the source variable, not the translated display proxy.
        window.sub_choices.menu.invoke(3)
        assert window.group.get()=='战报、驻军与祝福' and window.subtype.get()=='逐墙驻军详情'
        proxy=window.group_choices.tk.call(window.group_choices._w,'cget','-textvariable')
        assert window.top.tk.globalgetvar(proxy)=='Battle reports, garrisons & blessings'
        window.description.insert('1.0','Original typed text 原文')
        assert window.description.get('1.0','end-1c')=='Original typed text 原文'
        for group,values in CATEGORIES.items():
            assert not lang.CJK.search(lang.tr(group)),group
            for name in values:assert not lang.CJK.search(lang.tr(name)),name
    finally:lang.set_language(ui_root,'zh')


@pytest.mark.parametrize('kind', ['问题反馈', '功能建议', '使用评价'])
def test_paused_issuance_keeps_manual_submission_and_receipt(window, monkeypatch, kind):
    from exit_survey import rating_prefill
    import feedback_claim

    if kind == '使用评价':
        window.prefill(rating_prefill(4, '测试评价'))
    else:
        form.change_kind(window, kind)
        window.title.set('测试标题')
        window.description.insert('1.0', '测试说明')
    labels = {widget.cget('text') for widget in descendants(window.aside) if 'text' in widget.keys()}
    assert '反馈回执' in labels
    assert not {'认领凭条', '生成认领码'} & labels

    posted = Queue()
    monkeypatch.setattr(window, '_post', posted.put)
    monkeypatch.setattr(window, 'context_factory', lambda: {})
    monkeypatch.setattr(window, 'log_files', ())
    monkeypatch.setattr(window, 'copy', Mock())
    monkeypatch.setattr(feedback, 'check_anonymous', lambda: True)
    monkeypatch.setattr(feedback.os, 'startfile', Mock())
    browser = Mock(return_value=True)
    monkeypatch.setattr(feedback.webbrowser, 'open', browser)
    issuer = Mock(side_effect=AssertionError('Paused claim path reached'))
    monkeypatch.setattr(feedback_claim, 'generate_claim', issuer)
    window.with_claim.set(True)  # Exercise a stale request even though there is no control.
    window.top.update_idletasks()
    window.actions[-1].invoke()
    assert window.busy, window.status.get()
    deadline = monotonic() + 8
    while posted.empty() and monotonic() < deadline:
        window.top.update()
        sleep(.012)
    assert not posted.empty(), window.status.get()
    posted.get_nowait()()

    report = window.prepared
    assert report is not None, window.status.get()
    assert report['kind'] == kind and report['report_id'].startswith('FB-')
    assert not {'claim_code', 'claim_verifier'} & report.keys()
    assert zipfile.is_zipfile(report['zip_path'])
    assert window.store.history()[0]['status'] == 'anonymous_browser_opened'
    assert [button.cget('text') for button in descendants(window.receipt)
            if isinstance(button, tk.Button)] == ['复制编号']
    browser.assert_called_once_with(feedback.anonymous_url(report))
    payload = urllib.parse.parse_qs(urllib.parse.urlparse(browser.call_args.args[0]).query)
    assert report['report_id'] in payload['report_body'][0]
    assert '认领校验' not in payload['report_body'][0]
    issuer.assert_not_called()


def test_receipt_masks_secret_but_copies_original_and_zip_only_has_digest(window, monkeypatch):
    from feedback_claim import claim_verifier
    monkeypatch.setattr(feedback, 'CLAIM_CODES_PAUSED', False)
    report=window.store.prepare(kind='问题反馈',category='战报、驻军与祝福 / 逐墙驻军详情',title='Garrison issue',description='No report',context={},include_logs=False,include_fingerprint=False,include_claim=True)
    form.receipt(window,report);entries=[c for c in window.receipt.winfo_children() if isinstance(c,tk.Entry)]
    assert entries[-1].cget('show')=='•'
    buttons=[c for c in descendants(window.receipt) if isinstance(c,tk.Button)]
    buttons[-1].invoke();assert window.top.clipboard_get()==report['claim_code']
    query=urllib.parse.parse_qs(urllib.parse.urlparse(feedback.anonymous_url(report)).query)
    assert set(query)=={'report_title','report_body'} and claim_verifier(report['claim_code']) in query['report_body'][0]
    assert report['claim_code'] not in query['report_body'][0]
    with zipfile.ZipFile(report['zip_path']) as z:
        assert all(report['claim_code'].encode() not in z.read(name) for name in z.namelist())


def test_preview_reads_one_selected_file_not_all_logs(window,monkeypatch):
    report=window.store.prepare(kind='问题反馈',category='小地图与时钟 / 像素全景或地点图鉴',title='Map issue',description='Description',context={},include_logs=False,include_fingerprint=False)
    original=zipfile.ZipFile.read;reads=[]
    def read(z,name,*args,**kw):reads.append(name);return original(z,name,*args,**kw)
    monkeypatch.setattr(zipfile.ZipFile,'read',read)
    form.preview(window,report)
    assert reads==['诊断摘要.md']
    children=[c for c in window.top.winfo_children() if isinstance(c,tk.Toplevel)]
    children[-1].destroy()


def test_history_keeps_code_optional_and_public_progress_distinct(ui_root,tmp_path,monkeypatch):
    store=FeedbackStore(tmp_path)
    monkeypatch.setattr(feedback, 'CLAIM_CODES_PAUSED', False)
    for include in (False,True):store.prepare(kind='问题反馈',category='建造与防护 / 建筑降级与隐士改造塔',title=str(include),description='Example',context={},include_logs=False,include_fingerprint=False,include_claim=include)
    opened=Mock();monkeypatch.setattr(__import__('webbrowser'),'open',opened)
    top=form.history(ui_root,store)
    try:
        top.update_idletasks()
        for i,row in enumerate(store.history()):
            top.tree.selection_set(str(i));top.tree.event_generate('<<TreeviewSelect>>');top.update()
            claim=next(b for key,b in top.receipt_controls if key=='claim_code')
            assert str(claim.cget('state'))==('normal' if row.get('claim_code') else 'disabled')
            if row.get('claim_code'):claim.invoke();assert top.clipboard_get()==row['claim_code']
        buttons={w.cget('text'):w for w in descendants(top) if isinstance(w,tk.Button)}
        buttons['查看反馈进展'].invoke();buttons['认领反馈'].invoke()
        from feedback_claim import PROGRESS_BOARD,PUBLIC_BOARD
        assert [c.args[0] for c in opened.call_args_list]==[PROGRESS_BOARD,PUBLIC_BOARD]
    finally:top.destroy()


def test_archived_claim_cannot_be_reused_or_opened_from_current_ui(window, ui_root, monkeypatch):
    from pathlib import Path
    from feedback_claim import PROGRESS_BOARD

    with monkeypatch.context() as earlier:
        earlier.setattr(feedback, 'CLAIM_CODES_PAUSED', False)
        report = window.store.prepare(kind='问题反馈', category='启动与游戏连接 / 软件无法启动',
            title='Earlier feedback', description='Example', context={}, include_logs=False, include_claim=True)
    secret, verifier = report['claim_code'], report['claim_verifier']
    metadata = Path(report['folder']) / 'metadata.json'
    saved = metadata.read_bytes()

    form.receipt(window, report)
    window.copy('previous clipboard value')
    window.copy(secret, claim=True)
    assert window.top.clipboard_get() == 'previous clipboard value'
    form.preview(window, report)
    preview = next(child for child in window.top.winfo_children() if isinstance(child, tk.Toplevel))
    result_list = next(child for child in descendants(preview) if isinstance(child, tk.Listbox))
    result_list.selection_clear(0, 'end')
    result_list.selection_set(result_list.get(0, 'end').index('问题描述.md'))
    result_list.event_generate('<<ListboxSelect>>')
    preview.update()
    description = next(child for child in descendants(preview) if isinstance(child, tk.Text))
    assert verifier not in description.get('1.0', 'end')
    assert verifier not in feedback.anonymous_url(report)
    assert verifier not in feedback.redact(report['body'])

    opened = Mock()
    monkeypatch.setattr(__import__('webbrowser'), 'open', opened)
    top = form.history(ui_root, window.store)
    try:
        for page in (window.receipt, preview, top):
            labels = {child.cget('text') for child in descendants(page) if 'text' in child.keys()}
            assert not {'认领码', '复制认领码', '认领反馈'} & labels
        assert {key for key, _ in top.receipt_controls} == {'report_id', 'folder', 'link'}
        next(button for key, button in top.receipt_controls if key == 'report_id').invoke()
        assert top.clipboard_get() == report['report_id']
        next(child for child in descendants(top) if isinstance(child, tk.Button)
             and child.cget('text') == '查看反馈进展').invoke()
        opened.assert_called_once_with(PROGRESS_BOARD)
        assert metadata.read_bytes() == saved
    finally:
        top.destroy()


def test_local_wheel_cannot_bubble_to_main_page(window,ui_root):
    seen=[];binding=ui_root.bind_all('<MouseWheel>',lambda e:seen.append(e.widget),add='+')
    try:
        window.top.update_idletasks();window.description.event_generate('<MouseWheel>',delta=-120,x=5,y=5)
        window.top.update();assert not seen
    finally:ui_root.unbind_all('<MouseWheel>')


@pytest.mark.parametrize('language',['zh','en'])
def test_closed_window_releases_search_trace_and_controller(ui_root,tmp_path,language):
    import gc,weakref
    try:
        lang.set_language(ui_root,language)
        w=FeedbackWindow(ui_root,FeedbackStore(tmp_path),lambda:{},[])
        w.query.set('施工');query=w.query;handle=weakref.ref(w);w.close()
        assert not query.trace_info()
        del w;ui_root.update();gc.collect();assert handle() is None
    finally:lang.set_language(ui_root,'zh')


@pytest.mark.parametrize('scale',[2.,3.,4.])
def test_high_dpi_has_reachable_footer_and_no_outer_horizontal_overflow(ui_root,tmp_path,scale):
    old=float(ui_root.tk.call('tk','scaling'));ui_root.tk.call('tk','scaling',scale)
    w=None
    try:
        w=FeedbackWindow(ui_root,FeedbackStore(tmp_path),lambda:{},[]);w.top.update()
        assert w.content.winfo_width()<=w.scroll.winfo_width()
        assert w.footer.winfo_y()+w.footer.winfo_height()<=w.top.winfo_height()
        for b in w.actions:assert b.winfo_rootx()+b.winfo_width()<=w.top.winfo_rootx()+w.top.winfo_width()
        assert w.aside.winfo_y()+w.aside.winfo_height()<=w.content.winfo_height()
    finally:
        if w:w.close()
        ui_root.tk.call('tk','scaling',old)
