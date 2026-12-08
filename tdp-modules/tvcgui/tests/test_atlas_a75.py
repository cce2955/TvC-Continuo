"""Synthetic resource test: different base, identical damage, alias and guards."""
import struct, unittest
from unittest.mock import Mock, patch
from tvcgui.features.frame_data import native_projectiles as N
from tvcgui.features.frame_data import workbench_v3 as W
from tvcgui.features.frame_data import projectile_integration as FPI

BASE=0x92000000
TABLE=BASE+0xc0

def fixture():
    d=bytearray(0x6800)
    def w(p,v):struct.pack_into('>I',d,p,v)
    def f(p,v):struct.pack_into('>f',d,p,v)
    d[:12]=bytes.fromhex('000000110000004000000040')
    w(0x10,0x01320000);w(0x14,len(d));d[0xa8:0xb0]=b'chr_tbl\n'
    for a,root in [(0x130,0x3600),(0x131,0x3800),(0x132,0x3a00),(0x142,0x3b00),(0x1aa,0x3c00),(0x1ab,0x4000)]:w(0xc0+4*a,root)
    w(0xbc0,0xffffffff);d[0xbc4:0xbcc]=b'chr_act\n'
    for j,(x,dmg,speed,flag) in enumerate([(0x5000,2400,6,0x40102),(0x50b0,2800,8,0x40102),(0x5160,3200,10,0x40102),(0x5210,3200,10,0x102)]):
        w(x,0x10001);w(x+8,12);w(x+12,flag)
        a=x+16;w(a,dmg);w(a+4,12);w(a+8,0xffffffff);w(a+0x40,10);w(a+0x50,0x3a6f0);w(a+0x6c,1024);f(a+0x80,speed);f(a+0x84,1);f(a+0x8c,100)
    for site,x in [(0x3640,0x5000),(0x3840,0x50b0),(0x3a40,0x5160),(0x3b40,0x5160),(0x3c40,0x5210)]:
        w(site,0x3f002022);w(site+16,x);w(site+20,x+0x68)
    return d

def reader(d,base=BASE):return lambda a,n: bytes(d[a-base:a-base+n])

class NativeProjectilesTests(unittest.TestCase):
    def test_identical_damage_distinct_owner_and_alias(self):
        rows,unknown=N.resolve(fixture(),BASE,'RYU')
        self.assertEqual([h['move'] for h in rows],['Hadouken L','Hadouken M','Hadouken H','Assist'])
        self.assertEqual([h['dmg'] for h in rows],[2400,2800,3200,3200]);self.assertEqual(unknown,0)
        self.assertEqual(rows[2]['atlas_action_ids'],[0x132,0x142]);self.assertEqual(rows[3]['atlas_action_ids'],[0x1aa])
        self.assertNotEqual(rows[2]['addr'],rows[3]['addr']);self.assertFalse(any(h.get('proj_damage_peers') for h in rows))
    def test_rebase(self):
        d=fixture();a=N.resolve(d,BASE,'RYU')[0];b=N.resolve(d,BASE+0x20000,'RYU')[0]
        self.assertEqual([r['addr']+0x20000 for r in a],[r['addr'] for r in b])
    def test_paired_reference_required(self):
        d=fixture();struct.pack_into('>I',d,0x3640+20,0x5000)
        rows,_=N.resolve(d,BASE,'RYU');self.assertNotIn('Hadouken L',[r['move'] for r in rows])
    def test_not_damage_signature_scan(self):
        d=fixture();d[0x5500:0x55b0]=d[0x5000:0x50b0]
        self.assertEqual(len(N.resolve(d,BASE,'RYU')[0]),4)
    def test_unknown_format_count(self):
        d=fixture();struct.pack_into('>I',d,0x5014,0x99)
        rows,unknown=N.resolve(d,BASE,'RYU');self.assertEqual((len(rows),unknown),(3,1))
    def test_invalid_resource_and_partial_read(self):
        d=fixture();self.assertRaises(ValueError,N.resolve,d[:0x5000],BASE,'RYU')
        d[0xa8]=0;self.assertRaises(ValueError,N.read_resource,reader(d),TABLE)
    def test_edit_recheck_allows_changed_speed(self):
        d=fixture();h=N.resolve(d,BASE,'RYU')[0][0];struct.pack_into('>f',d,0x5090,20)
        N.verify_live(reader(d),TABLE,h)
        struct.pack_into('>I',d,0x3650,0x50b0)
        self.assertRaises(ValueError,N.verify_live,reader(d),TABLE,h)
    def test_writer_addresses_distinct(self):
        rows,_=N.resolve(fixture(),BASE,'RYU')
        for h in rows:
            row=FPI.projectile_row_from_hit(h)
            self.assertEqual(FPI.projectile_field_addr(row,'damage'),N.expected_field_address(h,'dmg'))
            self.assertEqual(FPI.projectile_field_addr(row,'proj_speed'),N.expected_field_address(h,'speed'))
        self.assertEqual(rows[2]['dmg_write_addr'],BASE+0x5172)
        self.assertEqual(rows[3]['dmg_write_addr'],BASE+0x5222)
    def test_heavy_write_does_not_touch_assist(self):
        rows,_=N.resolve(fixture(),BASE,"RYU");row=FPI.projectile_row_from_hit(rows[2])
        with patch.object(FPI.P,"_write_u16",return_value=True) as write,patch.object(FPI.P,"_write_u32") as wide:
            self.assertTrue(FPI.write_projectile_value(row,"damage",3500))
            write.assert_called_once_with(rows[2]["dmg_write_addr"],3500);wide.assert_not_called()
    def test_native_and_legacy_scopes(self):
        w=Mock();native=FPI.projectile_row_from_hit(N.resolve(fixture(),BASE,'RYU')[0][0]);legacy=FPI.projectile_row_from_hit({'addr':BASE+0x5000,'fmt':'template','dmg':1})
        for scope,n,l in [('All',True,False),('Projectiles',True,False),('Legacy projectiles',False,True)]:
            w._scope_var.get.return_value=scope
            self.assertEqual(W.LeanFrameDataWindow._scope_accepts(w,native),n)
            self.assertEqual(W.LeanFrameDataWindow._scope_accepts(w,legacy),l)
    def test_beam_native_pair(self):
        d=fixture();x=0x5400;struct.pack_into('>6I',d,0x3c40,0x3f002022,0,0,0,x,x+0x68)
        struct.pack_into('>III',d,x+8,12,0x23,720);struct.pack_into('>I',d,x+0x24,20);struct.pack_into('>I',d,x+0x84,60)
        rows,_=N.resolve(d,BASE,'RYU');h=rows[-1];self.assertEqual((h['fmt'],h['dmg'],h['dmg_write_addr']),('super_beam_card',720,BASE+x+16))
    def test_native_read_two_bulk_calls(self):
        read=Mock(side_effect=reader(fixture()));b,d=N.read_resource(read,TABLE)
        self.assertEqual(b,BASE);self.assertEqual(len(d),0x6800);self.assertEqual(read.call_count,2)

if __name__=='__main__':unittest.main()
