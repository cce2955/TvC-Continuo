"""Single read-only inspector on the shared Tk host, no worker or writes."""
import json
import csv
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tvcgui.core.constants import CHAR_NAMES
from tvcgui.engine.snapshot import AtlasReader, SLOT_ADDR, SnapshotError
from tvcgui.engine.fields import ATLAS_VERSION
from tvcgui.engine import capture

_window = None
BG='#0E1728'; FG='#E2E8F0'; MUTED='#94A3B8'; ACCENT='#67E8F9'

class Inspector:
    def __init__(self, win, reader):
        self.win, self.reader = win, reader
        self.last = None; self.job = None; self.closed = False
        self.capture = None; self.next_fence = 0; self.next_manual = 0
        win.title('Atlas Engine Inspector — A3.1'); win.geometry('940x790'); win.minsize(730,620); win.configure(bg=BG)
        top=tk.Frame(win,bg=BG,padx=14,pady=10); top.pack(fill='x')
        tk.Label(top,text='Atlas Engine Inspector',font=('Segoe UI',18,'bold'),bg=BG,fg=FG).pack(anchor='w')
        tk.Label(top,text=f'V{ATLAS_VERSION}  •  Read-only  •  Static interpretation / live observations',bg=BG,fg=MUTED).pack(anchor='w')
        bar=tk.Frame(top,bg=BG); bar.pack(fill='x',pady=(10,0))
        self.slot=tk.StringVar(master=win,value='P1-C1'); self.live=tk.BooleanVar(master=win,value=True)
        for slot in SLOT_ADDR:
            tk.Radiobutton(bar,text=slot,variable=self.slot,value=slot,indicatoron=False,command=self.change_slot,padx=8).pack(side='left',padx=2)
        tk.Checkbutton(bar,text='Live (5 Hz)',variable=self.live,command=self.toggle_live,bg=BG,fg=FG,selectcolor=BG,activebackground=BG,activeforeground=FG).pack(side='left',padx=8)
        ttk.Button(bar,text='Sample once',command=self.sample).pack(side='left',padx=3)
        self.copy=ttk.Button(bar,text='Copy JSON',command=self.copy_json,state='disabled'); self.copy.pack(side='right')
        self.status=tk.StringVar(master=win,value='Waiting for battle...')
        tk.Label(top,textvariable=self.status,bg=BG,fg=ACCENT,anchor='w',wraplength=760,justify='left').pack(fill='x',pady=(10,0))
        self.summary=tk.StringVar(master=win,value='No sample')
        tk.Label(top,textvariable=self.summary,bg=BG,fg=FG,font=('Segoe UI',12,'bold'),anchor='w').pack(fill='x',pady=(5,0))
        controls=tk.Frame(top,bg=BG); controls.pack(fill='x',pady=(8,0))
        self.record_button=ttk.Button(controls,text='Start 60 Hz capture',command=self.toggle_capture); self.record_button.pack(side='left')
        self.export_button=ttk.Button(controls,text='Export capture',command=self.export_capture,state='disabled'); self.export_button.pack(side='left',padx=5)
        self.follow=tk.BooleanVar(master=win,value=False)
        self.follow_button=tk.Checkbutton(controls,text='Follow team point',variable=self.follow,bg=BG,fg=FG,selectcolor=BG,activebackground=BG,activeforeground=FG)
        self.follow_button.pack(side='left',padx=8)
        self.stats=tk.StringVar(master=win,value='Capture idle • no high-frequency Atlas work')
        tk.Label(top,textvariable=self.stats,bg=BG,fg=ACCENT,anchor='w',wraplength=850,justify='left').pack(fill='x',pady=(6,0))
        self.timeline=tk.Canvas(win,height=62,bg='#172235',highlightthickness=0); self.timeline.pack(fill='x',padx=14,pady=(0,5))
        style=ttk.Style(win)
        style.configure('Atlas.Treeview',background='#172235',fieldbackground='#172235',foreground=FG,rowheight=23)
        style.configure('Atlas.Treeview.Heading',background='#24334A',foreground=FG)
        style.map('Atlas.Treeview',background=[('selected','#31557A')],foreground=[('selected','#FFFFFF')])
        notebook=ttk.Notebook(win); notebook.pack(fill='both',expand=True,padx=14,pady=(0,8))
        self.events=self.tree(notebook,'Capture events',('Time (s)','Observation','Details'),(90,220,470))
        self.packet=self.tree(notebook,'Collision',('Field','Value'),(270,430))
        self.clock=self.tree(notebook,'Clocks',('Field','Value'),(270,430))
        self.ledger=self.tree(notebook,'Repeat ledger',('Slot','Kind','Key','Count','Elapsed','Repeat gate'),(44,55,90,65,85,265))
        tk.Label(win,text='Native clock units ≠ gameplay frames. Registrations ≠ damage. No shape eligibility or DOL hash verified live.',bg=BG,fg=MUTED,wraplength=740,justify='left').pack(fill='x',padx=14,pady=(0,10))
        win.protocol('WM_DELETE_WINDOW', self.close)
        win.bind('<Destroy>',self.on_destroy,add='+')
        self.tick()

    def tree(self, notebook,title,columns,widths):
        frame=ttk.Frame(notebook); notebook.add(frame,text=title)
        tree=ttk.Treeview(frame,columns=columns,show='headings',style='Atlas.Treeview'); scroll=ttk.Scrollbar(frame,orient='vertical',command=tree.yview); tree.configure(yscrollcommand=scroll.set)
        for col,w in zip(columns,widths): tree.heading(col,text=col); tree.column(col,width=w,minwidth=35,stretch=col==columns[-1])
        tree.pack(side='left',fill='both',expand=True); scroll.pack(side='right',fill='y'); return tree

    def rows(self,tree,values):
        # Update rows in place to preserve scrolling and selection across refreshes.
        old=tree.get_children()
        for i,row in enumerate(values):
            if i<len(old):
                if tuple(map(str,tree.item(old[i],'values'))) != tuple(map(str,row)): tree.item(old[i],values=row)
            else: tree.insert('','end',values=row)
        for key in old[len(values):]: tree.delete(key)

    def clear(self,message):
        self.last=None; self.copy.configure(state='disabled'); self.status.set(message); self.summary.set('No validated sample')
        for tree in (self.packet,self.clock,self.ledger): self.rows(tree,[])

    def sample(self):
        if self.capture and self.capture.running:
            self.status.set('Capture uses shared sampler; stop capture for manual reads')
            return
        try: snap=self.reader.sample(self.slot.get())
        except SnapshotError as e: self.clear(str(e)); return
        except Exception as e: self.clear(f'Read unavailable: {type(e).__name__}'); return
        self.show_snapshot(snap)

    def show_snapshot(self,snap):
        self.last=snap; self.copy.configure(state='normal')
        p=snap.collision; hx=lambda v:f'0x{v:08X}'; fmt=lambda v:f'{v:.4g}'
        self.status.set(('Live' if self.live.get() else 'Manual sample')+' • STKE08 / layout checked; DOL hash unverified; non-atomic')
        self.summary.set(f'{snap.slot} · {CHAR_NAMES[snap.character_id]} · {hx(snap.base)} · {p.phase}')
        self.rows(self.packet,[('Packet address',hx(snap.base+0x224)),('Flags (raw)',hx(p.flags)),('Active flag',bool(p.flags&1)),('Inhibit mask',bool(p.flags&2)),('Activation suppression mask',bool(p.flags&4)),('Activation countdown',fmt(p.delay)),('Duration remaining',fmt(p.duration)),('Geometry type',f'{p.geometry_type} ({"sphere" if p.geometry_type==1 else "line"})'),('Shape capacity',p.capacity),('Shape pointer',hx(p.shape_pointer)),('Companion pointer',hx(p.companion_pointer)),('Property A (raw)',hx(p.property_a_raw)),('Property B (raw)',hx(p.property_b_raw)),('Authored damage (raw word)',f'{hx(p.authored_damage_raw)} / unsigned {p.authored_damage_raw}'),('Aggregate registrations',p.registrations),('Aggregate limit',p.aggregate_limit),('Per-key limit',p.repeat_limit),('Repeat interval',fmt(p.repeat_interval)),('Ledger occupied keys',sum(e.key!=-1 for e in p.ledger))])
        self.rows(self.clock,[('Action raw +0x1E8',hx(snap.action_raw)),('Secondary action raw +0x1EC',hx(snap.action_secondary_raw)),('Action clock +0x1D8',fmt(snap.action_clock)),('Delta +0x1D0',fmt(snap.delta)),('Delta pointer',hx(p.delta_pointer)),('Gate +0x2118 (raw word)',hx(snap.gate_2118)),('Gate +0x211C (raw word)',hx(snap.gate_211c)),('Both gate words zero',snap.clock_gate_clear),('Interpretation','Not a verified hitstop classifier')])
        self.rows(self.ledger,[(e.index,e.kind,e.key,e.count,fmt(e.elapsed),p.repeat_gate(e)) for e in p.ledger])

    def change_slot(self):
        if self.capture and self.capture.running: self.end_capture('Slot changed')
        self.clear('Slot changed'); self.sample()
    def toggle_live(self):
        if self.live.get(): self.sample()
        elif self.last: self.status.set('Frozen observation • may be stale')
    def toggle_capture(self):
        if self.capture and self.capture.running:
            self.end_capture('Stopped by user'); return
        if self.capture and self.capture.total and not messagebox.askyesno('Replace capture?', 'Start a new capture and discard the previous in-memory recording?',parent=self.win): return
        try:
            snap=self.reader.sample(self.slot.get())
            self.capture=capture.start(snap.slot,snap.base,snap.character_id,follow_point=self.follow.get())
        except Exception as exc:
            self.status.set(f'Cannot start capture: {exc}'); return
        self.next_fence=time.monotonic()+0.2
        self.record_button.configure(text='Stop capture'); self.export_button.configure(state='normal'); self.follow_button.configure(state='disabled')
        self.stats.set('Waiting for shared combat sampler…'); self.rows(self.events,[]); self.timeline.delete('all')

    def end_capture(self,reason):
        if self.capture: capture.stop(self.capture,reason)
        self.record_button.configure(text='Start 60 Hz capture'); self.follow_button.configure(state='normal')
        if self.capture: self.stats.set(f'{reason} • {self.capture.total} total samples; rolling samples and full-session summaries available')

    def capture_tick(self,now):
        # Reuse the existing 5 Hz fenced reader as a scene/actor guard, never as
        # the high-frequency source. Samples between fences remain non-atomic.
        if now>=self.next_fence:
            self.next_fence=now+0.2
            try:
                # Copy identity under the lock, but never hold it during Dolphin reads.
                with self.capture.lock:
                    identity=(self.capture.slot,self.capture.base,self.capture.cid)
                fence=self.reader.sample(identity[0])
                if (fence.base,fence.character_id)!=identity[1:]: raise SnapshotError('Selected actor changed')
            except Exception as exc:
                self.end_capture(f'Fence failed: {exc}')
        v=self.capture.view()
        if v['last'] is not None and v['age'] is not None and v['age']<0.25 and self.capture.running:
            self.show_snapshot(v['last'])
            self.status.set('Shared sampler • periodic STKE08/actor fence • DOL hash unverified')
        elif self.capture.running:
            self.clear(v['last_error'] or v['point_status']+' • Waiting for fresh validated sample')
        else:
            self.clear(v['reason'])
        self.stats.set(f"{v['reason']} • {v['hz']:.1f} Hz observed • {v['total']} samples • {v['errors']} rejected / {v['gaps']} gaps\nShadow: {v['disagreements']}/{v['comparable']} differ (first 3 legacy descriptors) • Peak registrations: {v['peak']} • Last active raw damage: {v['last_active'].collision.authored_damage_raw if v['last_active'] else '—'}\n{v['point_status']} • Attack summaries: {v['summary_count']} (evicted: {v['summary_dropped']})")
        self.rows(self.events,[(f"{e['t']:.3f}",e['event'],e['detail']) for e in reversed(v['recent'])])
        self.draw_timeline(v['timeline'])

    def draw_timeline(self,rows):
        c=self.timeline; c.delete('all'); w=max(100,c.winfo_width()); left=100
        c.create_text(8,13,text='Packet state',fill=FG,anchor='w'); c.create_text(8,34,text='Legacy mask',fill=FG,anchor='w')
        c.create_text(8,53,text='Last 5 sec',fill=MUTED,anchor='w')
        if not rows:return
        end=rows[-1]['t']; start=end-5
        colors={'Active flag set':'#EF6666','Pending countdown':'#E2B34B','Expired marker':'#64748B','Inhibited (mask 0x2)':'#B38BE5'}
        segments=[[],[]]
        def add_segment(lane,x,width,color):
            runs=segments[lane]
            if runs and runs[-1][2]==color and x-runs[-1][1]<0.7:
                runs[-1]=(runs[-1][0],max(runs[-1][1],x+width),color)
            else:runs.append((x,x+width,color))
        for i,r in enumerate(rows):
            if r['t']<start:continue
            x=left+(r['t']-start)/5*(w-left-8)
            # Do not paint over missing observation intervals.
            width=max(1,(w-left-8)/5*min(0.025, max(0,rows[i+1]['t']-r['t']) if i+1<len(rows) else 1/60))
            add_segment(0,x,width,colors.get(r['phase'],'#34435A'))
            if r['legacy_mask'] is not None:add_segment(1,x,width,'#52C8A1' if r['legacy_mask'] else '#34435A')
        for lane,runs in enumerate(segments):
            for x1,x2,color in runs:c.create_rectangle(x1,5+lane*21,x2,21+lane*21,fill=color,outline='')
        c.create_text(left,53,text='yellow pending • red active • gray expired • purple inhibited',fill=MUTED,anchor='w')

    def export_capture(self):
        if not self.capture:return
        path=filedialog.asksaveasfilename(parent=self.win,defaultextension='.json',filetypes=[('Capture JSON','*.json'),('Sample CSV','*.csv')],initialfile='atlas_capture.json')
        if not path:return
        try:
            data=self.capture.export()
            if path.lower().endswith('.csv'):
                rows=data['samples']
                with open(path,'w',encoding='utf-8',newline='') as f:
                    if rows:
                        writer=csv.DictWriter(f,fieldnames=list(rows[0])); writer.writeheader()
                        for row in rows:writer.writerow({**row,'ledger':json.dumps(row['ledger'],separators=(',',':'))})
            else:
                with open(path,'w',encoding='utf-8') as f:json.dump(data,f,separators=(',',':'),allow_nan=False)
            self.status.set('Capture exported: '+path)
        except Exception as exc:messagebox.showerror('Export failed',str(exc),parent=self.win)

    def tick(self):
        if self.closed:return
        now=time.monotonic()
        if self.capture and self.capture.running:self.capture_tick(now)
        elif self.live.get() and now>=self.next_manual:
            self.next_manual=now+0.2; self.sample()
        self.job=self.win.after(100,self.tick)
    def copy_json(self):
        if self.last:
            self.win.clipboard_clear(); self.win.clipboard_append(json.dumps(self.last.export(),indent=2,allow_nan=False))
    def on_destroy(self,event):
        if event.widget is self.win and self.capture and self.capture.running:
            capture.stop(self.capture,'Inspector destroyed')

    def close(self):
        global _window
        self.closed=True
        if self.capture and self.capture.running:self.end_capture('Inspector closed')
        if self.job is not None:self.win.after_cancel(self.job)
        self.win.destroy(); _window=None

def open_inspector(master,hud_provider=None):
    """Called from an existing Tk window (already on the Tk host thread)."""
    global _window
    if _window is not None and _window.winfo_exists():
        _window.lift(); _window.focus_force(); return
    from tvcgui.platform import dolphin as io
    win=tk.Toplevel(master.winfo_toplevel().master or master)
    _window=win
    Inspector(win,AtlasReader(io.rbytes,lambda:bool(io.mem2_latch_info().get('latched')),hud_provider))
