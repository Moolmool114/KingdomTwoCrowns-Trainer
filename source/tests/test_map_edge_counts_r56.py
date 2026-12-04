import tkinter as tk
import pytest
from map_clock_hud import draw_navigation,MAP_MODE_LABELS,navigation_height
from test_kingdom_footer_r54 import navigation,information

@pytest.mark.parametrize('mode',tuple(MAP_MODE_LABELS))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
@pytest.mark.parametrize('compact',(False,True))
def test_offscreen_counts_below_correct_front_wall_and_never_in_footer(ui_root,mode,zoom,compact):
    nav=navigation();nav['_compact']=compact
    nav['markers']+=(('传送门',-99.,'#AF78C1'),('传送门',99.,'#AF78C1'))
    c=tk.Canvas(ui_root)
    draw_navigation(c,nav,1280,900,'Microsoft YaHei UI',True,False,mode=mode,zoom=zoom,
                    information=True,management=information())
    ids=c.find_withtag('map_remaining_sites')
    if zoom==1:assert not ids
    else:
        assert len(ids)==2
        wall=c.find_withtag('map_front_wall_health')
        for label,health,anchor in zip(ids,wall,('w','e')):
            assert c.itemcget(label,'anchor')==anchor
            assert c.coords(label)[0]==c.coords(health)[0] and c.coords(label)[1]>c.coords(health)[1]
        assert c._map_remaining_counts==(1,1)
    footer=' '.join(c.itemcget(i,'text') for i in c.find_withtag('kingdom_information') if c.type(i)=='text')
    assert '←' not in footer and '→' not in footer
    assert c._information_panel_bounds[3]==900 and navigation_height(1280,mode,zoom,compact) in (180,200,216,272,282,302,316,344)
    c.destroy()
