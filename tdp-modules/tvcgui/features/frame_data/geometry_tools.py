"""Structured STKE08 move geometry and live skeletal descriptors.
No imports from the overlay renderer: data layouts match its existing readers.
"""
import math
import struct

GEOMETRY_HEADER=bytes.fromhex('350d203f')
GEOMETRY_SIZE=0x48
RADIUS_OFFSET=0x44
MAX_SCAN=0x8000

def exact(read,addr,n):
    raw=read(addr,n)
    if raw is None or len(raw)!=n:raise ValueError(f'Short memory read at 0x{addr:08X}')
    return bytes(raw)

def geometry_packets(raw,start):
    out=[]
    for off in range(0,len(raw)-GEOMETRY_SIZE+1,4):
        if raw[off:off+4]!=GEOMETRY_HEADER:continue
        words=struct.unpack_from('>18I',raw,off)
        if any(words[j]!=0x3f for j in (2,4,6,8,10,12,14,16)):continue
        f=struct.unpack_from('>18f',raw,off)
        if not all(math.isfinite(f[j]) for j in (3,5,7,11,13,15,17)) or not 0<=f[17]<=100000:continue
        out.append(dict(offset=off+RADIUS_OFFSET,address=start+off+RADIUS_OFFSET,packet=start+off,radius=f[17],bones=(words[1],words[9]),endpoints=(f[3],f[5],f[7],f[11],f[13],f[15]),raw=bytes(raw[off:off+GEOMETRY_SIZE])))
    return out

def populate_geometry(mv,packets):
    c=[(p['offset'],p['radius']) for p in packets]
    old=mv.get('hb_off');selected=next((p for p in c if p[0]==old),c[0] if c else (None,None))
    mv.update(hb_candidates=c,hb_off=selected[0],hb_r=selected[1],hb_geometry_scanned=True)

def set_radius(read,write,packet,value,guard):
    if not math.isfinite(value) or not 0<=value<=100000:raise ValueError('Enter a finite radius from 0 to 100000 script units')
    guard()
    if exact(read,packet['packet'],GEOMETRY_SIZE)!=packet['raw']:raise ValueError('Geometry changed; refresh before editing')
    payload=struct.pack('>f',value)
    if not write(packet['address'],payload) or exact(read,packet['address'],4)!=payload:raise ValueError('Radius write not verified')
    return struct.unpack('>f',payload)[0]

DESC_BASE=0xc20; DESC_SIZE=0x18; DESC_COUNT=24

def live_bones(read,base):
    raw=exact(read,base+DESC_BASE,DESC_SIZE*DESC_COUNT);out=[]
    for i in range(DESC_COUNT):
        data=raw[i*DESC_SIZE:(i+1)*DESC_SIZE]
        typ,ptr,x,y,z,r=struct.unpack('>II4f',data)
        if not typ and not ptr:break
        if not (0x80000000<=ptr<=0x81800000-48 and ptr%4==0):continue
        if not all(map(math.isfinite,(x,y,z,r))) or not 0<=r<=100:continue
        try:matrix=exact(read,ptr,48);vals=struct.unpack('>12f',matrix)
        except ValueError:continue
        if not all(map(math.isfinite,vals)):continue
        # Retain descriptor rows even when the pose is not initialized; writes are guarded.
        ready=all(0.0001<math.hypot(*vals[i:i+3])<=100 for i in (0,4,8))
        out.append(dict(index=i,address=base+DESC_BASE+i*DESC_SIZE,ptr=ptr,type=typ,local=(x,y,z),radius=r,matrix=vals,ready=ready,raw=data))
    return out

def set_descriptor(read,write,base,row,values,guard):
    if len(values)!=4 or not all(math.isfinite(x) and abs(x)<=100 for x in values) or values[3]<0:raise ValueError('Enter finite X/Y/Z offsets and a nonnegative radius (max 100)')
    guard(); current=exact(read,row['address'],DESC_SIZE)
    if current!=row['raw'] or row['address']!=base+DESC_BASE+row['index']*DESC_SIZE:raise ValueError('Bone descriptor changed; refresh and retry')
    payload=struct.pack('>4f',*values)
    if not write(row['address']+8,payload) or exact(read,row['address']+8,16)!=payload:raise ValueError('Descriptor write not verified')

def set_matrix(read,write,row,values,guard,expected=None):
    if not row['ready'] or len(values)!=12 or not all(math.isfinite(v) and abs(v)<=100 for v in values):raise ValueError('Invalid or uninitialized bone matrix')
    if not all(math.hypot(*values[i:i+3])>1e-5 for i in (0,4,8)):raise ValueError('Cannot collapse a matrix axis')
    guard()
    if exact(read,row['address'],DESC_SIZE)[:8]!=row['raw'][:8]:raise ValueError('Bone pointer changed')
    old=exact(read,row['ptr'],48)
    if expected is not None and old!=expected:raise ValueError('Bone pose changed; refresh or use a stable pose')
    payload=struct.pack('>12f',*values)
    if not write(row['ptr'],payload) or exact(read,row['ptr'],48)!=payload:raise ValueError('Matrix write not verified (native animation may immediately overwrite it)')

def live_attack_boxes(read,base):
    raw=exact(read,base+0x503,0xbd);out=[]
    for i in range(3):
        off=i*0x40;flag=raw[off];x,y=struct.unpack_from('>2f',raw,off+0x21);r=struct.unpack_from('>f',raw,off+0x39)[0]
        if flag&1 and all(map(math.isfinite,(x,y,r))) and r>=0:out.append(dict(index=i,flag=flag,x=x,y=y,radius=r,address=base+0x53c+off))
    return out

# Verified native geometry operands. Two bone-relative endpoints, one radius.
GEOMETRY_COMPONENTS = ("A X", "A Y", "A Z", "B X", "B Y", "B Z", "Radius")
GEOMETRY_OFFSETS = (12, 20, 28, 44, 52, 60, 68)

def edit_shape(read, write, packet, values, guard):
    """Update only selected operands, after confirming ownership and full original packet.

    The verified packet is rewritten with only its float operands changed.
    Dolphin memory writes are not synchronized to native simulation ticks.
    """
    if len(values) != 7 or not all(math.isfinite(v) and abs(v) <= 100000 for v in values) or values[-1] < 0:
        raise ValueError('Enter finite native offsets (±100000) and a nonnegative radius')
    guard()
    before=exact(read,packet['packet'],GEOMETRY_SIZE)
    if before!=packet['raw']:raise ValueError('Geometry changed; refresh before editing')
    new=bytearray(before)
    for off,v in zip(GEOMETRY_OFFSETS,values):struct.pack_into('>f',new,off,v)
    if new == before:return
    # A single packet write avoids an intermediate partially modified shape.
    # Headers, bone IDs and untouched bytes are retained exactly.
    if not write(packet['packet'],bytes(new)) or exact(read,packet['packet'],GEOMETRY_SIZE)!=bytes(new):
        raise ValueError('Shape write could not be verified; refresh before retrying')
