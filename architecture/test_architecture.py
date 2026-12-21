"""Offline checks for the published Crownwatch architecture modules."""

import json
import unittest
from types import SimpleNamespace

from v5_recovery import report, retry_state
from view_delta import delta_view


def snapshot():
    return {
        "active": "general",
        "ready": True,
        "language": "zh",
        "scope": [1, 2],
        "realm": "shogun",
        "locked": False,
        "notice": "",
        "sections": [
            {"id": "speed", "value": 1},
            {"id": "wallet", "open": False},
        ],
    }


class ViewDeltaTests(unittest.TestCase):
    def test_first_read_and_schema_change_need_a_full_view(self):
        old = snapshot()
        self.assertIsNone(delta_view(None, old))
        self.assertIsNone(delta_view(old, dict(old, extra=True)))
        self.assertIsNone(delta_view(dict(old, extra=True), old))

    def test_no_change(self):
        self.assertEqual(delta_view(snapshot(), snapshot()), {"fields": {}, "sections": {}})

    def test_changed_rows_round_trip_through_json(self):
        old, new = snapshot(), snapshot()
        new["notice"] = "已展开"
        new["sections"][1]["open"] = True
        wire = json.loads(json.dumps(delta_view(old, new)))
        self.assertEqual(wire["fields"], {"notice": "已展开"})
        self.assertEqual(wire["sections"], {"wallet": {"id": "wallet", "open": True}})
        # Follow the same merge contract as the WebView.
        merged = {**old, **wire["fields"]}
        merged["sections"] = [wire["sections"].get(s["id"], s) for s in old["sections"]]
        self.assertEqual(merged, new)
        self.assertIs(merged["sections"][0], old["sections"][0])
        self.assertEqual(old, snapshot())

    def test_context_change_needs_a_full_view(self):
        old = snapshot()
        for key, value in [
            ("active", "overlays"), ("ready", False), ("language", "en"),
            ("scope", [1, 3]), ("realm", "classic"), ("locked", True),
        ]:
            with self.subTest(key=key):
                self.assertIsNone(delta_view(old, {**old, key: value}))

    def test_section_ids_and_order_must_be_stable(self):
        old = snapshot()
        rows = old["sections"]
        for changed in [rows[::-1], rows[:1], rows + [{"id": "extra"}],
                        [rows[0], {"id": "other"}]]:
            with self.subTest(sections=changed):
                self.assertIsNone(delta_view(old, dict(old, sections=changed)))


class RecoveryTests(unittest.TestCase):
    def test_idle_has_no_deadline(self):
        hud = SimpleNamespace()
        self.assertIsNone(retry_state(hud, 10))
        self.assertEqual(vars(hud), {})

    def test_backoff_does_not_slide_or_exceed_one_minute(self):
        hud = SimpleNamespace()
        now = 100
        for delay in (4, 8, 16, 32, 60, 60):
            hud._native_rejected = "lost"
            self.assertEqual(retry_state(hud, now), "lost")
            self.assertEqual(retry_state(hud, now + delay - 0.01), "lost")
            self.assertEqual(hud._v5_retry_due, now + delay)
            now += delay
            self.assertIsNone(retry_state(hud, now))
            self.assertIsNone(hud._native_rejected)
            self.assertEqual(hud._v5_retry_due, 0)

    def test_explicit_compatibility_suppresses_automatic_retry(self):
        hud = SimpleNamespace(_native_rejected="lost", _v5_policy="compat")
        self.assertEqual(retry_state(hud, 60), "explicit_compatibility")
        self.assertFalse(hasattr(hud, "_v5_retry_due"))
        self.assertEqual(hud._native_rejected, "lost")

    def test_status_text_is_localized(self):
        hud = SimpleNamespace(_hud_backend=("native", "frame_presented"))
        self.assertEqual(report(hud, "zh"), ("native", "画面正常"))
        self.assertEqual(report(hud, "en"), ("native", "Presenting frames"))
        hud._hud_backend = ("compat", "unknown_reason")
        self.assertIn("自动重试", report(hud, "zh")[1])
        self.assertIn("automatic retry", report(hud, "en")[1])


if __name__ == "__main__":
    unittest.main()
