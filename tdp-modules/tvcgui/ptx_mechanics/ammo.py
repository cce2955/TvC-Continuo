from .memory import sample, Reject, ROOT, DIRECTOR, MODE, SLOTS, valid, word
COUNTS=(30,60,120,255)
WEAPONS={1:30,2:3,4:1,8:1}
MAX_AMMO=255
def valid_count(n):return type(n) is int and 1<=n<=MAX_AMMO
def loaded(flag,n):return flag in WEAPONS and valid_count(n)
def live_sample(read):return sample(read,require_training=False,include_standard=True)
def identity(s,a):return (s['director'],s['mode'],a['slot'],a['base'],a['character_id'],a['hp_max'])
def actor(s,slot):
    a=next((a for a in s['actors'] if a['slot']==slot and a['character_id']==22),None)
    if not a:raise Reject('PTX unavailable')
    return a
def current_bank(read,s,a,bank):
    if bank not in ('A','B'):raise Reject('Bad bank')
    base=int(a['base'],16);d=int(s['director'],16);i=SLOTS.index(a['slot']);off=0x4618 if bank=='A' else 0x461c
    if not valid(base,0x4664) or not valid(d,0x40):raise Reject('Invalid battle pointers')
    if (read(0x80000000,6)!=b'STKE08' or word(read,DIRECTOR)!=d or word(read,MODE)!=s['mode'] or word(read,d+12)!=4 or word(read,ROOT+8*i)!=base or word(read,base+4)!=i or word(read,base+0x14)!=22 or word(read,base+0x24)!=a['hp_max'] or not 0<word(read,base+0x28)<=a['hp_max'] or word(read,base+0x44a0)!=1):raise Reject('PTX identity or active battle changed')
    flags=word(read,base+0x45fc);flag=(flags>>(0 if bank=='A' else 4))&15;n=word(read,base+off)
    if not loaded(flag,n):raise Reject('Waiting for a loaded weapon (flags 1/2/4/8, positive ammo)')
    return base,off,n,flag
class LiveAmmo:
    def __init__(self,read,write,emit):self.read,self.write,self.emit=read,write,emit;self.locked=False
    def apply(self,s,a,bank,value):
        if self.locked or not valid_count(value):raise Reject('Ammo writes locked or invalid count')
        base,off,old,flags=current_bank(self.read,s,a,bank)
        if flags!=a['ptx']['bank_'+bank.lower()+'_flag']:raise Reject('Weapon changed before refill')
        if old==value:return old,False
        # The game may fire between reads. Recheck identity and equipment, not action or the other bank.
        b,o,n,f=current_bank(self.read,s,a,bank)
        if (b,o,f)!=(base,off,flags):raise Reject('Equipment changed before refill')
        if n==value:return n,False
        self.locked=True
        self.emit('ammo_attempt',bank=bank,address=f'0x{base+off:08X}',old=n,new=value,action=a['action'])
        if not self.write(base+off,value):raise Reject('Ammo write failed or uncertain')
        try:_,_,actual,postflags=current_bank(self.read,s,a,bank)
        except Reject:
            self.emit('ammo_readback_uncertain',bank=bank);raise
        if postflags!=flags or not 1<=actual<=value:raise Reject('Unexpected ammo readback')
        # Native decrement can happen after the write. Do not require exact equality while firing.
        self.locked=False;self.emit('ammo_observed',bank=bank,requested=value,actual=actual,exact=actual==value);return actual,True
class Jobs:
    def __init__(self):self.jobs={};self.counts={'A':0,'B':0}
    def arm(self,s,a,bank,value,repeat):
        if bank not in ('A','B') or not valid_count(value):raise Reject('Invalid request')
        self.jobs[bank]=(identity(s,a),value,repeat);self.counts[bank]=0
    def stop(self,b):self.jobs.pop(b,None)
    def clear(self):self.jobs.clear()
    def tick(self,s,a,engine):
        status={};local=False
        for bank,(ident,value,repeat) in list(self.jobs.items()):
            if ident!=identity(s,a):self.stop(bank);status[bank]='Stopped: fighter changed';continue
            p=a['ptx'];b=bank.lower();n=p['ammo_'+b]
            if not loaded(p['bank_'+b+'_flag'],n):status[bank]='Waiting: loaded weapon with positive ammo';continue
            if repeat and n>=value:status[bank]=f'Holding {value} | refills {self.counts[bank]}';continue
            try:
                actual,wrote=engine.apply(s,a,bank,value);local|=wrote
                if wrote:self.counts[bank]+=1
                if not repeat:self.stop(bank)
                status[bank]=f'{"Auto-refill" if repeat else "Set"}: {actual} / {value} | writes {self.counts[bank]}'
            except Reject as e:
                if engine.locked:raise
                status[bank]='Waiting: '+str(e)
        return status,local
