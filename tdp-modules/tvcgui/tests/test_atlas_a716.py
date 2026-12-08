"""Native cancel prerequisites and named projectile operands."""
import struct
import unittest
from unittest.mock import patch
from tvcgui.features.frame_data import native_cancel_view as C, projectile_editable as E

class NativeCancelTests(unittest.TestCase):
    def test_catalog_counts(self):
        self.assertEqual(len(C.CATALOG),32)
        self.assertEqual(sum(len(v[3]) for v in C.CATALOG.values()),928)
        self.assertEqual(sum(map(len,C.LOCKOUTS.values())),760)
    def test_gate_semantics(self):
        blob=bytearray(0x4664)
        for p,v in ((0x58,0x400000),(0x44d8,999),(0x44d4,1),(0x44c4,1),(0x2c,100),(0x28,50)):
            struct.pack_into('>I',blob,p,v)
        result={(g,l):s for g,l,s,v in C.prerequisites(blob)}
        self.assertEqual(result['Baroque','Script lockout'],'Blocked')
        self.assertEqual(result['Baroque (normal)','Red health available'],'Pass')
        self.assertEqual(result['Jump','Remaining allowance'],'Pass')
        self.assertEqual(result['Air dash','Directional allowance'],'Blocked')
        self.assertEqual(result['Air dash','Three-button allowance'],'Pass')
    def test_named_offsets(self):
        r={'primary':0x100};m={'offset':0x200,'family':4,'words':[0]*28}
        fields=E.field_map(r,m,boundaries=[0x100,0x200,0x270])
        self.assertEqual(fields['hitstop_operand'],(0x118,'i'))
        self.assertEqual(fields['steer_base_turn'],(0x240,'f'))
        self.assertEqual(fields['steer_switch'],(0x258,'i'))
        self.assertEqual(fields['steer_target_z'],(0x268,'f'))
        self.assertNotIn('steer_base_turn',E.field_map(r,dict(m,family=0)))
    def test_override_guard(self):
        r={'primary':0x100,'sites':[0x70]};m={'offset':0x200,'family':0,'words':[0]*18}
        d=bytearray(0x400);struct.pack_into('>II',d,0x60,0x3f030020,7)
        spec=(0x100,0x200,0x70,0x60,[0x3f030020,7],[(0x68,'f','Delta X')],[0x130])
        with patch.dict(E.OVERRIDES,{'test':[spec]}):
            h=E.attach({},r,d,0x90800000,'test',m)
            self.assertEqual(E.address(h,'override_68'),0x90800068)
            self.assertEqual(E.payload(h,'override_68',2.5),struct.pack('>f',2.5))
            d[0x63]^=1
            self.assertNotIn('override_68',E.attach({},r,d,0x90800000,'test',m)['atlas_field_map'])
