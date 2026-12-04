"""Real stock-array regression and native overflow accounting conservation."""
import ctypes as C,json,struct,subprocess,sys
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from shop_catalog import shop_stock,shop_items

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('picked_field',('pickedUp','<pickedUp>k__BackingField'))
def test_droppable_array_stock_uses_live_items_not_the_map_site_whitelist(picked_field):
    g=NS(read_ptr=lambda at:{100+0x50:200,1+0x10:11,2+0x10:12,3+0x10:0}.get(at,0),
         read_int=lambda at:3,read_mem=lambda at,size:struct.pack('<QQQ',1,2,3),
         read_byte=lambda at:at==2+0x100)
    r=NS(class_name=lambda obj:'Droppable[]' if obj==200 else 'Droppable',
         fields=lambda obj:{'_items':0x50} if obj==100 else {picked_field:0x100})
    assert shop_stock(g,r,100,lambda *args:pytest.fail('site whitelist must not be used'),9,
                      lambda obj:(obj,9))==1

@pytest.mark.parametrize('count,raw,expected',[(0,b'',[]),(129,b'',None),(-1,b'',None),(1,b'bad',None),(1,None,None)])
def test_shop_array_limits_and_unreadable_stock_are_not_reported_as_zero(count,raw,expected):
    g=NS(read_int=lambda at:count,read_mem=lambda *args:raw)
    assert shop_items(g,NS(class_name=lambda obj:'Droppable[]'),123,None)==expected

def test_native_overflow_gate_executes_with_real_machine_code_in_separate_process():
    p=subprocess.run([sys.executable,str(ROOT/'scratch/session_r44/check_overflow_gate.py')],cwd=ROOT,
        capture_output=True,text=True,timeout=20,creationflags=subprocess.CREATE_NO_WINDOW)
    assert p.returncode==0,p.stdout+p.stderr
    result=json.loads(p.stdout);assert result['count']>=24 and not result['game_writes']

def test_real_game_overflow_callsite_is_still_unique_and_matches_the_verified_callback():
    import pefile
    p=pefile.PE(str(ROOT/'GameAssembly.dll'),fast_load=True);data=(ROOT/'GameAssembly.dll').read_bytes()
    target=0x9BCA00;at=p.get_offset_from_rva(target+0xCE)
    code=data[at:at+14];assert code[:10]==bytes.fromhex('8b57304533c0488bc8e8')
    function=target+0xDC+struct.unpack_from('<i',code,10)[0]
    at=p.get_offset_from_rva(function)
    assert data[at:at+12]==bytes.fromhex('48895c2410564883ec308bf2')
