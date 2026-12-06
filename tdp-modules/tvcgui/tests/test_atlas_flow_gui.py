import os, pathlib, sys, tempfile, unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import atlas
@unittest.skipUnless(os.environ.get('DISPLAY') and os.environ.get('TVC_TEST_DOL'),'Display and original DOL required')
class AtlasGui(unittest.TestCase):
 def test_control_flow_tabs(self):
  import tkinter as tk
  from tkinter import ttk
  with tempfile.TemporaryDirectory() as t:
   def exercise(root):
    def walk(w):
     for c in w.winfo_children():
      yield c;yield from walk(c)
    widgets=list(walk(root));root.update()
    entries=[w for w in widgets if type(w)==ttk.Entry]
    entries[0].delete(0,'end');entries[0].insert(0,os.environ['TVC_TEST_DOL']);entries[1].delete(0,'end');entries[1].insert(0,t)
    next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')=='Build Atlas').invoke()
    root.update()
    tabs=next(w for w in widgets if isinstance(w,ttk.Notebook))
    names=[tabs.tab(x,'text') for x in tabs.tabs()];self.assertIn('Control flow',names);self.assertIn('VM context fields',names)
    trees=[w for w in widgets if isinstance(w,ttk.Treeview)]
    self.assertEqual(sorted(len(w.get_children()) for w in trees),[7,8,8,18,94,4408])
    tabs.select(3);root.update();self.assertTrue(trees[2].winfo_ismapped())
    self.assertIn('Operands',names);self.assertIn('Scheduler / repeats',names);self.assertIn('Script decoder',names)
    tabs.select(names.index('Script decoder'));root.update()
    texts=[w for w in widgets if isinstance(w,tk.Text) and w.winfo_ismapped()];self.assertEqual(len(texts),2)
    self.assertIn('table@0000EF9C',texts[1].get('1.0','end'))
    texts[0].delete('1.0','end');texts[0].insert('1.0','0401080A FE000000')
    next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')=='Decode hex').invoke()
    self.assertIn('Unmapped opcode FE00',texts[1].get('1.0','end'));root.destroy()
   with patch.object(tk.Tk,'mainloop',exercise):atlas.gui()
