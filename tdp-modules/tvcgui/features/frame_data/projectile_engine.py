"""V2–V6 engine evidence and catalog-backed live property editing.

One row per resource/primary/motion combination. Prepared/child references
are static associations; located effect resources may be shared.
"""
from __future__ import annotations
import math
import struct
from . import native_projectiles as NP, projectile_editable as EDIT
from .projectile_engine_catalog import CATALOG
from .projectile_override_catalog import PTX_NAMES


def _u(data, p): return struct.unpack_from('>I', data, p)[0]
def _i(data, p): return struct.unpack_from('>i', data, p)[0]
def _f(data, p): return struct.unpack_from('>f', data, p)[0]
def _hex(p): return f'0x{p:X}'
def _span(data,p,n): return isinstance(p,int) and p>=0 and n>=0 and p+n<=len(data)

def _guards(data, guards):
    return all(_span(data,p,len(bytes.fromhex(raw))) and data[p:p+len(bytes.fromhex(raw))].hex()==raw for p,raw in guards)

def _motion_summary(r, data):
    result=[]; timers=[]; speeds=[]
    for m in r['motions']:
        p=m['offset']; n=len(m['words'])*4; family=m['family']
        if data is not None and not _span(data,p,n): continue
        timer=_i(data,p+0x1c) if data is not None else m['timer']
        timers.append(f'{_hex(p)}: {timer}')
        text=f'{_hex(p)} / family {family}'
        if family==0:
            vals=[_f(data,p+i) for i in (0x28,0x2c,0x30,0x34,0x38,0x3c)] if data is not None else m['motion0']
            if all(x is not None and math.isfinite(x) for x in vals):
                speeds.append(vals[0]);text+=': '+', '.join(f'{name} {v:g}' for name,v in zip(('speed','mult','min','max','secondary v','secondary a'),vals))
        else:text+=' (family-specific raw layout)'
        result.append(text)
    return '; '.join(result), '; '.join(timers), speeds

def _geometry_summary(r,data,shared):
    g=r['geometry']; out=[]
    if data is not None and (not _span(data,r['primary']+0x60,4) or _u(data,r['primary']+0x60)!=g):
        return 'Geometry reference changed; rescan required'
    for route in r['geometry_routes']:
        if route['status']!='terminated':
            out.append(f"family {route['family']}: unresolved layout");continue
        entries=[]
        # The decoder's structural route is established; alternate routes are
        # not promoted to runtime shapes. Read live raw dimensions only when
        # the same record tags and terminator remain in place.
        if data is not None:
            term=route['terminator']
            if term is None or not _span(data,term,4) or _u(data,term)!=0x800:
                out.append('Geometry terminator changed');continue
        for e in route['entries']:
            p=e['offset'];stride=route['stride']
            if e.get('skip'):
                if data is not None and (not _span(data,p,4) or _u(data,p)!=0x400):entries=[];break
                continue
            if data is not None:
                if not _span(data,p,stride) or _u(data,p)!=e['tag']:
                    entries=[];break
                vals=[_f(data,p+i) for i in range(4,stride,4)]
                if not all(math.isfinite(v) for v in vals) or vals[-1]<0:entries=[];break
                a=vals[:3]; b=vals[3:6] if stride==32 else a if route['shape']=='short_line' else None;radius=vals[-1]
            else:a,b,radius=e['center_or_a'],e['endpoint_b'],e['radius_raw']
            entries.append(f"A({', '.join(f'{v:g}' for v in a)})"+(f" B({', '.join(f'{v:g}' for v in b)})" if b else '')+f' r={radius:g}')
        out.append(f"family {route['family']} {route['shape']}: "+('; '.join(entries) if entries else 'no verified entries'))
    return f'{_hex(g)} · {shared} definitions · '+('; '.join(out) or 'unresolved')

def _base_fields(r,data,shared):
    p=r['primary']; w=r['words'] if data is None else [_u(data,p+i) for i in range(0,0x68,4)]
    flags=w[2]; h=12 if flags&1 else 17 if flags&2 else 21 if flags&4 else 17
    b=9 if flags&1 else 12 if flags&2 else 15 if flags&4 else 12
    interval=struct.unpack('>i',struct.pack('>I',w[10]))[0]
    limit=struct.unpack('>i',struct.pack('>I',w[9]))[0]
    motion,timers,speeds=_motion_summary(r,data)
    return dict(engine_resource='Live fighter SEQ' if data is not None else 'Stock effect SEQ (not live)',
        engine_route='/'.join(r['routes']),engine_contact_limit=limit,engine_interval=interval,
        hitstop_operand=struct.unpack('>i',struct.pack('>I',w[6]))[0],
        engine_default_hitstun=h,engine_default_blockstun=b,
        engine_clash_class=f'0x{(w[3]&0x1c0) or 0x100:X}',engine_reflection_veto='Set' if w[3]&1 else 'Clear',
        engine_reflection_request='Set' if w[2]&0x8000 else 'Clear',engine_priority='100 (default; overrides possible)',
        engine_flags=f'0x{w[2]:08X} / 0x{w[3]:08X}',engine_geometry=_geometry_summary(r,data,shared),
        engine_motion=motion,engine_timer=timers,engine_overrides='; '.join(f"{_hex(o['site'])}: {o['decoded']['kind']}" for o in r['overrides']) if r['overrides'] else 'None cataloged',
        engine_definition=f'{r["resource"]}+{_hex(p)}',engine_damage=w[4]),speeds

def _name(r,names):
    labels=list(dict.fromkeys(str(names[a]) for a in r['actions'] if names.get(a)))
    if labels:return labels[0]
    if r['actions']:return 'Action '+_hex(r['actions'][0])
    return 'Effect projectile'

def _new_row(r,base,key,names,data,shared):
    p=r['primary']; live=data is not None; fields,speeds=_base_fields(r,data,shared)
    h=dict(fmt='engine_reference',addr=base+p if live else 0,key=key,
           move=f'{_name(r,names)} · {r["resource"]}+{_hex(p)}',cluster='Engine catalog reference',
           atlas_native=True,atlas_read_only=True,dmg_write_addr=None,dmg=fields['engine_damage'],
           atlas_seq_base=base if live else 0,atlas_definition_offset=p,atlas_definition_limit=p+0x68,
           atlas_header=data[p:p+16].hex() if live else r['header'],atlas_action_ids=r['actions'],
           atlas_reference_sites=r['sites'],atlas_secondary_offsets=sorted({m['offset'] for m in r['motions']}),
           atlas_resource_end=len(data) if live else 0,**fields)
    if len(speeds)==1 and len(r['motions'])==1:h['speed']=speeds[0]
    return h

def resolve_engine(data,base,key,names=None,*,effect=None,read=None):
    """Bind the stock reference layout and all bounded property operands.

    Effect discovery is optional and only requested by the explicit scan.
    A changed or missing resource never grants new addresses.
    """
    names=names or {};hits,other=NP.resolve_inventory(data,base,key,names)
    profile=NP.catalog_profile(NP.resource_extent(data),hits,other)
    if not profile:return hits,other,None
    catalog=CATALOG.get(profile['asset']);
    if not catalog:return hits,other,profile
    direct={h['atlas_definition_offset']:h for h in hits}; covered=set(); skipped=0
    asset=profile['asset']
    if effect is None and read is not None:effect=EDIT.find_effect(read,asset)
    if effect is not None and not EDIT.effect_matches(effect[1],asset):effect=None
    result=[]; consumed=set()
    definitions=catalog['definitions']
    boundaries={resource:sorted({p for r in definitions if r['resource']==resource for p in [r['primary'],r['geometry']]+[m['offset'] for m in r['motions']]} | ({r['primary'] for r in catalog['finishers']} if resource=='fighter' else set())) for resource in ('fighter','effect')}
    for r in definitions:
        p=r['primary'];fighter=r['resource']=='fighter'
        d=data if fighter else effect[1] if effect else None
        rb=base if fighter else effect[0] if effect else 0
        if fighter and (not _span(data,p,0x68) or data[p:p+8].hex()!=r['header'][:16] or not _guards(data,r['guards'])):
            skipped+=1;continue
        shared=sum(x['resource']==r['resource'] and x['geometry']==r['geometry'] for x in definitions)
        if fighter and p in direct:
            h=dict(direct[p]);consumed.add(p);fields,_=_base_fields(r,d,shared);h.update(fields)
            h['engine_all_actions']=', '.join(_hex(a) for a in r['actions'])
            h['engine_all_sites']=', '.join(_hex(s) for s in r['sites'])
            h['dmg']=fields['engine_damage']
        else:h=_new_row(r,rb,key,names,d,shared)
        if asset=='ptx' and not fighter:
            labels=list(dict.fromkeys(PTX_NAMES.get((p,m['offset'])) for m in r['motions'] if (p,m['offset']) in PTX_NAMES))
            if labels:h['move']=' / '.join(labels)+f' · effect+{_hex(p)}'
        if not fighter:
            h['engine_resource']='Live effect SEQ (shared resource)' if d is not None else 'Stock effect SEQ (not loaded)'
        if d is None:
            result.append(h)
        else:
            for m in r['motions'] or [None]:
                v=EDIT.attach(dict(h),r,d,rb,asset,m,boundaries=boundaries[r['resource']])
                if asset=='ptx' and not fighter and m and (p,m['offset']) in PTX_NAMES:v['move']=PTX_NAMES[p,m['offset']]+f' · effect+{_hex(p)}'
                if len(r['motions'])>1:v['move']+=f" · motion {_hex(m['offset'])} / family {m['family']} (shared base)"
                result.append(v)
        if fighter:covered.update(r['sites'])
    hits=[h for h in hits if h['atlas_definition_offset'] not in consumed]+result
    for r in catalog['finishers']:
        p=r['primary']
        if not _span(data,p,0x4c) or not _guards(data,r['guards']):skipped+=1;continue
        h=dict(fmt='finishing_descriptor',addr=base+p,key=key,move=f'{_name(r,names)} · finishing hit {_hex(p)}',
             cluster='Action-linked finishing descriptor',atlas_native=True,atlas_read_only=True,dmg_write_addr=None,
             dmg=_u(data,p+8),atlas_seq_base=base,atlas_definition_offset=p,atlas_definition_limit=p+0x4c,
             atlas_header=data[p:p+12].hex(),atlas_action_ids=r['actions'],atlas_reference_sites=r['sites'],
             atlas_secondary_offsets=[],atlas_resource_end=len(data),engine_resource='Live fighter descriptor',
             engine_route='Finishing hit',engine_definition=f'fighter+{_hex(p)}',
             engine_flags=f'0x{_u(data,p):08X} / 0x{_u(data,p+4):08X}')
        hits.append(EDIT.attach(h,r,data,base,asset,finish=True,boundaries=boundaries['fighter']))
    # Unresolved Doronjo effect init is deliberately not a validated definition.
    profile=dict(profile,editable=sum(NP.expected_field_address(h,'dmg') is not None for h in hits),engine_skipped=skipped,engine_effect=sum(h.get('engine_resource','').startswith('Stock effect') for h in hits),
                 engine_finishers=sum(h.get('fmt')=='finishing_descriptor' for h in hits),engine_candidates=len(catalog['candidate']))
    return hits,[r for r in other if r['site'] not in covered],profile
