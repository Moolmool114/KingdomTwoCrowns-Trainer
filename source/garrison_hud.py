"""Selected-wall HUD card over the existing detail worker."""
from hud_layout import card,actual_box
from payment_hud import overlaps
from ui_language import tr


def wall_target(target):
    if not isinstance(target,(tuple,list)) or len(target)<4:return False
    name=str(target[1]).lower()
    return ('城墙' in name or name.startswith('wall') or ' wall' in name) and not (
        '地基' in name or 'foundation' in name or '贪婪' in name or 'greed' in name)


def card_hit(overlay,x,y):
    for canvas in (getattr(overlay,'canvas',None),*getattr(overlay,'_split_canvases',{}).values()):
        if canvas is None:continue
        hit=getattr(canvas,'_garrison_card_hit',None)
        if not hit:continue
        dx,dy,_,_=getattr(canvas,'_viewport_geometry',(0,0,0,0));px,py=x-dx,y-dy
        a,b,c,d=hit['bounds']
        if a<=px<=c and b<=py<=d:
            for control in ('close','squads'):
                if control in hit:
                    a,b,c,d=hit[control]
                    if a<=px<=c and b<=py<=d:return control
            return 'body'
    return None


def _free_garrison_box(box,width,bottom,blocked):
    x,y,right,end=box
    if end<=bottom and not any(overlaps(box,b,6) for b in blocked):
        return box
    w,h=right-x,end-y
    candidates=[]
    for left in (x,16,width-w-16):
        nearby=tuple(b for b in blocked if b[0]<left+w+6 and b[2]>left-6)
        for top in (y,8,bottom-h,*(b[1]-h-8 for b in nearby),*(b[3]+8 for b in nearby)):
            result=(left,top,left+w,top+h)
            if 8<=top<=bottom-h and all(not overlaps(result,b,6) for b in nearby):
                candidates.append(result)
    return min(candidates,key=lambda r:abs(r[1]-y)+abs(r[0]-x)*.35,default=box)


def draw_garrison(canvas,data,width,height,family,map_height=0,*,blocked=()):
    canvas._garrison_card_hit=None
    if not data:return
    from campaign_hud import _photo, garrison_columns
    w=min(344,width-32);h=152;x=max(16,min(width-w-16,data.get('anchor_x',width/2)-w/2))
    y=max(12,height-map_height-h-12)
    with card(canvas,'garrison',(x,y,x+w,y+h),width,height,map_height):
        layout=getattr(canvas,'_hud_layout',None)
        if not layout or 'x' not in layout.profile['cards'].get('garrison',{}):
            base=actual_box(canvas,(x,y,x+w,y+h))
            place=_free_garrison_box(base,width,height-map_height-6,blocked)
            if place!=base:
                scale,dx,dy=canvas._hud_card_transform or (1.,0.,0.)
                canvas._hud_card_transform=(scale,dx+place[0]-base[0],dy+place[1]-base[1])
                if layout:layout.bounds['garrison']=place
        canvas.create_rectangle(x,y,x+w,y+h,fill='#17272E',outline='#B99359',width=1,tags='wall_garrison')
        canvas.create_rectangle(x,y,x+3,y+h,fill='#D6B879',outline='',tags='wall_garrison')
        canvas.create_text(x+14,y+15,text=tr(data['name']),anchor='nw',fill='#E8C680',font=(family,-16,'bold'),width=w-64,tags='wall_garrison')
        close=(x+w-34,y+4,x+w-4,y+34)
        canvas.create_text(x+w-19,y+19,text='×',fill='#A3B8BD',font=(family,-20),tags='wall_garrison')
        canvas.create_line(x+14,y+43,x+w-14,y+43,fill='#425853',tags='wall_garrison')
        legend='读取中' if data.get('loading') else '到位 / 分配'
        canvas.create_text(x+w-14,y+54,text=tr(legend),anchor='e',fill='#A3B8BD',font=(family,-12),tags='wall_garrison')
        g=data.get('counts') or {};step=(w-28)/3
        for i,(key,glyph,label,color) in enumerate(garrison_columns(g)):
            cx=x+14+step*(i+.5)
            canvas.create_image(cx-22,y+78,image=_photo(canvas,glyph,color,14),tags='wall_garrison')
            canvas.create_text(cx-9,y+78,text=tr(label),anchor='w',fill='#DCE6ED',font=(family,-12),tags='wall_garrison')
            value=lambda n:'—' if g.get(n) is None else str(g[n])
            text=value('near_'+key)+' / '+value(key)
            canvas.create_text(cx,y+107,text=text,fill=color if g.get(key) else '#A3B8BD',font=(family,-18,'bold'),tags='wall_garrison')
        canvas.create_text(x+14,y+137,text=tr('城墙驻军'),anchor='w',fill='#A3B8BD',font=(family,-12),tags='wall_garrison')
        canvas._garrison_card_hit={'bounds':actual_box(canvas,(x,y,x+w,y+h)),'close':actual_box(canvas,close)}
        if data.get('squads') and w>=245:
            area=(x+w-119,y+123,x+w-13,y+145)
            canvas.create_rectangle(*area,fill='#233A40',outline='#90744C',tags='wall_garrison')
            canvas.create_text(x+w-66,y+134,text=tr('调小队到这里'),fill='#E8C680',font=(family,-12),tags='wall_garrison')
            canvas._garrison_card_hit['squads']=actual_box(canvas,area)


class GarrisonUI:
    def garrison_target_exists(self,nav,target):
        source=nav.get('_targets',())
        if isinstance(source,tuple):
            if getattr(self,'_garrison_target_source',None) is not source:
                self._garrison_target_source=source;self._garrison_target_set=frozenset(tuple(t[:4]) for t in source)
            return target in self._garrison_target_set
        return any(tuple(t[:4])==target for t in source)

    def garrison_target_visible(self,nav,target):
        from map_discovery import known_x
        from map_site_catalog import site_category

        if not self.garrison_target_exists(nav,target):
            return False
        categories = getattr(self.overlay,'minimap_categories',None)
        if categories is not None and site_category(target[1]) not in categories:
            return False
        return not getattr(self.overlay,'minimap_fog',False) or known_x(
            target[2],nav.get('_fog_ranges',nav.get('explored_ranges',())))

    def garrison_active(self):
        selection=getattr(self,'_garrison_selection',None)
        if not selection:return False
        overlay=self.overlay;nav=(getattr(self,'_latest_hud_status',None) or {}).get('navigation') or {}
        return bool(getattr(self,'_campaign_options',{}).get('garrison') and getattr(overlay,'hud_enabled',False)
            and getattr(overlay,'map_master_enabled',True) and getattr(overlay,'minimap_enabled',True)
            and selection['context']==self._advisor_context() and selection['scope']==nav.get('_scope')
            and self.garrison_target_visible(nav,selection['target']))

    def close_garrison(self):
        if not getattr(self,'_garrison_selection',None):return
        self._garrison_selection=None;self._advisor_epoch+=1
        self._advisor_facts={k:v for k,v in getattr(self,'_advisor_facts',{}).items() if k!='detail'};self._advisor_due=0
        self.overlay.garrison_card=None;self.overlay.campaign_hud_revision=getattr(self.overlay,'campaign_hud_revision',0)+1
        self._hud_last_signature=self._hud_quick_signature=None
        self._advisor_pointer_override=bool(getattr(self.overlay,'campaign_battle',None) or
            getattr(self.overlay,'campaign_blessings',())) or any(
            self._advisor_alive(top) for top in (getattr(self,'_advisor_window',None),getattr(self,'_advisor_search',None)))

    def open_wall_garrison(self,target,scope,anchor_x=None):
        if not getattr(self,'_campaign_options',{}).get('garrison') or not wall_target(target):return False
        overlay=self.overlay
        if (not overlay.hud_enabled or not getattr(overlay,'map_master_enabled',True) or
                not getattr(overlay,'minimap_enabled',True) or getattr(overlay,'minimap_collapsed',False) or
                getattr(self,'_hud_pause_hidden',False) or not getattr(self,'_hud_sampling_visible',True)):
            return False
        nav=(getattr(self,'_latest_hud_status',None) or {}).get('navigation') or {};target=tuple(target[:4])
        if scope!=nav.get('_scope') or not self.garrison_target_visible(nav,target):return False
        old=getattr(self,'_garrison_selection',None)
        if old and old['target']==target:self.close_garrison();return True
        facts={k:v for k,v in getattr(self,'_advisor_facts',{}).items() if k!='detail'}
        if self._advisor_alive(getattr(self,'_advisor_window',None)):self._advisor_close_details(restore_focus=False)
        self._advisor_epoch+=1;self._advisor_facts=facts;self._advisor_due=0
        self._garrison_selection=dict(target=target,scope=scope,context=self._advisor_context(),anchor_x=anchor_x)
        self._advisor_pointer_override=True;self.overlay.map_popup=None
        rest=getattr(overlay,'map_rest',None)
        if rest:rest.wake()
        self.sync_garrison_card({},True);self._advisor_wake();return True

    def sync_garrison_card(self,facts,visible):
        selection=getattr(self,'_garrison_selection',None);value=None
        if selection and not self.garrison_active():self.close_garrison();selection=None
        if selection and visible:
            row=facts.get('detail');row=row if row and tuple(row.get('target',())[:4])==selection['target'] else None
            counts=(row or {}).get('garrison') or {}
            rect=getattr(self,'_hud_window_state',None)
            anchor=selection.get('anchor_x');anchor=anchor if isinstance(anchor,(int,float)) else (rect[3]/2 if rect else 960)
            from game_compatibility import binding
            value=dict(name=selection['target'][1],anchor_x=anchor,counts=dict(counts),
                       loading=not row or bool(counts.get('loading')),
                       squads=binding(getattr(self,'hooker',None)).native_layout==3)
        if value!=getattr(self.overlay,'garrison_card',None):
            self.overlay.garrison_card=value;self.overlay.campaign_hud_revision=getattr(self.overlay,'campaign_hud_revision',0)+1

    def garrison_pointer(self,x,y):
        if not self.garrison_active():return None
        hit=card_hit(self.overlay,x,y)
        if hit=='close' or hit is None:self.close_garrison()
        elif hit=='squads':self.open_wall_squads(self._garrison_selection)
        return hit

    def open_wall_squads(self, selection):
        if selection is None or selection is not getattr(self,'_garrison_selection',None) or not self.garrison_active():
            return
        from capacity_restore import wallet_scope
        from map_site_catalog import native_site
        obj, name, _, native = selection['target']
        game = self.hooker
        identity = native_site(game,obj) if game.read_ptr(obj+0x10)==native else None
        return self.open_management('squads',(wallet_scope(game),name,identity[0] if identity else None))
