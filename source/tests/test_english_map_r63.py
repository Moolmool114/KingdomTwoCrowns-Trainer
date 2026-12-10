"""English names preserve readable geometry, color and canonical game targets."""
import copy,json,re,tkinter as tk
from pathlib import Path
import pytest
import ui_language as lang
from map_clock_hud import draw_navigation
from map_interaction import GroupLabel,draw_detail_popup,LEVEL_COLORS
from kingdom_panel import panel_layout,draw_panel
from test_kingdom_footer_r54 import information,navigation

@pytest.fixture
def english(ui_root):
    lang.set_language(ui_root,'en')
    yield ui_root
    lang.set_language(ui_root,'zh')

def overlap(a,b):return min(a[2],b[2])>max(a[0],b[0]) and min(a[3],b[3])>max(a[1],b[1])

@pytest.mark.parametrize('mode',('panorama','icons'))
@pytest.mark.parametrize('zoom',(1.,1.5,3.,6.,8.))
def test_english_full_names_centered_and_no_missing_locations(english,mode,zoom):
    c=tk.Canvas(english)
    data=json.loads((Path(__file__).parent/'fixtures/map_layout_r35.json').read_text(encoding='utf-8'))
    data['_scope']=(1,2);data['_targets']=[(i+1,name,x,2000+i) for i,(name,x,_) in enumerate(data['markers'])]
    try:
        for width in (960,1920):
            c.delete('all');draw_navigation(c,copy.deepcopy(data),width,600,'Microsoft YaHei UI',True,False,
                mode=mode,zoom=zoom,icon_layout='framed',background=False)
            boxes=[]
            for index,card in enumerate(c._landmark_layout):
                ids=[i for i in c.find_withtag(f'map_card_{index}') if 'map_landmark_label' in c.gettags(i)]
                assert ids
                ids.sort(key=lambda i:(c.coords(i)[1],c.coords(i)[0]))
                text=''.join(c.itemcget(i,'text') for i in ids)
                assert not lang.CJK.search(text) and '…' not in text
                assert re.sub(r'\s+','',text)==re.sub(r'\s+','',lang.tr(card['caption']))
                assert card['text_size']>=12 and card['text_fits']
                bs=[c.bbox(i) for i in ids];box=(min(b[0] for b in bs),min(b[1] for b in bs),max(b[2] for b in bs),max(b[3] for b in bs))
                assert abs((box[0]+box[2])/2-card['center'])<=2
                assert 0<=box[0]<box[2]<=width
                boxes.append(box)
                assert any(row[4][1]==card['representative'][0].split(' ·')[0] for row in c._map_hitboxes)
            assert all(not overlap(a,b) for i,a in enumerate(boxes) for b in boxes[i+1:])
    finally:c.destroy()

@pytest.mark.parametrize('width',(640,960,1280,2560))
def test_english_information_panel_readable_and_original_height(english,width):
    c=tk.Canvas(english);plan=panel_layout(c,information(),navigation(),width)
    try:
        assert plan['height']==54 and plan['size']>=12
        draw_panel(c,plan,846,width,True)
        ids=c.find_withtag('kingdom_information');boxes=[c.bbox(i) for i in ids]
        assert all(b and b[0]>=5 and b[2]<=width-5 and b[1]>=846 and b[3]<=900 for b in boxes)
        conflicts=[(c.itemcget(ids[i],'text') if c.type(ids[i])=='text' else 'icon',
                    c.itemcget(ids[j],'text') if c.type(ids[j])=='text' else 'icon',a,b)
                   for i,a in enumerate(boxes) for j,b in enumerate(boxes) if i<j and overlap(a,b)]
        assert not conflicts,conflicts
    finally:c.destroy()

def test_english_group_list_keeps_original_targets_and_recruit_colors(english):
    c=tk.Canvas(english);c._map_hitboxes=[];nav=navigation()
    popup=dict(GroupLabel('居民屋 / 流民营',nav['_targets'],(500,650)).payload,scope=nav['_scope'])
    try:
        draw_detail_popup(c,popup,dict(nav,_information=True),1200,800,'Microsoft YaHei UI')
        assert {r[4][:4] for r in c._map_hitboxes}==set(nav['_targets'])
        text=''.join(c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text')
        assert not lang.CJK.search(text)
        tokens={c.itemcget(i,'text'):c.itemcget(i,'fill') for i in c.find_withtag('map_colored_token')}
        assert tokens['3 recruits']=='#FFF06B' and tokens['0 recruits']=='#FFF06B'
    finally:c.destroy()
