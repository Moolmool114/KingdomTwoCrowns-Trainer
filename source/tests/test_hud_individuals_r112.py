"""Individual real-canvas labels, values, identities and switch transitions."""

from types import SimpleNamespace as NS
from unittest.mock import patch

import pytest

from entity_catalog import ENEMY_TYPES, ENEMY_COMPONENT_NAMES
from entity_health import cluster_health
from hud_palette import ROLE_CONFIG, stat_items
from test_hud_coverage_r40 import CitizenReader
from test_hud_coverage_r108 import world_texts
from test_split_hud import m, snapshot, canvas_texts
from test_split_hud import tk_root as tk_root

FRIENDLY = tuple(role for role in ROLE_CONFIG if not role.startswith("greed_"))


@pytest.mark.parametrize("role", FRIENDLY)
@pytest.mark.parametrize("mode", ("numerical", "event", "unknown"))
def test_every_friendly_unit_keeps_identity_and_truthful_health(tk_root, role, mode):  # noqa: F811 - imported pytest fixture
    reader = CitizenReader(role, use_hp=mode == "numerical", hp=3, maximum=7)
    if mode == "unknown":
        reader.config = reader.state = None
    row = reader.row()
    assert row is not None and row["role"] == role
    data = snapshot()
    data["on_screen_citizens"] = [row]
    data["views"] = data["views"][:1]
    hud = m.BossOverlay(
        tk_root,
        NS(
            h_process=1,
            pid=123,
            module_base=0,
            get_game_window_rect=lambda: (999, -30000, -30000, 1280, 901),
        ),
    )
    hud.integrity_ok = True
    try:
        with (
            patch.object(m.user32, "IsIconic", return_value=0),
            patch.object(m.user32, "GetForegroundWindow", return_value=0),
        ):
            hud.update_overlay(data, {})
            labels = canvas_texts(hud.canvas)
            expected = (
                "3/7" if mode == "numerical" else "1/1" if mode == "event" else "—/—"
            )
            assert any(
                ROLE_CONFIG[role][0] in label
                and expected in label
                and "持币:2" in label
                for label in labels
            ), (role, mode, labels)
            assert set(hud.canvas._npc_covered_uids) == {row["uid"]}
            hud.citizen_bar_enabled = False
            hud.update_overlay(data, {})
            assert not hud.canvas._npc_covered_uids
            hud.citizen_bar_enabled = True
            hud.update_overlay(data, {})
            assert set(hud.canvas._npc_covered_uids) == {row["uid"]}
    finally:
        hud.close()


@pytest.mark.parametrize(
    "name",
    tuple(
        dict.fromkeys(
            [row[1] for row in ENEMY_TYPES.values()]
            + [name for name in ENEMY_COMPONENT_NAMES.values() if name]
        )
    ),
)
def test_every_enemy_caption_has_actual_health_and_respects_its_toggle(tk_root, name):  # noqa: F811 - imported pytest fixture
    data = snapshot()
    data["views"] = data["views"][:1]
    data["on_screen_greeds"] = [dict(uid=401, x=1.0, name=name, hp=3, max_hp=8)]
    hud = m.BossOverlay(
        tk_root,
        NS(
            h_process=1,
            pid=123,
            module_base=0,
            get_game_window_rect=lambda: (999, -30000, -30000, 1280, 901),
        ),
    )
    hud.integrity_ok = True
    try:
        with (
            patch.object(m.user32, "IsIconic", return_value=0),
            patch.object(m.user32, "GetForegroundWindow", return_value=0),
        ):
            hud.update_overlay(data, {})
            assert any(
                name in label and "3/8" in label for label in world_texts(hud.canvas)
            )
            hud.greed_bar_enabled = False
            hud.update_overlay(data, {})
            assert not any(name in label for label in world_texts(hud.canvas))
    finally:
        hud.close()


@pytest.mark.parametrize(
    "role,key",
    (
        ("ninja", "ninjas"),
        ("knight", "knights"),
        ("pikeman", "pikemen"),
        ("berserker", "berserkers"),
    ),
)
def test_optional_population_counter_only_appears_for_present_profession(role, key):
    assert not any(ROLE_CONFIG[role][0] in text for text, _ in stat_items({key: 0}))
    assert any(
        text == f"[{ROLE_CONFIG[role][0]}] 3" for text, _ in stat_items({key: 3})
    )


def test_unknown_health_keeps_coin_warning_but_never_claims_one_hp():
    result = cluster_health(
        dict(name="工匠", coins=12), [dict(health_known=False, tax_due=True)]
    )
    assert result["label"] == "[工匠] —/— (持币:12)"
    assert result["tax_due"] and result["display_ratio"] == 0
