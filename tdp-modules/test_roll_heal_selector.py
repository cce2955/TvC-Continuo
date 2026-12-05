import struct,unittest
from roll_heal_selector import HealSelector,rate_word,matches,scan,ORIGINAL,REGIONS,OFFSET,ANCHOR_OFFSET,M
from roll_capture_memory import sample,Reject
from test_roll_capture import Memory

class SelectorTests(unittest.TestCase):
    def setUp(self):
        self.mem=Memory();self.mem.word(self.mem.p+0x14,19);self.mem.word(self.mem.p+0x24,40000);self.mem.word(self.mem.p+0x28,20000);self.mem.word(self.mem.p+0x2c,25000);self.mem.word(self.mem.p+0x44a0,1)
        self.base=0x92500000;self.image=bytearray(M['seq_size']);self.events=[];self.writes=[]
        for off,data in REGIONS:self.image[off:off+len(data)]=data
        self.sel=HealSelector(self.read,self.write,lambda k,**kw:self.events.append((k,kw)))
        self.s=sample(self.read,require_training=False);self.sel.context=self.sel.identity(self.s);self.sel.base=self.base
    def read(self,a,n):
        if self.base<=a and a+n<=self.base+len(self.image):return bytes(self.image[a-self.base:a-self.base+n])
        return self.mem.read(a,n)
    def write(self,a,v):
        self.writes.append((a,v));struct.pack_into('>I',self.image,a-self.base,v);return True
    def test_native_integer(self):self.assertEqual(rate_word(100),ORIGINAL)
    def test_200percent(self):self.assertEqual(rate_word(200),240)
    def test_invalid_rate(self):
        for bad in (0,600,True,2.0):self.assertRaises(Reject,rate_word,bad)
    def test_rate_only(self):
        before=bytes(self.image);self.sel.apply(self.s,200);self.assertEqual(self.writes,[(self.base+OFFSET,rate_word(200))]);self.assertEqual(before[:OFFSET],self.image[:OFFSET]);self.assertEqual(before[OFFSET+4:],self.image[OFFSET+4:]);self.assertTrue(matches(self.read,self.base,rate_word(200)))
    def test_restore(self):
        before=bytes(self.image);self.sel.apply(self.s,500);self.assertTrue(self.sel.stop(self.s,immediate=True));self.assertEqual(before,self.image)
    def test_no_mid_super(self):
        self.mem.word(self.mem.p+0x1e8,0x160);self.assertRaises(Reject,self.sel.apply,self.s,200);self.assertFalse(self.writes)
    def test_wrong_character(self):
        self.mem.word(self.mem.p+0x14,20);self.assertRaises(Reject,self.sel.apply,self.s,200);self.assertFalse(self.writes)
    def test_wrong_scene(self):
        self.mem.word(self.mem.d+12,3);self.assertRaises(Reject,self.sel.apply,self.s,200);self.assertFalse(self.writes)
    def test_signature_changed(self):
        self.image[REGIONS[1][0]]^=1;self.assertRaises(Reject,self.sel.apply,self.s,200);self.assertTrue(self.sel.locked);self.assertFalse(self.writes)
    def test_scan_cross_boundary(self):
        results=list(scan(self.read,[(self.base,self.base+len(self.image))],chunk=ANCHOR_OFFSET+8));self.assertEqual([v for k,v in results if k=='found'],[self.base]);self.assertEqual(results[-1],('done',0))
    def test_scan_rejects_false_anchor(self):
        self.image[0]^=1;results=list(scan(self.read,[(self.base,self.base+len(self.image))]));self.assertFalse(any(k=='found' for k,v in results))
    def test_scan_two_matches(self):
        self.sel.scanner=iter([('found',self.base),('found',self.base+0x100000),('done',0)]);self.sel.pending=200;self.sel.hits=[];self.sel.tick(self.s);self.assertFalse(self.writes);self.assertIn('2 matches',self.sel.status)
    def test_scan_unreadable(self):
        self.sel.scanner=iter([('found',self.base),('done',1)]);self.sel.pending=200;self.sel.hits=[];self.sel.tick(self.s);self.assertFalse(self.writes);self.assertIn('1 unread',self.sel.status)
    def test_unverified_write_locks(self):
        self.sel.write=lambda a,v:False;self.assertRaises(Reject,self.sel.apply,self.s,200);self.assertTrue(self.sel.locked);self.assertFalse(self.sel.stop(self.s))
    def test_context_change_locks_if_modified(self):
        self.sel.apply(self.s,200);self.sel.invalidate('battle ended');self.assertTrue(self.sel.locked);self.assertFalse(self.sel.stop(self.s));self.assertEqual(len(self.writes),1)
    def test_apply_queued_when_idle(self):
        self.mem.word(self.mem.p+0x1e8,0x160);self.sel.request(self.s,200);self.sel.tick(self.s);self.assertFalse(self.writes);self.mem.word(self.mem.p+0x1e8,1);self.sel.tick(self.s);self.assertEqual(self.sel.rate,200)
    def test_cancel_queued_restore(self):
        self.sel.apply(self.s,200);self.sel.stop(self.s);self.assertEqual(self.sel.pending,100);self.sel.tick(self.s);self.assertEqual(self.sel.rate,100)
