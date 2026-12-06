import unittest,os,sys,pathlib,struct,json,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import atlas, atlas_vm as v

def dec(*w):return v.Decoder(struct.pack('>'+str(len(w))+'I',*w))
class VMTests(unittest.TestCase):
 def test_compact_pair(self):self.assertEqual(dec(0x0401080A).instruction(0).text,'slot[08] = slot[0A]')
 def test_literal(self):self.assertEqual(dec(0x0402082b,0xffffffff).instruction(0).length,8)
 def test_indirect_pair(self):
  r=dec(0x04012c00,0x460c,4,0x2b000000,0).instruction(0);self.assertEqual(r.length,20);self.assertIn('ptr(slot[04])+0x460C',r.text)
 def test_vector_matrix(self):
  self.assertEqual(dec(0x0004002d,15).instruction(0).length,8)
  with self.assertRaises(v.DecodeError):dec(0x0004002e,4).instruction(0)
 def test_nested_local(self):self.assertEqual(dec(0x00040030,0x0000002b,1).instruction(0).length,12)
 def test_repeat_header(self):
  r=dec(0x00062b00,5,0x2b000000,2,3).instruction(0);self.assertEqual(r.length,20);self.assertIn('body instructions=3',r.text)
 def test_repeat_models(self):
  self.assertEqual(v.demo_repeat(100,0,2)['max_dispatches_per_pass'],200)
  self.assertEqual(v.demo_repeat(100,1,2)['max_dispatches_per_pass'],2)
  with self.assertRaises(ValueError):v.demo_repeat(0,1,1)
 def test_unknown_stops(self):
  rows,msg=dec(0x0401080a,0xfe000000,0x04060009).linear(0);self.assertEqual(len(rows),1);self.assertIn('Unmapped opcode',msg)
 def test_truncation(self):
  rows,msg=dec(0x0401082b).linear(0);self.assertFalse(rows);self.assertIn('Truncated',msg)
 def test_switch_bounds(self):
  with self.assertRaises(v.DecodeError):dec(0x00160008,999999).instruction(0)
 def test_unknown_operand(self):
  with self.assertRaises(v.DecodeError):dec(0x040600ff).instruction(0)
 def test_omotchama(self):
  r=json.loads((atlas.ROOT/'ya2_evidence.json').read_text())['regions'][1];rows,msg=v.Decoder(bytes.fromhex(r['hex']),r['start']).linear(r['start']);self.assertEqual(len(rows),13);self.assertEqual(rows[-2].targets,(0xa30c,));self.assertEqual(rows[-1].targets[5:],(0x9f98,0xa030,0xa14c,0xa22c,0xa29c))
 def test_rng_pair(self):self.assertEqual(dec(0x16500a2b,0,0x2b,3).instruction(0).length,16)
 @unittest.skipUnless(os.environ.get('TVC_TEST_DOL'),'Original DOL required')
 def test_native(self):
  d=atlas.get_dol(os.environ['TVC_TEST_DOL']);v.verify(d);_,o=atlas.inventory(d)
  for op,(a,n,e) in v.EXTRA.items():self.assertIn(('shared',op>>8,op&255,a),[r[:4] for r in o])
if __name__=='__main__':unittest.main()
