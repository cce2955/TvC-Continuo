import os,sys,pathlib,tempfile,unittest,sqlite3,json,struct
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import atlas as a
DOL=os.environ.get('TVC_TEST_DOL')
class LocalTests(unittest.TestCase):
    def test_notes(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'a.sqlite';self.assertEqual(a.note(p,'x'),'');a.note(p,'x','hello');self.assertEqual(a.note(p,'x'),'hello')
    def test_fingerprint(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'wrong.dol';p.write_bytes(b'bad')
            with self.assertRaises(ValueError):a.get_dol(p)
    def test_case_table(self):
        m=json.loads((a.ROOT/'ya2_evidence.json').read_text());w=struct.unpack('>66i',bytes.fromhex(m['original_hex']));self.assertEqual(m['start'],0xef9c)
        for i in range(3):self.assertEqual(w[i*22+20:i*22+22],(-1,-1))
        self.assertEqual([w[i*22+2] for i in range(3)],[5,6,7])
@unittest.skipUnless(DOL,'Set TVC_TEST_DOL')
class RealDol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.d=a.get_dol(DOL);cls.g,cls.o=a.inventory(cls.d)
    def test_counts(self):self.assertEqual((len(self.g),len(self.o)),(94,4408))
    def test_fc(self):self.assertIn(('shared',22,252,0x80176ae0,0x80388e90),[r[:5] for r in self.o])
    def test_context_separation(self):self.assertFalse(any(r[0]=='battle-candidate' and r[1]==0x16 for r in self.o))
    def test_native_increment(self):self.assertEqual(self.d.u32(0x80164ae4),0x38030001)
    def test_rebuild_preserves_notes(self):
        with tempfile.TemporaryDirectory() as t:
            p=pathlib.Path(t)/'a.sqlite';a.save_index(DOL,p);a.note(p,'shared:16FC','check');a.save_index(DOL,p);self.assertEqual(a.note(p,'shared:16FC'),'check')
    def test_native_excerpt(self):self.assertIn('80176AE0',a.native_excerpt(self.d,0x80176ae0))
    def test_rng(self):self.assertEqual(self.d.u32(0x80070d20),0x7c6401d6)
if __name__=='__main__':unittest.main()
