"""Small event-only HUD state. No Tk, game reads, threads or timers."""
import time


def display_preferences(value):
    value=value if isinstance(value,dict) else {}
    mode=value.get('battle_mode')
    duration=value.get('battle_duration',45)
    if isinstance(duration,bool) or not isinstance(duration,int) or not 15<=duration<=120:duration=45
    return dict(battle_mode=mode if mode in ('button','panel') else 'button',battle_duration=duration)


class BattlePresentation:
    def __init__(self):
        self.clear()
        self.serial=0

    def clear(self):
        self.row=None;self.scope=None;self.until=0.;self.expanded=False;self.token=None;self.pages={};self.pinned=False

    def accept(self,event,scope,options,now=None):
        if not event or not event.get('eligible') or not isinstance(event.get('row'),dict):return False
        self.serial+=1;self.scope=scope;self.row=dict(event['row'])
        self.expanded=options['battle_mode']=='panel'
        self.pinned=not self.expanded
        self.until=(time.monotonic() if now is None else now)+options['battle_duration']
        self.token=(self.serial,event.get('serial'))
        self.pages={}
        return True

    def value(self,scope,enabled,now=None):
        now=time.monotonic() if now is None else now
        if not enabled or self.scope!=scope or (not self.pinned and now>=self.until):
            self.clear();return None
        if self.row is None:return None
        return dict(row=self.row,expanded=self.expanded,token=self.token,scope=self.scope,pages=dict(self.pages))

    def toggle(self,token,scope,now=None):
        if not self.value(scope,True,now) or token!=self.token:return False
        self.expanded=not self.expanded
        self.pinned=True
        return True

    def page(self,section,delta,limit,token,scope,now=None):
        if not self.value(scope,True,now) or token!=self.token or not self.expanded:return False
        if section not in ('outcome','people','supplies','defence'):return False
        if type(delta) is not int or delta not in (-1,1) or type(limit) is not int or not 1<limit<=512:return False
        self.pages[section]=(self.pages.get(section,0)+delta)%limit
        self.pinned=True
        return True
