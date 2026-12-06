"""Optional display tests: TVC_TEST_INDEX points to a completed US index."""
import os, pathlib, sys, unittest, time
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
import engine_research as e

@unittest.skipUnless(os.environ.get('DISPLAY') and os.environ.get('TVC_TEST_INDEX'), 'Requires display and built index')
class GuiTests(unittest.TestCase):
    def exercise(self, fail=False):
        import tkinter as tk
        from tkinter import ttk, messagebox
        errors=[]
        def fake_build(p,w,progress):
            progress('Testing progress')
            if fail: raise ValueError('Test fingerprint failure')
        def run(root):
            def walk(w):
                for c in w.winfo_children():
                    yield c; yield from walk(c)
            widgets=list(walk(root)); root.update()
            entries=[w for w in widgets if type(w)==ttk.Entry]
            entries[0].insert(0,'test.dol');entries[1].delete(0,'end');entries[1].insert(0,os.environ['TVC_TEST_INDEX'])
            tree=next(w for w in widgets if isinstance(w,ttk.Treeview))
            bar=next(w for w in widgets if isinstance(w,ttk.Progressbar))
            button=next(w for w in widgets if isinstance(w,ttk.Button) and w.cget('text')=='Build local index')
            status=next(w for w in widgets if isinstance(w,ttk.Label) and w.cget('textvariable'))
            self.assertTrue(status.winfo_ismapped());self.assertTrue(bar.winfo_ismapped());button.invoke()
            deadline=time.monotonic()+3
            while button.instate(['disabled']) and time.monotonic()<deadline:
                root.update();time.sleep(.01)
            self.assertFalse(button.instate(['disabled']))
            if fail:
                self.assertIn('Test fingerprint failure',status.cget('text'));self.assertTrue(errors)
            else:
                self.assertEqual(len(tree.get_children()),11);self.assertIn('11 results',status.cget('text'));self.assertFalse(errors)
                self.assertIn('Function 0x',next(w for w in widgets if isinstance(w,tk.Text)).get('1.0','end'))
            root.tk.call(root.protocol('WM_DELETE_WINDOW'))
        with patch.object(e,'build',fake_build),patch.object(tk.Tk,'mainloop',run),patch.object(messagebox,'showerror',lambda *args: errors.append(args)):
            e.gui()
    def test_success_auto_search(self):self.exercise()
    def test_error_visible(self):self.exercise(True)
