import json
import struct
import unittest
from tvcgui.engine import capture, fields as F
from tvcgui.tests.test_atlas_inspector import fixture, BASE, SLOT

class Clock:
    def __init__(self):self.t=0.0
    def __call__(self):return self.t
    def step(self,n=1/60):self.t+=n

def blob():
    b=fixture();b.extend(bytes(0x44A4-len(b)));return b

def packet(mask=0):
    return dict(char_id=12,action_id=256,current_hp=20000,hitstun_remaining=0,blockstun_remaining=0,reaction_timer_remaining=0,point_active=True,hitbox_mask=mask)

class CaptureTests(unittest.TestCase):
    def setUp(self):self.clock=Clock(); self.c=capture.Capture(SLOT,BASE,12,self.clock); self.b=blob()
    def send(self,mask=0):self.c.observe(SLOT,BASE,self.b,packet(mask));self.clock.step()
    def test_throttle(self):
        self.assertTrue(self.c.claim(SLOT));self.assertFalse(self.c.claim(SLOT));self.assertFalse(self.c.claim('P1-C2'))
        self.assertTrue(self.c.claim('P2-C1'));self.clock.step();self.assertTrue(self.c.claim(SLOT))
    def test_lifecycle(self):
        struct.pack_into('>Iff',self.b,F.PACKET,0x18,2,4);self.send()
        struct.pack_into('>Iff',self.b,F.PACKET,0x19,-1,3);self.send(1)
        struct.pack_into('>I',self.b,F.PACKET+0x7C,2);self.send(0)
        struct.pack_into('>Iff',self.b,F.PACKET,0x18,-1,-.1);self.send()
        v=self.c.view();self.assertEqual(v['total'],4);self.assertEqual(v['peak'],2);self.assertEqual(v['disagreements'],1)
        self.assertEqual(v['last_active'].collision.registrations,2)
        self.assertIn('Registration counter changed',[x['event'] for x in v['recent']]);json.dumps(self.c.export(),allow_nan=False)
    def test_gap(self):
        self.send();self.c.reject(SLOT,'missing');self.send();self.assertEqual(self.c.gaps,1)
        self.clock.step(.2);self.send();self.assertEqual(self.c.gaps,2)
    def test_bad_identity(self):
        self.c.observe(SLOT,BASE,self.b[:20],packet());self.assertEqual(self.c.errors,1)
        struct.pack_into('>I',self.b,4,1);self.send();self.assertEqual(self.c.total,0)
    def test_opponents(self):
        struct.pack_into('>I',self.b,4,1);p=packet();self.c.observe('P2-C1',BASE+0x10000,self.b,p);self.clock.step();p['current_hp']=18000
        self.c.observe('P2-C1',BASE+0x10000,self.b,p)
        self.assertIn('Opponent HP changed',[e['event'] for e in self.c.export()['events']]);self.assertEqual(self.c.total,0)
    def test_bound(self):
        for _ in range(2000):self.send()
        data=self.c.export();self.assertLessEqual(len(data['samples']),1800);self.assertLessEqual(data['samples'][-1]['t']-data['samples'][0]['t'],30)
    def test_stop(self):
        self.send();self.c.finish('done');self.send();self.assertEqual(self.c.total,1);self.assertFalse(self.c.claim(SLOT))
    def test_registry(self):
        s=capture.start(SLOT,BASE,12)
        try:self.assertIs(capture.current(),s);self.assertRaises(RuntimeError,capture.start,SLOT,BASE,12)
        finally:capture.stop(s)
        self.assertIsNone(capture.current())
    def test_sphere_unknown(self):
        struct.pack_into('>I',self.b,F.PACKET+0x2A4,1);self.send(1);self.assertIsNone(self.c.export()['samples'][0]['disagreement'])
    def test_same_action_reset(self):
        self.send();struct.pack_into('>f',self.b,F.ACTION_CLOCK,1);self.send();self.assertIn('Action change / clock reset',[e['event'] for e in self.c.export()['events']])

if __name__=='__main__':unittest.main()
