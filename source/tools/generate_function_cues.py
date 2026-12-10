"""Render Crownwatch's original functional audio motifs into local PCM files."""
from array import array
import math
from pathlib import Path
import wave


ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'function_cues'
TAKES = ROOT.parent / 'cue_inputs'
RATE = 24000
# Time, length, pitch, end-pitch ratio, amplitude, material.
SCORES = {
    'coins_received': (
        (0, .12, 690, 1.00, .20, 'metal'), (.07, .20, 921, .98, .24, 'bell'),
    ),
    'gems_received': (
        (0, .25, 774, 1.00, .17, 'bell'), (.10, .31, 1161, 1.00, .19, 'bell'),
    ),
    'backup_saved': (
        (0, .13, 369, .87, .22, 'wood'), (.10, .24, 554, 1.00, .19, 'bell'),
    ),
    'battle_ready': (
        (0, .31, 261, 1.00, .16, 'horn'), (.16, .32, 392, 1.00, .18, 'horn'),
        (.34, .41, 523, 1.00, .18, 'bell'),
    ),
}
ALERTS = ('warning_spawn','warning_arrival','boss','breach')
# Recorded takes. Each entry is (start, take, take-offset, length, speed,
# gain, low-pass Hz, tail), paired into the centered and directional phrases.
RECORDINGS = {
    'map_located': (
        ((0.,'knock',.008,.160,.85,.49,1700,.070),
          (.018,'anvil',.030,.206,.82,.16,2700,.107)),
    ),
    'warning_spawn': (
        ((0.,'knock',0.,.135,.92,.64,2300,.045),),
        ((.19,'anvil',0.,.24,.86,.58,3600,.12),),
    ),
    'warning_arrival': (
        ((0.,'anvil',0.,.18,.89,.26,2900,.070),(0.,'knock',0.,.12,.90,.18,1200,.040)),
        ((.20,'anvil',0.,.25,1.02,.31,3800,.14),),
    ),
    'boss': (
        ((0.,'boss',0.,.515,1.,.87,7600,.035),),
        ((.58,'boss',.026,.49,.96,.75,5300,.12),),
    ),
    'breach': (
        ((0.,'break',.219,.23,.90,.56,3100,.065),(0.,'breach',0.,.22,1.,.45,1450,.10)),
        ((.24,'break',.546,.58,.87,.72,2600,.19),(.24,'breach',.298,.58,.91,.59,2800,.19)),
    ),
    'downgraded': (
        ((0.,'knock',0.,.12,.80,.44,1600,.053),(0.,'anvil',0.,.14,.69,.15,1700,.059)),
        ((.14,'knock',0.,.15,.72,.29,1200,.070),),
    ),
    'hud_on': (((0.,'enable',0.,.23,1.,.64,3900,.045),(.025,'knock',0.,.14,.95,.19,2400,.05)),),
    'hud_off': (((0.,'disable',0.,.23,.91,.62,3200,.046),),),
    'window_restored': (((0.,'knock',0.,.12,1.02,.16,2500,.050),(.06,'enable',.033,.19,1.02,.45,3800,.06)),),
    'teleport': (((0.,'confirm',.10,.31,.89,.62,5500,.055),(.085,'anvil',.033,.28,1.15,.11,3800,.13)),),
}
OVERTONES = {
    'wood': ((1.,.71,3.), (2.63,.22,7.), (3.74,.12,15.)),
    'bell': ((1.,.78,1.7), (2.01,.26,4.), (2.76,.16,6.)),
    'metal': ((1.,.70,2.5), (2.11,.24,4.), (3.91,.17,9.)),
    'horn': ((1.,.77,1.4), (2.,.20,2.2), (3.,.13,3.)),
}


def sample(index, length, frequency, end_ratio, volume, material):
    seconds = index / RATE
    t = seconds / length
    envelope = min(1.,seconds/.012) * min(1.,(1-t)/.12)
    phase = math.tau * frequency * seconds * (1. + (end_ratio-1.) * t/2)
    return envelope * volume * sum(math.sin(phase*multiple)*level*math.exp(-release*t)
        for multiple,level,release in OVERTONES[material])


def read_take(name):
    path = TAKES/(name+'.wav')
    if not path.is_file():
        path = ROOT.parent/'ui_sounds'/(name+'.wav')
    with wave.open(str(path),'rb') as audio:
        assert (audio.getframerate(),audio.getsampwidth(),audio.getnchannels())==(RATE,2,1),name
        values=array('h')
        values.frombytes(audio.readframes(audio.getnframes()))
    return tuple(x/32768 for x in values)


def mix_take(buffer, take, item, level=1., delay=0.):
    start,_,at,duration,speed,gain,cutoff,tail=item
    onset=round((start+delay)*RATE)
    lp=0.
    coefficient=1-math.exp(-math.tau*cutoff/RATE)
    for i in range(round(duration*RATE)):
        q=at*RATE+i*speed
        index=int(q)
        if index+1>=len(take):
            break
        u=q-index
        lp+=(take[index]*(1-u)+take[index+1]*u-lp)*coefficient
        attack=min(1.,i/(RATE*.003))
        fade=min(1.,max(0.,(duration-i/RATE)/tail))
        buffer[onset+i]+=gain*lp*attack*fade*level


def render(name, direction, takes):
    if name in RECORDINGS:
        phrases=RECORDINGS[name]
        offset=.49 if direction=='both' else 0.
        count=math.ceil((offset+max(start+duration for line in phrases for start,_,_,duration,*_ in line))*RATE)+RATE//200
        left,right=[0.]*count,[0.]*count
        sides=('left','right') if direction=='both' else (direction,)
        for group,side in enumerate(sides):
            for number,line in enumerate(phrases):
                other=(.14 if name=='warning_spawn' else 1.) if number==0 else 0.
                for item in line:
                    mix_take(left,takes[item[1]],item,other if side=='right' else 1.,offset*group)
                    mix_take(right,takes[item[1]],item,other if side=='left' else 1.,offset*group)
    else:
        score=SCORES[name]
        count=math.ceil(max(start+length for start,length,*_ in score)*RATE)+RATE//200
        left,right=[0.]*count,[0.]*count
        for start,length,*notes in score:
            offset=round(start*RATE)
            for i in range(round(length*RATE)):
                left[offset+i]+=sample(i,length,*notes)
        right=left
    frames = array('h',(round(math.tanh(n)*32767) for pair in zip(left,right) for n in pair))
    path = ROOT/(name+('' if direction=='center' else '_'+direction)+'.wav')
    with wave.open(str(path),'wb') as output:
        output.setparams((2,2,RATE,0,'NONE',''))
        output.writeframes(frames.tobytes())


if __name__ == '__main__':
    ROOT.mkdir(parents=True,exist_ok=True)
    takes={key:read_take(key) for key in ('anvil','knock','break','boss','breach','enable','disable','confirm')}
    for name in (*SCORES,*RECORDINGS):
        directions=('left','center','right') if name in ALERTS else ('center',)
        if name=='warning_spawn':directions+=('both',)
        for direction in directions:
            render(name,direction,takes)
