"""Offline exporter. Run from source root with PYTHONPATH=tvcgui.
No raw game assets or research database are included in the output.
"""
import argparse, csv, hashlib, json, struct, zipfile, zlib, base64
from pathlib import Path
from collections import defaultdict
from atlas_scripts import entries
DOL = '8a24ef8a04786d650100b6ce811e040012a47715'

def build(dol, fpack, direct, markers, partner, fields):
    if hashlib.sha1(Path(dol).read_bytes()).hexdigest() != DOL: raise ValueError('DOL mismatch')
    def rows(p):
        with open(p, encoding='utf-8-sig', newline='') as f: return list(csv.DictReader(f))
    ds, ms, ps, fs = map(rows, (direct, markers, partner, fields))
    hashes = {}; assets = defaultdict(lambda: {'direct': [], 'markers': [], 'partner': []})
    for r in ds:
        a=r['asset']; h=r['sha256']
        if a in hashes and hashes[a]!=h: raise ValueError('Mixed asset hashes')
        hashes[a]=h
    with zipfile.ZipFile(fpack) as z:
        for a,h in sorted(hashes.items()):
            data=dict(entries(z.read('fpack/'+a.replace('.seq','.fpk'))))[a]
            if hashlib.sha256(data).hexdigest()!=h: raise ValueError('Asset mismatch '+a)
            def word(p): return struct.unpack_from('>I',data,p)[0]
            def signed(p): return struct.unpack_from('>i',data,p)[0]
            for r in ds:
                if r['asset']!=a: continue
                p,op=int(r['pc']),int(r['opcode'])
                if word(p)>>16!=op: raise ValueError(f'Direct opcode mismatch {a} {p:x}')
                args=json.loads(r['args']); start=int(r['start_value']) if r['start_value'] else None; end=int(r['end_value']) if r['end_value'] else None
                duration=float(r['initial_duration']) if r['initial_duration'] else None
                if duration is not None and duration!=end-start+2: raise ValueError('Duration mismatch')
                assets[a]['direct'].append([p,op,args,start,end,duration])
            for r in ms:
                if r['asset']!=a:continue
                act,p,t,q,v=(int(r[k]) for k in ('action','marker_pc','threshold','assignment_pc','value'))
                if word(p)>>16!=0x3303 or signed(p+4)!=t or word(q)!=0x333e0020 or signed(q+4)!=v: raise ValueError(f'Marker mismatch {a} {p:x}')
                assets[a]['markers'].append([act,p,t,q,v,r['scenario']])
            for r in ps:
                if r['asset']!=a:continue
                p,i,t=(int(r[k]) for k in ('pc','action_index','target'))
                if word(p)!=0x333a0020 or word(0xc0+4*i)!=t: raise ValueError('Partner mismatch '+a)
                assets[a]['partner'].append([p,i,t])
            assets[a]['sha256']=h
    if any(r['asset'] not in assets for r in ms+ps):raise ValueError('Missing asset')
    return {'schema':1,'dol_sha1':DOL,'versions':['7.18','7.35'],'source_sha256':{name:hashlib.sha256(Path(p).read_bytes()).hexdigest() for name,p in zip(('direct','markers','partner','fields'),(direct,markers,partner,fields))},'assets':dict(assets),'fields':fs}

def main():
    p=argparse.ArgumentParser();
    for k in ('dol','fpack','direct','markers','partner','fields','output'):p.add_argument(k)
    a=p.parse_args(); doc=build(a.dol,a.fpack,a.direct,a.markers,a.partner,a.fields)
    payload=base64.b85encode(zlib.compress(json.dumps(doc,separators=(',',':'),sort_keys=True).encode(),9)).decode()
    Path(a.output).write_text('# Generated offline; data only.\nPAYLOAD = (\n'+''.join('    '+repr(payload[i:i+100])+'\n' for i in range(0,len(payload),100))+')\n',encoding='utf-8')
    print({k:sum(len(a[k]) for a in doc['assets'].values()) for k in ('direct','markers','partner')})
if __name__=='__main__':main()
