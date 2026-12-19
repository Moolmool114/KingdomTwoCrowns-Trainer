"""Shared Python and native contracts for the pinned Steam game build."""

from game_compatibility import binding, known_function

# NetworkBigBoss.get_HasWorldAuth, including its exact RIP-relative load.
WORLD_AUTH_RVA = 0x6A0100
WORLD_AUTH_PREFIX = bytes.fromhex('48 83 EC 28 80 3D 45 05 BD 03 00')
RELOCATED_WORLD_AUTH_PREFIX = bytes.fromhex('48 83 EC 28 80 3D 35 05 BD 03 00')
GAME251_WORLD_AUTH_PREFIX = bytes.fromhex('48 89 4C 24 08 57 48 83 EC 50 0F B6 05 12 2B 06 0B')
GAME252_WORLD_AUTH_PREFIX = bytes.fromhex('48 89 4C 24 08 57 48 83 EC 50 0F B6 05 13 75 06 0B')
GAME253_WORLD_AUTH_PREFIX = bytes.fromhex('48 89 4C 24 08 57 48 83 EC 50 0F B6 05 B4 98 06 0B')
GAME254_WORLD_AUTH_PREFIX = bytes.fromhex('48 89 4C 24 08 57 48 83 EC 50 0F B6 05 35 D4 06 0B')
GAME255_WORLD_AUTH_PREFIX = bytes.fromhex('48 89 4C 24 08 57 48 83 EC 50 0F B6 05 05 D4 06 0B')
PLAYER_PAY_STATE_OFFSET = 0x194
PLAYER_COMPLETING_PAYABLE_OFFSET = 0x138

# DebugTools.SpawnPrefab's checked by-value Vector3 argument.
SPAWN_PREFAB_RVA = 0x51FE30


def world_authority_entry(game):
    return known_function(game, game.module_base, WORLD_AUTH_RVA)


def world_authority_matches(game):
    prefixes = (WORLD_AUTH_PREFIX, RELOCATED_WORLD_AUTH_PREFIX, WORLD_AUTH_PREFIX,
                GAME251_WORLD_AUTH_PREFIX, GAME252_WORLD_AUTH_PREFIX, GAME253_WORLD_AUTH_PREFIX,
                GAME254_WORLD_AUTH_PREFIX, GAME255_WORLD_AUTH_PREFIX)
    prefix = prefixes[binding(game).native_attach_layout]
    return game.read_mem(world_authority_entry(game), len(prefix)) == prefix
