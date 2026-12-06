"""TvC Engine Atlas V1: read-only, evidence-backed NTSC-U dispatcher inventory."""
import hashlib,json,sqlite3,struct,os,pathlib,sys,csv
from engine_research import ROOT,EXPECTED,Dol,decode,source_for
from atlas_flow import CONTROL,FIELDS,flow_edges
from atlas_vm import EXTRA, OPERANDS, SCHEDULER, Decoder, verify
from atlas_scripts import add_browser
CONTROL = {**CONTROL, **EXTRA}
TABLES={'shared':(0x80387F60,0x43,0x80179458),'battle-candidate':(0x8036C770,0x60,0x800E0A34)}
# These extents end at the next independently identifiable jump table, not an engine bounds check.
SEMANTICS={
 ('shared',4,1):('Integer assignment','static','801649FC–80164A04: reads source, stores destination and context+0x6C.'),
 ('shared',4,2):('Integer difference / comparison result','static','80164A28–80164A34: subtracts source from destination and stores result at context+0x6C; no destination write.'),
 ('shared',4,6):('Increment integer','static','80164AE0–80164AEC: reads resolved operand, adds 1, writes operand and context+0x6C.'),
 ('shared',4,7):('Decrement integer','static','80164B08–80164B14: reads resolved operand, subtracts 1, writes operand and context+0x6C.'),
 ('shared',5,0):('Integer addition','static','80164C9C–80164CB4: sums two resolved operands, writes destination and context+0x6C.'),
 ('shared',5,2):('Integer multiplication','static','80164D34–80164D4C: multiplies two resolved operands, writes destination and context+0x6C.'),
 ('shared',0x16,0xFC):('Indexed script table read','static','80176AE0–80176B64: resolve index, read mode and table offset. Mode 0 reads 32-bit word, mode 1 loads float; stores result at context+0x70 and +0x6C. Helper 800FE1D8 resolves base+offset.'),
 ('shared',0x16,0x50):('Bounded integer RNG','static','80175D7C–80175DC4 calls 80070DA4. 80070D10 updates LCG seed = seed*0x343FD + 0x269EC3, increments count, returns high 16 bits. 80070DA4 scales by upper-lower and adds lower; ordinary small positive ranges are upper-exclusive.')}
CASE='''Omotchama: reconstructed schedule fetch (effect SEQ offsets, not RAM addresses)
Source: prior research manifest ya2_pattern_manifest.json, regions[1].
Live observations established attack IDs 5 Palm, 6 Headbutt, 7 Sumo Slam; 8 approach; 9 stay by Yatterman-2. These are schedule values, not VM opcodes.

9D58 0401080A  slot8 = slotA
9D5C 05020808 0000002B 0000000B  slot8 *= 11
9D68 05020808 0000002B 00000002  slot8 *= 2
9D74 0502090B 0000002B 00000002  slot9 = slotB * 2
9D80 05000908 00000009           slot9 = slot8 + slot9
9D88 16FC0009 00000000 0000EF9C  result = table[slot9]
9D94 0401081C                     slot8 = result
9D98 04060009                     slot9++
9D9C 16FC0009 00000000 0000EF9C  result = table[slot9]
9DA8 0401091C                     slot9 = result
9DAC 0402082B FFFFFFFF            compare slot8 against -1
9DB4 onward: branch/dispatch candidates (not yet decoded)

Working reconstruction: word index = 22 * pattern + 2 * step; fetch command and parameter from SEQ+0xEF9C. Each native pattern contains 11 pairs including (-1,-1). This explains why extending the table without changing indexing or allocation is unsafe. Slot A/B roles and exact live execution context remain hypotheses; no loop patch yet.

Operand resolver 801634C8 masks low byte at 801634F0. Selectors below 0x21 use context/variable base r4 + selector*4 (8016353C–8016354C). Selector 0x2B uses inline word (80163564–8016356C). Context+0x6C and +0x70 are result locations, not confirmed fighter offsets.''' 

# Native battle context branches are base-relative, not shared-VM PC-relative.
SEMANTICS['battle-candidate',1,0x32]=('Script-base jump','static','800EBF14 calls 800EAB14; helper reads resource base at owner pointer +0x5C and adds aligned operand. Not shared relative-branch grammar.')
SEMANTICS['battle-candidate',1,0x33]=('Script-base jump if result is zero','static','800EBF24 compares context+0x54 to zero; if zero calls 800EAB14, otherwise advances 8 bytes.')
# New semantics are limited to the shared dispatcher; check the expected native entry.
for opcode,(address,name,evidence) in CONTROL.items():
    SEMANTICS['shared',opcode>>8,opcode&255]=(name,'static',evidence)

CASE += """

V2 CONTROL FLOW (static reconstruction from the saved script regions)
000C: relative jump; target = address of displacement word + aligned displacement.
000D: branch if integer result == 0. 000E: branch if integer result != 0.
0016: bounded indexed switch, entries relative to each displacement word.
9DAC compares command with -1. 9DB4 jumps to A30C on equality.
9DBC dispatches command via ten entries. Cases 5,6,7 lead to 9F98,A030,A14C.
Palm A024, Headbutt A140, Slam A220: 0406000B increments local slot B.
Their next 000C jumps all resolve to 9954. This is a common continuation loop.
The wait paths at A000/A054/A1B4 use 000E to branch when timing != -1.
The target A30C and loop entry 9954 are not present in the saved regions; their bodies need further extraction and validation. No repeat or termination patch is implemented.
"""

def get_dol(path):
    if hashlib.sha1(pathlib.Path(path).read_bytes()).hexdigest()!=EXPECTED:raise ValueError('Select original US DOL (SHA-1 '+EXPECTED+').')
    return Dol(str(path))

def discover(d,entry):
    # Strictly match the compiler's bounded byte-index switch near handler entry.
    for p in range(entry,entry+0xA0,4):
        ws=[d.u32(p+i*4) for i in range(6)]
        if any(w is None for w in ws):continue
        hi,scale,lo,load,mt,branch=ws
        if not (hi>>26==15 and (hi>>16)&31==0 and scale>>26==21 and lo>>26==14 and load>>26==31 and (load>>1)&1023==23 and mt>>26==31 and (mt>>1)&1023==467 and branch==0x4e800420):continue
        reg=(hi>>21)&31; idx=(scale>>16)&31; src=(scale>>21)&31
        if ((scale>>11)&31,(scale>>6)&31,(scale>>1)&31)!=(2,0,29):continue
        if ((lo>>21)&31,(lo>>16)&31)!= (reg,reg) or ((load>>21)&31,(load>>16)&31,(load>>11)&31)!=(reg,reg,idx) or (mt>>21)&31!=reg or ((mt>>16)&31)|(((mt>>11)&31)<<5)!=9:continue
        cmp=None
        for a in range(p-4,max(entry,p-40)-1,-4):
            w=d.u32(a)
            if w>>26==10 and (w>>16)&31==src and (w&65535)<256:
                cmp=w&65535;break
        if cmp is None:continue
        base=((hi&65535)<<16)+struct.unpack('>h',struct.pack('>H',lo&65535))[0]
        values=[d.u32(base+4*i) for i in range(cmp+1)]
        if not all(v is not None and v%4==0 and d.is_code(v) for v in values):continue
        # Require second-byte extraction from the opcode word in the handler prologue.
        if not any(w is not None and w>>26==21 and ((w>>11)&31,(w>>6)&31,(w>>1)&31)==(16,24,31) and (w>>16)&31==src for w in (d.u32(a) for a in range(entry,p,4))):continue
        return base,p+20,values
    return None

def inventory(d):
    verify(d)
    groups=[];ops=[]
    for ctx,(base,count,site) in TABLES.items():
        for g in range(count):
            a=d.u32(base+4*g)
            if not a or not d.is_code(a):continue
            info=discover(d,a);groups.append((ctx,g,a,base+4*g,info[0] if info else None,info[1] if info else None,len(info[2]) if info else 0))
            if info:
                table,dispatch,values=info
                for sub,handler in enumerate(values):
                    name,confidence,evidence=SEMANTICS.get((ctx,g,sub),('Unclassified','address only','Bounded second-byte dispatch table; semantics not assigned. Repeated targets may be defaults.'))
                    if ctx=='shared' and (g<<8|sub) in CONTROL and handler!=CONTROL[g<<8|sub][0]:
                        raise ValueError('Unexpected control-flow handler')
                    ops.append((ctx,g,sub,handler,table+sub*4,name,confidence,evidence))
    return groups,ops

def save_index(dol_path,db):
    d=get_dol(dol_path);groups,ops=inventory(d);db=pathlib.Path(db);db.parent.mkdir(parents=True,exist_ok=True)
    with sqlite3.connect(db) as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS notes(key TEXT PRIMARY KEY,note TEXT NOT NULL); CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY,value TEXT); DROP TABLE IF EXISTS groups; DROP TABLE IF EXISTS opcodes; CREATE TABLE groups(context TEXT,grp INTEGER,entry INTEGER,slot INTEGER,subtable INTEGER,dispatch INTEGER,count INTEGER,PRIMARY KEY(context,grp)); CREATE TABLE opcodes(context TEXT,grp INTEGER,sub INTEGER,handler INTEGER,slot INTEGER,name TEXT,confidence TEXT,evidence TEXT,PRIMARY KEY(context,grp,sub));''')
        c.executemany('INSERT INTO groups VALUES(?,?,?,?,?,?,?)',groups);c.executemany('INSERT INTO opcodes VALUES(?,?,?,?,?,?,?,?)',ops);c.execute('INSERT OR REPLACE INTO meta VALUES(?,?)',('sha1',EXPECTED))
    return len(groups),len(ops)

def note(db,key,value=None):
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE IF NOT EXISTS notes(key TEXT PRIMARY KEY,note TEXT NOT NULL)')
        if value is not None:c.execute('INSERT OR REPLACE INTO notes VALUES(?,?)',(key,value));return
        row=c.execute('SELECT note FROM notes WHERE key=?',(key,)).fetchone();return row[0] if row else ''

def native_excerpt(d,address,n=40):
    out=[]
    for a in range(address,address+n*4,4):
        if not d.is_code(a):break
        x=decode(a,d.u32(a));out.append(f'{a:08X}  {x[1]:08X}  {x[2]:10s}'+(f' -> {x[7]:08X}' if x[7] is not None else ''))
    return '\n'.join(out)

def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    root=tk.Tk();root.title('TvC Engine Atlas V4');root.geometry('1180x790');root.minsize(850,550)
    work=pathlib.Path(os.environ.get('LOCALAPPDATA',str(ROOT)))/'Continuo'/'EngineResearch' if os.environ.get('LOCALAPPDATA') else ROOT/'local_index';db=work/'atlas.sqlite'
    d=None;active=None;rows=[]
    path=tk.StringVar();folder=tk.StringVar(value=str(work));status=tk.StringVar(value='Select original US DOL, then Build Atlas.');filtertext=tk.StringVar();ctx=tk.StringVar(value='All');known=tk.BooleanVar(value=False)
    top=ttk.Frame(root,padding=10);top.pack(fill='x');ttk.Label(top,text='Engine Atlas • SEQ Interpreter',font=('Segoe UI',18,'bold')).pack(anchor='w')
    for label,var,choose in [('Original DOL',path,lambda:filedialog.askopenfilename(filetypes=[('DOL','*.dol')])),('Engine index folder',folder,filedialog.askdirectory)]:
        row=ttk.Frame(top);row.pack(fill='x',pady=2);ttk.Label(row,text=label,width=20).pack(side='left');ttk.Entry(row,textvariable=var).pack(side='left',fill='x',expand=True);ttk.Button(row,text='Browse',command=lambda v=var,c=choose:v.set(c() or v.get())).pack(side='left')
    # Recover existing index's source path if present.
    try:
        with sqlite3.connect(work/'engine.sqlite') as c:path.set(c.execute("SELECT value FROM meta WHERE key='source'").fetchone()[0])
    except Exception:pass
    bar=ttk.Frame(top);bar.pack(fill='x',pady=5);ttk.Button(bar,text='Build Atlas',command=lambda:build()).pack(side='left');ttk.Button(bar,text='Export research CSV',command=lambda:export()).pack(side='left',padx=5);ttk.Label(top,textvariable=status).pack(anchor='w')
    tabs=ttk.Notebook(root);tabs.pack(fill='both',expand=True,padx=10,pady=(0,10));registry=ttk.Frame(tabs);groups_tab=ttk.Frame(tabs);case=ttk.Frame(tabs);tabs.add(registry,text='Opcodes');tabs.add(groups_tab,text='Dispatch groups');tabs.add(case,text='Omotchama case study'); flow=ttk.Frame(tabs); tabs.add(flow,text='Control flow'); fields=ttk.Frame(tabs); tabs.add(fields,text='VM context fields')
    searchbar=ttk.Frame(registry);searchbar.pack(fill='x',pady=4);ttk.Label(searchbar,text='Filter').pack(side='left');e=ttk.Entry(searchbar,textvariable=filtertext);e.pack(side='left',fill='x',expand=True);e.bind('<KeyRelease>',lambda _:refresh());cb=ttk.Combobox(searchbar,textvariable=ctx,values=['All',*TABLES],state='readonly',width=20);cb.pack(side='left');cb.bind('<<ComboboxSelected>>',lambda _:refresh());ttk.Checkbutton(searchbar,text='Named only',variable=known,command=lambda:refresh()).pack(side='left')
    pan=ttk.Panedwindow(registry,orient='vertical');pan.pack(fill='both',expand=True);upper=ttk.Frame(pan);lower=ttk.Frame(pan);pan.add(upper,weight=3);pan.add(lower,weight=4)
    def tree_in(frame,cols,widths):
        t=ttk.Treeview(frame,columns=cols,show='headings',selectmode='browse');s=ttk.Scrollbar(frame,command=t.yview);t.configure(yscrollcommand=s.set);s.pack(side='right',fill='y');t.pack(fill='both',expand=True)
        for k,w in zip(cols,widths):t.heading(k,text=k);t.column(k,width=w)
        return t
    tree=tree_in(upper,['Context','Opcode','Handler','Name','Evidence'],[130,75,100,290,100]);gtree=tree_in(groups_tab,['Context','Group','Entry','Subtable','Dispatch','Slots'],[160,75,120,120,120,80]);
    detail=tk.Text(lower,height=12,wrap='none',bg='#101d2a',fg='#d6e4f3',font=('Consolas',10));detail.pack(fill='both',expand=True);nt=ttk.Frame(lower);nt.pack(fill='x');ttk.Label(nt,text='Research note').pack(side='left');nv=tk.StringVar();ttk.Entry(nt,textvariable=nv).pack(side='left',fill='x',expand=True);ttk.Button(nt,text='Save note',command=lambda:save_note()).pack(side='left');ttk.Button(nt,text='Generated C',command=lambda:show_c()).pack(side='left')
    ftree=tree_in(flow,['From SEQ offset','To SEQ offset','Meaning','Evidence'],[120,120,330,220]);
    for a,b,label,ev in flow_edges(json.loads((ROOT/'ya2_evidence.json').read_text())):ftree.insert('','end',values=(f'{a:04X}',f'{b:04X}',label,ev))
    ctree=tree_in(fields,['Context offset','Observed role','Native evidence'],[120,360,350]);
    for field in FIELDS:ctree.insert('','end',values=field)
    operands=ttk.Frame(tabs);tabs.add(operands,text='Operands')
    otree=tree_in(operands,['Selector','Kind','Resolution','Evidence'],[100,200,450,260])
    for r in OPERANDS:otree.insert('','end',values=r)
    scheduler=ttk.Frame(tabs);tabs.add(scheduler,text='Scheduler / repeats')
    stree=tree_in(scheduler,['Native addresses','Operation','Evidence'],[195,180,620])
    for r in SCHEDULER:stree.insert('','end',values=r)
    script=ttk.Frame(tabs);tabs.add(script,text='Script decoder')
    sbar=ttk.Frame(script);sbar.pack(fill='x',pady=4)
    ttk.Label(sbar,text='Start offset (hex)').pack(side='left');so=tk.StringVar(value='9D58');ttk.Entry(sbar,textvariable=so,width=12).pack(side='left',padx=4)
    input_text=tk.Text(script,height=7,wrap='word',font=('Consolas',10));input_text.pack(fill='x')
    output=tk.Text(script,wrap='word',font=('Consolas',10));output.pack(fill='both',expand=True)
    def decode_script():
        output.delete('1.0','end')
        try:
            base=int(so.get(),16);data=bytes.fromhex(input_text.get('1.0','end'))
            if len(data)>1048576:raise ValueError('Limit input to 1 MiB')
            decoded,msg=Decoder(data,base).linear(base)
            for inst in decoded:
                output.insert('end',f'{inst.offset:08X}  {inst.opcode:04X}  {inst.length:3d} bytes  {inst.text}\n')
                if inst.targets:output.insert('end','    Targets: '+', '.join(f'{t:08X}' for t in inst.targets)+'\n')
            output.insert('end','\n'+msg+'\nLinear decoding only; no execution or patching.')
        except Exception as ex:output.insert('end',str(ex))
    def load_example():
        r=json.loads((ROOT/'ya2_evidence.json').read_text())['regions'][1];so.set(f"{r['start']:X}");input_text.delete('1.0','end');input_text.insert('1.0',r['hex']);decode_script()
    ttk.Button(sbar,text='Decode hex',command=decode_script).pack(side='left',padx=4)
    ttk.Button(sbar,text='Omotchama example',command=load_example).pack(side='left',padx=4)
    ttk.Label(sbar,text='Known shared opcodes only; stops at unknown data.').pack(side='left',padx=4)
    load_example()
    txt=tk.Text(case,wrap='word',font=('Consolas',11));txt.pack(fill='both',expand=True);txt.insert('1.0',CASE);txt.configure(state='disabled')
    def refresh():
        nonlocal rows,active
        tree.delete(*tree.get_children());active=None;nv.set('');detail.delete('1.0','end')
        if not db.exists():return
        with sqlite3.connect(db) as c:rows=c.execute('SELECT * FROM opcodes ORDER BY context,grp,sub').fetchall()
        q=filtertext.get().lower().strip().replace('0x','');count=0
        for i,r in enumerate(rows):
            con,g,s,a,slot,name,conf,ev=r;code=f'{g:02X}{s:02X}'
            if ctx.get()!='All' and con!=ctx.get() or known.get() and conf=='address only' or q and q not in f'{con} {code} {a:08X} {name} {conf}'.lower():continue
            tree.insert('','end',iid=str(i),values=(con,code,f'{a:08X}',name,conf));count+=1
        status.set(f'{count} matching opcode slots • repeated handlers may be defaults')
    def build():
        nonlocal d,db,work
        try:
            work=pathlib.Path(folder.get());db=work/'atlas.sqlite';d=get_dol(path.get());g,o=save_index(path.get(),db);gtree.delete(*gtree.get_children())
            with sqlite3.connect(db) as c:
                for con,n,a,slot,table,disp,count in c.execute('SELECT * FROM groups ORDER BY context,grp'):gtree.insert('','end',values=(con,f'{n:02X}',f'{a:08X}',f'{table:08X}' if table else '—',f'{disp:08X}' if disp else '—',count))
            refresh();status.set(f'Atlas ready: {g} group entries • {o} bounded opcode slots. Notes preserved.')
        except Exception as ex:messagebox.showerror('Build Atlas',str(ex))
    def selected(_=None):
        nonlocal active
        if not tree.selection():return
        active=rows[int(tree.selection()[0])];con,g,s,a,slot,name,conf,ev=active;key=f'{con}:{g:02X}{s:02X}';nv.set(note(db,key));detail.delete('1.0','end');detail.insert('1.0',f'{key} • {name}\n{conf}: {ev}\nTable slot: {slot:08X}\n\n'+(native_excerpt(d,a) if d else 'Build with original DOL to inspect raw instructions.'))
    def save_note():
        if active:note(db,f'{active[0]}:{active[1]:02X}{active[2]:02X}',nv.get());status.set('Research note saved.')
    def show_c():
        if not active:return
        try:
            out=source_for(work,active[3]);detail.delete('1.0','end');detail.insert('1.0',out)
        except Exception as e:messagebox.showerror('Generated C',f'Use Engine Research V2 to build the generated C index in this folder.\n{e}')
    def export():
        if not db.exists():return
        out=filedialog.asksaveasfilename(defaultextension='.csv',filetypes=[('CSV','*.csv')]);
        if out:
            with sqlite3.connect(db) as c,open(out,'w',newline='',encoding='utf-8-sig') as f:
                w=csv.writer(f);w.writerow(['context','opcode','handler','slot','name','confidence','evidence','note'])
                for con,g,s,a,slot,name,conf,ev in c.execute('SELECT * FROM opcodes ORDER BY context,grp,sub'):w.writerow([con,f'{g:02X}{s:02X}',f'{a:08X}',f'{slot:08X}',name,conf,ev,note(db,f'{con}:{g:02X}{s:02X}')])
            status.set('CSV exported.')
    tree.bind('<<TreeviewSelect>>',selected);add_browser(tabs);root.mainloop()
if __name__=='__main__':gui()
