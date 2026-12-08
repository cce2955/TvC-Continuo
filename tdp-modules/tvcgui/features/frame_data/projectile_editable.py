"""Catalog-backed editing: addresses come from native references, never damage matching.

All mapped live cards are eligible, including prepared/child/effect cards.
Computed values and resource identity are not writable memory fields.
"""
import hashlib
import math
import struct
from .projectile_effect_bindings import EFFECT_BINDINGS
from .projectile_override_catalog import OVERRIDES

MEM2_BASE, MEM2_END = 0x90000000, 0x94000000
# (field, primary-relative offset, storage type). Native constructor copy.
PRIMARY = {'dmg':(0x10,'I'), 'engine_contact_limit':(0x24,'i'),
           'engine_interval':(0x28,'i'), 'kb_x':(0x34,'f'), 'kb_y':(0x38,'f'),
           'radius':(0x3c,'f'), 'fx':(0x40,'I'),
           'raw_flags_a':(8,'I'), 'raw_flags_b':(12,'I'), 'hitstop_operand':(0x18,'i')}
MOTION_COMMON = {'spawn_selector':(0,'I'), 'spawn_offset_1':(4,'f'),
                 'spawn_offset_2':(8,'f'), 'spawn_offset_3':(12,'f'),
                 'timer_init':(0x1c,'i')}
MOTION0 = {'speed':(0x28,'f'), 'accel':(0x2c,'f'), 'min_speed':(0x30,'f'),
           'max_speed':(0x34,'f'), 'arc':(0x38,'f'), 'arc2':(0x3c,'f'),
           'motion_98':(0x40,'f'), 'motion_9c':(0x44,'f')}
STEERING4 = {'steer_base_turn':(0x40,'f'), 'steer_distance_turn':(0x44,'f'), 'steer_angle_threshold':(0x48,'f'),
             'steer_delay':(0x4c,'i'), 'steer_window_a':(0x50,'i'), 'steer_window_b':(0x54,'i'),
             'steer_switch':(0x58,'i'), 'steer_attachment':(0x5c,'I'),
             'steer_target_x':(0x60,'f'), 'steer_target_y':(0x64,'f'), 'steer_target_z':(0x68,'f')}
FINISH = {'dmg':(8,'I'), 'raw_flags_a':(0,'I'), 'raw_flags_b':(4,'I'),
          'kb_x':(36,'f'), 'kb_y':(40,'f'), 'fx':(44,'I')}
FINISH_WORDS = (0,4,8,12,16,28,32,36,40,44,48,52,56,60,64,68,72)

def _span(data,p,n):return 0<=p and p+n<=len(data)

def effect_matches(data,asset):
    spec=EFFECT_BINDINGS.get(asset)
    if not spec or not data or len(data)!=spec['size'] or data[:12].hex()!=spec['prefix']:return False
    d=bytearray(data)
    for a,b in spec['ranges']:d[a:b]=bytes(b-a)
    return hashlib.sha256(d).hexdigest()==spec['digest']

def find_effect(read,asset,*,lo=MEM2_BASE,hi=MEM2_END,chunk=0x100000):
    """One explicit MEM2 sweep. Fail closed on duplicate or incomplete resources."""
    spec=EFFECT_BINDINGS.get(asset)
    if not spec:return None
    needle=bytes.fromhex(spec['anchor']);overlap=b'';seen=set();matches=[];complete=True
    for a in range(lo,hi,chunk):
        n=min(chunk,hi-a);b=read(a,n)
        if not b or len(b)!=n:overlap=b'';complete=False;continue
        d=overlap+bytes(b);origin=a-len(overlap);i=0
        while True:
            i=d.find(needle,i)
            if i<0:break
            base=origin+i-spec['anchor_offset'];i+=1
            if base%4 or base in seen or not lo<=base<=hi-spec['size']:continue
            seen.add(base)
            if read(base,12)!=bytes.fromhex(spec['prefix']):continue
            data=read(base,spec['size'])
            # Loaded effect SEQs have a relocated context pointer at +0xC.
            ctx=struct.unpack_from('>I',data,12)[0] if data and len(data)>=16 else 0
            if not (0x80000000<=ctx<0x81800000 or MEM2_BASE<=ctx<MEM2_END):continue
            if effect_matches(data,asset):matches.append((base,bytes(data)))
            if len(matches)>1:return None
        overlap=d[-(len(needle)-1):]
    return matches[0] if complete and len(matches)==1 else None

def field_map(record,motion=None,finish=False,boundaries=()):
    p=record['primary'];out={}
    def add(layout,start):
        for k,(off,t) in layout.items():out[k]=(start+off,t)
    if finish:
        add(FINISH,p); used={off-p for off,t in out.values()}
        for off in FINISH_WORDS:
            if off not in used:out[f'raw_primary_{off:02x}']=(p+off,'I')
        limit=min((b for b in boundaries if b>p),default=p+0x4c)
        return {k:(q,t) for k,(q,t) in out.items() if q+struct.calcsize('>'+t)<=limit}
    add(PRIMARY,p)
    # Expose other copied primary words as raw operands, not invented meanings.
    # Keep structural prefix and geometry resource pointer out of this editor.
    used={off-p for off,t in out.values()}
    for off in range(8,0x68,4):
        if off not in used and off!=0x60:out[f'raw_primary_{off:02x}']=(p+off,'I')
    limit=min((b for b in boundaries if b>p),default=p+0x68)
    out={k:(q,t) for k,(q,t) in out.items() if q+struct.calcsize('>'+t)<=limit}
    if motion:
        m=motion['offset'];n=len(motion['words'])*4
        n=min(n,min((b-m for b in boundaries if b>m),default=n))
        ml=dict(MOTION_COMMON)
        if motion['family']==0:ml.update(MOTION0)
        if motion['family']==4:ml.update(STEERING4)
        used={off for off,t in ml.values()}
        for off in range(0,n,4):
            if off not in used:ml[f'raw_motion_{off:02x}']=(off,'I')
        add({k:(off,t) for k,(off,t) in ml.items() if off+struct.calcsize('>'+t)<=n},m)
    return out

def attach(hit,record,data,base,asset,motion=None,finish=False,boundaries=()):
    if data is None:return hit
    fields=field_map(record,motion,finish,boundaries)
    fields={k:(p,t) for k,(p,t) in fields.items() if _span(data,p,struct.calcsize('>'+t))}
    override_labels={}
    if not finish and record.get('resource','fighter')=='fighter' and motion:
        for p,m,spawn,site,guard,operands,actions in OVERRIDES.get(asset,()):
            if p!=record['primary'] or m!=motion['offset'] or spawn not in record.get('sites',()):continue
            raw=b''.join(struct.pack('>I',x) for x in guard)
            if not _span(data,site,len(raw)) or data[site:site+len(raw)]!=raw:continue
            if not all(_span(data,q,4) and site+len(raw)<=q<spawn for q,t,l in operands):continue
            for q,t,label in operands:
                k=f'override_{q:x}';fields[k]=(q,t);override_labels[k]=f'{label} · site 0x{site:X} · actions '+', '.join(hex(a) for a in actions)
    if not finish and record.get('header','')[16:32]=='0000000c00000023' and motion and motion['family']==3:
        from .native_projectiles import BEAM_FIELDS, BEAM_WRITABLE
        by_offset={q:t for q,t in fields.values()}
        p=record['primary']
        for k in BEAM_WRITABLE:
            off,t=BEAM_FIELDS[k];q=p+off
            if by_offset.get(q)==t or (q in by_offset and by_offset[q] in ('I','i') and t in ('I','i','f')):
                fields[k]=(q,t)
    values={k:struct.unpack_from('>'+t,data,p)[0] for k,(p,t) in fields.items()}
    # Only display legacy extras with existing exact writers; the new generic
    # route replaces the primary/motion field coordinates where applicable.
    for k in tuple(hit):
        if k in ('speed','accel','min_speed','max_speed','arc','arc2','motion_98','motion_9c','timer_init','spawn_selector','spawn_offset_1','spawn_offset_2','spawn_offset_3') and k not in fields:hit.pop(k,None)
    hit.update({k:values[k] for k in fields})
    hit['atlas_override_labels']=override_labels
    hit.update(atlas_catalog_edit=True,atlas_read_only=False,atlas_catalog_asset=asset,
               atlas_catalog_resource=record.get('resource','fighter'),atlas_field_map=fields,
               atlas_motion_key=(motion['offset'],motion['family']) if motion else None,
               atlas_edit_base=base,atlas_edit_size=len(data),atlas_edit_primary=record['primary'],
               atlas_edit_finish=finish,addr=base+record['primary'],dmg_write_addr=base+fields['dmg'][0])
    if record.get('resource')=='effect':hit['atlas_effect_context']=struct.unpack_from('>I',data,12)[0]
    return hit

def address(hit,key):
    if not hit.get('atlas_catalog_edit') or hit.get('atlas_read_only'):return None
    spec=hit.get('atlas_field_map',{}).get(key)
    if not spec:return None
    p,t=spec;base=hit['atlas_edit_base'];n=struct.calcsize('>'+t)
    if 0<=p<=hit['atlas_edit_size']-n and MEM2_BASE<=base and base+hit['atlas_edit_size']<=MEM2_END:return base+p
    return None

def payload(hit,key,value):
    if address(hit,key) is None:raise ValueError('No live field address; rescan projectiles')
    _,t=hit['atlas_field_map'][key]
    if t=='f':
        value=float(value)
        if not math.isfinite(value):raise ValueError('Expected finite number')
    else:value=int(value)
    if key in ('min_speed','max_speed','accel'):
        v=dict(hit,**{key:value})
        if not (0<=v.get('min_speed',0)<=v.get('max_speed',0) and v.get('accel',0)>=0):raise ValueError('Require 0 <= minimum <= maximum and multiplier >= 0')
    try:return struct.pack('>'+t,value)
    except (OverflowError,struct.error) as e:raise ValueError(str(e)) from e

def verify(read,table,hit):
    from . import native_projectiles as NP, projectile_engine as PE
    base,data=NP.read_resource(read,table)
    effect=None
    if hit['atlas_catalog_resource']=='effect':
        eb=hit['atlas_edit_base'];d=read(eb,hit['atlas_edit_size'])
        if not effect_matches(d,hit['atlas_catalog_asset']) or struct.unpack_from('>I',d,12)[0]!=hit.get('atlas_effect_context'):
            raise ValueError('Effect resource changed; rescan projectiles')
        effect=(eb,d)
    rows,_,profile=PE.resolve_engine(data,base,hit['key'],effect=effect)
    matches=[h for h in rows if h.get('atlas_catalog_edit') and all(h.get(k)==hit.get(k) for k in ('atlas_catalog_asset','atlas_catalog_resource','atlas_edit_base','atlas_edit_primary','atlas_motion_key','atlas_edit_finish','atlas_field_map'))]
    if len(matches)!=1:raise ValueError('Projectile binding changed; rescan projectiles')
    return matches[0]
