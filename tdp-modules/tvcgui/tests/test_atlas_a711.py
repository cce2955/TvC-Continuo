import unittest, struct
from unittest.mock import patch
from tvcgui.tests.test_atlas_a75 import fixture, BASE, TABLE, reader
from tvcgui.features.frame_data import native_projectiles as N, projectile_integration as F

class InventoryTests(unittest.TestCase):
    def test_reference_expansion_and_preserved_mapping(self):
        data=fixture(); rows,other=N.resolve_inventory(data,BASE,'RYU')
        self.assertEqual(len(rows),4);self.assertFalse(other)
        self.assertEqual([h['dmg'] for h in rows],[2400,2800,3200,3200])
        self.assertEqual(rows[0]['atlas_secondary_offsets'],[0x5068])
    def test_alternate_pair_not_writable(self):
        data=fixture();struct.pack_into('>I',data,0x3654,0x5600)
        rows,other=N.resolve_inventory(data,BASE,'RYU');h=rows[0]
        self.assertEqual(len(rows),4);self.assertFalse(other)
        self.assertEqual(h['fmt'],'unmapped_reference');self.assertEqual(h['atlas_secondary_offsets'],[0x5600])
        self.assertNotIn('dmg',h); row=F.projectile_row_from_hit(h)
        self.assertIsNone(row['damage']); self.assertIsNone(row['damage_addr'])
        for col in F.PROJECTILE_FIELD_INFO:
            self.assertIsNone(F.projectile_field_addr(row,col))
        with patch.object(F.P,'_write_u16') as write:
            self.assertFalse(F.write_projectile_value(row,'damage',123));write.assert_not_called()
    def test_multiple_secondary_pairs_preserved(self):
        data=fixture();struct.pack_into('>I',data,0x3b54,0x5600)
        h=N.resolve_inventory(data,BASE,'RYU')[0][2]
        self.assertEqual(h['atlas_secondary_offsets'],[0x51c8,0x5600]);self.assertEqual(len(h['atlas_pointer_pairs']),2)
        self.assertTrue(h['atlas_read_only'])
    def test_sentinel_not_a_card(self):
        data=fixture();struct.pack_into('>II',data,0x3650,0xffffffff,0xffffffff)
        rows,other=N.resolve_inventory(data,BASE,'RYU');self.assertEqual(len(rows),3);self.assertEqual(len(other),1)
        self.assertEqual(other[0]['reason'],'sentinel operands')
    def test_export_bounds(self):
        data=fixture();r=N.scan_inventory_words(data,BASE,'RYU')['definitions'][0]
        self.assertEqual(len(r['words'])*4,0x68);self.assertEqual(len(r['secondary_blocks'][0]['words'])*4,0x48)
    def test_revalidation_rejects_new_alternate_reference(self):
        data=fixture();h=N.resolve_inventory(data,BASE,'RYU')[0][2]
        struct.pack_into('>I',data,0x3b54,0x5600)
        with self.assertRaises(ValueError):N.verify_live(reader(data),TABLE,h)
    def test_unknown_layout_visible(self):
        data=fixture();struct.pack_into('>I',data,0x5014,99)
        rows,_=N.resolve_inventory(data,BASE,'RYU');self.assertEqual(len(rows),4);self.assertEqual(rows[0]['fmt'],'unmapped_reference')
    def test_layout_signature_ignores_editable_words(self):
        data=fixture();r,o=N.resolve_inventory(data,BASE,'RYU');s=N.inventory_signature(len(data),r,o)
        struct.pack_into('>I',data,0x5010,24000);struct.pack_into('>f',data,0x5090,20)
        r,o=N.resolve_inventory(data,BASE+0x10000,'RYU');self.assertEqual(s,N.inventory_signature(len(data),r,o))
        struct.pack_into('>I',data,0x3654,0x5600);r,o=N.resolve_inventory(data,BASE,'RYU')
        self.assertNotEqual(s,N.inventory_signature(len(data),r,o))
