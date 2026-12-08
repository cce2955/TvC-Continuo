"""Projectile profile rows and explicit discovery regression tests."""
import unittest
from unittest.mock import Mock, patch
from tvcgui.features.frame_data import workbench_v3 as W
from tvcgui.features.frame_data import projectile_integration as FPI

HIT = dict(key='RYU', move='Hadoken L', addr=0x92350000, fmt='template', dmg=600, speed=2.5, accel=0.0, lifetime=60)
MOVE = dict(id=0x130, kind='special', move_name='236A', abs=0x92340000)

class ProjectileCacheTests(unittest.TestCase):
    def test_profile_materialized_and_deduplicated(self):
        rows = W._merge_profile_projectiles([MOVE], [HIT, HIT, None, {}])
        self.assertIs(rows[0], MOVE)
        self.assertEqual(len(rows), 2)
        self.assertTrue(FPI.is_projectile_row(rows[1]))
        self.assertEqual(rows[1]['_proj_hit']['speed'], 2.5)
        self.assertEqual(rows[1]['_proj_hit']['accel'], 0.0)
        again = W._merge_profile_projectiles(rows, [HIT])
        self.assertEqual(len(again), 2)
        self.assertIs(again[1], rows[1])

    def test_empty_profile_does_not_remove_normal_moves(self):
        self.assertEqual(W._merge_profile_projectiles([MOVE], None), [MOVE])

    def test_missing_rows_starts_discovery_without_filtering(self):
        w = Mock()
        w._has_projectile_rows.return_value = False
        W.LeanFrameDataWindow._open_projectile_table(w)
        w._discover_projectiles.assert_called_once_with(legacy=False)
        w._scope_var.set.assert_not_called()
        w._apply_filters.assert_not_called()

    def test_empty_discovery_keeps_list(self):
        w = Mock(_closing=False)
        w._all_moves = [MOVE]
        W.LeanFrameDataWindow._finish_projectile_discovery(w, [], None, ())
        self.assertEqual(w._all_moves, [MOVE])
        self.assertFalse(w._projectile_scanning)
        w._apply_filters.assert_not_called()
        w._open_projectile_table.assert_not_called()

    def test_closed_window_discard(self):
        w = Mock(_closing=True)
        W.LeanFrameDataWindow._finish_projectile_discovery(w, [HIT], None, ())
        w._open_projectile_table.assert_not_called()
        w._status_var.set.assert_not_called()

    def test_busy_scan_does_not_start_second_worker(self):
        w = Mock(_projectile_scanning=True)
        with patch.object(W.threading, 'Thread') as thread:
            W.LeanFrameDataWindow._discover_projectiles(w)
        thread.assert_not_called()

if __name__ == '__main__':
    unittest.main()
