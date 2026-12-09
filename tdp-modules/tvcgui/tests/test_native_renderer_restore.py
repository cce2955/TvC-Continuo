"""Regression checks for the existing native HUD; no Dolphin process required."""
import copy
import struct
import sys
import types
import unittest
from unittest.mock import patch, Mock

# Allow the tests to run outside Windows, without opening an emulator.
try:
    import dolphin_memory_engine
except ImportError:
    sys.modules['dolphin_memory_engine'] = types.ModuleType('dolphin_memory_engine')

from tvcgui.features.native_tournament import controller as c, installer as n
from tvcgui.runtime.state_engine import Observation, State, Update

class NativeInstallerTests(unittest.TestCase):
    def test_hide_only_changes_enable_word(self):
        with patch.object(n,'owned',return_value=True), patch.object(n,'u',return_value=1), patch.object(n,'put') as put:
            n.hide()
            put.assert_called_once_with(n.MARK+480,n.pack(0))

    def test_hide_unowned_does_not_write(self):
        with patch.object(n,'owned',return_value=False),patch.object(n,'put') as put:
            n.hide(); put.assert_not_called()

    def test_health_reports_different_init_and_draw_states(self):
        b=bytearray(484)
        for off,val in [(8,12),(24,5),(68,4),(468,9),(472,8),(476,0x81234560),(480,1)]:
            struct.pack_into('>I',b,off,val)
        with patch.object(n,'owned',return_value=True),patch.object(n,'read',return_value=bytes(b)):
            h=n.health()
            self.assertEqual((h['phase'],h['attempts'],h['returns'],h['enabled']),(4,9,8,1))

    def test_known_font_failure_is_retryable_only_before_construction(self):
        target=n.fonts.resource('legacy')
        for state,phase,should_reset in [(255,0,True),(255,2,False),(3,0,False),(5,4,False)]:
            with self.subTest(state=state,phase=phase), patch.object(n,'owned',return_value=True),patch.object(n,'read',side_effect=lambda a,k: b'STKE08' if a==0x80000000 else target),patch.object(n,'u',side_effect=lambda a: {n.MARK+24:state,n.MARK+68:phase,n.MARK+480:0}[a]),patch.object(n,'put') as put:
                n.ensure_installed('legacy')
                if should_reset: put.assert_called_once_with(n.MARK+24,n.pack(0))
                else: put.assert_not_called()

    def test_original_font_reload_is_repaired_with_existing_hooks(self):
        target=n.fonts.resource('legacy')
        original=(n.Path(n.__file__).parent/'tvc_font_original.bin').read_bytes()
        memory=bytearray(original)
        writes=[]
        def read(a,k):
            if a==0x80000000: return b'STKE08'
            self.assertEqual(a,0x90A92620)
            return bytes(memory)
        def put(a,b):
            writes.append(a)
            if a>=0x90A92620:
                pos=a-0x90A92620; memory[pos:pos+len(b)]=b
        with patch.object(n,'owned',return_value=True),patch.object(n,'read',side_effect=read),patch.object(n,'u',return_value=0),patch.object(n,'put',side_effect=put),patch.object(n.time,'sleep'):
            n.ensure_installed('legacy')
            self.assertEqual(bytes(memory),target)
            self.assertEqual(writes[0],n.MARK+480)
            self.assertFalse(any(a in (n.BASE,n.MARK+0xde4) or a in [s for s,o,v in n.SLOTS] for a in writes))

    def test_unknown_font_is_not_overwritten(self):
        with patch.object(n,'owned',return_value=True),patch.object(n,'read',side_effect=lambda a,k: b'STKE08' if a==0x80000000 else bytes(k)),patch.object(n,'put') as put:
            with self.assertRaisesRegex(RuntimeError,'Known font not found'):
                n.ensure_installed('legacy')
            put.assert_not_called()

class WorkerTests(unittest.TestCase):
    def step(self, *, permitted, job=False, quarantined=False):
        stop=Mock(); stop.is_set.side_effect=[False,True]
        with patch.multiple(c,_stop=stop,_pending=job,_text_permitted=permitted,_last=None),patch.object(c,'get_emulated_write_quarantine_state',return_value={'active':quarantined}),patch.object(n,'read',return_value=b'STKE08'),patch.object(n,'owned',return_value=True),patch.object(n,'hide') as hide,patch.object(n,'unload') as unload,patch.object(n,'ensure_installed') as install:
            c._worker()
            return hide.call_count,unload.call_count,install.call_count

    def test_notification_expiry_keeps_renderer(self):
        self.assertEqual(self.step(permitted=True),(1,0,0))

    def test_scene_exit_unloads(self):
        self.assertEqual(self.step(permitted=False),(1,1,0))

    def test_select_quarantine_no_native_writes(self):
        self.assertEqual(self.step(permitted=False,quarantined=True),(0,0,0))

    def test_unsafe_and_select_never_use_non_scoring_gate(self):
        obs=Observation(t=0,director=0x81230000,phase=4)
        state=State('BATTLE','COMBAT','ACTIVE','BATTLE','training',4,1,None,'none',False,'verified')
        update=Update(state,())
        gate={'active':False,'unsafe_character_ids':()}
        self.assertTrue(c.battle_text_allowed(update,obs,gate))
        self.assertFalse(c.battle_text_allowed(update,obs,gate,unsafe=True))
        self.assertFalse(c.battle_text_allowed(update,obs,gate,character_select=True))
        self.assertFalse(c.battle_text_allowed(update,obs,dict(gate,unsafe_character_ids=(23,))))

if __name__=='__main__': unittest.main()
