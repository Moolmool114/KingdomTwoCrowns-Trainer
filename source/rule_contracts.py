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
