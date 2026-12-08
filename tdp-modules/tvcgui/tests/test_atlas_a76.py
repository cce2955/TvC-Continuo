import struct, unittest
from unittest.mock import patch
from tvcgui.tests.test_atlas_a75 import fixture, BASE, TABLE, reader
from tvcgui.features.frame_data import native_projectiles as N, projectile_integration as F

class ProjectileMotionTests(unittest.TestCase):
    def test_motion_bounds(self):
        d=fixture();h=N.resolve(d,BASE,'RYU')[0][0];row=F.projectile_row_from_hit(h)
        self.assertEqual(F.format_projectile_value(row,'proj_max_speed'),'100')
        self.assertEqual(F.projectile_field_addr(row,'proj_max_speed'),BASE+0x509c)
        self.assertIsNone(F.projectile_field_addr(row,'proj_timer_init'))
        self.assertIsNone(F.projectile_field_addr(row,'proj_hitbox'))
        with patch.object(F.P,'_write_f32',return_value=True) as w:
            self.assertTrue(F.write_projectile_value(row,'proj_max_speed',12.0));w.assert_called_once_with(BASE+0x509c,12.0)
            with self.assertRaises(ValueError):F.write_projectile_value(row,'proj_min_speed',13.0)
    def test_modified_motion_revalidates(self):
        d=fixture();h=N.resolve(d,BASE,'RYU')[0][0]
        struct.pack_into('>ff',d,0x5094,1.2,2.0);struct.pack_into('>f',d,0x509c,12.0)
        fresh=N.verify_live(reader(d),TABLE,h);self.assertEqual(fresh['max_speed'],12)
        self.assertRaises(ValueError,N.validate_edit,fresh,'min_speed',13)
    def test_scan_unmapped_and_bounds(self):
        d=fixture();struct.pack_into('>I',d,0x5014,99)
        scan=N.scan_words(d,BASE,'RYU');r=scan['definitions'][0]
        self.assertEqual(r['format'],'unmapped');self.assertEqual(r['preview_bytes'],0xb0)
        self.assertEqual(r['actions'],[0x130]);self.assertEqual(r['words'][5]['u32'],99)
        self.assertEqual(len(scan['definitions']),4)
    def test_live_match(self):
        hits=N.resolve(fixture(),BASE,'RYU')[0];b=bytearray(0xa24);owner=0x92460000
        struct.pack_into('>I',b,0x30,owner);struct.pack_into('>II',b,0xa1c,BASE+0x5160,BASE+0x51c8)
        self.assertIsNone(N.match_live_definition(b,owner,hits));self.assertIsNone(N.match_live_definition(b,owner+4,hits))
        struct.pack_into('>I',b,0xa20,0);self.assertIsNone(N.match_live_definition(b,owner,hits))
