"""Explicitly selected development fixture, using an isolated profile and no game connection."""
from pathlib import Path
import os
from types import SimpleNamespace
from unittest.mock import patch


def start(module, root):
    from game_compatibility import bindings_for
    import installation_profile
    from workshop_arena_instances import ArenaInstance, ArenaInstances
    from workshop_play import PlayControls
    from threading import Thread

    profile = Path(os.environ['LOCALAPPDATA'])
    installation_profile._application_directory = lambda: profile / 'installation'
    prefs = installation_profile.preferences_path()
    prefs.parent.mkdir(parents=True, exist_ok=True)
    prefs.write_text('{"workshop_ack":true,"workshop_risk_ack":true,"ui_language":"zh","ui_section_wave":true,"ui_background_quiet":true}', encoding='utf-8')
    root._crownwatch_agreement_checked = True
    class PreviewHooker(module.ProcessHooker):
        # No game handles, polling or native libraries in a sample session.
        def _load_native_core(self):
            from native_components import core_capabilities
            self.core = SimpleNamespace()
            self._core_capabilities = core_capabilities(self.core)

        def find_process(self):
            return None

        def attach(self):
            return False

    with patch.object(Thread, 'start', lambda *_: None), patch.object(module, 'ProcessHooker', PreviewHooker):
        app = module.TrainerGUI(root)
    root.deiconify()
    app.overlay.notify_workshop = lambda *_: None
    module.play_ui = lambda *_: None
    game = app.hooker
    game.h_process, game.pid = True, 77
    game.game_bindings = bindings_for('ktc-game255')
    scope = (1, 2, 3, 4, 5, 6, 7)
    game.scene_identity = lambda: scope
    # Keep drag and preset changes inside this temporary preview.
    game.set_monarch_speed = lambda speed: .5 <= speed <= 20
    game.set_npc_speed = lambda speed: .5 <= speed <= 20
    game.is_gameplay_ready = lambda: True
    app.status_text.configure(text='隔离预览 · 样本数据')
    app._workshop_ack.update(workshop_ack=True, workshop_risk_ack=True)
    for key in ('workshop_ack', 'workshop_risk_ack'):
        for mask in app._workshop_masks.pop(key, ()):
            mask.destroy()

    balances = {0: 17, 1: 4}
    pointers = {358: 400, 528: 100, 536: 0, 116: 101, 100 + 0xF0: 200, 216: 201}

    def grant(payload, receipt):
        currency, amount = payload[6:8]
        before = balances[currency]
        limit = len(payload) == 10 or not payload[10]
        total = sum(balances.values())
        if limit and total + amount > 35:
            receipt[:] = (-4, before, before, 0, 5, total, 0x7fffffff, before)
        else:
            balances[currency] += amount
            receipt[:] = (1, before, balances[currency], 1, 12, total, 0x7fffffff, before)
        return 1

    # Reuse the production one-shot API and queue while substituting its native receipt.
    # This fixture has no native game handles. Exercise F1 on/off and report
    # only acknowledged state. Unsupported switches decline the request.
    active = {26}
    def preview_toggle(key, enabled):
        if key != 0:
            return False
        (active.add if enabled else active.discard)(key)
        return True
    game.set_cheat = preview_toggle
    game.core = SimpleNamespace(Core_GetCheat=active.__contains__, Core_GrantResourceWithEvidence=grant,
                                Core_GrantResourceCustom=grant)
    game.get_managers_inst = lambda: 270
    game.read_ptr = lambda address: pointers.get(address, 0)
    game.read_byte = lambda address: 1
    game.read_int = lambda address: 0
    game.wallet_currency = lambda _, currency: balances[currency]
    game.audit_wallet = lambda *_args, **_kw: None
    game._get_workshop_runtime = lambda: SimpleNamespace(
        refresh_scene=lambda: None, check_scene=lambda: None, base=0x10000000,
        method_info=lambda obj, *_: 500 if obj == 200 else 600,
        exports=lambda: {'il2cpp_runtime_invoke': 0x3000}, record_failure=lambda *_: None)
    app.cheat_states['wallet_capacity'] = True
    app.update_cheat_ui('wallet_capacity')

    # The arena projection delegates to the real PlayControls removal and readback.
    runtime = SimpleNamespace(game=game)
    played = PlayControls(runtime)
    played.arena_context = lambda: scope
    played.running_game = lambda: None
    tracked = played._arena_instances = ArenaInstances(runtime)
    tracked.instances = {n: ArenaInstance('troll', n, n + 1, 1, (n + 2, n)) for n in (101, 109)}
    alive = set(tracked.instances)
    tracked.active = lambda _, unit: unit.obj in alive
    tracked.despawn = lambda _, unit: alive.remove(unit.obj)
    game._workshop_play_controls = lambda: played
    rows = (('troll', '敌方', '小魔物', 'Troll'), ('greedgolem', '敌方', '魔物石像', 'Greed Golem'),
            ('archer', '王国', '弓箭手', 'Archer'), ('deer', '动物', '鹿', 'Deer'))
    game.execute_workshop_arena = lambda: (scope, rows)
    from building_editor import Building
    from crownwatch_ui.workshop_widgets import generation
    game.read_workshop_arena_map=lambda: (scope,(-90.,90.),{'castle':0.,'left':-52.,'right':49.})
    game.check_workshop_arena_point=lambda point,expected: expected==scope
    common=('health','restore','invulnerable')
    data=(
        Building(10,11,12,13,'Wall','左侧城墙 · Lv.4','Wall',-52.,4,390,450,False,(67.,100),20,31,42,'Wall5',
                 common+('progress','finish','cancel_construction')),
        Building(20,21,22,13,'Tower','右侧箭塔 · Lv.3','Tower',49.,3,120,160,False,None,21,0,44,'Tower4',
                 common+('upgrade','downgrade','demolish')),
        Building(30,31,32,13,'Castle','王城 · Lv.5','Castle',0.,5,None,None,None,None,0,0,0,'',()))
    app.read_building_snapshot=lambda: (generation(game)+scope,data)
    def read_only(*_):
        app.building_status('隔离示例仅展示编辑与确认流程。')
    app.submit_building_edit=read_only
    app._protected_scene_was_ready = True
    app.queue_management=lambda *args, **kwargs: False
    app.on_close = root.destroy
    return app
