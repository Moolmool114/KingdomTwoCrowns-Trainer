"""Cached native upgrade eligibility, queried on the existing serialized worker."""
import math
import struct
import time

BUILDINGS={'Wall','Tower','Castle','Farmhouse','Lighthouse','Wharf','Boat','PayableBoat',
           'Baker','Ballista','FireTower','BeggarCamp','CitizenHousePayable'}


def prefab_description(game,runtime,prefab,details=False):
    from advisor_reader import number,prefab_caption
    native=game.read_ptr(prefab+0x10)
    if not native:return None
    array=game.read_ptr(native+0x20);count=game.read_int(native+0x30)
    raw=game.read_mem(array,count*16) if array and 0<count<=64 else None
    if raw is None or len(raw)!=count*16:return None
    for _,component in struct.iter_unpack('<I4xQ',raw):
        obj=game.read_ptr(game.read_ptr(component+0x18)) if component else 0
        if not obj or game.read_ptr(obj+0x10)!=component:continue
        kind=runtime.class_name(obj)
        if kind == 'WorkableBuilding':
            label = prefab_caption(game, runtime, prefab)
            if label == '挡风墙':
                return (label, kind) if details else label
        if kind not in BUILDINGS:continue
        level=number(game,runtime,obj,'level')
        if type(level) is int and 0<=level<=100:
            label='Lv.'+str(level+1 if kind=='Castle' else level)
        else:label=prefab_caption(game,runtime,prefab)
        return (label,kind) if details else label
    label=prefab_caption(game,runtime,prefab)
    return (label,None) if details else label


def building_upgrade(game,runtime,obj,identity,prefab,position,now):
    # Actual building components or ordinary PayableUpgrade foundations qualify.
    # A shop/unlock with an unrelated future prefab is not a building level.
    description=prefab_description(game,runtime,prefab,details=True)
    if not description:return None
    label,next_kind=description
    found=False
    for _,native in struct.iter_unpack('<I4xQ',identity[3]):
        component=game.read_ptr(game.read_ptr(native+0x18)) if native else 0
        if component and game.read_ptr(component+0x10)==native and runtime.class_name(component) in BUILDINGS:
            found=True;break
    if not found and not (runtime.class_name(obj)=='PayableUpgrade' and next_kind is not None):return None
    from advisor_reader import number
    if not label:return None
    return dict(uid=obj,native=game.read_ptr(obj+0x10),prefab=prefab,prefab_native=game.read_ptr(prefab+0x10),
        x=position[0],y=position[1],label=label,price=number(game,runtime,obj,'price'),
        currency=number(game,runtime,obj,'_currency'),
        requires_region=number(game,runtime,obj,'onlyInBuildableRegion','<B') == 1,_observed=now)


def upgrade_identity(row):
    return row['native'],row['prefab'],row['prefab_native']


class UpgradeEligibility:
    def __init__(self):
        self.scope=None;self.cache={};self.calls=0;self.max_ms=0.;self.query_due=0.

    def clear(self):self.scope=None;self.cache={};self.query_due=0.

    def read(self,game,runtime,status,players,now,enabled=True):
        if not enabled:self.clear();return ()
        scope=(game.pid,getattr(game,'_process_generation',0),getattr(game,'_scene_generation',0))
        if self.scope!=scope:self.clear();self.scope=scope
        from advisor_reader import number,locked_query
        candidates=[];keys=set()
        views={view['player']:view for view in status.get('views',())}
        selected={index:game.read_ptr(player+0x278) for index,player,_ in players}
        for row in status.get('_upgrade_candidates',())[:64]:
            obj=row['uid']
            if now-row.get('_observed',0)>4 or game.read_ptr(obj+0x10)!=row['native']:continue
            if game.read_ptr(row['prefab']+0x10)!=row['prefab_native']:continue
            for index,player,scene in players:
                view=views.get(index)
                # Match the reader's near-screen sample range. A candidate
                # already checked just outside can be revealed by the camera.
                if not view or not view['cam_min_x']-2<=row['x']<=view['cam_max_x']+2:continue
                key=(index,obj,row['native'],row['prefab_native']);keys.add(key)
                old=self.cache.get(key)
                focus=view.get('player_x')
                if not isinstance(focus,(int,float)) or not math.isfinite(focus):focus=view.get('cam_x',0.)
                distance=abs(row['x']-focus)
                candidates.append((key,row,player,distance,old))
        self.cache={k:v for k,v in self.cache.items() if k in keys}
        # One native IsLocked call per existing one-second worker pass. It
        # covers region physics, DLC and passenger conditions without cloning
        # those game rules in a frame loop.
        pending=[c for c in candidates if c[1]['uid']!=selected[c[0][0]]
                 and (not c[4] or now-c[4]['observed']>=2.)]
        if pending and now>=self.query_due:
            self.query_due=now+1.
            key,row,player,_,old=min(pending,key=lambda c:((c[4] or {}).get('observed',-1e9),c[3]))
            started=time.perf_counter()
            try:
                locked,reason=locked_query(game,runtime,row['uid'],player)
                self.cache[key]=dict(locked=locked,reason=reason,observed=now)
                self.calls+=1
            except (RuntimeError,ValueError,KeyError,TypeError,AttributeError,struct.error):
                self.cache[key]=dict(locked=None,reason=None,observed=now)
            self.max_ms=max(self.max_ms,(time.perf_counter()-started)*1000)
        result=[]
        for key,row,player,distance,_ in candidates:
            fact=self.cache.get(key)
            known=bool(fact and fact['locked'] is not None and now-fact['observed']<=15.)
            wallet=game.read_ptr(player+0xF0);currency=row['currency'];price=row['price']
            available=game.wallet_currency(wallet,currency) if currency in (0,1) and wallet else None
            bank=getattr(game,'_treasury_link',None)
            if (currency==0 and available is not None and getattr(game,'_context_treasury_enabled',False)
                and bank and bank.scene==game.scene_identity() and bank.bank
                and game.read_ptr(bank.bank+0x10)==bank.bank_native):
                stored=number(game,runtime,bank.bank,'_stashedCoins')
                if type(stored) is int and stored>=0:available+=stored
            static=game.read_ptr(game.read_ptr(wallet)+0xB8) if wallet else 0
            offset=runtime.fields(wallet).get('<InfiniteMoney>k__BackingField') if wallet else None
            free=bool(static and isinstance(offset,int) and 0<=offset<256 and game.read_mem(static+offset,1)==b'\1')
            money_missing=not free and type(price) is int and type(available) is int and available<price
            reason=fact['reason'] if known else None
            if reason==4:continue
            # Selection suppresses a new IsLocked call. Here a live slot owned
            # by this player/payable supplies region evidence for a fresh card.
            active_slots=False
            if not known and row.get('requires_region') and selected[key[0]]==row['uid']:
                from payment_hud import has_active_slots
                active_slots=has_active_slots(game,runtime,row['uid'],key[0],price,currency)
            state=('money' if active_slots and money_missing else 'pending' if not known else
                   'money' if money_missing and (not fact['locked'] or reason==2) else
                   'tech' if reason in (6,7) else 'hermit' if reason in range(5,15) else
                   'time' if reason==1 else 'region' if reason==3 else 'locked' if fact['locked'] else 'ready')
            # The game checks region before currency or technology, but can
            # return early for a blocked transaction or a cooldown.
            cleared = reason != 3 and (not row.get('requires_region') or active_slots or (known and reason not in (0,1)))
            result.append({k:row[k] for k in ('uid','x','y','label','price','currency')}|
                dict(player=key[0],state=state,reason=reason,_cleared=cleared,_observed=now,
                     _upgrade_identity=upgrade_identity(row),
                     _checked=fact['observed'] if fact else None,
                     _building=row.get('_building'),_title=row.get('_title'))|
                ({'_ridge_x':row['_ridge_x']} if '_ridge_x' in row else {}))
        return tuple(result)


def glyph(canvas,x,y,state,unit=1.,tags=()):
    """Two rising pixel chevrons form the shared upgrade vocabulary."""
    color={'ready':'#E8C96E','hermit':'#D8B1E8','money':'#F07366','tech':'#90B9D7',
           'time':'#C1AE83','region':'#B4AF9D','locked':'#A6A8B1','pending':'#9B9D9F'}.get(state,'#D8B1E8')
    for shift in (0,5):
        canvas.create_line(x-5*unit,y+(3-shift)*unit,x,y+(-2-shift)*unit,x+5*unit,y+(3-shift)*unit,
            fill=color,width=max(1,2*unit),capstyle='projecting',tags=tags)
    return color


def currency_glyph(canvas,x,y,currency=0,color='#E4BF6C',radius=5,empty=False):
    if currency==1:
        canvas.create_polygon(x,y-radius-1,x+radius,y,x,y+radius+1,x-radius,y,
            fill='#24212A' if empty else '#604A3C',outline=color,width=1)
        canvas.create_line(x,y-radius+1,x,y+radius-1,fill=color,width=1)
    else:
        # Pixel coins use the existing retained polygon pool. Canvas ovals are
        # not pooled by this renderer and would accumulate on every frame.
        corner=max(1,radius*.5)
        canvas.create_polygon(x-radius+corner,y-radius,x+radius-corner,y-radius,
            x+radius,y-radius+corner,x+radius,y+radius-corner,
            x+radius-corner,y+radius,x-radius+corner,y+radius,
            x-radius,y+radius-corner,x-radius,y-radius+corner,outline=color,
            fill='#24212A' if empty else '#604A2D',width=1)
        canvas.create_line(x-1,y-radius+2,x-1,y+radius-2,fill=color,width=1)


def upgrade_text(row):
    from ui_language import tr
    from advisor_model import LOCKS

    state = row['state']
    if state in ('money', 'ready', 'pending'):
        price = row.get('price')
        return tr(row['label']), str(price) if type(price) is int and row.get('currency') in (0,1) else '', True
    reason = row.get('reason')
    detail = LOCKS[reason] if isinstance(reason, int) and 0 <= reason < len(LOCKS) else '条件未满足'
    return tr(row['label']), tr(detail), False


def draw_upgrade(canvas,row,x,y,font,scale):
    from hud_layout import world_transform

    canvas._hud_card_transform=world_transform(x,y,scale)
    state=row['state'];label,detail,is_price=upgrade_text(row);label_font=(font,-16)
    width=text_width(canvas,label,label_font,scale)
    row_width=22+width+(18 if state=='money' else 0)
    left=x-row_width/2
    color=glyph(canvas,left+7,y-7,state,1.25)
    canvas.create_text(left+22,y-9,text=label,anchor='w',font=label_font,fill=color,tags='building_upgrade')
    if state=='money':
        cross=left+22+width+9
        canvas.create_line(cross-5,y-14,cross+5,y-4,fill='#EF665E',width=2)
        canvas.create_line(cross+5,y-14,cross-5,y-4,fill='#EF665E',width=2)
    if not detail:
        return
    if is_price:
        tint = {'money':'#F07366','pending':'#9B9D9F'}.get(state,'#D0BD8B')
        currency_price(canvas,row,x,y+12,font,scale,tint)
    else:
        canvas.create_text(x,y+12,text=detail,font=(font,-14),fill=color,tags='building_upgrade')


def text_width(canvas,text,font,scale):
    from collections import OrderedDict
    from cwmodel import font as tkfont
    from hud_layout import pixel_font
    measured=pixel_font(font,scale)
    cache=getattr(canvas,'_upgrade_text_widths',None)
    if cache is None:cache=canvas._upgrade_text_widths=OrderedDict()
    key=(tuple(measured),text,scale)
    if key not in cache:
        cache[key]=tkfont.Font(root=canvas,font=measured).measure(text)/scale
        if len(cache)>96:cache.popitem(last=False)
    cache.move_to_end(key)
    return cache[key]


def currency_price(canvas,row,x,y,font,scale,color):
    text=str(row['price']);width=text_width(canvas,text,(font,-14),scale)
    left=x-(17+width)/2
    currency_glyph(canvas,left+5,y,row['currency'],color=color,radius=5)
    canvas.create_text(left+17,y,text=text,anchor='w',font=(font,-14),fill=color,tags='building_upgrade')
