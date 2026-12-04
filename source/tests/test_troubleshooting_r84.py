"""Isolated model and hidden Tk checks; no game, network or feedback submission."""
from copy import deepcopy
from concurrent.futures import Future
from types import SimpleNamespace
import threading
import unittest
import pytest
from unittest.mock import Mock

from troubleshooting import build_report, capture_context, report_text


def context():
    return dict(captured_at='2026-10-29T00:00:00Z', version='R84', integrity_ok=True,scope=(11,2,5),
        features=[dict(id='wallet_capacity', name='钱袋容量无限（按实际余额消费）', cheat_id=26),
                  dict(id='worker_courage', name='工匠勇气', cheat_id=None)],
        displayed={'wallet_capacity': True}, unknown=[], hud_options={'map_fog': False, 'map_zoom': 1.0},
        runtime=dict(phase='playing', observation_valid=True,observed_scope={'process_generation':2,'scene_generation':5},
                     feature_history={'wallet_capacity': {'last_observed': True, 'observed_at': 'observed','observed_scope':{'process_generation':2,'scene_generation':5}}},
                     native_failures=[dict(feature_id=26, reason='state_unavailable', time='failed')]))


def base():
    return dict(connected=True, core_status='Ready Resolved=23/23', found_avs=[], is_admin=False,
                resolved_count=0, total_signatures=17)


class ModelTests(unittest.TestCase):
    def test_actual_core_count_and_no_mutation(self):
        a, b = base(), context()
        saved = deepcopy((a, b))
        report = build_report(a, b)
        core = next(r for r in report['items'] if r['id'] == 'core')
        self.assertEqual((core['resolved'], core['total']), (23, 23))
        self.assertEqual((a, b), saved)

    def test_unknown_count_is_not_legacy_default(self):
        a = base(); a['core_status'] = 'waiting'
        row = next(r for r in build_report(a, context())['items'] if r['id'] == 'core')
        self.assertIsNone(row['total'])
        self.assertEqual(row['status'], 'pending')

    def test_exit_preserves_historical_analysis(self):
        a = base(); a['results'] = [dict(category='游戏连接', title='游戏已退出')]
        report = build_report(a, context())
        self.assertEqual(report['connection'], 'exited')
        core = next(r for r in report['items'] if r['id'] == 'core')
        self.assertTrue(core['historical'])
        feature = next(r for r in report['items'] if r['id'] == 'feature:wallet_capacity')
        self.assertIsNone(feature['value'])

    def test_observed_distinct_from_display_and_failure_reason(self):
        c = context()
        c['unknown'] = ['wallet_capacity']
        row = next(r for r in build_report(base(), c)['items'] if r['id'] == 'feature:wallet_capacity')
        self.assertEqual(row['status'], 'unknown')
        self.assertTrue(row['displayed'])
        self.assertIn('当前状态无法读取', row['detail'])

    def test_security_does_not_claim_interception(self):
        for av in ([], ['Defender']):
            a = base(); a['found_avs'] = av
            row = next(r for r in build_report(a, context())['items'] if r['id'] == 'security')
            self.assertEqual(row['status'], 'unknown')
            self.assertIn('确认', row['detail'])

    def test_unverified_build_does_not_disable_observed_feature(self):
        rows = {r['id']: r for r in build_report(base(), context())['items']}
        self.assertEqual(rows['build']['status'], 'pending')
        self.assertEqual(rows['feature:wallet_capacity']['status'], 'on')
        self.assertEqual(rows['hud:map_fog']['status'], 'off')
        self.assertTrue(all('source' in row and 'captured_at' in row for row in rows.values()))

    def test_capture_reads_only_cached_objects_and_ui_variables(self):
        main = threading.get_ident()
        class Variable:
            def get(self):
                self_test.assertEqual(threading.get_ident(), main)
                return 1.5
        self_test = self
        game = SimpleNamespace(_runtime_diagnostics=SimpleNamespace(export=lambda **kw: context()['runtime']))
        owner = SimpleNamespace(hooker=game, _feature_configs=context()['features'], monarch_speed=Variable())
        captured = capture_context(owner)
        self.assertEqual(captured['settings']['monarch_speed'], 1.5)
        self.assertIsNone(captured['integrity_ok'])

    def test_restore_and_campaign_configuration_evidence(self):
        c = context(); c.update(restore_pending={'key': 'worker_courage'}, campaign_options={'battle': True, 'blessings': False})
        rows = {r['id']: r for r in build_report(base(), c)['items']}
        self.assertEqual(rows['restore']['status'], 'pending')
        self.assertEqual(rows['campaign:battle']['evidence_level'], 'configuration_only')
        self.assertEqual(rows['campaign:blessings']['status'], 'off')
        self.assertIn('schema', report_text(build_report(base(), c)))

    def test_signature_snapshot_and_legacy_prose_sanitized(self):
        for state, expected in [('verified', 'pass'), ('failed', 'fail'), ('development', 'info')]:
            c = context(); c['signature'] = {'status': state, 'label': state}
            a = base(); a['results'] = [{'category': '安全软件', 'detail': '未检测到安全软件干扰'}]
            report = build_report(a, c)
            self.assertEqual(next(r for r in report['items'] if r['id'] == 'signature')['status'], expected)
            self.assertNotIn('未检测到安全软件干扰', report_text(report))

    def test_old_scene_observation_is_not_reported_current(self):
        c=context();c['runtime']['observed_scope']=(1,2)
        c['runtime']['feature_history']['wallet_capacity']['observed_scope']=(1,1)
        row=next(r for r in build_report(base(),c)['items'] if r['id']=='feature:wallet_capacity')
        self.assertIsNone(row['value'])

    def test_version_fallback_uses_cached_fingerprint_and_current_workshop_states(self):
        o=SimpleNamespace(hooker=SimpleNamespace(fingerprint_collector=SimpleNamespace(last_report={'game_version':'2.4.3'})))
        self.assertEqual(capture_context(o)['game_version'],'2.4.3')
        c=context();c['workshop_states']={'SYS_SHOW_FPS':True};c['hud_options']['advisor']=(('construction',True),)
        c['feature_scene_scope']=(1,2);c['workshop_controls']={'scope':(1,2)}
        rows={r['id']:r for r in build_report(base(),c)['items']}
        self.assertTrue(rows['workshop:SYS_SHOW_FPS']['value'])
        self.assertEqual(rows['advisor:construction']['status'],'on')
        self.assertNotIn('hud:advisor',rows)

    def test_workshop_cache_from_previous_scene_is_not_current(self):
        c=context();c['workshop_states']={'SYS_SHOW_FPS':True}
        c['feature_scene_scope']=(3,4);c['workshop_controls']={'scope':(1,2),'age_label':'铁器时代'}
        rows={r['id']:r for r in build_report(base(),c)['items']}
        self.assertEqual(rows['workshop:SYS_SHOW_FPS']['status'],'unknown')
        self.assertEqual(rows['workshop:age_label']['status'],'unknown')

    def test_missing_scope_and_pending_switch_never_look_verified(self):
        c=context();c['runtime'].pop('observed_scope');c['runtime']['feature_history']['wallet_capacity'].pop('observed_scope')
        rows={r['id']:r for r in build_report(base(),c)['items']}
        self.assertEqual(rows['feature:wallet_capacity']['status'],'unknown')
        c=context();c['feature_scene_scope']=(1,2);c['workshop_controls']={'scope':(1,2)}
        c['workshop_states']={'SYS_SHOW_FPS':True};c['workshop_pending']=['SYS_SHOW_FPS']
        row=next(r for r in build_report(base(),c)['items'] if r['id']=='workshop:SYS_SHOW_FPS')
        self.assertEqual(row['status'],'pending');self.assertIsNone(row['value'])

    def test_current_native_failure_attention_and_success_supersession(self):
        c=context();c['scope']=(11,2,5)
        c['runtime']['native_failures'][0].update(pid=11,process_generation=2,scene_generation=5,time='2026-10-29T00:01:00Z')
        report=build_report(base(),c);row=next(r for r in report['items'] if r['id'].startswith('failure:'))
        self.assertEqual(row['status'],'pending')
        c['runtime']['feature_history']['wallet_capacity'].update(last_native_success=True,last_native_at='2026-10-29T00:02:00Z')
        report=build_report(base(),c);row=next(r for r in report['items'] if r['id'].startswith('failure:'))
        self.assertEqual(row['status'],'info')
        self.assertTrue(row['superseded'])
        c['scope']=(11,2,6)
        self.assertTrue(next(r for r in build_report(base(),c)['items'] if r['id'].startswith('failure:'))['historical'])

    def test_request_accepted_is_not_a_verified_restore(self):
        c=context();c['runtime']['events']=[dict(kind='memory_restore_feature',accepted=True)]
        row=next(r for r in build_report(base(),c)['items'] if r['id']=='restore:last')
        self.assertEqual(row['status'],'pending')


class DeferredExecutor:
    def __init__(self): self.calls = []
    def submit(self, work):
        future = Future()
        self.calls.append((future, work))
        return future


class WindowTests(unittest.TestCase):
    @pytest.fixture(autouse=True)
    def use_session_interpreter(self,ui_root):
        self._session_root=ui_root

    def setUp(self):
        import tkinter as tk
        self.root = getattr(self,'_session_root',None) or tk.Tk(); self.root.withdraw()
        self.root.update_idletasks()
        self.owner = SimpleNamespace(root=self.root, hooker=SimpleNamespace(), _feature_configs=context()['features'],
            _workshop_executor=DeferredExecutor(), _workshop_jobs=[], run_diagnostics=Mock(side_effect=base),
            show_debug_log_window=Mock(), open_feedback=Mock())
        from troubleshooting_ui import open_troubleshooting
        self.window = open_troubleshooting(self.owner)
        # The initial read is scheduled after painting. Exercise the real refresh action
        # before this fixture inspects the deferred task queue.
        self.window.buttons['重新检测'].invoke()

    def tearDown(self):
        self.window.close()
        self.root.update_idletasks()
        if not hasattr(self,'_session_root'):self.root.destroy()

    def finish(self):
        future, work = self.owner._workshop_executor.calls[-1]
        result = work()
        future.set_result(result)
        _, callback = self.owner._workshop_jobs.pop(0)
        callback(result)

    def test_single_instance_one_pending_and_no_background_tk_reads(self):
        from troubleshooting_ui import open_troubleshooting
        self.assertIs(open_troubleshooting(self.owner), self.window)
        self.window.refresh(); self.window.refresh()
        self.assertEqual(len(self.owner._workshop_executor.calls), 1)
        future, work = self.owner._workshop_executor.calls[0]
        result = []
        worker = threading.Thread(target=lambda: result.append(work()))
        worker.start(); worker.join(3)
        self.assertFalse(worker.is_alive())
        future.set_result(result[0])
        _, callback = self.owner._workshop_jobs.pop(0)
        callback(result[0])
        self.assertFalse(self.window.pending)
        self.assertIsNotNone(self.window.report)
        self.window.refresh()
        self.assertEqual(len(self.owner._workshop_executor.calls), 2)

    def test_closed_result_ignored_and_job_removed(self):
        callback = self.owner._workshop_jobs[0][1]
        self.window.close()
        callback(build_report(base(), context()))
        self.assertIsNone(self.window.report)
        self.assertFalse(self.owner._workshop_jobs)
        self.assertIsNone(self.owner._troubleshooting_window)

    def test_scene_change_discards_inflight_report(self):
        self.owner.hooker._scene_generation=2
        self.finish()
        self.assertIsNone(self.window.report)
        self.assertIn('重新检测',self.window.toast.cget('text'))

    def test_narrow_layout_complete_labels_and_reachable_actions(self):
        self.finish()
        self.window.top.geometry('600x650')
        self.window.select_filter('全部')
        self.root.update_idletasks()
        self.assertTrue(any('钱袋容量无限（按实际余额消费）' in row.cget('text') for row in self.window.row_widgets))
        for button in self.window.buttons.values():
            self.assertLessEqual(button.winfo_rootx() + button.winfo_width(),
                                 self.window.top.winfo_rootx() + self.window.top.winfo_width())
            self.assertGreaterEqual(button.winfo_y(), 0)
        self.window.feedback()
        self.owner.open_feedback.assert_called_once_with()
        self.owner.show_debug_log_window.assert_not_called()


if __name__ == '__main__': unittest.main()
