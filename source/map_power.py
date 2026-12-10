"""Minimap power boundary. The clock and world health bars remain independent."""


def suspend_map_backend(owner):
    """One transition cleanup on the sampling thread, with no game reads."""
    if getattr(owner, '_map_backend_suspended', False):
        return
    owner._map_backend_suspended = True
    game = owner.hooker
    game._navigation = None
    information = getattr(game, '_kingdom_information', None)
    if information:
        information.clear()
        game._kingdom_information = None
    atlas = getattr(owner, '_scene_atlas', None)
    if atlas and atlas.scope is not None:
        atlas.reset(None)


def clear_map_display(overlay):
    """Release only map images and hit regions; preserve world/NPC canvas items."""
    overlay.map_popup = None
    pan = getattr(overlay, 'map_pan', None)
    if pan:
        pan.center = pan.scope = None
        pan.until = 0.
    rest = getattr(overlay, 'map_rest', None)
    if rest:
        rest.wake()
    for canvas in [getattr(overlay, 'canvas', None), *getattr(overlay, '_split_canvases', {}).values()]:
        if canvas is None:
            continue
        # Images are released below; the cached map must be rebuilt on reopening.
        getattr(canvas,'_section_cache',{}).pop('navigation',None)
        canvas._navigation_section_outputs={}
        images = [getattr(canvas, name, None) for name in ('_navigation_art', '_real_art')]
        images.extend(getattr(canvas, '_landmark_photos', {}).values())
        images.extend(getattr(canvas, '_map_unit_sprites', {}).values())
        images = {str(photo) for photo in images if photo is not None}
        # Retained items keep references to their images even when hidden.
        # Detach exactly the map's image handles, never erase the HUD canvas.
        for record in getattr(canvas, '_pool', {}).values():
            if str(record[2].get('image', '')) in images:
                canvas.itemconfigure(record[0], image='', state='hidden')
                record[2].update(image='', state='hidden')
        for name in ('_navigation_art', '_navigation_art_key', '_navigation_terrain',
                     '_navigation_crop_key', '_real_art', '_real_art_key',
                     '_landmark_layout_key', '_landmark_layout', '_landmark_photo_scope', '_map_visibility'):
            if hasattr(canvas, name):
                delattr(canvas, name)
        canvas._landmark_photos = {}
        canvas._map_unit_sprites = {}
        canvas._map_hitboxes = []
        canvas._map_details = []
        canvas._garrison_card_hit = None
        canvas._map_remaining_counts = None
        canvas._information_panel_bounds = None
        canvas._minimap_wave_bounds = None
        from warning_wave import clear_warning_waves
        clear_warning_waves(canvas)
        from enemy_map_hud import clear_enemy_composition
        clear_enemy_composition(canvas)
        from kingdom_panel import hide_panel
        hide_panel(canvas)


def clock_only(owner, status, options, snapshot_type):
    """Reuse the original clock reader without map, enemies, exploration or atlas."""
    if not options.get('clock', True):
        return
    reader = getattr(owner.hooker, '_clock_only_navigation', None)
    if reader is None:
        reader = owner.hooker._clock_only_navigation = snapshot_type(owner.hooker)
    managers = owner.hooker.get_managers_inst()
    status['navigation'] = reader.read(managers, owner.hooker.read_ptr(managers+0x58),
                                      False, True, False)
