"""Local fixtures. Do not launch the game or touch a real profile."""
import sys,os,subprocess,json,unittest,tempfile
from pathlib import Path
from types import SimpleNamespace
STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STAGE))
class Profile(unittest.TestCase):
    def test_upgrade(self):
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)
            a,b=home/'A',home/'B'
            a.mkdir();b.mkdir()
            old=home/'KingdomTrainer'
            old.mkdir()
            (old/'feature_memory.json').write_text('untouched')
            header="""import sys,os
sys.frozen=True
from v5_profiles import *
from installation_profile import preferences_path, data_directory
from camp_preference import persistent_preference_path
from hud_layout import profile_path
from consent_records import default_directory
p=installation_root()
assert p.is_relative_to(Path(os.environ['LOCALAPPDATA'])/'Crownwatch/V5')
for f in (preferences_path,profile_path,default_directory,persistent_preference_path,data_directory):
 assert f().is_relative_to(p),f
"""
            env=dict(os.environ,LOCALAPPDATA=d,APPDATA=d,PYTHONPATH=str(STAGE))
            def run(cwd,code,ok=True,head=header):
                r=subprocess.run([sys.executable,'-B','-X','utf8','-c',head+code],env=env,cwd=cwd,capture_output=True,encoding='utf8',timeout=12)
                if ok:self.assertEqual(r.returncode,0,r.stderr)
                else:self.assertIn('ProfileIssue',r.stderr)
                return r.stdout.strip()
            p=Path(run(a,"print(p);preferences_path().write_text('{\"controller\":\"LB\",\"show_hud\":false}'); (p/'battle.json').write_text('test')"))
            self.assertEqual(p.name,'default')
            self.assertEqual(str(p),run(b,"print(p);assert json.loads(preferences_path().read_text())=={'controller':'LB','show_hud':False};assert (p/'battle.json').read_text()=='test'"))
            self.assertNotEqual(str(p),run(a,"print(p)",head=header.replace('sys.frozen=True','sys.frozen=False')))
            with subprocess.Popen([sys.executable,'-B','-c',header+"print('locked',flush=True);sys.stdin.readline()"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd=b,env=env) as first:
                try:
                    self.assertEqual(first.stdout.readline(),b'locked\r\n')
                    run(a,'',False)
                finally:first.stdin.close()
            self.assertEqual(run(b,'print(reset_for_next_launch())'),run(a,'print(p);assert not preferences_path().exists()'))
            self.assertEqual((p/'battle.json').read_text(),'test')
            current=Path(run(a,'print(p)'))
            (current/'format.json').write_text('{"schema":900}')
            run(b,'',False)
            self.assertEqual((current/'format.json').read_text(),'{"schema":900}')
            self.assertEqual((old/'feature_memory.json').read_text(),'untouched')
    def test_raster(self):
        import cwmodel as m,v5_paint as paint,hud_compositor as hud
        root=m.Tk()
        c=m.Canvas(root,width=320,height=160)
        c.create_rectangle(5,8,30,40,fill='#ff0000')
        c.create_text(165,80,text='Crownwatch · 盾牌',fill='#c78a40',tags=('__hud_world',))
        c.create_oval(230,120,250,140,fill='#3780fc',tags=('__hud_map',))
        self.assertEqual({row[2] for row in c.planes()},{'map','world','fixed'})
        self.assertEqual(paint.capture(c,[(0,0,16,16)],1,1024)[(0,0,16,16)].raw[680:684],b'\0\0\xff\xff')
        tiles=hud.FrameTiles(None)
        tiles.canvas(0,c,320,160)
        self.assertTrue(tiles.tiles)
        tiles.split_canvases([(idx,c,320,160,None,None) for idx in (0,1)])
        self.assertGreater(tiles.bytes,0)
        root.destroy()
    def test_recovery(self):
        from v5_recovery import retry_state
        o=SimpleNamespace(_native_rejected='lost')
        self.assertTrue(retry_state(o,2))
        self.assertTrue(retry_state(o,5))
        self.assertIsNone(retry_state(o,6))
        o._native_rejected='timeout'
        self.assertTrue(retry_state(o,7))
        self.assertEqual(o._v5_retry_due,15)
        o._v5_policy='compat'
        self.assertEqual(retry_state(o,26),'explicit_compatibility')
    def test_dirty_region(self):
        import cwmodel as m,v5_paint as paint
        from PIL import Image,ImageChops
        r=m.Tk()
        c=m.Canvas(r,width=480,height=260)
        key=(1,1,1)
        c.create_rectangle(0,10,200,45,fill='#273c4e')
        c.create_rectangle(130,24,240,33,fill='#fc2',tags=('__hud_world',))
        c.create_text(78,166,text='左侧城墙 130/400',fill='#ffeedd',tags=('__hud_world',))
        c.create_rectangle(22,17,60,39,fill='#380f00')
        layer=paint.PanLayer(c,480,260,key)
        _,frame=layer.compose((0,0),True)
        for dx,dy in [(4,1),(7,-4),(-100,9),(160,0)]:
            c.move('__hud_world',dx,dy)
            y,patch=layer.compose(c._shift,False)
            frame.paste(patch,(0,y))
            raw=paint.scene(c,(0,0,480,260))
            reference=Image.new('RGB',raw.size,key)
            reference.paste(raw,(0,0),raw)
            self.assertIsNone(ImageChops.difference(frame,reference).getbbox())
        r.destroy()
    def test_delta(self):
        from v5_host import delta_view
        v=dict(scope=[1,2],active='general',notice='',sections=[dict(id='a'),dict(id='b')])
        view=dict(v,notice='n',sections=[dict(id='a'),dict(id='b',open=True)])
        self.assertEqual(delta_view(v,view),dict(fields={'notice':'n'},sections={'b':view['sections'][1]}))
        self.assertIsNone(delta_view(v,dict(view,scope=[1,3])))
        self.assertIsNone(delta_view(v,dict(view,active='overlays')))
        self.assertIsNone(delta_view(v,dict(view,sections=view['sections'][::-1])))

class WindowInteraction(unittest.TestCase):
    def test_edge_drag_anchors_and_minimum_on_left_monitor(self):
        from desktop_shell import _resize_rect
        origin=(-2100,-33,-1060,757)
        for edge in ('n','s','e','w','nw','ne','sw','se'):
            actual=_resize_rect(origin,edge,49,-17,(760,560))
            self.assertEqual(actual,tuple(v+(delta if side in edge else 0)
                for v,side,delta in zip(origin,'wnes',(49,-17,49,-17))))
        self.assertEqual(_resize_rect(origin,'nw',900,900,(760,560)),(-1820,197,-1060,757))
        self.assertEqual(_resize_rect(origin,'se',-900,-900,(760,560)),(-2100,-33,-1340,527))

    def test_shell_parent_accepts_only_the_matching_onefile_launcher(self):
        from native_session import _shell_parent
        from unittest.mock import patch
        gui=SimpleNamespace(pid=123,exe=lambda:sys.executable)
        args=[sys.executable,'--engine','--shell-window','87']
        launch=SimpleNamespace(parent=lambda:gui,cmdline=lambda:args,exe=lambda:sys.executable)
        with patch.object(os,'getppid',return_value=456),patch('psutil.Process',return_value=launch):
            self.assertTrue(_shell_parent(456,87))
            self.assertFalse(_shell_parent(123,87))
            with patch.object(sys,'frozen',True,create=True):
                self.assertTrue(_shell_parent(123,87))
                self.assertFalse(_shell_parent(123,99))
                self.assertFalse(_shell_parent(789,87))
                args[1]='--different'
                self.assertFalse(_shell_parent(123,87))
                args[1]='--engine'
                gui.exe=lambda:__file__
                self.assertFalse(_shell_parent(123,87))

    def test_windows_venv_owner_requires_the_same_process_tree_and_entry(self):
        from native_session import _shell_parent
        from unittest.mock import patch
        gui=SimpleNamespace(pid=123,exe=lambda:sys._base_executable)
        args=[sys.executable,'-B','-u',str(STAGE/'native_session.py'),'--shell-window','87']
        launcher=SimpleNamespace(parent=lambda:gui,cmdline=lambda:args,exe=lambda:sys.executable)
        with patch.object(os,'getppid',return_value=456), patch('psutil.Process',return_value=launcher), patch.object(sys,'prefix','isolated-venv'):
            self.assertTrue(_shell_parent(123,87))
            args.append('--sample')
            self.assertTrue(_shell_parent(123,87))
            self.assertFalse(_shell_parent(123,98))
            self.assertFalse(_shell_parent(789,87))
            args[3]=__file__
            self.assertFalse(_shell_parent(123,87))
            args[3]=str(STAGE/'native_session.py')
            launcher.exe=lambda:__file__
            self.assertFalse(_shell_parent(123,87))

    def test_hud_main_tool_recall_and_stale_window(self):
        from native_session import DesktopWindows,connect_window
        from unittest.mock import patch
        owners={100:123,200:123,300:456,400:123,500:123}
        def identify(hwnd,ptr):
            ptr._obj.value=owners.get(hwnd,0)
        def ancestor(hwnd,mode):
            if hwnd==500:return 100  # child control
            return 100 if mode==3 and hwnd==400 else hwnd
        user=SimpleNamespace(GetAncestor=ancestor,GetWindowThreadProcessId=identify)
        module=SimpleNamespace(user32=user,hud_foreground_owned=lambda _,fg,game:fg==game)
        with patch.object(os,'getppid',return_value=123):
            desktop=DesktopWindows(user,100)
        app=SimpleNamespace(root=SimpleNamespace(_web_desktop=desktop),
                            overlay=SimpleNamespace(),hud_launcher=SimpleNamespace())
        connect_window(module,app,100)
        for hwnd,accepted in [(100,True),(200,False),(300,False),(400,True),(500,False),(900,True)]:
            self.assertEqual(module.hud_foreground_owned(user,hwnd,900),accepted)
        self.assertFalse(desktop.set_editor(app.overlay,300))
        self.assertTrue(desktop.set_editor(app.overlay,200))
        self.assertTrue(desktop.accepts(200) and desktop.accepts(100))
        owners[200]=456
        self.assertFalse(desktop.accepts(200))
        owners[200]=123
        self.assertTrue(desktop.set_editor(app.overlay,100))
        self.assertFalse(desktop.accepts(200))
        owners.pop(100)
        self.assertFalse(desktop.accepts(100))
        self.assertFalse(desktop.set_editor(app.overlay,200))

if __name__=='__main__':unittest.main()
