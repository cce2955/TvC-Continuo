import copy, unittest
from roll_heal_trace import HealTrace
from test_roll_capture import Memory
from roll_capture_memory import sample

class HealTests(unittest.TestCase):
    def setUp(self):
        self.m=Memory();p=self.m.p
        for o,v in [(0x14,19),(0x24,40000),(0x28,14720),(0x2c,24832),(0x1e8,0x160),(0x30,120),(0x34,-20),(0x38,1)]:self.m.word(p+o,v)
        self.s=sample(self.m.read,require_training=False);self.s['host_monotonic_ns']=0
    def step(self,t,hp=14720,pool=24832,action=0x160,adjust=0):
        s=copy.deepcopy(self.s);s['host_monotonic_ns']=t;a=s['actors'][0];a.update(hp=hp,hp_pool=pool,action=action);a['health_native'].update(hp_adjust=adjust,pool_adjust=0,pool_expand=0);return s
    def test_fields(self):
        h=self.s['actors'][0]['health_native'];self.assertEqual((h['hp_adjust'],h['pool_adjust'],h['pool_expand']),(120,-20,1))
    def test_heal_event(self):
        h=HealTrace();h.tick(self.step(0));h.tick(self.step(16_000_000,14840,adjust=120));h.tick(self.step(32_000_000,14960,adjust=120));e=h.tick(self.step(48_000_000,14960,action=1))[0];self.assertEqual(e['net_hp'],240);self.assertEqual(e['adjust_samples'][120],2);self.assertEqual(e['positive_deltas'][120],2)
    def test_no_roll_super_no_event(self):
        h=HealTrace();h.tick(self.step(0,action=1));h.tick(self.step(16_000_000,14840,action=1));self.assertFalse(h.active)
    def test_gap_disarms(self):
        h=HealTrace();h.tick(self.step(0));h.tick(self.step(16_000_000,14840));h.tick(self.step(400_000_000,14960));self.assertFalse(h.active)
    def test_mode_change_disarms(self):
        h=HealTrace();h.tick(self.step(0));h.tick(self.step(16_000_000,14840));s=self.step(32_000_000,14960);s['mode']=9;h.tick(s);self.assertFalse(h.active)
    def test_pool_ceiling_reported(self):
        h=HealTrace();h.tick(self.step(0));h.tick(self.step(16_000_000,14840,pool=24952));e=h.tick(self.step(32_000_000,14840,pool=24952,action=1))[0];self.assertEqual(e['end_pool']-e['start_pool'],120)
    def test_zero_pending_does_not_invent_rate(self):
        h=HealTrace();h.tick(self.step(0));h.tick(self.step(16_000_000,14840));e=h.tick(self.step(32_000_000,14840,action=1))[0];self.assertFalse(e['adjust_samples'])
if __name__=='__main__':unittest.main()
