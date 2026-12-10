"""Read Pikeman's weapon counter without invoking game methods or changing HP."""
import struct
import time
from entity_hud import attached_components
from game_compatibility import binding, verify_hud_read

class PikeUses:
    def __init__(self,game):
        self.game=game;self.layouts={};self.links={};self.retry={}

    def layout(self,r,obj,klass):
        if klass in self.layouts:return self.layouts[klass]
        now=time.monotonic()
        if now<self.retry.get(klass,0):return None
        self.retry[klass]=now+5.
        try:
            offset=r.fields(obj).get('<RemainingPikeUses>k__BackingField')
            if offset is None or not 0x20<=offset<=0x1000:return None
            g=self.game
            if binding(g).hud.attach_layout is not None:
                # The reviewed OnEnable selects 30 and calls the initializer
                # which stores that value in the same field the getter reads.
                if offset == 0x168 and all(verify_hud_read(g, name)
                                           for name in ('pike_get', 'pike_init', 'pike_init_store')):
                    result = offset, 30
                    self.layouts[klass] = result
                    return result
                return None
            getter=g.read_mem(g.module_base+r.method(obj,'get_RemainingPikeUses',0),7)
            if getter!=b'\x8b\x81'+struct.pack('<I',offset)+b'\xc3':return None
            # The native OnEnable initializes this very field. Never assume HP
            # or the default from another game build is a weapon-use limit.
            body=g.read_mem(g.module_base+r.method(obj,'OnEnable',0),1456)
            pattern=b'\xc7\x87'+struct.pack('<I',offset)
            if body is None or body.count(pattern)!=1:return None
            index=body.index(pattern)+len(pattern)
            maximum=struct.unpack_from('<I',body,index)[0]
            if not 0<maximum<=10000:return None
            result=(offset,maximum);self.layouts[klass]=result;return result
        except (AttributeError,KeyError,RuntimeError,ValueError,struct.error):return None

    def enrich(self,r,rows,roles):
        targets=[row for row in rows if row.get('role')=='pikeman']
        if not targets:return
        registered={go:obj for obj,role,go,_ in roles if role=='pikeman'}
        g=self.game
        for row in targets:
            row.update(metric='weapon_uses',weapon_uses_known=False,health_known=False,
                       uses_hit_points=True,hp=0,max_hp=1)
            try:
                go=row['_go'];link=self.links.get(go);obj=registered.get(go,0)
                if link:
                    old,klass,native=link;header=g.read_mem(old,24)
                    if (header and len(header)==24 and struct.unpack_from('<Q',header)[0]==klass
                        and struct.unpack_from('<Q',header,16)[0]==native and (not obj or obj==old)):
                        obj=old
                    else:self.links.pop(go,None);link=None
                if link is None:
                    if not obj or r.class_name(obj)!='Pikeman':
                        obj=attached_components(g,r,row['uid']).get('Pikeman',0)
                    if not obj or r.class_name(obj)!='Pikeman':continue
                    klass=g.read_ptr(obj);native=g.read_ptr(obj+0x10)
                    if not klass or not native:continue
                    self.links[go]=(obj,klass,native)
                layout=self.layout(r,obj,self.links[go][1])
                if not layout:continue
                offset,maximum=layout;raw=g.read_mem(obj+offset,4)
                if raw is None or len(raw)!=4:continue
                current=struct.unpack('<i',raw)[0]
                if not 0<=current<=10000:continue
                row.update(weapon_uses_known=True,health_known=True,hp=current,max_hp=max(maximum,current))
            except (AttributeError,KeyError,RuntimeError,ValueError,struct.error):continue
        if len(self.links)>256:self.links={go:self.links[go] for go in registered if go in self.links}
