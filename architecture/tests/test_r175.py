"""R175 integration checks with the same offline runtime that ships in the ZIP."""
import os, sys, tempfile, unittest
from unittest.mock import patch, Mock
from pathlib import Path
STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE))


class MapAndDisplay(unittest.TestCase):
    def setUp(self):
        self.nav = dict(bounds=(0., 100.), player_x=50., _scope='a',
                        markers=[('流民营', 20., '#FFDCA7'), ('王城', 50., '#FFDCA7'),
                                 ('箭塔', 80., '#CDEAAC')])

    def test_geography(self):
        from map_layout import overview_bounds
        expected = (18.2, 81.8)
        self.assertEqual(overview_bounds(self.nav), expected)
        for x in (0., 1., 50., 100.):
            data = dict(self.nav, player_x=x, enemies=((x, 1),), cam_x=x,
                        markers=self.nav['markers']+[('猎犬',x,'#FFFFFF')])
            self.assertEqual(overview_bounds(data), expected)
        for landmarks in ([], self.nav['markers'][1:2], [('树', float('nan'), None)]):
            self.assertEqual(overview_bounds(dict(self.nav,markers=landmarks)), (0.,100.))
        self.assertEqual(overview_bounds(dict(self.nav,forests=((0.,100.),))), (0.,100.))

    def test_fog_cannot_reveal_hidden_extent(self):
        from map_discovery import disclose_navigation
        from map_layout import overview_bounds
        from map_interaction import MapPan
        pan=MapPan()
        pan.fog=True
        for right in (55., 60., 65., 75.):
            n=dict(self.nav, explored_ranges=((10.,right),),forests=((5.,95.),))
            visible=disclose_navigation(n, True)
            self.assertEqual(overview_bounds(visible), (19.1, 50.9))
            self.assertEqual(pan._bounds(n), overview_bounds(visible))
            self.assertFalse(pan.focus(n, 2, 80))

    def test_drag_expiry_and_switch(self):
        from map_interaction import MapPan
        pan=MapPan()
        self.assertFalse(pan.drag(self.nav,'b',2,20.))
        self.assertFalse(pan.drag(self.nav,'a',1,0.))
        self.assertTrue(pan.drag(self.nav,'a',2,-10.))
        self.assertAlmostEqual(pan.value(self.nav),34.1)
        self.assertIsNone(pan.value(dict(self.nav,_scope='b')))
        self.assertTrue(pan.move(self.nav,2,1,10.))
        self.assertIsNotNone(pan.value(self.nav,17.99))
        self.assertIsNone(pan.value(self.nav,18.))
        self.assertTrue(pan.focus(self.nav,4,60.))
        pan.reset()
        self.assertIsNone(pan.value(self.nav))

    def test_draw_map_and_edges(self):
        import cwmodel as tk
        from map_clock_hud import draw_navigation
        from map_layout import map_view,overview_bounds
        root=tk.Tk()
        root.withdraw()
        try:
            c=tk.Canvas(root,width=1040,height=790)
            b=overview_bounds(self.nav)
            for mode in ('panorama','icons','classic_combo','real'):
                for zoom in (1,1.25,2,4,8,1):
                    for x in (0., 50.,100.):
                        c.delete('all')
                        n=dict(self.nav,player_x=x)
                        draw_navigation(c,n,1040,790,'Zpix',True,False,mode=mode,zoom=zoom)
                        left,right,lo,hi,z,scope=c._map_gesture_area[-6:]
                        bounds=(0.,100.) if mode=='real' and zoom==1 else b
                        self.assertEqual((lo,hi),map_view(bounds,x,zoom,right-left))
                        if zoom==4 and x==50:
                            self.assertEqual(c._map_remaining_counts,(1,1))
            c.delete('all')
            draw_navigation(c,dict(self.nav, players=((1,0.),(2,100.))),1040,790,'Zpix',True,False,zoom=1)
            labels={c.itemcget(i,'text') for i in c.find_all() if c.type(i)=='text'}
            self.assertTrue({'P1','P2'} <= labels, labels)
            c.destroy()
        finally:
            root.destroy()

    def test_pending_build_never_enables_write(self):
        from game_fingerprint import pending_build,status_rows
        from game_compatibility import latest_steam_build
        latest=latest_steam_build()
        self.assertEqual(latest,27502081)
        with patch('game_update_check.steam_build_id',return_value=str(latest+1)) as installed:
            self.assertEqual(pending_build('.',None,False,True),str(latest+1))
            self.assertIsNone(pending_build('.',None,True,True))
            self.assertIsNone(pending_build('.',None,False,False))
            for version in (None, str(latest-1), str(latest)):
                installed.return_value=version
                self.assertIsNone(pending_build('.',None,False,True))
        state={'recognized':True, 'support_status':'pending_adaptation'}
        self.assertEqual(status_rows({'compatibility':state})[0][1:], ('已识别，待适配',False))

    def test_system_follows_without_overwriting(self):
        from native_session import Session
        session=Session.__new__(Session)
        session.app=Mock()
        session.save_display=Mock()
        with patch('winreg.OpenKey'),patch('winreg.QueryValueEx') as read:
            for light, expected in ((1,'light'),(0,'classic'),(1,'light')):
                read.return_value=(light,4)
                session.set_material('system',save=False)
                self.assertTrue(session.follow_system)
                self.assertEqual(session.material,expected)
        session.save_display.assert_not_called()
        session.set_material('glass')
        self.assertFalse(session.follow_system)
        self.assertFalse(session.change_display({'eye_enabled':True}))
        for n in (34,101,True,1.2,'80'):
            self.assertFalse(session.change_display({'opacity':n}))
        session.set_material('light')
        self.assertTrue(session.change_display({'eye_enabled':True}))
        for n in (0,45,100):
            self.assertTrue(session.change_display({'warmth':n}))
        self.assertFalse(session.change_display({'warmth':101}))


if __name__=='__main__':
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
        os.environ.update(LOCALAPPDATA=home,APPDATA=home,KINGDOM_LOG_DIR=home)
        unittest.main(verbosity=2)
