import unittest,sys,pathlib,json,os
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import atlas,atlas_flow as f
class FlowTests(unittest.TestCase):
 def test_backward(self):self.assertEqual(f.relative_target(0xa02c,0xfffff928),0x9954)
 def test_sentinel(self):self.assertEqual(f.relative_target(0x9db8,0x554),0xa30c)
 def test_alignment(self):self.assertEqual(f.relative_target(0x100,5),0x108)
 def test_switch(self):self.assertEqual(f.switch_targets(0x100,[2,0,0xfffffffc]),([0x10c,0x104],0x10c))
 def test_short_table(self):
  with self.assertRaises(ValueError):f.switch_targets(0x100,[2,4])
 def test_evidence(self):
  m=json.loads((atlas.ROOT/'ya2_evidence.json').read_text());w=f.evidence_words(m);e=f.flow_edges(m)
  self.assertEqual([w[a] for a in [0xa024,0xa140,0xa220]],[0x0406000b]*3)
  self.assertEqual([b for a,b,l,v in e if 'step++' in l],[0x9954]*3)
  self.assertEqual([b for a,b,l,v in e if l.startswith('Case')][5:],[0x9f98,0xa030,0xa14c,0xa22c,0xa29c])
 @unittest.skipUnless(os.environ.get('TVC_TEST_DOL'),'Needs original DOL')
 def test_registry(self):
  d=atlas.get_dol(os.environ['TVC_TEST_DOL']);g,o=atlas.inventory(d);self.assertEqual(len(o),4408);self.assertEqual(sum(x[6]=='static' for x in o),41)
  for op,(a,n,e) in f.CONTROL.items():self.assertIn(('shared',op>>8,op&255,a),[r[:4] for r in o])
