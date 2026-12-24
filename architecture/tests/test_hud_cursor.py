"""Regression coverage for the displayed input frame, independently of game memory."""
from types import SimpleNamespace as Obj
from unittest.mock import Mock
import sys
import unittest
from pathlib import Path
STAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STAGE))
from mouse_pointer import PixelMousePointer, hud_targets
from hud_compositor import _canvas_hits, EMPTY_INPUT


class CursorTests(unittest.TestCase):
    def setUp(self):
        self.frame = Obj(canvas=Obj(), map_popup_bounds=None)
        self.hud = Obj(_native_layout_active=True, _native_input=self.frame, is_visible=True,
                       hud_enabled=True, minimap_enabled=True)
        self.owner = Obj(_hud_window_state=(51, -1300, 42, 1120, 740), overlay=self.hud,
                         cheat_states={'mouse_pointer': False}, _hud_options={'minimap': True})
        self.pointer = PixelMousePointer(Mock())
        self.pointer.backend = Mock()
        self.pointer.backend.HudPointerCreate.return_value = 17
        self.pointer.publish = Mock(return_value=True)

    def sync(self):
        self.pointer.sync(self.owner)
        return self.pointer.targets

    def test_actual_map_modes(self):
        import cwmodel as tk
        from map_clock_hud import draw_navigation
        root = tk.Tk()
        self.addCleanup(root.destroy)
        c = tk.Canvas(root, width=1040, height=790)
        data = dict(bounds=(0.,100.),player_x=50.,_scope='a',
                    markers=[('流民营',20.,'#FFDCA7'),('王城',50.,'#FFDCA7')])
        for mode in ('panorama','icons','real','classic_combo'):
            for zoom in (1,2,8):
                for folded in (False, True):
                    c.delete('all')
                    draw_navigation(c, data,1040,790,'Zpix',True,False,mode=mode,zoom=zoom,collapsed=folded)
                    boxes = hud_targets(Obj(canvas=_canvas_hits(c)),True)[0]
                    self.assertIn((6,766,1034,787) if folded else c._map_gesture_area[:4],boxes)
                    self.assertEqual(hud_targets(Obj(canvas=_canvas_hits(c)), False)[0], ())

    def test_split_and_pages(self):
        hit = dict(bounds=(10,21,290,67))
        side = Obj(_viewport_geometry=(5,360,1040,360), _campaign_battle_hit=hit,
                   _campaign_blessings_hit=(3,30,78,51),_garrison_card_hit=dict(bounds=(94,28,340,100)),
                   _construction_list_hits=[(1.3,20.1,32.2,50.9,'left',1)])
        self.frame._split_canvases = {2:_canvas_hits(side)}
        self.frame.canvas._map_gesture_area = (6,605,1034,718,1,2)
        self.frame.canvas._map_hitboxes = [(6,596,400,614,('a',),12)]
        full, _, _, boxes = self.sync()
        self.assertFalse(full)
        self.assertEqual(set(boxes), {(6,605,1034,718),(6,596,400,614),(15,381,295,427),
                                      (8,390,83,411),(99,388,345,460),(7,381,37,410)})
        self.sync()
        self.pointer.publish.assert_called_once()
        self.hud.campaign_battle = {'expanded':True}
        self.assertTrue(self.sync()[0])
        self.hud.campaign_battle = None
        self.hud.campaign_blessings_expanded = True
        self.assertTrue(self.sync()[0])
        self.hud.campaign_blessings_expanded = False
        self.hud.garrison_card = {'name':'Gate'}
        self.assertTrue(self.sync()[0])
        self.hud._native_input = EMPTY_INPUT
        self.assertIsNone(self.sync())

    def test_drag_and_popup(self):
        self.frame.canvas._map_gesture_area = (6,605,1034,718)
        self.assertFalse(self.sync()[0])
        self.owner._map_dragging = True
        self.assertTrue(self.sync()[0])
        self.owner._map_dragging = False
        self.hud.map_popup = {'_bounds':(1,2,3,4)}
        self.assertFalse(self.sync()[0])  # popup is not on the presented frame yet
        self.frame.map_popup_bounds=(1,2,3,4)
        self.assertTrue(self.sync()[0])
        self.hud.minimap_enabled=False
        self.assertIsNone(self.sync())
        self.assertFalse(self.owner.cheat_states['mouse_pointer'])

    def test_wallet_and_master(self):
        self.hud.hud_enabled = False
        self.owner._wallet_prompt = Obj(top=Obj(winfo_id=lambda:66), rect=(1,2,3,4))
        self.assertEqual(self.sync(), (True,None,66,()))
        self.owner._wallet_prompt = None
        self.assertIsNone(self.sync())
        self.owner.cheat_states['mouse_pointer'] = True
        self.assertEqual(self.sync(), (True,None,None,()))
        self.owner._hud_window_state = None
        self.assertIsNone(self.sync())
        self.assertTrue(self.owner.cheat_states['mouse_pointer'])

    def test_launcher_and_search(self):
        self.owner.hud_launcher=Obj(shown=(1,2),hwnd=67)
        self.owner._advisor_search_hwnd=70
        self.owner._map_search_hotspot=Obj(window_for=lambda _:71)
        self.assertEqual(self.sync(), (True,67,None,()))
        self.assertEqual(self.pointer.inputs,(70,71))
        self.hud.is_visible=False
        self.assertIsNone(self.sync())
        self.pointer.backend.HudPointerDestroy.assert_called_once_with(17)

    def test_compatibility_reuses_canvas(self):
        self.hud._native_layout_active=False
        self.hud.canvas=Obj(_campaign_blessings_hit=(1,2,3,4))
        self.assertEqual(self.sync()[-1], ((1,2,3,4),))
        self.hud.canvas._campaign_blessings_hit=None
        self.assertIsNone(self.sync())


if __name__ == '__main__':
    unittest.main()
