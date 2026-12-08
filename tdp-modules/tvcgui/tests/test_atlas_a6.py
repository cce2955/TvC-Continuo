import ast
import json
import struct
import unittest
from pathlib import Path
from types import SimpleNamespace
from tvcgui.engine import action_queue as Q, action_capture as C
from tvcgui.engine.snapshot import SnapshotError
from tvcgui.tests.test_atlas_inspector import BASE,SLOT,fixture
from tvcgui.tests.test_atlas_capture import Clock

def blob():
    b=fixture();b.extend(bytes(Q.SPAN-len(b)))
    w(b,0x1ec8,1);w(b,0x1eac,2);w(b,0x1eb4,0x500);w(b,0x1ed0,7);w(b,0x21c,5)
    return b

def w(b,o,v):struct.pack_into('>I',b,o,v&0xffffffff)
def f(b,o,v):struct.pack_into('>f',b,o,v)

class QueueTests(unittest.TestCase):
    def test_slots(self):
        b=blob();s=Q.decode(SLOT,BASE,b);self.assertTrue(s.nonempty);self.assertEqual((s.head.candidate,s.head.action_candidate,s.head.threshold,s.head.auxiliary),(2,0x102,1280,7));self.assertFalse(s.qualification()['known_pass'])
        w(b,0x1ec4,1);self.assertIsNone(Q.decode(SLOT,BASE,b).head)
        w(b,0x1ec8,0);w(b,0x1eb0,0x30);self.assertEqual(Q.decode(SLOT,BASE,b).head.action_candidate,0x130)
    def test_zero_threshold_not_blocked_by_freeze(self):
        b=blob();w(b,0x1eb4,0);w(b,0x211c,5);self.assertTrue(Q.decode(SLOT,BASE,b).qualification()['known_pass'])
    def test_countdown_and_freeze(self):
        b=blob();w(b,0x240,0x10000000);w(b,0x44c8,1)
        self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['countdown_pass']);w(b,0x44c8,0)
        self.assertTrue(Q.decode(SLOT,BASE,b).qualification()['countdown_pass']);w(b,0x211c,1)
        self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['countdown_pass'])
    def test_flag_and_signed_fixedpoint(self):
        b=blob();w(b,0x5c,1);self.assertTrue(Q.decode(SLOT,BASE,b).qualification()['threshold_pass']);w(b,0x21c,0xffffffff)
        self.assertEqual(Q.decode(SLOT,BASE,b).fixed_operand,-256);self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['threshold_pass'])
        w(b,0x21c,0x1000005);self.assertEqual(Q.decode(SLOT,BASE,b).fixed_operand,1280)
    def test_age_and_state_route(self):
        b=blob();f(b,0x2a8,Q.EPSILON);self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['threshold_pass'])
        f(b,0x2a8,.0002);self.assertTrue(Q.decode(SLOT,BASE,b).qualification()['threshold_pass']);f(b,0x2a8,0)
        w(b,0x70,0x800);self.assertTrue(Q.decode(SLOT,BASE,b).qualification()['threshold_pass']);w(b,0x60,0x40);self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['threshold_pass'])
        w(b,0x60,2);w(b,0x1e8,0x102);self.assertFalse(Q.decode(SLOT,BASE,b).qualification()['threshold_pass'])
    def test_invalid(self):
        b=blob();w(b,0x1ec4,2)
        for s,v in [(SLOT,b),(SLOT,b[:40]),('P2-C1',blob())]:
            with self.assertRaises(SnapshotError):Q.decode(s,BASE,v)
        b=blob();f(b,0x2a8,float('nan'))
        with self.assertRaises(SnapshotError):Q.decode(SLOT,BASE,b)

class CaptureTests(unittest.TestCase):
    def setUp(self):self.t=Clock();self.c=C.ActionCapture(SLOT,BASE,12,0x100,0x102,self.t);self.b=blob()
    def send(self,step=.01):self.c.observe(SLOT,BASE,self.b);self.t.step(step)
    def test_consumption_separate_from_commit(self):
        self.send();w(self.b,0x1ec4,1);w(self.b,0x1ec,0xffffffff);self.send()
        self.assertEqual(self.c.counts['consumption_patterns'],1);self.assertEqual(self.c.counts['action_changes'],0)
        w(self.b,0x1e8,0x102);self.send();self.assertEqual(self.c.counts['target_after_source'],1);json.dumps(self.c.export(),allow_nan=False)
    def test_gap_no_false_transition(self):
        self.send(.1);w(self.b,0x1e8,0x102);self.send();self.assertEqual(self.c.counts['target_after_source'],0);self.assertEqual(self.c.gaps,1)
        self.c.reject(SLOT,'failed read');w(self.b,0x1e8,0x100);self.send();self.assertEqual(self.c.counts['action_changes'],0)
    def test_fence_and_registry(self):
        self.send(.7);self.send();self.assertEqual(self.c.total,1);self.assertEqual(self.c.errors,1);self.c.fence();self.send();self.assertEqual(self.c.total,2)
        s=C.start(SLOT,BASE,12)
        try:self.assertIs(C.current(),s);self.assertRaises(RuntimeError,C.start,SLOT,BASE,12)
        finally:C.stop(s)
        self.assertIsNone(C.current())
    def test_claim_bounds_and_reset(self):
        self.assertFalse(self.c.claim('P2-C1'));self.assertTrue(self.c.claim(SLOT));self.assertFalse(self.c.claim(SLOT));self.send();f(self.b,0x1d8,1);self.send();self.assertEqual(self.c.counts['clock_resets'],1)
        for _ in range(3700):self.c.fence();self.send()
        d=self.c.export();self.assertEqual(len(d['samples']),3600);self.assertEqual(d['dropped_samples'],102)
    def test_actor_mismatch(self):
        self.c.observe(SLOT,BASE+4,self.b);self.assertEqual(self.c.errors,1)
        self.assertEqual(self.c.total,0)

class IntegrationTests(unittest.TestCase):
    def test_real_packet_function_reuses_bulk(self):
        # Execute actual function AST with simulated IO, no Windows dependencies.
        from tvcgui.core import constants
        path=Path(__file__).parents[1]/'runtime/input_monitor.py';tree=ast.parse(path.read_text());fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='read_overlay_input_packet')
        reads=[];b=blob();ns=dict(vars(constants));ns.update(struct=struct,addr_in_ram=lambda x:True,rbytes=lambda a,n:(reads.append((a,n)) or b[a-BASE:a-BASE+n]),format_input_word=str,format_button_edges=str)
        for n,v in [('ACTION_FRAME_OFF',0x1d8),('ACTION_OFF',0x1e8),('STATE_FLAGS_6C_OFF',0x6c),('FIGHTER_COMBO_COUNT_OFF',0x11c4),('HITSTUN_DECAY_COUNTER_OFF',0x11cc),('UNTECH_TIMER_OFF',0x1220),('INPUT_PREVIOUS_OFF',0x13c8),('INPUT_HELD_OFF',0x13cc),('INPUT_PRESSED_OFF',0x13d0),('INPUT_RELEASED_OFF',0x13d4)]:ns[n]=v
        exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec',flags=__import__('__future__').annotations.compiler_flag),ns)
        call=ns[fn.name];c=C.ActionCapture(SLOT,BASE,12);legacy=call(SLOT,BASE,combo_count=0);self.assertEqual(reads,[(BASE+0x14,0x44a4-0x14)])
        reads.clear();new=call(SLOT,BASE,combo_count=0,action_session=c);self.assertEqual(reads,[(BASE,Q.SPAN)]);self.assertEqual(new,legacy);self.assertEqual(c.total,1)
    def test_scheduler_dispatch(self):
        import threading
        path=Path(__file__).parents[1]/'runtime/realtime_sampler.py';tree=ast.parse(path.read_text());cls=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='RealtimeCombatSampler');fn=next(x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_run')
        calls=[];published=[];stop=threading.Event()
        def read(slot,base,**kw):calls.append((slot,kw));stop.set();return {'ok':True}
        for aa,qq in [(False,False),(True,False),(False,True),(True,True)]:
            stop.clear();calls.clear();published.clear();a=SimpleNamespace(claim=lambda slot:True);q=SimpleNamespace(claim=lambda slot:slot==SLOT)
            ns=dict(time=__import__('time'),input_monitor=SimpleNamespace(read_overlay_input_packet=read),atlas_capture=SimpleNamespace(current=lambda:a if aa else None),action_capture=SimpleNamespace(current=lambda:q if qq else None),_perf_monitor=SimpleNamespace(ENABLED=False))
            exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
            obj=SimpleNamespace(_hz=240,_stop=stop,_lock=threading.Lock(),_targets={SLOT:BASE},_read_combo=lambda:0,_read_packet=read,publish_packet=lambda *p:published.append(p))
            ns['_run'](obj);kw=calls[0][1];self.assertEqual(len(calls),1);self.assertEqual(len(published),1)
            self.assertIs(kw.get('atlas_session'),a if aa else None);self.assertIs(kw.get('action_session'),q if qq else None)
    def test_verified_dol_anchors(self):
        # Actual words from the selector, when the original DOL is available.
        import hashlib,os
        path=Path(os.environ.get('ATLAS_DOL','/mnt/data/main.dol'))
        if not path.exists():self.skipTest('Original DOL unavailable')
        b=path.read_bytes();self.assertEqual(hashlib.sha1(b).hexdigest(),'8a24ef8a04786d650100b6ce811e040012a47715')
        anchors={0x80046948:0x807d1ec4,0x8004694c:0x801d1ec8,0x80046958:0x801d0240,0x80046964:0x801d211c,0x80046970:0x807d44c8,0x80046998:0x80a31eb4,0x800469ac:0x801d005c,0x800469b8:0x801d021c,0x800469d0:0xc03d02a8,0x800469f8:0x807d0060,0x80046a08:0x801d0070,0x80046a20:0x809d01e8,0x80046a24:0x80631eac,0x80046aa0:0x80031ed0,0x80046aa8:0x801d1ecc,0x80046acc:0x907d01ec,0x80046ad8:0x901d4468,0x80046ae8:0x901d44d8,0x80046af0:0x901d1ec4}
        h=struct.unpack_from('>57I',b)
        for addr,word in anchors.items():
            off=next(o+addr-a for o,a,n in zip(h[:18],h[18:36],h[36:54]) if a<=addr<a+n)
            self.assertEqual(struct.unpack_from('>I',b,off)[0],word,hex(addr))

if __name__=='__main__':unittest.main()
