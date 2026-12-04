"""Read the native menu depth, at most 20 Hz. Never pause/unpause the game."""
import struct
import time

MENU_TYPE_SLOT=0x40003B8
CANVAS_ALPHA_GETTER_SLOT=0x428C570
CANVAS_ALPHA_GETTER=bytes.fromhex('f30f104130c3')


def menu_canvas(game, runtime, menu, fields):
    profile=(getattr(game,'fingerprint_report',None) or {}).get('compatibility',{})
    offset=fields.get('_canvasGroup')
    if offset is None or not profile.get('verified') or profile.get('rule_set')!='game247':
        return None
    getter=game.read_ptr(game.module_base+CANVAS_ALPHA_GETTER_SLOT)
    if not getter or game.read_mem(getter,len(CANVAS_ALPHA_GETTER))!=CANVAS_ALPHA_GETTER:
        return None
    address=menu+offset
    group=game.read_ptr(address)
    if not group or runtime.class_name(group)!='CanvasGroup':
        return None
    native=game.read_ptr(group+0x10)
    return (address,group,native) if native else None

class MenuVisibility:
    def __init__(self):
        self.process=None;self.scope=None;self.layout=None;self.due=0.;self.visible=False
        self.canvas_due=0.

    def read(self,game,enabled=True,now=None):
        if not enabled:
            self.visible=False;self.due=0.
            return False
        if not getattr(game,'h_process',None) or not getattr(game,'module_base',None):
            self.layout=None;self.visible=False
            return False
        now=time.monotonic() if now is None else now
        process=(game.pid,game.module_base,getattr(game,'_process_generation',0))
        if process!=self.process:
            self.process=process;self.layout=None;self.due=0.;self.visible=False
            self.canvas_due=0.
        if now<self.due:return self.visible
        self.due=now+.05
        try:
            g=game
            if self.layout is None:
                r=g._get_workshop_runtime();klass=g.read_ptr(g.module_base+MENU_TYPE_SLOT)
                if r.text(g.read_ptr(klass+0x10))!='Menu':return False
                parent=g.read_ptr(klass+0x58);static=g.read_ptr(parent+0xB8);menu=g.read_ptr(static)
                if not menu or r.class_name(menu)!='Menu':return False
                fields=r.fields(menu);native=g.read_ptr(menu+0x10);offset=fields.get('targetDepth')
                if not native or offset is None:return False
                depth=g.read_ptr(menu+offset);value=r.fields(depth).get('_value') if depth else None
                if value is None:return False
                self.layout=(menu,native,offset,depth,value,menu_canvas(g,r,menu,fields))
            menu,native,offset,depth,value,canvas=self.layout
            if g.read_ptr(menu+0x10)!=native or g.read_ptr(menu+offset)!=depth:
                self.layout=None;self.visible=False;self.due=0.;return False
            number=g.read_int(depth+value)
            self.visible=0<number<128
            if self.visible and canvas is None and now>=self.canvas_due:
                self.canvas_due=now+1.
                r=g._get_workshop_runtime()
                canvas=menu_canvas(g,r,menu,r.fields(menu))
                if canvas:
                    self.layout=(menu,native,offset,depth,value,canvas)
            if self.visible and canvas:
                address,group,panel=canvas
                if g.read_ptr(address)!=group or g.read_ptr(group+0x10)!=panel:
                    self.layout=None
                else:
                    opacity=g.read_mem(panel+0x30,4)
                    # P2 character selection can leave targetDepth at 1
                    # after the parent menu has faded completely away.
                    if opacity and len(opacity)==4 and struct.unpack('<f',opacity)[0]==0.:
                        self.visible=False
        except Exception:
            self.layout=None;self.visible=False
        return self.visible
