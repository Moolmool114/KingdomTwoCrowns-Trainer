from types import SimpleNamespace as NS
from unittest.mock import Mock
import json,tkinter as tk,zipfile
import pytest
from exit_survey import ExitSurveyUI,rating_prefill
from feedback import FeedbackWindow,FeedbackStore,anonymous_url

@pytest.mark.parametrize('stars',[1,2,3,4,5])
def test_rating_is_an_explicit_choice_in_normal_feedback_format(stars,tmp_path):
    data=rating_prefill(stars,'完整中文意见')
    assert f'{stars}/5' in data['description']
    assert data['context_extra']['usage_rating']['stars']==stars
    store=FeedbackStore(tmp_path)
    report=store.prepare(**{key:data[key] for key in ('kind','category','title','description')},context=data['context_extra'],include_logs=False,include_fingerprint=False)
    assert 'report_body=' in anonymous_url(report)
    with zipfile.ZipFile(report['zip_path']) as z:
        context=json.loads(z.read('运行信息.json'))
        assert context['usage_rating']['stars']==stars

@pytest.mark.parametrize('stars',[0,6,-1,True,None,'5'])
def test_invalid_or_unselected_stars_are_not_silently_five(stars):
    with pytest.raises(ValueError):rating_prefill(stars,'')

def test_first_exit_is_local_once_even_after_relaunch():
    prefs={};o=ExitSurveyUI();o._load_user_preferences=lambda:dict(prefs)
    o._save_user_preferences=lambda p:prefs.update(p);o.show_exit_survey=Mock();o.log=Mock()
    assert not o.exit_survey_gate() and prefs['exit_survey_seen']
    o.show_exit_survey.assert_called_once()
    other=ExitSurveyUI();other._load_user_preferences=lambda:dict(prefs)
    other.show_exit_survey=Mock()
    assert other.exit_survey_gate();other.show_exit_survey.assert_not_called()

def test_survey_stars_are_optional_and_skip_runs_real_close(ui_root):
    o=ExitSurveyUI();o.root=ui_root;o.on_close=Mock();o.show_exit_survey();o._exit_survey_window.withdraw()
    assert o._survey_pointer_override
    o.show_exit_rating();assert o._survey_rating.get()==0
    o.submit_exit_rating();assert '选择' in o._survey_error.get()
    o.set_exit_rating(3);assert sum(button.cget('text')=='★' for button in o._survey_stars)==3
    o.finish_exit_survey();assert not o._survey_pointer_override and o._exit_survey_ready
    o.on_close.assert_called_once()

def test_problem_path_opens_about_and_existing_feedback(ui_root):
    o=ExitSurveyUI();o.root=ui_root;o.open_about_window=Mock();o.open_feedback=Mock();o.show_exit_survey();o._exit_survey_window.withdraw()
    o.show_exit_problem();o.open_survey_feedback()
    o.open_about_window.assert_called_once();o.open_feedback.assert_called_once_with(None)
    assert not o._survey_pointer_override

def test_rating_prefill_keeps_standard_privacy_and_does_not_submit(ui_root,tmp_path):
    store=FeedbackStore(tmp_path);window=FeedbackWindow(ui_root,store,lambda:{'base':True},[]);window.top.withdraw()
    try:
        window.prefill(rating_prefill(4,'建议'))
        assert window.kind.get()=='使用评价' and window.title.get()=='使用评价 · 4星'
        assert '4/5' in window.rating_heading.cget('text')
        assert window.description.get('1.0','end-1c')=='建议'
        assert not window.with_logs.get() and not window.with_fingerprint.get() and window.with_device.get()
        assert window._rating_stars==4 and window.rating_mode
        assert window.prepared is None and not window.busy and store.history()==[]
    finally:window.close()
