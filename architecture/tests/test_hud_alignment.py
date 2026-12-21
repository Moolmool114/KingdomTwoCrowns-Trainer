"""Regression checks for the shipped V5 renderer. No live game or display surface."""
from pathlib import Path
import ctypes as C
import sys,os,tempfile,unittest
from PIL import Image, ImageChops
STAGE = Path(__file__).resolve().parents[1]

sys.path.insert(0,str(STAGE))

import cwmodel as m
from hud_support import RetainedHUDCanvas
from hud_compositor import FrameTiles,InputTile
from hud_layout import Layout
from hud_palette import draw_stats,stat_items
from map_clock_hud import draw_clock
from v5_paint import scene

class HudFrames(unittest.TestCase):
    def setUp(self):
        self.root=m.Tk()
        self.root.withdraw()
    def tearDown(self):
        self.root.destroy()

    def test_pan_cache_follows_tag_edits_and_deletions(self):
        canvas=m.Canvas(self.root,width=320,height=150)
        tag='__hud_world'
        label=canvas.create_text(10,15,text='君主',tags=(tag,))
        bar=canvas.create_rectangle(0,1,90,2)
        canvas.move(tag,4,3)
        canvas.dtag(label,tag)
        canvas.addtag_withtag(tag,bar)
        canvas.move(tag,-2,0)
        self.assertEqual(canvas.coords(label),[14,18])
        self.assertEqual(canvas.coords(bar),[-2,1,88,2])
        canvas.delete(bar)
        stroke=canvas.create_line(0,0,2,2,4,6,tags=(tag,))
        canvas.move(tag,1,3)
        canvas.itemconfigure(stroke,tags=('fixed',))
        canvas.move(tag,60,0)
        self.assertEqual(canvas.coords(stroke),[1,3,3,5,5,9])

    def test_pan_overlaps_only_the_edge_of_fixed_counters(self):
        from v5_paint import PanLayer
        c=m.Canvas(self.root,width=480,height=220)
        key=(1,1,1)
        c.create_rectangle(0,0,185,22,fill='#123456')
        c.create_text(240,18,text='君主 42',fill='#ffefaa')
        c.create_rectangle(22,17,463,188,outline='#2266cc',tags=('__hud_world',))
        layer=PanLayer(c,480,220,key)
        _,frame=layer.compose((0,0),True)
        for dx,dy in ((-25,-5),(38,7),(121,0),(-134,-2)):
            c.move('__hud_world',dx,dy)
            y,patch=layer.compose(c._shift,False)
            frame.paste(patch,(0,y))
            raw=scene(c,(0,0,480,220))
            reference=Image.new('RGB',raw.size,key)
            reference.paste(raw,(0,0),raw)
            self.assertIsNone(ImageChops.difference(frame,reference).getbbox())

    def test_changing_actor_count_must_not_move_reused_fixed_art(self):
        c=RetainedHUDCanvas(self.root,width=2130,height=1118)
        for count in (3,1,5,0,4,1):
            c.begin_frame()
            c.create_rectangle(15,11,696,41,fill='#132019')
            c.create_text(30,26,anchor='w',font=('Zpix',-18),text='[弓箭手] 8')
            c.world_group(True)
            for i in range(count):
                c.create_rectangle(20*i,380,20*i+10,385,fill='#55aaff')
                c.create_text(20*i,372,anchor='w',font=('Zpix',-14),text='平民')
            c.world_group(False)
            bg=c.create_rectangle(958,726,1172,746,fill='#342824')
            label=c.create_text(1065,736,text='[*] 坐骑耐力 [68%]',font=('Zpix',-16))
            c.end_frame()
            for k in (bg,label):
                self.assertNotIn('__hud_world',c.gettags(k))
            self.assertEqual(c.itemcget(label,'anchor'),'center')
            for x in (-231,46,0):
                c.scroll_world(x,3)
                self.assertEqual(c.coords(bg),[958,726,1172,746])
                self.assertEqual(c.coords(label),[1065,736])

    def test_extended_capture_preserves_every_fixed_pixel(self):
        for w,h in ((1040,790),(2130,1118),(2556,1342)):
            c=RetainedHUDCanvas(self.root,width=w,height=h)
            c.pack()
            c._hud_layout=Layout()
            c._hud_view_height=h
            c._map_fast_layer=True
            cache={}
            for left in (w-20,w+140,20,-53,w//2):
                c.begin_frame()
                draw_stats(c,dict(archers=8,workers=1,citizens=31,beggars=2,farmers=0),w,'Zpix')
                draw_clock(c,dict(day=14,text='11:18',season_text='春→夏2天'),w,'Zpix')
                c.world_group(True)
                c.create_rectangle(left-90,301,left+90,312,fill='#46ABD4')
                c.world_group(False)
                c.create_rectangle(w//2-108,h-350,w//2+108,h-328,fill='#342824',outline='#eecc55')
                c.create_text(w//2,h-339,text='[*] 坐骑耐力 [68%]',font=('Zpix',-16),fill='white')
                c._section='navigation'
                c.create_rectangle(6,h-302,w-6,h-5,fill='#18282e')
                c.create_text(18,h-284,text='岛屿导览 · 像素全景',anchor='w',font=('Zpix',-14),fill='#FFF0D0')
                c._section=None
                c.end_frame()
                expected=scene(c,(0,0,w,h)).convert('RGBa').convert('RGBA')
                frame=Image.new('RGBA',(w,h))
                for layer in ('hud','map'):
                    tiles=FrameTiles(None)
                    tiles.canvas(0,c,w,h,layer=layer,map_cache=cache)
                    self.assertEqual(c.canvasx(0),0)
                    self.assertTrue(tiles.tiles)
                    for t in tiles.tiles:
                        ptr=C.c_void_p.from_address(C.addressof(t)+InputTile.pixels.offset).value
                        tile=Image.frombytes('RGBa',(t.w,t.h),C.string_at(ptr,t.w*t.h*4),'raw','BGRa').convert('RGBA')
                        frame.alpha_composite(tile,(t.x,t.y))
                self.assertIsNone(ImageChops.difference(frame,expected).getbbox(alpha_only=False),(w,left))
            c.destroy()

    def test_overlapping_actors_keep_independent_pixels_and_motion(self):
        canvas=m.Canvas(self.root,width=360,height=140)
        canvas._native_world_actors={}
        for i,color in enumerate(('#ff0000','#00ff00')):
            group='__hud_actor_'+str(i)
            canvas._native_world_actors[group]=(11+i,31+i,42.+i)
            canvas.create_rectangle(40+i,30,120+i,57,fill=color,outline='',
                                    tags=('__hud_world',group))
        canvas.create_rectangle(50,35,110,60,fill='#0000ff',outline='')
        tiles=FrameTiles(None)
        tiles.canvas(0,canvas,360,140,layer='hud')
        self.assertEqual([t.actor for t in tiles.tiles],[11,12,0])
        for t,color in zip(tiles.tiles,[(255,0,0,255),(0,255,0,255),(0,0,255,255)]):
            raw=C.string_at(C.c_void_p.from_address(C.addressof(t)+InputTile.pixels.offset),t.w*t.h*4)
            image=Image.frombytes('RGBA',(t.w,t.h),raw,'raw','BGRA')
            self.assertEqual(image.getpixel((80-t.x,40-t.y)),color)
        canvas.destroy()

    def test_layout_cache_tracks_motion_and_visibility(self):
        from v5_paint import capture
        c=RetainedHUDCanvas(self.root,width=480,height=320)
        c.begin_frame()
        c.world_group(True)
        bar=c.create_rectangle(11,51,51,65,fill='#cc4400')
        c.world_group(False)
        c.create_text(35,200,text='测试',fill='#ffffff')
        c.end_frame()
        boxes=[(0,0,160,100),(0,150,160,250)]
        for action in (lambda:None,lambda:c.move('__hud_world',90,0),
                       lambda:c.itemconfigure(bar,state='hidden')):
            c.planes()
            action()
            result=capture(c,boxes,8,256000)
            for box in boxes:
                expected=scene(c,box).convert('RGBa').tobytes('raw','BGRa')
                self.assertEqual(result[box].raw,expected)
        c.destroy()

    def test_clock_and_wallet_respect_default_corner_and_explicit_position(self):
        for w,h in ((1040,790),(1280,901),(2130,1118),(2556,1342),(2560,1494)):
            for key in ('clock','wallet'):
                layout=Layout()
                rect=(w-298,49,w-12,81)
                layout.transform(key,rect,w,h,300)
                x,y,right,bottom=layout.bounds[key]
                if key=='clock':
                    self.assertEqual((right,y),(w-12,49))
                else:
                    self.assertTrue(right<=w-min(w*.25,h*.25) or y>=h*.16)
                layout.apply({'cards':{key:{'x':1,'y':0}}})
                layout.transform(key,rect,w,h,300)
                self.assertEqual(layout.bounds[key][1:3],(8,w-8))

    def test_blood_moon_and_clock_share_the_original_slot(self):
        for w,h in ((1040,790),(2130,1118),(2560,1494)):
            c=RetainedHUDCanvas(self.root,width=w,height=h)
            c._hud_layout=Layout({'auto':False})
            c._hud_view_height=h
            for moon in (None,{'urgent':True,'text':'血月将至'},None):
                c.begin_frame()
                draw_clock(c,dict(day=14,text='11:18',season_text='春→夏2天',blood_moon=moon),w,'Zpix')
                c.end_frame()
                visible=[c.coords(i) for i in c.find_all() if c.itemcget(i,'state')!='hidden']
                self.assertIn([w-212,48,w-12,80],visible)
                self.assertIn([w-112,64],visible)
                self.assertEqual([w-298,48,w-220,80] in visible,bool(moon))
            c.destroy()

    def test_pixel_font_and_missing_roster(self):
        self.assertEqual(m.typeface(16,False,'Zpix').getname()[0],'Fusion Pixel 12px Prop zh-Hans')
        self.assertIn('[平民] —',dict(stat_items({'citizens':None})))
        self.assertIn('[平民] 0',dict(stat_items({'citizens':0})))
        self.assertIn('[平民] 31',dict(stat_items({'citizens':31})))
        self.assertIn('[国库金币] —',dict(stat_items({})))

if __name__=='__main__':
    unittest.main(verbosity=2)
