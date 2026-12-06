"""Read-only Yatterman-2 fighter and spawned-actor research for STKE08."""
import struct,time,math
ROOT=0x803C9FCC; DIRECTOR=0x803EFB4C; MODE=0x803EB7DC
TABLE=0x80476E50; POOL=0x91B159B4; STRIDE=0x1A4; COUNT=48
CID=28; SLOTS=('P1-C1','P2-C1','P1-C2','P2-C2')
FIELDS=range(0x45FC,0x4664,4)
from .memory import Reject

def u(b,o=0):return struct.unpack_from('>I',b,o)[0]
def s(b,o=0):return struct.unpack_from('>i',b,o)[0]
def hx(a):return f'{a:08X}'
def valid(a,n):return isinstance(a,int) and a%4==0 and n>0 and (0x80000000<=a<=0x81800000-n or 0x90000000<=a<=0x94000000-n)
def get(read,a,n):
    if not valid(a,n):raise Reject('invalid address '+hx(a))
    b=read(a,n)
    if b is None or len(b)!=n:raise Reject('short read '+hx(a))
    return bytes(b)
def word(read,a):return u(get(read,a,4))
def snapshot(read):
    if get(read,0x80000000,6)!=b'STKE08':raise Reject('STKE08 required')
    d=word(read,DIRECTOR); db=get(read,d,0x40); mode=word(read,MODE)
    if s(db,12)!=4:raise Reject('waiting for active battle')
    roots=get(read,ROOT,28); fighters=[]; owners={}; seen=set()
    for i,slot in enumerate(SLOTS):
        p=u(roots,i*8)
        if p in seen or not valid(p,0x4664):continue
        h=get(read,p,0x84); cid=u(h,0x14)
        if u(h,4)!=i or not 1<=cid<=31 or not 1<=u(h,0x24)<=1000000:continue
        seen.add(p); ac=get(read,p+0x1d8,0x38); f={'slot':slot,'base':hx(p),'cid':cid,'hp':u(h,0x28),'meter':u(h,0x4c),'action':u(ac,0x10),'frame_raw':u(ac),'queued':u(ac,0x34)}
        if cid==CID:
            r=get(read,p+0x4300,0x364); f['resources']={hx(o)[-4:]:u(r,o-0x4300) for o in FIELDS};f['point_flag']=u(r,0x1a0);f['resource_window']=r.hex(); f['action_window']=ac.hex(); owners[p]=slot
        if get(read,p+4,0x14)!=h[4:0x18] or word(read,p+0x1e8)!=f['action']:raise Reject('fighter/action changed during sample')
        fighters.append(f)
    if not owners:raise Reject('waiting for Yatterman-2 in battle')
    table=get(read,TABLE,64); table_ptrs={u(table,i*4) for i in range(16)}; table_ptrs.discard(0)
    # Pool location is a known build-specific candidate, not a guaranteed exhaustive registry.
    pool_ok=True
    try: slab=get(read,POOL,STRIDE*COUNT)
    except Reject: slab=b'';pool_ok=False
    addresses={p for p in table_ptrs if 0x91000000<=p<=0x94000000-STRIDE and p%4==0}
    if pool_ok:addresses.update(POOL+i*STRIDE for i in range(COUNT))
    actors=[]; unread=0
    for p in sorted(addresses):
        try:
            raw=slab[p-POOL:p-POOL+STRIDE] if pool_ok and POOL<=p<POOL+STRIDE*COUNT and (p-POOL)%STRIDE==0 else get(read,p,STRIDE)
            owner=u(raw,0x130); aid=u(raw,0x134); mirror=u(raw,0x138); link=u(raw,0x13c)
            if owner not in owners or not 0<aid<=0xffff:continue
            xyz=struct.unpack('>fff',b''.join(raw[o:o+4] for o in (0x5c,0x6c,0x7c)))
            if not all(math.isfinite(x) and abs(x)<100 for x in xyz):continue
            linked=None; linked_owner=None
            if 0x90000000<=link<=0x94000000-0xc0 and link%4==0:
                try:
                    lr=get(read,link,0xc0);linked_owner=u(lr,0x30)
                    if linked_owner==owner:linked=lr.hex()
                except Reject:unread+=1
            # Do not treat unregistered leftover pool data as a confirmed live object.
            if p not in table_ptrs and linked is None:continue
            if get(read,p+0x130,16)!=raw[0x130:0x140]:continue
            actors.append(dict(address=hx(p),owner=hx(owner),slot=owners[owner],id=aid,mirror=hx(mirror),link=hx(link),linked_owner=hx(linked_owner) if linked_owner is not None else None,table=p in table_ptrs,confidence='table' if p in table_ptrs else 'pool_owner_match_candidate',xyz=list(xyz),status20=u(raw,0x20),raw=raw.hex(),linked_raw=linked))
        except Reject:unread+=1
    if get(read,ROOT,28)!=roots or word(read,DIRECTOR)!=d or word(read,MODE)!=mode or word(read,d+12)!=4:raise Reject('battle changed during sample')
    if get(read,0x80000000,6)!=b'STKE08':raise Reject('game changed during sample')
    return dict(host_monotonic_ns=time.monotonic_ns(),director=hx(d),mode=mode,fighters=fighters,actors=actors,actor_table=[hx(u(table,i*4)) for i in range(16)],pool_read=pool_ok,unread_actors=unread)

