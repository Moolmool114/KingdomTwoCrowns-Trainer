"""Regression cases from the R33 audit, including bounded scan and shared map reads."""
import ast
import hashlib
import json
import logging
from pathlib import Path
import struct
from types import SimpleNamespace as NS
from unittest.mock import Mock,patch
import pytest
from entity_hud import scan_enemies,map_enemy_positions,enemy_snapshot
from wall_status import track_wall
from game_fingerprint import FingerprintCollector,CORE_FILES,status_rows
from workshop_runtime import WorkshopRuntime,WorkshopUnavailable

ROOT=Path(__file__).resolve().parents[1]
VIEW=dict(cam_x=0.,cam_w=20.,cam_min_x=-10.,cam_max_x=10.)
WAVE_CODE=b'\x48\x8b\xc4\xf3\x0f\x11\x47\x6c'+b'\x90'*8+b'\xf3\x0f\x5c\x30\xf3\x0f\x11\x77\x68'

class EnemyReader:
    def __init__(self,units,verified=True):
        self.pid=9;self.module_base=10000000;self._scene_generation=1
        self.mem={};self.pointers={1000+0x38:2000,1000+0x58:3000,2000+0xC8:4000,3000+0x238:4000,4000+0x18:5000}
        self.ints={4000+0x24:len(units),5000+0x18:len(units)}
        self.transforms={};self.transform_calls=[];self.memory_calls=[]
        rows=[]
        for i,(kind,x,wave,estimate) in enumerate(units):
            obj=100000+i*4096;damage=obj+100000000;klass=66000+kind*64
            body=bytearray(0x78)
            struct.pack_into('<Q',body,0,klass);struct.pack_into('<Q',body,0x10,obj+1000000)
            struct.pack_into('<Q',body,0x40,damage);struct.pack_into('<i',body,0x48,kind)
            struct.pack_into('<i',body,0x60,wave)
            struct.pack_into('<f',body,0x6C,1000.);struct.pack_into('<f',body,0x68,1000.-estimate)
            self.mem[obj]=bytes(body);self.transforms[obj]=x
            self.ints.update({damage+0x104:3,damage+0x5C:4})
            rows.append(struct.pack('<iiQ',1,0,obj))
        self.mem[5000+0x20]=b''.join(rows)
        self.mem[self.module_base+0x500]=WAVE_CODE.ljust(2048,b'\x90') if verified else b'\x90'*2048
        fields={'_type':0x48,'damageable':0x40,'<waveType>k__BackingField':0x60,
            '<distanceFromWaveCenter>k__BackingField':0x68,'<WaveCenter>k__BackingField':0x6C,
            '<shouldRetreat>k__BackingField':0x70}
        self.runtime=NS(fields=Mock(return_value=fields),class_name=Mock(return_value='Enemy'),
                        field=lambda obj,name:obj+0xD0,method=Mock(return_value=0x500))
    def read_ptr(self,p):return self.pointers.get(p,0)
    def read_int(self,p):return self.ints.get(p,0)
    def read_byte(self,p):return 0
    def read_mem(self,p,n):
        self.memory_calls.append((p,n));data=self.mem.get(p)
        return data[:n] if data is not None and len(data)>=n else None
    def get_transform_x(self,obj):
        self.transform_calls.append(obj);return self.transforms.get(obj)
    def _get_workshop_runtime(self):return self.runtime

def test_far_wave_monsters_do_not_walk_transform_chains_each_frame():
    reader=EnemyReader([(0,1000.,1,1000.)]*2048)
    scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert not reader.transform_calls
    assert reader.runtime.fields.call_count==1 and reader.runtime.class_name.call_count==1
    scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert not reader.transform_calls and reader.runtime.method.call_count==1

@pytest.mark.parametrize('kind,wave,verified',[(0,0,True),(0,1,False),(11,1,True),(12,1,True)])
def test_zero_wave_converted_units_and_changed_code_are_never_coarse_culled(kind,wave,verified):
    reader=EnemyReader([(kind,2.,wave,1000.)],verified)
    result=scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert [row['x'] for row in result[3]]==[2.]
    assert len(reader.transform_calls)==1

def test_visible_bars_use_true_position_and_bosses_always_use_true_position():
    reader=EnemyReader([(0,4.,1,3.),(5,6.,1,1000.)])
    result=scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert result[3][0]['x']==4. and result[2][0]['x']==6.

def test_conversion_is_excluded_from_friendly_bars_without_fast_role_polling():
    reader=EnemyReader([(12,2.,0,1000.)])
    scan_enemies(reader,1000,3000,[VIEW],True,True,{})
    assert reader._hud_hostile_damageables=={100100000}

def test_second_player_view_is_included_in_culling():
    reader=EnemyReader([(0,1000.,1,1000.)])
    second=dict(VIEW,cam_x=1000.,cam_min_x=990.,cam_max_x=1010.)
    assert scan_enemies(reader,1000,3000,[VIEW,second],True,True,{})[3][0]['x']==1000.

def test_map_reuses_header_and_visible_position_and_keeps_far_wave_marker():
    reader=EnemyReader([(0,4.,1,3.),(0,1000.,1,1000.)])
    with patch('entity_hud.time.monotonic',return_value=10.):
        scan_enemies(reader,1000,3000,[VIEW],True,True,{})
        before=len(reader.memory_calls)
        assert map_enemy_positions(reader,1000,3000,(-1500,1500))==((4.,False),(1000.,False))
        # R73: the header/visible position are reused. A far map point must
        # read its actual Transform once; a wave estimate is not a coordinate.
        assert reader.memory_calls[before:]==[(100104096+0x58,8),(100104096+0x100,10)]
        before=len(reader.memory_calls)
        assert map_enemy_positions(reader,1000,3000,(-1500,1500))==((4.,False),(1000.,False))
        assert len(reader.memory_calls)==before
        assert len(reader.transform_calls)==2

def test_changed_scene_and_process_do_not_reuse_old_frame_or_metadata():
    reader=EnemyReader([(0,1000.,1,1000.)])
    with patch('entity_hud.time.monotonic',return_value=10.):
        old=enemy_snapshot(reader,1000,3000)
        reader._scene_generation+=1
        assert enemy_snapshot(reader,1000,3000) is not old
        reader.pid+=1
        enemy_snapshot(reader,1000,3000)
        assert reader.runtime.fields.call_count==2

def live_wall():return dict(side='右侧',name='外墙',x=50,lvl=5,hp=40,intact=True,
    destroyed=False,damageable=100,native=300,**{'class':200})

def test_zero_hp_then_destroyed_emits_once_even_after_unregister():
    record,_=track_wall({},live_wall(),monotonic=10.)
    record,alert=track_wall(record,dict(record,intact=False,hp=0),monotonic=10.1)
    assert alert is None
    record,alert=track_wall(record,dict(record,destroyed=True,native=0),monotonic=10.2,now=99.)
    assert alert['time']==99.
    _,again=track_wall(record,dict(record,destroyed=True),monotonic=10.3)
    assert again is None

@pytest.mark.parametrize('change',[{'lvl':6},{'damageable':101},{'native':301},{'class':201}])
def test_upgrade_or_reused_identity_does_not_emit_breach(change):
    record,_=track_wall({},live_wall(),monotonic=10.)
    _,alert=track_wall(record,dict(record,intact=False,destroyed=True,**change),monotonic=10.1)
    assert alert is None

def test_first_load_ruins_and_expired_zero_samples_do_not_emit():
    _,alert=track_wall({},dict(live_wall(),intact=False,destroyed=True),monotonic=10.)
    assert alert is None
    record,_=track_wall({},live_wall(),monotonic=10.)
    _,alert=track_wall(record,dict(record,intact=False,destroyed=True),monotonic=12.1)
    assert alert is None

def test_calendar_attack_flag_reads_one_byte_and_keeps_active_battle_guard():
    r=object.__new__(WorkshopRuntime)
    r.game=NS(get_managers_inst=lambda:1000);r.ptr=lambda _:2000;r.class_name=lambda _:'Kingdom'
    r.field=lambda obj,name:name
    r.core=NS(Core_ReadInt=Mock(return_value=0),Core_ReadByte=Mock(return_value=0))
    r.prerequisites('DIR_SKIP_DAY')
    assert r.core.Core_ReadInt.call_args_list[0].args==('_retaliationsQueued',)
    assert ('_enemiesAttacking',) in [c.args for c in r.core.Core_ReadByte.call_args_list]
    r.core.Core_ReadByte=Mock(side_effect=lambda key:int(key=='_enemiesAttacking'))
    with pytest.raises(WorkshopUnavailable,match='进攻'):r.prerequisites('DIR_SKIP_DAY')

def test_map_view_log_has_a_placeholder_for_each_persisted_option():
    tree=ast.parse((ROOT/'KingdomTrainer.pyw').read_text(encoding='utf-8'))
    fmt=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Constant)
        and isinstance(n.value,str) and n.value.startswith('[MAP_VIEW]'))
    value=logging.LogRecord('test',20,'',0,fmt,('text',1,True,'classic','builtin',False,True,(),True,False,True,False),None).getMessage()
    assert 'wall_health=False' in value

@pytest.mark.parametrize('supported',[False,True])
def test_historical_fingerprint_is_recognized_without_claiming_current_rules(tmp_path,supported):
    root=tmp_path/'game';root.mkdir()
    values=(b'assembly',b'unity',struct.pack('<II',0xFAB11BAF,31))
    hashes={}
    for name,data in zip(CORE_FILES,values):
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
        hashes[name]=hashlib.sha256(data).hexdigest()
    profile=tmp_path/'profiles.json'
    version, revision = ('2.4.7', '25901') if supported else ('2.4.6', '25892')
    profile.write_text(json.dumps(dict(profiles=[dict(id='known',version=version,revision=revision,
                                                       current_rules=supported,sha256=hashes)])))
    with patch('game_fingerprint.pe_info',return_value={'architecture':'x64'}),patch('game_fingerprint.file_version',return_value=None):
        collector = FingerprintCollector(tmp_path/'cache',profile)
        report = collector.collect(root)
        build_info = root/'BuildInfo.txt'
        build_info.write_text('Version: 2.4.5\nRevision: 25600\n',encoding='utf8')
        stale = collector.collect(root)
        build_info.unlink()
        (root/CORE_FILES[0]).write_bytes(b'unrecognized assembly')
        unknown = collector.collect(root, force=True)
    assert report['compatibility']['recognized'] and report['compatibility']['verified'] is supported
    assert report['game_version'] == version and report['build_info']['Revision'] == revision
    assert stale['game_version'] == version and stale['build_info']['Revision'] == revision
    assert not unknown['compatibility']['recognized']
    assert unknown['game_version'] is None and 'Revision' not in unknown['build_info']
    assert status_rows(report)[0][2] is supported
    if not supported:assert '请配合对应版本' in report['compatibility']['message']
