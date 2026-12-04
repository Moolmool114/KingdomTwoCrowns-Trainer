from pathlib import Path
import json
import hashlib
import ast
import re
import ui_language

ROOT=Path(__file__).resolve().parents[1]


def test_new_wallet_states_have_english_text(monkeypatch):
    monkeypatch.setattr(ui_language,'_locale','en')
    for text in ('钱袋状态暂不可读','国库余量不足，容量仍开启','玩家状态尚未就绪，容量仍开启',
                 '未加入的P2钱袋超过原容量，容量仍开启','领取后余额待确认'):
        translated=ui_language.tr(text)
        assert translated!=text and not ui_language.CJK.search(translated)


def test_banked_and_pending_amount_templates_preserve_numbers(monkeypatch):
    monkeypatch.setattr(ui_language,'_locale','en')
    assert ui_language.tr('已恢复普通钱袋 · 52 枚金币存入国库')=='Standard purse restored · 52 coins banked'
    assert ui_language.tr('领取结果待确认（-2）')=='Resource grant pending (-2)'


def test_private_source_and_metadata_revision_agree_without_changing_public_update():
    version=(ROOT/'assets/crownwatch_version.txt').read_text(encoding='utf8')
    source=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8-sig'))
    build=next(ast.literal_eval(n.value) for n in source.body if isinstance(n,ast.Assign)
               and any(isinstance(t,ast.Name) and t.id=='BUILD_ID' for t in n.targets))
    revision=int(re.search(r'-r(\d+)$',build).group(1))
    assert revision>=83
    assert f"'3.0.0 R{revision}'" in version
    assert f'filevers=(3,0,0,{revision})' in version.replace(' ','')
    protected=json.loads((ROOT/'scratch/session_r83/protected.json').read_text(encoding='utf8'))
    assert hashlib.sha256((ROOT/'version.json').read_bytes()).hexdigest()==protected['version.json']
