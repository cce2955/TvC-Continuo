import copy,json,os,unittest
from pathlib import Path
from types import SimpleNamespace
from tvcgui.engine import action_capture as C, action_evidence as E
from tvcgui.engine.action_queue import decode
from tvcgui.engine.action_fence import check
from tvcgui.engine.snapshot import AtlasReader,SnapshotError
from tvcgui.tests.test_atlas_a6 import blob,w,f,BASE,SLOT,Clock
from tvcgui.tests.test_atlas_inspector import FakeMemory

class EvidenceTests(unittest.TestCase):
    def rows(self):
        b=blob();w(b,0x1ec8,0);w(b,0x211c,2)
        p=dict(t=0.,**decode(SLOT,BASE,b).export());w(b,0x1ec4,1);w(b,0x1ec8,1);w(b,0x1e8,0x102);w(b,0x211c,1);f(b,0x1d8,0);w(b,0x21c,0)
        c=dict(t=.016,**decode(SLOT,BASE,b).export());return p,c
    def test_collapsed_queue_not_strict_consumption(self):
        p,c=self.rows();e=E.transition(p,c);self.assertTrue(e['collapsed_queue']);self.assertTrue(e['candidate_matches_target']);self.assertFalse(e['retained_slot_changed']);self.assertTrue(e['freeze_transition']);self.assertEqual(e['source_frame'],5)
        c['action']=0x130;self.assertFalse(E.transition(p,c)['candidate_matches_target'])
    def test_identity_and_interval_fences(self):
        p,c=self.rows();c['t']=.09;self.assertIsNone(E.transition(p,c));c['t']=.01;c['base']+=4;self.assertIsNone(E.transition(p,c));c['base']-=4;c['slot']='P1-C2';self.assertIsNone(E.transition(p,c))
    def test_explicit_baseline(self):
        p,c=self.rows();r=E.replay(dict(samples=[p,c],events=[dict(t=.01,event='Gap')]));self.assertEqual(r['counts']['collapsed_queue'],0);self.assertEqual(r['routes'],[])
    def test_aggregate_and_bound(self):
        p,c=self.rows();ev=E.Evidence(1);ev.add(p,c);p['clock']=9.5;p['frame_operand']=7;ev.add(p,c);c['action']=0x130;ev.add(p,c);r=ev.export();self.assertEqual(r['route_overflow'],1);self.assertEqual(r['routes'][0]['observations'],2);self.assertEqual(r['routes'][0]['max_source_clock'],9.5);self.assertEqual(r['routes'][0]['max_source_frame'],7)
    def test_live_capture_gap_and_routes(self):
        t=Clock();c=C.ActionCapture(SLOT,BASE,12,clock=t);b=blob();w(b,0x1ec8,0);c.observe(SLOT,BASE,b);t.step(.01);w(b,0x1ec4,1);w(b,0x1ec8,1);w(b,0x1e8,0x102);c.observe(SLOT,BASE,b);self.assertEqual(c.counts['consumption_patterns'],0);self.assertEqual(c.evidence.counts['collapsed_queue'],1);c.reject(SLOT,'gap');t.step(.01);w(b,0x1e8,0x130);c.observe(SLOT,BASE,b);self.assertEqual(len(c.export()['evidence']['routes']),1)
    def test_real_capture_replay(self):
        p=Path(os.environ.get('ATLAS_ACTION_CAPTURE','/mnt/data/atlas_action_capture.json'))
        if not p.exists():self.skipTest('Original live capture unavailable')
        result=E.replay(json.loads(p.read_text()));self.assertEqual(result['counts'],dict(collapsed_queue=9,freeze_transition=8,held_clock=319,candidate_matches_target=6));self.assertEqual(len(result['routes']),27);self.assertEqual(sum(r['observations'] for r in result['routes']),32)
    def test_phase_schedule(self):
        t=Clock();c=C.ActionCapture(SLOT,BASE,12,clock=t);n=0
        for i in range(200):
            if c.claim(SLOT):n+=1
            self.assertFalse(c.claim(SLOT));t.step(.005)
        self.assertEqual(n,120)
    def test_partner_independent_capture(self):
        t=Clock();pbase=BASE+0x10000;c=C.ActionCapture(SLOT,BASE,12,clock=t,partner=('P1-C2',pbase,13));b=blob();other=blob();w(other,4,2);w(other,0x14,13);self.assertTrue(c.claim(SLOT));self.assertTrue(c.claim('P1-C2'));self.assertFalse(c.claim('P2-C1'));c.observe(SLOT,BASE,b);c.observe('P1-C2',pbase,other);t.step(.01);w(other,0x44a4,1);w(other,0x1e8,0x104);c.observe('P1-C2',pbase,other);r=c.export();self.assertEqual(r['total'],1);self.assertEqual(r['partner']['total'],2);self.assertEqual(r['partner']['evidence']['routes'][0]['character_id'],13);self.assertEqual(r['partner']['samples'][0]['t'],r['samples'][0]['t']);c.partner.finish('Partner lost');c.finish('Done');self.assertEqual(c.partner.reason,'Partner lost');self.assertFalse(c.claim('P1-C2'));json.dumps(r,allow_nan=False)
    def test_lightweight_fence(self):
        m=FakeMemory();r=AtlasReader(m.read);check(r,SLOT,BASE,12);self.assertLessEqual(max(n for _,n in m.reads),0x30);m.phase=3
        with self.assertRaises(SnapshotError):check(r,SLOT,BASE,12)
        m.phase=4;m.flip=True
        with self.assertRaises(SnapshotError):check(r,SLOT,BASE,12)

if __name__=='__main__':unittest.main()
