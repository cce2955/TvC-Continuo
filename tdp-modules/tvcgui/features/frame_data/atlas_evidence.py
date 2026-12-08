"""On-demand Atlas evidence browser, shared by Frame Data and Cancel Lab."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tvcgui.engine.knowledge import get_knowledge, asset_for_name, parse_action, CaptureView, number, OPS

BG='#101a2a'; FG='#e2e8f0'; MUTED='#94a3b8'; ACCENT='#67e8f9'
QUEUE = '''V7.35 • Static native evidence (not live state)

+0x44D8 — script-assigned countdown state; cleared at queue consumption.
+0x44C8 — countdown used on one qualification route.
+0x1EB4 — slot-indexed threshold; compared to signed (+0x21C << 8).
+0x1EC / +0x4468 — acknowledgment invalidation / clear on consumption.

Queue selection at 0x80046948 requires read cursor != write cursor. Other eligibility routes and a slot latch can qualify a candidate; freeze does not block every route. Consumption is not action commitment.

333A: partner helper 0x80147988 (request 1, mode 1). Missing partner or positive partner +0x44B8 rejects this route. Native helper can publish +0x44AC request and +0x44A4 role changes. This does NOT identify DHC, Crossover, or general assist availability. Do not invoke the helper based on this evidence.

No verified cancel window, input mapping, jump-cancel endpoint, Variable Block debit, match scoring or rollback authority is supplied by these exports.'''

class EvidenceWindow:
    def __init__(self, win, char_name='', action=None):
        self.win=win;self.k=get_knowledge();self.capture=None
        win.title('Atlas • Move evidence A5');win.geometry('1050x730');win.minsize(760,550);win.configure(bg=BG)
        top=tk.Frame(win,bg=BG,padx=14,pady=12);top.pack(fill='x')
        tk.Label(top,text='Atlas Move Timeline',bg=BG,fg=FG,font=('Segoe UI',18,'bold')).pack(anchor='w')
        tk.Label(top,text='V7.18 / V7.35  •  Offline-verified source bytes  •  Read-only',bg=BG,fg=MUTED).pack(anchor='w')
        bar=ttk.Frame(top);bar.pack(fill='x',pady=(9,0));self.asset=tk.StringVar(master=win,value=asset_for_name(char_name));self.action=tk.StringVar(master=win,value=f'0x{action:04X}' if type(action) is int and 0<=action<=0xffff else '')
        self.asset_box=ttk.Combobox(bar,textvariable=self.asset,values=sorted(self.k.assets),state='readonly',width=27);self.asset_box.pack(side='left')
        ttk.Label(bar,text='Action ID').pack(side='left',padx=(10,4));entry=ttk.Entry(bar,textvariable=self.action,width=12);entry.pack(side='left');entry.bind('<Return>',lambda e:self.refresh())
        ttk.Button(bar,text='Show evidence',command=self.refresh).pack(side='left',padx=5);ttk.Button(bar,text='Import capture JSON',command=self.import_capture).pack(side='right')
        self.asset_box.bind('<<ComboboxSelected>>',lambda e:self.refresh())
        self.status=tk.StringVar(master=win);tk.Label(top,textvariable=self.status,bg=BG,fg=ACCENT,wraplength=960,justify='left').pack(anchor='w',pady=(8,0))
        self.nb=ttk.Notebook(win);self.nb.pack(fill='both',expand=True,padx=14,pady=(0,14))
        self.marker_tab=ttk.Frame(self.nb);self.nb.add(self.marker_tab,text='Move markers');self.canvas=tk.Canvas(self.marker_tab,bg='#172235',height=165,highlightthickness=0);self.canvas.pack(fill='x',padx=6,pady=6)
        self.canvas.bind('<Configure>',lambda e:self.draw())
        self.marker_tree=self.table(self.marker_tab,('Threshold','Marker PC','Assignment PC','Value','Traversal scenario'),(100,120,120,100,190))
        direct_tab=ttk.Frame(self.nb);self.nb.add(direct_tab,text='Collision sites (asset-wide)');ttk.Label(direct_tab,text='V7.18 direct-site export has no root-to-site links. These are NOT attributed to the selected move.',wraplength=880).pack(anchor='w',padx=6,pady=7)
        self.direct_tree=self.table(direct_tab,('SEQ PC','Opcode','Meaning','Start','End','Init duration','Raw operands'),(92,72,180,65,65,90,260))
        runtime=ttk.Frame(self.nb);self.nb.add(runtime,text='Observed runtime');self.runtime_status=tk.StringVar(master=win,value='Import A3/A3.1 capture JSON to see observations for this asset and action.')
        ttk.Label(runtime,textvariable=self.runtime_status,wraplength=900).pack(anchor='w',padx=6,pady=6)
        self.runtime_canvas=tk.Canvas(runtime,bg='#172235',height=140,highlightthickness=0);self.runtime_canvas.pack(fill='x',padx=6,pady=4)
        self.runtime_points=[];self.runtime_canvas.bind('<Configure>',lambda e:self.draw_runtime())
        self.runtime_tree=self.table(runtime,('Record','Time / start','Clock / first','Last active','Phase / expiry','Damage','Registrations','Gate held'),(80,110,100,90,170,80,100,75))
        partner=ttk.Frame(self.nb);self.nb.add(partner,text='Partner / queue');self.partner_status=tk.StringVar(master=win);ttk.Label(partner,textvariable=self.partner_status,wraplength=900).pack(anchor='w',padx=8,pady=8)
        text=tk.Text(partner,wrap='word',bg=BG,fg=FG,padx=12,pady=12,relief='flat');text.pack(fill='both',expand=True);text.insert('1.0',QUEUE);text.configure(state='disabled')
        self.markers=[];self.refresh()
    def table(self,parent,cols,widths):
        frame=ttk.Frame(parent);frame.pack(fill='both',expand=True,padx=6,pady=6);frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        tree=ttk.Treeview(frame,columns=cols,show='headings',selectmode='browse');tree.grid(row=0,column=0,sticky='nsew')
        y=ttk.Scrollbar(frame,orient='vertical',command=tree.yview);y.grid(row=0,column=1,sticky='ns');x=ttk.Scrollbar(frame,orient='horizontal',command=tree.xview);x.grid(row=1,column=0,sticky='ew');tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        for c,w in zip(cols,widths):tree.heading(c,text=c);tree.column(c,width=w,minwidth=55,stretch=False)
        return tree
    @staticmethod
    def fill(tree,rows):
        tree.delete(*tree.get_children())
        for row in rows:tree.insert('', 'end', values=tuple('—' if v is None else v for v in row))
    def refresh(self):
        a=self.asset.get();self.markers=[];self.fill(self.marker_tree,[]);self.fill(self.direct_tree,[]);self.fill(self.runtime_tree,[]);self.partner_status.set('No selected action.');self.runtime_status.set('No selected action.');self.runtime_points=[];self.draw_runtime();self.draw()
        if a not in self.k.assets:self.status.set('Choose an asset explicitly; no verified GUI name mapping for this character.');return
        sites=self.k.direct(a);self.fill(self.direct_tree,[(f'0x{p:X}',f'{o:04X}',OPS.get(o,'Unknown'),s,e,d,str(args)) for p,o,args,s,e,d in sites])
        try:act=parse_action(self.action.get())
        except ValueError as e:self.status.set(f'{e}. Asset-wide collision sites remain available.');return
        self.markers=self.k.markers(a,act)
        self.fill(self.marker_tree,[(t,f'0x{p:X}',f'0x{q:X}',v,', '.join(sc)) for p,t,q,v,sc in self.markers]);self.draw()
        self.status.set(f'{a} | 0x{act:04X} | {len(self.markers)} distinct marker relationships | {len(sites)} asset-wide collision sites. Absence is not proof of no behavior.')
        ps=self.k.partner(a,act);self.partner_status.set('Local region association only: '+', '.join(f'333A @ 0x{p:X}, nearest root 0x{i:X} → 0x{t:X}' for p,i,t in ps) if ps else 'No local partner-transfer region for selected action in export; not proof of absence.')
        if self.capture is None:self.runtime_status.set('Import an A3/A3.1 capture to see matching observations.');return
        raw,summary=self.capture.rows(a,act);self.runtime_status.set(f'{len(raw)} retained samples / {len(summary)} episode summaries | capture gaps: {self.capture.gaps} | dropped summaries: {self.capture.dropped}. Observed bounds only; build label is not live DOL verification.')
        def fmt(v):
            n=number(v);return f'{n:.4g}' if n is not None else '—'
        rows=[]
        for r in summary:rows.append(('Episode',fmt(r.get('start_t')),fmt(r.get('first_active_clock')),fmt(r.get('last_active_clock')),fmt(r.get('expired_clock')),r.get('damage_raw'),r.get('peak_registrations'),r.get('held_gate_samples')))
        for r in raw:rows.append(('Sample',fmt(r.get('t')),fmt(r.get('action_clock')),'—',r.get('phase'),r.get('damage_raw'),r.get('registrations'),'Yes' if r.get('gate_2118') or r.get('gate_211c') else 'No'))
        self.fill(self.runtime_tree,rows)
        self.runtime_points=[(number(r.get('action_clock')),r.get('phase')) for r in raw]
        self.draw_runtime()
    def draw_runtime(self):
        c=self.runtime_canvas;c.delete('all');w=max(c.winfo_width(),350)
        c.create_text(12,12,anchor='w',fill=FG,text='Retained samples by action clock (overlaid across repetitions; no interpolation)')
        pts=[(t,p) for t,p in self.runtime_points if t is not None]
        if not pts:c.create_text(12,60,anchor='w',fill=MUTED,text='No matching raw samples. Episode summaries, if present, are listed below.');return
        lo=min(0,min(t for t,_ in pts));hi=max(lo+1,max(t for t,_ in pts));left=120;right=w-35
        lanes={'Pending countdown':(39,'#fbbf24'),'Active flag set':(61,'#fb7185'),'Expired marker':(83,'#94a3b8')}
        for label,(y,color) in lanes.items():
            c.create_text(12,y,anchor='w',fill=color,text=label.split()[0]);c.create_line(left,y,right,y,fill='#334155')
        c.create_text(12,105,anchor='w',fill=MUTED,text='Other / inactive');c.create_line(left,105,right,105,fill='#334155')
        # Pixel bucketing prevents duplicate points from creating large Tk canvas workloads.
        buckets=set()
        for t,phase in pts:
            y,color=lanes.get(str(phase),(105,'#64748b'));x=round(left+(right-left)*(t-lo)/(hi-lo));buckets.add((x,y,color))
        for x,y,color in buckets:c.create_oval(x-2,y-2,x+2,y+2,fill=color,outline='')
        c.create_text(left,126,text=f'{lo:g}',fill=MUTED);c.create_text(right,126,text=f'{hi:g}',fill=MUTED)
    def draw(self):
        c=self.canvas;c.delete('all');w=max(c.winfo_width(),300)
        c.create_text(12,13,anchor='w',fill=FG,text='Static marker thresholds — not verified gameplay frames')
        if not self.markers:c.create_text(12,65,anchor='w',fill=MUTED,text='No exported marker relationship for this selection.');return
        values=[r[1] for r in self.markers];lo=min(0,min(values));hi=max(lo+1,max(values));left=45;right=w-35
        def x(t):return left+(right-left)*(t-lo)/(hi-lo)
        c.create_line(left,115,right,115,fill=MUTED);c.create_text(left,134,text=str(lo),fill=MUTED);c.create_text(right,134,text=str(hi),fill=MUTED)
        # Group exact threshold and value rather than invent a continuous interval.
        groups={}
        for _,t,_,v,_ in self.markers:groups.setdefault(t,set()).add(v)
        for n,(t,vs) in enumerate(sorted(groups.items())):
            xx=x(t);yy=42+22*(n%3);col='#a78bfa' if vs=={999} else '#fbbf24' if vs=={0} else ACCENT
            c.create_line(xx,yy+7,xx,115,fill=col);c.create_oval(xx-4,yy-4,xx+4,yy+4,fill=col,outline='');c.create_text(xx,yy-10,text=str(t),fill=FG)
        c.create_text(12,153,anchor='w',fill=MUTED,text='Purple: 999   Gold: 0   Cyan: other / mixed. Exact rows below; no inferred intervals.')
    def import_capture(self):
        p=filedialog.askopenfilename(parent=self.win,filetypes=[('Atlas JSON','*.json')]);
        if not p:return
        try:self.capture=CaptureView.load(p)
        except (OSError,ValueError,TypeError,RecursionError) as e:messagebox.showerror('Atlas capture',str(e),parent=self.win);return
        self.refresh();self.nb.select(2)

def open_evidence(parent,char_name='',action=None):
    win=tk.Toplevel(parent)
    try:return EvidenceWindow(win,char_name,action)
    except Exception as e:
        win.destroy();messagebox.showerror('Atlas evidence',str(e),parent=parent);return None
