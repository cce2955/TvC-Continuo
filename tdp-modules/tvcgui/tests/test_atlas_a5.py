import unittest
import tempfile
import json
from pathlib import Path
from collections import Counter
from tvcgui.engine.knowledge import get_knowledge, parse_action, asset_for_name, asset_for_id, CaptureView
from tvcgui.engine.fields import DOL_SHA1

class AtlasKnowledgeTests(unittest.TestCase):
    def setUp(self):self.k=get_knowledge();self.ryu=asset_for_name('Ryu')
    def test_inventory(self):
        self.assertEqual(len(self.k.assets),32)
        self.assertEqual(sum(len(v['direct']) for v in self.k.assets.values()),2153)
        self.assertEqual(sum(len(v['partner']) for v in self.k.assets.values()),32)
        counts=Counter(row[-1] for v in self.k.assets.values() for row in v['markers']);self.assertEqual(counts,{'combined':760,'grammar':746})
    def test_exact_root_and_scenario(self):
        self.assertIn((0x1d63c,17,0x1d644,999,('combined','grammar')),self.k.markers(self.ryu,0x130))
        self.assertEqual(self.k.markers(self.ryu,0xffff),[])
        self.assertEqual(len(self.k.direct(self.ryu)),77)
    def test_partner_is_local(self):
        self.assertEqual(self.k.partner(self.ryu,0x1a0),[[194572,416,194428]])
        self.assertEqual(self.k.partner(self.ryu,0x100),[])
    def test_action_parsing(self):
        self.assertEqual(parse_action('0x130'),304);self.assertEqual(parse_action('304'),304)
        for text in ['-1','10000h','0x10000','', '1.0']:
            with self.assertRaises(ValueError):parse_action(text)
    def test_unknown_asset(self):
        self.assertEqual(asset_for_name('Yami'),'');self.assertEqual(asset_for_id(23),'');self.assertEqual(asset_for_id(12),self.ryu)
    def test_capture_identity(self):
        a={'character_id':12,'action_raw':256,'action_clock':6}; b={'character_id':13,'action_raw':256,'action_clock':9}; c={'character_id':12,'action_raw':257}
        cap=CaptureView({'expected_dol_sha1':DOL_SHA1,'samples':[a,b,c],'attack_summaries':[a],'gaps':3})
        self.assertEqual(cap.rows(self.ryu,256),([a],[a]));self.assertEqual(cap.rows(self.ryu,257),([c],[]));self.assertEqual(cap.gaps,3)
        self.assertEqual(cap.rows(asset_for_name('Chun-Li'),256),([b],[]))
    def test_bad_capture(self):
        for d in [{}, {'expected_dol_sha1':DOL_SHA1,'samples':{}}, {'expected_dol_sha1':DOL_SHA1,'samples':[None]}]:
            with self.assertRaises(ValueError):CaptureView(d)
    def test_capture_file(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'capture.json';p.write_text(json.dumps({'expected_dol_sha1':DOL_SHA1,'samples':[]}));self.assertEqual(CaptureView.load(p).rows(self.ryu,256),([],[]))
            p.write_bytes(b' '* (16*1024*1024+1));self.assertRaises(ValueError,CaptureView.load,p)

if __name__=='__main__':unittest.main()
