import unittest
from unittest.mock import patch
import test_roll_heal_selector as fixture
# Reuse the fixture without importing its test methods into this module's discovery.
class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.f=fixture.SelectorTests();self.f.setUp();self.sel=self.f.sel;self.s=self.f.s
        self.sel.base=None
    def fake_scan(self):return iter([('found',self.f.base),('done',0)])
    def test_prepare_read_only(self):
        with patch('roll_heal_selector.scan',return_value=self.fake_scan()):self.sel.prepare(self.s)
        self.assertIn('SCANNING',self.sel.readiness());self.sel.tick(self.s)
        self.assertFalse(self.f.writes);self.assertEqual(self.sel.rate,100);self.assertIn('READY',self.sel.readiness())
    def test_request_during_preparation(self):
        with patch('roll_heal_selector.scan',return_value=self.fake_scan()):self.sel.prepare(self.s)
        self.sel.request(self.s,500);self.sel.tick(self.s)
        self.assertEqual(self.sel.rate,500);self.assertEqual(len(self.f.writes),1);self.assertIn('READY — 500%',self.sel.readiness())
    def test_pending_until_idle(self):
        self.sel.base=self.f.base;self.f.mem.word(self.f.mem.p+0x1e8,0x160)
        self.sel.request(self.s,500);self.sel.tick(self.s)
        self.assertIn('QUEUED 500%',self.sel.readiness());self.assertFalse(self.f.writes)
        self.f.mem.word(self.f.mem.p+0x1e8,1);self.sel.tick(self.s)
        self.assertIn('READY — 500%',self.sel.readiness())
    def test_ambiguous_prepare(self):
        with patch('roll_heal_selector.scan',return_value=iter([('found',self.f.base),('found',self.f.base+0x100000),('done',0)])):self.sel.prepare(self.s)
        self.sel.tick(self.s);self.assertIn('NOT READY',self.sel.readiness());self.assertFalse(self.f.writes)
    def test_stop_cancels_prepare(self):
        with patch('roll_heal_selector.scan',return_value=self.fake_scan()):self.sel.prepare(self.s)
        self.sel.stop(self.s);self.sel.tick(self.s);self.assertFalse(self.f.writes);self.assertIsNone(self.sel.scanner)
# Hide imported TestCase from unittest discovery.
