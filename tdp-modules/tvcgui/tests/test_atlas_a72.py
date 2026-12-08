import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from tvcgui.features.overlay.window_layer import sync_position
from tvcgui.features.frame_data.focused_view import range_text, ruler_ticks
from tvcgui.ui.workspace_navigation import card_tools

class OverlayLayerTests(unittest.TestCase):
    def setUp(self):
        self.con=SimpleNamespace(GWL_EXSTYLE=-20, WS_EX_TOPMOST=8, SWP_NOACTIVATE=16, SWP_NOOWNERZORDER=512, SWP_NOZORDER=4, SWP_NOMOVE=2, SWP_NOSIZE=1, SWP_HIDEWINDOW=128, SWP_SHOWWINDOW=64, HWND_TOPMOST=-1, HWND_NOTOPMOST=-2)
        self.gui=Mock(); self.gui.IsWindow.side_effect=lambda h:h in (1,2);self.gui.IsIconic.return_value=False;self.gui.GetWindowLong.return_value=0;self.gui.IsWindowVisible.return_value=True
    def sync(self,fg,style=0,rect=(3,4,640,480),dolphin=1):
        self.gui.GetForegroundWindow.return_value=fg;self.gui.GetWindowLong.return_value=style
        return sync_position(self.gui,self.con,dolphin,2,rect)
    def test_dolphin_focused(self):
        self.assertEqual(self.sync(1),(640,480));self.gui.SetWindowPos.assert_called_once_with(2,-1,3,4,640,480,528)
    def test_overlay_focused_hides(self):
        self.sync(2);self.gui.SetWindowPos.assert_called_once_with(2,-2,0,0,0,0,659)
    def test_unfocused_hides_and_demotes(self):
        self.assertEqual(self.sync(99,8),(640,480));self.gui.SetWindowPos.assert_called_once_with(2,-2,0,0,0,0,659)
    def test_hidden_unfocused_no_raise(self):
        self.gui.IsWindowVisible.return_value=False;self.sync(99);self.gui.SetWindowPos.assert_not_called()
    def test_refocus_shows_without_activation(self):
        self.gui.IsWindowVisible.return_value=False;self.sync(1);self.gui.SetWindowPos.assert_called_once_with(2,-1,3,4,640,480,592)
    def test_invalid_or_minimized_hides(self):
        for d,r,mini in [(0,None,False),(1,None,False),(1,(3,4,640,480),True)]:
            self.gui.SetWindowPos.reset_mock();self.gui.IsIconic.return_value=mini
            self.assertIsNone(self.sync(1,8,r,d));self.gui.SetWindowPos.assert_called_once_with(2,-2,0,0,0,0,659)
    def test_invalid_hidden_no_raise(self):
        self.gui.IsWindowVisible.return_value=False;self.assertIsNone(self.sync(2,0,None,0));self.gui.SetWindowPos.assert_not_called()

class TimelineTests(unittest.TestCase):
    def test_inclusive_duration(self):
        self.assertEqual(range_text([(5,8),(12,12),(15,18)]),'5–8 (4f)  •  12 (1f)  •  15–18 (4f)')
    def test_ticks_adapt(self):
        for end in (1,27,100,100000):
            for width in (100,400,1200):
                ts=ruler_ticks(end,width);self.assertEqual(ts[0],0);self.assertEqual(ts[-1],end);self.assertEqual(ts,sorted(set(ts)));self.assertLessEqual(len(ts),width//38+2)
    def test_dashboard_clones(self):
        self.assertEqual(card_tools('Dashboard'),('quick','frame','mission'));self.assertIn('frame',card_tools('Balance'));self.assertIn('mission',card_tools('Training'))

class ProjectileOverviewTests(unittest.TestCase):
    def test_legacy_rows_and_zero(self):
        from tvcgui.features.frame_data.projectile_integration import projectile_row_from_hit
        from tvcgui.features.frame_data.focused_view import projectile_properties
        mv=projectile_row_from_hit(dict(key='RYU',move='Hadoken L',addr=0x92340000,fmt='template',dmg=600,speed=2.5,accel=0.0,lifetime=60,radius=1.5),0)
        rows=projectile_properties(mv)
        self.assertEqual([x[0] for x in rows[:5]],['damage','proj_speed','proj_accel','proj_life','proj_radius'])
        self.assertEqual(rows[2],('proj_accel','Speed / Time Multiplier','0',True))
        self.assertFalse(next(x[3] for x in rows if x[0]=='proj_fmt'))
        self.assertNotIn('proj_arc',[x[0] for x in rows])
        self.assertEqual(projectile_properties({'kind':'normal','damage':600}),[])
    def test_no_backing_address_read_only(self):
        from tvcgui.features.frame_data.focused_view import projectile_properties
        mv={'_row_type':'projectile','_proj_hit':{'speed':2.5}}
        self.assertEqual(projectile_properties(mv),[('proj_speed','Projectile Speed','2.5',False)])
