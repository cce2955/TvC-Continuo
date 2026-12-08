"""A6 read-only action / cancel observation window on the shared Tk host."""
import json
import time
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from tvcgui.engine import action_capture as cap
from tvcgui.engine.action_fence import check as check_fence
from tvcgui.engine.team_timing import team_view,clock_state
from tvcgui.engine.combat_evidence import correlate
from tvcgui.features.combat.move_id_map import lookup_move_name
from tvcgui.engine.snapshot import AtlasReader,SLOT_ADDR,SnapshotError
from tvcgui.core.constants import CHAR_NAMES

BG='#101a2a';FG='#e2e8f0';MUTED='#94a3b8';ACCENT='#67e8f9'
_window=None

def hx(n):return f'0x{n&0xffffffff:08X}'

def aid(n):return '—' if n is None else f'0x{n:04X}'

def move_label(n,cid):
    if n is None:return aid(n)
    try:name=lookup_move_name(n,cid)
    except Exception:name=None
    return f'{name} ({aid(n)})' if name else aid(n)

class ActionInspector:
    def __init__(self,win,reader,slot='P1-C1',source=None,target=None):
        self.win,self.reader=win,reader;self.source,self.target=source,target
        self.session=None;self.job=None;self.closed=False;self.rendered_events=None;self.fence_job=None;self.partner_notice=''
        win.title('Atlas Action Inspector — A6.6');win.geometry('1000x790');win.minsize(760,610);win.configure(bg=BG)
        top=tk.Frame(win,bg=BG,padx=14,pady=12);top.pack(fill='x')
        tk.Label(top,text='Atlas Action Inspector',font=('Segoe UI',18,'bold'),bg=BG,fg=FG).pack(anchor='w')
        tk.Label(top,text='V7.35 • Read-only • Queue selection is not action commitment',bg=BG,fg=MUTED).pack(anchor='w')
        bar=tk.Frame(top,bg=BG);bar.pack(fill='x',pady=(10,0));self.slot=tk.StringVar(master=win,value=slot if slot in SLOT_ADDR else 'P1-C1')
        self.slot_box=ttk.Combobox(bar,textvariable=self.slot,values=list(SLOT_ADDR),width=12,state='readonly');self.slot_box.pack(side='left')
        self.slot_box.bind('<<ComboboxSelected>>',self.slot_changed)
        self.record=ttk.Button(bar,text='Start capture (120 Hz target)',command=self.toggle);self.record.pack(side='left',padx=6)
        self.paired=tk.BooleanVar(master=win,value=True);self.pair_box=ttk.Checkbutton(bar,text='Record teammate',variable=self.paired);self.pair_box.pack(side='left',padx=6)
        self.record_opponents=tk.BooleanVar(master=win,value=False);self.opp_box=ttk.Checkbutton(bar,text='Record opposing team',variable=self.record_opponents);self.opp_box.pack(side='left',padx=6)
        self.export_button=ttk.Button(bar,text='Export JSON',command=self.export,state='disabled');self.export_button.pack(side='right')
        self.status=tk.StringVar(master=win,value='Ready. Start capture while in battle or training.');self.summary=tk.StringVar(master=win,value='No observation');self.route=tk.StringVar(master=win)
        for var,col in ((self.status,ACCENT),(self.summary,FG),(self.route,MUTED)):
            tk.Label(top,textvariable=var,bg=BG,fg=col,anchor='w',justify='left',wraplength=900).pack(fill='x',pady=(5,0))
        self.update_route_label()
        style=ttk.Style(win);style.configure('AtlasAction.Treeview',background='#172235',fieldbackground='#172235',foreground=FG,rowheight=24);style.configure('AtlasAction.Treeview.Heading',background='#28384b',foreground='#111827')
        self.nb=ttk.Notebook(win);self.nb.pack(fill='both',expand=True,padx=12,pady=(0,8))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Queue & qualification');self.queue=self.table(tab,('Field','Value'),(345,520))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Clocks & partner');self.raw=self.table(tab,('Field','Value'),(345,520))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Observed transitions');self.events=self.table(tab,('Time (s)','Observation','Detail'),(90,220,570))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Route summaries');self.routes=self.table(tab,('Slot / character','Observed route','Count','Source clock / frame','Freeze / queue / match'),(135,275,65,170,165))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Team observations');self.team=self.table(tab,('Slot','Field','Value'),(105,250,490))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Combat timing');self.timing=self.table(tab,('Slot','Field','Value'),(105,250,490))
        tab=ttk.Frame(self.nb);self.nb.add(tab,text='Attack evidence');self.attacks=self.table(tab,('Time (s)','Victim / lane','Observation','Direct candidate(s)'),(90,120,315,330))
        self.attack_refresh=0.0
        self.note=tk.StringVar(master=win,value='No known route passing does not establish rejection. Global latch and earlier selector state are not sampled. Host-time observations may miss game updates.')
        tk.Label(win,textvariable=self.note,bg=BG,fg=MUTED,wraplength=900,justify='left',anchor='w',padx=12,pady=8).pack(fill='x')
        win.protocol('WM_DELETE_WINDOW',self.close);win.bind('<Destroy>',self.destroyed,add='+');self.job=win.after(100,self.tick)
    def update_route_label(self):
        self.route.set(f'Cancel Lab route: {aid(self.source)} → {aid(self.target)} (fixed at start; observation only)' if self.source is not None and self.target is not None else 'General action observation • No selected cancel route')
    def slot_changed(self,_event=None):
        self.source=self.target=None;self.update_route_label();self.summary.set('Slot changed — start a new capture');self.fill(self.queue,[]);self.fill(self.raw,[])
    def table(self,parent,cols,widths):
        frame=ttk.Frame(parent);frame.pack(fill='both',expand=True);frame.rowconfigure(0,weight=1);frame.columnconfigure(0,weight=1)
        tree=ttk.Treeview(frame,columns=cols,show='headings',style='AtlasAction.Treeview');tree.grid(row=0,column=0,sticky='nsew')
        sb=ttk.Scrollbar(frame,orient='vertical',command=tree.yview);sb.grid(row=0,column=1,sticky='ns');tree.configure(yscrollcommand=sb.set)
        for c,w in zip(cols,widths):tree.heading(c,text=c);tree.column(c,width=w,minwidth=65)
        return tree
    @staticmethod
    def fill(tree,rows):
        ids=tree.get_children()
        for i,row in enumerate(rows):
            vals=tuple(str(x) for x in row)
            if i<len(ids):
                if tuple(str(x) for x in tree.item(ids[i],'values'))!=vals:tree.item(ids[i],values=vals)
            else:tree.insert('','end',values=vals)
        for item in ids[len(rows):]:tree.delete(item)
    def toggle(self):
        if self.session is not None and self.session.running:self.stop('Stopped by user');return
        if self.session is not None and self.session.total and not messagebox.askyesno('Replace capture?','Discard the previous in-memory action capture?',parent=self.win):return
        try:
            snap=self.reader.sample(self.slot.get());partner=None;opponents=[];self.partner_notice=''
            if self.paired.get():
                ps=snap.slot[:2]+('-C2' if snap.slot.endswith('-C1') else '-C1')
                try:
                    other=self.reader.sample(ps)
                    if other.base==snap.base:raise SnapshotError('Aliased partner base')
                    partner=(other.slot,other.base,other.character_id)
                except Exception as exc:self.partner_notice=f'Teammate unavailable: {exc}; single-slot recording'
            if self.record_opponents.get():
                team='P2' if snap.slot.startswith('P1') else 'P1'
                for os in (team+'-C1',team+'-C2'):
                    try:
                        other=self.reader.sample(os);opponents.append((other.slot,other.base,other.character_id))
                    except Exception as exc:self.partner_notice+=f' • {os} unavailable: {exc}'
            reader=self.reader
            self.session=cap.start(snap.slot,snap.base,snap.character_id,self.source,self.target,partner=partner,opponents=opponents,fence_check=lambda slot,base,cid:check_fence(reader,slot,base,cid))
        except Exception as exc:self.status.set(f'Cannot start: {exc}');return
        self.record.configure(text='Stop capture');self.slot_box.configure(state='disabled');self.pair_box.configure(state='disabled');self.opp_box.configure(state='disabled');self.export_button.configure(state='normal');self.status.set('Waiting for existing combat sampler…');self.summary.set('No observation');self.fill(self.queue,[]);self.fill(self.raw,[]);self.fill(self.events,[]);self.fill(self.routes,[]);self.fill(self.team,[]);self.fill(self.timing,[]);self.fill(self.attacks,[]);self.attack_refresh=0.0;self.rendered_events=None
    def stop(self,reason):
        if self.session is not None:cap.stop(self.session,reason)
        self.record.configure(text='Start capture (120 Hz target)');self.slot_box.configure(state='readonly');self.pair_box.configure(state='normal');self.opp_box.configure(state='normal');self.status.set(reason+' • Export available');self.summary.set('Stopped — last observation frozen')
    def tick(self):
        if self.closed:return
        if self.session is not None:
            v=self.session.view();other=self.session.partner;ov=other.view() if other is not None else None
            lane_views=[(self.session,v)]+([(other,ov)] if other else [])+[(child,child.view()) for child in self.session.opponents]
            if not self.session.running and self.record.cget('text')=='Stop capture':self.stop(self.session.reason)
            if self.session.running:
                now=time.monotonic();st=v['last']
                if st is not None and v['age'] is not None and v['age']<.25:self.show(st)
                else:self.summary.set('Waiting for fresh validated observation');self.fill(self.queue,[]);self.fill(self.raw,[])
                elapsed=max(.001,now-self.session.origin);counts=v['evidence']['counts']
                self.status.set(f"{v['total']} samples · {v['total']/elapsed:.1f} Hz average · {v['errors']} rejected · {v['gaps']} gaps · {counts['collapsed_queue']} collapsed-queue observations · {counts['freeze_transition']} freeze transitions"+''.join(f" • {sess.slot}: {view['total']} samples" for sess,view in lane_views[1:])+(f" • {self.partner_notice}" if self.partner_notice else '')+(f" • {v['last_error']}" if v['last_error'] else ''))
            if self.nb.index('current')==2:
                rows=[(f"{e['t']:.3f}",f"{self.session.slot} · {e['event']}",e['detail']) for e in v['recent']]
                for sess,view in lane_views[1:]:rows.extend((f"{e['t']:.3f}",f"{sess.slot} · {e['event']}",e['detail']) for e in view['recent'])
                rows=sorted(rows,key=lambda r:float(r[0]),reverse=True)[:80]
                if rows!=self.rendered_events:self.fill(self.events,rows);self.rendered_events=rows
            elif self.nb.index('current')==3:
                rows=[]
                for sess,view in lane_views:
                    if view is None:continue
                    for r in view['evidence']['routes']:
                        cid=r['character_id'];rows.append((sess.slot+' '+CHAR_NAMES.get(cid,str(cid)),move_label(r['source'],cid)+' → '+move_label(r['target'],cid),r['observations'],f"{r['min_source_clock']:.3g}–{r['max_source_clock']:.3g} / {r['min_source_frame']}–{r['max_source_frame']}",f"{r['freeze_transitions']} / {r['collapsed_queue']} / {r['retained_candidate_matches']}"))
                self.fill(self.routes,rows)
            elif self.nb.index('current')==4:
                rows=[]
                for sess,view in lane_views:
                    if view is None:continue
                    rows.append((sess.slot,'Capture state',view['reason']))
                    st=view['last']
                    if st is None:continue
                    fresh=view['age'] is not None and view['age']<.25 and view['running']
                    rows.extend((sess.slot,k,x) for k,x in [('Observation','Fresh' if fresh else 'Last recorded / stale'),('Character / action',CHAR_NAMES.get(st.character_id,str(st.character_id))+' / '+move_label(st.action,st.character_id)),('Point marker / role',f'{st.point_raw} / {st.role}'),('Partner request / restriction',f'{st.partner_request} / {st.partner_restriction}'),('Native clock / integer operand',f'{st.clock:.3g} / {st.frame_operand}'),('Freeze',st.freeze)])
                for team in ('P1','P2'):
                    selected=team_view([(sess.slot,view) for sess,view in lane_views if sess.slot.startswith(team)])
                    rows.insert(0,(team,'Point evidence',str(selected['point'] or 'Unknown')+' • '+selected['status']))
                self.fill(self.team,rows)
            elif self.nb.index('current')==5:
                rows=[('Both teams','Frame advantage','Not measured: actionability boundary unverified')]
                for sess,view in lane_views:
                    st=view['last'];fresh=st is not None and view['running'] and view['age'] is not None and view['age']<=.08
                    rows.append((sess.slot,'Observation', 'Fresh' if fresh else 'Unavailable / stale'))
                    if fresh:rows.extend((sess.slot,k,x) for k,x in [('Action',move_label(st.action,st.character_id)),('Animation clock',f'{st.clock:.3f}'),('Integer operand',st.frame_operand),('Delta',f'{st.delta:.3f}'),('Gate +2118 / freeze +211C',f'{st.gate_2118} / {st.freeze}'),('Clock state',clock_state(st))])
                    data=view.get('combat_last')
                    if fresh and data:rows.extend((sess.slot,k,x) for k,x in [('HP / auxiliary HP word',f"{data['hp']} / {data['aux_hp']}"),('Blockstun / hitstun',f"{data['blockstun']} / {data['hitstun']}"),('Untech / reaction',f"{data['untech']} / {data['reaction']}"),('Pending freeze',data['pending_freeze']),('Direct registrations',str(data['registrations']) if data['packet_valid'] else 'Unverified packet')])
                self.fill(self.timing,rows)
            elif self.nb.index('current')==6 and time.monotonic()>=self.attack_refresh:
                self.attack_refresh=time.monotonic()+.25
                evidence={sess.slot:sess.combat_view() for sess,view in lane_views}
                matches=correlate(evidence);rows=[]
                for x in matches['contact_episodes']['episodes'][-100:]:
                    names=', '.join(r['slot']+' '+move_label(r['action'],r['character_id']) for r in x['candidates'])
                    detail=f"HP loss {x['hp_loss']} | "+(', '.join(x['timer_increases']) or 'No timer increase')
                    if x['observation_count']>1:detail+=' [grouped '+str(x['observation_count'])+' observations]'
                    rows.append((f"{x['t']:.3f}",x['slot'],detail,x['status']+(': '+names if names else '')+(f" (+{x['candidate_count']-len(x['candidates'])} omitted)" if x['candidate_count']>len(x['candidates']) else '')+(' [shared]' if x['shared_candidate'] else '')))
                for slot,vv in evidence.items():
                    for e in vv['events'][-100:]:
                        if e['kind']=='registration':detail=f"Direct registration +{e['increment']} (not damage)"
                        elif e['kind']=='timer_clear':detail='Timer cleared: '+', '.join(e['cleared'])
                        elif e['kind']=='hp_gain':detail=f"HP gain {e['amount']} (not a hit)"
                        else:continue
                        rows.append((f"{e['t']:.3f}",slot,detail,move_label(e['action'],e['character_id'])))
                self.fill(self.attacks,sorted(rows,key=lambda r:float(r[0]),reverse=True)[:100])
        self.job=self.win.after(100,self.tick)
    def show(self,s):
        q=s.qualification();head=s.head
        self.summary.set(f'{s.slot} · {CHAR_NAMES[s.character_id]} · action {move_label(s.action,s.character_id)} · native clock {s.clock:.3g} / integer operand {s.frame_operand} · '+('Queue nonempty' if s.nonempty else 'Queue empty'))
        rows=[('Read / write cursors +1EC4 / +1EC8',f'{s.read_cursor} / {s.write_cursor}'),('Head action candidate (index + 0x100)',aid(head.action_candidate) if head else '—'),('Known local route',q['route']),('Known local pass','Yes — partial model only' if q['known_pass'] else 'No known pass — not a rejection'),('Countdown route passes',q['countdown_pass']),('Threshold route passes',q['threshold_pass']),('Signed fixed operand (+21C << 8)',s.fixed_operand),('Script countdown +44D8',s.countdown),('Qualification countdown +44C8',s.qualification_countdown),('Auxiliary cursor +1ECC',s.cursor_1ecc),('Raw +4468',hx(s.field_4468)),('Secondary action +1EC',hx(s.secondary)),('Mailbox +200 (raw)',hx(s.mailbox_raw))]
        for x in s.slots:rows.extend([(f'Slot {x.index} candidate index',x.candidate),(f'Slot {x.index} threshold',x.threshold),(f'Slot {x.index} auxiliary',hx(x.auxiliary))])
        if self.nb.index('current')==0:self.fill(self.queue,rows)
        if self.nb.index('current')==1:self.fill(self.raw,[('Current action +1E8',aid(s.action)),('Action clock +1D8',s.clock),('Delta +1D0',s.delta),('Clock gate +2118',hx(s.gate_2118)),('Active freeze operand +211C',s.freeze),('Integer comparison operand +21C',s.frame_operand),('Packet property A +240',hx(s.packet_a)),('Age operand +2A8',s.age_operand),('Flags +5C / +60 / +70',f'{hx(s.flags_5c)} / {hx(s.flags_60)} / {hx(s.flags_70)}'),('Point marker +44A0',hx(s.point_raw)),('Combat role +44A4',hx(s.role)),('Partner request +44AC',hx(s.partner_request)),('Partner restriction +44B8',s.partner_restriction),('Held / pressed / released raw input',f'{hx(s.input_held)} / {hx(s.input_pressed)} / {hx(s.input_released)}'),('Raw command candidate +210C',hx(s.command_candidate_raw)),('Accepted candidate field +1994',hx(s.accepted_candidate_raw))])
    def export(self):
        if self.session is None:return
        path=filedialog.asksaveasfilename(parent=self.win,defaultextension='.json',filetypes=[('Action capture JSON','*.json')],initialfile='atlas_action_capture.json')
        if path:
            try:
                with open(path,'w',encoding='utf-8') as out:json.dump(self.session.export(),out,separators=(',',':'),allow_nan=False)
                self.status.set('Exported '+path)
            except Exception as exc:messagebox.showerror('Export failed',str(exc),parent=self.win)
    def destroyed(self,event):
        if event.widget is self.win:
            self.closed=True
            if self.session is not None and self.session.running:cap.stop(self.session,'Window destroyed')
            for job in (self.job,self.fence_job):
                if job is not None:
                    try:self.win.after_cancel(job)
                    except tk.TclError:pass
    def close(self):
        self.closed=True
        if self.session is not None and self.session.running:cap.stop(self.session,'Window closed')
        if self.job is not None:self.win.after_cancel(self.job)
        if self.fence_job is not None:self.win.after_cancel(self.fence_job)
        self.win.destroy()

def open_action_inspector(master,hud_provider=None,slot='P1-C1',source=None,target=None):
    global _window
    if _window is not None and _window.win.winfo_exists():
        if _window.session is None or not _window.session.running:
            _window.slot.set(slot);_window.source=source;_window.target=target;_window.update_route_label()
        _window.win.lift();return _window
    from tvcgui.platform import dolphin as io
    win=tk.Toplevel(master)
    _window=ActionInspector(win,AtlasReader(io.rbytes,lambda:bool(io.mem2_latch_info().get('latched')),hud_provider),slot,source,target)
    return _window
