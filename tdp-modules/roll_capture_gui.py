"""Roll research V9. Experimental effect script HP operand and resource controls."""
import sys, pathlib, time, datetime, json, threading, tkinter as tk
from tkinter import ttk
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent.parent))
from roll_capture_memory import sample, Reject
from roll_resource_control import RollControls
from roll_heal_trace import HealTrace
from roll_heal_selector import HealSelector, RATES, OFFSET

def roll_targets(snapshot, selected=''):
    """Retain an explicit live Roll selection, otherwise pick an active Roll."""
    actors = [a for a in (snapshot or {}).get('actors', [])
              if a['character_id'] == 19 and a['hp'] > 0]
    slots = tuple(a['slot'] for a in actors)
    if selected in slots:
        return slots, selected
    active = next((a['slot'] for a in actors if a.get('point_flag') == 1), '')
    return slots, active or (slots[0] if slots else '')

PHASES=('Baseline','Self heal','Robot pickup','Human pickup','Broom charge / spend','Puddle cleanup')

def changes(previous, current):
    if not previous or (previous['director'],previous['mode'])!=(current['director'],current['mode']):return []
    prior={(a['slot'],a['base'],a['character_id']):a for a in previous['actors']}
    out=[]
    for a in current['actors']:
        old=prior.get((a['slot'],a['base'],a['character_id']))
        if not old:continue
        delta={k:[old[k],a[k]] for k in ('hp','hp_pool','red_hp','meter','action') if old[k]!=a[k]}
        for k,v in a.get('roll',{}).items():
            if old.get('roll',{}).get(k)!=v:delta[k]=[old.get('roll',{}).get(k),v]
        if delta:out.append(dict(slot=a['slot'],cid=a['character_id'],changes=delta))
    return out

class Panel:
    def __init__(self,root):
        self.prepared_identity=None;self.ready=tk.StringVar(value="NOT READY — waiting for Roll");self.applied_rate=tk.StringVar(value="Applied rate: 100% (native)");self.heal_selector=None;self.heal_status=tk.StringVar(value="Native rate • 100%");self.heal_buttons=[];self.heal_trace=HealTrace();self.fast=tk.BooleanVar(value=True);self.heal_summary=tk.StringVar(value='No healing event captured yet');self.root=root;self.io=None;self.closed=False;self.attaching=False;self.attach_result=None;self.stop=threading.Event();self.record=True;self.phase='Baseline';self.last=None;self.count=0;self.errors=0;self.last_error=None;self.gaps=0;self.deadline=None;self.controls=None;self.selected=tk.StringVar(value="");self.target_label=tk.StringVar(value="Waiting for Roll");self.hold=tk.BooleanVar(value=False);self.control_status=tk.StringVar(value="No modifiers active")
        out=pathlib.Path(__file__).resolve().parent/'research_logs';out.mkdir(exist_ok=True);self.path=out/('roll_research_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.jsonl');self.file=self.path.open('x',encoding='utf8',buffering=1)
        self.status=tk.StringVar(value='Start Dolphin and enter a match with Roll.');self.stats=tk.StringVar();self.phase_var=tk.StringVar(value=self.phase);self.top=tk.BooleanVar(value=True)
        root.title('Continuo | Roll Research V9');root.geometry('1050x820');root.attributes('-topmost',True)
        frame=ttk.Frame(root,padding=12);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Roll / Healing, Charge & Puddles',font=('Segoe UI',17,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Experimental effect script HP operand • validated charge and puddle controls').pack(anchor='w')
        row=ttk.Frame(frame);row.pack(fill='x',pady=7);ttk.Button(row,text='Connect',command=self.connect).pack(side='left');ttk.Checkbutton(row,text='Always on top',variable=self.top,command=lambda:root.attributes('-topmost',self.top.get())).pack(side='left',padx=8);ttk.Button(row,text='Start / resume',command=lambda:self.set_record(True)).pack(side='left');ttk.Button(row,text='Stop recording',command=lambda:self.set_record(False)).pack(side='left',padx=5)
        ttk.Label(frame,text='Mark experiment (then play normally):').pack(anchor='w');row=ttk.Frame(frame);row.pack(fill='x',pady=4)
        for p in PHASES:ttk.Button(row,text=p,command=lambda p=p:self.mark(p)).pack(side='left',padx=1,expand=True,fill='x')
        ttk.Label(frame,textvariable=self.phase_var).pack(anchor='w')
        ttk.Checkbutton(frame,text='Fast capture during healing super (5 ms target)',variable=self.fast).pack(anchor='w')
        ttk.Label(frame,textvariable=self.heal_summary,wraplength=980).pack(anchor='w')
        cols=('slot','hp','red','meter','action','power','puddles','adjust','pooladj','expand');self.tree=ttk.Treeview(frame,columns=cols,show='headings',height=4)
        for c,h,w in zip(cols,('Fighter','HP / max','Red HP','Meter','Action','Broom','Puddles','HP Δ request','Pool Δ request','Expand pool'),(100,120,70,70,65,75,65,100,100,80)):
            self.tree.heading(c,text=h);self.tree.column(c,width=w,anchor='center')
        self.tree.pack(fill='x',pady=8)
        tools=ttk.LabelFrame(frame,text='Experimental resource controls',padding=8);tools.pack(fill='x',pady=5)
        row=ttk.Frame(tools);row.pack(fill='x');ttk.Label(row,text='Roll slot:').pack(side='left');self.target_box=ttk.Combobox(row,textvariable=self.selected,values=(),state='disabled',width=10);self.target_box.pack(side='left',padx=4);ttk.Label(row,textvariable=self.target_label).pack(side='left',padx=4);self.target_box.bind('<<ComboboxSelected>>',lambda e:self.refresh_target(self.last))
        ttk.Checkbutton(row,text='Maintain selected resource at idle',variable=self.hold).pack(side='left',padx=6)
        ttk.Button(row,text='Stop all writes',command=self.stop_writes).pack(side='right')
        row=ttk.Frame(tools);row.pack(fill='x',pady=4);ttk.Label(row,text='Broom:').pack(side='left');self.write_buttons=[];b=ttk.Button(row,text='Charge broom',command=lambda:self.request('charge',1),state='disabled');b.pack(side='left',padx=4);self.write_buttons.append(b);b=ttk.Button(row,text='Clear charge',command=lambda:self.request('charge',0),state='disabled');b.pack(side='left');self.write_buttons.append(b)
        row=ttk.Frame(tools);row.pack(fill='x');ttk.Label(row,text='Puddles absorbed:').pack(side='left')
        for n in range(6):
            b=ttk.Button(row,text=str(n),width=5,command=lambda n=n:self.request('puddles',n),state='disabled');b.pack(side='left',padx=2);self.write_buttons.append(b)
        ttk.Label(tools,textvariable=self.control_status,wraplength=850).pack(anchor='w',pady=3)
        heals=ttk.LabelFrame(frame,text='Roll Down Time • Native healing rate (experiment)',padding=8);heals.pack(fill='x',pady=5)
        row=ttk.Frame(heals);row.pack(fill='x')
        for percent in RATES:
            b=ttk.Button(row,text=f'{percent}% ({120*percent//100} HP/tick est.)',command=lambda percent=percent:self.heal_request(percent),state='disabled');b.pack(side='left',padx=2);self.heal_buttons.append(b)
        ttk.Label(heals,textvariable=self.heal_status,wraplength=980).pack(anchor='w')
        ttk.Label(heals,textvariable=self.applied_rate,font=('Segoe UI',10,'bold')).pack(anchor='w')
        self.ready_label=tk.Label(heals,textvariable=self.ready,font=('Segoe UI',12,'bold'),anchor='w',bg='#FDE9B5',fg='#553900',padx=8,pady=6);self.ready_label.pack(fill='x',pady=3)
        ttk.Label(heals,text='Applies to next native heal. Duration unchanged; a shared effect script may affect both Rolls.').pack(anchor='w')
        ttk.Label(frame,textvariable=self.status,wraplength=780).pack(anchor='w');ttk.Label(frame,textvariable=self.stats).pack(anchor='w');ttk.Label(frame,text='Log: '+str(self.path),wraplength=780).pack(anchor='w',pady=5)
        self.emit('header',schema=9,game='STKE08',sample_target_hz=50,clock='host_monotonic_not_game_frame',fields={'power_flags':'actor+0x4600','puddle_stacks':'actor+0x4604','hp':'actor+0x28','hp_pool':'actor+0x2C','hp_adjust':'actor+0x30 signed','pool_adjust':'actor+0x34 signed','pool_expand':'actor+0x38','damage_accumulator':'actor+0x44','flags_0080':'actor+0x80'})
        root.protocol('WM_DELETE_WINDOW',self.close);root.after(20,self.poll);root.after(100,self.connect)
    def emit(self,kind,**kw):self.file.write(json.dumps(dict(kind=kind,**kw),separators=(',',':'))+'\n')
    def connect(self):
        if self.attaching or self.io:return
        self.attaching=True;self.deadline=time.monotonic()+15;self.stop.clear();self.status.set('Connecting to Dolphin…')
        def attach():
            try:
                from tvcgui.platform import dolphin as io
                if not io.hook(stop_event=self.stop):raise RuntimeError('Connection cancelled')
                self.attach_result=(io,None)
            except Exception as e:self.attach_result=(None,str(e))
        threading.Thread(target=attach,daemon=True).start()
    def heal_request(self,percent):
        try:
            if not self.heal_selector or not self.last:raise Reject('Waiting for live Roll sample')
            self.heal_selector.request(self.last,percent);self.heal_status.set(self.heal_selector.status);self.update_ready()
        except Exception as e:self.heal_status.set(str(e))
    def update_ready(self):
        msg=self.heal_selector.readiness() if self.heal_selector else "NOT READY — waiting for Roll"
        self.ready.set(msg);self.ready_label.configure(bg="#C9EFD6" if msg.startswith("READY") else "#FDE9B5",fg="#154A29" if msg.startswith("READY") else "#553900")
    def stop_writes(self):
        if self.controls:self.controls.stop();self.control_status.set(self.controls.status)
        if self.heal_selector:
            self.heal_selector.stop(self.last);self.heal_status.set(self.heal_selector.status);self.update_ready()
    def refresh_target(self,s):
        slots,target=roll_targets(s,self.selected.get())
        if s is not None:
            previous=self.selected.get()
            if previous!=target:
                self.selected.set(target)
                self.emit('roll_target_selected',previous=previous,slot=target,available=slots)
        self.target_box.configure(values=slots,state='readonly' if len(slots)>1 else 'disabled')
        actor=next((a for a in (s or {}).get('actors',[]) if a['slot']==target),None)
        self.target_label.set(('Roll • '+('Active' if actor.get('point_flag')==1 else 'Tag in to apply')) if actor else 'Waiting for Roll')
        enabled=bool(actor and self.controls and not self.controls.locked)
        for b in self.write_buttons:b.configure(state='normal' if enabled else 'disabled')
        for b in self.heal_buttons:b.configure(state='normal' if actor and self.heal_selector and not self.heal_selector.locked else 'disabled')
        return target
    def request(self,kind,value):
        try:
            if not self.controls or not self.last:
                self.emit('roll_request_rejected',slot=self.selected.get(),resource=kind,value=value,reason='Waiting for live Roll sample');raise Reject('Waiting for live Roll sample')
            target=self.refresh_target(self.last);self.controls.request(self.last,target,kind,value,self.hold.get());self.control_status.set(self.controls.status)
        except Exception as e:self.control_status.set(str(e))
    def set_record(self,value):
        self.record=value;self.last=None;self.heal_trace.reset();self.emit('recording',enabled=value,phase=self.phase,host_monotonic_ns=time.monotonic_ns());self.stats.set('Recording' if value else 'Recording stopped')
    def mark(self,phase):
        self.phase=phase;self.phase_var.set('Experiment: '+phase);self.emit('marker',label=phase,host_monotonic_ns=time.monotonic_ns());self.record=True
    def poll(self):
        if self.closed:return
        try:
            if self.attaching and self.deadline and time.monotonic()>self.deadline:self.stop.set()
            if self.attach_result is not None:
                self.io,err=self.attach_result;self.attach_result=None;self.attaching=False;self.status.set(err or 'Connected; waiting for Roll')
                if self.io:
                    self.controls=RollControls(self.io.rbytes,self.io.wd32,self.emit)
                    self.heal_selector=HealSelector(self.io.rbytes,self.io.wd32,self.emit)
            if not self.io:return
            if not self.io.prime_mem2_latch():raise Reject('Waiting for fighter memory latch')
            s=sample(self.io.rbytes,require_training=False,include_standard=True);d=changes(self.last,s)
            if self.record:
                operand=None
                if self.heal_selector and self.heal_selector.base is not None and not self.heal_selector.locked:
                    raw=self.io.rbytes(self.heal_selector.base+OFFSET,4)
                    if raw is not None and len(raw)==4:operand=int.from_bytes(raw,'big')
                self.emit('sample',phase=self.phase,heal_rate_percent=self.heal_selector.rate if self.heal_selector and not self.heal_selector.locked else None,heal_effect_operand_hp=operand,**s);self.count+=1
                if d:self.emit('transition',phase=self.phase,host_monotonic_ns=s['host_monotonic_ns'],changes=d)
            self.last=s;self.last_error=None;self.refresh_target(s)
            for e in self.heal_trace.tick(s):
                if self.record:self.emit('heal_event',phase=self.phase,heal_rate_percent=self.heal_selector.rate if self.heal_selector and not self.heal_selector.locked else None,**e)
                if e['net_hp']>0 and e['character_id']==19:self.heal_summary.set(f"Last heal (operand {self.heal_selector.rate if self.heal_selector else 100}%): {e['slot']}: +{e['net_hp']:,} HP over {e['duration_ms']:.0f} ms; HP adjustment samples: {dict(e['adjust_samples']) or 'not observed'}")
            if self.heal_selector:
                ident=self.heal_selector.identity(s)
                if ident!=self.prepared_identity and any(a['character_id']==19 for a in s['actors']):
                    self.heal_selector.prepare(s);self.prepared_identity=ident
                self.heal_selector.tick(s);self.heal_status.set(self.heal_selector.status);self.update_ready()
                self.applied_rate.set("Applied rate: uncertain — restart game" if self.heal_selector.locked else f"Applied rate: {self.heal_selector.rate}% ({120*self.heal_selector.rate//100} HP/tick expected)")
            if self.controls:
                old_status=self.controls.status;self.controls.tick(s)
                if self.controls.status!=old_status:self.control_status.set(self.controls.status)
            for a in s['actors']:
                slot=a['slot'];r=a.get('roll',{});values=(slot+' '+a['name'],f"{a['hp']:,} / {a['hp_max']:,}",a['red_hp'],a['meter'],f"0x{a['action']:X}",(('Charged' if r['charged'] else 'Spent' if r['power_flags']&2 else 'Normal')+f" ({r['power_flags']:X})") if r else '—',r.get('puddle_stacks_raw','—'),a['health_native']['hp_adjust'],a['health_native']['pool_adjust'],a['health_native']['pool_expand'])
                if self.tree.exists(slot):self.tree.item(slot,values=values)
                else:self.tree.insert('','end',iid=slot,values=values)
            slots={a['slot'] for a in s['actors']}
            for slot in self.tree.get_children():
                if slot not in slots:self.tree.delete(slot)
            self.status.set('Connected • '+('recording' if self.record else 'readout only'));self.stats.set(f'Samples: {self.count} | Rejected reads: {self.errors}')
        except Exception as e:
            self.errors+=1;self.last=None;self.heal_trace.reset();self.refresh_target(None)
            if self.heal_selector and self.heal_selector.context is not None and str(e) not in ('fighter/action changed during read',):
                self.heal_selector.invalidate(str(e));self.heal_status.set(self.heal_selector.status);self.prepared_identity=None;self.update_ready()
            if self.controls and self.controls.jobs:
                self.controls.gap(str(e));self.control_status.set(self.controls.status)
            if str(e)!=self.last_error:
                if self.record:self.emit('sample_gap',phase=self.phase,reason=str(e),host_monotonic_ns=time.monotonic_ns())
                self.status.set(str(e));self.last_error=str(e)
        finally:
            if not self.closed:
                fast=self.fast.get() and self.last and any(a['character_id']==19 and a['action']==0x160 for a in self.last['actors'])
                self.root.after(5 if fast else 20,self.poll)
    def close(self):
        if self.heal_selector and not self.heal_selector.stop(self.last,immediate=True):
            from tkinter import messagebox
            if not messagebox.askyesno('Restore not verified','The native healing operand could not be restored. Stand idle and try again, or close and restart the game before using other tools. Close anyway?',parent=self.root):return
        self.closed=True;self.stop_writes();self.stop.set();self.emit('close',samples=self.count,rejected=self.errors);self.file.close();self.root.destroy()
if __name__=='__main__':
    root=tk.Tk();Panel(root);root.mainloop()
