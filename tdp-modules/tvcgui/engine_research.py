"""Local read-only NTSC-U engine index. No Dolphin attachment or game writes."""
import argparse, bisect, hashlib, json, os, pathlib, re, sqlite3, subprocess, sys, threading, queue, time, traceback
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'tools'))
from dol import Dol
from ppcdec import mnem
EXPECTED='8a24ef8a04786d650100b6ce811e040012a47715'
HEADER=re.compile(r'^void f_([0-9A-F]{8})\(Ctx\*c\)\{')
LABEL=re.compile(r'^L_([0-9A-F]{8}):')

def hexnum(s): return int(s.strip(),16)
def signed16(n): return n-65536 if n&32768 else n

def decode(a,w):
    op=w>>26; rd=(w>>21)&31; ra=(w>>16)&31; rb=(w>>11)&31; imm=w&65535
    target=None; kind=None
    if op in (16,18):
        delta=w&(0x3fffffc if op==18 else 0xfffc); sign=0x2000000 if op==18 else 0x8000
        delta=(delta^sign)-sign; target=(delta if w&2 else a+delta)&0xffffffff
        kind='call' if w&1 else 'branch'
    elif op in range(32,56) or op in (7,8,10,11,12,13,14,15,24,25,26,27,28,29):kind='immediate'
    return (a,w,mnem(w),rd,ra,rb,imm if kind=='immediate' else None,target,kind)

def build(dol_path,work,progress=print):
    dol_path=pathlib.Path(dol_path).resolve(); work=pathlib.Path(work).resolve()
    digest=hashlib.sha1(dol_path.read_bytes()).hexdigest()
    if digest!=EXPECTED:raise ValueError(f'Wrong DOL for US research.\nSelected SHA-1: {digest}\nExpected: {EXPECTED}\nSelect the original US STKE08 main.dol, not a PAL or modified executable.')
    work.mkdir(parents=True,exist_ok=True)
    # isolate PAL HLE/symbol inputs; never run the native port build or postpatch.
    import tempfile, shutil
    with tempfile.TemporaryDirectory(prefix='engine-',dir=work) as td:
        p=pathlib.Path(td); gen=p/'gen'; progress('Translating PowerPC to C…')
        env=dict(os.environ);env.pop('STATS_ONLY',None);env['PYTHONUTF8']='1';env['PYTHONIOENCODING']='utf-8'
        log=work/'engine_translator.log'
        with log.open('w',encoding='utf-8') as stream:
            proc=subprocess.Popen([sys.executable,'-u',str(ROOT/'tools'/'emit.py'),str(dol_path),str(gen)],cwd=p,env=env,stdout=stream,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            started=time.monotonic()
            while proc.poll() is None:
                try:proc.wait(timeout=1)
                except subprocess.TimeoutExpired:progress(f'Translating PowerPC to C… {int(time.monotonic()-started)}s elapsed')
        translation=log.read_text(encoding='utf-8',errors='replace')
        if proc.returncode:raise RuntimeError(f'Translator exited with code {proc.returncode}. See {log}\n{translation[-2500:]}')
        progress('Translation finished. Indexing…')
        db=p/'engine.sqlite'; con=sqlite3.connect(db)
        try:
            con.executescript('''CREATE TABLE instructions(address INTEGER PRIMARY KEY,word INTEGER,mnemonic TEXT,rd INTEGER,ra INTEGER,rb INTEGER,immediate INTEGER,target INTEGER,kind TEXT);
CREATE TABLE functions(address INTEGER PRIMARY KEY,file TEXT,start_line INTEGER,end_line INTEGER);
CREATE TABLE labels(address INTEGER, function INTEGER, file TEXT,line INTEGER);
CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);''')
            d=Dol(str(dol_path)); progress('Indexing original instructions…')
            con.executemany('INSERT INTO instructions VALUES (?,?,?,?,?,?,?,?,?)',(decode(a,w) for a,w in d.text_words()))
            progress('Indexing generated function locations…')
            for f in sorted(gen.glob('rc_*.c')):
                fn=None; start=0; count=0; entries=[]; labels=[]
                for count,line in enumerate(f.open(encoding='utf-8'),1):
                    match=HEADER.match(line)
                    if match:
                        if fn is not None:entries.append((fn,f.name,start,count-1))
                        fn=int(match[1],16);start=count
                    match=LABEL.match(line)
                    if match and fn is not None:labels.append((int(match[1],16),fn,f.name,count))
                if fn is not None:entries.append((fn,f.name,start,count))
                con.executemany('INSERT INTO functions VALUES (?,?,?,?)',entries)
                con.executemany('INSERT INTO labels VALUES (?,?,?,?)',labels)
            con.executescript('CREATE INDEX ins_target ON instructions(target);CREATE INDEX ins_imm ON instructions(immediate);CREATE INDEX ins_mnem ON instructions(mnemonic);CREATE INDEX labels_addr ON labels(address);')
            con.executemany('INSERT INTO meta VALUES (?,?)',[('sha1',digest),('source',str(dol_path)),('translation',translation.strip())]); con.commit()
        finally:con.close()
        # Publish complete generations only; retain old output until new build succeeds.
        dest=work/'generated'; backup=work/'generated.previous'
        if backup.exists():shutil.rmtree(backup)
        if dest.exists():dest.rename(backup)
        try:
            gen.rename(dest); db.replace(work/'engine.sqlite')
        except Exception:
            if dest.exists():shutil.rmtree(dest)
            if backup.exists():backup.rename(dest)
            raise
        if backup.exists():shutil.rmtree(backup)
    progress('Ready. Read-only local index created.')

def query(work,mode,value,limit=1000):
    work=pathlib.Path(work); db=work/'engine.sqlite'
    if not db.exists():raise ValueError('Build the index first.')
    con=sqlite3.connect(db); con.row_factory=sqlite3.Row
    try:
        if mode=='Address':
            a=hexnum(value); rows=con.execute('SELECT * FROM instructions WHERE address BETWEEN ? AND ? ORDER BY address',(max(0,a-32),a+64))
        elif mode=='Callers':rows=con.execute("SELECT * FROM instructions WHERE target=? AND kind='call' ORDER BY address LIMIT ?",(hexnum(value),limit))
        elif mode=='Branches':rows=con.execute('SELECT * FROM instructions WHERE target=? ORDER BY address LIMIT ?',(hexnum(value),limit))
        elif mode=='Offset':rows=con.execute("SELECT * FROM instructions WHERE immediate=? AND mnemonic IN ('lwz','lwzu','lbz','lbzu','lhz','lhzu','lha','lhau','stw','stwu','stb','stbu','sth','sthu','lfs','lfsu','stfs','stfsu','lfd','stfd') ORDER BY address LIMIT ?",(hexnum(value)&65535,limit))
        elif mode=='Immediate':rows=con.execute('SELECT * FROM instructions WHERE immediate=? ORDER BY address LIMIT ?',(hexnum(value)&65535,limit))
        elif mode=='Mnemonic':rows=con.execute('SELECT * FROM instructions WHERE mnemonic=? ORDER BY address LIMIT ?',(value.strip(),limit))
        elif mode=='Functions':rows=con.execute('SELECT * FROM functions WHERE address=?',(hexnum(value),))
        else:raise ValueError('Unknown search mode')
        return [dict(r) for r in rows]
    finally:con.close()

def source_for(work,address):
    work=pathlib.Path(work); con=sqlite3.connect(work/'engine.sqlite')
    try:
        rows=con.execute('SELECT DISTINCT f.address,f.file,f.start_line,f.end_line,l.line FROM labels l JOIN functions f ON f.address=l.function WHERE l.address=? ORDER BY f.address',(address,)).fetchall()
        if not rows:rows=con.execute('SELECT address,file,start_line,end_line,start_line FROM functions WHERE address=?',(address,)).fetchall()
    finally:con.close()
    out=[]
    for a,f,s,e,hit in rows[:12]:
        from itertools import islice
        lo=max(s,hit-80); hi=min(e,hit+160)
        with (work/'generated'/f).open(encoding='utf-8') as stream:
            lines=list(islice(stream,lo-1,hi))
        out.append(f'Function 0x{a:08X} · {f}:{s}–{e} · selected line {hit}\n'+''.join(lines)+ ('\n[Excerpt; full function in generated folder]' if lo>s or hi<e else ''))
    if len(rows)>12:out.append(f'[Showing 12 of {len(rows)} candidate function memberships]')
    return '\n\n'.join(out) or 'No generated function label at this address; inspect nearby instructions.'

def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    root=tk.Tk();root.title('Continuo | Engine Research');root.geometry('1120x740');root.minsize(760,480)
    style=ttk.Style(root);style.theme_use('clam');style.configure('.',font=('Segoe UI',10));
    path=tk.StringVar();work=tk.StringVar(value=str(pathlib.Path(os.environ['LOCALAPPDATA'])/'Continuo'/'EngineResearch' if os.environ.get('LOCALAPPDATA') else ROOT/'local_index'));status=tk.StringVar(value='Select the US main.dol to build your local index.');mode=tk.StringVar(value='Offset');value=tk.StringVar(value='460C');q=queue.Queue()
    top=ttk.Frame(root,padding=12);top.pack(fill='x');ttk.Label(top,text='Engine Research',font=('Segoe UI',20,'bold')).pack(anchor='w');ttk.Label(top,text='Read-only PowerPC and generated C explorer • NTSC-U').pack(anchor='w',pady=(0,8))
    def picker():
        p=filedialog.askopenfilename(filetypes=[('Wii executable','*.dol'),('All files','*.*')]);
        if p:path.set(p)
    busy=False; inputs=[]
    for title,var,button,cmd in [('DOL',path,'Browse',picker),('Index folder',work,'Browse',lambda: work.set(filedialog.askdirectory() or work.get()))]:
        r=ttk.Frame(top);r.pack(fill='x',pady=3);ttk.Label(r,text=title,width=13).pack(side='left');field=ttk.Entry(r,textvariable=var);field.pack(side='left',fill='x',expand=True);browse=ttk.Button(r,text=button,command=cmd);browse.pack(side='left',padx=5);inputs.extend([field,browse])
    def launch():
        nonlocal busy
        if busy:return
        if not path.get():messagebox.showinfo('DOL','Choose main.dol first.');return
        busy=True;buildbtn.state(['disabled']);searchbtn.state(['disabled']);p,w=path.get(),work.get();status.set('Checking DOL and starting build…');bar.start(12);tree.delete(*tree.get_children());text.delete('1.0','end')
        for widget in inputs:widget.state(['disabled'])
        def task():
            try:build(p,w,lambda msg:q.put(('status',msg)));q.put(('done','Index ready.'))
            except Exception as e:
                try:
                    lp=pathlib.Path(w);lp.mkdir(parents=True,exist_ok=True);(lp/'engine_build_error.log').write_text(traceback.format_exc(),encoding='utf-8')
                except OSError:pass
                q.put(('error',str(e)))
        threading.Thread(target=task,daemon=True).start()
    buildbtn=ttk.Button(top,text='Build local index',command=launch);buildbtn.pack(anchor='w',pady=5)
    ttk.Label(top,textvariable=status,wraplength=700,foreground='#245581').pack(fill='x',anchor='w')
    bar=ttk.Progressbar(top,mode='indeterminate');bar.pack(fill='x',pady=3)
    row=ttk.Frame(root,padding=(12,0));row.pack(fill='x');ttk.Combobox(row,state='readonly',textvariable=mode,values=['Offset','Address','Callers','Branches','Immediate','Mnemonic','Functions'],width=14).pack(side='left');entry=ttk.Entry(row,textvariable=value,width=24);entry.pack(side='left',padx=6)
    split=ttk.Panedwindow(root,orient='vertical');split.pack(fill='both',expand=True,padx=12,pady=8)
    f=ttk.Frame(split);split.add(f,weight=1);cols=('address','word','mnemonic','registers','immediate','target');tree=ttk.Treeview(f,columns=cols,show='headings');
    for col in cols:tree.heading(col,text=col.title());tree.column(col,width=120,stretch=True)
    scroll=ttk.Scrollbar(f,command=tree.yview);tree.configure(yscrollcommand=scroll.set);scroll.pack(side='right',fill='y');tree.pack(fill='both',expand=True)
    g=ttk.Frame(split);split.add(g,weight=2);text=tk.Text(g,wrap='none',font=('Consolas',10),background='#111c28',foreground='#dbe5ef');ys=ttk.Scrollbar(g,command=text.yview);xs=ttk.Scrollbar(g,orient='horizontal',command=text.xview);text.configure(yscrollcommand=ys.set,xscrollcommand=xs.set);ys.pack(side='right',fill='y');xs.pack(side='bottom',fill='x');text.pack(fill='both',expand=True)
    def search():
        if busy:return
        try:
            rows=query(work.get(),mode.get(),value.get());tree.delete(*tree.get_children())
            for i,r in enumerate(rows):
                fmt=lambda v: '' if v is None else f'{v:08X}'
                tree.insert('', 'end',iid=str(i),values=(fmt(r['address']),fmt(r.get('word')),r.get('mnemonic','function'),f"r{r['rd']} / r{r['ra']} / r{r['rb']}" if 'rd' in r else r.get('file',''),fmt(r.get('immediate')),fmt(r.get('target'))))
            status.set(f'{len(rows)} results (max 1,000). Select a row to inspect its generated C.')
            if rows:tree.selection_set('0');tree.focus('0');selected()
            else:text.delete('1.0','end');text.insert('1.0','No matches. Try another search.')
        except Exception as e:messagebox.showerror('Search',str(e))
    searchbtn=ttk.Button(row,text='Search',command=search);searchbtn.pack(side='left');entry.bind('<Return>',lambda e:search())
    def selected(event=None):
        if not tree.selection():return
        try:out=source_for(work.get(),hexnum(str(tree.item(tree.selection()[0],'values')[0])));text.delete('1.0','end');text.insert('1.0',out)
        except Exception as e:status.set(str(e))
    tree.bind('<<TreeviewSelect>>',selected)
    poll_id=None
    def poll():
        nonlocal busy,poll_id
        try:
            while True:
                kind,msg=q.get_nowait();status.set(msg)
                if kind!='status':
                    busy=False;bar.stop();buildbtn.state(['!disabled']);searchbtn.state(['!disabled'])
                    for widget in inputs:widget.state(['!disabled'])
                if kind=='error':
                    text.delete('1.0','end');text.insert('1.0',msg);messagebox.showerror('Index build failed',msg)
                elif kind=='done':search()
        except queue.Empty:pass
        poll_id=root.after(100,poll)
    def close():
        if busy:
            messagebox.showinfo('Index build','An index is being built. Close after the build finishes.');return
        if poll_id is not None:root.after_cancel(poll_id)
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    poll_id=root.after(100,poll);root.mainloop()

def main():
    p=argparse.ArgumentParser();p.add_argument('--build');p.add_argument('--work',default=str(pathlib.Path(os.environ['LOCALAPPDATA'])/'Continuo'/'EngineResearch' if os.environ.get('LOCALAPPDATA') else ROOT/'local_index'));p.add_argument('--search',nargs=2,metavar=('MODE','VALUE'));a=p.parse_args()
    if a.build:build(a.build,a.work)
    elif a.search:print(json.dumps(query(a.work,*a.search),indent=2))
    else:gui()
if __name__=='__main__':main()
