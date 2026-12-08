"""A6.4 sampler-owned fence and team evidence; A4.5 projectile guard."""
import json, unittest, ast, math
from pathlib import Path
from types import SimpleNamespace
from tvcgui.engine import action_capture as C
from tvcgui.engine.team_timing import team_view, clock_state
from tvcgui.tests.test_atlas_a6 import blob,w
from tvcgui.tests.test_atlas_inspector import BASE,SLOT
from tvcgui.tests.test_atlas_capture import Clock
from tvcgui.tests.test_atlas_a44 import load,fn

class CaptureTests(unittest.TestCase):
    def test_sampler_fence_renews_after_stall(self):
        t=Clock();calls=[]
        c=C.ActionCapture(SLOT,BASE,12,clock=t,fence_check=lambda *a:calls.append(a))
        self.assertTrue(c.claim(SLOT));c.observe(SLOT,BASE,blob());t.step(.75)
        self.assertTrue(c.claim(SLOT));c.observe(SLOT,BASE,blob())
        self.assertEqual(c.total,2);self.assertEqual(c.errors,0);self.assertEqual(c.gaps,1);self.assertEqual(calls,[(SLOT,BASE,12)])
    def test_fence_failure_stops(self):
        t=Clock()
        def bad(*a):raise ValueError('wrong scene')
        c=C.ActionCapture(SLOT,BASE,12,clock=t,fence_check=bad)
        self.assertTrue(c.claim(SLOT));t.step(.3);self.assertFalse(c.claim(SLOT));self.assertFalse(c.running);self.assertIn('wrong scene',c.reason)
    def test_four_slots_shared_origin(self):
        t=Clock();lanes=[('P1-C2',BASE+0x10000,13),('P2-C1',BASE+0x20000,8),('P2-C2',BASE+0x30000,1)]
        c=C.ActionCapture(SLOT,BASE,12,clock=t,partner=lanes[0],opponents=lanes[1:])
        for slot,base,cid in [(SLOT,BASE,12)]+lanes:
            b=blob();w(b,4,{'P1-C1':0,'P2-C1':1,'P1-C2':2,'P2-C2':3}[slot]);w(b,0x14,cid)
            self.assertTrue(c.claim(slot));c.observe(slot,base,b)
        result=c.export();self.assertEqual(result['total'],1);self.assertEqual(result['partner']['total'],1);self.assertEqual([x['total'] for x in result['opponents']],[1,1]);json.dumps(result,allow_nan=False)
        c.finish('stop');self.assertTrue(all(not child.running for child in c.children()))
    def test_reject_alias(self):
        with self.assertRaises(ValueError):C.ActionCapture(SLOT,BASE,12,opponents=[('P2-C1',BASE,13)])
    def test_child_failure_does_not_stop_primary(self):
        t=Clock()
        def fence(slot,*a):
            if slot=='P1-C2':raise ValueError('missing')
        c=C.ActionCapture(SLOT,BASE,12,clock=t,partner=('P1-C2',BASE+0x10000,13),fence_check=fence)
        t.step(.3);self.assertFalse(c.claim('P1-C2'));self.assertTrue(c.claim(SLOT));self.assertFalse(c.partner.running);self.assertTrue(c.running)

class TeamTests(unittest.TestCase):
    def view(self,point,role,age=.01):return dict(last=SimpleNamespace(point_raw=point,role=role,partner_restriction=120),age=age,running=True)
    def test_role_disagreement(self):
        result=team_view([('P1-C1',self.view(1,0)),('P1-C2',self.view(0,1))]);self.assertEqual(result['point'],'P1-C1');self.assertIn('differs',result['status'])
    def test_ambiguous_or_stale(self):
        for p,q in [(self.view(1,0),self.view(1,1)),(self.view(0,0),self.view(0,0)),(self.view(1,1),self.view(0,0,.1)),(self.view(1,1,.001),self.view(0,0,.06))]:
            self.assertIsNone(team_view([('P1-C1',p),('P1-C2',q)])['point'])
    def test_clock_not_actionability(self):
        st=SimpleNamespace(gate_2118=0,freeze=1,delta=1);self.assertIn('gate set',clock_state(st));st.freeze=0;self.assertIn('not actionability',clock_state(st))
    def test_real_paired_fixture(self):
        path=Path('/mnt/data/atlas_action_capture(1).json')
        if not path.exists():self.skipTest('paired capture unavailable')
        d=json.loads(path.read_text());self.assertEqual(len(d['samples'])+len(d['partner']['samples']),4773)
        disagreements=sum(s['point_raw']!=s['role'] for s in d['samples']);self.assertEqual(disagreements,102)

class ProjectileTests(unittest.TestCase):
    def test_strict_display_opt_in_and_legacy(self):
        f=load({},['_atlas_projectile_visible'])['_atlas_projectile_visible']
        for kind,eligible in [('LINK-sphere',True),('LINK-line',False),('LINK-box',None),('root',None),('cand',None)]:
            p=SimpleNamespace(anchor_source=kind,atlas_eligible=eligible)
            self.assertEqual(f(p,('Atlas',False,False,True,True,True)),kind.startswith('LINK-') and eligible is True)
            self.assertTrue(f(p,('Compare',False,False,True,True,True)))
            self.assertTrue(f(p,('Legacy',False,False,True,True,True)))
            self.assertEqual(f(p,('Atlas',False,False,True,True,False)),eligible is not False)
    def test_projectile_allocations_use_clip(self):
        tree=fn('draw_projectile_hitbox','Overlay');calls=[n for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='Surface']
        self.assertEqual(len(calls),2)
        for c in calls:self.assertEqual(ast.unparse(c.args[0]),'bounds.size')
        self.assertEqual(sum(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='clip' for n in ast.walk(tree)),2)

if __name__=='__main__':unittest.main()
