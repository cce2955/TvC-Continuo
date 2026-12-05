"""Read-only STKE08 Roll resource and health capture.
No hooks, writes, save states or Continuo modifications. Host-time samples, not game frames.
"""
import datetime as dt
import json
import pathlib
import struct
import time

ROOT=0x803C9FCC
DIRECTOR=0x803EFB4C
MODE=0x803EB7DC
SLOTS=('P1-C1','P2-C1','P1-C2','P2-C2')
NAMES={11:'Gold Lightan',22:'PTX-40A',12:'Ryu',4:'Polimar',20:'Saki',18:'Volnutt',19:'Roll',21:'Soki',29:'Zero'}
class Reject(Exception): pass

def u(b,o=0):return struct.unpack_from('>I',b,o)[0]
def s(b,o=0):return struct.unpack_from('>i',b,o)[0]
def valid(a,n):return isinstance(a,int) and a%4==0 and n>0 and (0x80000000<=a<=0x81800000-n or 0x90000000<=a<=0x94000000-n)
def classify(v):
    if v==0x100000:return 'sentinel_100000'
    if v==0xffffffff:return 'sentinel_minus_one'
    if 0<=v<0x300:return 'below_candidate_threshold'
    if 0x300<=v<=0x5ff:return 'threshold_branch_range'
    return 'other_reaction_family'

def sample(read, require_training=True, include_standard=False):
    def get(a,n):
        if not valid(a,n):raise Reject('invalid address')
        b=read(a,n)
        if b is None or len(b)!=n:raise Reject('short read at %08X'%a)
        return bytes(b)
    def word(a):return u(get(a,4))
    if get(0x80000000,6)!=b'STKE08':raise Reject('STKE08 required')
    d=word(DIRECTOR);db=get(d,0x40)
    mode=word(MODE)
    if s(db,12)!=4 or (require_training and (mode,s(db,0x38))!=(11,-120)):raise Reject('active battle phase required' if not require_training else 'active offline training required')
    roots=get(ROOT,28);actors=[];seen=set()
    for idx,slot in enumerate(SLOTS):
        p=u(roots,8*idx)
        if not valid(p,0x4664) or p in seen:continue
        head=get(p,0x84);cid=u(head,0x14);hpmax=u(head,0x24)
        if u(head,4)!=idx or not 1<=cid<=31 or not 1<=hpmax<=1000000:continue
        seen.add(p)
        act=get(p+0x1d8,0x38);tim=get(p+0x11c0,0x70);freeze=get(p+0x211c,8);r=get(p+0x4480,0x1e4)
        if get(p+4,0x14)!=head[4:0x18] or get(p+0x1e8,4)!=act[0x10:0x14]:raise Reject('fighter/action changed during read')
        def field(o):return u(r,o-0x4480)
        a=dict(slot=slot,base=f'0x{p:08X}',character_id=cid,name=NAMES.get(cid,str(cid)),hp=u(head,0x28),hp_pool=u(head,0x2c),red_hp=max(0,u(head,0x2c)-u(head,0x28)),hp_max=hpmax,last_damage=u(head,0x40),meter=u(head,0x4c),action=u(act,0x10),action_frame_raw=u(act),queued_action=u(act,0x34),combo_count=u(tim,4),blockstun=u(tim,0x44),hitstun=u(tim,0x50),timer_1218=s(tim,0x58),timer_1228=s(tim,0x68),freeze_211c=s(freeze),freeze_2120=s(freeze,4),flags_0058=u(head,0x58),flags_0060=u(head,0x60),flags_0064=u(head,0x64),reaction=field(0x4480),reaction_timer=s(r,4),reaction_secondary_timer=s(r,8),point_flag=field(0x44a0),baroque_active=field(0x44bc),baroque_spent=field(0x454c))
        a['health_native']={'hp_adjust':s(head,0x30),'pool_adjust':s(head,0x34),'pool_expand':u(head,0x38),'damage_accumulator':u(head,0x44),'flags_0080':u(head,0x80)}
        a['reaction_class']=classify(a['reaction'])
        if cid in (22,11,18,19,21,29):
            a['resource_raw']={f'{o:04X}':field(o) for o in range(0x45fc,0x4664,4)}
        if cid in (4,20) and include_standard:
            a['mechanic_value']=field(0x4608 if cid==4 else 0x460c)
        if cid==19:
            a['roll']={'power_flags':field(0x4600),'charged':bool(field(0x4600)&1),'puddle_stacks_raw':field(0x4604)}
        if cid==22:
            f=field(0x45fc)
            a['ptx']={'bank_a_flag':f&15,'bank_b_flag':(f>>4)&15,'ammo_a':field(0x4618),'ammo_b':field(0x461c),'state_a':field(0x4600),'state_b':field(0x4604),'flags_raw':f}
        actors.append(a)
    if not actors or not any(a['character_id']==19 for a in actors):raise Reject('No Roll in active battle')
    if get(ROOT,28)!=roots or word(DIRECTOR)!=d or word(MODE)!=mode or get(d+12,4)!=db[12:16] or (require_training and get(d+0x38,4)!=db[0x38:0x3c]) or get(0x80000000,6)!=b'STKE08':raise Reject('battle changed during sample')
    return {'host_monotonic_ns':time.monotonic_ns(),'timestamp_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'director':f'0x{d:08X}','mode':mode,'actors':actors}

def brief(a):
    p=a.get('ptx');t=f"{a['slot']} {a['name']} act=0x{a['action']:04X} HP={a['hp']} reaction=0x{a['reaction']:X} timers={a['reaction_timer']}/{a['reaction_secondary_timer']} queue=0x{a['queued_action']:X}"
    if p:t+=f" | A flag={p['bank_a_flag']:X} ammo={p['ammo_a']} B flag={p['bank_b_flag']:X} ammo={p['ammo_b']} flags=0x{p['flags_raw']:X}"
    return t

def word(read,addr):
    b=read(addr,4)
    if b is None or len(b)!=4:raise Reject('short immediate read')
    return struct.unpack('>I',b)[0]

