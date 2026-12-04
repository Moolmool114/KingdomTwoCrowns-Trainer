import tkinter as tk
import pytest

from hud_settings_ui import HudSettings
from ui_language import set_language


@pytest.mark.parametrize('language',['zh','en'])
def test_production_overlay_sections_bind_existing_settings_and_search(production_hud,language):
    app,ui=production_hud
    set_language(app.root,language)
    expected={
        'hud':(app.citizen_bar_enabled,app.upgrade_hint,app.hud_refresh_auto),
        'intelligence':(app.advisor_vars['frontline'],app.advisor_vars['construction']),
        'navigation':(app.map_master_enabled,app.information_enabled,app.information_background),
    }
    rows=ui.search_rows(ui.page)
    for section,variables in expected.items():
        for variable in variables:
            assert any(isinstance(widget,tk.Checkbutton) and str(widget.cget('variable'))==str(variable)
                       for widget,_,_ in rows[section]),(section,variable)
    index={str(widget.cget('variable')):(widget,caption) for widget,caption,_ in rows['navigation']
           if isinstance(widget,tk.Checkbutton)}
    target,caption=index[str(app.minimap_zero_level)]
    before=app.minimap_zero_level.get()
    ui.search.set(caption)
    ui.apply_search()
    assert any(section=='navigation' and widget is target for section,widget,_ in ui.search_matches)
    assert ui.search_excerpt.tag_ranges('match')
    assert app.minimap_zero_level.get()==before and not app.hooker.h_process
    assert 'supply' in ui.pages['general'].sections
    ui.search.set('')
    ui.apply_search()
    controls={str(widget.cget('variable')):widget for widget,_,_ in rows['intelligence']
              if isinstance(widget,tk.Checkbutton)}
    controls[str(app.advisor_vars['frontline_effect'])].invoke()
    assert app._advisor_options['frontline'] and app._advisor_options['frontline_effect']
    controls[str(app.advisor_vars['frontline'])].invoke()
    assert not app._advisor_options['frontline'] and not app._advisor_options['frontline_effect']
    saved=app._load_user_preferences()['advisor']
    assert all(saved.get(key,False)==enabled for key,enabled in app._advisor_options.items())


def test_building_details_stack_and_return_on_native_resize(ui_root):
    top=tk.Toplevel(ui_root)
    try:
        top.geometry('900x450+-30000+-30000')
        holder=tk.Frame(top)
        holder.place(x=0,y=0,width=860,height=425)
        canvas=tk.Canvas(holder,width=200,height=1)
        canvas.pack()
        settings=HudSettings(holder,canvas)
        details=settings.side_panel('building')
        tk.Frame(settings.controls['building'],width=390,height=45).pack()
        tk.Frame(details,width=330,height=55).pack()
        settings.select('building')
        top.update()
        assert details.grid_info()['row']==0
        holder.place_configure(width=600)
        top.update_idletasks()
        assert details.grid_info()['row']==1
        holder.place_configure(width=860)
        top.update_idletasks()
        assert details.grid_info()['row']==0
    finally:top.destroy()
