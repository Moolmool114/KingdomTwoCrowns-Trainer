"""Regression for stale diagnostic RVAs erasing valid live currency evidence."""
from types import SimpleNamespace as NS
import struct
import pytest
from wallet_audit import read_snapshot,wallet_evidence,ENTRY_METHODS,WalletUnavailable
from diagnostic_capture import _payment_context

class Memory:
    def __init__(self,metadata=True):
        self.pid=12;self.h_process=1;self.module_base=0x10000000
        self.core=NS(Core_GetCheat=lambda _:False)
        self.memory={};self.reads=[];self.scope=(0x1000,0x2000,0x3000,0x4000,0x5000,0x6000,0x7000)
        self._process_generation=1
        for at,value in ((0x2080,0x4000),(0x2088,0),(0x4010,0x5000),(0x40F0,0x8000),
                         (0x8000,0xA000),(0x8010,0x9000),(0x8078,0x4000),(0xA010,0xB000),
                         (0x8060,0xC000),(0xC000,0xD000),(0xD010,0xE000),(0xC030,0xF000)):
            self.put(at,'<Q',value)
        self.write(0xB000,b'Wallet\0'.ljust(32,b'\0'))
        self.write(0xE000,b'CurrencyMap`1\0'.ljust(32,b'\0'))
        self.put(0x4220,'<B',1);self.put(0x42A4,'<i',0);self.put(0x42A8,'<B',0)
        self.put(0x8054,'<i',30);self.put(0x8051,'<B',1)
        self.put(0xF018,'<Qii',0x11000,2,1);self.put(0x11018,'<Q',2)
        self.put(0x11020,'<8i',0,-1,0,23,1,-1,1,4)
        if metadata:self.metadata()
    def write(self,address,value):self.memory.update({address+i:byte for i,byte in enumerate(value)})
    def put(self,address,fmt,*values):self.write(address,struct.pack(fmt,*values))
    def read_mem(self,address,size):
        self.reads.append((address,size))
        try:return bytes(self.memory[address+i] for i in range(size))
        except KeyError:return None
    def read_ptr(self,address):return struct.unpack('<Q',self.read_mem(address,8))[0]
    def read_int(self,address):return struct.unpack('<i',self.read_mem(address,4))[0]
    def read_byte(self,address):return self.read_mem(address,1)[0]
    def scene_identity(self):return self.scope
    def is_gameplay_ready(self):return True
    def metadata(self):
        self.put(0xA120,'<4H',4,0,1,0)
        self.put(0xA080,'<Q',0x12000);self.put(0xA098,'<Q',0x14000);self.put(0xA0B8,'<Q',0x15000)
        self.put(0x12000,'<QQQiI',0x13000,0x13100,0xA000,0,0)
        self.write(0x13000,b'<InfiniteMoney>k__BackingField\0'.ljust(32,b'\0'))
        self.put(0x13108,'<I',0x80020011);self.put(0x15000,'<B',0)
        for i,(name,params) in enumerate(ENTRY_METHODS.values()):
            info=0x16000+i*0x100;string=0x18000+i*0x100
            address=self.module_base+0x8000+i*0x100
            self.put(0x14000+i*8,'<Q',info);self.write(info,b'\0'*0x58)
            self.put(info,'<Q',address);self.put(info+0x18,'<Q',string)
            self.put(info+0x20,'<Q',0xA000);self.put(info+0x52,'<B',params)
            self.write(string,(name.encode()+b'\0').ljust(256,b'\0'))
            self.write(address,b'\x48\x89\x5c\x24\x10')

def test_absent_old_module_pointer_no_longer_discards_valid_balances():
    game=Memory();before=dict(game.memory)
    result=read_snapshot(game)
    assert result['state']=='ready' and result['wallets'][0]['currency']['Gems']==4
    assert result['native_infinite_money'] is False and result['wallet_evidence']['status']=='ready'
    assert all(at!=game.module_base+0x3D21980 for at,_ in game.reads)
    assert game.memory==before

def test_missing_optional_metadata_preserves_known_balance_as_unknown_controls():
    result=read_snapshot(Memory(False))
    assert result['state']=='ready' and result['wallets'][0]['currency']['Coins']==23
    assert result['native_infinite_money'] is None and result['wallet_evidence']['status']=='unavailable'
    assert result['entry_prefixes']=={} and result['entry_rvas']=={}

@pytest.mark.parametrize('enabled',[0,1])
def test_reads_actual_static_boolean_and_actual_declared_method_addresses(enabled):
    game=Memory();game.put(0x15000,'<B',enabled)
    result=wallet_evidence(game,0x8000)
    assert result['native_infinite_money'] is bool(enabled)
    assert result['entry_rvas']=={name:hex(0x8000+i*0x100) for i,name in enumerate(ENTRY_METHODS)}

@pytest.mark.parametrize('fault',['field_owner','method_owner','not_static','not_bool','method_pointer','missing_code','invalid_flag'])
def test_optional_faults_never_erase_balance_or_fabricate_disabled_state(fault):
    game=Memory()
    if fault=='field_owner':game.put(0x12010,'<Q',0xFEED)
    if fault=='method_owner':game.put(0x16020,'<Q',0xFEED)
    if fault=='not_static':game.put(0x13108,'<I',0x80020001)
    if fault=='not_bool':game.put(0x13108,'<I',0x80080011)
    if fault=='method_pointer':game.put(0x16000,'<Q',0x4000)
    if fault=='missing_code':del game.memory[game.module_base+0x8000]
    if fault=='invalid_flag':game.put(0x15000,'<B',64)
    result=read_snapshot(game)
    assert result['state']=='ready' and result['wallets'][0]['currency']['Gems']==4
    assert result['wallet_evidence']['status'] in ('unavailable','partial')
    if fault!='missing_code':assert result['native_infinite_money'] is None

def test_metadata_cache_is_bounded_and_process_generation_invalidates_it():
    game=Memory();wallet_evidence(game,0x8000);game.reads.clear()
    for _ in range(100):wallet_evidence(game,0x8000)
    assert not any(at in (0xA120,0x12000,0x14000,0x16000) for at,_ in game.reads)
    assert len(game._wallet_audit_binding)==2
    game._process_generation+=1;game.reads.clear();wallet_evidence(game,0x8000)
    assert (0xA120,8) in game.reads

def test_invalid_balance_is_still_rejected_not_downgraded_to_optional_failure():
    game=Memory();del game.memory[0x11020]
    with pytest.raises(WalletUnavailable):read_snapshot(game)

def payment_scene(currency=1):
    pointers={0x2080:0x4000,0x2088:0,0x4010:0x5000,0x4030:0x8000,0x4038:0,0x8010:0x9000}
    fields={0x4000:{'hasLocalAuthority':0x28,'<selectedPayable>k__BackingField':0x30,'_completingPayable':0x38},
            0x8000:{'price':0x20,'_currency':0x24}}
    game=NS(read_ptr=lambda at:pointers.get(at,0),read_byte=lambda at:1,
            read_int=lambda at:{0x8020:4,0x8024:currency}[at])
    runtime=NS(class_name=lambda obj:{0x4000:'Player',0x8000:'Cabin'}.get(obj),fields=lambda obj:fields[obj])
    return game,runtime,pointers

@pytest.mark.parametrize('currency,label',[(0,'Coins'),(1,'Gems')])
def test_manual_context_distinguishes_four_gems_from_four_coins_without_raw_addresses(currency,label):
    game,runtime,_=payment_scene(currency)
    result=_payment_context(game,runtime,0x2000)
    assert result['players']==[dict(player=1,targets=[dict(role='selected',kind='Cabin',price=4,currency=label)])]
    assert '32768' not in str(result) and '0x8000' not in str(result)

def test_manual_capture_rejects_unrecognized_currency():
    game,runtime,_=payment_scene(999)
    assert _payment_context(game,runtime,0x2000)['players']==[]
