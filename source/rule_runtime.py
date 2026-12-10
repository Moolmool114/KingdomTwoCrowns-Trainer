"""Isolated optional-rule bindings and owned patches; no automatic attach or I/O."""
import ctypes as C
import struct
from game_compatibility import known_function, matches_contract
from workshop_runtime import WorkshopRuntime, WorkshopUnavailable
from rule_contracts import CONTRACTS, contracts_for
from remote_scratch import RemoteScratch, tracked_call
from win32_bindings import configure_memory_api

def qwords(*values):return struct.pack('<'+'Q'*len(values),*values)


def camp_contract_digest(game, target, original_body, callee):
    """Use a recovered contract only for the verified image and live named methods."""
    bundled = contracts_for(game)['camp']['sha256']
    if matches_contract(game, original_body, bundled):
        return bundled
    history = getattr(game, 'adaptation_history', None)
    proof = getattr(game, '_official_camp', None)
    report = getattr(game, 'fingerprint_report', None)
    if (proof is None and history is None) or not report or not original_body or not game.module_base or not game.pid:
        return None

    from hashlib import sha256
    from pefile import PEFormatError
    from game_entry_evidence import CAMP_ENTRY, CAMP_CALLEE, GameEntryEvidence, recipes, file_sha256, game_files
    from game_fingerprint import process_directory

    if proof is None:
        proof = history.entry_rule_for(report, CAMP_ENTRY)
    if (not proof or target - game.module_base != proof.get('rva') or callee - game.module_base != proof.get('callee_rva')
            or sha256(original_body).hexdigest() != proof.get('sha256')):
        return None
    try:
        directory = process_directory(game.pid)
        if any(file_sha256(directory / name) != digest for name, digest in game_files(report).items()):
            return None
        with GameEntryEvidence(directory, CAMP_ENTRY) as image:
            if image.camp_proof(target - game.module_base) != proof:
                return None
        dependency = game.read_mem(callee, recipes()[CAMP_CALLEE]['span'])
        if not dependency or sha256(dependency).hexdigest() != proof['callee_sha256']:
            return None
    except (OSError, ValueError, KeyError, PEFormatError):
        return None
    return proof['sha256']


class RuleBindings:
    def __init__(self,game):
        self.game=game;self.runtime=WorkshopRuntime(game)
        scene = self.runtime.refresh_scene()
        self.classes={};self.methods={};self.types={};self.shapes={};self.type_roots={}
        self.method_tables={};self.parameter_types={}
        self.camp_guard_digest = None
        self.scope=(game.pid,getattr(game,'_process_generation',0));self.handle=game.core.Core_GetProcessHandle()
        self.image=game.read_ptr(game.read_ptr(scene[1]))
        if self.runtime.text(game.read_ptr(self.image))!='Assembly-CSharp.dll':
            raise WorkshopUnavailable('游戏程序集尚未准备好')
        self.kernel=configure_memory_api()
        self.kernel.FlushInstructionCache.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t]
        self.kernel.FlushInstructionCache.restype=C.c_int
        self.kernel.VirtualProtectEx.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.c_ulong,C.POINTER(C.c_ulong)]

    def valid(self):
        if self.scope!=(self.game.pid,getattr(self.game,'_process_generation',0)):
            raise WorkshopUnavailable('游戏连接已变化')

    def write(self,address,data,executable=False):
        self.valid()
        if not self.game.write_mem(address,data) or self.game.read_mem(address,len(data))!=data:
            raise WorkshopUnavailable('新功能写入未确认')
        if executable and not self.kernel.FlushInstructionCache(self.handle,address,len(data)):
            raise WorkshopUnavailable('新功能指令缓存刷新失败')

    def klass(self,name):
        if name in self.classes:return self.classes[name]
        payload=b'\0'+name.encode('ascii')+b'\0'
        with RemoteScratch(self.game, len(payload), '无法准备类型查询', kernel=self.kernel, handle=self.handle, error=WorkshopUnavailable) as buf:
            self.write(buf,payload);out=C.c_uint64();r=self.runtime;r.check_scene()
            result=tracked_call(self.game.core.Core_CallMainThreadMethod4, r.exports()['il2cpp_class_from_name'],self.image,buf,buf+1,0,C.byref(out))
            if result!=1:raise WorkshopUnavailable('类型查询未完成，请稍后重试')
            klass=out.value
            if not klass or r.text(r.ptr(klass+0x10))!=name or r.text(r.ptr(klass+0x18)):
                raise WorkshopUnavailable('此构建缺少 '+name)
            self.classes[name]=klass;return klass

    def managed_type(self,name):
        if name not in self.types:
            r=self.runtime;kind=r.api('il2cpp_class_get_type',self.klass(name))
            value=r.api('il2cpp_type_get_object',kind)
            if not value:raise WorkshopUnavailable('无法确认 '+name+' 类型')
            handle=r.api('il2cpp_gchandle_new',value,1)
            if not handle:
                raise WorkshopUnavailable('无法保持游戏类型引用')
            # Retired gates may still finish a call; roots live until process exit.
            self.type_roots[name]=handle;self.types[name]=value
        return self.types[name]

    def declared_methods(self,klass):
        """Read only this class's table, initializing lazy metadata once if needed.

        The game's own il2cpp_class_get_methods uses +0x98 and a UInt16 count
        at +0x120. Scanning a fixed 1024 entries crossed the allocation boundary
        and counted the same MethodInfo again in unrelated tables.
        """
        self.valid()
        if klass in self.method_tables:return self.method_tables[klass]
        r=self.runtime;raw=self.game.read_mem(klass+0x120,2)
        if raw is None or len(raw)!=2:raise WorkshopUnavailable('方法数量尚未读取')
        count=struct.unpack('<H',raw)[0]
        if count>2048:raise WorkshopUnavailable('方法表结构尚未验证')
        table=r.ptr(klass+0x98)
        if count and not table:
            self._initialize_methods(klass)
            table=r.ptr(klass+0x98)
        if not count:rows=()
        else:
            raw=self.game.read_mem(table,count*8) if table else None
            if raw is None or len(raw)!=count*8:raise WorkshopUnavailable('方法列表尚未读取')
            rows=tuple(dict.fromkeys(struct.unpack('<'+'Q'*count,raw)))
            if not all(row and r.ptr(row+0x20)==klass for row in rows):
                raise WorkshopUnavailable('方法列表归属未验证')
        self.method_tables[klass]=rows
        return rows

    def _initialize_methods(self,klass):
        r=self.runtime
        with RemoteScratch(self.game, 8, '无法准备方法查询', kernel=self.kernel, handle=self.handle, error=WorkshopUnavailable) as buf:
            self.write(buf,qwords(0));r.check_scene();value=C.c_uint64()
            address=r.exports().get('il2cpp_class_get_methods')
            if address is None:raise WorkshopUnavailable('此构建缺少方法查询接口')
            status=tracked_call(self.game.core.Core_CallMainThreadMethod4, address,klass,buf,0,0,C.byref(value))
            if status!=1:raise WorkshopUnavailable('方法查询未完成，请稍后重试')

    def type_identity(self,kind):
        if kind in self.parameter_types:return self.parameter_types[kind]
        raw=self.game.read_mem(kind+8,4) if kind else None
        if raw is None or len(raw)!=4:raise WorkshopUnavailable('方法参数类型尚未读取')
        bits=struct.unpack('<I',raw)[0];code=(bits>>16)&0xff
        if bits&0x40000000:result=('byref',code)
        elif code==0x02:result='System.Boolean'
        elif code==0x12:
            klass=self.runtime.api('il2cpp_class_from_type',kind)
            if not klass:raise WorkshopUnavailable('方法参数类型尚未验证')
            ns=self.runtime.text(self.runtime.ptr(klass+0x18));name=self.runtime.text(self.runtime.ptr(klass+0x10))
            result=(ns+'.' if ns else '')+name
        else:result=('code',code)
        self.parameter_types[kind]=result
        return result

    def method_info(self,klass,name,count,*,parameters=None,owner=None,returns=None):
        key=(klass,name,count,parameters,owner,returns)
        if key in self.methods:return self.methods[key]
        r=self.runtime
        for _ in range(10):
            if not klass:break
            identity=(r.text(r.ptr(klass+0x18)),r.text(r.ptr(klass+0x10)))
            matches=[]
            if owner is None or identity==owner:
                for info in self.declared_methods(klass):
                    if self.game.read_byte(info+0x52)!=count or r.text(r.ptr(info+0x18))!=name:continue
                    if parameters is not None:
                        flags=self.game.read_mem(info+0x53,1)
                        if flags is None or flags[0]&1:continue
                        table=r.ptr(info+0x30)
                        if tuple(self.type_identity(r.ptr(table+i*8)) for i in range(count))!=parameters:continue
                    if returns is not None and self.type_identity(r.ptr(info+0x28))!=returns:continue
                    matches.append(info)
            if matches:
                if len(matches)!=1:raise WorkshopUnavailable(name+' 存在多个入口，本项未执行')
                self.methods[key]=matches[0];return matches[0]
            klass=r.ptr(klass+0x58)
        raise WorkshopUnavailable('此构建缺少 '+name+' 入口')

    def method(self,klass,name,count,**signature):return self.runtime.ptr(self.method_info(klass,name,count,**signature))

    def class_fields(self,klass):
        if klass in self.shapes:return self.shapes[klass]
        original=klass;result={};r=self.runtime
        for _ in range(10):
            if not klass:break
            table=r.ptr(klass+0x80)
            for i in range(256):
                field=table+i*32
                if not table or r.ptr(field+0x10)!=klass:break
                raw=self.game.read_mem(field+0x18,4)
                if raw is None or len(raw)!=4:raise WorkshopUnavailable('字段布局未读取')
                at=struct.unpack('<i',raw)[0]
                if 0x10<=at<0x2000:result[r.text(r.ptr(field))]=at
            klass=r.ptr(klass+0x58)
        self.shapes[original]=result;return result

    def contract(self,key):
        row=contracts_for(self.game)[key];info=self.method_info(self.klass(row['klass']),row['method'],row['params'])
        target=self.runtime.ptr(info)
        if row.get('body_rva') is not None:
            # Factory metadata is resolved dynamically; both bodies must match.
            entry=self.game.read_mem(target,row['entry_size'])
            if not matches_contract(self.game, entry, row['entry_sha256']):
                raise WorkshopUnavailable('本项协程入口尚未验证')
            target=known_function(self.game, self.game.module_base, row['body_rva'])
        raw=self.game.read_mem(target,row['size'])
        if key != 'camp' and not matches_contract(self.game, raw, row['sha256']):
            raise WorkshopUnavailable('本项入口尚未验证或已被其他模组修改：'+row['klass']+'.'+row['method'])
        if row.get('callee'):
            klass,name=row['callee'];callee=self.method(self.klass(klass),name,row['callee_params'])
            if key == 'camp':
                self.camp_guard_digest = camp_contract_digest(self.game, target, raw, callee)
                if not self.camp_guard_digest:
                    raise WorkshopUnavailable('营地入口尚未验证或已被其他模组修改')
            if row.get('callee_size'):
                body=self.game.read_mem(callee,row['callee_size'])
                if not matches_contract(self.game, body, row['callee_sha256']):
                    raise WorkshopUnavailable('本项余额查询入口尚未验证')
            at=target+row['site'];call=raw[row['site']:row['site']+5]
            if len(call)!=5 or call[0]!=0xE8 or at+5+struct.unpack_from('<i',call,1)[0]!=callee:
                raise WorkshopUnavailable('本项调用关系尚未验证')
            return at,call,callee
        return target,raw,info

    def allocation(self,target):
        configure_memory_api(self.kernel)
        self.valid();aligned=target&~0xFFFF
        for distance in range(1,32):
            for sign in (1,-1):
                address=aligned+sign*distance*0x4000000
                if address<0x10000:continue
                value=self.kernel.VirtualAllocEx(self.handle,address,0x3000,0x3000,4)
                if value:
                    if -(1<<31)<=value-target-5<(1<<31):return value
                    self.kernel.VirtualFreeEx(self.handle,value,0,0x8000)
        raise WorkshopUnavailable('本项跳转空间无法分配')

class OwnedPatch:
    """Only touches its original bytes; retired gates live until process exit."""
    def __init__(self,bindings,address,original,patch,context=0,operand_only=False,guard=None):
        self.bindings=bindings;self.address=address;self.original=original;self.patch=patch;self.context=context
        self.enabled=False
        self.operand_only=operand_only;self.guard=guard

    def validate(self):
        if not self.guard:return True
        address,size,digest,offset=self.guard;raw=self.bindings.game.read_mem(address,size)
        if raw is None or len(raw)!=size:return None
        if raw[offset:offset+len(self.patch)]==self.patch:
            raw=raw[:offset]+self.original+raw[offset+len(self.patch):]
        return matches_contract(self.bindings.game, raw, digest)

    def _write(self,value):
        b=self.bindings
        if self.operand_only:
            if b.game.read_mem(self.address,1)!=b'\xE8':raise WorkshopUnavailable('本项CALL已被其他程序更改')
            b.write(self.address+1,value[1:],True)
            if b.game.read_mem(self.address,len(value))!=value:raise WorkshopUnavailable('本项CALL恢复未确认')
        else:b.write(self.address,value,True)

    def enable(self):
        b=self.bindings;actual=b.game.read_mem(self.address,len(self.original))
        if actual not in (self.original,self.patch):raise WorkshopUnavailable('本项位置已被其他程序更改')
        if not self.validate():raise WorkshopUnavailable('本项函数已被外部更改')
        # A partially-written call always sees a disabled gate until readback succeeds.
        if self.context:b.write(self.context,qwords(0))
        if actual!=self.patch:self._write(self.patch)
        if self.context:b.write(self.context,qwords(1))
        self.enabled=True

    def disable(self):
        b=self.bindings
        if self.context:b.write(self.context,qwords(0))
        actual=b.game.read_mem(self.address,len(self.original))
        if actual==self.patch:self._write(self.original)
        elif actual!=self.original:
            self.enabled=False
            raise WorkshopUnavailable('检测到外部更改，已停止本项作用并保留对方代码')
        self.enabled=False

    def observed(self):
        g=self.bindings.game
        if not self.enabled:return False
        actual=g.read_mem(self.address,len(self.patch))
        if actual is None:return None
        if actual!=self.patch:return False
        valid=self.validate()
        if valid is not True:return valid
        if self.context:
            active=g.read_mem(self.context,8)
            if active is None:return None
            return active==qwords(1)
        return True

def adopt_gate(bindings,key,template,markers,context):
    """Reclaim only our exact, process-resident camp gate after app restart.

    No saved addresses are trusted. Resolve the game's current method, check
    the entire original body with the CALL normalized, and match every byte
    of our gate and its typed context. Foreign patches remain untouched.
    """
    if key!='camp':raise WorkshopUnavailable('仅营地保护允许接续')
    bindings.valid();row=contracts_for(bindings.game)[key];r=bindings.runtime;game=bindings.game
    info=bindings.method_info(bindings.klass(row['klass']),row['method'],row['params'])
    target=r.ptr(info);raw=game.read_mem(target,row['size']);site=row['site']
    if raw is None or len(raw)!=row['size']:raise WorkshopUnavailable('营地入口尚未读取')
    callee=bindings.method(bindings.klass(row['callee'][0]),row['callee'][1],row['callee_params'])
    at=target+site;original=b'\xE8'+struct.pack('<i',callee-at-5)
    digest = camp_contract_digest(game, target, raw[:site]+original+raw[site+5:], callee)
    if not digest:
        raise WorkshopUnavailable('营地入口已被其他程序修改，未接续')
    actual=raw[site:site+5]
    if actual==original:return None
    if len(actual)!=5 or actual[0]!=0xE8:raise WorkshopUnavailable('营地入口未验证')
    allocation=at+5+struct.unpack_from('<i',actual,1)[0];ctx=allocation+0x1000
    if allocation<0x10000 or allocation&0xffff:raise WorkshopUnavailable('营地保护入口来源未验证')
    expected=template
    for marker,value in zip(markers,(ctx,callee)):
        needle=qwords(marker)
        if expected.count(needle)!=1:raise WorkshopUnavailable('营地保护模板未验证')
        expected=expected.replace(needle,qwords(value))
    live=game.read_mem(ctx,len(context))
    if (game.read_mem(allocation,len(expected))!=expected or live is None
        or live[:8] not in (qwords(0),qwords(1)) or live[8:]!=context[8:]):
        raise WorkshopUnavailable('营地保护代码或归属未验证，未接续')
    patch=OwnedPatch(bindings,at,original,actual,ctx,True,(target,row['size'],digest,site))
    patch.region=allocation;patch.enabled=live[:8]==qwords(1)
    return patch


def create_gate(bindings,key,template,markers,context):
    at,original,tail=bindings.contract(key);allocation=bindings.allocation(at)
    ctx=allocation+0x1000;code=template
    for marker,value in zip(markers,(ctx,tail)):
        needle=qwords(marker)
        if code.count(needle)!=1:raise WorkshopUnavailable('新功能门模板校验失败')
        code=code.replace(needle,qwords(value))
    bindings.write(allocation,code,True);bindings.write(ctx,context)
    old=C.c_ulong()
    if not bindings.kernel.VirtualProtectEx(bindings.handle,allocation,0x1000,0x20,C.byref(old)):
        raise WorkshopUnavailable('无法设置新功能代码权限')
    # Keep the CALL opcode and alter only its rel32 operand, never a prologue.
    desired=b'\xE8'+struct.pack('<i',allocation-at-5)
    contract=contracts_for(bindings.game)[key]
    digest = bindings.camp_guard_digest if key == 'camp' else contract['sha256']
    guard=(at-contract['site'],contract['size'],digest,contract['site'])
    result=OwnedPatch(bindings,at,original,desired,ctx,True,guard)
    result.region=allocation;return result
