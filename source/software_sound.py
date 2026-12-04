"""Local user-interface and in-game cues. The UI only queues playback."""
from array import array
from collections import OrderedDict
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import threading
from time import monotonic, time
import wave
import winsound


@dataclass(frozen=True)
class Cue:
    label: str
    description: str
    seconds: float
    priority: int = 0
    bundled: bool = False


CUES = {
    'enable': Cue('开关开启','功能已开启时播放。',.268),
    'disable': Cue('开关关闭','功能已关闭时播放。',.262),
    'confirm': Cue('操作确认','应用设置或确认重要操作时播放。',.572),
    'error': Cue('操作失败','重要操作失败时播放。',.482),
    'connect': Cue('游戏已连接','连接游戏成功时播放。',.526),
    'coins_received': Cue('领取金币','确认领取金币后播放。',.28,bundled=True),
    'gems_received': Cue('领取宝石','确认领取宝石后播放。',.42,bundled=True),
    'downgraded': Cue('建筑已降级','游戏确认降级后，短木击接低一些的落定声。',.30,bundled=True),
    'hud_on': Cue('HUD 开启','按 F11、在界面或轮盘开启像素 HUD 后播放。',.24,bundled=True),
    'hud_off': Cue('HUD 关闭','像素 HUD 收起后播放。',.24,bundled=True),
    'window_restored': Cue('唤醒 Crownwatch','点击游戏内唤醒按钮时播放。',.26,bundled=True),
    'teleport': Cue('瞬移已完成','游戏确认瞬移后播放。',.42,bundled=True),
    'map_located': Cue('地图定位','定位成功时播放短促的木质触音。',.23,bundled=True),
    'backup_saved': Cue('回档点已保存','手动回档点写入后播放。',.35,bundled=True),
    'battle_ready': Cue('战斗简报就绪','当晚战斗简报生成时播放。',.76,bundled=True),
    'warning_spawn': Cue('发现敌群 · 黄波','木门与短铜响从敌群来向响起。两侧同时出怪时，按左右各响一组。',.44,1,True),
    'warning_arrival': Cue('抵达前沿 · 橙波','两下锤砧实录，后一下更近，指向抵达的一侧。',.46,2,True),
    'boss': Cue('Boss 突袭','先响旧版双声道警报，第二声只在 Boss 来袭的一侧响。',1.08,3,True),
    'breach': Cue('城墙失守 · 红波','木料断裂接低沉撞击，第二声指向失守一侧。',.83,4,True),
}
LEGACY_CLIPS = ('enable','disable','confirm','error','connect','boss','breach')
TONE_LABELS = {'standard':'原声','warm':'低沉','bright':'清亮'}
DIRECTIONS = ('center','left','right')
PLAY_FLAGS = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
MAX_CUSTOM_BYTES = 300_000
MAX_CACHE_FILES = 16
SPAWN_PAIR_SECONDS = .93


def _percent(value):
    return max(0,min(100,value)) if type(value) is int else 100


def sound_profile(value=None):
    value = value if isinstance(value,dict) else {}
    saved = value.get('events')
    saved = saved if isinstance(saved,dict) else {}
    events = {}
    for key in CUES:
        row = saved.get(key)
        if not isinstance(row,dict):
            continue
        tone = row.get('tone')
        events[key] = dict(volume=_percent(row.get('volume')), mute=row.get('mute') is True,
                           tone=tone if isinstance(tone,str) and tone in TONE_LABELS else 'standard',
                           custom=row.get('custom') is True)
    return {'volume':_percent(value.get('volume')), 'events':events}


def custom_wav(path):
    with Path(path).open('rb') as source:
        raw = source.read(MAX_CUSTOM_BYTES+1)
    if len(raw)>MAX_CUSTOM_BYTES:
        raise ValueError('wav_size')
    try:
        with wave.open(BytesIO(raw),'rb') as cue:
            rate,frames = cue.getframerate(),cue.getnframes()
            if (cue.getnchannels() not in (1,2) or cue.getsampwidth()!=2 or not 8000 <= rate <= 48000
                    or not round(rate*.04) <= frames <= round(rate*1.5)
                    or len(cue.readframes(frames)) != frames*cue.getnchannels()*2):
                raise ValueError('wav_format')
    except (EOFError,wave.Error) as exc:
        raise ValueError('wav_format') from exc
    return raw


def _remix(source, destination, volume, tone, direction, repeat, *, spawn=False):
    with wave.open(str(source),'rb') as cue:
        format_rate = cue.getframerate()
        channels = cue.getnchannels()
        values = array('h')
        values.frombytes(cue.readframes(cue.getnframes()))
    if repeat:
        mono = values if channels == 1 else array('h',((a+b)//2 for a,b in zip(values[::2],values[1::2])))
        first,second=('left','right') if direction=='both' else (direction if spawn else 'center',direction)
        bleed=.14 if spawn else 1.
        values = array('h',(sample for value in mono for sample in
                          (round(value*bleed) if first=='right' else value,
                           round(value*bleed) if first=='left' else value)))
        values.extend([0]*(2*round(format_rate*.07)))
        values.extend(sample for value in mono for sample in
                      (value if second!='right' else 0,value if second!='left' else 0))
        channels = 2
    if volume != 1.:
        values = array('h',(round(sample*volume) for sample in values))
    rate = round(format_rate*{'standard':1.,'warm':.86,'bright':1.16}[tone])
    with wave.open(str(destination),'wb') as output:
        output.setparams((channels,2,rate,0,'NONE',''))
        output.writeframes(values.tobytes())
    return len(values)/channels/rate


class SoundPlayer:
    def __init__(self, profile=None, *, directory=None):
        assets = Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'assets'
        self.paths = {name:str(assets/'ui_sounds'/(name+'.wav')) for name in LEGACY_CLIPS}
        self.bundled = assets/'function_cues'
        self.directory = directory
        self.configure(profile)
        self._condition = threading.Condition()
        self._thread = None
        self._pending = None
        self._mute_pending = False
        self._closed = False
        self._serial = 0
        self._until = 0.
        self._priority = 0

    def configure(self, profile):
        self.profile = sound_profile(profile)

    def custom_path(self, name):
        if self.directory is None:
            from installation_profile import data_directory
            self.directory = data_directory()/'custom_audio'
        if name not in CUES:
            raise ValueError('unknown_cue')
        return self.directory/(name+'.wav')

    def set_custom(self, name, source):
        data = custom_wav(source)
        target = self.custom_path(name)
        target.parent.mkdir(parents=True,exist_ok=True)
        temporary = target.with_suffix('.new')
        try:
            temporary.write_bytes(data)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)

    def play(self, name, direction='center', *, preview=False, profile=None):
        cue = CUES.get(name)
        if cue is None or direction not in DIRECTIONS and (name,direction)!=('warning_spawn','both'):
            return False
        profile = self.profile if profile is None else profile
        row = profile['events'].get(name,{})
        volume = profile['volume']*row.get('volume',100)
        if not volume or (row.get('mute') and not preview):
            return False
        now = monotonic()
        priority = cue.priority if not preview else 0
        with self._condition:
            if self._closed or (now<self._until and priority<self._priority):
                return False
            self._serial += 1
            self._pending = self._serial,name,direction,volume/10000,row.get('tone','standard'),row.get('custom',False),priority
            standard_seconds=SPAWN_PAIR_SECONDS if direction=='both' else cue.seconds
            seconds = 3.6 if row.get('custom') and cue.priority else 1.8 if row.get('custom') else standard_seconds/.86
            self._priority, self._until = priority,now+seconds
            if self._thread is None:
                self._thread = threading.Thread(target=self._work,name='Crownwatch Audio',daemon=True)
                self._thread.start()
            self._condition.notify()
        return True

    def stop(self, *, alert_only=False):
        with self._condition:
            if self._thread is None or (alert_only and not self._priority):
                return
            self._serial += 1
            self._pending = None
            self._until,self._priority = 0.,0
            self._mute_pending = True
            self._condition.notify()

    def close(self):
        with self._condition:
            self._closed = self._mute_pending = True
            self._serial += 1
            self._pending = None
            self._condition.notify()

    def _file(self, job, cache, directory):
        _,name,direction,volume,tone,custom,_ = job
        cue = CUES[name]
        direction = direction if cue.priority else 'center'
        suffix = '' if direction=='center' else '_'+direction
        source = self.bundled/(name+suffix+'.wav') if cue.bundled else Path(self.paths[name])
        identity = None
        if custom:
            try:
                candidate = self.custom_path(name)
                stat = candidate.stat()
                if stat.st_size > MAX_CUSTOM_BYTES:
                    raise ValueError('wav_size')
                identity = stat.st_mtime_ns,stat.st_size
                source = candidate
            except (OSError,ValueError):
                custom = False
        if not custom and volume==1. and tone=='standard':
            return source,SPAWN_PAIR_SECONDS if direction=='both' else cue.seconds
        key = name,direction,volume,tone,identity
        if key in cache:
            cache.move_to_end(key)
            return cache[key]
        if len(cache)>=MAX_CACHE_FILES:
            for previous,(path,_) in tuple(cache.items()):
                try:
                    path.unlink(missing_ok=True)
                except PermissionError:
                    continue
                del cache[previous]
                break
            else:
                return None,0.
        if custom:
            try:
                custom_wav(source)
            except (OSError,ValueError):
                return self._file((*job[:5],False,job[-1]),cache,directory)
        destination = Path(directory)/f'{job[0]}.wav'
        try:
            length = _remix(source,destination,volume,tone,direction,custom and bool(cue.priority),
                            spawn=name=='warning_spawn')
        except (OSError,ValueError,wave.Error):
            destination.unlink(missing_ok=True)
            raise
        cache[key] = destination,length
        return cache[key]

    def _work(self):
        cache = OrderedDict()
        with TemporaryDirectory(prefix='crownwatch-audio-',ignore_cleanup_errors=True) as directory:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda:self._pending is not None or self._mute_pending or self._closed)
                    stop,self._mute_pending = self._mute_pending,False
                    job,self._pending = self._pending,None
                    closed = self._closed
                if stop:
                    try:
                        winsound.PlaySound(None,0)
                    except RuntimeError:
                        pass
                if closed:
                    return
                if job is None:
                    continue
                try:
                    path,length = self._file(job,cache,directory)
                    with self._condition:
                        live = job[0] == self._serial and not self._mute_pending
                    if live and path is not None:
                        winsound.PlaySound(str(path),PLAY_FLAGS)
                        with self._condition:
                            if job[0]==self._serial:
                                self._until = monotonic()+length
                except (OSError,ValueError,RuntimeError,wave.Error):
                    pass


def play_ui(owner, name):
    player = getattr(owner,'_sounds',None)
    switch = getattr(owner,'sound_enabled',None)
    if player and switch is not None and switch.get() and not getattr(owner,'_memory_restore_active',False):
        player.play(name)


def play_toggle(owner, enabled, *, hud=False):
    if hud:
        play_ui(owner,'hud_on' if enabled else 'hud_off')
    else:
        play_ui(owner,'enable' if enabled else 'disable')


SIDE = {'左侧':'left','右侧':'right'}


class AlertCues:
    """Consume transitions once, independently of HUD frame and viewport counts."""
    def __init__(self):
        self.wave_serials = {}
        self.boss_scope = self.breach = None
        self.bosses = set()
        self.boss_until = {}

    @staticmethod
    def _play(overlay, key, sides):
        if sides and overlay.sound_enabled:
            player = getattr(overlay,'_sounds',None)
            if player:
                direction=next(iter(sides)) if len(sides)==1 else 'both' if key=='warning_spawn' else 'center'
                player.play(key,direction)

    def warnings(self, overlay, wave_panels, now, enabled):
        fresh = {}
        for side,panel in wave_panels.items():
            direction = SIDE.get(side)
            if direction is None:
                continue
            for color,serial,stamp in panel.get('waves',()):
                name = {'yellow':'warning_spawn','red':'warning_arrival'}.get(color)
                if name is None:
                    continue   # The breach banner and the red wave share one cue.
                token = name,direction
                if serial<=self.wave_serials.get(token,0):
                    continue
                self.wave_serials[token] = serial
                if enabled and 0<=now-stamp<=.7:
                    fresh.setdefault(name,set()).add(direction)
        for name,sides in sorted(fresh.items(),key=lambda item:CUES[item[0]].priority,reverse=True):
            self._play(overlay,name,sides)

    def threats(self, overlay, status, radar, now, wall_time=None):
        scope = status.get('_projection_process'),status.get('_projection_scene')
        if scope!=self.boss_scope:
            self.boss_scope = scope
            self.bosses.clear()
            self.boss_until.clear()
            self.breach = None
        breach = status.get('breach') or {}
        stamp = breach.get('time')
        wall_time = time() if wall_time is None else wall_time
        direction = SIDE.get(breach.get('side'))
        if (direction and isinstance(stamp,(int,float)) and not breach.get('player_demolition')
                and 0<=wall_time-stamp<=2.5):
            identity = direction,stamp,breach.get('x')
            if identity!=self.breach:
                self.breach = identity
                self._play(overlay,'breach',{direction})
        if not radar:
            self.bosses.clear()
            return
        current,arrival = set(),set()
        groups = (('left','bosses_left'),('right','bosses_right'),('center','on_screen_bosses'))
        for side,field in groups:
            for boss in status.get(field,()):
                direction = side
                if side=='center' and boss.get('x') is not None and status.get('cam_x') is not None:
                    distance = boss['x']-status['cam_x']
                    direction = 'left' if distance<0 else 'right' if distance>0 else 'center'
                key = boss.get('uid') or (direction,boss.get('name'))
                current.add(key)
                if key not in self.bosses and now>=self.boss_until.get(direction,0):
                    arrival.add(direction)
        for side in arrival:
            self.boss_until[side] = now+8.
        self.bosses = current
        self._play(overlay,'boss',arrival)
