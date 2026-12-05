import unittest,struct
from roll_capture_memory import sample,Reject,classify,ROOT,DIRECTOR,MODE,valid
class Memory:
    def __init__(self):
        self.m={};self.p=0x92400000;self.q=0x92410000;self.d=0x803EF000
        self.put(0x80000000,b'STKE08');self.word(DIRECTOR,self.d);self.word(MODE,11);self.put(self.d,bytes(64));self.word(self.d+12,4);self.word(self.d+0x38,-120);self.put(ROOT,bytes(28));self.word(ROOT,self.p);self.word(ROOT+8,self.q)
        for i,p,c in [(0,self.p,22),(1,self.q,12)]:
            self.put(p,bytes(0x4664));self.word(p+4,i);self.word(p+0x14,c);self.word(p+0x24,100000 if i==0 else 48000);self.word(p+0x28,90000 if i==0 else 48000);self.word(p+0x1e8,1)
        self.word(self.p+0x45fc,0x21);self.word(self.p+0x4618,30);self.word(self.p+0x461c,3);self.word(self.p+0x4480,768);self.word(self.p+0x4484,40);self.word(self.p+0x020c,132)
    def put(self,a,b):self.m.update((a+i,v) for i,v in enumerate(b))
    def word(self,a,v):self.put(a,struct.pack('>I',v&0xffffffff))
    def read(self,a,n):return bytes(self.m[a+i] for i in range(n)) if all(a+i in self.m for i in range(n)) else b''

from roll_capture_gui import changes
class Tests(unittest.TestCase):
    def setUp(self):
        self.m=Memory();self.m.word(self.m.p+0x14,19);self.m.word(self.m.p+0x24,40000);self.m.word(self.m.p+0x28,20000);self.m.word(self.m.p+0x2c,25000)
    def read(self):return sample(self.m.read,require_training=False)
    def test_roll_without_giant(self):
        a=self.read()['actors'][0];self.assertEqual(a['name'],'Roll');self.assertEqual(a['red_hp'],5000);self.assertFalse(a['roll']['charged'])
    def test_charge_puddles(self):
        a=self.read();self.m.word(self.m.p+0x4600,3);self.m.word(self.m.p+0x4604,5);b=self.read();d=changes(a,b)[0]['changes'];self.assertEqual(d['charged'],[False,True]);self.assertEqual(d['puddle_stacks_raw'],[0,5])
    def test_heal_other_slot(self):
        a=self.read();self.m.word(self.m.q+0x28,30000);b=self.read();self.assertEqual(changes(a,b)[0]['slot'],'P2-C1')
    def test_heal_self(self):
        a=self.read();self.m.word(self.m.p+0x28,28000);self.m.word(self.m.p+0x2c,28000);b=self.read();self.assertEqual(changes(a,b)[0]['changes']['hp'],[20000,28000])
    def test_no_roll(self):
        self.m.word(self.m.p+0x14,22);self.assertRaises(Reject,self.read)
    def test_no_scene(self):
        self.m.word(self.m.d+12,3);self.assertRaises(Reject,self.read)
    def test_bad_game(self):
        self.m.put(0x80000000,b'STKJ08');self.assertRaises(Reject,self.read)
    def test_no_cross_identity_delta(self):
        a=self.read();self.m.word(self.m.q+0x14,16);b=self.read();self.assertEqual(changes(a,b),[])

from roll_resource_control import RollControls
class ControlTests(unittest.TestCase):
    read=Tests.read
    def setUp(self):
        Tests.setUp(self);self.m.word(self.m.p+0x44a0,1);self.m.word(self.m.p+0x20c,0)
        self.events=[];self.c=RollControls(self.m.read,lambda a,v:(self.m.word(a,v) or True),lambda k,**kw:self.events.append(k))
    def test_set_charge(self):
        self.c.request(self.read(),'P1-C1','charge',1);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],1);self.assertFalse(self.c.jobs)
    def test_hold_puddles(self):
        self.c.request(self.read(),'P1-C1','puddles',5,True);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['puddle_stacks_raw'],5);self.m.word(self.m.p+0x4604,2);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['puddle_stacks_raw'],5)
    def test_spent_charge_rearms(self):
        self.m.word(self.m.p+0x4600,2);self.c.request(self.read(),'P1-C1','charge',1);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],3)
    def test_no_midattack_write(self):
        self.m.word(self.m.p+0x1e8,307);self.c.request(self.read(),'P1-C1','puddles',4);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['puddle_stacks_raw'],0)
    def test_invalid_stack(self):self.assertRaises(Reject,self.c.request,self.read(),'P1-C1','puddles',6)
    def test_gap_clears(self):
        self.c.request(self.read(),'P1-C1','charge',1,True);self.c.tick(None);self.assertFalse(self.c.jobs)
    def test_failed_write_locks(self):
        self.c.write=lambda a,v:False;self.c.request(self.read(),'P1-C1','charge',1);self.c.tick(self.read());self.assertTrue(self.c.locked);self.assertFalse(self.c.jobs)

    def test_clear_preserves_bit_two(self):
        self.m.word(self.m.p+0x4600,3);self.c.request(self.read(),'P1-C1','charge',0);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],2)
    def test_hold_accepts_native_charge(self):
        self.c.request(self.read(),'P1-C1','charge',1,True);self.m.word(self.m.p+0x4600,3);self.c.tick(self.read());self.assertNotIn('roll_write_attempt',self.events)
    def test_hold_rearms_after_spend(self):
        self.c.request(self.read(),'P1-C1','charge',1,True);self.m.word(self.m.p+0x4600,2);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],3)
    def test_spent_midattack_not_touched(self):
        self.c.request(self.read(),'P1-C1','charge',1,True);self.m.word(self.m.p+0x4600,2);self.m.word(self.m.p+0x1e8,0x134);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],2);self.assertIn('roll_request_blocked',self.events)
    def test_temporary_gap_retains_request(self):
        self.c.request(self.read(),'P1-C1','charge',1);self.c.gap('fighter/action changed during read');self.assertTrue(self.c.jobs);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],1)
    def test_hard_gap_cancels(self):
        self.c.request(self.read(),'P1-C1','charge',1,True);self.c.gap('active battle phase required');self.assertFalse(self.c.jobs)
    def test_unexpected_bits_rejected(self):
        self.m.word(self.m.p+0x4600,4);self.c.request(self.read(),'P1-C1','charge',1);self.c.tick(self.read());self.assertEqual(self.read()['actors'][0]['roll']['power_flags'],4)
    def test_request_logged(self):
        self.c.request(self.read(),'P1-C1','charge',1);self.assertIn('roll_request',self.events)

if __name__=='__main__':unittest.main()
