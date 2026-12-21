"""Opt-in Worker decision patch; no actor scans, refill, invulnerability or tick.

Only the opcode that checks Worker's fear result is owned. The game's
fear query and attack targeting remain intact, as do its higher-priority states
and its idle/night shelter decision. Every method below belongs to Worker or a
verified, directly nested Worker behaviour implementation in game 2.4.7.
"""
from game_compatibility import binding, invoke_game, known_function, matches_contract
import struct

from rule_runtime import OwnedPatch, RuleBindings, qwords
from workshop_runtime import WorkshopUnavailable

LABEL='工匠不怕怪物'
DECISION=(0x8B92C0,576,'d2951336fe9bf16b6f4241ab4c072236b9a24bc1bff0c7f1c508d142b6d62f61')
FEAR=(0x8C4E40,1104,'0df2104fb887d028bc439f5112b4714d6801bc6f9e980475ae76ce6beac03a72')
FACTORY=(0x8C1430,96,'3965e79f503fb588bbb63aa0c7a94ded8eea8829652cb40b3949dbc8b9e76699')
ROUTINE=(0x8B5B50,11984,'fd0fddb61d98da5b77ccbb58de8f8091f730b7bc7002127fa6b44968f70ec923')
CALL_OFFSET=0xA3
BRANCH_OFFSET=0xAA
PATCH_OFFSET=CALL_OFFSET+5
FLEE_OFFSET=BRANCH_OFFSET+6+0x120
ORIGINAL=b'\x84'  # TEST AL, AL
PATCH=b'\x38'     # CMP AL, AL, so the verified JNE always falls through.
BRANCH=bytes.fromhex('0F 85 20 01 00 00')

# Steam 2.5.1 (Build 27203942) Worker.<>c__DisplayClass116_0.<Behaviour>b__0
DECISION_251=(0x8B92C0,961,'1ed12b911f8454b5fe3004ba8320f21a6a7f5560bab20b1161f4f0476f230c2e')
FEAR_251=(0x8C4E40,2601,'f9750bd75069258bb93ae3c59682218d8024e1592023bbcb9883d357258922cd')
FACTORY_251=(0x8C1430,144,'be1a51e04fd7352313cfe24535bef0e112dd0a9d1895d5cd249402f0b108bd10')
ROUTINE_251=(0x8B5B50,33524,'5206c0b7f8f38f93222430cb8a0d310e22a14488b5731ab9e59717461956cac3')
CALL_OFFSET_251=0x19C
PATCH_OFFSET_251=0x1AA
BRANCH_OFFSET_251=0x1AC
FLEE_OFFSET_251=0x1B2
ORIGINAL_251=b'\x85'  # TEST EAX, EAX
PATCH_251=b'\x39'     # CMP EAX, EAX, so the verified JNE always falls through.
BRANCH_251=bytes.fromhex('75 04 EB 0C')


def _is_251(game):
    return binding(game).native_layout == 3


def verified_body(bindings,info,contract):
    rva,size,digest=contract
    at=bindings.runtime.ptr(info)
    raw=bindings.game.read_mem(at,size)
    if (at!=known_function(bindings.game, bindings.game.module_base, rva) or
            not matches_contract(bindings.game, raw, digest)):
        raise WorkshopUnavailable('工匠避敌入口尚未验证或已被其他模组修改')
    return at,raw


def verified_branch(body,address,fear,*,is_251=False):
    if is_251:
        call=body[CALL_OFFSET_251:CALL_OFFSET_251+5]
        branch=body[BRANCH_OFFSET_251:BRANCH_OFFSET_251+4]
        if (len(call)!=5 or call[0]!=0xE8 or
                address+CALL_OFFSET_251+5+struct.unpack_from('<i',call,1)[0]!=fear or
                body[PATCH_OFFSET_251:BRANCH_OFFSET_251]!=b'\x85\xC0' or branch!=BRANCH_251 or
                body[FLEE_OFFSET_251:FLEE_OFFSET_251+5]!=b'\xB8\x08\0\0\0'):
            raise WorkshopUnavailable('工匠逃跑状态分支尚未验证')
        return PATCH_OFFSET_251
    call=body[CALL_OFFSET:CALL_OFFSET+5]
    branch=body[BRANCH_OFFSET:BRANCH_OFFSET+6]
    if (len(call)!=5 or call[0]!=0xE8 or
            address+CALL_OFFSET+5+struct.unpack_from('<i',call,1)[0]!=fear or
            body[CALL_OFFSET+5:BRANCH_OFFSET]!=b'\x84\xC0' or branch!=BRANCH or
            body[FLEE_OFFSET:FLEE_OFFSET+5]!=b'\xB8\x08\0\0\0'):
        raise WorkshopUnavailable('工匠逃跑状态分支尚未验证')
    return PATCH_OFFSET


def worker_nested(bindings,worker,name):
    """Resolve only a unique direct child of Worker, never a global name match.

    Metadata lookup runs once per explicit enable. No managed object query or
    NPC registry is needed, and no helper remains executing after completion.
    """
    r=bindings.runtime;k=bindings.kernel
    from remote_scratch import RemoteScratch
    matches=[]
    with RemoteScratch(bindings.game,8,'工匠行为类型查询未准备好',kernel=k,handle=bindings.handle,error=WorkshopUnavailable) as buf:
        bindings.write(buf,qwords(0))
        for _ in range(32):
            nested=r.api('il2cpp_class_get_nested_types',worker,buf)
            if not nested:break
            if r.text(r.ptr(nested+0x10))!=name:continue
            if r.text(r.ptr(nested+0x18)) or r.api('il2cpp_class_get_declaring_type',nested)!=worker:
                raise WorkshopUnavailable('工匠行为类型归属未验证')
            matches.append(nested)
        else:raise WorkshopUnavailable('工匠行为类型数量超出验证范围')
        if len(matches)!=1:raise WorkshopUnavailable('工匠行为类型缺失或存在多个入口')
        nested=matches[0]
        # The first worker may not exist yet. Request metadata without creating one.
        if not r.ptr(nested+0x80):
            bindings.write(buf,qwords(0))
            field=r.api('il2cpp_class_get_fields',nested,buf)
            if not field or r.ptr(field+0x10)!=nested or not r.ptr(nested+0x80):
                raise WorkshopUnavailable('工匠行为引用布局未验证')
    return nested


class WorkerCourage:
    def __init__(self,game):
        self.game=game;self.bindings=None;self.patch=None;self.enabled=False

    def _same_process(self):
        return self.bindings is not None and self.bindings.scope==(
            self.game.pid,getattr(self.game,'_process_generation',0))

    def _prepare(self):
        from basic_actions import WORLD_AUTH_RVA
        from game_native_contracts import world_authority_matches
        g=self.game
        if not g.is_gameplay_ready():raise WorkshopUnavailable('请先进入可操控的地图')
        scene=g.scene_identity()
        if not scene:raise WorkshopUnavailable('地图正在切换')
        if not self._same_process():self.bindings=RuleBindings(g);self.patch=None
        b=self.bindings;r=b.runtime;r.refresh_scene()
        if not world_authority_matches(g):
            raise WorkshopUnavailable('工匠避敌的世界权限入口未验证')
        if not invoke_game(r, WORLD_AUTH_RVA):raise WorkshopUnavailable('工匠不怕怪物需由单人玩家或联机房主操作')
        worker=b.klass('Worker')
        fear=b.method_info(worker,'ShouldFlee',0,parameters=(),owner=('','Worker'),returns='System.Boolean')
        factory=b.method_info(worker,'Behaviour',0,parameters=(),owner=('','Worker'))
        closure=worker_nested(b,worker,'<>c__DisplayClass116_0')
        routine=worker_nested(b,worker,'<Behaviour>d__116')
        if (b.class_fields(closure).get('<>4__this')!=0x10 or
                b.class_fields(routine).get('<>4__this')!=0x20):
            raise WorkshopUnavailable('工匠行为引用布局未验证')
        callback=b.method_info(closure,'<Behaviour>b__0',0,parameters=(),
            owner=('','<>c__DisplayClass116_0'),returns=('code',8))
        move=b.method_info(routine,'MoveNext',0,parameters=(),
            owner=('','<Behaviour>d__116'),returns='System.Boolean')
        is_251=_is_251(g)
        c_decision=DECISION_251 if is_251 else DECISION
        c_fear=FEAR_251 if is_251 else FEAR
        c_factory=FACTORY_251 if is_251 else FACTORY
        c_routine=ROUTINE_251 if is_251 else ROUTINE
        c_orig=ORIGINAL_251 if is_251 else ORIGINAL
        c_patch=PATCH_251 if is_251 else PATCH
        verified_body(b,factory,c_factory);verified_body(b,move,c_routine)
        callee,_=verified_body(b,fear,c_fear)
        address,body=verified_body(b,callback,c_decision)
        offset=verified_branch(body,address,callee,is_251=is_251)
        if g.scene_identity()!=scene:raise WorkshopUnavailable('地图已变化，工匠避敌设置已取消')
        self.patch=OwnedPatch(b,address+offset,c_orig,c_patch,
            guard=(address,c_decision[1],c_decision[2],offset))
        return scene

    def set_enabled(self,enabled):
        if enabled:
            if self.enabled and not self._same_process():
                # A new process/attachment must resolve and validate its own
                # original code. Never carry an old address or adopt its bytes.
                self.enabled=False;self.bindings=None;self.patch=None
            if self.enabled:
                if self.observed() is True:return {'enabled':True,'count':0}
                if self.enabled:raise WorkshopUnavailable('工匠避敌入口已被外部更改，请先核对当前模组')
            scene=self._prepare()
            try:
                if self.game.scene_identity()!=scene:raise WorkshopUnavailable('地图已变化，工匠避敌设置已取消')
                self.patch.enable();self.enabled=True
                if self.game.scene_identity()!=scene:raise WorkshopUnavailable('地图已变化，工匠避敌设置已取消')
            except Exception:
                # A failed readback/cache flush may follow a successful byte
                # write. Keep ownership until it is confirmed off; never claim
                # a clean failure while leaving our changed branch untracked.
                if self._same_process():
                    actual=self.game.read_mem(self.patch.address,1)
                    self.enabled=actual!=self.patch.original
                    if self.enabled:
                        try:self.set_enabled(False)
                        except WorkshopUnavailable:pass
                raise
            return {'enabled':True,'count':0}
        if not self.enabled:return {'enabled':False,'count':0}
        if not self._same_process():raise WorkshopUnavailable('游戏连接已变化，工匠避敌恢复未确认')
        actual=self.game.read_mem(self.patch.address,1)
        if actual==self.patch.original:
            self.patch.enabled=False;self.enabled=False;return {'enabled':False,'count':0}
        # OwnedPatch.disable verifies the byte itself. Verify its surrounding
        # method too, so restoration never edits another mod's replacement body.
        if actual!=self.patch.patch or self.patch.validate() is not True:
            raise WorkshopUnavailable('工匠避敌入口已由其他模组修改，未覆盖对方代码')
        self.patch.disable();self.enabled=False
        return {'enabled':False,'count':0}

    def observed(self):
        if not self.enabled:return False
        if not self._same_process():return None
        actual=self.game.read_mem(self.patch.address,1)
        if actual==self.patch.original:
            self.patch.enabled=False;self.enabled=False;return False
        if actual!=self.patch.patch:return None
        return True if self.patch.validate() is True else None

    def close(self):return self.set_enabled(False)
