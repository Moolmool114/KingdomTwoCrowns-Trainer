"""Small, data-only presentation models. All actions stay on the R165 Tk thread."""
from __future__ import annotations


def preview_data(ui):
    from crownwatch_ui.building_preview import gallery_sample, GALLERY_CASES
    from crownwatch_ui.intelligence_preview import FRONT, CONSTRUCTION, FACILITIES, ISLAND
    from ui_language import tr
    opts = ui.options()
    card = ui.samples[0]
    wall = card['durability']
    work = gallery_sample('work')['work']
    crew = gallery_sample('combined')['garrison']
    campaign = ui.owner._campaign_vars
    def case_data(key, label):
        sample = gallery_sample(key)
        condition = sample.get('durability',{})
        upgrade = sample.get('upgrade',{})
        return dict(label=tr(label),title=tr(condition.get('name',sample['anchor']['name'])),
                    hp=condition.get('hp'), max=condition.get('max_hp'),
                    work=sample.get('work',{}).get('percent'), price=upgrade.get('price'),
                    level=upgrade.get('label'), currency=upgrade.get('currency'),
                    state=upgrade.get('state'), crew=sample.get('garrison'),
                    hermits=[tr(n) for n in sample.get('hermit',{}).get('names',())])

    return dict(
        building=dict(title=tr(wall['name']), hp=wall['hp'], max=wall['max_hp'], work=work['percent'],
                      level=card['upgrade']['next'], price=card['upgrade']['amount'],
                      hermits=[tr(key) for key in card['hermit']['names']], crew=crew,
                      opacity=opts.opacity, fields=sorted(opts.fields), avoid=opts.hide_on_interact,
                      style=opts.appearance.style, material=opts.appearance.campaign_material(ui.theme),
                      cases={k:case_data(k,v) for k,v in GALLERY_CASES.items()}),
        intelligence=dict(front=FRONT['右侧'], jobs=CONSTRUCTION, facilities=FACILITIES,
                          markers=[(tr(n),x,c) for n,x,c in ISLAND['markers']], bounds=ISLAND['bounds'],
                          enemies=ISLAND['enemy_types'], camps=ISLAND['camp_counts'],
                          walls=list(ISLAND['front_walls'].values()), flags={k:v.get() for k,v in ui.owner.advisor_vars.items()},
                          campaign={k:v.get() for k,v in campaign.items()}, mode=ui.owner._campaign_mode_var.get()))


def command_rows(ui):
    from crownwatch_ui.command_palette import COMMANDS
    from ui_language import tr
    items = []
    for tab, page in ui.pages.items():
        for section, row in page.sections.items():
            title = row['title'].cget('text')
            items.append(dict(tab=tab, section=section, title=tr(title), kind='section'))
        for section, rows in ui.search_rows(page).items():
            for widget, text, _ in rows:
                if text.strip():
                    items.append(dict(tab=tab, section=section, title=tr(text.strip()), kind='field', widget=str(widget)))
    for key, (label, area, tab, section, panel, glyph, aliases) in COMMANDS.items():
        items.append(dict(tab=tab, section=section, title=tr(label), kind='command', command=key,
                          aliases=' '.join((area, aliases))))
    return items
