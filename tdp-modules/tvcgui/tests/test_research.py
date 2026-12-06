import os,sys,unittest,tempfile,sqlite3,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import engine_research as e
class TestDecode(unittest.TestCase):
    def test_forward_call(self):self.assertEqual(e.decode(0x80001000,0x48000009)[7:],(0x80001008,'call'))
    def test_backward_branch(self):self.assertEqual(e.decode(0x80001000,0x4bfffffc)[7:],(0x80000ffc,'branch'))
    def test_conditional_backward(self):self.assertEqual(e.decode(0x80001000,0x4182fffc)[7:],(0x80000ffc,'branch'))
    def test_load_offset(self):self.assertEqual(e.decode(0x80064cac,0x8109460c)[2:7],('lwz',8,9,8,0x460c))
    def test_register_operation_no_immediate(self):self.assertIsNone(e.decode(0,0x7c832378)[6])
    def test_wrong_build(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'fake.dol';p.write_bytes(b'not a dol')
            with self.assertRaises(ValueError):e.build(p,pathlib.Path(t)/'out')
    def test_hex(self):self.assertEqual(e.hexnum('0x460c'),0x460c)
    def test_missing_index(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaises(ValueError):e.query(t,'Offset','460C')
@unittest.skipUnless(os.environ.get('TVC_TEST_INDEX'),'Set TVC_TEST_INDEX to a locally generated index')
class TestActualDol(unittest.TestCase):
    def setUp(self):self.p=os.environ['TVC_TEST_INDEX']
    def test_resource_offset(self):self.assertEqual(len(e.query(self.p,'Offset','460C')),11)
    def test_address(self):self.assertIn(0x80064cac,[r['address'] for r in e.query(self.p,'Address','80064CAC')])
    def test_function(self):self.assertEqual(e.query(self.p,'Functions','80064B9C')[0]['address'],0x80064b9c)
    def test_preview(self):self.assertIn('L_80064CAC:',e.source_for(self.p,0x80064cac))
    def test_deep_preview(self):self.assertIn('L_80101550:',e.source_for(self.p,0x80101550))
    def test_callers(self):self.assertTrue(all(r['target']==0x80057D18 for r in e.query(self.p,'Callers','80057D18')))
    def test_counts(self):
        with sqlite3.connect(pathlib.Path(self.p)/'engine.sqlite') as c:
            self.assertEqual(c.execute('select count(*) from instructions').fetchone()[0],842488)
            self.assertEqual(c.execute('select count(*) from functions').fetchone()[0],11791)
if __name__=='__main__':unittest.main()
