"""Read-only local co-op HUD views. One world scan, independent projections."""
import math
from camera_projection import camera_frames


def pixel_viewport(rect, width, height):
    """Normalized top-left rect to pixels; round shared edges identically."""
    x, y, w, h = rect
    left, top = round(x*width), round(y*height)
    right, bottom = round((x+w)*width), round((y+h)*height)
    return left, top, max(1, right-left), max(1, bottom-top)


def read_views(game, managers, kingdom, director_game, scan_stamina=True):
    # Metadata is resolved only once per process/class combination. No game calls,
    # temporary Unity objects, extra threads or per-frame method/signature scans.
    key = (game.pid, game.module_base, game.read_ptr(managers),
           game.read_ptr(kingdom), game.read_ptr(director_game))
    if getattr(game, '_hud_view_layout_key', None) != key:
        runtime = game._get_workshop_runtime()
        classes = runtime.class_name(managers), runtime.class_name(kingdom), runtime.class_name(director_game)
        if classes != ('Managers', 'Kingdom', 'Game'):
            game._hud_view_issue = 'layout' if all(classes) else 'camera'
            return ()
        gf, kf, mf = runtime.fields(director_game), runtime.fields(kingdom), runtime.fields(managers)
        required = ('_mainCamera', '_mainCameraComponent', '_secondCamera', '_secondCameraComponent')
        if not all(name in gf for name in required) or not all(name in kf for name in ('playerOne','playerTwo')):
            game._hud_view_issue = 'layout'
            return ()
        main=game.read_ptr(director_game+gf['_mainCamera'])
        camera_fields=runtime.fields(main) if main else {}
        game._hud_view_layout = (gf, kf, mf, camera_fields.get('_currentState'))
        game._hud_view_layout_key = key
    gf, kf, mf, state_offset = game._hud_view_layout
    players = [game.read_ptr(kingdom+kf[name]) for name in ('playerOne','playerTwo')]
    static = game.read_ptr(game.read_ptr(managers)+0xB8)
    coop = bool(static and 'COOP_ENABLED' in mf and game.read_byte(static+mf['COOP_ENABLED']))
    # playerTwo exists even in solo play. It is never sufficient proof of split.
    local = [bool(p and game.read_ptr(p+0x10) and game.read_byte(p+0x220)) for p in players]
    main_cameras=[game.read_ptr(director_game+gf[name]) for name in ('_mainCamera','_secondCamera')]
    # MultiplayerCameraState: Inactive=0, Independent=1, Shared=2. Local
    # authority and COOP_ENABLED alone must not split a shared full-screen view.
    independent=state_offset is None or all(main and game.read_int(main+state_offset)==1 for main in main_cameras)
    split = coop and all(local) and independent
    selected = (0,1) if split else ((1,) if local[1] and not local[0] else (0,))
    result = []
    for index in selected:
        main = main_cameras[index]
        camera = game.read_ptr(director_game+gf[('_mainCameraComponent','_secondCameraComponent')[index]])
        if not main or not camera or not game.read_ptr(camera+0x10):
            continue
        center, world_width = game.camera_view(director_game, main, camera)
        if center is None or world_width is None or not all(math.isfinite(v) for v in (center,world_width)):
            continue
        player = players[index]
        stamina = None
        if scan_stamina and player:
            mount = game.read_ptr(player+0x1B8)
            if mount and game.read_ptr(mount+0x10):
                stamina = {'stamina':max(0.,min(1.,game.read_float(mount+0x44C))),
                           'well_fed':max(0.,game.read_float(mount+0x448)),
                           'tired':max(0.,game.read_float(mount+0x3F8))}
        # The game composites two full-size render textures. It crops their
        # middle halves instead of changing Camera.rect or squeezing the image.
        native = game.read_ptr(camera+0x10)
        size, camera_y = game.read_float(native+0x450), game.read_float(native+0x448)
        world_height = size*(1 if split else 2) if math.isfinite(size) and size>0 else 0.
        ground = .562
        if split and math.isfinite(size) and size>0 and math.isfinite(camera_y):
            ground = max(.1,min(.9,.5+(camera_y-1.0)/size))
        band = (round(.5+(camera_y-1.)/world_height,5),round(.5+camera_y/world_height,5)
                ) if world_height and math.isfinite(camera_y) else None
        result.append({'player':index+1, 'player_x':game.get_transform_x(player),
            'rect':(0.,index*.5,1.,.5) if split else (0.,0.,1.,1.),
            'cam_x':center,'cam_w':world_width,'cam_min_x':center-world_width/2,
            'cam_max_x':center+world_width/2,'ground_fraction':ground,'steed':stamina,
            '_camera_world_height':world_height,'_terrain_band':band,
            '_camera':camera,'_main_camera':main,'_camera_native':native})
    # Do not project the first player's HUD onto the full window if P2's
    # camera is temporarily being rebuilt while co-op is still active.
    if not result or (split and len(result) != 2):
        game._hud_view_issue = 'camera'
        return ()
    return tuple(result)

def refresh_projection(reader,status):
    """Resample only cameras at draw time; the world scan stays on its worker.

    Using a camera sampled before a large entity scan made a stationary wall's
    bar alternate between old/new scroll offsets. Never filter or ease this
    position: easing would add further lag relative to the actual game image.
    """
    if not status or not status.get('views'):
        return status
    if not getattr(reader, 'h_process', None):
        return None
    process = reader.pid, reader.module_base, getattr(reader, '_process_generation', 0)
    scene = getattr(reader, '_scene_generation', 0)
    if status.get('_projection_process') != process or status.get('_projection_scene', scene) != scene:
        return None
    current = status['views']
    frames = camera_frames(reader, process, scene, current)
    if frames is None:
        if (not reader.h_process or (reader.pid, reader.module_base, getattr(reader, '_process_generation', 0)) != process
                or getattr(reader, '_scene_generation', 0) != scene):
            return None
        # The scene is still current. Keep its fixed information while
        # withholding world markers until a valid camera can project them.
        return dict(status, _projection_pending=True)
    views = []
    for view, frame in zip(current,frames):
        width=frame.width if frame.width is not None else view['cam_w']
        half=width/2
        geometry={}
        if frame.world_height is not None:
            h,y=frame.world_height,frame.y
            band=(round(.5+(y-1.)/h,5),round(.5+y/h,5))
            geometry['_camera_world_height']=h
            geometry['_terrain_band']=band
            if len(current)>1:
                geometry['ground_fraction']=max(.1,min(.9,.5+(y-1.)/h))
        if (frame.x==view['cam_x'] and width==view['cam_w'] and
                all(view.get(k)==v for k,v in geometry.items())):
            views.append(view)
        else:
            views.append(dict(view,cam_x=frame.x,cam_w=width,cam_min_x=frame.x-half,
                              cam_max_x=frame.x+half,**geometry))
    if all(a is b for a,b in zip(views,current)):
        return status
    first=views[0]
    return dict(status,views=tuple(views),cam_x=first['cam_x'],cam_w=first['cam_w'],
                cam_min_x=first['cam_min_x'],cam_max_x=first['cam_max_x'])


def visible_in_views(views, x, margin=0, *, ratio=0.):
    for view in views:
        reach=max(margin,(view['cam_max_x']-view['cam_min_x'])*ratio)
        if view['cam_min_x']-reach<=x<=view['cam_max_x']+reach:
            return True
    return False


def viewport_status(status, view, shared_top=True, shared_bottom=True, track_world=None, card_margin=0.):
    """Project one already-read world snapshot without modifying its objects."""
    result = dict(status or {})
    result.update(view)
    result.pop('views', None)
    result['_shared_top'], result['_shared_bottom'] = shared_top, shared_bottom
    result['_split_hud'] = len((status or {}).get('views', ()))>1
    lo, hi, center = view['cam_min_x'], view['cam_max_x'], view['cam_x']
    width = view['cam_w']
    world_limits = [-math.inf, math.inf]
    building_limits = [-math.inf, math.inf]

    def track(x, margin=0, *, building=False):
        # Camera left edges for which this row stays on its current side
        # of the viewport. Only the nearest boundary in each direction matters.
        if not math.isfinite(x):
            return False
        limits = building_limits if building else world_limits
        if x < lo - margin:
            limits[0] = max(limits[0], math.nextafter(x+margin, math.inf))
            return False
        if x > hi + margin or (building and x == hi+margin):
            limits[1] = min(limits[1], x-width-margin if building else
                            math.nextafter(x-width-margin,-math.inf))
            return False
        minimum = math.nextafter(x-width-margin,math.inf) if building else x-width-margin
        limits[0] = max(limits[0],minimum)
        limits[1] = min(limits[1],x+margin)
        return True

    for name, margin in (('on_screen_greeds',2),('on_screen_citizens',1.5),('on_screen_structures',4)):
        rows = (status or {}).get(name, ())
        if name=='on_screen_structures':
            margin=max(margin,card_margin)
        if track_world is not None and name in track_world:
            result[name] = [dict(row) for row in rows if track(row['x'], margin)]
        else:
            result[name] = [dict(row) for row in rows if lo-margin<=row['x']<=hi+margin]
    bosses = []
    for name in ('on_screen_bosses','bosses_left','bosses_right'):
        for row in (status or {}).get(name, ()):
            boss = dict(row)
            if boss.get('_side_only'):
                boss['x'] = lo-30 if boss['_side_only']=='left' else hi+30
            elif track_world is not None and 'bosses' in track_world:
                track(boss['x'])
            boss['dist'] = abs(boss['x']-center)
            bosses.append(boss)
    result['on_screen_bosses'] = [b for b in bosses if lo<=b['x']<=hi]
    result['bosses_left'] = sorted((b for b in bosses if b['x']<lo),key=lambda b:b['dist'])
    result['bosses_right'] = sorted((b for b in bosses if b['x']>hi),key=lambda b:b['dist'])
    breach = result.get('breach')
    if breach and breach.get('x') is not None:
        result['breach'] = dict(breach,dist=abs(breach['x']-center))
    result['wallet_balances'] = [b for b in result.get('wallet_balances',()) if b.get('player')==view['player']]
    result['payment_cues'] = tuple(b for b in result.get('payment_cues',()) if b.get('player')==view['player'])
    if track_world is not None:
        result['hermit_cues'] = tuple(b for b in result.get('hermit_cues', ()) if track(b['x'],card_margin,building=True))
        result['upgrade_cues'] = tuple(b for b in result.get('upgrade_cues', ())
                                       if b.get('player') == view['player'] and track(b['x'],card_margin,building=True))
        crews=result.get('wall_card_garrisons')
        if crews:
            for wall in (status or {}).get('on_screen_structures', ()):
                if (wall.get('uid'),wall.get('_native')) in crews:
                    track(wall['x'],card_margin,building=True)
        for row in (result.get('advisor') or {}).get('construction', ()):
            x = row.get('x')
            if isinstance(x, (int, float)) and math.isfinite(x):
                track(x,building=True)
        result['_world_camera_limits'] = tuple(world_limits)
        result['_building_camera_limits'] = tuple(building_limits)
    else:
        result['hermit_cues'] = tuple(b for b in result.get('hermit_cues', ()) if lo-card_margin <= b['x'] <= hi+card_margin)
        result['upgrade_cues'] = tuple(b for b in result.get('upgrade_cues', ())
                                       if b.get('player') == view['player'] and lo-card_margin <= b['x'] <= hi+card_margin)
    navigation = result.get('navigation')
    if navigation:
        # The island map is shared at the bottom, following P1 as before. Both
        # rulers are marked; double-click keeps its existing P1 teleport target.
        players=tuple((v['player'],v.get('player_x')) for v in (status or {}).get('views', ()))
        result['navigation'] = dict(navigation, _compact=result['_split_hud'],
            players=navigation.get('players',players),
            camera_views=tuple((v['player'],v['cam_x'],v['cam_w']) for v in (status or {}).get('views', ())),
            cam_x=view['cam_x'],cam_w=view['cam_w'])
    return result
