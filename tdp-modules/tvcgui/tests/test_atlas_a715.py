"""Native snapshot and strict linked geometry regressions (no Dolphin writes)."""
import ast
import math
import struct
import unittest
from pathlib import Path
from types import SimpleNamespace
from tvcgui.engine import hitbox_gate as G, fields as F
from tvcgui.tests.test_atlas_a41 import extended_blob
from tvcgui.tests.test_atlas_inspector import BASE
from tvcgui.tests.test_atlas_a42 import header, records, BASE as LINK, OWNER
from tvcgui.engine import projectile_gate as P

PATH = Path(__file__).parents[1] / 'features/hitboxes/renderer.py'
TREE = ast.parse(PATH.read_text(encoding='utf-8'))

def load(ns, *names):
    nodes = [n for n in TREE.body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(PATH), 'exec', flags=__import__('__future__').annotations.compiler_flag), ns)
    return ns

class NativeSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.blob=extended_blob(); self.calls=[]
        self.ns=load(dict(_atlas_gate=G,rbytes=self.read,lookup_frame_data=lambda rows,slot,action:action,
                    ACTION_COUNTER_FRAME_BIAS=-1.,ACTION_COUNTER_MIN=0.,ACTION_COUNTER_MAX=600.,
                    ACTIVE_HITBOX_MAX_RENDER_RADIUS=8.,HITBOX_MAX_RENDER_RADIUS=4.), '_atlas_current_attack')
        self.preview=SimpleNamespace(end_action=lambda:None)
    def read(self,a,n):
        self.calls.append((a,n)); return self.blob[:n]
    def sample(self, opts=('Atlas',True,True,True,True,True), compatible=True):
        return self.ns['_atlas_current_attack']('P1',BASE,12,self.preview,opts,compatible,{})
    def test_action_and_geometry_from_one_read(self):
        for action in (0x100,0x101,0x130,0x132):
            struct.pack_into('>I',self.blob,0x1e8,action)
            struct.pack_into('>f',self.blob,F.ACTION_CLOCK,4.)
            fd,frame,shapes,status=self.sample()
            self.assertEqual((fd,frame,status[1]),(action,3,'Atlas'))
            self.assertEqual([x[0] for x in shapes],[0,3,23])
        self.assertEqual(self.calls,[(BASE,G.EXTENDED_SPAN)]*4)
    def test_no_stale_active_geometry(self):
        self.assertTrue(self.sample()[2])
        struct.pack_into('>Iff',self.blob,F.PACKET,0x18,-1.,-1.)
        self.assertEqual(self.sample()[2],[])
        struct.pack_into('>Iff',self.blob,F.PACKET,0x18,-1.,-.1)
        self.assertTrue(self.sample()[2]); self.assertFalse(any(x[4] for x in self.sample()[2]))
    def test_reject_invalid_or_unavailable(self):
        self.assertIsNone(self.sample(compatible=False)); self.assertFalse(self.calls)
        self.assertIsNone(self.sample(('Compare',True,True,True,True,True))); self.assertFalse(self.calls)
        struct.pack_into('>I',self.blob,0x1e8,0xffff)
        self.assertIsNone(self.sample())
        self.blob=self.blob[:-4]; self.assertIsNone(self.sample())
    def test_default_preset(self):
        assignment=next(n for n in TREE.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='_atlas_options' for t in n.targets))
        self.assertEqual(ast.literal_eval(assignment.value),('Atlas',True,True,True,True,True))

class LinkedTests(unittest.TestCase):
    def test_active_shapes_use_same_records_and_matrix(self):
        from dataclasses import dataclass
        from typing import Optional,List
        matrix=0x92001000; reads=[]; matrix_reads=[]; obs=[]
        for typ in (1,2):
            rec=records(typ); stride=P.STRIDES[typ]; h=header(typ)
            for i in range(5):
                if typ==1: struct.pack_into('>I3f',rec,i*stride+4,matrix,1.,2.,3.)
                else: struct.pack_into('>II6f',rec,i*stride+4,matrix,matrix,1.,2.,3.,4.,5.,6.)
            def read(a,n):
                reads.append((a,n)); return h if a==LINK+0x30 else rec if a==LINK+P.STORAGE[typ] else None
            def mread(a):
                matrix_reads.append(a); return (1.,0.,0.,0.,0.,1.,0.,0.,0.,0.,1.,0.)
            def unexpected(*a): raise AssertionError('unexpected scalar geometry read')
            ns=load(dict(dataclass=dataclass,List=List,Optional=Optional,struct=struct,math=math,_atlas_projectile=P,
              _overlay_span=read,rd32=unexpected,_rf=unexpected,_owner_slot_name=lambda x:'P1' if x==OWNER else None,
              _overlay_matrix_values=mread,LINKED_COLLIDER_OFF_TYPE=0x308,LINKED_COLLIDER_OFF_SHAPES=0x30c,LINKED_COLLIDER_OFF_COUNT=0x314,
              LINKED_COLLIDER_TYPE_SPHERE=1,LINKED_COLLIDER_TYPE_LINE=2,LINKED_COLLIDER_TYPE_BOX=3,
              LINKED_SPHERE_STRIDE=0x18,LINKED_LINE_STRIDE=0x40,LINKED_BOX_STRIDE=0x20,LINKED_COLLIDER_MAX_SHAPES=32),
              'ProjectileActorState','_native_linked_point','_matrix_transform_point','_read_linked_collider_object')
            reads.clear();matrix_reads.clear();obs.clear()
            out=ns['_read_linked_collider_object'](LINK,0,OWNER,obs,strict_native=True)
            self.assertEqual(len(out),2);self.assertTrue(all(x.atlas_eligible for x in out))
            self.assertEqual(matrix_reads,[matrix]);self.assertEqual(len(reads),2)
            self.assertEqual((out[0].x,out[0].y,out[0].z),(1.,2.,3.) if typ==1 else (4.,5.,6.))
            self.assertEqual(len(obs),1)
            h=header(typ,flags=0x18);matrix_reads.clear()
            self.assertEqual(ns['_read_linked_collider_object'](LINK,0,OWNER,obs,strict_native=True),[])
            self.assertEqual(matrix_reads,[])
    def test_strict_pool_skips_unmatched(self):
        from typing import List
        calls=[]
        ns=load(dict(List=List,LINKED_COLLIDER_POOL_BASES=(LINK,),LINKED_COLLIDER_POOL_COUNT=48,
                     LINKED_COLLIDER_POOL_STRIDE=0x1544,LINKED_COLLIDER_TO_ACTOR_DELTA=0,
                     _read_linked_collider_object=lambda *a,**k:calls.append((a,k)) or []),'_read_all_linked_collision_objects')
        ns['_read_all_linked_collision_objects']({LINK:SimpleNamespace(owner=OWNER)},[],strict_native=True)
        self.assertEqual(len(calls),1);self.assertEqual(calls[0][0][0],LINK)
        calls.clear();ns['_read_all_linked_collision_objects']({},[],strict_native=True);self.assertFalse(calls)
        ns['_read_all_linked_collision_objects']({},[]);self.assertEqual(len(calls),48)

if __name__=='__main__': unittest.main()
