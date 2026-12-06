"""Read-only FPK/SEQ inspection. Eighting PRS, bounded recursive decoding."""
import struct, zipfile, pathlib, hashlib, collections
from dataclasses import dataclass
from atlas_vm import Decoder, DecodeError

MAX_FPK=64*1024*1024
MAX_SEQ=8*1024*1024

def prs(data,size):
    if not 0<=size<=MAX_SEQ: raise ValueError('Invalid SEQ size')
    out=bytearray(); p=0; ctrl=0; mask=0
    def byte():
        nonlocal p
        if p>=len(data): raise ValueError('Truncated compressed stream')
        v=data[p];p+=1;return v
    def bit():
        nonlocal ctrl,mask
        if not mask:ctrl=byte();mask=128
        v=bool(ctrl&mask);mask>>=1;return v
    while len(out)<size:
        if bit():out.append(byte());continue
        if bit():
            w=byte()*256+byte();distance=8192-(w>>3);n=(w&7)+2 if w&7 else byte()+1
        else:n=2+2*bit()+bit();distance=256-byte()
        if distance>len(out) or n>size-len(out):raise ValueError('Invalid PRS backreference')
        for _ in range(n):out.append(out[-distance])
    return bytes(out)

def entries(data):
    if len(data)<16 or len(data)>MAX_FPK:raise ValueError('Invalid FPK size')
    _,n,start,total=struct.unpack_from('>4I',data)
    if start!=16 or total!=len(data) or n>100000 or start+n*48>len(data):raise ValueError('Invalid FPK header')
    for i in range(n):
        p=start+48*i;name=data[p:p+36].split(b'\0')[0].decode('ascii','replace');o,c,r=struct.unpack_from('>3I',data,p+36)
        if not name.lower().endswith('.seq'):continue
        if c==r==0:continue  # empty placeholders, not scripts
        if o<start+n*48 or c>len(data)-o or r>MAX_SEQ or r==0:raise ValueError(f'Invalid SEQ entry: {name}')
        payload=data[o:o+c];yield name,payload if c==r else prs(payload,r)

def archives(path):
    path=pathlib.Path(path)
    if path.is_dir():
        for p in sorted(path.rglob('*.fpk')):
            if p.stat().st_size<=MAX_FPK:yield p.relative_to(path).as_posix(),p.read_bytes()
    elif path.suffix.lower()=='.zip':
        with zipfile.ZipFile(path) as z:
            for i in z.infolist():
                if i.filename.lower().endswith('.fpk') and i.file_size<=MAX_FPK:yield i.filename,z.read(i)
    elif path.suffix.lower()=='.fpk':
        if path.stat().st_size>MAX_FPK:raise ValueError('FPK too large')
        yield path.name,path.read_bytes()
    else:raise ValueError('Choose an FPK, ZIP or FPK folder')

@dataclass(frozen=True)
class Script:
    archive:str; name:str; size:int; sha256:str; entry:int|None=None

def header_entry(data):
    # Observed exact 0132 header word. Battle handler 800EBF14 resolves
    # offset via owner resource base, not the shared VM relative-jump helper.
    if len(data)<24 or data[16:20]!=b"\x01\x32\0\0":return None
    target=struct.unpack_from('>I',data,20)[0]
    return target if 24<=target<len(data)-3 and target%4==0 else None

def word_matches(data,word,limit=10000):
    needle=struct.pack('>I',word);results=[];p=0
    while len(results)<limit:
        p=data.find(needle,p)
        if p<0:break
        if p%4==0:results.append(p)
        p+=1
    return results

def inventory(path,progress=lambda *_:None):
    scripts=[]; errors=[]; seen=set()
    for i,(archive,raw) in enumerate(archives(path),1):
        try:
            for name,data in entries(raw):
                digest=hashlib.sha256(data).hexdigest();key=(name,digest)
                if key not in seen: scripts.append(Script(archive,name,len(data),digest,header_entry(data)));seen.add(key)
        except (ValueError,struct.error) as e:errors.append((archive,str(e)))
        progress(i,len(scripts),len(errors))
    return scripts,errors

def load(path,script):
    p=pathlib.Path(path)
    if p.is_dir():raw=(p/script.archive).read_bytes()
    elif p.suffix.lower()=='.zip':
        with zipfile.ZipFile(p) as z:raw=z.read(script.archive)
    else:raw=p.read_bytes()
    for name,data in entries(raw):
        if name==script.name and hashlib.sha256(data).hexdigest()==script.sha256:return data
    raise ValueError('Script changed since inventory; scan again')

# No automatic branch following for instructions whose continuation is unknown.
STOP={0,1,2,3,4,5,6,0x18,0x000A,0x0008}
UNCOND={0x000C}
SWITCH={0x0016,0x0017}

def graph(data,roots,limit=4096):
    """Conservative reachability from supplied entry points, not a full VM."""
    if not 1<=limit<=20000:raise ValueError('Invalid analysis limit')
    dec=Decoder(data);todo=collections.deque(roots);rows={};edges=set();issues={};claimed={}
    while todo and len(rows)+len(issues)<limit:
        p=todo.popleft()
        if p in rows or p in issues:continue
        if p in claimed:issues[p]='Target overlaps a decoded instruction';continue
        try:r=dec.instruction(p)
        except DecodeError as e:issues[p]=str(e);continue
        if any(q in claimed for q in range(p,p+r.length,4)):issues[p]='Instruction overlaps existing code';continue
        rows[p]=r
        for q in range(p,p+r.length,4):claimed[q]=p
        if r.opcode in STOP:issues[p]='Execution boundary; continuation not inferred';continue
        nxt=p+r.length
        destinations=[(t,'branch') for t in r.targets]
        if r.opcode not in UNCOND|SWITCH:destinations.append((nxt,'next'))
        # Invalid selector can fall through switch table; keep it explicit.
        elif r.opcode in SWITCH:destinations.append((nxt,'switch fallthrough candidate'))
        for t,k in destinations:
            edges.add((p,t,k))
            if len(edges)>=100000:
                issues[-1]='Edge budget reached';return rows,sorted(edges),issues
            todo.append(t)
    if todo:issues[-1]='Analysis budget reached'
    return rows,sorted(edges),issues

def add_browser(tabs):
    import tkinter as tk
    from tkinter import ttk,filedialog
    import threading,queue
    tab=ttk.Frame(tabs);tabs.add(tab,text='FPK / SEQ browser')
    source=tk.StringVar();status=tk.StringVar(value='Select your FPK folder or ZIP.');query=tk.StringVar();offset=tk.StringVar(value='');word=tk.StringVar(value='16FC0009')
    bar=ttk.Frame(tab);bar.pack(fill='x',pady=4)
    ttk.Entry(bar,textvariable=source).pack(side='left',fill='x',expand=True)
    ttk.Button(bar,text='ZIP / FPK',command=lambda:source.set(filedialog.askopenfilename(filetypes=[('Archives','*.zip *.fpk')]) or source.get())).pack(side='left')
    ttk.Button(bar,text='Folder',command=lambda:source.set(filedialog.askdirectory() or source.get())).pack(side='left')
    scan=ttk.Button(bar,text='Scan scripts',command=lambda:start());scan.pack(side='left')
    ttk.Label(tab,textvariable=status).pack(anchor='w')
    search=ttk.Frame(tab);search.pack(fill='x',pady=4);ttk.Label(search,text='Filter').pack(side='left');f=ttk.Entry(search,textvariable=query);f.pack(side='left',fill='x',expand=True)
    pan=ttk.Panedwindow(tab,orient='horizontal');pan.pack(fill='both',expand=True);left=ttk.Frame(pan);right=ttk.Frame(pan);pan.add(left,weight=2);pan.add(right,weight=3)
    listing=tk.Listbox(left,exportselection=False,font=('Consolas',10));scroll=ttk.Scrollbar(left,command=listing.yview);listing.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');listing.pack(fill='both',expand=True)
    info=tk.StringVar(value='Select a script.');ttk.Label(right,textvariable=info,wraplength=600).pack(fill='x')
    controls=ttk.Frame(right);controls.pack(fill='x');ttk.Label(controls,text='Root (hex)').pack(side='left');ttk.Entry(controls,textvariable=offset,width=10).pack(side='left');ttk.Button(controls,text='Trace shared grammar',command=lambda:trace()).pack(side='left');ttk.Button(controls,text='Omotchama root',command=lambda:omot()).pack(side='left')
    wbar=ttk.Frame(right);wbar.pack(fill='x');ttk.Label(wbar,text='Aligned word (hex)').pack(side='left');ttk.Entry(wbar,textvariable=word,width=12).pack(side='left');ttk.Button(wbar,text='Find word',command=lambda:find()).pack(side='left')
    ttk.Label(right,text='Candidate entry offsets and shared-VM decoding only; battle grammar may differ.',wraplength=600).pack(fill='x')
    output=tk.Text(right,wrap='none',font=('Consolas',10));ys=ttk.Scrollbar(right,command=output.yview);output.configure(yscrollcommand=ys.set);ys.pack(side='right',fill='y');xs=ttk.Scrollbar(right,orient='horizontal',command=output.xview);output.configure(xscrollcommand=xs.set);xs.pack(side='bottom',fill='x');output.pack(fill='both',expand=True)
    scripts=[];filtered=[];data=None;selected=None;scanned_path=None;events=queue.Queue()
    def show(s):output.delete('1.0','end');output.insert('1.0',s)
    def refresh(*_):
        nonlocal filtered,data,selected
        data=None;selected=None;listing.delete(0,'end');q=query.get().strip().lower();filtered=[x for x in scripts if q in (x.name+' '+x.archive).lower()]
        for x in filtered:listing.insert('end',x.name+f'  ({x.size:,})')
        info.set(f'{len(filtered)} scripts shown');offset.set('');show('Select a script to inspect.')
    def start():
        nonlocal scanned_path
        chosen=source.get().strip()
        if not chosen:return status.set('Select an archive or folder first.')
        scan.configure(state='disabled');status.set('Scanning archives…')
        def worker():
            try:
                def progress(a,b,c):
                    if a%20==0:events.put(('progress',a,b,c))
                result,errors=inventory(chosen,progress);events.put(('done',chosen,result,errors))
            except Exception as e:events.put(('error',str(e)))
        threading.Thread(target=worker,daemon=True).start();tab.after(100,poll)
    def poll():
        nonlocal scripts,scanned_path
        try:
            while True:
                e=events.get_nowait()
                if e[0]=='progress':status.set(f'{e[1]} archives • {e[2]} unique scripts • {e[3]} errors')
                elif e[0]=='done':
                    scanned_path,scripts,errors=e[1:];scan.configure(state='normal');refresh();status.set(f'{len(scripts)} unique scripts • {len(errors)} archive errors')
                    if errors:show('\n'.join(f'{a}: {b}' for a,b in errors))
                    return
                else:scan.configure(state='normal');status.set('Scan failed: '+e[1]);return
        except queue.Empty:tab.after(100,poll)
    def select(_=None):
        nonlocal data,selected
        if not listing.curselection():return
        selected=filtered[listing.curselection()[0]];data=None
        try:
            data=load(scanned_path,selected);offset.set(f'{selected.entry:X}' if selected.entry is not None else '')
            info.set(f'{selected.name} • {selected.size:,} bytes\n{selected.archive}')
            show(f'SHA-256: {selected.sha256}\nHeader entry candidate: '+(f'0x{selected.entry:X}' if selected.entry is not None else 'not found')+'\n\n'+ '\n'.join(f'{i:08X}  '+data[i:i+16].hex(' ',4) for i in range(0,min(len(data),256),16)))
        except Exception as e:show(str(e))
    def trace():
        if data is None:return
        try:
            rows,edges,issues=graph(data,[int(offset.get(),16)])
            lines=[f'Shared-grammar candidate trace: {len(rows)} instructions, {len(edges)} edges. Not an execution trace.\n']
            lines += [f'{p:08X}  {r.opcode:04X}  {r.text}' for p,r in sorted(rows.items())]
            lines += ['\nEdges:']+[f'{a:08X} -> {b:08X}  {k}' for a,b,k in edges]
            lines += ['\nBoundaries:']+[f'{p:08X}  {msg}' for p,msg in sorted(issues.items())]
            show('\n'.join(lines))
        except Exception as e:show(str(e))
    def find():
        if data is None:return
        try:
            matches=word_matches(data,int(word.get(),16));show(f'{len(matches)} aligned raw-word matches (max 10,000; may include data):\n'+'\n'.join(f'{p:08X}' for p in matches))
        except Exception as e:show(str(e))
    def omot():
        if selected and selected.name=='eft/chr/ya2/1000.seq':offset.set('9D58');trace()
        else:show('Select eft/chr/ya2/1000.seq first.')
    f.bind('<KeyRelease>',refresh);listing.bind('<<ListboxSelect>>',select)
    return tab
