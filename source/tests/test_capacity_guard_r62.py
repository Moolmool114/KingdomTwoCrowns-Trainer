"""Run the compiled production guard, without attaching to or writing the game."""
from pathlib import Path
from types import SimpleNamespace as NS
import ctypes as C
import struct,subprocess
import pytest
from conftest import compiler_setup
from banker_capacity import capacity_failure_message

ROOT=Path(__file__).resolve().parents[1]

@pytest.fixture(scope='session')
def capacity_probe(tmp_path_factory):
    folder=tmp_path_factory.mktemp('native_capacity_guard')
    dll=folder/'capacity_probe.dll'
    bat=compiler_setup()
    command=(f'call "{bat}" >nul && cl.exe /nologo /O2 /LD /EHsc '
             f'"{ROOT / "tests/native_capacity_probe_r62.cpp"}" '
             f'/Fo"{folder / "probe.obj"}" /Fd"{folder / "probe.pdb"}" '
             f'/link /OUT:"{dll}" /IMPLIB:"{folder / "probe.lib"}"')
    result=subprocess.run(command,shell=True,capture_output=True,timeout=120)
    assert result.returncode==0,(result.stdout+result.stderr).decode(errors='replace')
    native=C.CDLL(str(dll))
    native.ProbeCapacityWallet.argtypes=[C.c_void_p]
    native.ProbeCapacityWallet.restype=C.c_int
    native.Core_GetLastError.restype=C.c_char_p
    return native

class Wallet:
    def __init__(self,flag_offset=8):
        self.blocks=[]
        self.wallet=self.alloc(0x100);self.klass=self.alloc(0x180)
        self.fields=self.alloc(6*32);self.statics=self.alloc(256)
        self.put(self.wallet,'<Q',self.klass)
        self.put(self.klass+0x10,'<Q',self.string('Wallet'))
        self.put(self.klass+0x18,'<Q',self.string(''))
        self.put(self.klass+0x80,'<Q',self.fields)
        self.put(self.klass+0xB8,'<Q',self.statics)
        self.put(self.klass+0x124,'<H',5)
        names=[('TotalCapacity',0x54),('showCurrencyBag',0x51),('_playerRef',0x78),
               ('_currencyBag',0x70),('<InfiniteMoney>k__BackingField',flag_offset)]
        for i,(name,offset) in enumerate(names):
            kind=self.alloc(16);self.put(kind+8,'<I',0x20010 if i==4 else 0)
            self.put(self.fields+i*32,'<QQQiI',self.string(name),kind,self.klass,offset,0)
        self.flag_offset=flag_offset
    def alloc(self,size):
        block=C.create_string_buffer(size);self.blocks.append(block)
        return C.addressof(block)
    def string(self,value):
        data=value.encode()+b'\0';address=self.alloc(len(data))
        C.memmove(address,data,len(data));return address
    def put(self,address,fmt,*values):
        data=struct.pack(fmt,*values);C.memmove(address,data,len(data))
    def snapshot(self):return tuple(bytes(block) for block in self.blocks)

@pytest.mark.parametrize('offset',[0,8,127,255])
def test_current_wallet_metadata_works_without_any_module_usage_slot(capacity_probe,offset):
    wallet=Wallet(offset);before=wallet.snapshot()
    assert capacity_probe.ProbeCapacityWallet(wallet.wallet)==1
    assert wallet.snapshot()==before

@pytest.mark.parametrize('bad',['name','namespace','owner','count','missing_flag','duplicate_flag',
    'not_static','not_boolean','flag_offset','layout','statics','invalid_flag','native_infinite'])
def test_foreign_layout_and_active_native_money_still_reject_without_writes(capacity_probe,bad):
    w=Wallet();field=w.fields+4*32
    if bad=='name':w.put(w.klass+0x10,'<Q',w.string('OtherWallet'))
    if bad=='namespace':w.put(w.klass+0x18,'<Q',w.string('OtherMod'))
    if bad=='owner':w.put(field+16,'<Q',0)
    if bad=='count':w.put(w.klass+0x124,'<H',129)
    if bad=='missing_flag':w.put(w.klass+0x124,'<H',4)
    if bad=='duplicate_flag':
        C.memmove(w.fields+5*32,field,32);w.put(w.klass+0x124,'<H',6)
    if bad in ('not_static','not_boolean'):
        kind=struct.unpack('<Q',C.string_at(field+8,8))[0]
        w.put(kind+8,'<I',0x20000 if bad=='not_static' else 0x80010)
    if bad=='flag_offset':w.put(field+24,'<i',256)
    if bad=='layout':w.put(w.fields+24,'<i',0x58)
    if bad=='statics':w.put(w.klass+0xB8,'<Q',1)
    if bad=='invalid_flag':w.put(w.statics+w.flag_offset,'<B',2)
    if bad=='native_infinite':w.put(w.statics+w.flag_offset,'<B',1)
    before=w.snapshot()
    assert capacity_probe.ProbeCapacityWallet(w.wallet)==0
    assert w.snapshot()==before
    reason=capacity_probe.Core_GetLastError().decode()
    assert reason=='Capacity: '+('native_infinite_money_enabled' if bad=='native_infinite' else 'wallet_metadata_unavailable')

@pytest.mark.parametrize('raw,word',[(b'Capacity: wallet_metadata_unavailable','钱包结构'),
    (b'Capacity: entry_mismatch rva=0x813C30','入口与原版不一致'),
    (b'Capacity: native_infinite_money_enabled','原生无限金钱'),
    (b'Capacity: resource_conflict','冲突'),(b'Capacity: wallet_not_ready','载入'),
    (b'unknown','其他模组')])
def test_ui_uses_the_specific_guard_and_older_cores_keep_a_fallback(raw,word,caplog):
    assert word in capacity_failure_message(NS(Core_GetLastError=lambda:raw))
    assert raw.decode() in caplog.text

def test_old_core_without_reason_export_is_supported():
    assert '扩容未开启' in capacity_failure_message(NS())
