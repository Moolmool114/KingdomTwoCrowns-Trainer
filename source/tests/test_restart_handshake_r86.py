"""Actual async close decorators with fake work; kernel tests use helper processes."""
from concurrent.futures import Future
import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace as NS
from unittest.mock import Mock
import uuid
import pytest
from advisor_ui import advisor_close_guard
from campaign_tools_ui import campaign_close_guard
from restart_handshake import close_outcome,wait_parent


@pytest.mark.parametrize('accepted',(True,False))
def test_restart_survives_both_async_guards_until_actual_outcome(accepted):
    pending=Future();campaign=Future();callbacks=[];seen=[];cancel=Mock()
    pending.set_running_or_notify_cancel();campaign.set_running_or_notify_cancel()
    owner=NS(_restarting=True,_restart_gate=NS(cancel=cancel),running=True,
        root=NS(after=lambda delay,call:callbacks.append(call)),_advisor_future=pending,
        _advisor_wake=Mock(),_campaign_options={},_campaign_future=campaign,
        _campaign_drain=Mock(),_campaign_journal=None)
    @advisor_close_guard
    @campaign_close_guard
    @close_outcome
    def close(app):
        seen.append(app._restarting)
        if accepted:app.running=False
        return accepted
    assert close(owner) is None
    assert owner._restarting and not cancel.called
    pending.set_result(None);callbacks.pop(0)()
    assert owner._restarting and not seen and not cancel.called
    campaign.set_result(None);callbacks.pop(0)()
    assert seen==[True]
    assert cancel.call_count==int(not accepted)
    assert owner._restarting==accepted


def test_waiting_for_owned_queue_is_not_a_restart_cancellation():
    cancel=Mock();owner=NS(_restarting=True,_restart_gate=NS(cancel=cancel),_close_waiting=True)
    assert close_outcome(lambda app:False)(owner) is False
    assert owner._restarting and not cancel.called


@pytest.mark.parametrize('name',('Local\\SomethingElse','Local\\Crownwatch.Restart.0.bad',''))
def test_wait_rejects_invalid_event_names_without_opening_other_objects(name):
    assert not wait_parent(123456,name)


@pytest.mark.skipif(sys.platform!='win32',reason='Windows local handoff')
@pytest.mark.parametrize('cancelled',(False,True))
def test_kernel_handoff_waits_for_helper_exit_or_cancel(cancelled):
    import win32event
    helper=subprocess.Popen([sys.executable,'-c','import time;time.sleep('+('20' if cancelled else '.15')+')'],
        creationflags=subprocess.CREATE_NO_WINDOW)
    name=rf'Local\Crownwatch.Restart.{helper.pid}.{uuid.uuid4().hex}'
    event=win32event.CreateEvent(None,True,False,name)
    timer=None
    try:
        if cancelled:
            timer=threading.Timer(.05,lambda:win32event.SetEvent(event));timer.start()
        assert wait_parent(helper.pid,name)==(not cancelled)
    finally:
        if timer:timer.join(timeout=2)
        event.Close()
        if helper.poll() is None:helper.terminate()
        helper.wait(timeout=5)
