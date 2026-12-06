import os,sys,pathlib,unittest,struct,zipfile,json,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import atlas_scripts as a
import atlas
FPK=os.environ.get('TVC_TEST_FPK')
class ScriptTests(unittest.TestCase):
 def test_prs_literal(self):self.assertEqual(a.prs(b'\xe0abc',3),b'abc')
 def test_prs_short(self):self.assertEqual(a.prs(b'\x80A\xff',3),b'AAA')
 def test_prs_long(self):self.assertEqual(a.prs(b'\xa0A\xff\xf8\x09',11),b'A'*11)
 def test_bad_reference(self):
  with self.assertRaises(ValueError):a.prs(b'\x00\xff',2)
 def test_bad_fpk(self):
  with self.assertRaises(ValueError):list(a.entries(b'\x00'*16))
 def test_empty_placeholder(self):
  name=b'foo.seq'.ljust(36,b'\0');raw=struct.pack('>4I',0,1,16,64)+name+struct.pack('>3I',0,0,0);self.assertEqual(list(a.entries(raw)),[])
 def test_entry(self):
  raw=b'\0'*16+struct.pack('>2I',0x01320000,24)+b'\0'*4;self.assertEqual(a.header_entry(raw),24);self.assertIsNone(a.header_entry(raw[:24]))
 def test_graph_loop(self):
  r,e,i=a.graph(struct.pack('>3I',0x04060009,0x000c0000,0xfffffff8),[0]);self.assertEqual(set(r),{0,4});self.assertIn((4,0,'branch'),e);self.assertEqual(i,{})
 def test_graph_unknown(self):
  r,e,i=a.graph(struct.pack('>2I',0x04060009,0xfe000000),[0]);self.assertEqual(len(r),1);self.assertIn('Unmapped',i[4])
 def test_word_search(self):self.assertEqual(a.word_matches(b'\x01\x00\x00\x00'*3,0x01000000),[0,4,8])
 @unittest.skipUnless(FPK,'FPK archive required')
 def test_actual_archive(self):
  s,e=a.inventory(FPK);self.assertEqual(len(s),211);self.assertFalse(e);self.assertEqual(sum(x.entry is not None for x in s),185)
  x=next(x for x in s if x.name=='eft/chr/ya2/1000.seq');raw=a.load(FPK,x);m=json.loads((atlas.ROOT/'ya2_evidence.json').read_text());self.assertEqual(raw[m['start']:m['start']+264],bytes.fromhex(m['original_hex']));r,g,i=a.graph(raw,[0x9d58]);self.assertEqual((len(r),len(g)),(14,25));self.assertIn(0xa30c,i)
 @unittest.skipUnless(os.environ.get('TVC_TEST_DOL'),'Original DOL required')
 def test_battle_jump(self):
  d=atlas.get_dol(os.environ['TVC_TEST_DOL']);self.assertEqual(d.u32(0x800eab20),0x8003005c);_,o=atlas.inventory(d);self.assertTrue(any(x[:4]==('battle-candidate',1,0x32,0x800ebf14) and x[5]=='Script-base jump' for x in o))

@unittest.skipUnless(os.environ.get('DISPLAY') and FPK,'Display and FPK archive required')
class BrowserTests(unittest.TestCase):
 def test_browser(self):
  import tkinter as tk,time
  from tkinter import ttk
  root=tk.Tk()
  try:
   tabs=ttk.Notebook(root);tabs.pack(fill='both',expand=True);tab=a.add_browser(tabs);root.update()
   def walk(w):
    for child in w.winfo_children():yield child;yield from walk(child)
   widgets=list(walk(tab));entries=[w for w in widgets if type(w)==ttk.Entry];buttons={w.cget('text'):w for w in widgets if isinstance(w,ttk.Button)};listing=next(w for w in widgets if isinstance(w,tk.Listbox));out=next(w for w in widgets if isinstance(w,tk.Text))
   entries[0].insert(0,FPK);buttons['Scan scripts'].invoke();deadline=time.monotonic()+30
   while buttons['Scan scripts'].instate(['disabled']) and time.monotonic()<deadline:root.update();time.sleep(.02)
   self.assertFalse(buttons['Scan scripts'].instate(['disabled']));self.assertEqual(listing.size(),211)
   idx=next(i for i in range(listing.size()) if listing.get(i).startswith('eft/chr/ya2/1000.seq '));listing.selection_set(idx);listing.event_generate('<<ListboxSelect>>');root.update();self.assertIn('Header entry candidate: 0x20',out.get('1.0','end'))
   buttons['Omotchama root'].invoke();self.assertIn('14 instructions, 25 edges',out.get('1.0','end'));self.assertIn('0000A30C',out.get('1.0','end'))
   buttons['Find word'].invoke();self.assertIn('aligned raw-word matches',out.get('1.0','end'))
  finally:root.destroy()
