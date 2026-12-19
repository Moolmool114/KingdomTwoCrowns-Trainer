"""R180: bump the numeric app version and attribute this fork without 'official'."""
from importlib.machinery import SourceFileLoader
from pathlib import Path
import json

import local_build
from startup_agreement import signature_snapshot


ROOT = Path(__file__).resolve().parents[1]


def test_numeric_version_and_build_are_both_advanced():
    main = SourceFileLoader('identity_r180_main', str(ROOT / 'KingdomTrainer.pyw')).load_module()
    assert main.APP_VERSION == '4.0.2'
    assert main.BUILD_ID == 'game252-compatibility-20261210-r180'
    assert main.APP_DISPLAY_VERSION == '4.0.2 R180'
    resources = (ROOT / 'assets/crownwatch_version.txt').read_text(encoding='utf-8')
    assert 'filevers=(4, 0, 2, 180)' in resources and 'prodvers=(4, 0, 2, 180)' in resources
    assert "'FileVersion', '4.0.2 R180'" in resources
    assert "'ProductVersion', '4.0.2 R180'" in resources
    marker = json.loads((ROOT / 'crownwatch-local-build.json').read_text(encoding='utf-8'))
    assert marker['local_version'] == '4.0.2 R180'
    assert marker['base_version'] == 'Crownwatch 4.0.0 R165'


def test_attribution_names_original_author_and_never_calls_this_release_official():
    label = local_build.LABEL
    assert label == '本地修改版 · 原作者：如言陌雨（Moolmool114） · 非原作者发布'
    assert all(part in label for part in ('原作者', '如言陌雨', 'Moolmool114', '非原作者发布'))
    assert not any(part in label for part in ('官方', '未经作者签名', '非作者官方'))
    marker = json.loads((ROOT / 'crownwatch-local-build.json').read_text(encoding='utf-8'))
    assert marker['label'] == label
    assert marker['maintainer'] == 'ofeng486'
    assert marker['official'] is False and marker['author_signed'] is False  # internal compatibility flags only
    assert signature_snapshot('local', compiled=True)['label'] == label
    for name in ('crownwatch_ui/about_page.py', 'crownwatch_ui/shell.py', 'troubleshooting.py'):
        source = (ROOT / name).read_text(encoding='utf-8')
        assert '未经作者签名' not in source and '非原作者官方发布' not in source and '非作者官方发布' not in source


def test_only_original_missing_slot_warning_survives_not_extra_progress_badge():
    payment = (ROOT / 'payment_hud.py').read_text(encoding='utf-8')
    context = (ROOT / 'context_hud.py').read_text(encoding='utf-8')
    assert '_remaining_badge' not in payment and 'payment_remaining' not in payment and '还需' not in payment
    assert 'payment_progress' not in context
    assert "text = '×'+str(missing)" in payment and "tags='payment_missing_slot'" in payment
    assert "rows.append(dict(player=index,uid=obj,price=price,paid=paid,available=available,\n                             missing=missing,currency=currency,slots=slots,vertical=vertical))" in context
    assert 'if free:\n            return ()' in context
