"""Bounded, resource-relative projectile definition discovery (STKE08).

An exact 3F002022 site with a paired resource-relative record reference is
stronger than a damage signature. Root containment is static association, not
proof that the site executes or that a live actor belongs to that move.
"""
from __future__ import annotations
from bisect import bisect_right
import math
import struct
import hashlib
import json

TABLE_OFFSET = 0xC0
MAX_RESOURCE = 0x90000
OP = b'\x3f\x00\x20\x22'
# Existing template writer coordinates, relative to the damage word (+0x10
# from the referenced card). Do not infer the meanings of new raw words.
# Normal offsets are damage-relative, beam offsets are card-relative.
TEMPLATE_FIELDS = {
    'radius':(0x2c,'f'), 'kb_x':(0x24,'f'), 'kb_y':(0x28,'f'),
    'motion_family':(0x50,'H'), 'type':(0x51,'B'), 'id':(0x52,'H'),
    'spawn_selector':(0x58,'I'), 'spawn_offset_1':(0x5c,'f'),
    'spawn_offset_2':(0x60,'f'), 'spawn_offset_3':(0x64,'f'),
    'fixed_scale':(0x6e,'H'), 'timer_init':(0x74,'i'),
    'config_78':(0x78,'i'), 'config_7c':(0x7c,'I'),
    'speed':(0x80,'f'), 'accel':(0x84,'f'), 'min_speed':(0x88,'f'),
    'max_speed':(0x8c,'f'), 'arc':(0x90,'f'), 'arc2':(0x94,'f'),
    'motion_98':(0x98,'f'), 'motion_9c':(0x9c,'f'),
    'mode_a':(0x14,'I'), 'mode_b':(0x18,'I'), 'linked_resource':(0x48,'I'),
    'c042':(0x42,'H'),
}
BEAM_FIELDS = {
    'super_hit_count':(0x24,'I'), 'super_hit_interval':(0x28,'I'),
    'super_particle_fx':(0x40,'I'), 'super_beam_width':(0x3c,'f'),
    'super_spawn_bone':(0x68,'I'), 'super_lifetime':(0x84,'I'),
    'super_speed':(0x90,'f'), 'super_accel':(0x94,'f'),
    'super_radius':(0xe4,'f'), 'super_air_kb_y':(0x38,'f'),
    'super_hit_source':(0x60,'I'), 'super_speed_2':(0x9c,'f'),
    'super_accel_b':(0xb0,'f'), 'super_accel_c':(0xd4,'f'),
    'super_beam_visual':(0xe8,'I'), 'super_final_damage':(0x110,'I'),
    'super_final_lifetime':(0x114,'I'), 'super_final_particle_fx':(0x134,'I'),
    'super_final_spawn_bone':(0x154,'I'),
}
# New candidate fields stay read-only until their consumers are established.
TEMPLATE_WRITABLE = frozenset(('radius','kb_x','kb_y','speed','accel','min_speed','max_speed','arc','arc2','spawn_offset_1','spawn_offset_2','spawn_offset_3'))
BEAM_WRITABLE = frozenset(('super_hit_count','super_hit_interval','super_particle_fx','super_beam_width','super_spawn_bone','super_lifetime','super_speed','super_accel','super_radius'))

# Known Ryu action labels from old input monitor/projectile map, tied to
# references rather than damage. Air aliases are kept as IDs, not guessed names.
RYU_NAMES = {0x130:'Hadouken L',0x131:'Hadouken M',0x132:'Hadouken H',
             0x1aa:'Assist',0x160:'Shinkuu Hadouken'}

def word(data,p): return struct.unpack_from('>I',data,p)[0]

def resource_extent(header):
    if (len(header)<TABLE_OFFSET or header[:12]!=bytes.fromhex('000000110000004000000040')
            or header[0x10:0x14]!=b'\x01\x32\x00\x00'
            or header[0xa8:0xb0]!=b'chr_tbl\n'):
        raise ValueError('Unrecognized SEQ resource header; native scan unavailable')
    end=word(header,0x14)
    if end%4 or not 0x3600<end<=MAX_RESOURCE:
        raise ValueError('Invalid SEQ entry bound')
    return end

def read_resource(read,table):
    base=int(table)-TABLE_OFFSET
    if not 0x90000000<=base<0x94000000-TABLE_OFFSET:
        raise ValueError('SEQ resource is outside MEM2')
    head=read(base,TABLE_OFFSET)
    end=resource_extent(head or b'')
    if base+end>0x94000000:raise ValueError('SEQ span outside MEM2')
    data=read(base,end)
    if not data or len(data)!=end or data[:TABLE_OFFSET]!=head:
        raise ValueError('SEQ resource changed or read was incomplete')
    return base,data

def roots_for(data,end):
    stop=data.find(b'chr_act\n',TABLE_OFFSET,0x2000)
    if stop<0 or stop%4 or word(data,stop-4)!=0xffffffff:
        raise ValueError('Invalid action table terminator')
    roots={}
    for i in range(TABLE_OFFSET,stop-4,4):
        x=word(data,i)
        if x%4==0 and 0x3600<=x<end:
            roots.setdefault(x,[]).append((i-TABLE_OFFSET)//4)
    if len(roots)<2:raise ValueError('No usable action roots')
    return roots

def fields_from(data,anchor,fields):
    result={}
    for key,(off,typ) in fields.items():
        v=struct.unpack_from('>'+typ,data,anchor+off)[0]
        if typ!='f' or math.isfinite(v):result[key]=v
    return result

def valid_motion(f):
    keys=('speed','accel','min_speed','max_speed','arc','arc2')
    return (all(k in f and math.isfinite(f[k]) and abs(f[k])<=100000 for k in keys)
            and 0<=f['min_speed']<=f['max_speed'] and f['accel']>=0)

def _volnutt_variant(data, x, end):
    """Exact 0xB0 card families observed in the Volnutt SEQ resource.

    Paired script references are required by the caller. The two 0x23
    super cards use the same family-0 motion layout, with separately bounded
    0xB0 definitions. No stock damage/speed matching.
    """
    if x+0xb0>end:
        return None
    h=struct.unpack_from('>4I',data,x)
    a=x+0x10
    variant=(word(data,a+4),word(data,a+8),word(data,a+0xc),word(data,a+0x6c))
    charge_headers={(0x10001,0,0xa,0x42),(0x10001,0,0xc,0x40042),
                    (0x10001,0,0xa,0x40102),(0x10001,0x10000,0x20c,0x40122)}
    air_headers={(h0|0x01000000,h1,h2,h3) for h0,h1,h2,h3 in charge_headers}
    charge=(h in charge_headers and variant==(12,1,0x650,0x600) or
            h in air_headers and variant==(12,1,0x2a0,0x200))
    gun=(h==(0x10001,0,9,0x40042) and variant in {(4,1,0x400,0x400),(4,1,0x640,0x600)} or
         h==(0x01010001,0,9,0x40042) and variant==(4,1,0x2a0,0x200))
    super_card=(h in {(0x0c010001,0x04000000,0x10c,0x23),(0x0c010001,0x04000000,0x20c,0x23)}
                and variant==(12,1,0x400,0x420) and word(data,x+0x80)==0x400)
    if not (charge or gun or super_card):return None
    if (word(data,a)>65535 or word(data,a+0x50)>>16!=4 or
            word(data,a+0x40)!=10):return None
    f=fields_from(data,a,TEMPLATE_FIELDS)
    if not valid_motion(f):return None
    f.update(fmt='volnutt_super_template' if super_card else 'template2',
             dmg=word(data,a),anchor=a,damage_offset=a+2,
             atlas_volnutt_group='super' if super_card else 'gun' if gun else 'charge')
    return f


def classify(data,x,end,key=None):
    # Structural signature plus finite, ordered motion values. Editable motion
    # need not equal its stock values.
    if x+0xb0>end:return None
    a=x+0x10
    if (word(data,a+4)==12 and word(data,a+8) in (0,1,0xffffffff)
        and word(data,a)<=65535 and word(data,a+0x50)>>16 in (3,4)
        and word(data,a+0x40)&65535==10 and word(data,a+0x6c)&65535==1024):
        f=fields_from(data,a,TEMPLATE_FIELDS)
        if valid_motion(f):
            f.update(fmt='template' if word(data,a+8)==0xffffffff else 'template2',dmg=word(data,a),anchor=a,damage_offset=a+2)
            return f
    if (x+0x158<=end and data[x+8:x+16]==bytes.fromhex('0000000c00000023')
            and word(data,x+0x10)<=30000 and word(data,x+0x24)<=0x10000
            and (word(data,x+0x84)<=0x10000 or word(data,x+0x84) in (0xffffffff,0xfffffffe))):
        f=fields_from(data,x,BEAM_FIELDS)
        f.update(fmt='super_beam_card',dmg=word(data,x+0x10),anchor=x,damage_offset=x+0x10)
        return f
    return _volnutt_variant(data,x,end) if str(key).upper()=="VOLNUTT" else None

def reference_sites(data):
    """Enumerate bounded, paired static references, including unknown formats."""
    end=resource_extent(data)
    if len(data)<end:raise ValueError('Truncated SEQ resource')
    roots=roots_for(data,end); rr=sorted(roots)
    refs={};p=rr[0]
    while True:
        p=data.find(OP,p,rr[-1])
        if p<0:break
        site=p;p+=1
        if site%4:continue
        j=bisect_right(rr,site)-1
        if j<0 or j+1>=len(rr) or site+24>rr[j+1]:continue
        x,y=struct.unpack_from('>II',data,site+16)
        if x%4 or not rr[-1]<x<=end-0xb0 or y!=x+0x68:continue
        sites,acts=refs.setdefault(x,([],set()))
        sites.append(site);acts.update(roots[rr[j]])
    return end,refs



def inventory_sites(data):
    """All aligned 3F002022 candidates contained by an action root.

    Nonstandard operands and sentinel sites remain separate evidence; no
    execution or format semantics are inferred from a pointer alone.
    """
    end=resource_extent(data)
    if len(data)<end:raise ValueError('Truncated SEQ resource')
    roots=roots_for(data,end);rr=sorted(roots);p=rr[0];pairs={};other=[]
    while True:
        p=data.find(OP,p,rr[-1])
        if p<0:break
        site=p;p+=1
        if site%4:continue
        j=bisect_right(rr,site)-1
        if j<0 or j+1>=len(rr) or site+24>rr[j+1]:continue
        x,y=struct.unpack_from('>II',data,site+16)
        actions=sorted(roots[rr[j]])
        evidence={'site':site,'actions':actions,'primary':x,'secondary':y}
        if x%4==0 and y%4==0 and rr[-1]<x<=end-4 and rr[-1]<y<=end-4:
            pairs.setdefault(x,[]).append(evidence)
        else:
            evidence['reason']='sentinel operands' if x==y==0xffffffff else 'unresolved operands'
            other.append(evidence)
    return end,pairs,other



def inventory_signature(end, rows, other):
    """Fingerprint reference layout only, ignoring mutable property words."""
    sites=sorted([r for h in rows for r in h['atlas_pointer_pairs']]+list(other),key=lambda r:r['site'])
    payload=[end,[[r['site'],r['primary'],r['secondary'],r['actions']] for r in sites]]
    return hashlib.sha256(json.dumps(payload,separators=(',',':')).encode('ascii')).hexdigest()


def catalog_profile(end,rows,other):
    from .projectile_catalog import REFERENCE_LAYOUTS
    return REFERENCE_LAYOUTS.get(inventory_signature(end,rows,other))

def resolve_inventory(data,base,key,names=None):
    """Complete candidate inventory for this command pattern, not all projectiles.

    Existing mapped records retain their write access only when the extended
    inventory confirms the same boundaries and all references use +0x68.
    Unmapped cards have no decoded numeric properties and no write addresses.
    """
    end,pairs,other=inventory_sites(data)
    old,_=resolve(data,base,key,names);mapped={h['atlas_definition_offset']:h for h in old}
    names=names or {};rows=[];starts=sorted(pairs)
    for i,x in enumerate(starts):
        limit=starts[i+1] if i+1<len(starts) else end
        sites=pairs[x];secondaries=sorted({r['secondary'] for r in sites})
        actions=sorted({a for r in sites for a in r['actions']});h=mapped.get(x)
        if h is not None and secondaries==[x+0x68] and h['atlas_definition_limit']==limit:
            h=dict(h)
        else:
            labels=list(dict.fromkeys(str(names[a]) for a in actions if names.get(a)))
            label=labels[0] if labels else f'Action 0x{actions[0]:04X}'
            h=dict(fmt='unmapped_reference',addr=base+x,key=key,move=f'{label} · SEQ+{x:X} (unmapped)',
                   atlas_native=True,atlas_read_only=True,dmg_write_addr=None,
                   cluster='Unmapped script reference',atlas_seq_base=base,
                   atlas_definition_offset=x,atlas_definition_limit=limit,atlas_header=data[x:min(x+16,limit)].hex(),
                   atlas_action_ids=actions,atlas_action_labels=labels,
                   atlas_reference_sites=[r['site'] for r in sites],atlas_resource_end=end)
        h['atlas_secondary_offsets']=secondaries
        h['atlas_pointer_pairs']=sites
        rows.append(h)
    return rows,other


def scan_inventory_words(data,base,key):
    """Raw previews for every bounded primary and secondary reference."""
    end,pairs,other=inventory_sites(data);rows,_=resolve_inventory(data,base,key)
    boundaries=sorted(set(pairs)|{r['secondary'] for sites in pairs.values() for r in sites}|{end})
    def preview(start,max_bytes=0x180):
        stop=min(boundaries[bisect_right(boundaries,start)],start+max_bytes)
        words=[]
        for p in range(start,stop-3,4):
            u=word(data,p);v=struct.unpack_from('>f',data,p)[0]
            words.append({'offset':p-start,'hex':f'{u:08X}','u32':u,'s32':struct.unpack_from('>i',data,p)[0],'f32':v if math.isfinite(v) else None})
        return words
    records=[]
    for h in rows:
        x=h['atlas_definition_offset']
        records.append({'definition_offset':x,'address':base+x,'format':h['fmt'],
                        'read_only':bool(h.get('atlas_read_only')),'actions':h['atlas_action_ids'],
                        'reference_sites':h['atlas_reference_sites'],'pointer_pairs':h['atlas_pointer_pairs'],
                        'words':preview(x),'secondary_blocks':[{'offset':y,'words':preview(y)} for y in h['atlas_secondary_offsets']]})
    return {'schema':'atlas-projectile-inventory-v2','character':key,'seq_base':base,'resource_size':end,
            'definitions':records,'unresolved_sites':other,
            'stock_reference_layout':catalog_profile(end,rows,other)}

def scan_words(data,base,key):
    """One-shot read-only research export, bounded to a preview of each card.

    The next known reference is an upper bound, not proof of record length.
    Raw words are alternate interpretations, never writable field mappings.
    """
    end,refs=reference_sites(data)
    starts=sorted(refs);records=[]
    for i,x in enumerate(starts):
        limit=starts[i+1] if i+1<len(starts) else end
        mapped=classify(data,x,limit,key)
        stop=min(limit,x+(0x158 if mapped and mapped['fmt']=='super_beam_card' else 0xb0 if mapped else 0x180))
        words=[]
        for off in range(x,stop-3,4):
            u=word(data,off);flt=struct.unpack_from('>f',data,off)[0]
            words.append({'offset':off-x,'hex':f'{u:08X}','u32':u,'s32':struct.unpack_from('>i',data,off)[0], 'f32':flt if math.isfinite(flt) else None})
        sites,actions=refs[x]
        records.append({'definition_offset':x,'address':base+x,'upper_bound':limit,'preview_bytes':stop-x,'format':mapped['fmt'] if mapped else 'unmapped','actions':sorted(actions),'reference_sites':sites,'words':words})
    return {'schema':'atlas-projectile-word-scan-v1','character':key,'seq_base':base,'resource_size':end,'definitions':records}


def resolve(data,base,key,names=None):
    """Return one row per physical recognized card, plus unmapped reference count."""
    end,refs=reference_sites(data)
    found={};unknown=set()
    starts=sorted(refs)
    for i,x in enumerate(starts):
        limit=starts[i+1] if i+1<len(starts) else end
        record=classify(data,x,limit,key)
        if record is None:
            unknown.add(x);continue
        sites,acts=refs[x]
        if record['fmt']=='volnutt_super_template':
            # Only direct family-0 commands with the exact paired layout.
            if any(word(data,site+4)!=0 or word(data,site+8)!=0 for site in sites):
                unknown.add(x);continue
            record['atlas_super_site_guards']=[data[site:site+24].hex() for site in sites]
        found[x]=dict(record,sites=sites,actions=acts,atlas_definition_limit=limit)
    names=names or {};hits=[]
    # Physical card order and shared root set distinguish charge definitions.
    # The 1024 group is the four 5C levels confirmed by the operator. Other
    # configurations stay explicitly labeled as variants, not guessed weapons.
    volnutt_names={}
    if str(key).upper()=='VOLNUTT':
        groups={}
        for x,f in sorted(found.items()):
            acts=f['actions'];scale=f.get('fixed_scale')
            group=f.get('atlas_volnutt_group')
            if group=='super' and acts=={0x160,0x161,0x162}:
                groups.setdefault(('super',scale,tuple(sorted(acts))),[]).append(x)
            elif group=='gun' and acts & {0x10e,0x10f,0x110,0x111}:
                volnutt_names[x]=f'6B family / Machine Gun Arm · cfg {scale}'
            elif (group=='charge' or 0x102 in acts) and scale in (512,1024,1536):
                groups.setdefault(('charge',scale,tuple(sorted(acts))),[]).append(x)
        for (group,scale,_),cards in groups.items():
            if group=='charge' and len(cards)==4:
                for level,x in enumerate(cards,1):
                    volnutt_names[x]=f'5C L{level}' if scale==1024 else f'Charge L{level} · cfg {scale}'
            elif group=='super' and len(cards)==2:
                for number,x in enumerate(cards,1):
                    volnutt_names[x]=f'Machine Gun Sweep · card {number}'
    for x,f in sorted(found.items()):
        acts=sorted(f.pop('actions'));sites=f.pop('sites');anchor=f.pop('anchor');damage=f.pop('damage_offset')
        labels=[]
        for a in acts:
            n=RYU_NAMES.get(a) if key=='RYU' else None
            if not n:n=names.get(a)
            if n and n not in labels:labels.append(str(n))
        # Names and aliases are only presentation; never use them for writes.
        label=volnutt_names.get(x) or (labels[0] if labels else f'Action 0x{acts[0]:04X}')
        f.update(addr=base+anchor,dmg_write_addr=None if f.get("atlas_read_only") else base+damage,key=key,move=label,
                 cluster='Native script reference',atlas_native=True,atlas_seq_base=base,
                 atlas_definition_offset=x,atlas_header=data[x:x+16].hex(),
                 atlas_action_ids=acts,atlas_reference_sites=sites,
                 atlas_action_labels=labels,atlas_resource_end=end)
        hits.append(f)
    return hits,len(unknown)


def expected_field_address(hit,key):
    """Only fields decoded for this exact format, never a damage-peer group."""
    if hit.get('atlas_catalog_edit'):
        from .projectile_editable import address
        return address(hit,key)
    if hit.get('atlas_read_only') or hit.get('fmt') not in ('template','template2','volnutt_super_template','super_beam_card'):return None
    if hit['fmt']=='volnutt_super_template' and (str(hit.get('key')).upper()!='VOLNUTT' or not hit.get('atlas_super_site_guards')):return None
    if key=='dmg':
        expected=hit['atlas_seq_base']+hit['atlas_definition_offset']+(0x10 if hit['fmt']=='super_beam_card' else 0x12)
        return expected if hit['dmg_write_addr']==expected else None
    layout=BEAM_FIELDS if hit['fmt']=='super_beam_card' else TEMPLATE_FIELDS
    allowed=BEAM_WRITABLE if hit['fmt']=='super_beam_card' else TEMPLATE_WRITABLE
    if key not in allowed or key not in layout or key not in hit:return None
    off,typ=layout[key]; addr=hit['addr']+off
    limit=hit['atlas_seq_base']+hit.get('atlas_definition_limit',hit['atlas_definition_offset']+(0x158 if hit['fmt']=='super_beam_card' else 0xb0))
    limit=min(limit,hit['atlas_seq_base']+hit['atlas_definition_offset']+(0x158 if hit['fmt']=='super_beam_card' else 0xb0))
    return addr if addr+struct.calcsize('>'+typ)<=limit else None


def validate_edit(hit,key,value):
    if hit.get('atlas_catalog_edit'):
        from .projectile_editable import payload
        payload(hit,key,value);return
    if key=='dmg':
        limit=0xffffffff if hit['fmt']=='super_beam_card' else 0xffff
        if expected_field_address(hit,key) is None or not 0<=value<=limit:raise ValueError('Damage outside native field bounds')
        return
    if expected_field_address(hit,key) is None:raise ValueError('Unverified or out-of-bounds native field')
    if hit['fmt']!='super_beam_card' and key in ('speed','accel','min_speed','max_speed','arc','arc2'):
        updated=dict(hit,**{key:float(value)})
        if not valid_motion(updated):raise ValueError('Motion must be finite; multiplier nonnegative and 0 <= minimum <= maximum')
    if isinstance(value,float) and not math.isfinite(value):raise ValueError('Expected finite value')


def match_live_definition(blob,owner,hits):
    """Retired A7.6 heuristic. +A1C is resource context, not a definition.

    A20 is family-specific. Until spawn identity is independently bound,
    these two words must not resolve a live actor to an editable card.
    """
    return None


def verify_live(read,table,hit):
    if hit.get('atlas_catalog_edit'):
        from .projectile_editable import verify
        return verify(read,table,hit)
    base,data=read_resource(read,table)
    x=hit['atlas_definition_offset']
    if (base!=hit['atlas_seq_base'] or len(data)!=hit['atlas_resource_end']
            or data[x:x+16].hex()!=hit['atlas_header']):
        raise ValueError('Projectile resource/header changed; reopen Frame Data')
    if hit['fmt']=='volnutt_super_template' and [data[s:s+24].hex() for s in hit['atlas_reference_sites']]!=hit.get('atlas_super_site_guards'):
        raise ValueError('Super creation command changed; reopen Frame Data')
    roots=roots_for(data,len(data));rr=sorted(roots);actions=set()
    for site in hit['atlas_reference_sites']:
        j=bisect_right(rr,site)-1
        if j<0 or j+1>=len(rr) or site+24>rr[j+1] or data[site:site+4]!=OP or struct.unpack_from('>II',data,site+16)!=(x,x+0x68):
            raise ValueError('Projectile reference changed; reopen Frame Data')
        actions.update(roots[rr[j]])
    if sorted(actions)!=hit['atlas_action_ids']:
        raise ValueError('Projectile action association changed; reopen Frame Data')
    fresh=[h for h in resolve_inventory(data,base,hit['key'])[0] if h['atlas_definition_offset']==x]
    if len(fresh)!=1 or fresh[0]['fmt']!=hit['fmt'] or bool(fresh[0].get('atlas_read_only'))!=bool(hit.get('atlas_read_only')) or fresh[0]['atlas_reference_sites']!=hit['atlas_reference_sites'] or fresh[0]['atlas_definition_limit']!=hit.get('atlas_definition_limit'):
        raise ValueError('Projectile format or boundaries changed; reopen Frame Data')
    return fresh[0]
