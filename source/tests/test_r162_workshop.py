from dataclasses import replace
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import workshop_commerce as commerce
import workshop_undo as undo
import basic_actions
from game_compatibility import bindings_for
from game_native_contracts import PLAYER_COMPLETING_PAYABLE_OFFSET, PLAYER_PAY_STATE_OFFSET
from workshop_commerce import WalletQuote, shop_step, wallet_target
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable, WorkshopWriteUnconfirmed
from workshop_spawn import ArenaPoint, validate_roster


def wallet():
    return WalletQuote((1,), (1, 0, 0, 0), 2, 3, 4, 40, (10,4,0,0,0,0,0,0))


@pytest.mark.parametrize(('mode', 'amount', 'expected'), (
    ('set', 0, 0), ('set', 14, 14), ('add', 5, 15), ('remove', 10, 0),
))
def test_wallet_target_preserves_absolute_and_delta_meanings(mode, amount, expected):
    assert wallet_target(wallet(), 0, mode, amount) == expected


@pytest.mark.parametrize(('currency', 'mode', 'amount'), (
    (0, 'add', 22), (0, 'remove', 11), (1, 'set', -1), (2, 'set', 1),
    (4, 'set', 1), (0, 'set', True),
))
def test_wallet_target_rejects_unknown_currency_capacity_and_underflow(currency, mode, amount):
    with pytest.raises(WorkshopUnavailable):
        wallet_target(wallet(), currency, mode, amount)


def test_special_currency_uses_shared_capacity_only_when_whitelisted():
    quote = replace(wallet(), currencies=(0, 1, 6))
    assert wallet_target(quote, 6, 'add', 26) == 26
    with pytest.raises(WorkshopUnavailable):
        wallet_target(quote, 6, 'add', 27)


def test_exact_edit_uses_the_confirmed_finite_physical_budget():
    quote = replace(wallet(), capacity=52, standard_limit=52)
    assert wallet_target(quote, 0, 'set', 48) == 48
    with pytest.raises(WorkshopUnavailable):
        wallet_target(quote, 0, 'set', 49)
    with pytest.raises(WorkshopUnavailable):
        wallet_target(replace(quote, standard_limit=35), 0, 'set', 48)


def test_purchase_step_uses_exact_store_expected_stock_and_game_generation():
    execute = Mock(return_value={'status': 1})
    service = SimpleNamespace(game=SimpleNamespace(pid=10), execute=execute)
    state = dict(generation=(10, 0, 0, 0), scope=(1,), player=3, free=False)
    store = dict(role='ninja', key=5, native=6, stock=1, maximum=6, price=3)
    assert shop_step(service, 2, state, store, 1, 17)['status'] == 1
    execute.assert_called_once_with('ninja', 5, 2, 3, quote=dict(scope=(1,), player=3, native=6, stock=2,
                                                                 maximum=6, coins=17, free=False))
    with pytest.raises(WorkshopUnavailable, match='金币余额'):
        shop_step(service, 2, state, store, 2, None)
    service.game._feature_epoch = 1
    with pytest.raises(WorkshopUnavailable):
        shop_step(service, 2, state, store, 2, 14)
    assert execute.call_count == 1


def test_quoted_purchase_fails_before_native_dispatch_on_a_balance_change(monkeypatch):
    scope = (1, 2, 3, 4, 5, 6, 7)
    player, purse, store = 900, 1100, 1300
    owner = basic_actions.BasicActions.__new__(basic_actions.BasicActions)
    owner.lock, owner.pending = RLock(), None
    dispatch = Mock()
    pointers = {player+0xF0:purse, player+0x10:901, purse+0x10:1101, store+0x10:1301}
    owner.game = SimpleNamespace(_workshop_lock=RLock(), read_ptr=lambda p:pointers.get(p,0), module_base=1,
                                 wallet_currency=lambda *_:19, scene_identity=lambda:scope,
                                 core=SimpleNamespace(Core_RemoteCommerce=dispatch, Core_GetCheat=lambda _:False))
    item = dict(key=store, native=1301, stock=2, maximum=6, role='bow', price=2, currency=0, kind='PayableShop', x=3.)
    owner.inspect = lambda _:dict(scope=scope, player=player, player_x=0., coins=20, shops=(item,))
    owner._runtime = lambda:SimpleNamespace(fields=lambda _:{'price':0x20,'_interactingPlayer':0xA0},
                                            method_info=lambda *_:1, exports=lambda:{'il2cpp_runtime_invoke':2})
    monkeypatch.setattr(basic_actions, 'world_authority_entry', lambda _:1)
    monkeypatch.setattr(undo, 'purchase_state', lambda *_:())
    quote = dict(scope=scope, player=player, native=1301, stock=2, maximum=6, coins=20, free=False)
    with pytest.raises(WorkshopUnavailable, match='金币余额已变化'):
        owner.execute('bow', store, 1, 2, quote=quote)
    dispatch.assert_not_called()


@pytest.mark.parametrize('point', (
    ArenaPoint('map', float('nan')), ArenaPoint('map', None), ArenaPoint('castle', 1.0),
    ArenaPoint('unknown'), 1,
))
def test_arena_rejects_invalid_map_points(point):
    with pytest.raises(WorkshopUnavailable):
        validate_roster((('archer', 1, point),))


def test_arena_preserves_legacy_and_map_rows():
    assert validate_roster((('archer', 2, False), ('archer', 4, ArenaPoint('left')),
                            ('troll', 2, ArenaPoint('map', -202.0)))) == 8


def test_wallet_blocks_unsettled_original_payment(monkeypatch):
    quote = wallet()
    runtime = SimpleNamespace(base=0x180000000, method_info=Mock(return_value=99), ptr=lambda _: 0x18211BB70,
                              managed_info=Mock(return_value=100), read=lambda *_: b'\0')
    reads = {quote.player+PLAYER_PAY_STATE_OFFSET: bytes(4),
             quote.player+PLAYER_COMPLETING_PAYABLE_OFFSET: (0x303030).to_bytes(8, 'little')}
    game = SimpleNamespace(_workshop_lock=RLock(), read_mem=lambda address, _: reads[address],
                           core=SimpleNamespace(Core_GetCheat=lambda _: False))
    service = SimpleNamespace(game=game, pending=None, lock=RLock(), _runtime=lambda: runtime,
                              _has_world_auth=lambda _: True)
    monkeypatch.setattr(commerce, 'inspect_wallet', lambda *_: quote)
    with pytest.raises(WorkshopUnavailable, match='付款待结算'):
        commerce.apply_wallet(service, 1, quote, 0, 'set', 0)
    runtime.managed_info.assert_called_once_with(0, 99)


def test_uncertain_wallet_edit_waits_for_target_readback(monkeypatch):
    quote = wallet()
    change = Mock(side_effect=WorkshopWriteUnconfirmed('timeout'))
    pointers = {quote.player+0xF0: quote.wallet, quote.wallet+0x10: quote.native}
    runtime = SimpleNamespace(method_info=lambda *_: 99, managed_info=change)
    game = SimpleNamespace(pid=1, _feature_epoch=1, _workshop_lock=RLock(), scene_identity=lambda: quote.scope,
                           read_ptr=pointers.get, wallet_currency=Mock(return_value=10),
                           core=SimpleNamespace(Core_GetCheat=lambda _: False))
    service = SimpleNamespace(game=game, pending=None, lock=RLock(), _runtime=lambda:runtime,
                              _has_world_auth=lambda _:True)
    monkeypatch.setattr(commerce, 'inspect_wallet', lambda *_: quote)
    monkeypatch.setattr(commerce, 'check_wallet_payment', lambda *_: None)
    with pytest.raises(WorkshopWriteUnconfirmed):
        commerce.apply_wallet(service, 1, quote, 0, 'set', 0)
    change.assert_called_once_with(quote.wallet, 99, 0, 10)
    assert commerce.wallet_edit_pending(service)
    with pytest.raises(WorkshopUnavailable, match='待确认'):
        wallet_target(replace(quote, pending=True), 0, 'set', 0)
    game.wallet_currency.return_value = 0
    assert not commerce.wallet_edit_pending(service)
    assert service._wallet_edit is None


@pytest.mark.parametrize('first_read', (10, None))
def test_completed_wallet_request_with_different_balance_allows_fresh_quote(monkeypatch, first_read):
    quote = wallet()
    pointers = {quote.player+0xF0: quote.wallet, quote.wallet+0x10: quote.native}
    runtime = SimpleNamespace(method_info=lambda *_: 99, managed_info=Mock(), check_scene=Mock())
    game = SimpleNamespace(pid=1, _workshop_lock=RLock(), scene_identity=lambda: quote.scope,
                           read_ptr=pointers.get, wallet_currency=Mock(return_value=first_read),
                           core=SimpleNamespace(Core_GetCheat=lambda _: False))
    service = SimpleNamespace(game=game, pending=None, lock=RLock(), _runtime=lambda: runtime,
                              _has_world_auth=lambda _: True)
    monkeypatch.setattr(commerce, 'inspect_wallet', lambda *_: quote)
    monkeypatch.setattr(commerce, 'check_wallet_payment', lambda *_: None)

    with pytest.raises(WorkshopUnavailable):
        commerce.apply_wallet(service, 1, quote, 0, 'set', 0)
    runtime.managed_info.assert_called_once_with(quote.wallet, 99, 0, 10)
    assert commerce.wallet_edit_pending(service) is (first_read is None)
    game.wallet_currency.return_value = 10
    assert not commerce.wallet_edit_pending(service)


def test_unreadable_shop_does_not_hide_other_shops_or_camps(monkeypatch):
    missing, bow, camp, player = 100, 200, 300, 400
    scene = (1, 2, 3, 4)
    fields = {missing: {}, bow: {'itemPrefab': 8, 'price': 12, '_currency': 16, 'maxItems': 20},
              camp: {'_beggars': 8, 'spawnInterval': 12, 'maxBeggars': 16}}
    classes = {missing: 'PayableShop', bow: 'PayableShop', camp: 'BeggarCamp', 900: 'Beggar'}
    pointers = {bow+8: 800, bow+0x10: 801, camp+8: 700, player+0xF0: 410}
    values = {bow+12: 2, bow+16: 0, bow+20: 4, camp+16: 2, player+0x2A4: 0}
    runtime = SimpleNamespace(fields=fields.__getitem__, class_name=lambda obj:classes.get(obj, ''), check_scene=Mock())
    game = SimpleNamespace(_workshop_lock=RLock(), scene_identity=lambda: scene, get_transform_x=float,
                           read_ptr=lambda key:pointers.get(key, 0), read_int=values.__getitem__,
                           read_float=lambda _: 20., wallet_currency=lambda *_: 12,
                           game_bindings=bindings_for('ktc-game251'))
    service = basic_actions.BasicActions.__new__(basic_actions.BasicActions)
    service.game = game
    service._runtime = lambda: runtime
    service._player = lambda *_: player
    service._objects = lambda _:(missing, bow, camp)
    service._identity = lambda *_:(1, 77)
    monkeypatch.setattr(basic_actions, 'native_site', lambda *_:(1, 77))
    monkeypatch.setattr(basic_actions, 'object_name', lambda _game, obj:'ToolBow' if obj == 800 else '')
    monkeypatch.setattr(basic_actions, 'shop_stock', lambda *args:1)
    monkeypatch.setattr(basic_actions, 'collection', lambda _game, _runtime, obj:[900] if obj == 700 else [])

    data = service.inspect(1)
    assert [(row['key'], row['role'], row['stock'], row['price']) for row in data['shops']] == [(bow, 'bow', 1, 2)]
    assert [(row['key'], row['count']) for row in data['camps']] == [(camp, 1)]


def test_uninitialized_field_table_can_be_read_after_loading():
    runtime = WorkshopRuntime.__new__(WorkshopRuntime)
    runtime._fields = {}
    pointers = {100:200}
    runtime.ptr = lambda addr: pointers.get(addr, 0)
    assert runtime.fields(100) == {}
    pointers.update({200+0x80:400, 400+0x10:200, 400:500})
    runtime.read = lambda *_: (12).to_bytes(4, 'little')
    runtime.text = lambda addr: 'price' if addr == 500 else ''
    assert runtime.fields(100) == {'price': 12}


def test_single_purchase_records_verified_payer_for_equipment_return(monkeypatch):
    scene = (1, 2, 3, 4)
    player, wallet, shop, bow = 100, 200, 300, 400
    pointers = {player+0x10:101, player+0xF0:wallet, wallet+0x10:201, shop+0x10:301}
    stock = []

    def transact(_payload, reply):
        stock.append((bow, 401))
        reply[0], reply[2], reply[3] = 7, 12, 10
        return 1

    service = basic_actions.BasicActions.__new__(basic_actions.BasicActions)
    service.lock, service.pending = RLock(), None
    service.game = SimpleNamespace(pid=1, _workshop_lock=RLock(), read_ptr=lambda key:pointers.get(key, 0),
                                   module_base=1, scene_identity=lambda:scene,
                                   core=SimpleNamespace(Core_RemoteCommerce=transact),
                                   game_bindings=bindings_for('ktc-game251'))
    item = dict(key=shop, native=301, stock=0, maximum=4, role='bow', price=2, currency=0, kind='PayableShop', x=3.)
    service.inspect = lambda _:dict(scope=scene, player=player, player_number=1, player_x=0., coins=12, shops=(item,))
    service._runtime = lambda:SimpleNamespace(fields=lambda _:{'price':0x20,'_interactingPlayer':0xA0},
                                              method_info=lambda *_:1, exports=lambda:{'il2cpp_runtime_invoke':2},
                                              check_scene=lambda:None)
    monkeypatch.setattr(undo, 'purchase_state', lambda *_:tuple(stock))

    result = service.execute('bow', player_number=1)
    assert result['rack_confirmed'] is True
    assert service._undo_receipts[(shop, 301, bow, 401)] == undo.PaidOrder(player, 101, 1, 2)


def test_moving_knight_keeps_its_identity_until_the_squad_changes(monkeypatch):
    stamp = (13, 0, 0, 0, (1, 2, 3, 4, 5, 6, 7))
    target = undo.UndoTarget('knight', '召回骑士小队', '出征骑士', 10, 11, 20, -50.,
                             side=-1, squad=((70, 71),))
    moving = replace(target, x=-59.)
    runtime = SimpleNamespace()
    game = SimpleNamespace(_workshop_lock=RLock())
    service = SimpleNamespace(game=game, lock=RLock(), pending=None, _runtime=lambda: runtime,
                              _has_world_auth=lambda _: True)
    mock_recall = Mock()
    monkeypatch.setattr(undo, 'scope', lambda _: stamp)
    monkeypatch.setattr(undo, 'snapshot', lambda _: (stamp, (moving,)))
    monkeypatch.setattr(undo, 'recall', mock_recall)
    assert '1 名随队弓手' in undo.apply(service, target, stamp)
    mock_recall.assert_called_once_with(runtime, game, moving)
    monkeypatch.setattr(undo, 'snapshot', lambda _: (stamp, (replace(moving, squad=()),)))
    with pytest.raises(WorkshopUnavailable, match='对象已变化'):
        undo.apply(service, target, stamp)


def test_recall_waits_for_the_queued_native_transition(monkeypatch):
    target = undo.UndoTarget('knight', '召回骑士小队', '出征骑士', 10, 11, 20, -50., side=-1,
                             squad=((70, 71),))
    runtime = SimpleNamespace(managed_info=Mock(), check_scene=Mock())
    game = SimpleNamespace(read_ptr=lambda _: target.native)
    monkeypatch.setattr(undo, 'exact', lambda _, obj, method, count, rva: method)
    monkeypatch.setattr(undo, 'charge_state', Mock(side_effect=[(20,3), (20,3), (20,1)]))
    monkeypatch.setattr(undo, 'knight_squad', lambda *_: target.squad)
    monkeypatch.setattr(undo, 'pointer', lambda *_: 72)
    monkeypatch.setattr(undo, 'number', lambda g,r,o,k,*f: {'_executeQueuedState':0, 'facingMode':-1,
                           '<isRetreating>k__BackingField':1,
                           '<isCharging>k__BackingField':0}[k])
    monkeypatch.setattr(undo.time, 'sleep', lambda _: None)
    undo.recall(runtime, game, target)
    assert [entry.args for entry in runtime.managed_info.call_args_list] == [
        (20, 'GoToState', 1), (10, 'set_isCharging', False), (10, 'SetRetreating', True)]
