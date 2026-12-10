"""Native entry contracts for optional rules, pinned to inspected bodies."""
_BANKER_CAPACITY = {'klass':'Banker','method':'Payout','params':0,
    'entry_size':96,'entry_sha256':'2837dcaa67c39a471751a2a9518eeabd86ccc161ca74af0745484570318ea0d5',
    'body_rva':0x746180,'size':1216,
    'sha256':'768a9d3645376ef065163eb40b014f352c388dc395f98ef295ef5c920bcc7eae',
    'site':0x46B,'callee':('Player','get_coins'),'callee_params':0,
    'callee_size':48,'callee_sha256':'d99353beabc833e47956d6019cfa2cb015eec66d84a01a18c38feb9cea31941a'}
CONTRACTS = {
    'pike': {'klass': 'Pikeman', 'method': 'DecrementPikeUses', 'params': 1, 'size': 176,
             'sha256': '1aa2207d9a52516441a2a1c1ffa5cd9cfdbd6487fefc1a3932f79d64382c1643', 'site': 0},
    'camp': {'klass': 'Forest', 'method': 'UpdateRegion', 'params': 0, 'size': 1824,
             'sha256': 'bb672998850431fe58ba8a86ce5e352c102f40dae48b9a7a1d6b781bd32e0d6b',
             'site': 1223, 'callee': ('ForestItem', 'FadeAndRemove'), 'callee_params': 1},
    'stone': {'klass': 'Boulder', 'method': 'HitObject', 'params': 2, 'size': 3568,
              'sha256': 'e640a24d0cdbbcdce5165ea9f9898c123f500015e6c5800e509979fa1f7dd4a0',
              'site': 2860, 'callee': ('Damageable', 'IsDamagedBy'), 'callee_params': 1},
    'fire': {'klass': 'DamagingArea', 'method': 'OnTriggerEnter2D', 'params': 1, 'size': 656,
             'sha256': '47489811b83a1b395be9ec64e4f785b77916011b54c901a5581ef00d9192f2ee',
             'site': 310, 'callee': ('Damageable', 'IsDamagedBy'), 'callee_params': 1},
    'pool_query': {'klass': 'Pool', 'method': 'GetPoolByInstance', 'params': 1, 'size': 352,
                   'sha256': '9b2aa50f5a0239176a7ad175115690710a223112d453aa4b03ff4e255a23b27a', 'site': None},
    'specialist_hp': {'klass': 'Damageable', 'method': 'ReceiveDamage', 'params': 4, 'size': 2224,
                      'sha256': 'd8b92fedef8d134f06daeacd81a98cb9db4055ff7ebe67fcd982a021bbe3fb5c',
                      'site': 0x39E, 'callee': ('Damageable', 'set_hitPoints'), 'callee_params': 1},
}

CONTRACTS['banker_capacity'] = _BANKER_CAPACITY

# Steam 2.5.1 (Build 27203942) unoptimized IL2CPP method bodies and call sites.
_BANKER_CAPACITY_251 = {'klass': 'Banker', 'method': 'Payout', 'params': 0,
    'entry_size': 144, 'entry_sha256': 'fc18abc40aa9215e40b3584cba754b74572b5a9385a33dc88192d502f26fc2c7',
    'body_rva': 0x746180, 'size': 3612,
    'sha256': 'e322bc3826047cce44214d51e6f37be7597ae7d5f91303f8557e4845e7b0fddd',
    'site': 0x3E2, 'callee': ('Player', 'get_coins'), 'callee_params': 0,
    'callee_size': 68, 'callee_sha256': '15421d2d7009415ec8cd43945c0bcace7677fb681f465a353109317e4c647a3f'}

CONTRACTS_251 = {
    'pike': {'klass': 'Pikeman', 'method': 'DecrementPikeUses', 'params': 1, 'size': 459,
             'sha256': 'e13f82a89ee03fb09dd26c2ab46d8adbd9d1b3475c2481f22a87d1c36cd17354', 'site': 0},
    'camp': {'klass': 'Forest', 'method': 'UpdateRegion', 'params': 0, 'size': 3206,
             'sha256': 'dc27fffea29641d8a0029db2f0483a43f2658db1aa7cc63373df94ddbc03a758',
             'site': 2860, 'callee': ('ForestItem', 'FadeAndRemove'), 'callee_params': 1},
    'stone': {'klass': 'Boulder', 'method': 'HitObject', 'params': 2, 'size': 7945,
              'sha256': 'a31c8bd24897adab615e41c09d50e7cad9f127fc4f04e8382d45913776b61687',
              'site': 6460, 'callee': ('Damageable', 'IsDamagedBy'), 'callee_params': 1},
    'fire': {'klass': 'DamagingArea', 'method': 'OnTriggerEnter2D', 'params': 1, 'size': 1231,
             'sha256': 'd0ffcddf37a1d9f847520fb59923bc0b7db71bb3059bdc9b35e5af6b03fec2ae',
             'site': 448, 'callee': ('Damageable', 'IsDamagedBy'), 'callee_params': 1},
    'pool_query': {'klass': 'Pool', 'method': 'GetPoolByInstance', 'params': 1, 'size': 614,
                   'sha256': '1bf902455c0d35be031cd25bc50eb425a5b56e2ecd618b3f5c53b1bae0d74cee', 'site': None},
    'specialist_hp': {'klass': 'Damageable', 'method': 'ReceiveDamage', 'params': 4, 'size': 4491,
                      'sha256': '61a08e329efcb79b379f1170ea7fd4de4ad22b352430fd7a548967bf1a9a31ff',
                      'site': 2495, 'callee': ('Damageable', 'set_hitPoints'), 'callee_params': 1},
    'banker_capacity': _BANKER_CAPACITY_251,
}


def contracts_for(game):
    from game_compatibility import binding
    return CONTRACTS_251 if binding(game).native_layout == 3 else CONTRACTS
