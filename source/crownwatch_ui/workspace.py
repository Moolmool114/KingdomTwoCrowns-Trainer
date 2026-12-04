"""Geometry-only customization of the existing native controls."""
from dataclasses import dataclass, field
import hashlib
import tkinter as tk

from ui_language import tr
from .detail_widgets import Flow, RoundedRow, caption_parts
from .workspace_model import clean, block_order, plan, WIDE


def descendants(parent):
    for child in parent.winfo_children():
        yield child
        yield from descendants(child)


def host(widget):
    return getattr(widget, '_rim', widget)


def source_caption(widget):
    return str(getattr(widget, '_workspace_caption', '') or
               getattr(widget, '_i18n_sources', {}).get('text', '') or
               (widget.cget('text') if 'text' in widget.keys() else ''))


@dataclass
class Group:
    key: str
    page: str
    block: str
    title: str
    kind: str
    parent: object
    items: dict
    captions: dict
    options: dict = field(default_factory=dict)
    anchor: object = None

    def apply(self, order):
        order = [key for key in order if key in self.items]
        if self.kind == 'flow':
            if self.parent.controls == [self.items[key] for key in order]:
                return
            self.parent.controls[:] = [self.items[key] for key in order]
            self.parent.last_layout = None
            self.parent.layout()
        elif self.kind == 'pack':
            active = [key for key in order if host(self.items[key]).winfo_manager() == 'pack']
            mapped = {host(self.items[key]): key for key in active}
            if active == [mapped[widget] for widget in self.parent.pack_slaves() if widget in mapped]:
                return
            current_options = {key: host(self.items[key]).pack_info() for key in active}
            # Preserve role-specific and game-controlled visibility.
            for key in active:
                host(self.items[key]).pack_forget()
            anchor = self.anchor if self.anchor is not None and self.anchor.winfo_manager() == 'pack' else None
            for key in active:
                options = dict(current_options[key])
                if anchor is not None:
                    options['before'] = anchor
                host(self.items[key]).pack(**options)
        elif self.kind == 'grid':
            active = [key for key in order if host(self.items[key]).winfo_manager() == 'grid']
            positions = sorted((self.options[key] for key in active), key=lambda row: (int(row['row']), int(row['column'])))
            if all(tuple(int(host(self.items[key]).grid_info()[axis]) for axis in ('row','column')) ==
                   (int(position['row']),int(position['column'])) for key,position in zip(active,positions)):
                return
            for key, position in zip(active, positions):
                host(self.items[key]).grid_configure(row=position['row'], column=position['column'])


class Workspace:
    def __init__(self, ui, preferences):
        self.ui = ui
        self.pages = {key: tuple(page.sections) for key, page in ui.pages.items()}
        self.groups = {}
        self.window = None
        self.registered = False
        self.variables = {str(value): name for name, value in vars(ui.owner).items() if isinstance(value, tk.Variable)}
        for name in ('advisor_vars', '_campaign_vars', 'minimap_categories'):
            self.variables.update({str(value): name+'.'+key for key, value in getattr(ui.owner, name, {}).items()})
        self.features = {id(data['row']): key for key, data in ui.owner.cheat_widgets.items() if isinstance(data['row'], RoundedRow)}
        self.buttons = {id(data['button']): key for key, data in ui.owner.cheat_widgets.items()}
        self.raw_profile = preferences.get('ui_workspace')
        self.profile = clean(self.raw_profile, self.pages)
        self.defaults = clean(None, self.pages)
        if isinstance(self.raw_profile, dict) and isinstance(self.raw_profile.get('groups'), dict) and self.raw_profile['groups']:
            self.ensure_registry()
        self.apply_orders()

    def ensure_registry(self):
        if self.registered:
            return
        self.register()
        known = {key: tuple(group.items) for key, group in self.groups.items()}
        raw = dict(self.profile, groups=self.raw_profile.get('groups', {}) if isinstance(self.raw_profile, dict) else {})
        self.profile = clean(raw, self.pages, known)
        self.defaults = clean(None, self.pages, known)
        self.registered = True
        self.specialist_groups = tuple(group for group in self.groups.values() if
            any(key in group.items for key in ('feature:pike_durability','feature:ninja_durability','feature:berserker_durability')))

    def refresh_specialist(self):
        if self.registered:
            for group in self.specialist_groups:
                group.apply(self.profile['groups'][group.key])

    def identity(self, widget):
        if id(widget) in self.features:
            return 'feature:'+self.features[id(widget)]
        if id(widget) in self.buttons:
            return 'button:'+self.buttons[id(widget)]
        source = getattr(widget, '_i18n_sources', {})
        variable = getattr(widget, '_workspace_variable', None)
        if variable is None:
            for option in ('variable', 'textvariable'):
                if option in widget.keys():
                    candidate = source.get(option, widget.cget(option))
                    if candidate:
                        variable = candidate
                        break
        canonical = self.variables.get(str(variable))
        if canonical:
            value = str(widget.cget('value')) if isinstance(widget, tk.Radiobutton) else ''
            return 'variable:'+canonical+(':'+value if value else '')
        caption = source_caption(widget)
        return 'action:'+hashlib.sha256(caption.encode('utf-8')).hexdigest()[:16]

    def caption(self, widget):
        key = self.features.get(id(widget)) or self.buttons.get(id(widget))
        if key:
            data = self.ui.owner.cheat_widgets[key]
            return caption_parts(data['cheat']['name'])[1]
        return caption_parts(source_caption(widget))[1] or tr('按钮')

    def add_group(self, page, block, kind, parent, widgets, title, *, anchor=None, options=None):
        if len(widgets) < 2:
            return
        items, captions = {}, {}
        for widget in widgets:
            key = self.identity(widget)
            suffix = 2
            original = key
            while key in items:
                key = original+':'+str(suffix)
                suffix += 1
            items[key] = widget
            captions[key] = self.caption(widget)
        signature = hashlib.sha256('\n'.join(sorted(items)).encode('utf-8')).hexdigest()[:12]
        key = page+'/'+block+'/'+kind+'/'+signature
        if key in self.groups:
            return
        keyed_options = {key: dict(options.get(host(widget), {})) for key, widget in items.items()} if options else {}
        self.groups[key] = Group(key, page, block, title, kind, parent, items, captions, keyed_options, anchor)

    def register(self):
        button_types = (tk.Button, tk.Checkbutton, tk.Radiobutton, tk.Menubutton)
        for page_key, page in self.ui.pages.items():
            for block, row in page.sections.items():
                panel = row['panel']
                widgets = list(descendants(panel))
                flow_hosts = set()
                for flow in (widget for widget in widgets if isinstance(widget, Flow)):
                    controls = [widget for widget in flow.controls if isinstance(widget, button_types)]
                    if len(controls) == len(flow.controls):
                        title = getattr(flow, '_workspace_title', '') or self.nearby_title(flow) or '按钮'
                        self.add_group(page_key, block, 'flow', flow, controls, title)
                        flow_hosts.update(host(widget) for widget in controls)
                parents = [panel]+[widget for widget in widgets if isinstance(widget, tk.Frame) and not isinstance(widget, Flow)]
                lookup = {host(widget): widget for widget in widgets if isinstance(widget, button_types)}
                for parent in parents:
                    packed = list(parent.pack_slaves())
                    # Complete feature rows retain their labels, icons and native action button.
                    features = [widget for widget in parent.winfo_children() if isinstance(widget, RoundedRow) and id(widget) in self.features]
                    if len(features) >= 2:
                        indices = [packed.index(widget) for widget in features if widget in packed]
                        anchor = packed[max(indices)+1] if indices and max(indices)+1 < len(packed) else None
                        options = {widget: widget.pack_info() if widget.winfo_manager() == 'pack' else dict(fill='x', pady=3) for widget in features}
                        self.add_group(page_key, block, 'pack', parent, features, '功能栏', anchor=anchor, options=options)
                    # Button rows only: fields and descriptive labels keep their relationship.
                    native = [lookup[item] for item in packed if item in lookup and item not in flow_hosts]
                    if len(native) == len(packed) and len(native) >= 2 and len({host(item).pack_info()['side'] for item in native}) == 1:
                        self.add_group(page_key, block, 'pack', parent, native, self.nearby_title(parent) or '按钮',
                                       options={host(item): host(item).pack_info() for item in native})
                    gridded = list(parent.grid_slaves())
                    native = [lookup[item] for item in gridded if item in lookup and item not in flow_hosts]
                    if len(native) == len(gridded) and len(native) >= 2:
                        native.sort(key=lambda item: (int(host(item).grid_info()['row']), int(host(item).grid_info()['column'])))
                        options = {host(item): host(item).grid_info() for item in native}
                        if all(int(value['rowspan']) == 1 and int(value['columnspan']) == 1 for value in options.values()):
                            self.add_group(page_key, block, 'grid', parent, native, self.nearby_title(parent) or '按钮', options=options)

    @staticmethod
    def nearby_title(widget):
        parent = widget.master
        siblings = parent.winfo_children()
        try:
            index = siblings.index(widget)
        except ValueError:
            return ''
        for sibling in reversed(siblings[:index]):
            if isinstance(sibling, tk.Frame):
                labels = [child for child in sibling.winfo_children() if isinstance(child, tk.Label) and source_caption(child)]
                if labels:
                    return caption_parts(source_caption(labels[0]))[1]
        return ''

    def apply_orders(self, page_key=None):
        for key, page in self.ui.pages.items():
            if page_key is not None and key != page_key:
                continue
            order = block_order(self.profile, key)
            if tuple(page.sections) != order:
                page.sections = {name: page.sections[name] for name in order}
                page.links.controls[:] = [page.section_links[name][0] for name in page.sections]
                page.links.last_layout = None
                page.links.layout()
        for key, group in self.groups.items():
            if page_key is None or group.page == page_key:
                group.apply(self.profile['groups'][key])

    def positions(self, page, heights):
        width = max(1, self.ui.viewport.winfo_width())
        config = self.profile['pages'][page.key]
        minimums = {key: 950 if key in WIDE else 420 for key in page.sections}
        positions, extent, columns = plan(config['blocks'], width, config['columns'], heights, minimums=minimums)
        page._workspace_columns = columns
        return positions, extent

    def save(self, value):
        self.ensure_registry()
        value = clean(value, self.pages, {key: tuple(group.items) for key, group in self.groups.items()})
        preferences = self.ui.owner._load_user_preferences()
        stored = dict(schema=value['schema'], pages={key: row for key, row in value['pages'].items()
                      if row != self.defaults['pages'][key]},
                      groups={key: order for key, order in value['groups'].items() if order != self.defaults['groups'][key]})
        preferences['ui_workspace'] = stored
        if self.ui.owner._save_user_preferences(preferences) is False:
            raise OSError('layout_preferences_not_saved')
        self.ui.cancel_thumb_drag()
        self.ui.motion.settle()
        self.profile = value
        self.raw_profile = stored
        self.apply_orders()
        for page in self.ui.pages.values():
            page.scroll_y = 0.
            self.ui.arrange_sections(page)
        self.ui.index_override = ''
        self.ui.scroll_to(0)
        self.ui.queue_view()
        self.ui.queue_previews()

    def edit(self):
        self.ensure_registry()
        if self.window is not None and not self.window.closed:
            from .window_registry import show_page
            show_page(self.window.top)
            return self.window
        from .workspace_editor import Editor
        self.window = Editor(self)
        return self.window
