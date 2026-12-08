"""TvC V7.51: read-only Dolphin Memory Engine menu route capture.
Run while the main menu is visible; then choose Versus normally and press Enter.
No game-memory writes, FPK edits, Gecko changes, or debugger required.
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
        header=bytes.fromhex(ref['header']);matches=[]
        for lo,b in chunks:
            for off in findall(b,header):
                base=lo+off
                if off+ref['size']>len(b):continue
                anchors={hex32(int(k)):{'expected':v,'actual':b[off+int(k):off+int(k)+16].hex()} for k,v in ref['anchors'].items()}
                count=sum(a['expected']==a['actual'] for a in anchors.values())
                if count<3:continue
                actualhash=hashlib.sha256(b[off:off+ref['size']]).hexdigest()
                rec={'base':hex32(base),'matching_anchors':count,'total_anchors':len(anchors),'sha256':actualhash,'full_hash_matches':actualhash==ref['sha256'],'anchors':anchors,'vm_candidates':[]}
                # Native 800DFFD8..800E0034: root record stores shape at +40..48,
                # script base at +5C. Confirm both rather than calling stale copies active.
                ptr=struct.pack('>I',base);shape=ref['shape']
                for plo,pb in chunks:
                    for pp in findall(pb,ptr):
                        root=plo+pp-0x5c
                        try:
                            rb=snapshot_read(root,0x60)
                            if [u32(rb,0x40),u32(rb,0x44),u32(rb,0x48)]!=[shape[0]+1,shape[1],shape[2]]:continue
                            records=[]
                            for i in range(min(shape[0]+1,40)):
                                rr=snapshot_read(root+0x60*i,0x60); cursor=u32(rr,0x58)
                                if i and base<=cursor<base+ref['size']:
                                    records.append({'index':i,'cursor':hex32(cursor),'script_offset':hex32(cursor-base),'record_words':[hex32(q[0]) for q in struct.iter_unpack('>I',rr)]})
                            rec['vm_candidates'].append({'root':hex32(root),'records_with_in_range_cursor':records})
                        except (ValueError,struct.error):continue
                matches.append(rec)
        results[path]=matches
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
    print('Attached. Read-only. Keep your original working Gecko code enabled.',flush=True)
    print('At MAIN MENU, press Enter here. Then select Versus normally in Dolphin.',flush=True)
    input()
    report={'reference_dol_sha1':REF['dol_sha1'],'hook_words':inspect_hooks(read),'samples':[],'snapshots':[],'errors':[]}
    start=time.monotonic();stop=threading.Event();lock=threading.RLock()
    def poll():
        last=None
        while not stop.is_set():
            try:
                with lock:s=fields(read)
                if s!=last:
                    report['samples'].append({'t':round(time.monotonic()-start,4),**s});last=s
            except Exception as e:
                report['errors'].append(str(e));break
            stop.wait(.015)
    def snap(label):
        print('Scanning '+label+' script signatures...',flush=True)
        with lock:
            before=fields(read);data=scan(read);after=fields(read)
        report['snapshots'].append({'label':label,'before':before,'after':after,**data})
        print('Scene:',after['current_group'],after['current_id'],'mode:',after['mode'],flush=True)
        for path,m in data['matches'].items():
            print(Path(path).name+' '+('chrsel' if '/001/' in path else 'mainmenu')+':',[(x['base'],x['matching_anchors'],len(x['vm_candidates'])) for x in m],flush=True)
    worker=threading.Thread(target=poll,daemon=True);worker.start()
    out=Path.cwd()/'tvc_stage_route_capture.json'
    try:
        snap('main_menu')
        print('\nNow select Versus in Dolphin. At STAGE SELECT, press Enter here. Do not start a match.',flush=True)
        input();snap('stage_select')
    except (KeyboardInterrupt,EOFError) as e:report['errors'].append(type(e).__name__)
    except Exception as e:report['errors'].append(repr(e))
    finally:
        stop.set();worker.join(timeout=2)
        out.write_text(json.dumps(report,indent=2),encoding='utf-8')
        print('\nSaved:',out,flush=True)
if __name__=='__main__':main()
