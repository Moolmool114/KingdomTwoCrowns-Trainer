"""Optional read-only payment/upgrade cues, with bounded scene-local caches."""
import math
import struct
import time
import logging

from advisor_reader import number,pointer,managed_string
from building_card_hud import FARM_TITLES, CARD_FIELDS, OPACITY_STEPS, card_options
from kingdom_info import collection
from map_site_catalog import native_site, resolve_site
from payment_hud import SLOT_SPRITES, draw_payment_cues, read_slots
from ui_language import tr

LOG=logging.getLogger('KingdomTrainer')
HERMITS=(('Ballista','弩炮隐士'),('Knight','军队隐士'),('Horse','马厩隐士'),
         ('Baker','面包隐士'),('Horn','号角隐士'),('Persephone','珀耳塞福涅'),('Fire','火焰隐士'))


def _farmland_positions(game,runtime,obj):
    from advisor_reader import attached_components, farm_component, job_collection

    farm = farm_component(runtime,obj,{}) or farm_component(runtime,obj,attached_components(game,runtime,obj))
    if not farm or number(game,runtime,farm,'isStable','<B')!=0:
        return ()
    lands = pointer(game,runtime,farm,'<farmlands>k__BackingField')
    points = []
    for land in job_collection(game,runtime,lands,16) or ():
        if runtime.class_name(land)=='Farmland' and game.read_ptr(land+0x10):
            x = game.get_transform_x(land)
            if isinstance(x,(int,float)) and math.isfinite(x):
                points.append(x)
    return tuple(points)


def shortage(price,paid,available,free=False):
    if free:return 0
    if not all(type(x) is int and x>=0 for x in (price,paid,available)):return None
    if not 1<=price<=100000 or paid>price:return None
    return max(0,price-paid-available)


class ContextCues:
    def __init__(self):
        self.scope=None;self.due=0.;self.registry_due=0.;self.queue=();self.cursor=0
        self.hermits={};self.last={};self.error=None
        self.upgrades={};self.farms={};self.hide=False
        self.want_upgrades=False
        self.metrics={'passes':0,'max_ms':0.,'payment_samples':0,'hermit_objects':0}

    def clear(self):
        self.scope=None;self.queue=();self.hermits={};self.last={}
        self.upgrades={};self.farms={};self.hide=False;self.want_upgrades=False
        self.due=self.registry_due=0.;self.cursor=0

    def _payments(self,g,r,scope,status,free):
        rows=[]
        if free:
            return ()
        for view in status.get('views', ()):
            index = view['player']
            if index not in (1, 2):
                continue
            player=g.read_ptr(scope[1]+(0x80 if index==1 else 0x88))
            if not player or g.read_mem(player+0x220,1)!=b'\1':continue
            # IL2CPP exposes the compiler-generated backing field, not the
            # C# property's name. Validate the actual fields before reading.
            shape=r.fields(player)
            if any(shape.get(key)!=value for key,value in {
                '<selectedPayable>k__BackingField':0x278,'_payState':0x194,
                '_floatingCurrency':0x1A0,'<wallet>k__BackingField':0xF0}.items()):continue
            state=g.read_int(player+0x194)
            if state not in (0,1,2,4,5,6):continue
            obj=g.read_ptr(player+0x278)
            native = g.read_ptr(obj + 0x10) if obj else 0
            if not native:
                continue
            fields=r.fields(obj)
            if any(fields.get(k)!=v for k,v in {'price':0x20,'_currency':0x28}.items()):continue
            price=number(g,r,obj,'price');currency=number(g,r,obj,'_currency')
            if currency not in SLOT_SPRITES or not isinstance(price,int) or not 1<=price<=100000:continue
            floating=g.read_ptr(player+0x1A0)
            paid=number(g,r,floating,'_size') if floating else 0
            if paid is None or not 0<=paid<=price:continue
            wallet=g.read_ptr(player+0xF0)
            available=g.wallet_currency(wallet,currency) if wallet else None
            offset=r.fields(wallet).get('<InfiniteMoney>k__BackingField') if wallet else None
            native_free=False
            if isinstance(offset,int) and 0<=offset<0x1000:
                static=g.read_ptr(g.read_ptr(wallet)+0xB8)
                native_free=bool(static and g.read_mem(static+offset,1)==b'\1')
            # The treasury refills in batches. Only the purse can fund this payment now.
            missing=shortage(price,paid,available,native_free)
            if not missing:continue
            slots = read_slots(g, r, obj, index, price, currency)
            vertical = None
            camera = view.get('_camera')
            world_height = view.get('_camera_world_height', 0.)
            if slots and camera and world_height > 0:
                position = g.get_transform_position(camera)
                if position and math.isfinite(position[1]):
                    vertical = (position[1], world_height)
            if g.read_ptr(player+0x278) != obj or g.read_ptr(obj+0x10) != native:
                continue
            rows.append(dict(player=index,uid=obj,price=price,paid=paid,available=available,
                             missing=missing,currency=currency,slots=slots,vertical=vertical))
        self.metrics['payment_samples']+=1
        return tuple(rows)

    def _hermit_rows(self,g,r,scope,status,now,hermit=True,upgrade=False):
        if now>=self.registry_due:
            self.registry_due=now+1.
            pm=g.read_ptr(scope[0]+0x90)
            array=pointer(g,r,pm,'AllPayables');count=number(g,r,pm,'currentPayableCount')
            if isinstance(count,int) and 0<=count<=2048 and array:
                capacity=g.read_int(array+0x18)
                raw=g.read_mem(array+0x20,count*8) if 0<=count<=capacity<=8192 else None
                if raw is not None and len(raw)==count*8:self.queue=tuple(p for p, in struct.iter_unpack('<Q',raw) if p)
            elif count==0:self.queue=()
            active=set(self.queue)
            self.hermits={p:row for p,row in self.hermits.items() if p in active and now-row['observed']<4.}
            self.upgrades={p:row for p,row in self.upgrades.items() if p in active and now-row['_observed']<4.}
            self.farms={p:row for p,row in self.farms.items() if p in active and now-row[0]<3.}
            self.cursor%=max(1,len(self.queue))
        deadline=time.perf_counter()+.0015
        for _ in range(min(32,len(self.queue))):
            obj=self.queue[self.cursor];self.cursor=(self.cursor+1)%len(self.queue)
            self.hermits.pop(obj,None);self.upgrades.pop(obj,None)
            upgrades=pointer(g,r,obj,'passengerUpgrades') if hermit else 0
            next_prefab=pointer(g,r,obj,'nextPrefab') if upgrade else 0
            if upgrades or next_prefab:
                identity=native_site(g,obj)
                position=g.get_transform_position(obj) if identity else None
                if position and any(v['cam_min_x']-2<=position[0]<=v['cam_max_x']+2 for v in status.get('views',())):
                    variants=collection(g,r,upgrades,16) if upgrades else ();names=[]
                    for variant in variants or ():
                        if not pointer(g,r,variant,'prefab'):continue
                        tag=managed_string(g,pointer(g,r,variant,'tag')).casefold()
                        name=next((label for token,label in HERMITS if token.casefold() in tag),None)
                        if name and name not in names:names.append(name)
                    if names or next_prefab:
                        caption=resolve_site('',identity[2])
                        site=dict(_building=identity,_title=caption[0] if caption else None)
                        if site['_title'] in FARM_TITLES:
                            site['_ridge_x'] = position[0]
                            old = self.farms.get(obj)
                            if site['_title'] != '农舍建设点' and (old or len(self.farms)<24) and (
                                    not old or (old[1]!=identity[0] or now-old[0]>=1.)):
                                self.farms[obj]=(now,identity[0],_farmland_positions(g,r,obj))
                        if names:
                            self.hermits[obj]=dict(uid=obj,x=position[0],y=position[1],names=tuple(names),
                                native=g.read_ptr(obj+0x10),observed=now,**site)
                        if next_prefab:
                            from upgrade_hud import building_upgrade
                            row=building_upgrade(g,r,obj,identity,next_prefab,position,now)
                            if row:self.upgrades[obj]=row|site
            self.metrics['hermit_objects']+=1
            if time.perf_counter()>=deadline:break
        return tuple({key:row[key] for key in ('uid','x','y','names','_building','_title','_ridge_x') if key in row}
            for obj,row in self.hermits.items()
            if now-row['observed']<4. and g.read_ptr(obj+0x10)==row['native'] and g.read_mem(row['_building'][0]+0x47,1)==b'\1')

    def read(self,g,status,payment=False,hermit=False,free=False,now=None,upgrade=False,hide=False):
        if not (payment or hermit or upgrade or hide) or not status:
            if self.scope is not None:self.clear()
            return {}
        now=time.monotonic() if now is None else now
        scope=(g.pid,getattr(g,'_process_generation',0),getattr(g,'_scene_generation',0))
        if self.scope!=scope:self.clear();self.scope=scope
        if hide!=self.hide:
            self.hide=hide
            self.due=0.
        if upgrade!=self.want_upgrades:
            self.want_upgrades=upgrade
            self.due=self.registry_due=0.
            self.upgrades={}
        if now<self.due:
            enabled={'payment_cues':payment,'hermit_cues':hermit,'_upgrade_candidates':upgrade,
                     'building_occlusion':hide,'ridge_farms':hermit or upgrade}
            return {k:v for k,v in self.last.items() if enabled.get(k,False)}
        self.due=now+.15;started=time.perf_counter();result={}
        try:
            scene=g.scene_identity()
            if not scene:return {}
            r=g._get_workshop_runtime();r.refresh_scene()
            if payment:result['payment_cues']=self._payments(g,r,scene,status,free)
            if hermit or upgrade:
                hints=self._hermit_rows(g,r,scene,status,now,hermit,upgrade)
                if hermit:result['hermit_cues']=hints
                if upgrade:result['_upgrade_candidates']=tuple(dict(row) for row in self.upgrades.values() if now-row['_observed']<4.)
                if self.farms:
                    result['ridge_farms']=tuple(x for when,_,points in self.farms.values() if now-when<3. for x in points)
            else:self.hermits={};self.upgrades={};self.farms={};self.queue=();self.registry_due=0.
            if hide:
                selected=[]
                for view in status.get('views',()):
                    index=view['player']
                    if index not in (1,2):continue
                    player=g.read_ptr(scene[1]+(0x80 if index==1 else 0x88))
                    obj=g.read_ptr(player+0x278) if player else 0
                    native=g.read_ptr(obj+0x10) if obj else 0
                    go=g.read_ptr(native+0x20) if native else 0
                    if native:selected.append((index,obj,go))
                result['building_occlusion']=tuple(selected)
            if scene!=g.scene_identity():self.clear();return {}
            self.error=None
        except (RuntimeError,ValueError,KeyError,TypeError,AttributeError,struct.error) as error:
            message=str(error)
            if self.error!=message:LOG.warning('[CONTEXT_HUD] %s',message);self.error=message
            result={}
        self.last=result;self.metrics['passes']+=1
        self.metrics['max_ms']=max(self.metrics['max_ms'],(time.perf_counter()-started)*1000)
        return result


def active_upgrade_cues(status, facts, now, cleared_only):
    from upgrade_hud import upgrade_identity

    current = {row['uid']:upgrade_identity(row) for row in status.get('_upgrade_candidates',())}
    return tuple(row for row in facts.get('upgrade_cues',())
                 if current.get(row['uid']) == row.get('_upgrade_identity')
                 and row['uid'] in current
                 and 0 <= now-row.get('_observed',0) <= 4.
                 and (not cleared_only or row.get('_cleared',False)))


def building_cards(status, structures=(), construction=(), *, garrisons=None):
    """Join hints and meters by Unity object identity within the current scene."""
    from construction_overlay import construction_uid

    groups = {}
    sources = (('upgrade', status.get('upgrade_cues', ())[:64]),
               ('hermit', status.get('hermit_cues', ())[:64]), ('work', construction))
    for kind, rows in sources:
        for row in rows:
            identity = row.get('_building')
            uid = construction_uid(row.get('uid'))
            key = ('site', *identity[:2]) if identity else ('component', uid)
            if (not identity and not uid) or kind in groups.get(key, ()):
                key = (kind, id(row))
            groups.setdefault(key, {})[kind] = row

    buildings = [row for row in structures if row.get('type') in ('wall', 'base')]
    garrisons=garrisons or {}
    by_native = {row['_native']: row for row in buildings if row.get('_native')}
    by_uid = {row['uid']: row for row in buildings if row.get('uid')}
    claimed = set()
    cards = []
    for group in groups.values():
        lead = next(iter(group.values()))
        identity = lead.get('_building')
        if identity:
            matches = [by_native[native] for _, native in struct.iter_unpack('<I4xQ', identity[3])
                       if native in by_native] if by_native else []
            durability = matches[0] if len(matches) == 1 else None
        else:
            durability = by_uid.get(construction_uid(lead.get('uid')))
        if durability and id(durability) not in claimed:
            claimed.add(id(durability))
            group['durability'] = durability
            crew=garrisons.get((durability.get('uid'),durability.get('_native')))
            if crew:group['garrison']=crew
        if 'upgrade' in group or 'hermit' in group or 'durability' in group:
            group['anchor'] = durability or lead
            cards.append(group)
    for wall in buildings:
        if id(wall) not in claimed and wall.get('type')=='wall':
            crew=garrisons.get((wall.get('uid'),wall.get('_native')))
            if crew:cards.append(dict(anchor=wall,durability=wall,garrison=crew))
    return cards


def bar_footprint(span, y, scale):
    left, right = span
    return left, y-24*scale, right, y+16*scale


def bar_footprints(grid, bar_y, scale):
    rectangles = []
    for tier, lane in enumerate(grid):
        y = bar_y(tier)
        rectangles.extend(bar_footprint(span, y, scale) for span in lane)
    return rectangles


def build_context_controls(owner,parent,include_card=True):
    import tkinter as tk
    row=tk.Frame(parent,bg='#1A1C29');row.pack(anchor='w',padx=12,pady=(3,5))
    tk.Label(row,text='交互提示',bg='#1A1C29',fg='#9FA9BD',font=('Microsoft YaHei UI',9,'bold'),
             width=17,anchor='nw').grid(row=0,column=0,rowspan=2,sticky='nw',padx=(0,12),pady=3)
    for index,(key,label,color) in enumerate((
        ('upgrade_hint','建筑升级提示','#E7CA7D'),('upgrade_cleared_only','仅已开荒区域','#C4B487'),
        ('hermit_hint','隐士改造提示','#D8B1E8'),('payment_hint','投币不足提示','#E9BE6E'))):
        if not hasattr(owner,key):setattr(owner,key,tk.BooleanVar(master=parent,value=key in ('payment_hint','upgrade_cleared_only')))
        getattr(owner, '_desktop_check', tk.Checkbutton)(row,text=label,variable=getattr(owner,key),command=lambda k=key:save_context_option(owner,k),
            bg='#1A1C29',fg=color,selectcolor='#0F172A',activebackground='#1A1C29',activeforeground=color,
            font=('Microsoft YaHei UI',9),anchor='w').grid(row=index//2,column=1+index%2,sticky='w',pady=2)
    for column in (1,2):
        row.columnconfigure(column,minsize=188,uniform='hud-checks')
    if hasattr(owner,'_advisor_wake'):
        owner.upgrade_hint.trace_add('write',lambda *args:owner._advisor_wake())
        if owner.upgrade_hint.get():owner._advisor_wake()
    if include_card:
        build_card_controls(owner,parent)


def apply_card_options(owner,settings):
    prefs=owner._load_user_preferences()
    prefs['building_card']=settings.preference()
    if owner._save_user_preferences(prefs) is False:
        raise OSError('设置未保存，请重试')
    previous=getattr(owner,'building_card_options',None)
    owner.building_card_options=settings
    if getattr(owner,'overlay',None):
        owner.overlay.building_card_options=settings
    if (('garrison' in settings.fields) != ('garrison' in getattr(previous,'fields',()))
            and hasattr(owner,'_advisor_epoch')):
        owner._advisor_facts.pop('wall_card_garrisons',None)
        owner._advisor_epoch+=1
        owner._advisor_due=0.
        owner._advisor_wake()
    owner._hud_last_signature=None
    owner._hud_content_due=0.
    refresh=getattr(owner,'_building_card_controls_refresh',None)
    if refresh is not None:
        refresh(settings)
    ui=getattr(owner,'_crownwatch_ui',None)
    if ui is not None:
        ui.queue_previews('hud')
        if getattr(ui,'card_gallery',None):
            ui.card_gallery()
        if getattr(ui,'card_style_caption',None):
            ui.card_style_caption()


def build_card_controls(owner,parent):
    import tkinter as tk
    from tkinter import messagebox
    from dataclasses import replace
    bg, gold = '#1A1C29', '#D6B879'
    selected=getattr(owner,'building_card_options',card_options(None))
    panel=tk.Frame(parent,bg=bg,highlightbackground='#403B3A',highlightthickness=1)
    panel.pack(fill='x',padx=14,pady=(4,8))
    top=tk.Frame(panel,bg=bg);top.pack(fill='x',padx=10,pady=(6,2))
    tk.Label(top,text='建筑信息卡',bg=bg,fg=gold,font=('Microsoft YaHei UI',10,'bold')).pack(side='left')
    opacity=tk.IntVar(master=panel,value=selected.opacity)
    hide=tk.BooleanVar(master=panel,value=selected.hide_on_interact)
    fields={key:tk.BooleanVar(master=panel,value=key in selected.fields) for key,_ in CARD_FIELDS}

    def refresh(settings):
        opacity.set(settings.opacity)
        hide.set(settings.hide_on_interact)
        for key,flag in fields.items():
            flag.set(key in settings.fields)

    owner._building_card_controls_refresh=refresh
    def release(event):
        if event.widget is panel and getattr(owner,'_building_card_controls_refresh',None) is refresh:
            owner._building_card_controls_refresh=None
    panel.bind('<Destroy>',release,add='+')

    def apply():
        latest=getattr(owner,'building_card_options',selected)
        try:
            apply_card_options(owner,replace(latest,opacity=opacity.get(),hide_on_interact=hide.get(),
                                             fields=frozenset(key for key,flag in fields.items() if flag.get())))
        except OSError as error:
            refresh(latest)
            messagebox.showerror(tr('建筑信息卡'),tr(str(error)),parent=panel)

    def check(parent,label,flag,command=apply):
        return getattr(owner, '_desktop_check', tk.Checkbutton)(parent,text=label,variable=flag,command=command,bg=bg,fg='#D8CBB8',
            activebackground=bg,activeforeground='#F3D79F',selectcolor='#10131D',font=('Microsoft YaHei UI',9))

    check(top,'交互避让时隐藏',hide).pack(side='right')
    progress_options = getattr(owner, 'advisor_vars', {})
    if 'construction' in progress_options:
        progress = tk.Frame(panel, bg=bg)
        progress.pack(fill='x', padx=10, pady=(0, 3))
        for key, label in (('construction', '施工进度'), ('construction_list', '左右施工清单')):
            check(progress, label, progress_options[key],
                  lambda key=key: owner.advisor_options_changed(key)).pack(side='left', padx=(0, 6))
    row=tk.Frame(panel,bg=bg);row.pack(fill='x',padx=10,pady=(0,2))
    tk.Label(row,text='卡片底色',bg=bg,fg='#A7A4AD',font=('Microsoft YaHei UI',9)).pack(side='left',padx=(0,7))
    for step in OPACITY_STEPS:
        button=getattr(owner, '_desktop_radio', tk.Radiobutton)(row,text=f'{step}%',variable=opacity,value=step,command=apply,indicatoron=False,
            bg='#252534',fg='#E9D7BB',selectcolor='#51412E',activebackground='#493C30',
            activeforeground='#FFF1D1',relief='flat',bd=0,padx=7,font=('Microsoft YaHei UI',9),
            cursor='hand2')
        button._hud_search_name='卡片底色 '+f'{step}%'
        button.pack(side='left',padx=(0,3))
    body=tk.Frame(panel,bg=bg);body.pack(fill='x',padx=10,pady=(0,5))
    for index,(key,label) in enumerate(CARD_FIELDS):
        control=check(body,label,fields[key])
        control._hud_search_name='卡片 · '+label
        control.grid(row=index//3,column=index%3,sticky='w',padx=(0,12))
    return panel


def save_context_option(owner,key):
    prefs=owner._load_user_preferences();prefs[key]=getattr(owner,key).get();owner._save_user_preferences(prefs)
    owner._hud_last_signature=None
    owner._hud_content_due=0.
    if key=='upgrade_hint':
        owner._advisor_epoch+=1
        owner._advisor_facts={name:value for name,value in getattr(owner,'_advisor_facts',{}).items()
                              if name!='upgrade_cues'}
        owner._advisor_due=0.
        owner._advisor_wake()
    from software_sound import play_toggle
    play_toggle(owner,getattr(owner,key).get())
