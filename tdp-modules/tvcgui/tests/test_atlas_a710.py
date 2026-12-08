"""Volnutt card layout coverage."""
import struct
import unittest
from tvcgui.tests.test_atlas_a75 import fixture, BASE, TABLE, reader
from tvcgui.features.frame_data import native_projectiles as N, projectile_integration as F


def variant(kind):
    d=fixture();x=0x5000;a=x+16
    if kind=='charge':
        h=(0x01010001,0,0xa,0x42);v=(12,1,0x2a0,0x200)
    elif kind=='gun':
        h=(0x10001,0,9,0x40042);v=(4,1,0x400,0x400)
    else:
        h=(0x0c010001,0x04000000,0x10c,0x23);v=(12,1,0x400,0x420)
        struct.pack_into('>I',d,x+0x80,0x400)
    struct.pack_into('>4I',d,x,*h)
    for off,value in zip((4,8,12,0x6c),v):struct.pack_into('>I',d,a+off,value)
    struct.pack_into('>I',d,a+0x50,0x404a4)
    return d


class VolnuttCards(unittest.TestCase):
    def test_variants_recognized(self):
        for kind in ('charge','gun','super'):
            d=variant(kind);h,u=N.resolve(d,BASE,'VOLNUTT')
            self.assertEqual((len(h),u),(4,0));self.assertEqual(h[0]['atlas_volnutt_group'],kind)
            self.assertEqual(N.scan_words(d,BASE,'VOLNUTT')['definitions'][0]['format'],h[0]['fmt'])
    def test_no_global_relaxation(self):
        for kind in ('charge','gun','super'):
            self.assertEqual(N.resolve(variant(kind),BASE,'RYU')[1],1)
    def test_guard_and_revalidate(self):
        d=variant('gun');h=N.resolve(d,BASE,'VOLNUTT')[0][0]
        struct.pack_into('>I',d,0x5010,20000);struct.pack_into('>f',d,0x5090,30)
        fresh=N.verify_live(reader(d),TABLE,h);self.assertEqual(fresh['speed'],30)
        self.assertEqual(N.expected_field_address(fresh,'dmg'),BASE+0x5012)
        struct.pack_into('>I',d,0x507c,999)
        with self.assertRaises(ValueError):N.verify_live(reader(d),TABLE,h)
    def test_super_common_fields_editable(self):
        d=variant('super');h=N.resolve(d,BASE,'VOLNUTT')[0][0];row=F.projectile_row_from_hit(h)
        self.assertEqual(row['damage_addr'],BASE+0x5012)
        self.assertEqual(F.projectile_field_addr(row,'proj_speed'),BASE+0x5090)
        self.assertIsNone(F.projectile_field_addr(row,'proj_timer_init'))
        self.assertIsNone(F.projectile_field_addr(row,'proj_super_radius'))
        self.assertEqual(N.verify_live(reader(d),TABLE,h)['fmt'],'volnutt_super_template')
        struct.pack_into('>I',d,0x364c,11)
        with self.assertRaises(ValueError):N.verify_live(reader(d),TABLE,h)
        struct.pack_into('>I',d,0x3644,3)
        self.assertFalse(any(x['fmt']=='volnutt_super_template' for x in N.resolve(d,BASE,'VOLNUTT')[0]))
    def test_truncated_and_invalid_motion(self):
        d=variant('charge');self.assertIsNone(N.classify(d,0x5000,0x50af,'VOLNUTT'))
        struct.pack_into('>f',d,0x5098,101)
        self.assertIsNone(N.classify(d,0x5000,0x50b0,'VOLNUTT'))
