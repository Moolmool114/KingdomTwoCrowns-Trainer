"""Read and operate the current Crownwatch interface on its owning Tk thread."""
from base64 import b64encode
from collections import OrderedDict
import math
import cwmodel as tk
from cwmodel import ttk

from crownwatch_ui.detail_widgets import Flow, RoundedRow, caption_parts
from crownwatch_ui.workshop_widgets import Meter, Quantity
from speed_controls import SpeedSlider
from ui_language import tr
from crownwatch_ui.layout import GOLD


def option(widget, name, default=''):
    try:
        return widget.cget(name)
    except tk.TclError:
        return default


def caption(widget):
    variable = option(widget, 'textvariable')
    value = widget.getvar(variable) if variable else option(widget, 'text')
    return tr(caption_parts(str(value))[1].strip())


def disabled(widget):
    return str(option(widget, 'state')) == 'disabled' or (isinstance(widget, ttk.Widget) and widget.instate(['disabled']))


def children(parent):
    if isinstance(parent, Flow):
        return tuple(parent.controls)
    packed, gridded = parent.pack_slaves(), parent.grid_slaves()
    if gridded:
        gridded.sort(key=lambda widget: (int(widget.grid_info()['row']), int(widget.grid_info()['column'])))
    contained = set(packed + gridded)
    placed = [widget for widget in parent.place_slaves() if widget not in contained]
    return (*packed, *gridded, *reversed(placed))


class NativeView:
    def __init__(self, app=None, *, root=None):
        self.app = app
        self.root = app.root if app is not None else root
        self.features = {str(ref['row']): (key, ref) for key, ref in app.cheat_widgets.items()
                         if {'name_lbl', 'desc_lbl', 'cheat'} <= ref.keys()} if app else {}
        self.routes = {}
        self.images = OrderedDict()
        self.button_keys = {str(ref['button']):key for key,ref in app.cheat_widgets.items()
                            if ref.get('button') is not None} if app else {}
        self._articles = OrderedDict()

    def key(self, widget, *actions):
        identifier = str(widget)
        if actions:
            self.routes[identifier] = widget, frozenset(actions)
        return identifier

    def label(self, widget):
        return caption(widget) or tr(str(getattr(widget, '_workspace_caption', '') or '').strip())

    def form(self, parent):
        for mask in getattr(self.app, '_workshop_masks', {}).get('workshop_risk_ack', ()):
            if mask.master is parent and mask.winfo_exists():
                return [self.node(mask)]
        return [node for widget in children(parent) if (node := self.node(widget)) is not None]

    def dialog(self,top):
        shell=getattr(top,'_crownwatch_workspace',None)
        if not hasattr(shell,'mast'):
            return self.form(top)
        nodes=[]
        for widget in children(top):
            if widget is shell.mast:
                scope=self.form(shell.scope)
                subtitle=self.label(shell.subtitle)
                if scope or subtitle:
                    nodes.append(dict(id=str(widget),type='group',label=subtitle,row=True,children=scope))
            elif widget is not shell.footer:
                child=self.node(widget)
                if child:
                    nodes.append(child)
        footer=self.node(shell.footer)
        if footer:
            nodes.append(dict(footer,role='footer'))
        return nodes

    def node(self, widget):
        if isinstance(widget,tk.Label) and isinstance(widget._layout.get('in_'),tk.Entry):
            return None
        identifier = self.key(widget)
        label = self.label(widget)
        node = dict(id=identifier, label=label)
        display = getattr(widget, '_web_display', None)
        if display is not None:
            return dict(node, id=self.key(widget,'set'), type='display', role='panel', display=display.display_state())
        if identifier in self.features:
            name, ref = self.features[identifier]
            btn = ref['button']
            item = ref['cheat']
            if name=='day_night_pause' and getattr(self.app,'_workshop_states',{}).get('DIR_DAY_NIGHT_TOGGLE') is None:
                waiting=tr('正在切换…' if 'DIR_DAY_NIGHT_TOGGLE' in getattr(self.app,'_workshop_pending',()) else '等待检测')
                return dict(node,type='feature',feature=name,label=self.label(ref['name_lbl']),
                            description=self.label(ref['desc_lbl']),keyhint=item.get('pill_text') or item['hotkey_name'],
                            recommended=bool(item.get('recommended')),active=False,uncertain=True,children=[],
                            action=dict(self.node(btn),label=waiting,disabled=True))
            form = self.form(widget.content) if isinstance(widget, RoundedRow) else self.form(widget)
            return dict(node, type='feature', feature=name, label=self.label(ref['name_lbl']),
                        description=self.label(ref['desc_lbl']), keyhint=item.get('pill_text') or item['hotkey_name'], recommended=bool(item.get('recommended')),
                        action=self.node(btn), uncertain=(str(option(btn,'fg')).lower() == '#fbbf24'
                        or name in getattr(self.app,'_feature_unknown', ())), active=bool(self.app.cheat_states.get(name)),
                        children=[child for child in form if child['type'] == 'quantity'
                                  or (child['type'] == 'button' and child['id'] != str(btn))])
        if isinstance(widget, Quantity):
            return dict(node, type='quantity', children=self.form(widget))
        if isinstance(widget, SpeedSlider):
            return dict(node, id=self.key(widget, 'set'), type='range', minimum=.5, maximum=20, step=.1,
                        value=widget.variable.get())
        if isinstance(widget, Meter):
            return dict(node, type='meter', bands=list(widget._bands)) if widget._bands else None
        if isinstance(widget, (tk.Button, ttk.Button)):
            art = self.image(option(widget,'image')) if not label else ''
            # An outlined button has a frame between the button and its strip.
            strip = next((p for p in (widget.master, getattr(widget.master,'master',None))
                          if isinstance(p,Flow) and widget in p.controls),None)
            selected = False
            hint = ''
            role = getattr(widget, '_action_role', '')
            for pack, button in getattr(self.app,'_map_pack_buttons',{}).items():
                if button is widget:
                    from map_icon_assets import REGISTRY
                    hint = tr(REGISTRY.status(pack)[1])
                    role = 'iconPack'
                    selected = self.app.minimap_icon_pack.get()==pack
                    label = next((caption(child) for child in widget.master.winfo_children() if isinstance(child,tk.Label)), pack)
            if label in ('＋','－'):
                label = '+' if label=='＋' else '−'
            if not label and not art and not option(widget,'command'):
                return None
            tabs = getattr(strip,'buttons',None)
            if isinstance(tabs,dict) and hasattr(strip,'selected'):
                role = 'segment'
                selected = tabs.get(strip.selected) is widget
            return dict(node, id=self.key(widget, 'click'), type='button', role=role, label=label, hint=hint, disabled=disabled(widget), image=art, active=selected,
                        binding=self.button_keys.get(identifier),
                        keyhint=getattr(widget, '_review_key', ''))
        if isinstance(widget, (tk.Checkbutton, tk.Radiobutton, ttk.Checkbutton, ttk.Radiobutton)):
            name = option(widget, 'variable')
            raw=widget.getvar(name) if name else ''
            value = str(int(raw)) if isinstance(raw,bool) else str(raw)
            checked = value == str(option(widget, 'value') if isinstance(widget,(tk.Radiobutton,ttk.Radiobutton)) else option(widget,'onvalue','1'))
            role = 'radio' if isinstance(widget,(tk.Radiobutton,ttk.Radiobutton)) else 'switch'
            return dict(node, id=self.key(widget, 'click'), type='toggle', role=role, value=checked, keyhint=getattr(widget,'_review_key',''), disabled=disabled(widget))
        if isinstance(widget, (tk.Menubutton, ttk.Menubutton)):
            menu = widget.nametowidget(str(option(widget, 'menu')))
            return dict(node, id=self.key(widget, 'menu'), type='menu', options=self.menu_rows(menu), disabled=disabled(widget))
        if isinstance(widget, ttk.Combobox):
            return dict(node, id=self.key(widget, 'set', 'key'), type='choice', value=widget.get(),
                        options=list(widget['values']), displayOptions=[tr(v) for v in widget['values']], disabled=disabled(widget))
        if isinstance(widget, (tk.Entry, ttk.Entry, tk.Spinbox, ttk.Spinbox)):
            prompts = {str(getattr(self.app,'_building_query',None)):'搜索建筑或 X 坐标',
                       str(getattr(self.app,'_arena_search',None)):'搜索名称'}
            return dict(node, id=self.key(widget, 'set', 'key'), type='entry', value=widget.get(),
                        hint=tr(prompts.get(str(option(widget,'textvariable')),'')),
                        disabled=disabled(widget), readonly=str(option(widget, 'state')) == 'readonly',
                        masked=bool(option(widget, 'show')))
        if isinstance(widget, (tk.Scale, ttk.Scale)):
            return dict(node, id=self.key(widget, 'set'), type='range', minimum=float(option(widget, 'from')),
                        maximum=float(option(widget, 'to')), step=max(.01, float(option(widget, 'resolution', .01))),
                        value=widget.get(), disabled=disabled(widget))
        if isinstance(widget, ttk.Progressbar):
            value = widget.getvar(widget['variable']) if widget['variable'] else widget['value']
            return dict(node, type='meter', bands=[(float(value) / max(1., float(widget['maximum'])), '')])
        if isinstance(widget, ttk.Treeview):
            return self.tree(widget, node)
        if isinstance(widget, tk.Listbox):
            rows = [[str(i), str(value)] for i, value in enumerate(widget.get(0, 'end'))]
            return dict(node, id=self.key(widget, 'select', 'key'), type='list', rows=rows,
                        value=[str(i) for i in widget.curselection()])
        if isinstance(widget, tk.Text) and disabled(widget):
            # Guides contain numerous immutable images. Cache by Tk PhotoImage name,
            # with a small bound independent of how many chapters are visited.
            # Preserve embedded illustrations and anchors in the user guide.
            spans=[]
            for kind,value,index in widget.dump('1.0','end-1c',text=True,image=True,window=True):
                tags=widget.tag_names(index)
                if kind=='image':
                    name=widget.image_cget(value,'image')
                    if name not in self._articles:
                        self._articles[name]=self.image(name)
                        if len(self._articles)>12:
                            self._articles.popitem(last=False)
                    self._articles.move_to_end(name)
                    spans.append(dict(image=self._articles[name],index=index))
                elif kind=='window' and value:
                    spans.append(dict(child=self.node(widget.nametowidget(value))))
                else:
                    link=any(k in tags for k in ('link','figure_link'))
                    spans.append(dict(text=value,tags=tags,link=link,index=index))
            return dict(node,type='article',id=self.key(widget,'link'),spans=spans)
        if isinstance(widget, tk.Text):
            text = widget.get('1.0', 'end-1c')
            return dict(node, id=self.key(widget, 'set', 'key'), type='text', value=text, disabled=disabled(widget))
        if isinstance(widget, (tk.Label, ttk.Label)):
            image = self.image(option(widget, 'image')) if not label else ''
            release = widget.bind('<ButtonRelease-1>')
            commands = ('release',) if release else ('click',) if widget.bind('<Button-1>') else ()
            if image and commands and any(isinstance(s,tk.Entry) and str(option(s,'textvariable')) in (
                    str(getattr(self.app,'_arena_search',None)),str(getattr(self.app,'_building_query',None)))
                    for s in widget.master.winfo_children()):
                node.update(role='searchFocus', hint=tr('搜索'))
            if commands and not label and image and not node.get('hint'):
                node['hint'] = next((caption(c) for c in widget.master.winfo_children()
                                     if isinstance(c,tk.Label) and caption(c)),tr('详情'))
            return dict(node, id=self.key(widget, *commands), type='button' if commands else 'label',
                        image=image, release=bool(release)) if label or image else None
        if isinstance(widget, ttk.Notebook):
            tabs = [(str(tab), str(widget.tab(tab, 'text'))) for tab in widget.tabs()]
            selected = widget.select()
            return dict(node, type='notebook', id=self.key(widget, 'select'), options=tabs, value=selected,
                        children=self.form(widget.nametowidget(selected)) if selected else [])
        if isinstance(widget, RoundedRow):
            return dict(node, type='group', row=False, children=self.form(widget.content))
        if isinstance(widget, tk.Canvas) and self.app:
            # These virtual canvases have no useful pixel extent in the headless
            # model. Deliver the records behind them, including the selected row.
            if type(widget).__name__=='ArchiveList':
                if getattr(widget,'_web_records',None)!=widget._rows:
                    widget._web_records=widget._rows
                    widget._web_revision=getattr(widget,'_web_revision',0)+1
                return dict(node,type='list',role='archiveList',id=self.key(widget,'pick','key'),
                            rows=[dict(id=f'{widget._web_revision}/{i}',values=[str(row['name']),str(row.get('secondary') or row.get('direction') or '')])
                                  for i,row in enumerate(widget._rows)],
                            value=[f'{widget._web_revision}/{i}' for i in widget.curselection()])
            if type(widget).__name__=='ArchiveSheet':
                title,subtitle,metrics,groups=widget.data or ('尚无记录','',(),())
                return dict(node,type='report',report=dict(title=tr(str(title)),subtitle=tr(str(subtitle)),
                            metrics=[[tr(str(k)),tr(str(v)),color] for k,v,color in metrics],
                            groups=[[tr(str(k)),tr(str(v))] for k,v in groups]))
            wheel=self.app._crownwatch_ui.wheel_editor
            if widget is wheel.list:
                return dict(node,type='list',role='wheelList',id=self.key(widget,'pick','key'),
                            rows=[[str(i),str(title)] for i,title in enumerate(widget.names)],
                            value=[str(i) for i in widget.curselection()])
            if widget is wheel.wheel:
                return dict(node,type='wheel',id=self.key(widget,'slot'),value=wheel.selected,
                            slots=[tr(self.app._radial_catalog[k].label) if k else tr('空位')
                                   for k in wheel.draft['slots']])
        if isinstance(widget, tk.Canvas):
            return self.canvas(widget, node)
        if isinstance(widget, (tk.Frame, ttk.Frame, tk.LabelFrame, ttk.LabelFrame, tk.PanedWindow, ttk.Panedwindow)):
            nested = self.form(widget)
            packed = widget.pack_slaves()
            horizontal = bool(packed and any(child.pack_info()['side'] in ('left', 'right') for child in packed))
            columns = [int(child.grid_info()['column']) for child in widget.grid_slaves()]
            role = 'panel' if type(widget).__name__=='Panel' else 'tabs' if type(widget).__name__=='Tabs' else ''
            if not role and nested and all(child.get('role')=='segment' for child in nested):
                role='choices'
            return dict(node, type='group',role=role, row=isinstance(widget, Flow) or horizontal or len(set(columns)) > 1,
                        children=nested) if nested else None
        return None

    @staticmethod
    def describe_fields(node, title, kind, language):
        # Keep accessible names when a panel is reflowed or detached.
        if node['type']=='entry' and kind in ('manual','controller'):
            node['hint'] = tr('搜索') if kind=='manual' else (
                'Search actions or shortcuts' if language=='en' else '搜索功能或快捷键')
        if node['type']=='menu' and kind in ('audio','workspace','layout','gallery','styles'):
            node['role']='volume' if kind=='audio' and node['label'].endswith('%') else 'dropdown'
            node['accessibleName']=title
        if node['type'] in ('entry','range','canvas','choice','text'):
            node['accessibleName']=node.get('hint') or node['label'] or title
        if node.get('role')=='panel' and node.get('children'):
            title=next((item['label'] for item in node['children'][0].get('children',[]) if item['label']),title)
        context=title
        for child in node.get('children',()):
            if child['type']=='label' and child['label'] and child['label']!='+':
                context=child['label']
            NativeView.describe_fields(child,context,kind,language)

    def tree(self, widget, node):
        rows = []
        columns = [str(widget.heading(col, 'text')) for col in widget['columns']]
        if 'tree' in widget['show']:
            columns.insert(0, str(widget.heading('#0', 'text')))

        def visit(parent='', depth=0):
            for key in widget.get_children(parent):
                item = widget.item(key)
                labels = [str(value) for value in item['values']]
                if 'tree' in widget['show'] or item['text']:
                    labels.insert(0, ('　' * depth) + str(item['text']))
                image = self.image(item['image'][0]) if item['image'] else ''
                rows.append(dict(id=key, values=labels, image=image, branch=bool(widget.get_children(key)), expanded=bool(item['open'])))
                if item['open']:
                    visit(key, depth + 1)

        visit()
        return dict(node, type='tree', id=self.key(widget, 'select', 'open', 'key', 'sort'), columns=columns, rows=rows,
                    value=list(widget.selection()))

    def menu_rows(self, menu):
        if menu.index('end') is None:
            return []
        return [[i, tr(str(menu.entrycget(i, 'label')))] for i in range(menu.index('end') + 1)
                if menu.type(i) in ('command', 'checkbutton', 'radiobutton') and menu.entrycget(i, 'state') != 'disabled']

    def image(self, name):
        if not name:
            return ''
        name = str(name)
        try:
            data = self.root.tk.call(name, 'data', '-format', 'png')
        except tk.TclError:
            return ''
        if not isinstance(data, bytes) or len(data) > 6_000_000:
            return ''
        key = (name, data)
        if key not in self.images:
            self.images[key] = 'data:image/png;base64,' + b64encode(data).decode('ascii')
            if len(self.images) > 96:
                self.images.popitem(last=False)
        self.images.move_to_end(key)
        return self.images[key]

    def workspace_list(self, editor, widget, node):
        board = widget is editor.board
        group = editor.page if board else editor.group
        items=[]
        if board:
            for row in editor.draft['pages'][group]['blocks']:
                key = row['id']
                spec=editor.specs[group][key]
                captions=[tr(g.captions[x]) for g in editor.workspace.groups.values()
                          if g.page==group and g.block==key for x in editor.draft['groups'][g.key]]
                items.append(dict(key=key,title=tr(spec[2]),accent=spec[4],count=len(captions),
                                  detail=captions[:2],lane=row['lane'],span=row['span']))
        elif group:
            labels=editor.workspace.groups[group].captions
            items=[dict(key=key,title=tr(labels[key])) for key in editor.draft['groups'][group]]
        return dict(node,type='workspace',role='board' if board else 'items',group=group,
                    id=self.key(widget,'arrange'),items=items,value=editor.selected if board else editor.item,
                    lanes=editor.draft['pages'][editor.page]['columns'] if board else 1,
                    label=tr('无可排序按钮') if not items else '')

    def canvas(self, widget, node):
        editor = getattr(widget.winfo_toplevel(), '_workspace_editor', None)
        if editor and widget in (editor.board,editor.items):
            return self.workspace_list(editor,widget,node)
        window_nodes, shapes = [], []
        locator = type(widget).__name__=='BuildingLocations' or widget is getattr(self.app,'_arena_map',None)
        width, height = widget.winfo_width(), widget.winfo_height()
        ui = getattr(self.app, '_crownwatch_ui', None)
        preview = ''
        if ui:
            page = ui.pages['overlays']
            if widget is page.card_canvas:
                preview = 'hud'
            elif widget is page.map_canvas:
                preview = 'navigation'
            elif widget is page.intelligence_preview.canvas:
                preview = 'intelligence'
            if preview:
                signature = page.intelligence_preview.signature if preview=='intelligence' else getattr(widget,'_review_signature',None)
                if signature:
                    width,height = signature[:2]
        hover = bool(widget.bind('<Enter>') or widget.bind('<Motion>'))
        clickable = bool(widget.bind('<Button-1>') or widget.bind('<ButtonPress-1>') or widget.bind('<Double-Button-1>'))
        if preview and preview != 'intelligence' and signature and getattr(widget,'_web_cache', (None,))[0] == signature:
            self.key(widget, 'pointer', 'key')
            return widget._web_cache[1]
        for item in widget.find_all():
            kind = widget.type(item)
            if widget.itemcget(item, 'state') == 'hidden':
                continue
            if kind == 'window':
                target = widget.itemcget(item, 'window')
                if target and (child := self.node(widget.nametowidget(target))) is not None:
                    window_nodes.append(child)
                continue
            if kind not in ('line', 'rectangle', 'oval', 'polygon', 'text', 'image', 'arc'):
                continue
            settings = widget.itemconfigure(item)
            shape = {key: str(settings[key][-1]) for key in ('fill', 'outline', 'width', 'text', 'anchor',
                                                             'font', 'start', 'extent', 'dash') if key in settings}
            if kind=='rectangle' and 'stipple' in settings:
                shape['stipple']=str(settings['stipple'][-1])
            if kind=='text':
                if locator and widget.coords(item)[1]>=30:shape['fill']='#c6d7ed'
                try:
                    parts = dict(zip(*[iter(widget.tk.call('font','actual',shape['font']))]*2))
                    size = int(parts['-size'])
                    shape['px'] = abs(size) if size < 0 else widget.winfo_fpixels(f'{size}p')
                    shape['face'] = str(parts['-family'])
                except (tk.TclError,ValueError,KeyError):
                    pass
            if kind == 'image':
                shape['image'] = self.image(widget.itemcget(item, 'image'))
            shapes.append(dict(shape, kind=kind, coordinates=widget.coords(item)))
        if window_nodes:
            return dict(node, type='group', row=False, children=window_nodes)
        content = any(shape['kind'] in ('text', 'image') for shape in shapes)
        if (not shapes and not clickable) or (not clickable and not content and width<16):
            return None
        if widget.bind('<MouseWheel>'):
            self.key(widget,'key','pointer','scroll')
        data = dict(node, type='canvas', preview=preview, hover=hover, id=self.key(widget, *(('pointer', 'key') if clickable or hover else ())),
                    width=max(1,width), height=max(1,height),
                    background=str(widget['bg']), offset=[widget.canvasx(0), widget.canvasy(0)],
                    scroll=bool(widget.bind('<MouseWheel>')),
                    clickable=clickable, shapes=shapes)
        if data['scroll']:
            self.key(widget,'key','pointer','scroll')
        if preview and preview != 'intelligence':
            widget._web_cache = signature, data
        return data

    def act(self, identifier, action, value):
        entry = self.routes.get(identifier)
        if not entry or action not in entry[1]:
            return False
        widget = entry[0]
        if self.button_keys.get(identifier)=='day_night_pause' and getattr(self.app,'_workshop_states',{}).get('DIR_DAY_NIGHT_TOGGLE') is None:
            return False
        if not widget.winfo_exists() or (disabled(widget) and action!='link'):
            return False
        if action=='set' and getattr(widget, '_web_display', None) is not None:
            return widget._web_display.change_display(value)
        if action=='arrange':
            from copy import deepcopy
            from crownwatch_ui.workspace_model import move_block, move_item
            editor=getattr(widget.winfo_toplevel(),'_workspace_editor',None)
            if not editor or not isinstance(value,dict):
                return False
            board=widget is editor.board
            group=editor.page if board else editor.group
            if not group or value.get('group')!=group:
                return False
            key=value.get('key')
            before=value.get('before')
            draft=deepcopy(editor.draft)
            keys=[b['id'] for b in draft['pages'][group]['blocks']] if board else draft['groups'][group]
            if key not in keys or (before is not None and before not in keys):
                return False
            if board:
                if editor.selected!=key:
                    editor.selected=key
                    editor.item=editor.group=None
                if 'before' in value:
                    move_block(draft,group,key,before,value.get('lane'))
                editor.refresh_inspector()
            else:
                editor.item=key
                if 'before' in value:
                    move_item(draft,group,key,before)
                editor.draw_items()
            editor.change(draft)
            editor.queue_draw()
            return True
        if action=='link':
            if not isinstance(value,str) or len(value)>26 or not set(value)<=(set('0123456789.')):
                return False
            if not any(k in widget.tag_names(value) for k in ('link','figure_link')):
                return False
            widget.see(value)
            widget.update_idletasks()
            box=widget.bbox(value)
            if not box:
                return False
            widget.event_generate('<Motion>',x=box[0]+1,y=box[1]+1)
            widget.event_generate('<Button-1>',x=box[0]+1,y=box[1]+1)
        elif action=='slot':
            if type(value) is not int or not 0<=value<8:
                return False
            editor=self.app._crownwatch_ui.wheel_editor
            editor.selected=value
            editor.redraw()
        elif action=='pick':
            if type(widget).__name__=='ArchiveList':
                revision,_,value=str(value).partition('/')
                if revision!=str(widget._web_revision) or widget._web_records!=widget._rows:
                    return False
            if not isinstance(value,str) or len(value)>8 or not value.isdecimal() or int(value)>=widget.size():
                return False
            widget.selection_set(int(value))
        elif action=='release':
            widget.event_generate('<ButtonRelease-1>', when='tail')
        elif action == 'click':
            if hasattr(widget, 'invoke'):
                widget.invoke()
            else:
                widget.event_generate('<Button-1>', when='tail')
        elif action == 'set':
            if isinstance(widget, SpeedSlider):
                if type(value) not in (int, float) or not math.isfinite(value):
                    return False
                widget.select(value, immediate=True)
            elif isinstance(widget, (tk.Scale, ttk.Scale)):
                if type(value) not in (int, float) or not math.isfinite(value):
                    return False
                widget.set(value)
            elif not isinstance(value, str) or len(value) > 32768 or str(option(widget, 'state')) == 'readonly' and not isinstance(widget, ttk.Combobox):
                return False
            elif isinstance(widget, ttk.Combobox):
                if value not in tuple(widget['values']):
                    return False
                widget.set(value)
                widget.event_generate('<<ComboboxSelected>>', when='tail')
            elif isinstance(widget, tk.Text):
                widget.delete('1.0', 'end')
                widget.insert('1.0', value)
            else:
                widget.delete(0, 'end')
                widget.insert(0, value)
        elif action == 'select':
            if not isinstance(value, str):
                return False
            if isinstance(widget, ttk.Treeview) and widget.exists(value):
                widget.focus(value)
                widget.selection_set(value)
            elif isinstance(widget, ttk.Notebook) and value in widget.tabs():
                widget.select(value)
            elif isinstance(widget, tk.Listbox) and value.isdecimal() and int(value) < widget.size():
                widget.selection_clear(0, 'end')
                widget.selection_set(int(value))
                widget.event_generate('<<ListboxSelect>>', when='tail')
            else:
                return False
        elif action == 'open':
            if not isinstance(value, str) or not widget.exists(value):
                return False
            widget.item(value, open=not widget.item(value, 'open'))
        elif action == 'sort':
            column_ids = (['#0'] if 'tree' in widget['show'] else []) + list(widget['columns'])
            if type(value) is not int or not 0 <= value < len(column_ids):
                return False
            command = widget.heading(column_ids[value], 'command')
            if command:
                widget.tk.call(command)
        elif action == 'menu':
            menu = widget.nametowidget(str(widget['menu']))
            if type(value) is not int or value not in {row[0] for row in self.menu_rows(menu)}:
                return False
            menu.invoke(value)
        elif action == 'key':
            if value not in ('Control-y','Control-s','Control-Return','Return', 'Escape', 'Up', 'Down', 'Left', 'Right', 'Home', 'End', 'Delete', 'Control-z'):
                return False
            widget.focus_set()
            target=widget
            if value=='Control-z' and isinstance(widget,tk.Canvas) and not widget.bind('<Control-z>'):
                target=widget.winfo_toplevel()
            target.event_generate(f'<{value}>', when='tail')
        elif action=='scroll':
            if value not in (1,-1):
                return False
            widget.event_generate('<MouseWheel>',delta=120*value)
        elif action == 'pointer':
            if not isinstance(value, list) or len(value) != 3:
                return False
            event, x, y = value
            if event not in ('Enter','Leave','Motion','Button-1', 'B1-Motion', 'ButtonRelease-1') or not all(
                    type(axis) in (float, int) and 0 <= axis <= 1 for axis in (x, y)):
                return False
            if event in ('Enter','Leave') and self.app and widget is self.app._crownwatch_ui.pages['overlays'].card_canvas:
                self.app._crownwatch_ui.simulate_card_interaction(widget,event=='Enter')
                return True
            if event=='Button-1' and not widget.bind('<Button-1>') and widget.bind('<ButtonPress-1>'):
                event='ButtonPress-1'
            widget.event_generate(f'<{event}>', x=round(x * widget.winfo_width()),
                                  y=round(y * widget.winfo_height()), when='tail')
        return True
