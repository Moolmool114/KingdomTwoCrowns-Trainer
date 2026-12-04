"""Shared Python and native contracts for the pinned Steam game build."""

from game_compatibility import binding, known_function

# NetworkBigBoss.get_HasWorldAuth, including its exact RIP-relative load.
WORLD_AUTH_RVA = 0x6A0100
WORLD_AUTH_PREFIX = bytes.fromhex('48 83 EC 28 80 3D 45 05 BD 03 00')
RELOCATED_WORLD_AUTH_PREFIX = bytes.fromhex('48 83 EC 28 80 3D 35 05 BD 03 00')
PLAYER_PAY_STATE_OFFSET = 0x194
PLAYER_COMPLETING_PAYABLE_OFFSET = 0x138

# DebugTools.SpawnPrefab's checked by-value Vector3 argument.
SPAWN_PREFAB_RVA = 0x51FE30


def world_authority_entry(game):
    return known_function(game, game.module_base, WORLD_AUTH_RVA)


def world_authority_matches(game):
    prefix = RELOCATED_WORLD_AUTH_PREFIX if binding(game).native_layout == 1 else WORLD_AUTH_PREFIX
    return game.read_mem(world_authority_entry(game), len(prefix)) == prefix
