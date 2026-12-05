import unittest,struct
from roll_heal_selector import M,ORIGINAL,OFFSET,REGIONS,rate_word,matches
import test_roll_heal_selector as fixture

class EffectOperandTests(unittest.TestCase):
    def test_source_and_native_opcode(self):
        self.assertEqual(M['seq_file'],'eft/chr/rol/1000.seq')
        self.assertEqual(OFFSET,0x3a7c)
        off,b=REGIONS[1]; i=OFFSET-off
        self.assertEqual(b[i-4:i+12],bytes.fromhex('1632052b000000780000000100000001'))
    def test_rate_is_raw_integer(self):
        self.assertEqual([rate_word(x) for x in (50,100,200,300,500)],[60,120,240,360,600])
    def test_not_main_script_header(self):
        f=fixture.SelectorTests();f.setUp()
        f.image[:16]=bytes.fromhex('00000011000000400000004000000000')
        self.assertFalse(matches(f.read,f.base))
    def test_preserve_mode_and_expand(self):
        f=fixture.SelectorTests();f.setUp();f.sel.apply(f.s,500)
        self.assertEqual(f.image[OFFSET-4:OFFSET+12],bytes.fromhex('1632052b000002580000000100000001'))
        self.assertTrue(f.sel.stop(f.s,immediate=True))
        self.assertEqual(f.image[OFFSET:OFFSET+4],struct.pack('>I',120))
# Prevent imported fixture from being discovered again.
