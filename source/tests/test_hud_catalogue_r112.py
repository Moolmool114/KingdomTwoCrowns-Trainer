"""The individual display contract must track roles, sites and renderer sources."""

import hashlib
import json
from pathlib import Path

from building_card_hud import CARD_FIELDS
from entity_catalog import ENEMY_TYPES, ENEMY_COMPONENT_NAMES
from hud_palette import ROLE_CONFIG
from map_site_catalog import DIRECT, PATTERNS, STEED, HERMIT, DEITY


ROOT = Path(__file__).resolve().parents[1]
CURRENT = json.loads((ROOT / "docs/HUD_CURRENT.json").read_text(encoding="utf-8"))
CATALOGUE = json.loads(
    (ROOT / "docs" / CURRENT["catalogue"]).read_text(encoding="utf-8")
)


def test_each_registered_identity_has_an_individual_display_contract():
    data = CATALOGUE["catalogues"]
    assert data["roles"] == list(ROLE_CONFIG)
    assert set(data["enemy_labels"]) == {v[1] for v in ENEMY_TYPES.values()} | {
        v for v in ENEMY_COMPONENT_NAMES.values() if v
    }
    assert data["direct"] == list(DIRECT)
    assert data["prefab_patterns"] == [row[0].pattern for row in PATTERNS]
    assert data["mounts"] == list(STEED)
    assert data["hermits"] == list(HERMIT)
    assert data["deities"] == list(DEITY)
    assert data["card_fields"] == [key for key, _ in CARD_FIELDS]
    units = CATALOGUE["units"]
    ids = {unit["id"] for unit in units}
    assert len(ids) == len(units)
    assert {
        "construction.world",
        "construction.left",
        "construction.right",
        "stats.berserkers",
    } <= ids
    for unit in units:
        assert all(
            unit[key]
            for key in (
                "name",
                "content",
                "show",
                "hide",
                "controls",
                "details",
                "verification",
            )
        )
        assert all((ROOT / name.split(":")[0]).is_file() for name in unit["source"]), (
            unit["id"]
        )
        assert all(
            (ROOT / "tests" / name).is_file() for name in unit["verification"]["tests"]
        ), unit["id"]


def test_catalogue_evidence_is_for_the_exact_renderer_being_built():
    for name, digest in CATALOGUE["sources"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    history = CATALOGUE["historical"]
    assert {r["version"] for r in history} == {
        "R40",
        "R43",
        "R56",
        "R65",
        "R73",
        "R80",
        "R81",
    }
    assert not any(r["missing_named_methods"] for r in history)
