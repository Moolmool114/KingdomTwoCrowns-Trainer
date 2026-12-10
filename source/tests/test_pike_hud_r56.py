"""Counter reads never change NPC discovery, real death flags or camera geometry."""
import struct
import pytest
from pike_hud import PikeUses
from entity_health import cluster_health,health_mode
from test_npc_sources_r42 import memory,VIEW
from test_split_hud import m
from test_split_hud import snapshot,canvas_texts,tk_root
from hud_support import RetainedHUDCanvas
from types import SimpleNamespace as NS

def add_pike(g,uses=18,maximum=30):
    obj,ch,go,_=g.actor('Pikeman',0,character=True,use_hp=False)
    klass=g.alloc();g.ptr(obj,klass);g.schemas['Pikeman']['<RemainingPikeUses>k__BackingField']=0x168
    g.integer(obj+0x168,uses)
    g.put(g.module_base+0x8000,b'\x8b\x81\x68\x01\x00\x00\xc3')
    g.put(g.module_base+0x8100,b'\0'*1456)
    g.put(g.module_base+0x8200,b'\xc7\x87\x68\x01\x00\x00'+struct.pack('<I',maximum))
    method=g.runtime.method
    g.runtime.method=lambda p,n,c:0x8000 if n=='get_RemainingPikeUses' else 0x8100 if n=='OnEnable' else method(p,n,c)
    g.primary([ch]);g.source('_pikemen',[obj]);return obj,ch,go

def test_actual_counter_replaces_one_hp_without_modifying_damage_or_position(memory):
    g=memory;obj,ch,go=add_pike(g);damage=g.comps[go]['Damageable'];before=g.read_mem(damage,0x140)
    row=g.scan()[0]
    assert row['metric']=='weapon_uses' and row['hp']==18 and row['max_hp']==30
    assert row['alive'] is True and row['x']==0 and g.read_mem(damage,0x140)==before
    cluster=cluster_health(dict(name='长矛兵',coins=0),[row])
    assert cluster['label']=='[长矛兵] 余18/30次' and health_mode(row)=='weapon_uses'

def test_counter_updates_zero_remains_visible_and_actual_death_still_hides(memory):
    g=memory;obj,ch,go=add_pike(g)
    assert g.scan()[0]['hp']==18
    g.integer(obj+0x168,0);row=g.scan()[0];assert row['hp']==0 and row['alive'] is True
    g.put(g.comps[go]['Damageable']+0x109,b'\1');assert not g.scan()

@pytest.mark.parametrize('bad',['getter','initializer','negative','large','missing_field'])
def test_unverified_or_missing_counter_keeps_npc_and_uses_unknown_label(memory,bad):
    g=memory;obj,ch,go=add_pike(g)
    if bad=='getter':g.put(g.module_base+0x8000,b'\xe9')
    if bad=='initializer':g.put(g.module_base+0x8200,b'\x90')
    if bad=='negative':g.integer(obj+0x168,-1)
    if bad=='large':g.integer(obj+0x168,10001)
    if bad=='missing_field':g.schemas['Pikeman'].pop('<RemainingPikeUses>k__BackingField')
    rows=g.scan();assert len(rows)==1 and rows[0]['alive'] is True
    assert cluster_health(dict(name='长矛兵',coins=2),rows)['label']=='[长矛兵] 余—次 (持币:2)'

def test_native_initializer_supplies_actual_default_not_hardcoded_thirty(memory):
    g=memory;add_pike(g,uses=49,maximum=60);row=g.scan()[0]
    assert row['hp']==49 and row['max_hp']==60

def test_no_pikemen_means_no_extra_reads_and_does_not_touch_other_roles(memory):
    g=memory;rows=[dict(role=role,hp=3,max_hp=5) for role in ('citizen','ninja','berserker','greed_archer')]
    old=[dict(row) for row in rows];reads=g.reads
    PikeUses(g).enrich(g.runtime,rows,())
    assert g.reads==reads and rows==old

def test_cached_counter_has_no_repeated_metadata_or_component_discovery(memory):
    g=memory;obj,ch,go=add_pike(g);g.scan();source=g._npc_snapshot.pike_uses
    g.runtime.method=lambda *a:pytest.fail('method rediscovery')
    g.runtime.fields=lambda *a:pytest.fail('layout rediscovery')
    rows=[dict(uid=ch,_go=go,role='pikeman',alive=True)];reads=g.reads
    source.enrich(g.runtime,rows,((obj,'pikeman',go,ch),))
    assert g.reads-reads==2 and rows[0]['hp']==18

def test_merged_uses_label_and_nonmerged_label_keep_exact_totals():
    items=[dict(metric='weapon_uses',weapon_uses_known=True,hp=18,max_hp=30),
           dict(metric='weapon_uses',weapon_uses_known=True,hp=5,max_hp=30)]
    result=cluster_health(dict(name='长矛兵',coins=0),items)
    assert result['label']=='[长矛兵 ×2] 余23/60次' and (result['hp'],result['max_hp'])==(23,60)

def test_ninja_from_shared_pikemen_registry_keeps_real_hp(memory):
    g=memory;obj,ch,go,_=g.actor('Ninja',0,character=True,use_hp=True);g.primary([ch]);g.source('_pikemen',[obj])
    row=g.scan()[0]
    assert row['role']=='ninja' and (row['hp'],row['max_hp'])==(3,5) and 'metric' not in row

@pytest.mark.parametrize('uses,known,expected',[(18,True,'余18/30次'),(0,True,'余0/30次'),(0,False,'余—次')])
@pytest.mark.parametrize('merge',(False,True))
def test_real_hud_keeps_zero_and_unknown_weapon_bars_and_original_worker(tk_root,uses,known,expected,merge):
    overlay=m.BossOverlay(tk_root,NS(h_process=0));overlay.integrity_ok=True
    overlay.canvas=RetainedHUDCanvas(tk_root);overlay.merge_bars_enabled=merge
    data=snapshot();data['on_screen_citizens']=[dict(uid=31,x=-2,name='长矛兵',role='pikeman',
        hp=uses,max_hp=30,coins=0,metric='weapon_uses',weapon_uses_known=known),
        dict(uid=21,x=3,name='工匠',role='worker',hp=1,max_hp=1,coins=0)]
    try:
        overlay._draw_hud_frame(data,1280,900,{},1.,1.,False)
        text=canvas_texts(overlay.canvas)
        assert any(expected in s for s in text) and any('[工匠]' in s and '1/1' in s for s in text)
        assert {21,31}<=set(overlay.canvas._npc_covered_uids)
    finally:overlay.canvas.destroy();overlay.canvas=None;overlay.close()
