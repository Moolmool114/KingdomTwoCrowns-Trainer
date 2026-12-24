"""The foundation card and event-driven actions; uses the existing workshop worker."""
import logging
import cwmodel as tk
from basic_actions import BasicActions,SPEEDS,MONEY_FEATURES,ERRORS
from standalone_runtime import memory_allowed
from workshop_runtime import WorkshopUnavailable,bind_scene_task
from shop_catalog import SHOP_NAMES, COMMERCE_NAMES
from workshop_commerce_ui import CommerceWorkbench

BG='#1A1C29';TEXT='#E2E8F0';GOLD='#F5C86A';MUTED='#94A3B8'
BASIC_FEATURES=('fast_beggars','archers_no_queue','worker_courage','fast_coins','coins_stay_dry')
FEATURE_LABELS={'fast_beggars':'难民生成加速','archers_no_queue':'弓箭手不排队','worker_courage':'工匠不怕怪物','fast_coins':'快速投币','coins_stay_dry':'金币不会掉进水里'}
BASIC_ACTIONS={'remote_recruit':'recruit','remote_house':'house','remote_bow':'bow','remote_hammer':'hammer','remote_scythe':'scythe','remote_bread':'bread'}
ACTION_LABELS={'remote_recruit':'F5 招募 1 名','remote_house':'Shift+F5 居民屋招募','remote_bow':'F6 买弓 1 把','remote_hammer':'Shift+F6 买锤 1 把',
    'remote_scythe':'Alt+F6 买农具 1 把','remote_bread':'Ctrl+Shift+F6 买面包 1 份'}

def configs():
    rows=[('fast_beggars','难民生成加速','Ctrl+F5',0x74,('ctrl',)),
        ('archers_no_queue','弓箭手不排队','Ctrl+F6',0x75,('ctrl',)),
        ('remote_recruit','远程招募一名','F5',0x74,()),
        ('remote_house','远程居民屋招募','Shift+F5',0x74,('shift',)),
        ('remote_bow','远程购买一把弓','F6',0x75,()),
        ('remote_hammer','远程购买一把锤','Shift+F6',0x75,('shift',)),
        ('remote_scythe','远程购买一把农具','Alt+F6',0x75,('alt',)),
        ('remote_bread','远程购买一份面包','Ctrl+Shift+F6',0x75,('ctrl','shift'))]
    result=[dict(id=key,name=name+' ['+hotkey+']',hotkey_name=hotkey,vk=vk,modifiers=mods,tab='general',
        category='人口与远程补给',desc=name,pill_text=hotkey,recommended=False,cheat_id=None,custom_basic=True)
        for key,name,hotkey,vk,mods in rows]
    result.append(dict(id='worker_courage',name='工匠不怕怪物',hotkey_name='',vk=None,modifiers=(),tab='general',
        category='人口与远程补给',desc='工匠遇敌继续作业；伤害与工作速度不变。',pill_text='',
        recommended=False,cheat_id=None,custom_basic=True))
    result.append(dict(id='fast_coins',name='快速投币',hotkey_name='',vk=None,modifiers=(),tab='general',
        category='人口与远程补给',desc='连续投币间隔缩至四分之一，费用与余额规则不变。',pill_text='',
        recommended=False,cheat_id=None,custom_basic=True))
    result.append(dict(id='coins_stay_dry',name='金币不会掉进水里',hotkey_name='',vk=None,modifiers=(),tab='general',
        category='人口与远程补给',desc='金币落在地面，避免落水。',pill_text='',
        recommended=False,cheat_id=None,custom_basic=True))
    return result

class BasicUI(CommerceWorkbench):
    def basic_service(self):
        service=getattr(self.hooker,'_basic_actions',None)
        if service is None:
            service=self.hooker._basic_actions=BasicActions(self.hooker,self._workshop_executor)
        return service

    def build_basic_facilities(self,parent):
        self._basic_snapshot=None;self._basic_job=False;self._remote_pending=False;self._remote_poll_job=None
        self._camp_targets={};self._camp_choice=tk.StringVar(value='最近可招募')
        self._basic_player=tk.StringVar(value='自动（本机君主）');self._camp_speed=tk.IntVar(value=4)
        self._basic_status=tk.StringVar(value='刷新查看营地人数、价格和店铺库存；按原生规则购买。')
        self._basic_typing=False
        self.root.bind('<FocusIn>',lambda event:setattr(self,'_basic_typing',event.widget.winfo_class() in ('Text','Entry','TEntry','TCombobox')),add='+')
        self.root.bind('<FocusOut>',lambda event:setattr(self,'_basic_typing',False),add='+')
        card=tk.Frame(parent,bg=BG,highlightbackground='#4E4230',highlightthickness=1);card.pack(fill='x',pady=(0,8))
        tk.Label(card,text='人口与远程补给',fg=GOLD,bg=BG,font=('Microsoft YaHei UI',10,'bold')).pack(anchor='w',padx=14,pady=(10,6))
        self.build_commerce_workbench(card)
        for key,label,desc in (
            ('fast_beggars','难民生成加速 [Ctrl+F5]','只缩短营地和居民屋生成间隔；人数上限不变，当前周期可能先走完。'),
            ('archers_no_queue','弓箭手不排队 [Ctrl+F6]','弓箭手集中守墙，关闭恢复原有站位；射速、射程、箭塔及骑士编队不变。'),
            ('worker_courage','工匠不怕怪物','工匠遇敌继续作业；伤害与工作速度不变。'),
            ('fast_coins','快速投币 · 4倍','连续投币更快，费用与余额规则不变。'),
            ('coins_stay_dry','金币不会掉进水里','金币落在地面，避免落水。')):
            row=tk.Frame(card,bg=BG);row.pack(fill='x',padx=14,pady=(0,6))
            name=tk.Label(row,text=label,fg=TEXT,bg=BG,font=('Microsoft YaHei UI',9,'bold'));name.pack(side='left')
            button=self._hud_dark_button(row,'关',lambda key=key:self.toggle_cheat(key),5);button.pack(side='right')
            if key=='fast_beggars':
                self._hud_dark_choice(row,self._camp_speed,SPEEDS,self.basic_speed_changed,width=4).pack(side='right',padx=10)
                tk.Label(row,text='倍',fg=MUTED,bg=BG).pack(side='right')
            self.cheat_widgets[key]={'button':button,'row':row,'cheat':next(c for c in self._basic_configs if c['id']==key),'name_lbl':name}
            tk.Label(card,text=desc,fg=MUTED,bg=BG,font=('Microsoft YaHei UI',8),anchor='w',justify='left',wraplength=710).pack(fill='x',padx=14,pady=(0,6))
        tk.Frame(card,bg='#303443',height=1).pack(fill='x',padx=14,pady=5)
        select=tk.Frame(card,bg=BG);select.pack(fill='x',padx=14,pady=4)
        self._hud_dark_choice(select,self._basic_player,('自动（本机君主）','P1 君主','P2 君主'),self.refresh_basic_status,width=18).pack(side='left')
        self._hud_dark_button(select,'刷新营地与库存',self.refresh_basic_status,16).pack(side='right')
        target=tk.Frame(card,bg=BG);target.pack(fill='x',padx=14,pady=(2,6))
        tk.Label(target,text='招募地点',fg=TEXT,bg=BG).pack(side='left',padx=(0,8))
        self._camp_menu=self._hud_dark_choice(target,self._camp_choice,('最近可招募',),width=46);self._camp_menu.pack(side='left',fill='x',expand=True)
        actions=tk.Frame(card,bg=BG);actions.pack(fill='x',padx=14,pady=(2,6))
        for i,(key,label) in enumerate(ACTION_LABELS.items()):
            column=i%3;actions.columnconfigure(column,weight=1,uniform='remote-action')
            button=self._hud_dark_button(actions,label,lambda key=key:self.toggle_cheat(key),18)
            button.grid(row=i//3,column=column,sticky='ew',padx=(0,6) if column<2 else 0,pady=3)
            self.cheat_widgets[key]={'button':button,'row':actions,'cheat':next(c for c in self._basic_configs if c['id']==key)}
        tk.Label(card,textvariable=self._basic_status,fg='#7DD3FC',bg=BG,wraplength=710,justify='left',anchor='w',font=('Microsoft YaHei UI',8)).pack(fill='x',padx=14,pady=(2,6))
        tk.Label(card,text='单人或联机房主操作；店铺需已建成，遵守人数、库存和余额限制。金币规则沿用当前钱袋模式。',
            fg=MUTED,bg=BG,wraplength=710,justify='left',anchor='w',font=('Microsoft YaHei UI',8)).pack(fill='x',padx=14,pady=(0,10))
        return card

    def basic_player_number(self):
        value=self._basic_player.get();return 1 if value.startswith('P1') else 2 if value.startswith('P2') else 0

    def set_commerce_busy(self, busy):
        self._remote_pending = busy
        for action in BASIC_ACTIONS:
            self.paint_basic_button(action)

    def paint_basic_button(self,key):
        widget=self.cheat_widgets.get(key)
        if not widget:return
        if key in BASIC_ACTIONS:
            widget['button'].configure(text='等待游戏确认…' if self._remote_pending else ACTION_LABELS[key],state='disabled' if self._remote_pending else 'normal')
        else:
            on=self.cheat_states.get(key,False)
            unknown=key in ('worker_courage','fast_coins','coins_stay_dry') and key in getattr(self,'_feature_unknown',())
            widget['button'].configure(text='未确认' if unknown else '开' if on else '关',fg=GOLD if unknown else '#4ADE80' if on else MUTED,
                bg='#163B2B' if on else '#25293B',state='disabled' if self._basic_job else 'normal')

    def basic_speed_changed(self,*args):
        if self.cheat_states.get('fast_beggars'):self.request_basic_feature('fast_beggars',True)

    def request_basic_feature(self,key,desired=None,*,audible=True):
        if self._basic_job:self.log('基础功能正在更新，请稍候');return False
        enabled=not self.cheat_states.get(key,False) if desired is None else bool(desired)
        if enabled and not self.hooker.h_process:self.log('请先进入可操控的地图');return False
        self._basic_job=True
        speed=int(self._camp_speed.get());service=self.basic_service()
        for feature in BASIC_FEATURES:self.paint_basic_button(feature)
        def operation():return service.set_feature(key,enabled,speed if key=='fast_beggars' else None)
        def finish(result):
            self._basic_job=False
            if isinstance(result,Exception):
                self.cheat_states[key]=service.enabled[key]
                if key in ('worker_courage','fast_coins','coins_stay_dry'):
                    self._feature_unknown=set(getattr(self,'_feature_unknown',()))|{key}
                if key=='fast_beggars':self._camp_speed.set(service.multiplier)
                self.log(str(result));self.overlay.notify_workshop(str(result),False)
                if audible and desired is None:
                    from software_sound import play_ui
                    play_ui(self,'error')
            else:
                self.cheat_states[key]=result['enabled']
                if key in ('worker_courage','fast_coins','coins_stay_dry'):
                    self._feature_unknown=set(getattr(self,'_feature_unknown',()))-{key}
                label=FEATURE_LABELS[key]
                message=label+('已开启' if result['enabled'] else '已关闭')
                if result['enabled'] and key=='fast_beggars':message+=f' · {speed}倍'
                if result['enabled'] and key=='fast_coins':message+=' · 4倍'
                self.log(message);self.overlay.notify_workshop(message,result['enabled'])
                if audible and desired is None:
                    from software_sound import play_toggle
                    play_toggle(self,result['enabled'])
            for feature in BASIC_FEATURES:self.paint_basic_button(feature)
            if hasattr(self,'cache_feature_memory'):self.cache_feature_memory()
        self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker,operation) if enabled else operation),finish))
        return True

    def refresh_basic_status(self,*args):
        if not memory_allowed(self) or getattr(self,'_basic_refreshing',False):return
        if not self.hooker.h_process:self._basic_status.set('请先进入地图，再刷新营地与库存。');return
        from crownwatch_ui.workshop_widgets import generation
        stamp=generation(self.hooker)
        self._basic_refreshing=True;number=self.basic_player_number()
        def finish(result):
            self._basic_refreshing=False
            if stamp!=generation(self.hooker):return
            if number!=self.basic_player_number():
                self.refresh_basic_status()
                return
            if isinstance(result,Exception):self._basic_status.set(str(result));return
            self._basic_snapshot=result;self._camp_targets={}
            values=['最近可招募']
            for site in result['camps']:
                label=f"{site['name']} {site['x']:+.0f} · {site['count']}人 · {site['price']}金币"
                values.append(label);self._camp_targets[label]=(site['key'],site['price'])
            menu=self._camp_menu.nametowidget(self._camp_menu.cget('menu'))
            menu.delete(0,'end')
            for label in values:menu.add_radiobutton(label=label,variable=self._camp_choice,value=label)
            if self._camp_choice.get() not in values:self._camp_choice.set(values[0])
            shops='；'.join(f"{COMMERCE_NAMES[p['role']]} {p['stock']}/{p['maximum']}，{p['price']}金币" for p in result['shops']) or '暂无可用店铺'
            self._basic_status.set(f"P{result['player_number']} · 金币 {result['coins']} · 可招募 {sum(p['count'] for p in result['camps'])}人\n{shops}\n{self.basic_money_policy()}")
        self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker,lambda:self.basic_service().inspect(number))),finish))

    def basic_money_policy(self):
        if self.cheat_states.get('free_spend'):return '免费消费：不扣金币；营地人数与店铺库存仍有限制。'
        if self.cheat_states.get('wallet_capacity'):return '容量无限：只花已有金币，余额不足不会招募或购买。'
        if self.cheat_states.get('treasury_link'):return '国库互通：正常扣款，国库补给沿用现有规则；补给暂停时需有足够钱袋余额。'
        return '正常消费：按当前设施价格扣除金币，余额不足不执行。'

    def request_remote_action(self,key):
        if getattr(self,'wallet_mode_pending',lambda:False)():
            self.log('钱袋切换待确认，请先在钱袋模式中读取结果。');return False
        if self._remote_pending or getattr(self,'_resource_pending',None) or getattr(self,'_capacity_preparing',False) or getattr(self,'_treasury_preparing',False):
            self.log('钱袋或交易正在处理，请稍候');return False
        if not self.hooker.h_process:self.log('请先进入地图');return False
        selection=self._camp_choice.get();selected=self._camp_targets.get(selection,(0,None)) if key in ('remote_recruit','remote_house') else (0,None)
        target,expected_price=selected
        if target and (not self._basic_snapshot or self.hooker.scene_identity()!=self._basic_snapshot['scope']):
            self.log('地图已变化，请刷新营地列表');return False
        self._remote_pending=True;service=self.basic_service();number=self.basic_player_number()
        for action in BASIC_ACTIONS:self.paint_basic_button(action)
        def run():return service.execute(BASIC_ACTIONS[key],target,number,expected_price)
        def finish(result):
            if not isinstance(result,Exception) and result.get('status')==0:
                self.log('交易尚在执行，请保持游戏运行，等待确认。')
                self._remote_poll_job=self.root.after(500,lambda:self.poll_remote_action(key));return
            self.finish_remote_action(key,result)
        self._workshop_jobs.append((self._workshop_executor.submit(bind_scene_task(self.hooker,run)),finish))
        return True

    def poll_remote_action(self,key):
        self._remote_poll_job=None
        def finish(result):
            if result is None:
                if self.running:self._remote_poll_job=self.root.after(500,lambda:self.poll_remote_action(key))
            else:self.finish_remote_action(key,result)
        self._workshop_jobs.append((self._workshop_executor.submit(self.basic_service().resolve_pending),finish))

    def finish_remote_action(self,key,result):
        self._remote_pending=False
        for action in BASIC_ACTIONS:self.paint_basic_button(action)
        if isinstance(result,Exception):message=str(result);ok=False
        else:
            action='招募 1 名' if result['action'] in ('recruit','house') else '购买 '+SHOP_NAMES[result['action']]+' 1 份'
            cost='免费' if result['free'] else str(result['target']['price'])+'金币'
            balance=str(result['after']) if result['after']>=0 else '待核对'
            message=f"P{result['player']} 已{action} · {cost} · 余额 {balance}"
            if result['status']==2:message+='；同步通知未确认，请核对余额，勿重复点击'
            ok=True
        self.log(message);self.overlay.notify_workshop(message,ok);self._basic_status.set(message)
        from software_sound import play_ui
        play_ui(self,'confirm' if ok else 'error')
