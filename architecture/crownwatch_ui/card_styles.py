"""Native building-card theme picker using the same card renderer as gameplay."""
from dataclasses import replace
import cwmodel as tk
from cwmodel import messagebox

from building_card_styles import FAMILIES, HYDROGEN_TWO_NAMES, MATERIALS, SKINS, TYPEFACES
from context_hud import apply_card_options
from ui_language import tr

from .building_preview import GALLERY_CASES, draw_gallery_case
from .layout import GOLD, INSET, LINE, MUTED, action as main_action, text
from .modal_shell import Panel, ScrollArea, Shell, action
from .window_registry import child_page, schedule_child, when_opened


SCENES = {'dusk':'暮色', 'night':'林地夜色', 'day':'白昼石岸', 'blood':'血月', 'checker':'透明棋盘'}


def add_style_entry(ui, parent):
    entry=tk.Frame(parent,bg=parent.cget('bg'))
    label=text(entry,'',fg=GOLD,size=13,bold=True)
    label.pack(side='left',fill='x',expand=True,pady=3)
    buttons=main_action(entry,'更换样式',lambda:open_styles(ui),accent=GOLD,glyph='panels',pad=6,height=2)
    buttons.pack(side='right',padx=(5,0))
    buttons._hud_search_name='建筑信息卡 更换样式'
    def update():
        if label.winfo_exists():
            current=ui.options().appearance
            material=MATERIALS.get(current.material,'跟随战役')
            label.configure(text=f'{tr(current.skin.name)} · {tr(material)}')
    ui.card_style_caption=update
    update()
    return entry


def open_styles(ui):
    top=child_page(ui.window,'building_card_styles')
    if top is not None:
        return top
    top=child_page(ui.window,'building_card_styles',create=True)
    picker=StylePicker(ui,top)
    top._card_picker=picker
    def sync():
        settings=ui.options()
        if settings.appearance!=picker.draft:
            picker.draft=settings.appearance
            picker.family.set(picker.draft.skin.family)
            picker.rebuild_controls()
        if picker.opacity.get()!=str(settings.opacity)+'%':
            picker.opacity.set(str(settings.opacity)+'%')
        picker.queue()
    when_opened(top,sync)
    schedule_child(top,'card_gallery',ui.open_card_gallery)
    return top


class StylePicker:
    def __init__(self, ui, top):
        self.ui,self.top=ui,top
        self.draft=ui.options().appearance
        self.remembered={self.draft.skin.family:self.draft}
        self.last_paint=None
        self.job=None
        self.thumbnails={}
        self.narrow=None
        top.title('Crownwatch · '+tr('建筑信息卡样式'))
        top.geometry('1010x675')
        top.minsize(550,645)
        shell=self.shell=Shell(top,'建筑信息卡样式',GOLD,'panels')
        self.nav_material=tk.StringVar(top)
        self.case=tk.StringVar(top,value=tr(GALLERY_CASES['healthy']))
        self.scene=tk.StringVar(top,value=tr(SCENES['dusk']))
        self.opacity=tk.StringVar(top,value=str(ui.options().opacity)+'%')
        self.current= tk.StringVar(top)
        shell.badge(variable=self.current)
        body=self.content=ScrollArea(shell.body,accent=GOLD).body
        self.catalog=Panel(body,'样式系列',GOLD,'panels')
        self.inspect=Panel(body,'田埂预览',GOLD,'map')
        self.catalog.grid(row=0,column=0,sticky='nsew',padx=(0,10))
        self.inspect.grid(row=0,column=1,sticky='nsew')
        body.grid_columnconfigure(0,weight=2)
        body.grid_columnconfigure(1,weight=3)
        body.grid_rowconfigure(0,weight=1)
        body.bind('<Configure>',self.reflow,add='+')

        shelf=self.catalog.content
        self.shelf=shelf
        self.family=tk.StringVar(top,value=self.draft.skin.family)
        for i,family in enumerate(FAMILIES):
            cell=tk.Frame(shelf,bg=INSET,highlightthickness=1,highlightbackground=LINE)
            cell.grid(row=i//2,column=i%2,sticky='nsew',padx=3,pady=4)
            button=ui.radio(cell,FAMILIES[family],self.family,family,
                            lambda key=family:self.choose_family(key),GOLD)
            button.grid(row=1,column=0,sticky='ew',padx=3,pady=(0,3))
            thumb=tk.Canvas(cell,width=136,height=80,highlightthickness=0,bd=0,bg=INSET, cursor='hand2')
            thumb._desktop_keep_art=True
            thumb.grid(row=0,column=0,sticky='ew',padx=3,pady=3)
            thumb.bind('<Button-1>',lambda _,key=family:self.choose_family(key))
            thumb.bind('<Configure>',self.queue)
            cell.grid_columnconfigure(0,weight=1)
            self.thumbnails[family]=(cell,thumb)
        for index in range(2):
            shelf.grid_columnconfigure(index,weight=1,uniform='CardFamily')
        top.bind('<Map>',self.queue,add='+')

        self.options=tk.Frame(self.inspect.content,bg=self.inspect.content.cget('bg'))
        self.options.pack(fill='x',pady=(0,5))
        self.canvas=tk.Canvas(self.inspect.content,bg=INSET,width=488,height=268,highlightthickness=0,bd=0)
        self.canvas._desktop_keep_art=True
        self.canvas.pack(fill='both',expand=True,pady=(0,6))
        self.canvas.bind('<Configure>',self.queue)
        self.canvas.bind('<Map>',self.queue)
        self.scene_choices=tk.Frame(self.inspect.content,bg=self.inspect.content.cget('bg'))
        self.scene_choices.pack(fill='x')
        self.controls(self.scene_choices, '示例状态', self.case, (tr(x) for x in GALLERY_CASES.values()), self.queue)
        self.controls(self.scene_choices, '预览地形', self.scene, (tr(x) for x in SCENES.values()), self.queue)
        self.controls(self.scene_choices, '底板不透明度', self.opacity, ('0%','25%','50%','75%','100%'), self.queue)
        self.receipt=tk.StringVar(top)
        self.opacity.trace_add('write',lambda *_:self.receipt.set(''))
        text(shell.actions,textvariable=self.receipt,fg=GOLD,size=12).pack(side='left')
        action(shell.actions,'关闭',top.destroy).pack(side='right')
        action(shell.actions,'应用',self.apply,symbol='shield',primary=True).pack(side='right',padx=(0,7))
        top.bind('<Escape>',lambda _:top.destroy(),add='+')
        top.bind('<Destroy>',self.cleanup,add='+')
        self.rebuild_controls()
        self.queue()

    def controls(self, parent, label, variable, values, changed):
        row=tk.Frame(parent,bg=parent.cget('bg'))
        row.pack(fill='x',pady=2)
        text(row,label,fg=MUTED,size=12).pack(side='left',padx=(2,8))
        self.ui.choices(row,variable,tuple(values),changed,accent=GOLD,width=23).pack(side='right')
        return row

    def set_choice(self, prop, value):
        self.draft=replace(self.draft,**{prop:value})
        self.receipt.set('')
        self.update_caption()
        self.queue()

    def choose_family(self, family):
        if family==self.draft.skin.family:
            return
        self.remembered[self.draft.skin.family]=self.draft
        previous=self.remembered.get(family)
        style=next(skin for skin in SKINS.values() if skin.family==family)
        self.draft=previous or replace(self.draft,style=style.key,material='auto')
        self.receipt.set('')
        self.family.set(family)
        self.rebuild_controls()
        self.queue()

    def rebuild_controls(self):
        for widget in self.options.winfo_children():
            widget.destroy()
        skin=self.draft.skin
        styles={tr(s.name):s.key for s in SKINS.values() if s.family==skin.family}
        self.variant=tk.StringVar(self.top,value=tr(skin.name))
        if len(styles)>1:
            self.controls(self.options,'卡型',self.variant,styles,
                          lambda:self.set_choice('style',styles[self.variant.get()]))
        def label(theme):
            if skin.family=='hydrogen_two':
                return f'{tr(MATERIALS[theme])} · {tr(HYDROGEN_TWO_NAMES[theme])}'
            return tr(MATERIALS[theme])
        materials={tr('跟随战役'):'auto',**{label(key):key for key in skin.materials}}
        self.nav_material.set(tr('跟随战役') if self.draft.material=='auto' else label(self.draft.material))
        self.controls(self.options,'战役材质',self.nav_material,materials,
                      lambda:self.set_choice('material',materials[self.nav_material.get()]))
        if skin.family=='agon':
            names={tr(label):key for key,label in TYPEFACES.items()}
            font=tk.StringVar(self.top,value=tr(TYPEFACES[self.draft.agon_face]))
            size=tk.StringVar(self.top,value=str(self.draft.agon_size))
            stroke_names={tr('标准'):'standard',tr('加粗'):'thick'}
            stroke=tk.StringVar(self.top,value=next(key for key,val in stroke_names.items() if val==self.draft.agon_stroke))
            self.controls(self.options,'字形',font,names,lambda:self.set_choice('agon_face',names[font.get()]))
            self.controls(self.options,'字号',size,('14','16','18'),lambda:self.set_choice('agon_size',int(size.get())))
            self.controls(self.options,'描边',stroke,stroke_names,lambda:self.set_choice('agon_stroke',stroke_names[stroke.get()]))
        self.update_caption()
        self.ui.appearance.register(self.top)

    def update_caption(self):
        skin=self.draft.skin
        self.current.set(tr(skin.name))
        for key,(cell,_) in self.thumbnails.items():
            cell.configure(highlightbackground=GOLD if key==skin.family else LINE)

    def reflow(self,event):
        if event.widget is not self.content:
            return
        narrow=event.width<740
        if narrow == self.narrow:
            return
        self.narrow=narrow
        body=self.content
        self.catalog.grid_configure(row=0,column=0,columnspan=2 if narrow else 1,
                                    padx=(0,0 if narrow else 10),pady=(0,6 if narrow else 0))
        self.inspect.grid_configure(row=int(narrow),column=0 if narrow else 1,columnspan=2 if narrow else 1)
        body.grid_rowconfigure(0,weight=0 if narrow else 1)
        body.grid_rowconfigure(1,weight=int(narrow))
        positions=3 if narrow else 2
        for index,(cell,thumb) in enumerate(self.thumbnails.values()):
            cell.grid_configure(row=index//positions,column=index%positions,
                                pady=2 if narrow else 4)
            thumb.configure(height=57 if narrow else 80)
        self.canvas.configure(height=200 if narrow else 250)
        if narrow:
            self.canvas.pack_configure(before=self.options)
        else:
            self.options.pack_configure(before=self.canvas)
        self.shelf.grid_columnconfigure(2,weight=int(narrow),uniform='CardFamily' if narrow else '')
        self.queue()

    def queue(self,_=None):
        if self.job is None and self.top.winfo_exists():
            self.job=self.top.after_idle(self.paint)

    def paint(self):
        self.job=None
        if not self.top.winfo_ismapped():
            return
        w,h=self.canvas.winfo_width(),self.canvas.winfo_height()
        if min(w,h)<118:
            return
        case=next(key for key,label in GALLERY_CASES.items() if tr(label)==self.case.get())
        scene=next(key for key,label in SCENES.items() if tr(label)==self.scene.get())
        opacity=int(self.opacity.get().rstrip('%'))
        settings=replace(self.ui.options(),appearance=self.draft,opacity=opacity)
        stamp=(w,h,self.ui.theme,settings,case,scene)
        if stamp!=self.last_paint:
            self.canvas.delete('all')
            getattr(self.canvas,'_themed_card_images',{}).clear()
            draw_gallery_case(self.canvas,w,h,case,self.ui.theme,settings,scene=scene,
                              ground_px=46 if self.narrow else None)
            self.last_paint=stamp
        for family,(_,thumbnail) in self.thumbnails.items():
            width,height=thumbnail.winfo_width(),thumbnail.winfo_height()
            draw_key=(width,height,self.ui.theme)
            if width<65 or height<50 or draw_key==getattr(thumbnail,'_thumb_stamp',None):
                continue
            thumbnail.delete('all')
            getattr(thumbnail,'_themed_card_images',{}).clear()
            appearance=next(skin.key for skin in SKINS.values() if skin.family==family)
            demo=replace(settings,appearance=replace(self.draft,style=appearance,material='auto'),opacity=100,
                         fields=frozenset(('title',)))
            draw_gallery_case(thumbnail,width,height,'healthy',self.ui.theme,demo,small=True)
            thumbnail._thumb_stamp=draw_key

    def apply(self):
        try:
            apply_card_options(self.ui.owner,replace(self.ui.options(),appearance=self.draft,
                                                    opacity=int(self.opacity.get().rstrip('%'))))
        except OSError as error:
            messagebox.showerror(tr('应用'),tr(str(error)),parent=self.top)
            return
        self.receipt.set(tr('已应用到游戏 HUD'))

    def cleanup(self,event):
        if event.widget is self.top and self.job is not None:
            self.top.after_cancel(self.job)
            self.job=None
