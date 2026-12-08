"""Roster-wide catalog write routing and effect identification regression tests."""
import hashlib
import struct
import unittest
from unittest.mock import patch
from tvcgui.features.frame_data import projectile_editable as E, projectile_integration as F, native_projectiles as N

BASE=0x90800000
class CatalogWrites(unittest.TestCase):
    def record(self):
        return {'resource':'fighter','primary':0x100,'header':'00'*16}
    def test_all_families_bounded(self):
        for family,n in [(0,72),(1,92),(3,56),(4,112)]:
            m={'offset':0x200,'family':family,'words':[0]*(n//4)}
            fields=E.field_map(self.record(),m,boundaries=[0x100,0x200,0x238])
            self.assertEqual(fields['dmg'],(0x110,'I'))
            self.assertEqual(fields['engine_interval'],(0x128,'i'))
            self.assertTrue(all(p+4<=0x238 for p,t in fields.values()))
            self.assertEqual('speed' in fields,family==0)
            self.assertNotIn('raw_primary_60',fields)
    def test_generic_write_exact_address(self):
        d=bytearray(0x400);m={'offset':0x200,'family':0,'words':[0]*18}
        h=E.attach({'atlas_native':True,'fmt':'engine_reference','move':'Prepared projectile'},self.record(),d,BASE,'test',m)
        row=F.projectile_row_from_hit(h)
        def write(addr,blob):d[addr-BASE:addr-BASE+len(blob)]=blob;return True
        with patch.object(F.P,'wbytes',side_effect=write):
            self.assertTrue(F.write_projectile_value(row,'damage',12345))
            self.assertTrue(F.write_projectile_value(row,'proj_engine_interval',-1))
        self.assertEqual(struct.unpack_from('>I',d,0x110)[0],12345)
        self.assertEqual(struct.unpack_from('>i',d,0x128)[0],-1)
        self.assertEqual(sum(v!=0 for v in d),6)
    def test_finisher_damage_address(self):
        h=E.attach({'atlas_native':True},self.record(),bytes(0x400),BASE,'test',finish=True)
        self.assertEqual(N.expected_field_address(h,'dmg'),BASE+0x108)
    def test_effect_locator_rejects_duplicate_and_changed_bytes(self):
        data=bytearray(range(128));struct.pack_into('>I',data,12,0x80790000)
        mask=bytearray(data);mask[12:16]=bytes(4);mask[100:104]=bytes(4)
        spec={'size':len(data),'anchor_offset':32,'anchor':data[32:64].hex(),'prefix':data[:12].hex(),'ranges':[(12,16),(100,104)],'digest':hashlib.sha256(mask).hexdigest()}
        mem=bytearray(1024);mem[240:368]=data
        read=lambda a,n:bytes(mem[a-BASE:a-BASE+n])
        with patch.dict(E.EFFECT_BINDINGS,{'test':spec}):
            self.assertEqual(E.find_effect(read,'test',lo=BASE,hi=BASE+len(mem),chunk=256)[0],BASE+240)
            mem[340:344]=b'EDIT';self.assertTrue(E.effect_matches(mem[240:368],'test'))
            mem[640:768]=data;self.assertIsNone(E.find_effect(read,'test',lo=BASE,hi=BASE+len(mem),chunk=256))
            mem[640:768]=bytes(128);mem[250]^=1;self.assertIsNone(E.find_effect(read,'test',lo=BASE,hi=BASE+len(mem),chunk=256))
