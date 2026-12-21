"""Local display translation. Game identifiers, settings and typed text stay canonical.

English adapters are installed only while English is selected. Chinese uses the
original Tk methods. No timer, worker, network request or game read is added.
"""
from functools import lru_cache
from pathlib import Path
import ctypes,json,os,re,sys,weakref
import cwmodel as tk
from cwmodel import ttk,messagebox
from cwmodel import font as tkfont

LANGUAGES=('zh','en')
_locale='zh';_catalog=None;_phrases=None;_patterns=();_originals={}
_root=None;_bindings={};_missing=set();_busy=False
CJK=re.compile('[\u3400-\u9fff]')
_TEXT_WIDGETS=(tk.Label,tk.Button,tk.Checkbutton,tk.Radiobutton,tk.Menubutton,tk.Message,tk.LabelFrame,
               ttk.Label,ttk.Button,ttk.Checkbutton,ttk.Radiobutton,ttk.Menubutton,ttk.LabelFrame)

def current_language():return _locale

def _load():
    global _catalog,_phrases,_patterns
    if _catalog is not None:return
    base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))
    data=json.loads((base/'assets/locales/en.json').read_text(encoding='utf-8'))
    _catalog=data['exact']
    phrases=data.get('phrases',{})
    _phrases=(re.compile('|'.join(re.escape(key) for key in sorted(phrases,key=len,reverse=True))),phrases) if phrases else None
    rows=[]
    for source,target in data.get('templates',{}).items():
        tokens=re.split(r'(\{\d+\})',source);regex='';count=0
        for token in tokens:
            if re.fullmatch(r'\{\d+\}',token):regex+='(.+?)';count+=1
            else:regex+=re.escape(token)
        rows.append((tokens[0],re.compile('^'+regex+'$',re.S),target,count))
    _patterns=tuple(sorted(rows,key=lambda row:len(row[0]),reverse=True))

@lru_cache(maxsize=4096)
def _english(text):
    if not CJK.search(text):return text
    _load()
    if text in _catalog:return _catalog[text]
    for prefix,pattern,target,count in _patterns:
        if prefix and not text.startswith(prefix):continue
        match=pattern.fullmatch(text)
        if match:return target.format(*(_english(value) for value in match.groups()))
    value=text
    if _phrases:
        pattern,words=_phrases
        value=pattern.sub(lambda match:words[match.group()],value)
    value=re.sub(r'(\d+)人',r'\1 recruits',value)
    value=re.sub(r'(?<![\u3400-\u9fff])(弓|锤)(?=\s*[\d?—])',lambda m:'Bows' if m[1]=='弓' else 'Hammers',value)
    value=re.sub(r'(?<![\u3400-\u9fff])(途|待|装)(?=\d)',lambda m:{'途':'In ','待':'Wait ','装':'Load '}[m[1]],value)
    if CJK.search(value) and len(_missing)<2048:_missing.add(text)
    return value

def tr(text):
    return _english(text) if _locale=='en' and isinstance(text,str) else text

def missing_translations():return tuple(sorted(_missing))

def _watch_widget(widget,binding):
    name=binding['source'];binding['widgets'].add(widget)
    if not widget.tk.call('winfo','exists',widget._w):
        pending=getattr(widget,'_i18n_pending',None)
        if pending is None:pending=widget._i18n_pending=[]
        if binding not in pending:pending.append(binding)
        return
    watched=getattr(widget,'_i18n_watched',None)
    if watched is None:watched=widget._i18n_watched=set()
    if name in watched:return
    watched.add(name)
    def cleanup(event):
        if event.widget is not widget:return
        binding['widgets'].discard(widget)
        if binding['widgets']:return
        root=binding['root']
        try:root.tk.call('trace','remove','variable',name,'write',binding['command']);root.deletecommand(binding['command'])
        except tk.TclError:pass
        try:binding['proxy'].trace_remove('write',binding['proxy_trace'])
        except tk.TclError:pass
        _bindings.pop(name,None)
    widget.bind('<Destroy>',cleanup,add='+')

def _widget_init(widget,*args,**kw):
    _originals['widget_init'](widget,*args,**kw)
    for binding in getattr(widget,'_i18n_pending',()):_watch_widget(widget,binding)
    widget._i18n_pending=[]

def _var_binding(widget,value):
    name=str(value)
    if not name:return value
    binding=_bindings.get(name)
    if binding:
        _watch_widget(widget,binding)
        return binding['proxy']
    root=widget._root();proxy=tk.StringVar(master=root);lock=[False]
    binding={'proxy':proxy,'root':root,'source':name,'widgets':weakref.WeakSet((widget,))}
    def display(*args):
        if lock[0]:return
        lock[0]=True
        try:proxy.set(tr(str(root.globalgetvar(name))))
        finally:lock[0]=False
    def canonical(*args):
        if lock[0]:return
        shown=proxy.get();old=str(root.globalgetvar(name))
        choices={key:value for owner in tuple(binding['widgets']) for key,value in getattr(owner,'_i18n_choices',{}).items()}
        value=choices.get(shown,old if shown==tr(old) else shown)
        lock[0]=True
        try:root.globalsetvar(name,value);proxy.set(tr(str(value)))
        finally:lock[0]=False
    command=root.register(display)
    root.tk.call('trace','add','variable',name,'write',command)
    proxy_trace=proxy.trace_add('write',canonical)
    binding.update(refresh=display,command=command,proxy_trace=proxy_trace)
    _bindings[name]=binding;display();_watch_widget(widget,binding)
    return proxy

def _options(widget,cnf,kw=None):
    original=_originals['options']
    if getattr(widget,'_i18n_exempt',False):return original(widget,cnf,kw)
    if isinstance(widget,tk.Canvas) and isinstance(cnf,dict) and kw is None:
        if 'text' in cnf:cnf=dict(cnf,text=tr(cnf['text']))
        return original(widget,cnf)
    merged=cnf if isinstance(cnf,dict) and kw is None else tk._cnfmerge((cnf,kw))
    if not isinstance(merged,dict):return original(widget,cnf,kw)
    if not any(key in merged for key in ('text','label','textvariable','values','title','filetypes')):
        return original(widget,cnf,kw)
    options=dict(merged)
    sources=getattr(widget,'_i18n_sources',None)
    if sources is None:sources=widget._i18n_sources={}
    for key in ('text','title'):
        if key in options:
            if isinstance(widget,_TEXT_WIDGETS):sources[key]=options[key]
            options[key]=tr(options[key])
    if 'label' in options:options['label']=tr(options['label'])
    if 'filetypes' in options:
        options['filetypes']=tuple((tr(row[0]),*row[1:]) for row in options['filetypes'])
    if 'values' in options and isinstance(widget,ttk.Combobox):
        values=options['values'];values=widget.tk.splitlist(values) if isinstance(values,str) else values
        widget._i18n_values=tuple(values)
        widget._i18n_choices={str(tr(str(value))):value for value in values}
        options['values']=tuple(tr(str(value)) for value in values)
    editable=isinstance(widget,(tk.Entry,ttk.Entry,tk.Spinbox)) and not isinstance(widget,ttk.Combobox)
    if 'textvariable' in options and not editable:
        raw=options['textvariable']
        if str(raw) not in {str(row['proxy']) for row in _bindings.values()}:
            sources['textvariable']=raw;options['textvariable']=_var_binding(widget,raw)
    return original(widget,options)

def _create(canvas,kind,args,kw):
    if kind!='text':return _originals['create'](canvas,kind,args,kw)
    options=dict(args[-1]) if args and isinstance(args[-1],dict) else {}
    options.update(kw)
    identifier=_originals['create'](canvas,kind,args,kw)
    if 'text' in options:
        texts=getattr(canvas,'_i18n_canvas',None)
        if texts is None:texts=canvas._i18n_canvas={}
        texts[identifier]=options['text']
    return identifier

def _itemconfigure(canvas,tag,cnf=None,**kw):
    options=dict(cnf) if isinstance(cnf,dict) else {};options.update(kw)
    if 'text' in options:
        texts=getattr(canvas,'_i18n_canvas',None)
        if texts is None:texts=canvas._i18n_canvas={}
        identifiers=(tag,) if isinstance(tag,int) else canvas.find_withtag(tag)
        for identifier in identifiers:texts[identifier]=options['text']
    return _originals['itemconfigure'](canvas,tag,cnf,**kw)

def _delete(canvas,*tags):
    texts=getattr(canvas,'_i18n_canvas',None)
    if texts:
        if 'all' in tags:texts.clear()
        else:
            for tag in tags:
                for identifier in ((tag,) if isinstance(tag,int) else canvas.find_withtag(tag)):
                    texts.pop(identifier,None)
    return _originals['delete'](canvas,*tags)

def _menu_add(menu,itemType,cnf=None,**kw):
    options=dict(cnf or {});options.update(kw)
    result=_originals['menu_add'](menu,itemType,options)
    if 'label' in options:
        labels=getattr(menu,'_i18n_labels',None)
        if labels is None:labels=menu._i18n_labels={}
        labels[menu.index('end')]=options['label']
    return result

def _menu_entryconfigure(menu,index,cnf=None,**kw):
    options=dict(cnf) if isinstance(cnf,dict) else {};options.update(kw)
    if 'label' in options:
        labels=getattr(menu,'_i18n_labels',None)
        if labels is None:labels=menu._i18n_labels={}
        labels[menu.index(index)]=options['label']
    return _originals['menu_entryconfigure'](menu,index,cnf,**kw)

def _title(window,string=None):
    if string is not None:window._i18n_title=string
    return _originals['title'](window,tr(string) if string is not None else None)

def _combo_get(widget):
    value=_originals['combo_get'](widget)
    return getattr(widget,'_i18n_choices',{}).get(value,value)

def _cget(widget,key):
    if key in ('text','textvariable') and key in getattr(widget,'_i18n_sources',{}):
        return widget._i18n_sources[key]
    if key=='values' and hasattr(widget,'_i18n_values'):return widget._i18n_values
    return _originals['cget'](widget,key)

def _show(title=None,message=None,_icon=None,_type=None,**options):
    if 'detail' in options:options['detail']=tr(options['detail'])
    return _originals['messagebox'](tr(title),tr(message),_icon,_type,**options)

def _measure(font,text,displayof=None):return _originals['measure'](font,tr(text),displayof)

def _heading(widget,column,option=None,**kw):
    if 'text' in kw:
        headings=getattr(widget,'_i18n_headings',None)
        if headings is None:headings=widget._i18n_headings={}
        headings[column]=kw['text']
        kw['text']=tr(kw['text'])
    return _originals['heading'](widget,column,option,**kw)

def _patch():
    if _originals:return
    _originals.update(options=tk.Misc._options,create=tk.Canvas._create,itemconfigure=tk.Canvas.itemconfigure,
        menu_add=tk.Menu.add,title=tk.Wm.wm_title,combo_get=ttk.Combobox.get,messagebox=messagebox._show,measure=tkfont.Font.measure,
        cget=tk.Misc.cget,getitem=tk.Misc.__getitem__,widget_init=tk.BaseWidget.__init__,delete=tk.Canvas.delete,
        menu_entryconfigure=tk.Menu.entryconfigure,heading=ttk.Treeview.heading)
    tk.BaseWidget.__init__=_widget_init
    tk.Misc._options=_options;tk.Canvas._create=_create
    tk.Canvas.itemconfigure=tk.Canvas.itemconfig=_itemconfigure
    tk.Menu.add=_menu_add;tk.Wm.wm_title=tk.Wm.title=_title
    tk.Menu.entryconfigure=tk.Menu.entryconfig=_menu_entryconfigure
    ttk.Combobox.get=_combo_get;messagebox._show=_show;tkfont.Font.measure=_measure
    tk.Misc.cget=tk.Misc.__getitem__=_cget
    tk.Canvas.delete=_delete
    ttk.Treeview.heading=_heading

def _unpatch():
    if not _originals:return
    tk.Misc._options=_originals['options'];tk.Canvas._create=_originals['create']
    tk.Canvas.itemconfigure=tk.Canvas.itemconfig=_originals['itemconfigure'];tk.Menu.add=_originals['menu_add']
    tk.Wm.wm_title=tk.Wm.title=_originals['title'];ttk.Combobox.get=_originals['combo_get']
    messagebox._show=_originals['messagebox'];tkfont.Font.measure=_originals['measure']
    tk.Misc.cget=_originals['cget'];tk.Misc.__getitem__=_originals['getitem']
    tk.BaseWidget.__init__=_originals['widget_init']
    tk.Canvas.delete=_originals['delete']
    tk.Menu.entryconfigure=tk.Menu.entryconfig=_originals['menu_entryconfigure']
    ttk.Treeview.heading=_originals['heading']
    _originals.clear()

def _refresh(widget,from_chinese=False):
    if getattr(widget,'_i18n_exempt',False):return
    if isinstance(widget,(tk.Tk,tk.Toplevel)):
        source=getattr(widget,'_i18n_title',None)
        if source is None or from_chinese:source=widget.title();widget._i18n_title=source
        _originals.get('title',tk.Wm.wm_title)(widget,tr(source))
    sources=getattr(widget,'_i18n_sources',None)
    if sources is None or from_chinese:
        previous=sources or {}
        sources=widget._i18n_sources={}
        if not isinstance(widget,(tk.Canvas,tk.Menu)):
            keys=widget.keys()
            for key in ('text','textvariable'):
                value=_originals.get('cget',tk.Misc.cget)(widget,key) if key in keys else None
                if key=='textvariable' and value:
                    binding=next((row for row in _bindings.values() if str(row['proxy'])==str(value)),None)
                    if binding:value=binding['source']
                if value:sources[key]=value
    if sources:
        options={key:value for key,value in sources.items() if key!='textvariable'}
        if 'textvariable' in sources:
            binding=_bindings.get(str(sources['textvariable']))
            options['textvariable']=binding['proxy'] if binding else sources['textvariable']
        if options:widget.configure(**options)
    if isinstance(widget,ttk.Combobox):
        values=getattr(widget,'_i18n_values',None)
        if values is None:values=widget.cget('values')
        widget.configure(values=values)
    if isinstance(widget,ttk.Treeview):
        headings=getattr(widget,'_i18n_headings',None)
        if headings is None or from_chinese:
            columns=widget.tk.splitlist(widget.cget('columns'))
            headings=widget._i18n_headings={column:widget.heading(column,'text') for column in columns}
        for column,source in headings.items():
            _originals.get('heading',ttk.Treeview.heading)(widget,column,text=tr(source))
    if isinstance(widget,tk.Menu):
        labels=getattr(widget,'_i18n_labels',None)
        if labels is None or from_chinese:
            labels=widget._i18n_labels={}
            end=widget.index('end')
            for index in range((end if end is not None else -1)+1):
                if widget.type(index)!='separator':labels[index]=widget.entrycget(index,'label')
        end=widget.index('end')
        for index,source in labels.items():
            if end is not None and index<=end and widget.type(index)!='separator':
                _originals.get('menu_entryconfigure',tk.Menu.entryconfigure)(widget,index,label=tr(source))
    if isinstance(widget,tk.Canvas):
        texts=getattr(widget,'_i18n_canvas',None)
        if texts is None or from_chinese:
            texts=widget._i18n_canvas={identifier:widget.itemcget(identifier,'text') for identifier in widget.find_all() if widget.type(identifier)=='text'}
        alive=set(widget.find_all())
        for identifier in list(texts):
            if identifier not in alive:texts.pop(identifier,None)
            else:_originals.get('itemconfigure',tk.Canvas.itemconfigure)(widget,identifier,text=tr(texts[identifier]))
        measurements=getattr(widget,'_measurements',None)
        if measurements is not None:measurements.clear()
        for key in ('_map_rich_runs','_map_totals_widths','_navigation_label_widths','_navigation_sized_widths'):
            cache=getattr(widget,key,None)
            if cache is not None:cache.clear()
        for key in ('_landmark_layout_key','_kingdom_footer_layout'):
            if hasattr(widget,key):setattr(widget,key,None)
        fragment=getattr(widget,'_kingdom_footer_fragment',None)
        if fragment:fragment['key']=None
    for child in widget.winfo_children():_refresh(child,from_chinese)
    refresh_layout = getattr(widget, 'request_text_layout', None)
    if refresh_layout is not None:
        refresh_layout()

def set_language(root,language,persist=False,owner=None):
    global _locale,_root,_busy
    if language not in LANGUAGES:raise ValueError('Unsupported UI language')
    if _busy:return
    _busy=True;_root=weakref.ref(root)
    try:
        previous=_locale;_locale=language
        if language=='en':_load();_patch()
        _refresh(root,from_chinese=previous=='zh')
        for row in tuple(_bindings.values()):
            try:row['refresh']()
            except tk.TclError:pass
        if language=='zh':_unpatch()
        if owner is not None:
            overlay=getattr(owner,'overlay',None)
            if overlay:overlay.hide()
            owner._hud_last_signature=None;owner._hud_content_due=0.;owner._hud_next_static_draw=0.
            if hasattr(owner,'_language_button'):owner._language_button.configure(text='中文' if language=='en' else 'English')
        if persist:
            from installation_profile import preferences_path
            destination=preferences_path()
            destination.parent.mkdir(parents=True,exist_ok=True)
            try:preferences=json.loads(destination.read_text(encoding='utf-8'))
            except (OSError,ValueError):preferences={}
            if not isinstance(preferences,dict):preferences={}
            preferences['ui_language']=language
            temporary=destination.with_suffix('.tmp')
            temporary.write_text(json.dumps(preferences,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(destination)
    finally:_busy=False

def bootstrap(root,args=None):
    values=list(sys.argv[1:] if args is None else args);language=None
    if '--lang' in values:
        index=values.index('--lang')
        if index+1<len(values) and values[index+1] in LANGUAGES:language=values[index+1]
    if language is None:
        try:
            from installation_profile import preferences_path
            saved=json.loads(preferences_path().read_text(encoding='utf-8'))
            if isinstance(saved,dict):language=saved.get('ui_language')
        except (OSError,ValueError):pass
    if language not in LANGUAGES:
        try:language='zh' if ctypes.windll.kernel32.GetUserDefaultUILanguage()&0x3ff==4 else 'en'
        except (AttributeError,OSError):language='zh'
    if language=='en' or current_language()!='zh':set_language(root,language)
    return language
