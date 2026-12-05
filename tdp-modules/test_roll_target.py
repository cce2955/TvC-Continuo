import unittest
from roll_capture_gui import roll_targets
from roll_capture_memory import sample, ROOT
from roll_resource_control import RollControls
from test_roll_capture import Memory

def actor(slot,cid,point=1,hp=40000):
    return dict(slot=slot,character_id=cid,point_flag=point,hp=hp)

class TargetTests(unittest.TestCase):
    def test_user_team(self):
        s={'actors':[actor('P1-C1',20,0),actor('P2-C1',21),actor('P1-C2',19),actor('P2-C2',12,0)]}
        self.assertEqual(roll_targets(s,'P1-C1'),(('P1-C2',),'P1-C2'))
    def test_no_roll(self):
        self.assertEqual(roll_targets({'actors':[actor('P1-C1',20)]},'P1-C1'),((),''))
    def test_gap(self):
        self.assertEqual(roll_targets(None,'P1-C2'),((),''))
    def test_ko_roll_excluded(self):
        self.assertEqual(roll_targets({'actors':[actor('P1-C2',19,hp=0)]}), ((),''))
    def test_multiple_prefers_active(self):
        s={'actors':[actor('P1-C1',19,0),actor('P2-C1',19)]}
        self.assertEqual(roll_targets(s),(('P1-C1','P2-C1'),'P2-C1'))
    def test_multiple_retains_explicit_choice(self):
        s={'actors':[actor('P1-C1',19,0),actor('P2-C1',19)]}
        self.assertEqual(roll_targets(s,'P1-C1'),(('P1-C1','P2-C1'),'P1-C1'))
    def test_tagged_out_single_roll_still_selected(self):
        self.assertEqual(roll_targets({'actors':[actor('P1-C2',19,0)]}),(('P1-C2',),'P1-C2'))
    def test_p1_c2_end_to_end_write(self):
        m=Memory();r=0x92420000;m.put(r,bytes(0x4664));m.word(ROOT+16,r)
        m.word(m.p+0x14,20);m.word(r+4,2);m.word(r+0x14,19);m.word(r+0x24,40000);m.word(r+0x28,40000);m.word(r+0x2c,40000);m.word(r+0x1e8,1);m.word(r+0x44a0,1)
        read=lambda:sample(m.read,require_training=False,include_standard=True)
        events=[];c=RollControls(m.read,lambda a,v:(m.word(a,v) or True),lambda k,**kw:events.append((k,kw)))
        s=read();_,target=roll_targets(s,'P1-C1');c.request(s,target,'charge',1);c.tick(read());c.request(read(),target,'puddles',5);c.tick(read())
        self.assertEqual(int.from_bytes(m.read(r+0x4600,4),'big'),1);self.assertEqual(int.from_bytes(m.read(r+0x4604,4),'big'),5)
        self.assertEqual(m.read(m.p+0x4600,4),b'\0'*4)
        self.assertEqual([e[1]['slot'] for e in events if e[0]=='roll_write_verified'],['P1-C2','P1-C2'])
