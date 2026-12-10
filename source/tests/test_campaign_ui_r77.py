"""Native archive layout, input containment, state separation and real content."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import tkinter as tk
import pytest

from campaign_tools_ui import CampaignToolsUI, archive_lines
from campaign_journal import CampaignJournal
from save_vault import SaveVault


class Owner(CampaignToolsUI):
    def _advisor_alive(self,top):return top is not None and bool(top.winfo_exists())
    def _advisor_wake(self):pass
    def _load_user_preferences(self):return {}
    def _save_user_preferences(self,prefs):pass
    def log(self,line):pass


@pytest.fixture
def owner(ui_root,tmp_path):
    o=Owner();o.root=ui_root;o.init_campaign_tools({});o._advisor_epoch=0
    source=tmp_path/'save';source.write_bytes(b'not a real save')
    o._campaign_vault=SaveVault(tmp_path/'v',source,lambda:False)
    o._campaign_vault.snapshot(context=dict(label='布局隔离样例'))
    o._campaign_journal=CampaignJournal(tmp_path/'j')
    o._advisor_facts={};o._latest_hud_status=None
    o._workshop_executor=NS(submit=Mock(side_effect=AssertionError('Viewing local archive must not submit jobs')))
    o.open_campaign_tools()
    yield o
    if o._advisor_alive(o._campaign_window):o._campaign_window.destroy()


@pytest.mark.parametrize('width,height',[(700,440),(880,600),(1040,760)])
def test_footer_remains_inside_all_supported_window_sizes(owner,width,height):
    top=owner._campaign_window;top.geometry(f'{width}x{height}');top.update_idletasks()
    for button in owner._campaign_footer.winfo_children():
        assert button.winfo_rootx()>=top.winfo_rootx()
        assert button.winfo_rootx()+button.winfo_width()<=top.winfo_rootx()+top.winfo_width()
    assert owner._campaign_sheet.body.cget('size')<=-18
    assert owner._campaign_list.name_font.cget('size')<=-18
    assert owner._campaign_vault.source.read_bytes()==b'not a real save'
    assert not owner._workshop_executor.submit.called


def test_timestamp_is_full_and_uses_predictable_line_breaks(owner):
    text=owner._campaign_list._rows[0]['name'];lines=text.splitlines()
    assert len(lines[0])==10 and len(lines[1])==8
    assert '...' not in text and '…' not in text


def test_tabs_do_not_leak_selection_or_hold_hidden_restore_action(owner):
    owner._campaign_choose_tab('islands');owner.root.update_idletasks()
    assert not owner._campaign_rows and not owner._campaign_footer.winfo_children()
    assert owner._campaign_sheet.data[0]=='尚无已探索岛屿记录'
    owner._campaign_choose_tab('vault');owner.root.update_idletasks()
    assert owner._campaign_rows and len(owner._campaign_footer.winfo_children())==3


def test_wheel_is_scoped_to_toplevel_instead_of_reaching_main_page(owner):
    top=owner._campaign_window
    assert 'break' in top.bind('<MouseWheel>')
    assert owner._campaign_sheet.bind('<MouseWheel>')
    assert owner._campaign_list.bind('<MouseWheel>')


def test_word_wrapping_preserves_all_words_without_splitting_short_english_words(owner):
    font=owner._campaign_sheet.body
    lines=archive_lines('Whole save all campaign and challenge slots',font,200)
    assert ' '.join(lines)=='Whole save all campaign and challenge slots'
    assert all(font.measure(line)<=200 for line in lines)


def test_diagnostic_state_contains_no_save_content_history_labels_or_keys(owner):
    report=owner.campaign_diagnostic_report()
    assert set(report)=={'options','pending','reader_metrics','history_loaded','history_error','vault_error',
        'history_revision','history_written','battle_observing','scope','presentation','battle_hud_visible','garrison_metrics','battle_event_metrics','battle_counter_metrics'}
    assert '布局隔离样例' not in str(report) and 'not a real save' not in str(report)


def test_each_new_option_defaults_off_and_uses_a_separate_preferences_section(ui_root):
    owner=Owner();owner.root=ui_root;owner.init_campaign_tools({'advisor':{'frontline':True}})
    assert not any(owner._campaign_options.values())
    assert owner._campaign_journal is None and owner._campaign_vault is None


def test_empty_notice_does_not_take_space_from_small_window(owner):
    assert owner._campaign_notice.winfo_manager()==''


def test_long_english_blessing_status_has_its_own_wrapped_lane(owner):
    owner._campaign_list.configure(width=260);owner.root.update_idletasks()
    owner._campaign_list.set_rows([dict(name='Builder blessing',direction='',secondary='Awaiting offering')])
    owner._campaign_list._draw(260)
    texts=[owner._campaign_list.itemcget(i,'text') for i in owner._campaign_list.find_all() if owner._campaign_list.type(i)=='text']
    assert 'Awaiting offering' in texts
    assert owner._campaign_list._bounds[0][1]>=60
    owner._campaign_note='读取失败';owner._campaign_refresh()
    assert owner._campaign_notice.winfo_manager()=='pack'
    owner._campaign_note='';owner._campaign_refresh()
    assert owner._campaign_notice.winfo_manager()==''
