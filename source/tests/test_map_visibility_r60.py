from map_visibility import MapVisibility,visible_popup
from map_clock_hud import navigation_height

def snapshot():
    names=['城墙地基','箭塔地基','农舍建设点','城墙','箭塔','农庄','王城','流民营','工匠工具铺','雷神雕像','未分类：新地点']
    return {'markers':tuple((name,float(i),'#abc') for i,name in enumerate(names)),
        'facility_levels':tuple((name,float(i),0 if i<3 or i>=7 else 2) for i,name in enumerate(names)),
        '_targets':tuple((i+100,name,float(i),i+1000) for i,name in enumerate(names)),
        'forests':((10.,40.),),'player_x':50.,'bounds':(-100.,100.),'enemies':((60.,1),),'_scope':('test',)}

def test_default_returns_original_object_and_preserves_every_legacy_marker():
    data=snapshot();assert MapVisibility().select(data) is data

def test_zero_level_filter_keeps_camps_shops_quests_unknown_sites_and_completed_structures():
    data=snapshot();result=MapVisibility().select(data,False,True)
    assert [r[0] for r in result['markers']]==[r[0] for r in data['markers'][3:]]
    assert len(result['_targets'])==8 and result['forests'] is data['forests']
    assert len(data['markers'])==11 and result['enemies'] is data['enemies']

def test_tree_filter_removes_cached_terrain_forests_and_preserves_ground_structures():
    data=snapshot();data['_terrain_forests']=data['forests'];result=MapVisibility().select(data,True,False)
    assert not result['forests'] and not result['_terrain_forests']
    assert result['markers']==data['markers']

def test_cache_reuses_filtered_tuples_but_never_freezes_dynamic_position():
    view=MapVisibility();data=snapshot();first=view.select(data,False,False)
    for n in range(50):
        following=view.select(dict(data,player_x=n),False,False)
        assert following['markers'] is first['markers'] and following['player_x']==n
    data=dict(data,markers=data['markers']+(('箭塔',99.,'#aaa'),))
    assert len(view.select(data,False,False)['markers'])==len(first['markers'])+1

def test_hidden_location_cannot_survive_as_a_popup_teleport_link():
    data=snapshot();shown=MapVisibility().select(data,False,True)
    popup={'targets':data['_targets'][:4],'scope':data['_scope']}
    assert visible_popup(popup,shown)['targets']==(data['_targets'][3],)
    assert visible_popup(dict(popup,targets=data['_targets'][:3]),shown) is None

def test_all_six_styles_keep_exact_original_height():
    expected={'panorama':302,'icons':302,'text':200,'real':302,'atlas':344,'classic_combo':282}
    for mode in ('panorama','icons','text','real','atlas','classic_combo'):
        for zoom in (1,1.5,3,6,8):
            assert navigation_height(2560,mode,zoom)==expected[mode]

def test_map_power_off_releases_new_cache_without_touching_world_hud():
    from types import SimpleNamespace as NS
    from map_power import clear_map_display
    canvas=NS(_map_visibility=MapVisibility(),world_health_bars=('citizen','wall'),_pool={})
    overlay=NS(canvas=canvas,_split_canvases={},map_popup={'targets':('old',)})
    clear_map_display(overlay)
    assert not hasattr(canvas,'_map_visibility')
    assert canvas.world_health_bars==('citizen','wall') and not canvas._map_hitboxes and overlay.map_popup is None
