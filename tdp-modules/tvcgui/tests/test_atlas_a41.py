"""Extended direct descriptors and honest comparison accounting."""
import ast
import math
import struct
import unittest
from pathlib import Path
from tvcgui.engine import hitbox_gate as G, fields as F
from tvcgui.tests.test_atlas_capture import blob
from tvcgui.tests.test_atlas_inspector import BASE


def extended_blob(flags=0x19, delay=-1., duration=2.):
    b = blob()[:G.EXTENDED_SPAN]
    struct.pack_into('>Iff', b, F.PACKET, flags, delay, duration)
    # Explicitly clear all shape records; do not depend on fixture defaults.
    b[F.SHAPES:G.EXTENDED_SPAN] = bytes(G.EXTENDED_SPAN-F.SHAPES)
    for i, flag in ((0, 0x53), (3, 0x53), (23, 0x53), (8, 0x51)):
        o = F.SHAPES + i*0x40
        b[o+3] = flag
        struct.pack_into('>ff', b, o+0x24, float(i), 2.)
        struct.pack_into('>f', b, o+0x3c, 1.)
    return b


class ExtendedGateTests(unittest.TestCase):
    def decode(self, b):
        return G.decode_line_packet(b, BASE, 'P1', 12)

    def test_spans_and_last_descriptor(self):
        b = extended_blob(); p = self.decode(b)
        self.assertEqual(G.EXTENDED_SPAN, F.COMPANION)
        self.assertEqual(len(p.boxes), 24)
        self.assertEqual([x[0] for x in p.shapes()], [0,3,23])
        self.assertEqual(p.shapes()[-1], (23,23.,2.,1.,True))
        self.assertEqual([x[0] for x in self.decode(b[:G.SPAN]).shapes()], [0])

    def test_all_24_eligible(self):
        b = extended_blob()
        for i in range(24):
            o = F.SHAPES+i*0x40; b[o+3] = 3
            struct.pack_into('>f',b,o+0x3c,1.)
        self.assertEqual([x[0] for x in self.decode(b).shapes()], list(range(24)))

    def test_layout_and_partial_rejection(self):
        b = extended_blob()
        self.assertIsNone(self.decode(b[:-1]))
        struct.pack_into('>I',b,F.PACKET+0x2B0,23)
        self.assertIsNone(self.decode(b))

    def test_invalid_geometry_and_inhibit(self):
        b = extended_blob(); struct.pack_into('>f',b,F.SHAPES+23*0x40+0x3c,math.nan)
        self.assertEqual([x[0] for x in self.decode(b).shapes()], [0,3])
        struct.pack_into('>I',b,F.PACKET,0x1b)
        self.assertEqual(self.decode(b).shapes(), [])

    def test_diagnostic_geometry(self):
        p = self.decode(extended_blob(0x18,2,3))
        self.assertEqual(p.shapes(), [])
        self.assertEqual([x[0] for x in p.shapes(pending=True)],[0,3,8,23])
        self.assertFalse(any(x[4] for x in p.shapes(pending=True)))
        p = self.decode(extended_blob(0x18,-1,-.1))
        self.assertEqual([x[0] for x in p.shapes(expired=True)],[0,3,8,23])

    def test_stats_separate_extra_and_active(self):
        c = G.ComparisonStats().observe(((),()),())
        c = c.observe(((0,),(0,)),(3,23))
        c = c.observe(((1,),()),())
        c = c.observe(((),()),(23,))  # extra-only is not common active
        c = c.observe(None, fallback=True)
        self.assertEqual((c.total,c.different,c.active,c.active_different), (4,1,2,1))
        self.assertEqual((c.extended,c.extra_active,c.extra_max,c.fallback),(4,2,2,1))
        c = c.observe(((0,),(0,)))
        self.assertEqual((c.total,c.active,c.extended),(5,3,4))

    def test_adapter_extended_and_fallback(self):
        path = Path(__file__).parents[1]/'features/hitboxes/renderer.py'
        fn = next(x for x in ast.parse(path.read_text(encoding='utf-8')).body if isinstance(x,ast.FunctionDef) and x.name=='_atlas_render_sample')
        reads=[]; b=extended_blob(); preview_calls=[]
        def read(a,n): reads.append((a,n)); return b[:n]
        class Preview:
            def sample(self,action,frame,profiled,boxes,*a,**kw):
                preview_calls.append(len(boxes)); return [(0,0.,2.,1.,True)]
            def end_action(self): pass
        env=dict(_atlas_gate=G,rbytes=read,math=math,read_hitboxes=lambda *a:[(0,2,1,0x53)],HITBOX=None,_read_hitbox_view_mode=lambda:'live',ACTIVE_HITBOX_MAX_RENDER_RADIUS=8.,HITBOX_MAX_RENDER_RADIUS=4.)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),env)
        call=env[fn.name]; args=('P1',BASE,0x100,12,Preview(),7,None,None)
        shapes,status=call(*args,('Compare',False,False,True),True)
        self.assertEqual(preview_calls,[3]); self.assertEqual(reads,[(BASE,G.EXTENDED_SPAN)])
        self.assertEqual(status[3],((0,),(0,))); self.assertEqual(status[4],(3,23))
        self.assertEqual([x[0] for x in shapes],[0])
        shapes,status=call(*args,('Atlas',False,False,True),True)
        self.assertEqual([x[0] for x in shapes],[0,3,23])
        shapes,status=call(*args,('Atlas',False,False,False),True)
        self.assertEqual(reads[-1],(BASE,G.SPAN)); self.assertEqual([x[0] for x in shapes],[0])
        env['rbytes']=lambda a,n:b[:G.SPAN]  # backend returns short, otherwise valid read
        shapes,status=call(*args,('Atlas',False,False,True),True)
        self.assertEqual(status[1],'Legacy fallback'); self.assertIsNone(status[4])
        self.assertEqual([x[0] for x in shapes],[0])

if __name__=='__main__': unittest.main()
