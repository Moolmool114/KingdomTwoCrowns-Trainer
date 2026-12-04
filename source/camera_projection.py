"""Read the final camera Transform and keep a short, same-scene hold on read loss."""
import math
import struct
import time
from typing import NamedTuple

HOLD_SECONDS = .12


class CameraFrame(NamedTuple):
    x: float
    width: float | None
    world_height: float | None
    y: float | None


def _camera_frame(reader, native, center, native_geometry, split):
    if center is None or not math.isfinite(center):
        return None
    if not native_geometry:
        return CameraFrame(center,None,None,None)
    # The Unity camera layout was already confirmed by camera_view().
    # Read both axes and the orthographic span in a single bounded read.
    data=reader.read_mem(native+0x448,0x9C)
    if data is None or len(data)!=0x9C:
        return None
    y,size=struct.unpack_from('<f4xf',data)
    aspect,=struct.unpack_from('<f',data,0x98)
    width=2*size*aspect
    if not (math.isfinite(y) and 0<size<1000 and 0<aspect<10 and 1<width<2000):
        return None
    return CameraFrame(center,width,size*(1 if split else 2),y)


def _frames(reader, process, scene, views, native_geometry):
    # Camera cache and Transform can differ while Unity is moving the camera.
    # Use the same Transform source as the world scan for every drawing path.
    scope = process, scene, tuple((v.get('_camera'), v.get('_camera_native')) for v in views)
    frames = []
    for camera, native in scope[2]:
        if not camera or not native:
            return None
        current = reader.read_ptr(camera + 0x10)
        if current and current != native:
            return None
        center = reader.get_transform_x(camera) if current else None
        frames.append(_camera_frame(reader,native,center,native_geometry,len(views)>1))

    # A scan, detach or map transition can replace the reader during these reads.
    if (not reader.h_process or
            (reader.pid, reader.module_base, getattr(reader, '_process_generation', 0)) != process or
            getattr(reader, '_scene_generation', 0) != scene):
        return None
    now = time.perf_counter()
    if None not in frames:
        result = tuple(frames)
        reader._hud_last_camera_centers = (scope,now,tuple(frame.x for frame in result))
        reader._hud_last_camera_frame = (scope,now,result)
        return result
    # Reusing the older world scan here would make fixed bars jump backwards.
    # Hold both split views together, and expire the hold after a short read gap.
    last = getattr(reader, '_hud_last_camera_frame', None)
    if last and last[0] == scope and now - last[1] <= HOLD_SECONDS:
        return last[2]
    return None


def camera_centers(reader, process, scene, views):
    result=_frames(reader,process,scene,views,False)
    return None if result is None else tuple(frame.x for frame in result)


def camera_frames(reader, process, scene, views):
    verified = getattr(reader,'_camera_layout_key',None)==process[:2]
    return _frames(reader,process,scene,views,verified)


def projection_evidence(reader):
    """Summarize a recent sample for feedback without reading the game."""
    last = getattr(reader, '_hud_last_camera_centers', None)
    count = 0
    if last and reader.h_process and time.perf_counter() - last[1] <= HOLD_SECONDS:
        process = reader.pid, reader.module_base, getattr(reader, '_process_generation', 0)
        scene = getattr(reader, '_scene_generation', 0)
        if last[0][:2] == (process, scene):
            count = len(last[2])
    return {'verified_cameras': count, 'source': 'camera_transform'}
