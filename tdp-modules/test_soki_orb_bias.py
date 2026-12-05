import unittest,struct
from test_soki_research import Memory
from soki_memory import sample,Reject
from soki_orb_bias import OrbBias,block,matches,scan,NATURAL,START,ORIGINAL,REGIONS
class Tests(unittest.TestCase):
    def setUp(self):
        self.m=Memory();self.base=0x93000000;self.writes=[];self.events=[]
        self.m.put(self.base+START,ORIGINAL)
        for off,b in REGIONS:self.m.put(self.base+off,b)
        self.m.word(self.m.q+0x44a0,1)
        def write(a,b):self.writes.append((a,b));self.m.put(a,b);return True
        self.c=OrbBias(self.m.read,write,lambda k,**v:self.events.append((k,v)));self.c.context=self.c.identity(self.get());self.c.base=self.base
    def get(self):return sample(self.m.read)
    def val(self,b,p):return struct.unpack_from('>I',b,p-START)[0]
    def test_native(self):self.assertEqual(block(NATURAL),ORIGINAL)
    def test_bias(self):
        b=block((10,80,10));self.assertEqual((self.val(b,0xa950),self.val(b,0xa988)),(10,90))
        self.assertEqual([self.val(b,p) for p in (0xa96c,0xa9a4,0xa9c0)],[0,1,2])
    def test_force(self):
        for i,w in enumerate(((100,0,0),(0,100,0),(0,0,100))):
            b=block(w);self.assertEqual([self.val(b,p) for p in (0xa96c,0xa9a4,0xa9c0)],[i]*3)
    def test_bounds(self):
        for w in ((1,2,3),(-1,51,50),(1.5,48.5,50),(100,0)):
            self.assertRaises(Reject,block,w)
    def test_apply_restore(self):
        self.c.request(self.get(),(100,0,0));self.c.tick(self.get());self.assertTrue(matches(self.m.read,self.base,block((100,0,0))));self.assertTrue(self.c.stop(self.get(),True));self.assertTrue(matches(self.m.read,self.base));self.assertEqual(len(self.writes),2)
    def test_busy(self):
        self.m.word(self.m.q+0x1e8,0x130);self.c.request(self.get(),(100,0,0));self.c.tick(self.get());self.assertFalse(self.writes);self.m.word(self.m.q+0x1e8,1);self.c.tick(self.get());self.assertTrue(self.writes)
    def test_outstanding(self):
        self.m.word(self.m.q+0x4618,1);self.c.request(self.get(),(0,100,0));self.c.tick(self.get());self.assertFalse(self.writes)
    def test_bad_signature(self):
        self.m.word(self.base+START,0);self.c.request(self.get(),(100,0,0));self.c.tick(self.get());self.assertFalse(self.writes);self.assertTrue(self.c.locked)
    def test_failed_write(self):
        self.c.write=lambda a,b:False;self.c.request(self.get(),(100,0,0));self.c.tick(self.get());self.assertTrue(self.c.locked)
    def test_context_loss(self):
        self.c.request(self.get(),(100,0,0));self.c.tick(self.get());s=self.get();s['mode']=5;self.c.tick(s);self.assertTrue(self.c.locked)
    def test_scan(self):
        data=bytearray(0x10000)
        for o,b in REGIONS:data[o:o+len(b)]=b
        data[START:START+len(ORIGINAL)]=ORIGINAL
        def read(a,n):return bytes(data[a-self.base:a-self.base+n])
        events=list(scan(read,((self.base,self.base+len(data)),),chunk=0x1000));self.assertEqual([v for e,v in events if e=='found'],[self.base]);self.assertEqual(events[-1],('done',0))
    def test_relocated_header(self):
        self.m.word(self.base+12,0x80310000);self.assertTrue(matches(self.m.read,self.base))
if __name__=='__main__':unittest.main()
