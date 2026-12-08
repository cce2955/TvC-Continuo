import ast
from dataclasses import dataclass
from pathlib import Path
import struct
import unittest
from types import SimpleNamespace
from tvcgui.engine import projectile_gate as G

BASE=0x91A6B774
OWNER=0x9246B9C0

def header(typ=1, count=5, flags=0x19, delay=-1., duration=3.):
    b=bytearray(G.HEADER_SIZE)
    def p(fmt,offset,*v): struct.pack_into('>'+fmt,b,offset-G.HEADER_OFFSET,*v)
    p('II',0x30,OWNER,0)
    p('Iffii f',0x64,flags,delay,duration,-1,-1,-1.)
    p('I',0x8c,800);p('I',0xe0,1)
    p('5I',0x304,BASE+0x50,typ,BASE+G.STORAGE.get(typ,0xa38),0,count)
    return b

def records(typ=1, masks=(3,1,0,3,0), radius=1.):
    stride=G.STRIDES[typ]; b=bytearray(stride*len(masks))
    for i,flag in enumerate(masks):
        struct.pack_into('>I',b,i*stride,flag)
        struct.pack_into('>f',b,(i+1)*stride-4,radius)
    return b

class SpawnTests(unittest.TestCase):
    def test_header_and_fields(self):
        p=G.decode_header(header(),BASE,OWNER)
        self.assertEqual((p.phase,p.damage_raw,p.registrations,p.count,p.shape_ptr),('Active',800,1,5,BASE+0xa38))
        self.assertEqual((p.repeat_limit,p.total_limit,p.repeat_interval),(-1,-1,-1.))
    def test_sphere_and_line(self):
        for typ in (1,2):
            p=G.decode_header(header(typ),BASE,OWNER)
            self.assertEqual(p.eligibility(records(typ)),((3,True),(1,False),(0,False),(3,True),(0,False)))
    def test_last_line_shape(self):
        p=G.decode_header(header(2,32),BASE,OWNER)
        self.assertEqual(p.eligibility(records(2,[0]*31+[3]))[-1],(3,True))
    def test_inactive_and_inhibited(self):
        for flags,phase,delay,dur in [(0x18,'Pending',3.,5.),(0x18,'Expired',-1.,-.1),(0x1b,'Inhibited',-1.,2.),(0,'Idle',-1.,-1.)]:
            p=G.decode_header(header(flags=flags,delay=delay,duration=dur),BASE,OWNER)
            self.assertEqual(p.phase,phase);self.assertFalse(any(a for _,a in p.eligibility(records())))
    def test_strict_layout(self):
        self.assertIsNone(G.decode_header(header(),BASE,OWNER+4));self.assertIsNone(G.decode_header(header()[:-1],BASE,OWNER))
        for typ,count in [(3,5),(1,0),(2,33)]: self.assertIsNone(G.decode_header(header(typ,count),BASE,OWNER))
        for offset in (0x304,0x30c,0x310):
            b=header();struct.pack_into('>I',b,offset-G.HEADER_OFFSET,0x90000000);self.assertIsNone(G.decode_header(b,BASE,OWNER))
    def test_special_and_short_reads(self):
        p=G.decode_header(header(),BASE,OWNER)
        for r in (-1.,float('nan'),float('inf')): self.assertIsNone(p.eligibility(records(radius=r)))
        self.assertIsNone(p.eligibility(records()[:-1]))
        self.assertIsNone(p.eligibility(None))
    def test_stats(self):
        s=G.SpawnStats().observe(((3,True),(1,False),(0,False))).observe(None)
        self.assertEqual((s.objects,s.allocated,s.eligible,s.filtered,s.fallback),(1,2,1,1,1))
    def test_display_modes(self):
        path=Path(__file__).parents[1]/'features/hitboxes/renderer.py'
        fn=next(x for x in ast.parse(path.read_text()).body if isinstance(x,ast.FunctionDef) and x.name=='_atlas_projectile_visible')
        ns={};exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
        visible=ns[fn.name]
        for eligible in (True,None,False):
            p=SimpleNamespace(atlas_eligible=eligible)
            for mode in ('Legacy','Compare','Atlas'):
                for enabled in (False,True):
                    self.assertEqual(visible(p,(mode,False,False,False,enabled)),not(mode=='Atlas' and enabled and eligible is False))

    def test_linked_renderer_adapter(self):
        # Execute real renderer adapter without importing Windows/Pygame.
        import math
        from typing import List, Optional
        path=Path(__file__).parents[1]/'features/hitboxes/renderer.py'
        tree=ast.parse(path.read_text()); names={'ProjectileActorState','_read_linked_collider_object'}
        nodes=[n for n in tree.body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
        b=header(); rec=records(); reads=[]
        def read(a,n):
            reads.append((a,n))
            if a==BASE+G.HEADER_OFFSET and n==G.HEADER_SIZE:return bytes(b)
            if a==BASE+0xa38 and n==len(rec):return bytes(rec)
            if a==BASE+0x308 and n==16:return bytes(b[0x308-G.HEADER_OFFSET:])
            if a==BASE+0x30 and n==8:return bytes(b[:8])
            return None
        def rd(a):
            if a==BASE+0x30:return OWNER
            if BASE+0xa38<=a<BASE+0xa38+len(rec):return struct.unpack_from('>I',rec,a-BASE-0xa38)[0]
            return 0
        ns=dict(dataclass=dataclass,List=List,Optional=Optional,struct=struct,math=math,_atlas_projectile=G,
          _overlay_span=read,rd32=rd,_rf=lambda a:1.,_owner_slot_name=lambda x:'P1' if x==OWNER else None,
          _linked_shape_point=lambda *a:(1.,2.,3.),_matrix_radius_scale=lambda *a:1.,
          LINKED_COLLIDER_OFF_TYPE=0x308,LINKED_COLLIDER_OFF_SHAPES=0x30c,LINKED_COLLIDER_OFF_COUNT=0x314,
          LINKED_COLLIDER_TYPE_SPHERE=1,LINKED_COLLIDER_TYPE_LINE=2,LINKED_COLLIDER_TYPE_BOX=3,
          LINKED_SPHERE_STRIDE=0x18,LINKED_LINE_STRIDE=0x40,LINKED_BOX_STRIDE=0x20,LINKED_COLLIDER_MAX_SHAPES=32,
          ACTOR_OFF_OWNER=0x130,ACTOR_OFF_OWNER_MIRROR=0x138,ACTOR_OFF_PROJ_ID=0x134)
        exec(compile(ast.Module(body=nodes,type_ignores=[]),str(path),'exec'),ns)
        call=ns['_read_linked_collider_object'];obs=[]
        result=call(BASE,0,OWNER,obs)
        self.assertEqual([p.atlas_eligible for p in result],[True,False,True]);self.assertEqual(len(obs),1)
        self.assertEqual(reads,[(BASE+0x30,G.HEADER_SIZE),(BASE+0xa38,len(rec))])
        obs.clear();reads.clear(); result=call(BASE,0,0,obs)
        self.assertEqual([p.atlas_eligible for p in result],[None]*3);self.assertEqual(obs,[None]);self.assertNotIn((BASE+0x30,G.HEADER_SIZE),reads)
        rec=records(radius=-1.);obs.clear();result=call(BASE,0,OWNER,obs)
        self.assertEqual([p.atlas_eligible for p in result],[None]*3);self.assertEqual(obs,[None])

    def test_projectile_discovery_association_and_legacy(self):
        import time
        from typing import List, Dict, Optional
        path=Path(__file__).parents[1]/'features/hitboxes/renderer.py'
        fn=next(x for x in ast.parse(path.read_text()).body if isinstance(x,ast.FunctionDef) and x.name=='read_projectile_hitboxes')
        calls=[]; actor=SimpleNamespace(owner=OWNER,owner_slot='P1',linked_record=BASE,anchor_source='root',atlas_eligible=None)
        options=('Compare',False,False,False,True)
        def linked(*args):
            calls.append(args)
            if args: args[1].append(((3,True),))
            return []
        ns=dict(List=List,Dict=Dict,Optional=Optional,ProjectileActorState=object,time=time,rbytes=None,
          _atlas_scene=SimpleNamespace(check=lambda *a:True),_atlas_projectile=G,_atlas_options=options,
          _atlas_projectile_stats=G.SpawnStats(),get_projectile_actors=lambda:[1],_read_projectile_actor=lambda a:actor,
          _read_all_linked_collision_objects=linked)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
        call=ns[fn.name]
        self.assertEqual(call(),[actor]);self.assertEqual(calls[-1],())
        self.assertEqual(call(atlas_options=options),[actor]);self.assertEqual(calls[-1][0],{BASE:actor})
        self.assertEqual(ns['_atlas_projectile_stats'].objects,1)
        ns['get_projectile_actors']=lambda:[1,2]
        call(atlas_options=options);self.assertEqual(calls[-1][0],{})
        ns['_atlas_scene']=SimpleNamespace(check=lambda *a:False)
        call(atlas_options=options);self.assertIsNone(calls[-1][0])

if __name__=='__main__': unittest.main()
