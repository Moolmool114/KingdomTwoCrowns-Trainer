"""Actual scanner inputs for numerical HP, event-only NPCs and all known roles."""
import copy
import struct
from types import SimpleNamespace as NS
from unittest.mock import patch
import pytest
from entity_health import damage_health
from entity_hud import citizen_record,scan_enemies,map_enemy_positions
from entity_catalog import ENEMY_TYPES,ENEMY_COMPONENT_NAMES
from hud_palette import ROLE_CONFIG
from test_review_fixes_r34 import EnemyReader,VIEW
from test_split_hud import m,snapshot,tk_root,canvas_texts

FRIENDLY=tuple(k for k in ROLE_CONFIG if not k.startswith('greed_'))

def blocks(use_hp=False,hp=0,maximum=0,dead=False):
    config=bytearray(8);state=bytearray(10)
    config[0]=int(use_hp);struct.pack_into('<i',config,4,maximum)
    struct.pack_into('<i',state,4,hp);state[9]=int(dead)
    return bytes(config),bytes(state)

class CitizenReader:
    def __init__(self,role,**health):
        self.character=0x400000;self.damage=0x800000;self.role=role
        self.config,self.state=blocks(**health);self.calls=[]
        self.x=2.;self._hud_hostile_damageables=set()
    def read_mem(self,p,n):
        self.calls.append((p,n))
        return {self.damage+0x58:self.config,self.damage+0x100:self.state}.get(p)
    def read_ptr(self,p):
        return {self.character+0xC8:self.damage,self.character+0x10:0x900000,
                0x900000+0x20:0x1000000,self.character+0x98:0x1100000}.get(p,0)
    def get_transform_x(self,p):return self.x
    def npc_role(self,ch,go):return self.role
    def wallet_currency(self,wallet):return 2
    def row(self):return citizen_record(self,self.character,[VIEW],{},ROLE_CONFIG)

@pytest.mark.parametrize('role',FRIENDLY)
def test_all_friendly_roles_survive_zero_hp_when_the_game_disables_hitpoints(role):
    reader=CitizenReader(role)
    row=reader.row()
    assert row and row['role']==role and row['name']==ROLE_CONFIG[role][0]
    assert row['alive'] is True and not row['uses_hit_points'] and row['hp']==0
    assert reader.calls==[(reader.damage+0x58,8),(reader.damage+0x100,10),(0x1100000+0x28,4),(reader.character+0x44,1)]
    assert row['tax_due'] is False

@pytest.mark.parametrize('role',FRIENDLY)
def test_death_flag_hides_every_friendly_role_even_with_positive_hp(role):
    assert CitizenReader(role,use_hp=True,hp=12,maximum=12,dead=True).row() is None

@pytest.mark.parametrize('role',FRIENDLY)
def test_real_tk_draws_all_friendly_roles_with_original_label_format(tk_root,role):
    reader=CitizenReader(role);row=reader.row()
    data=snapshot();data['on_screen_citizens']=[row]
    overlay=m.BossOverlay(tk_root,NS(h_process=1,pid=123,module_base=0,
        get_game_window_rect=lambda:(999,-30000,-30000,1280,901)))
    overlay.integrity_ok=True
    try:
        with patch.object(m.user32,'IsIconic',return_value=0),patch.object(m.user32,'GetForegroundWindow',return_value=0):
            overlay.update_overlay(data,{})
        canvas=overlay._split_canvases[1]
        # Assert the actual world label. The old first-text lookup could find
        # a statistics caption or the offscreen text-measurement probe instead.
        labels=[canvas.itemcget(i,'text') for i in canvas.find_withtag('__hud_world')
                if canvas.type(i)=='text' and canvas.itemcget(i,'state')!='hidden']
        label=next(value for value in labels if '['+ROLE_CONFIG[role][0] in value)
        assert '存活' not in label and '1/1' in label and '持币:2' in label
    finally:overlay.close()

def test_ninja_keeps_real_hp_and_health_modes_never_merge_into_each_other(tk_root):
    reader=CitizenReader('ninja',use_hp=True,hp=7,maximum=12)
    row=reader.row();row['sx']=20
    overlay=m.BossOverlay(tk_root,NS(h_process=0))
    try:
        cluster=overlay._build_citizen_cluster([row])
        assert '7/12' in cluster['label'] and '存活' not in cluster['label']
        other=CitizenReader('ninja').row();other['uid']+=1
        assert len(overlay.cluster_and_merge_citizens([row,other],1280,-10,20))==2
    finally:overlay.close()

def test_unknown_state_is_not_invented_hp_and_far_or_converted_npcs_are_not_read(tk_root):
    reader=CitizenReader('worker');reader.config=None
    row=reader.row();assert row and row['alive'] is None and not row['health_known']
    overlay=m.BossOverlay(tk_root,NS(h_process=0))
    try:
        row['sx']=20
        assert overlay._build_citizen_cluster([row])['label']=='[工匠] —/— (持币:2)'
    finally:overlay.close()
    reader=CitizenReader('worker');reader.x=1000
    assert reader.row() is None and not reader.calls
    reader=CitizenReader('greed_archer')
    assert reader.row() is None
    reader=CitizenReader('citizen');reader._hud_hostile_damageables={reader.damage}
    assert reader.row() is None and not reader.calls

@pytest.mark.parametrize('kind',tuple(ENEMY_TYPES))
def test_every_known_enemy_kind_keeps_its_hud_when_alive_and_disappears_on_death(kind):
    reader=EnemyReader([(kind,2.,0,1000.)])
    damage=100100000
    reader.mem[damage+0x58],reader.mem[damage+0x100]=blocks(use_hp=True,hp=3,maximum=4)
    result=scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert len(result[2])+len(result[3])==1
    reader.mem[damage+0x58],reader.mem[damage+0x100]=blocks(use_hp=True,hp=3,maximum=4,dead=True)
    result=scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert not result[2] and not result[3]
    assert map_enemy_positions(reader,1000,3000,(-20,20))==()

@pytest.mark.parametrize('name,label',[(n,l) for n,l in ENEMY_COMPONENT_NAMES.items() if l])
def test_independent_enemy_component_names_are_preserved(name,label):
    reader=EnemyReader([(13,2.,0,1000.)]);reader.runtime.class_name.return_value=name
    damage=100100000
    reader.mem[damage+0x58],reader.mem[damage+0x100]=blocks(use_hp=True,hp=3,maximum=4)
    assert scan_enemies(reader,1000,3000,[VIEW],True,True,{})[3][0]['name']==label

def test_non_numeric_enemy_uses_the_same_living_state_rule():
    reader=EnemyReader([(12,2.,0,1000.)]);damage=100100000
    reader.mem[damage+0x58],reader.mem[damage+0x100]=blocks()
    row=scan_enemies(reader,1000,3000,[VIEW],True,True,{})[3][0]
    assert row['hp']==0 and not row['uses_hit_points'] and row['health_known']
