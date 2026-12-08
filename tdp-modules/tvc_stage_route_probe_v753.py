"""TvC V7.53: read-only DME capture with scene-aware snapshots.
Start on Title, then navigate to Main Menu and Versus when prompted.
No memory writes, FPK changes or additional Gecko hooks.
"""
import hashlib, json, struct, sys, time, threading
from pathlib import Path
REF = {'dol_sha1': '8a24ef8a04786d650100b6ce811e040012a47715',
 'hooks': {'2147928480': '3ce0803f',
           '2147928652': '907e0014',
           '2147960232': '83d40018',
           '2147960408': '2c030000',
           '2147961556': '7fc5f378',
           '2148414324': '7fa4012e',
           '2148444948': '8063000c',
           '2148450068': '80850004'},
 'original_payload': '2C00FFF8 40820014 38000000 38600001 3B400011 3BC00011 2C00FFFA 40820010 38000004 3B400015 '
                     '3BC00015 2C000009 40820010 38000004 3B400015 3BC00015 2C030000',
 'refs': {'fpack/menu/001/0000.fpk': {'anchors': {'16': '01320000000003580000000000000000',
                                                  '17528': '4701000000005ba47fffff1300000000',
                                                  '19840': '480000007fffff1e0000000248000000',
                                                  '2072': '013c000000006028480000007fffff0e',
                                                  '2096': '013c0000000044044702000000000850',
                                                  '24648': '480000007fffff130000000048000000',
                                                  '256': '722f7878782f78787878000066706163'},
                                      'header': '0000002000000100000000400000000001320000000003580000000000000000',
                                      'kind': 'chrsel',
                                      'sha256': 'af905f343bb8529cbdca47d527a2538f24cea8cd6c33e751e46027de4ca7c720',
                                      'shape': [32, 256, 64],
                                      'size': 181008},
          'fpack/menu/021/0000.fpk': {'anchors': {'16': '01320000000049e00000000000000000',
                                                  '19344': '0132000000004b98480000007fffff0e',
                                                  '19508': '013c0000000079280100000500010000',
                                                  '256': '302e627274657800461c000000000020',
                                                  '31696': '04017300000000403f00000000000000',
                                                  '31832': '2d053f00000000033f00000000000001',
                                                  '34528': '01450000480000007fffff5f7fffff4b'},
                                      'header': '0000000800000080000000400000000001320000000049e00000000000000000',
                                      'kind': 'mainmenu',
                                      'sha256': 'ad415c350102dfc8545315dbf34597b1220a547ac64bf160473aaf5d75dcbf94',
                                      'shape': [8, 128, 64],
                                      'size': 167168},
          'fpack/menu/021/0000.fpk.original': {'anchors': {'16': '01320000000049e00000000000000000',
                                                           '19344': '0132000000004b98480000007fffff0e',
                                                           '19508': '013c0000000079280100000500010000',
                                                           '256': '302e627274657800461c000000000020',
                                                           '31696': '04017300000000403f00000000000000',
                                                           '31832': '2d053f00000000033f00000000000001',
                                                           '34528': '01450000480000007fffff5f7fffff4b'},
                                               'header': '0000000800000080000000400000000001320000000049e00000000000000000',
                                               'kind': 'mainmenu',
                                               'sha256': 'a1d085928c5f37a5e8b62e8f7ade0cbc475753daa05bca33226cae1e70a431dc',
                                               'shape': [8, 128, 64],
                                               'size': 165104}}}
REGIONS=((0x80000000,0x81800000),(0x90000000,0x94000000))
FIELDS={'current_group':0x80478194,'current_id':0x80478198,'loop_control':0x8047819c,'requested_group':0x803efb58,'requested_id':0x803efb5c,'previous_group':0x803efb64,'previous_id':0x803efb68,'mode':0x803eb7dc,'battle_ptr':0x803efb4c}
def u32(b,o=0):return struct.unpack_from('>I',b,o)[0]
def hex32(n):return f'{n:08X}'
def valid(a,n=4):return any(lo<=a and a+n<=hi for lo,hi in REGIONS)
def branch_target(a,w):
    if w>>26!=18:return None
    d=w&0x03fffffc
    if d&0x02000000:d-=0x04000000
    return (d if w&2 else a+d)&0xffffffff

def inspect_hooks(read):
    out={}
    for k,expected in REF['hooks'].items():
        a=int(k); actual=read(a,4); w=u32(actual)
        row={'expected':expected,'actual':actual.hex(),'unchanged':actual.hex()==expected}
        target=branch_target(a,w)
        if target is not None and valid(target,256):
            row['branch_target']=hex32(target)
            try:
                payload=read(target,256)
                row['target_words']=[hex32(q[0]) for q in struct.iter_unpack('>I',payload)]
                row['original_skip_prefix_matches']=payload.startswith(bytes.fromhex(REF['original_payload']))
                row['original_skip_first_8_match']=payload.startswith(bytes.fromhex(REF['original_payload'])[:32])
            except Exception as e:row['target_error']=str(e)
        out[hex32(a)]=row
    out['startup_byte_803EBA4B']=read(0x803eba4b,1).hex()
    return out

def fields(read):
    # Coalesce into small ranges, not nine independent reads.
    a=read(0x80478194,12); b=read(0x803efb4c,32); c=read(0x803eb7dc,4)
    return dict(current_group=u32(a),current_id=u32(a,4),loop_control=u32(a,8),battle_ptr=u32(b),requested_group=u32(b,12),requested_id=u32(b,16),previous_group=u32(b,24),previous_id=u32(b,28),mode=u32(c))

def findall(buf,needle):
    p=-1
    while True:
        p=buf.find(needle,p+1)
        if p<0:return
        if p%4==0:yield p

def scan(read):
    # Retain memory only in this process. JSON contains only matched evidence.
    chunks=[]; errors=[]; spans=[]
    for lo,hi in REGIONS:
        size=hi-lo
        try:
            # A full region avoids missing signatures at chunk boundaries.
            data=read(lo,size);chunks.append((lo,data));spans.append([hex32(lo),len(data)])
        except Exception as e:
            errors.append({'region':hex32(lo),'error':str(e)})
            # Some DME versions refuse MEM2 or large requests. MEM1 fallback.
            if lo==0x80000000:
                try:
                    data=b''.join(read(p,min(0x100000,hi-p)) for p in range(lo,hi,0x100000));chunks.append((lo,data));spans.append([hex32(lo),len(data)])
                except Exception as sub:errors.append({'region':hex32(lo),'fallback_error':str(sub)})
    def snapshot_read(a,n):
        for lo,b in chunks:
            if lo<=a and a+n<=lo+len(b):return b[a-lo:a-lo+n]
        raise ValueError('outside captured memory')
    results={}
    for path,ref in REF['refs'].items():
        matches=[]; anchor_hits={}; candidates={}
        for lo,b in chunks:
            for k,v in ref['anchors'].items():
                offset=int(k); needle=bytes.fromhex(v)
                hits=list(findall(b,needle)); anchor_hits.setdefault(hex32(offset),0)
                anchor_hits[hex32(offset)]+=len(hits)
                for hit in hits:
                    off=hit-offset
                    if off<0 or off+ref['size']>len(b):continue
                    candidates.setdefault((lo,off),set()).add(offset)
        for (lo,off), matched in sorted(candidates.items(),key=lambda item:(-len(item[1]),item[0])):
            if len(matched)<2:continue
            b=next(data for region,data in chunks if region==lo);base=lo+off
            anchors={hex32(int(k)):{'expected':v,'actual':b[off+int(k):off+int(k)+16].hex()} for k,v in ref['anchors'].items()}
            count=sum(a['expected']==a['actual'] for a in anchors.values())
            rec={'base':hex32(base),'matching_anchors':count,'total_anchors':len(anchors),
                 'actual_header':b[off:off+32].hex(), 'expected_header':ref['header'],
                 'sha256':hashlib.sha256(b[off:off+ref['size']]).hexdigest(),
                 'anchors':anchors,'vm_candidates':[]}
            ptr=struct.pack('>I',base);shape=ref['shape']
            for plo,pb in chunks:
                for pp in findall(pb,ptr):
                    root=plo+pp-0x5c
                    try:
                        rb=snapshot_read(root,0x60)
                        if [u32(rb,0x40),u32(rb,0x44),u32(rb,0x48)]!=[shape[0]+1,shape[1],shape[2]]:continue
                        records=[]
                        for i in range(min(shape[0]+1,40)):
                            rr=snapshot_read(root+0x60*i,0x60);cursor=u32(rr,0x58)
                            if i and base<=cursor<base+ref['size']:
                                records.append({'index':i,'cursor':hex32(cursor),'script_offset':hex32(cursor-base)})
                        rec['vm_candidates'].append({'root':hex32(root),'records_with_in_range_cursor':records})
                    except (ValueError,struct.error):continue
            matches.append(rec)
            if len(matches)>=24:break
        results[path]={'anchor_hits':anchor_hits,'candidates':matches}
    return {'spans':spans,'errors':errors,'matches':results}

def main():
    try:import dolphin_memory_engine as dme
    except ImportError:sys.exit('Missing dolphin_memory_engine. Run: python -m pip install dolphin-memory-engine')
    dme.hook()
    if hasattr(dme,'is_hooked') and not dme.is_hooked():sys.exit('DME could not attach. Open Dolphin with TvC running first.')
    def read(a,n):
        b=bytes(dme.read_bytes(a,n))
        if len(b)!=n:raise IOError(f'Short read at {a:08X}: {len(b)} of {n}')
        return b
    print('Attached. Read-only. Use ONLY your original Skip to Title Gecko.',flush=True)
    print('Start at TITLE. Press Start in Dolphin to enter MAIN MENU. Do not select Versus until prompted.',flush=True)
    report={'reference_dol_sha1':REF['dol_sha1'],'hook_words':inspect_hooks(read),'samples':[],'snapshots':[],'errors':[]}
    start=time.monotonic();out=Path.cwd()/'tvc_stage_route_capture_v753.json';last=None
    def save():out.write_text(json.dumps(report,indent=2),encoding='utf-8')
    def sample():
        nonlocal last
        st=fields(read)
        if st!=last:
            report['samples'].append({'t':round(time.monotonic()-start,4),**st});last=st
            print('Scene:',st['current_group'],st['current_id'],'request:',st['requested_group'],st['requested_id'],'mode:',st['mode'],flush=True)
        return st
    def wait_scene(group,scene,mode=None):
        since=None
        while True:
            st=sample()
            ready=(st['current_group']==group and st['current_id']==scene and st['requested_group']==0xffffffff and st['loop_control']==0 and (mode is None or st['mode']==mode))
            if ready:
                if since is None:since=time.monotonic()
                if time.monotonic()-since>=0.7:return
            else:since=None
            time.sleep(.015)
    def snap(label,group,scene,mode=None):
        for attempt in range(3):
            wait_scene(group,scene,mode)
            before=sample();data=scan(read);after=sample()
            stable=all(before[k]==after[k] for k in ('current_group','current_id','mode','requested_group','loop_control'))
            report['snapshots'].append({'label':label,'attempt':attempt+1,'before':before,'after':after,'stable':stable,**data});save()
            for path,m in data['matches'].items():
                print(path,[(x['base'],x['matching_anchors'],len(x['vm_candidates'])) for x in m['candidates']],flush=True)
            if stable:return
        raise RuntimeError('Scene changed during all snapshot attempts')
    try:
        snap('main_menu',3,21)
        print('MAIN MENU captured. Select Versus normally now. STOP at stage select; do not start a match.',flush=True)
        snap('versus_selection',3,1,2)
        print('VERSUS captured.',flush=True)
    except (KeyboardInterrupt,EOFError) as e:report['errors'].append(type(e).__name__)
    except Exception as e:report['errors'].append(repr(e))
    finally:
        save();print('Saved:',out,flush=True)
if __name__=='__main__':main()
