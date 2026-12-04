"""Shared converted-tower transaction fields, in eight-byte slots."""
FIELDS = (
 'magic','version','invoke','old','old_class','old_native','old_go_native','carrier','carrier_class','carrier_native',
 'header','header_id','route','prefab','prefab_class','prefab_native','prefab_go_native','prefab_id','level','tower_class',
 'persistent_class','construction_class','level_offset','build_total_offset','build_done_offset','postbox','postbox_class',
 'persistents','persistent_type_class','tower_registry','kingdom','kingdom_class','tower_registry_offset','prefab_dictionary',
 'prefab_entries','prefab_entry','prefab_count','prefab_version','prefab_version_offset','prefab_id_offset',
 'get_go','get_transform','get_parent','set_parent','get_position','set_position','get_rotation','set_rotation',
 'get_scale','set_scale','asset_swap','instantiate','register_object','get_component','force_complete','destroy',
 'persistent_contains','tower_contains','set_active','persistent_type','construction_type','tower_type','stamp_type',
 'stamp','stamp_class','stamp_native','stock_shop','stock_array','stock_count','stock_data','drop_stock','drop_force','drop_policy','stock_drop_count','stock_drop_exception',
 'stage','exception','primary_exception','rollback_exception','old_go','old_transform','new_go','new_transform',
 'new_persistent','new_construction','new_tower','new_stamp','new_header','prefab_go','swapped_prefab','parent','position0','position1',
 'rotation0','rotation1','scale0','scale1','zero','one','result','register_attempted','rollback_complete','last_method','primary_method',
)
INDEX={name:i for i,name in enumerate(FIELDS)}
MAGIC=0x4357544F57455231
VERSION=1
CONTEXT_SIZE=len(FIELDS)*8
