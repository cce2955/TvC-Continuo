"""Frame Data presentation regressions; no emulator required."""
import unittest
from tvcgui.features.frame_data.focused_view import (
    FULL_CORE, active_ranges, protection_rows, atlas_markers, marker_text, ranges,
)

class FocusedViewTests(unittest.TestCase):
    def test_protection_is_visible_early(self):
        self.assertLess(FULL_CORE.index('invuln'),FULL_CORE.index('adv_block_observed'))
        self.assertLess(FULL_CORE.index('baroque_probe'),FULL_CORE.index('adv_block_observed'))
    def test_active2_is_not_automatically_a_second_hit(self):
        self.assertEqual(active_ranges({'active_start':5,'active_end':7,'active2_start':20,'active2_end':22}),[(5,7)])
    def test_active2_fallback(self):
        self.assertEqual(active_ranges({'active2_start':20,'active2_end':22}),[(20,22)])
    def test_segments_and_curated_windows(self):
        self.assertEqual(active_ranges({'active_start':5,'active_end':7,'hit_segments':[{'active_start':15,'active_end':16},{'active_start':21,'active_end':22}],'active_windows':[[50,60]]}),[(5,7),(15,16),(21,22)])
        self.assertEqual(active_ranges({'active_windows':[[5,7],[15,16],[21,22]]}),[(5,7),(15,16),(21,22)])
    def test_invalid_ranges(self):
        self.assertEqual(ranges([[None,2],[True,4],[-1,4],[7,6],[3,3],[float('inf'),8],[1.5,8],['2','4']]),[(2,4),(3,3)])
    def test_protection_unknown_not_absence(self):
        rows=protection_rows({'baroque_probe':'none','runtime_protection':{'invuln_ranges':[[1,3]]}})
        self.assertEqual(rows[0][1],[(1,3)])
        self.assertEqual(rows[1][2],'Not mapped')
        self.assertEqual(rows[4][2],'None observed')
    def test_explicit_empty_not_stale_runtime_fallback(self):
        rows=protection_rows({'baroque_ranges':[],'baroque_probe':'none','runtime_protection':{'baroque_ranges':[[1,20]]}})
        self.assertEqual(rows[4][1],[])
    def test_atlas_marker_exact_identity(self):
        self.assertIn('17: 999',marker_text(atlas_markers({'char_name':'Ryu','char_id':12},{'id':0x130,'kind':'special'})))
    def test_conflicting_or_unmapped_identity(self):
        for target,move in [({'char_name':'Ryu','char_id':13},{'id':0x130}),({'char_name':'Unknown'},{'id':0x130}),({'char_name':'Ryu'},{'id':0x130,'kind':'projectile'}),({'char_name':'Ryu'},{'id':'bad'})]:
            self.assertIsNone(atlas_markers(target,move))
    def test_marker_absence_not_a_cancel_denial(self):
        self.assertEqual(marker_text(atlas_markers({'char_name':'Ryu','char_id':12},{'id':0xffff})),'No exported markers')
        self.assertEqual(marker_text(None),'Unmapped identity')

if __name__=='__main__':unittest.main()
