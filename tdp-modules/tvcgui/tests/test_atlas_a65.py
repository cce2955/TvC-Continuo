import json, unittest, copy
from tvcgui.engine import combat_evidence as E, action_capture as C, fields as F
from tvcgui.engine.action_queue import decode
from tvcgui.tests.test_atlas_a6 import blob,w,f,BASE,SLOT,Clock


def fighter(slot,base,cid):
    b=blob();w(b,4,{'P1-C1':0,'P2-C1':1,'P1-C2':2,'P2-C2':3}[slot]);w(b,0x14,cid)
    for i,v in enumerate((base+F.DELTA,2,base+F.SHAPES,base+F.COMPANION,24)):w(b,F.PACKET+0x2a0+4*i,v)
    w(b,0x28,20000);w(b,0x2c,20000)
    return b

def row(b,t,slot=SLOT,base=BASE):return dict(t=t,**decode(slot,base,b).export(),combat=E.decode_combat(b,base))

class EvidenceTests(unittest.TestCase):
    def test_bulk_fields_and_invalid_packet(self):
        b=fighter(SLOT,BASE,12);w(b,0x1204,8);w(b,0x1210,12);w(b,0x1220,22);w(b,0x1228,3);w(b,0x2120,5)
        r=E.decode_combat(b,BASE);self.assertEqual([r[k] for k in E.TIMERS],[8,12,22,3,5]);self.assertEqual(r['registrations'],1)
        w(b,F.PACKET+0x2a8,0);r=E.decode_combat(b,BASE);self.assertFalse(r['packet_valid']);self.assertIsNone(r['registrations']);self.assertEqual(r['hp'],20000)
    def test_hp_validation(self):
        b=fighter(SLOT,BASE,12);w(b,0x2c,0xffffffff);r=E.decode_combat(b,BASE);self.assertEqual(r['hp'],20000);self.assertIsNone(r['aux_hp']);w(b,0x28,0xffffffff);self.assertIsNone(E.decode_combat(b,BASE)['hp'])
    def test_registration_reset_not_increment(self):
        b=fighter(SLOT,BASE,12);p=row(b,0);w(b,F.PACKET+0x7c,2);c=row(b,.01);self.assertEqual(E.edges(p,c)[0]['kind'],'registration')
        self.assertEqual(E.edges(c,dict(p,t=.02)),[])
        self.assertEqual(E.edges(p,dict(c,action=0x101)),[])
        self.assertEqual(E.edges(p,dict(c,clock=1)),[])
        self.assertEqual(E.edges(p,dict(c,t=.1)),[])
    def test_timer_and_hp_edges_separate(self):
        b=fighter(SLOT,BASE,12);p=row(b,0);w(b,0x28,18000);w(b,0x1210,10);c=row(b,.01)
        e=E.edges(p,c);self.assertEqual(len(e),1);self.assertEqual(e[0]['hp_loss'],2000);self.assertEqual(e[0]['timer_increases'],['hitstun'])
        w(b,0x28,20000);w(b,0x1210,0);e=E.edges(c,row(b,.02));self.assertEqual([x['kind'] for x in e],['hp_gain','timer_clear'])
    def test_contact_no_hp_loss(self):
        b=fighter(SLOT,BASE,12);p=row(b,0);w(b,0x1204,8);e=E.edges(p,row(b,.01));self.assertEqual(e[0]['hp_loss'],0);self.assertEqual(e[0]['timer_increases'],['blockstun'])
    def test_freeze_clear_not_advantage(self):
        b=fighter(SLOT,BASE,12);w(b,0x211c,1);p=row(b,0);w(b,0x211c,0);e=E.edges(p,row(b,.01));self.assertEqual(e[0]['cleared'],['active_freeze']);self.assertNotIn('advantage',e[0])
    def test_no_events_across_rejected_sample(self):
        t=Clock();c=C.ActionCapture(SLOT,BASE,12,clock=t);b=fighter(SLOT,BASE,12);c.observe(SLOT,BASE,b);c.reject(SLOT,'gap');t.step(.01);w(b,0x28,17000);c.observe(SLOT,BASE,b);self.assertEqual(c.combat_view()['events'],[])
    def test_bound(self):
        b=fighter(SLOT,BASE,12);p=row(b,0);w(b,F.PACKET+0x7c,2);c=row(b,.01);ev=E.CombatEvidence(1);ev.add(p,c);ev.add(p,c);self.assertEqual(ev.export()['counts']['registration'],2);self.assertEqual(ev.export()['dropped'],1)
    def test_full_capture_and_correlation(self):
        t=Clock();slots=[(SLOT,BASE,12),('P1-C2',BASE+0x10000,13),('P2-C1',BASE+0x20000,8),('P2-C2',BASE+0x30000,1)]
        c=C.ActionCapture(*slots[0],clock=t,partner=slots[1],opponents=slots[2:]);bs=[fighter(*s) for s in slots]
        for (slot,base,cid),b in zip(slots,bs):c.observe(slot,base,b)
        t.step(.01);w(bs[1],F.PACKET+0x7c,2);w(bs[2],0x28,18500);w(bs[2],0x1210,11)
        for (slot,base,cid),b in zip(slots,bs):c.observe(slot,base,b)
        d=c.export();x=d['combat_correlation']['contacts'][0];self.assertEqual(x['status'],'One observed direct candidate');self.assertEqual(x['candidates'][0]['slot'],'P1-C2');self.assertEqual(x['contact']['hp_loss'],1500);json.dumps(d,allow_nan=False)
        lanes={q['slot']:q['combat_evidence'] for q in [d,d['partner']]+d['opponents']}
        r=copy.deepcopy(x['candidates'][0]);r['slot']=SLOT;lanes[SLOT]['events']=[r];y=E.correlate(lanes)['contacts'][0];self.assertEqual(y['candidate_count'],2)
        r['slot']='P2-C2';lanes[SLOT]['events']=[];lanes['P2-C2']['events']=[r];self.assertEqual(E.correlate(lanes)['contacts'][0]['candidate_count'],1)
    def test_time_window_and_partial_coverage(self):
        c=dict(kind='contact_observation',slot='P2-C1',t=.10,lo=.09);r=dict(kind='registration',slot='P1-C1',t=.01,lo=0)
        lanes={'P2-C1':{'events':[c]},'P1-C1':{'events':[r]}}
        y=E.correlate(lanes)['contacts'][0];self.assertEqual(y['candidates'],[]);self.assertIn('not fully',y['status'])
        c['lo']=0;self.assertIn('Wide',E.correlate(lanes)['contacts'][0]['status'])
    def test_shared_candidate(self):
        r=dict(kind='registration',slot=SLOT,t=.02,lo=.01)
        c=dict(kind='contact_observation',slot='P2-C1',t=.02,lo=.01)
        d=dict(c,slot='P2-C2',t=.03)
        result=E.correlate({SLOT:{'events':[r]},'P2-C1':{'events':[c]},'P2-C2':{'events':[d]}})
        self.assertTrue(all(x['shared_candidate'] for x in result['contacts']))

if __name__=='__main__':unittest.main()
