"""Consolidated engine overlay: conservative stock association, no new writer."""
import struct
import unittest
from unittest.mock import patch
from tvcgui.tests.test_atlas_a75 import fixture, BASE
from tvcgui.features.frame_data import native_projectiles as N, projectile_engine as E, projectile_integration as F

class EngineCatalogTests(unittest.TestCase):
    def test_catalog_coverage(self):
        allrows=[r for a in E.CATALOG.values() for r in a['definitions']]
        self.assertEqual(len(allrows),271)
        self.assertEqual(sum(r['resource']=='effect' for r in allrows),58)
        self.assertEqual(sum(len(a['finishers']) for a in E.CATALOG.values()),21)
        self.assertEqual(len(E.CATALOG),32)
        for a,n in [('joe',17),('ptx',6),('yat',10),('ya2',9),('tek',12),('tkb',12),('roc',17)]:
            self.assertEqual(len(E.CATALOG[a]['definitions']),n)
    def test_unknown_layout_retains_direct_rows(self):
        hits,other,profile=E.resolve_engine(fixture(),BASE,'RYU')
        self.assertEqual(len(hits),4);self.assertIsNone(profile);self.assertFalse(other)
    def test_stock_effect_rows_have_no_write_authority(self):
        r=E.CATALOG['ptx']['definitions'][0];h=E._new_row(r,BASE,'PTX',{},None,1)
        row=F.projectile_row_from_hit(h)
        self.assertTrue(h['atlas_read_only']);self.assertEqual(h['addr'],0)
        self.assertEqual(h['engine_resource'],'Stock effect SEQ (not live)')
        self.assertEqual(row['damage'],r['words'][4]);self.assertIsNone(row['damage_addr'])
        for col in F.PROJECTILE_FIELD_INFO:
            self.assertIsNone(F.projectile_field_addr(row,col))
        with patch.object(F.P,'_write_u16') as w:
            self.assertFalse(F.write_projectile_value(row,'damage',20));w.assert_not_called()
    def test_live_base_properties_read_current_bytes(self):
        d=fixture();p=0x5000;r=dict(E.CATALOG['ryu']['definitions'][0],primary=p,geometry=0x3a6f0,motions=[],geometry_routes=[])
        struct.pack_into('>I',d,p+16,24000);struct.pack_into('>i',d,p+0x24,4)
        h=E._new_row(r,BASE,'RYU',{},d,1);row=F.projectile_row_from_hit(h)
        self.assertEqual(row['damage'],24000)
        self.assertEqual(F.format_projectile_value(row,'proj_engine_contact_limit'),'4')
        self.assertIsNone(F.projectile_field_addr(row,'proj_engine_contact_limit'))
    def test_guards_reject_changed_preparation(self):
        d=fixture();guard=[(0x3640,bytes(d[0x3640:0x3658]).hex())]
        self.assertTrue(E._guards(d,guard));d[0x3644]^=1
        self.assertFalse(E._guards(d,guard))
    def test_default_flags_and_signed_interval(self):
        r=dict(E.CATALOG['ptx']['definitions'][0]);r['words']=list(r['words']);r['words'][2]=2;r['words'][3]=0;r['words'][10]=0xffffffff
        f,_=E._base_fields(r,None,1)
        self.assertEqual((f['engine_default_hitstun'],f['engine_default_blockstun'],f['engine_clash_class'],f['engine_interval']),(17,12,'0x100',-1))
    def test_no_old_context_pointer_match(self):
        d=bytearray(0xa24);h=N.resolve(fixture(),BASE,'RYU')[0][0]
        struct.pack_into('>I',d,0x30,BASE);struct.pack_into('>II',d,0xa1c,BASE+0x5000,BASE+0x5068)
        self.assertIsNone(N.match_live_definition(d,BASE,[h]))
