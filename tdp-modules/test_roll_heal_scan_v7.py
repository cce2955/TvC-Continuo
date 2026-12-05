import struct, unittest
import test_roll_heal_selector
from roll_heal_selector import matches,scan,REGIONS,ANCHOR_OFFSET,M
class ScanV7Tests(unittest.TestCase):
    def setUp(self):
        self.x=test_roll_heal_selector.SelectorTests(); self.x.setUp(); self.events=[]
    def runscan(self):
        x=self.x
        return list(scan(x.read,[(x.base,x.base+len(x.image))],diagnostic=lambda k,**kw:self.events.append((k,kw))))
    def test_header_relocation(self):
        struct.pack_into('>I',self.x.image,12,0x80796308)
        self.assertTrue(matches(self.x.read,self.x.base))
        self.assertIn(('found',self.x.base),self.runscan())
    def test_invalid_relocation(self):
        struct.pack_into('>I',self.x.image,12,0x99999999)
        self.assertFalse(matches(self.x.read,self.x.base))
        self.assertFalse(any(k=='found' for k,v in self.runscan()))
    def test_diagnostics_rejected(self):
        self.x.image[ANCHOR_OFFSET]^=1
        self.assertFalse(any(k=='found' for k,v in self.runscan()))
        self.assertTrue(any(k=='heal_scan_candidate_rejected' for k,v in self.events))
        self.assertEqual(self.events[-1][1]['raw_hits'][0],0)
        self.assertGreater(self.events[-1][1]['raw_hits'][1],0)
    def test_header_other_byte_rejected(self):
        struct.pack_into('>I',self.x.image,12,0x80796308);self.x.image[16]^=1
        self.assertFalse(matches(self.x.read,self.x.base))
    def test_multi_anchor_dedup(self):
        self.assertEqual([v for k,v in self.runscan() if k=='found'],[self.x.base])
        self.assertEqual(self.events[-1][1]['raw_hits'],[1,1,1])
