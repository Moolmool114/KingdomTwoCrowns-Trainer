from types import SimpleNamespace
import pytest

import physical_purse as purse
from game_compatibility import bindings_for
from workshop_runtime import WorkshopUnavailable


def test_validated_assets_only():
    profiles = purse.load_profiles('27444405')
    for key, count in zip(purse.PRESETS, (43, 52, 70), strict=True):
        row = profiles['CurrencyBag P1', key]
        assert row.count == count
        assert row.prefabs == ('BagCoin', 'BagGem')
        assert ('CurrencyBag P2', key) not in profiles
    assert not purse.load_profiles('unknown')
    assert purse.load_profiles('27257709')['CurrencyBag P1', '2×'].prefabs == ('BagCoin_greece', 'BagGem')


@pytest.mark.parametrize('crown,extra,coin,valid', [
    (0, 0, 'BagCoin', True), (1, 0, 'BagCoin', True),
    (1, 1, 'BagCoin', False), (2, 0, 'BagCoin', False),
    (1, 0, 'BagCoin_greece', False), (0, 1, 'BagCoin', False),
])
def test_verified_crown_and_shape(monkeypatch, crown, extra, coin, valid):
    game = SimpleNamespace(game_bindings=bindings_for('ktc-game254'))
    player = SimpleNamespace(name='CurrencyBag P1', bag=1, amounts=(30, 0, crown, extra, 0, 0, 0, 0))
    monkeypatch.setattr(purse, 'bag_prefabs', lambda *_: (coin, 'BagGem'))
    monkeypatch.setattr(purse, 'object_caption', lambda game, item: item)
    monkeypatch.setattr(purse, 'bag_objects', lambda *_: ())
    settings = purse.PhysicalPurse(game)
    if valid:
        profiles, _, _ = settings.prepare(None, (player,), '1.25×')
        assert profiles[0].count == 43
    else:
        with pytest.raises(WorkshopUnavailable):
            settings.prepare(None, (player,), '1.25×')
