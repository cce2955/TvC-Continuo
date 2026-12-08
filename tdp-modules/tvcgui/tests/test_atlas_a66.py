import unittest, copy
from dataclasses import replace
from tvcgui.engine.combat_evidence import correlate
from tvcgui.runtime.score_shadow import ScoreShadow
from tvcgui.runtime.state_engine import Observation, Event


def contact(t,lo,loss,raises,pending=12,freeze=0,action=1,prior=1,hp=48000):
    return dict(kind='contact_observation',slot='P2-C1',character_id=8,t=t,lo=lo,action=action,prior_action=prior,hp_loss=loss,hp_after=hp,timer_increases=raises,timers={'pending_freeze':pending},freeze=freeze)

class ContactTests(unittest.TestCase):
    def setUp(self):
        self.a=contact(.01,0,0,['hitstun']);self.b=contact(.025,.01,1200,[],hp=46800,action=64)
        self.lanes={'P2-C1':{'events':[self.a,self.b]},'P1-C1':{'events':[]},'P1-C2':{'events':[]}}
    def result(self):return correlate(self.lanes)['contact_episodes']
    def test_pair_preserves_edges_and_damage(self):
        r=self.result();self.assertEqual((r['raw_observations'],r['grouped_pairs']), (2,1));self.assertEqual(r['episodes'][0]['hp_loss'],1200);self.assertEqual(r['episodes'][0]['observations'],[self.a,self.b])
    def test_gap(self):
        self.b['lo']=.02;self.assertEqual(self.result()['grouped_pairs'],0)
    def test_hp_gain_barrier(self):
        self.lanes['P2-C1']['events'].append(dict(kind='hp_gain',t=.015));self.assertEqual(self.result()['grouped_pairs'],0)
    def test_repeated_damage(self):
        self.a['hp_loss']=100;self.assertEqual(self.result()['grouped_pairs'],0)
    def test_new_reaction(self):
        self.b['timer_increases']=['hitstun'];self.assertEqual(self.result()['grouped_pairs'],0)
    def test_freeze_transfer(self):
        self.b.update(timers={'pending_freeze':0},freeze=11);self.assertEqual(self.result()['grouped_pairs'],1)
    def test_ambiguous_candidates(self):
        for slot in ('P1-C1','P1-C2'):self.lanes[slot]['events']=[dict(kind='registration',slot=slot,t=.01,lo=0)]
        self.assertEqual(self.result()['grouped_pairs'],0)
    def test_unrelated_freeze(self):
        self.b['timers']['pending_freeze']=8;self.assertEqual(self.result()['grouped_pairs'],0)

class ShadowTests(unittest.TestCase):
    def setUp(self):
        self.s=ScoreShadow();self.o=Observation(0,director=0x80001000,phase=0,mode=2,timer_initial=99,counters=(0,)*6)
    def step(self,phase,**kw):
        self.o=replace(self.o,t=self.o.t+.025,phase=phase,**kw);self.s.step(self.o)
    def arm(self):self.step(0);self.step(4)
    def result(self,phase,**kw):self.step(phase,result_bits=0x104,result_bytes=0x01000000,p1_result=1,p2_result=0,**kw)
    def test_valid_result(self):
        self.arm();self.result(9);self.result(12);self.assertFalse(self.s.corroborated);self.result(11,counters=(1,0,0,1,0,0));self.assertTrue(self.s.corroborated);self.result(11);self.assertEqual(sum(e['kind']=='CORROBORATED' for e in self.s.history),1)
    def test_combat_counter_change(self):
        self.arm();self.step(4,counters=(1,0,0,1,0,0));self.result(9);self.result(12);self.assertTrue(self.s.invalid);self.assertFalse(self.s.corroborated)
    def test_midmatch_attach(self):
        self.step(4);self.result(9);self.result(12,counters=(1,0,0,1,0,0));self.assertFalse(self.s.armed)
    def test_training(self):
        self.step(0,mode=11,timer_initial=-120);self.step(4);self.result(9);self.result(12);self.assertFalse(self.s.armed)
    def test_rewind(self):
        self.arm();self.result(9);self.result(12,counters=(1,0,0,1,0,0));self.step(4);self.assertTrue(self.s.invalid)
    def test_conflict(self):
        self.arm();self.result(9);self.step(12,result_bits=0x102);self.assertTrue(self.s.invalid)
    def test_exit_counter(self):
        self.arm();self.result(9);self.result(12);self.step(None,director=0,counters=(1,0,0,1,0,0));self.assertTrue(any(e['kind']=='CORROBORATED' for e in self.s.history));self.assertFalse(self.s.armed)
    def test_missing_phase(self):
        self.arm();self.result(12,counters=(1,0,0,1,0,0));self.assertFalse(self.s.corroborated)
    def test_gap_invalidates(self):
        self.arm();self.s.step(replace(self.o,t=self.o.t+1));self.assertTrue(self.s.invalid)
    def test_double_ko(self):
        self.arm();self.step(9,result_bits=0x102);self.step(12,counters=(0,0,0,0,1,1));self.assertTrue(self.s.corroborated)
    def test_production_event_no_authority(self):
        self.s.step(self.o,[Event(self.o.t,'RESULT_OBSERVED',1,'P1')]);self.assertFalse(self.s.corroborated);self.assertEqual(self.s.history[-1]['kind'],'PRODUCTION_RESULT_OBSERVED')
    def test_unreadable_after_arm(self):
        self.arm();self.s.step(replace(self.o,status='torn_sample'));self.assertTrue(self.s.invalid)

if __name__=='__main__':unittest.main()
