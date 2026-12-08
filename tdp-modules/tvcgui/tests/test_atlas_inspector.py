"""Synthetic V7.18 layout regressions; no live Dolphin needed."""
import math
import struct
import unittest
from tvcgui.engine import fields as F
from tvcgui.engine.snapshot import AtlasReader, decode_fighter, SnapshotError, SLOT_ADDR, DIRECTOR

BASE=0x80100000
DIRECTOR_BASE=0x80200000
SLOT='P1-C1'

def fixture():
    b=bytearray(F.GATES+8)
    def w(o,v):struct.pack_into('>I',b,o,v)
    def f(o,v):struct.pack_into('>f',b,o,v)
    w(4,0);w(0x14,12);w(0x24,20000);w(0x1E8,0x100)
    f(F.DELTA,1);f(F.ACTION_CLOCK,8)
    p=F.PACKET
    w(p,1);f(p+4,-1);f(p+8,4);w(p+12,2);w(p+16,3);f(p+20,2)
    w(p+40,1500);w(p+124,1)
    for i in range(32):w(p+0x98+4*i,0xffffffff);w(p+0x118+4*i,0xffffffff)
    w(p+0x98,0);w(p+0x118,1);w(p+0x198,1);f(p+0x218,1)
    for i,v in enumerate((BASE+F.DELTA,2,BASE+F.SHAPES,BASE+F.COMPANION,24)):w(p+0x2A0+4*i,v)
    return b

class FakeMemory:
    def __init__(self):
        self.b=fixture();self.game=F.GAME_ID;self.phase=4;self.root=BASE;self.reads=[];self.flip=False
    def read(self,a,n):
        self.reads.append((a,n))
        if a==0x80000000:return self.game
        if a==DIRECTOR:return struct.pack('>I',DIRECTOR_BASE)
        if a==DIRECTOR_BASE+12:return struct.pack('>I',self.phase)
        if a==SLOT_ADDR[SLOT]:
            v=self.root
            if self.flip:self.root=BASE+0x4000
            return struct.pack('>I',v)
        if BASE<=a<BASE+len(self.b):return bytes(self.b[a-BASE:a-BASE+n])
        return b''

class DecoderTests(unittest.TestCase):
    def test_full_block(self):
        s=decode_fighter(SLOT,BASE,fixture());p=s.collision
        self.assertEqual((s.action_clock,s.delta,p.authored_damage_raw,p.capacity),(8,1,1500,24))
        self.assertEqual(p.phase,'Active flag set');self.assertTrue(s.clock_gate_clear)
        self.assertEqual(p.repeat_gate(p.ledger[0]),'Blocked: interval')
        self.assertEqual(p.ledger[31].key,-1); self.assertEqual(len(s.export()['collision']['ledger']),32)
    def test_flags(self):
        b=fixture();struct.pack_into('>I',b,F.PACKET,3)
        self.assertIn('Inhibited',decode_fighter(SLOT,BASE,b).collision.phase)
        struct.pack_into('>Iff',b,F.PACKET,0,-1,-.1)
        self.assertEqual(decode_fighter(SLOT,BASE,b).collision.phase,'Expired marker')
        struct.pack_into('>f',b,F.PACKET+8,-1)
        self.assertIn('skipped',decode_fighter(SLOT,BASE,b).collision.phase)
        struct.pack_into('>ff',b,F.PACKET+4,2,4)
        self.assertIn('Pending',decode_fighter(SLOT,BASE,b).collision.phase)
    def test_repeat_limits(self):
        b=fixture();struct.pack_into('>I',b,F.PACKET+0x198,2)
        p=decode_fighter(SLOT,BASE,b).collision;self.assertIn('per-key',p.repeat_gate(p.ledger[0]))
        struct.pack_into('>f',b,F.PACKET+20,-1)
        p=decode_fighter(SLOT,BASE,b).collision;self.assertIn('negative',p.repeat_gate(p.ledger[0]))
        self.assertEqual(p.repeat_gate(p.ledger[1]),'Not evaluated')
    def test_pass_gate_and_clock(self):
        b=fixture();struct.pack_into('>f',b,F.PACKET+0x218,2);struct.pack_into('>I',b,F.GATES+4,1)
        s=decode_fighter(SLOT,BASE,b);self.assertFalse(s.clock_gate_clear)
        self.assertEqual(s.collision.repeat_gate(s.collision.ledger[0]),'Passes this gate only')
    def test_reject_partial(self):
        for b in (b'',fixture()[:F.FIGHTER_PREFIX]):
            with self.assertRaises(SnapshotError):decode_fighter(SLOT,BASE,b)
    def test_reject_bad_layout(self):
        b=fixture();struct.pack_into('>I',b,F.PACKET+0x2B0,25)
        with self.assertRaises(SnapshotError):decode_fighter(SLOT,BASE,b)
    def test_reject_identity(self):
        with self.assertRaises(SnapshotError):decode_fighter('P2-C1',BASE,fixture())
    def test_reject_nan(self):
        b=fixture();struct.pack_into('>f',b,F.ACTION_CLOCK,math.nan)
        with self.assertRaises(SnapshotError):decode_fighter(SLOT,BASE,b)
    def test_live_reader(self):
        m=FakeMemory();s=AtlasReader(m.read).sample(SLOT);self.assertEqual(s.base,BASE)
        self.assertLessEqual(len(m.reads),12)
    def test_game_scene(self):
        m=FakeMemory();m.game=b'STKJ08'
        with self.assertRaisesRegex(SnapshotError,'game ID'):AtlasReader(m.read).sample(SLOT)
        self.assertEqual(len(m.reads),1)
        m.game=F.GAME_ID;m.phase=9
        with self.assertRaisesRegex(SnapshotError,'phase 4'):AtlasReader(m.read).sample(SLOT)
    def test_torn_pointer(self):
        m=FakeMemory();m.flip=True
        with self.assertRaisesRegex(SnapshotError,'changed'):AtlasReader(m.read).sample(SLOT)
    def test_mem2_guard(self):
        m=FakeMemory();m.root=0x90000000
        with self.assertRaisesRegex(SnapshotError,'MEM2'):AtlasReader(m.read).sample(SLOT)
    def test_stale_hud_hint_ignored(self):
        m=FakeMemory();r=AtlasReader(m.read,hud_provider=lambda:{SLOT:{'base':BASE+0x3000}})
        self.assertEqual(r.sample(SLOT).base,BASE)

if __name__=='__main__':unittest.main()
