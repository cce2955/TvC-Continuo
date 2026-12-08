import ast
import math
import struct
import unittest
from pathlib import Path
from tvcgui.engine import hitbox_gate as G, fields as F, capture
from tvcgui.tests.test_atlas_capture import blob, packet, Clock
from tvcgui.tests.test_atlas_inspector import BASE, SLOT, FakeMemory


def line_blob(flags=0x19, delay=-1.,duration=2.):
    b=blob()[:G.SPAN]
    struct.pack_into('>Iff',b,F.PACKET,flags,delay,duration)
    for i,flag in enumerate((0x53,0x51,0)):
        o=F.SHAPES+i*0x40;b[o+3]=flag
        struct.pack_into('>ff',b,o+0x24,1+i,2)
        struct.pack_into('>f',b,o+0x3c,1)
    return b

class GateTests(unittest.TestCase):
    def decode(self,b):return G.decode_line_packet(b,BASE,'P1',12)
    def test_active_both_gates(self):
        p=self.decode(line_blob());self.assertEqual(p.shapes(),[(0,1.,2.,1.,True)])
        self.assertEqual(self.decode(line_blob(0x1b)).shapes(),[])
    def test_pending_expired(self):
        p=self.decode(line_blob(0x18,2,3));self.assertEqual(p.shapes(),[]);self.assertEqual(len(p.shapes(pending=True)),2)
        self.assertTrue(all(not x[4] for x in p.shapes(pending=True)))
        p=self.decode(line_blob(0x18,-1,-.1));self.assertEqual(p.shapes(pending=True),[]);self.assertEqual(len(p.shapes(expired=True)),2)
    def test_unsupported_layout_and_identity(self):
        b=line_blob();struct.pack_into('>I',b,F.PACKET+0x2a4,1);self.assertIsNone(self.decode(b))
        b=line_blob();struct.pack_into('>I',b,4,2);self.assertIsNone(self.decode(b));self.assertIsNone(self.decode(b[:20]))
    def test_bad_geometry(self):
        b=line_blob();struct.pack_into('>f',b,F.SHAPES+0x3c,math.nan);self.assertEqual(self.decode(b).shapes(),[])
    def test_scene_fence(self):
        m=FakeMemory();f=G.SceneFence();self.assertTrue(f.check(m.read,1.));n=len(m.reads);self.assertTrue(f.check(m.read,1.1));self.assertEqual(len(m.reads),n)
        m.phase=9;self.assertFalse(f.check(m.read,1.3))
    def test_actual_renderer_adapter(self):
        # Extract the actual small adapter to exercise it without importing Windows/Pygame.
        path=Path(__file__).parents[1]/'features/hitboxes/renderer.py'
        tree=ast.parse(path.read_text(encoding='utf-8'))
        fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='_atlas_render_sample')
        reads=[];b=line_blob()
        def read(a,n):reads.append((a,n));return b
        class Preview:
            def sample(self,*args,**kwargs):return [(0,1.,2.,1.,True)]
            def end_action(self):pass
        env=dict(_atlas_gate=G,rbytes=read,math=math,read_hitboxes=lambda *a:[(1,2,1,0x53)],HITBOX=None,_read_hitbox_view_mode=lambda:'enhanced',ACTIVE_HITBOX_MAX_RENDER_RADIUS=8.,HITBOX_MAX_RENDER_RADIUS=4.)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),env)
        call=env[fn.name]; args=('P1',BASE,0x100,12,Preview(),7,None,None)
        shapes,status=call(*args,('Atlas',False,False),True);self.assertEqual(status[1],'Atlas');self.assertEqual(reads,[(BASE,G.SPAN)]);self.assertTrue(shapes[0][4])
        shapes,status=call(*args,('Compare',False,False),True);self.assertEqual(status[3],((0,),(0,)))
        struct.pack_into('>I',b,F.PACKET,0x18);shapes,status=call(*args,('Compare',False,False),True);self.assertEqual(status[3],((0,),()))
        shapes,status=call(*args,('Atlas',False,False),False);self.assertEqual(status[1],'Legacy fallback')

class Capture31Tests(unittest.TestCase):
    def setUp(self):self.clock=Clock();self.c=capture.Capture(SLOT,BASE,12,self.clock);self.b=blob()
    def send(self,flags,delay,duration):
        struct.pack_into('>Iff',self.b,F.PACKET,flags,delay,duration);self.c.observe(SLOT,BASE,self.b,packet());self.clock.step()
    def test_summary_retained_after_trim(self):
        self.send(0x18,2,3);self.send(0x19,-1,2);self.send(0x18,-1,-.1)
        self.clock.step(31);self.send(0,-1,-1);d=self.c.export();self.assertEqual(len(d['samples']),1);self.assertEqual(len(d['attack_summaries']),1);self.assertEqual(d['attack_summaries'][0]['active_samples'],1)
    def test_gap_separates_episodes(self):
        self.send(0x19,-1,2);self.clock.step(.2);self.send(0x19,-1,1);self.c.finish('stop');self.assertEqual(len(self.c.export()['attack_summaries']),2)
    def test_follow_switch_and_ambiguity(self):
        c=capture.Capture(SLOT,BASE,12,self.clock,follow_point=True)
        b2=blob();base2=BASE+0x10000
        struct.pack_into('>I',b2,4,2)
        struct.pack_into('>5I',b2,F.PACKET+0x2a0,base2+F.DELTA,2,base2+F.SHAPES,base2+F.COMPANION,24)
        def obs(slot,base,b,point):
            p=packet();p['point_active']=point;c.observe(slot,base,b,p);self.clock.step(.005)
        obs(SLOT,BASE,self.b,True);self.assertEqual(c.total,0)
        obs('P1-C2',base2,b2,False);obs(SLOT,BASE,self.b,True);self.assertEqual(c.total,1)
        obs('P1-C2',base2,b2,True);self.assertIsNone(c.last)
        obs(SLOT,BASE,self.b,False);obs('P1-C2',base2,b2,True)
        self.assertEqual(c.slot,'P1-C2');self.assertEqual(c.total,2);self.assertEqual(c.export()['samples'][-1]['slot'],'P1-C2')
        self.assertTrue(any(e['event']=='Point changed' for e in c.export()['events']))

if __name__=='__main__':unittest.main()
