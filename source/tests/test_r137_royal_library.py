"""The hidden route, library index and manual diagnostic fallback."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from automatic_diagnostics import LIMIT, pending_snapshot, report_payload
from crownwatch_ui.easter_egg import EasterEgg, UNLOCKED
from crownwatch_ui.kingdom_library import SCOPES, catalogue, library_assets, matching_entries
from PIL import Image


def test_version_card_opens_once_on_the_ninth_click():
    egg = EasterEgg(SimpleNamespace(), {})
    egg.open_quiz = Mock()
    panel = object()
    for _ in range(8):
        egg.version_click(panel)
    egg.open_quiz.assert_not_called()
    egg.version_click(panel)
    egg.open_quiz.assert_called_once()
    egg.version_click(panel)
    egg.open_quiz.assert_called_once()
    assert not egg.unlocked and EasterEgg(SimpleNamespace(), {UNLOCKED: True}).unlocked


def test_offline_library_keeps_links_filters_and_spoilers_consistent():
    entries, sources, index = catalogue()
    assert len(entries) == len(index) >= 116
    assert set().union(*(set(item.get('scopes', ())) for item in entries.values())) == set(SCOPES)
    for row in entries.values():
        assert len(row['title']) == len(row['intro']) == len(row['notes']) == 2
        assert set(row['refs']) <= sources.keys()
        assert set(row.get('related', ())) <= entries.keys()
        assert row['sections']
        assert all(len(section['title'])==len(section['text'])==2 for section in row['sections'])
    assert not matching_entries('guide', '神祇任务与终局准备')
    assert matching_entries('guide', '神祇任务与终局准备', scope='olympus', spoilers=True)[0]['id']=='olympus-finale'
    for term,key in (('Cerberus','cerberus'),('三头狼','cerberus'),('税官','banker'),('腐朽','decay')):
        assert matching_entries('codex', term)[0]['id']==key
    assert matching_entries('guide','1→2→1')[0]['id']=='classic-route'
    assert matching_entries('codex','javelin thrower',scope='pharaoh')[0]['id']=='pharaoh-javelin'
    assert matching_entries('guide','白天太短',scope='pharaoh')[0]['id']=='pharaoh-opening'
    assert all(row['id']!='pharaoh-islands' for row in matching_entries('guide','七岛主线',scope='pharaoh'))
    assert matching_entries('guide','七岛主线',scope='pharaoh',spoilers=True)[0]['id']=='pharaoh-islands'
    figures = {row['illustration']['name'] for row in entries.values() if row.get('illustration')}
    assert len(figures)==12
    for name in figures:
        with Image.open(library_assets()/'kingdom_library_art'/(name+'.png')) as figure:
            figure.verify()


def test_export_is_bounded_and_ignores_unredacted_files(tmp_path: Path):
    safe = set()
    for _ in range(LIMIT+5):
        report = report_payload('HUD_FRAME_FAILED', '4.0.0 R137', 'synthetic')
        (tmp_path/(report['id']+'.json')).write_text(json.dumps(report), encoding='utf-8')
        safe.add(report['id'])
    invalid = dict(report, id='1'*32, logs='private')
    (tmp_path/(invalid['id']+'.json')).write_text(json.dumps(invalid), encoding='utf-8')
    (tmp_path/'normal-runtime-log.json').write_text(json.dumps(report), encoding='utf-8')
    received = pending_snapshot(tmp_path)
    assert len(received) == LIMIT and {row['id'] for row in received} <= safe
