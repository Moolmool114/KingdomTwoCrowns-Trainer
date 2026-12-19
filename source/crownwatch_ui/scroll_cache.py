"""Build an owned page texture from the mapped Tk page.

This is intentionally a synchronous, explicit operation.  Callers run it
while the main window is hidden/opaque-covered, never from an input handler.
The native geometry is restored in ``finally`` before the native view can be
shown again.
"""
from .scroll_texture import PageTexture
from .scroll_texture_win import WindowCapturer, capture_widget_band


def _bgra_pixel(root, widget):
    red, green, blue = (value >> 8 for value in root.winfo_rgb(widget.cget('bg')))
    return blue, green, red, 255


def capture_page_texture(ui, *, capturer_factory=WindowCapturer):
    """Capture the current opened page at its current width and scroll top.

    The returned texture covers the complete scroll extent.  No cache entry
    is installed here: the caller checks its generation/fingerprint and only
    publishes the texture if the page has not changed in the meantime.
    """
    root, page = ui.window, ui.page
    if page is None or not root.winfo_exists():
        raise RuntimeError('no live page to capture')
    if ui.preparing_main:
        raise RuntimeError('capture must run after the main layout is prepared')
    if ui.dragging_thumb or ui.motion.tracks:
        raise RuntimeError('capture requires a stationary page')
    top = ui.scroll_top
    width, clip_height = ui.viewport.winfo_width(), ui.viewport.winfo_height()
    if width <= 0 or clip_height <= 0:
        raise RuntimeError('viewport has no visible size')
    saved_enabled = ui.motion.enabled
    first_tile = True
    try:
        ui.motion.enabled = False
        ui.motion.settle()
        root.update_idletasks()
        # arrange_sections computes the geometry being cached.  Do not change
        # fold/open/search state: that would capture content other than what
        # the user is about to see.
        ui.arrange_sections(page)
        root.update_idletasks()
        for name in ('view_job',):
            job = getattr(ui, name, None)
            if job is not None:
                root.after_cancel(job)
                setattr(ui, name, None)
        if page.stack_job is not None:
            root.after_cancel(page.stack_job)
            page.stack_job = None
        total = max(clip_height, int(page.intro_height + page.visible_extent))
        texture = PageTexture(width, total)
        ui.viewport.pack_forget()
        ui.viewport.place(x=0, y=0, width=width, height=total)
        page.body.place(x=0, y=0, relwidth=1, relheight=1)
        page.strip.place(x=0, y=0, relwidth=1, height=total)
        for row in page.sections.values():
            row['frame'].place_forget()
        root.update_idletasks()

        intro_height = max(0, min(total, int(page.intro_height)))
        if intro_height:
            page.intro.place(x=0, y=0, relwidth=1)
            root.update_idletasks()
            root.update()
            cap = capturer_factory(width, intro_height)
            try:
                raw, _elapsed = cap.capture(page.intro)
            finally:
                cap.close()
            if len(raw) != width * intro_height * 4:
                raise ValueError('intro capture length mismatch')
            texture.put_frame(0, 0, width, intro_height, raw)
            first_tile = False
        bottom = intro_height
        for key, row in page.sections.items():
            geo = row.get('geometry')
            if not geo:
                continue
            local_y, height = geo
            y = int(page.intro_height) + int(local_y)
            x = int(row.get('workspace_x', 0) or 0)
            section_width = int(row.get('workspace_width') or width)
            height = int(height)
            if (section_width <= 0 or height <= 0 or x < 0 or
                    x + section_width > width or y < 0 or y + height > total):
                raise ValueError(f'section {key!r} lies outside the capture page')
            frame = row['frame']

            def place_at(offset, frame=frame, x=x, section_width=section_width,
                         height=height, key=key):
                if row.get('workspace_width') is None:
                    frame.place(x=0, y=-offset, relwidth=1, height=height)
                else:
                    frame.place(x=x, y=-offset, width=section_width,
                                relwidth=0, height=height)

            capture_widget_band(
                texture, root, frame, x=x, y=y, width=section_width,
                height=height, clip_height=clip_height, place_at=place_at,
                capturer_factory=capturer_factory)
            frame.place_forget()
            root.update_idletasks()
            bottom = max(bottom, y + height)
            first_tile = False

        if not first_tile:
            # Gutter rows between mapped blocks and the short tail below
            # the last section are deliberately page background.  Fill only
            # strips which received no child pixels whatsoever; a partially
            # captured block still fails completeness below.
            background = _bgra_pixel(root, page.strip)
            for start, count in texture.uncovered_runs():
                texture.fill_rect(0, start, width, count, background)
        if not texture.ready:
            missing = texture.missing_rows(0, total)
            raise RuntimeError(f'page texture is incomplete ({len(missing)} rows)')
        return texture
    finally:
        # Restore real geometry and section visibility even after a capture
        # failure.  The caller must not reveal an intermediate diagnostic
        # arrangement.
        ui.viewport.place_forget()
        ui.viewport.pack(side='left', expand=True, fill='both', before=ui.bar)
        page.intro.place(x=0, y=0, relwidth=1)
        page.strip.place(x=0, y=0, relwidth=1, height=total if 'total' in locals() else max(clip_height, page.strip_height))
        for row in page.sections.values():
            row['frame'].place_forget()
            row['screen'] = None
            row['parked'] = False
        page.strip_origin = None
        page.strip_height = 0
        page.intro_screen_y = None
        page.painted_top = top
        ui.motion.enabled = saved_enabled
        ui.place_view()
        root.update_idletasks()
        root.update()
