"""Tk controls for the persistent native tournament client."""
import copy
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox
from tvcgui.core.tk_host import tk_call
from . import controller as c

_window=None
_select_tab=None

def auto_commit(widget, variables, callback, delay=250):
    pending = None
    def changed(*args):
        nonlocal pending
        if pending is not None: widget.after_cancel(pending)
        def commit():
            nonlocal pending
            pending = None
            callback()
        pending = widget.after(delay, commit)
    for var in variables: var.trace_add('write', changed)


def open_window():
    from tvcgui.features.overlay.editor import open_hud_editor_window
    open_hud_editor_window()

def open_editor(element=None):
    tk_call(lambda root: _show(root, 'editor', element))

def _show(root, tab='tournament', element=None):
    global _window, _select_tab
    if _window is not None and _window.winfo_exists():
        _window.lift()
        if _select_tab: _select_tab(tab, element)
        return
    w=_window=tk.Toplevel(root); w.title('Continuo | In-Game Text' if tab == 'editor' else 'Continuo | Win Score/Queue'); w.geometry('650x760')
    cfg,_=c.snapshot()
    # Match the existing training windows' dark palette and clam widget engine.
    from tvcgui.features.training import punish_training_window as palette
    w.configure(bg=palette._BG)
    style=ttk.Style(w)
    if 'clam' in style.theme_names(): style.theme_use('clam')
    bg, panel, field, fg, border = palette._BG, palette._PANEL, palette._FIELD, palette._TEXT, palette._BORDER
    for typ in ('TFrame','TLabel','TCheckbutton','TButton','TNotebook','TNotebook.Tab','TEntry','TCombobox','TSpinbox'):
        style.configure('Native.'+typ,background=panel,foreground=fg,fieldbackground=field,
                        bordercolor=border,lightcolor=border,darkcolor=border,arrowcolor=fg,
                        insertcolor=fg,font=('Segoe UI',9))
    style.configure('Native.TButton',background=palette._PANEL_2,padding=(9,5))
    style.configure('Native.TNotebook.Tab',padding=(12,7))
    style.map('Native.TNotebook.Tab',background=[('selected',palette._PANEL_2),('active',palette._PANEL_ALT)],foreground=[('selected',palette._ACCENT)])
    style.map('Native.TButton',background=[('active','#315A87'),('pressed','#2C5E91')])
    style.map('Native.TCombobox',fieldbackground=[('readonly',field)],foreground=[('readonly',fg)],selectbackground=[('readonly',field)],selectforeground=[('readonly',fg)])
    style.map('Native.TCheckbutton',background=[('active',panel)],indicatorcolor=[('selected','#315A87'),('!selected',field)])
    w.option_add('*TCombobox*Listbox.background',field)
    w.option_add('*TCombobox*Listbox.foreground',fg)
    w.option_add('*TCombobox*Listbox.selectBackground','#315A87')

    tabs=ttk.Notebook(w); tabs.pack(fill='both',expand=True,padx=10,pady=10)
    general=ttk.Frame(tabs,padding=12); layout=ttk.Frame(tabs,padding=12); lobby=ttk.Frame(tabs,padding=12); animations=ttk.Frame(tabs,padding=12)
    for frame,label in [(general,'Tournament'),(layout,'Text appearance'),(lobby,'Lobby queue'),(animations,'Animations')]: tabs.add(frame,text=label)
    notices=ttk.Frame(tabs,padding=12); tabs.add(notices,text='Notifications')
    flags={k:tk.BooleanVar(value=cfg['notifications'].get(k,False)) for k in c.OPTIONS}
    def save_flags(): c.configure({'notifications':{k:v.get() for k,v in flags.items()}})
    help_text = {'match_point':'Announce when either player is one win from the target.', 'streak':'Celebrate three or more consecutive set wins.', 'lobby':'Show the next matchup when the queue rotates.', 'broadcast':'Show a temporary custom announcement using Show broadcast now.', 'branding':'Keep custom text visible during matches when the notification slot is free.', 'stage':'Briefly show the stage name at match start.'}
    for k,label in c.OPTIONS.items():
        ttk.Checkbutton(notices,text=label,variable=flags[k],command=save_flags).pack(anchor='w')
        ttk.Label(notices,text=help_text[k],wraplength=540).pack(anchor='w',padx=22,pady=(0,5))
    broadcast_text=tk.StringVar(value=cfg['broadcast_text']); branding_text=tk.StringVar(value=cfg['branding_text'])
    for label,var in [('Broadcast text',broadcast_text),('Persistent custom text',branding_text)]:
        ttk.Label(notices,text=label).pack(anchor='w',pady=(10,0)); ttk.Entry(notices,textvariable=var).pack(fill='x')
    def save_text(): c.configure({'broadcast_text':broadcast_text.get()[:256],'branding_text':branding_text.get()[:256]})
    auto_commit(w,[broadcast_text,branding_text],save_text)
    ttk.Button(notices,text='Show broadcast now',command=lambda:(save_text(),c.broadcast())).pack(anchor='w')
    ttk.Label(notices,text='Messages share the existing native slots. Winner announcements and music can take priority. Edit each position in Text appearance.',wraplength=540).pack(anchor='w',pady=10)
    enabled=tk.BooleanVar(value=cfg['enabled']); preserve=tk.BooleanVar(value=cfg['preserve']); target=tk.StringVar(value=str(cfg['target'])); names=[tk.StringVar(value=n) for n in cfg['names']]
    ft_button=ttk.Button(general)
    ft_button.pack(fill='x',pady=(0,8))
    style.configure('NativeActive.TButton',background='#173d32',foreground='#8ce8bb',padding=(9,8))
    style.map('NativeActive.TButton',background=[('active','#245744'),('pressed','#306650')])
    def refresh_ft():
        active=bool(c.snapshot()[0]['enabled'])
        enabled.set(active)
        ft_button.configure(text='FIRST TO X: ON' if active else 'FIRST TO X: OFF',style='NativeActive.TButton' if active else 'Native.TButton')
    for i,n in enumerate(names):
        ttk.Label(general,text=f'Player {i+1} name (optional)').pack(anchor='w',pady=(10,0)); ttk.Entry(general,textvariable=n).pack(fill='x')
    ttk.Label(general,text='First to').pack(anchor='w',pady=(10,0)); ttk.Spinbox(general,from_=1,to=999,textvariable=target).pack(anchor='w')
    ttk.Checkbutton(general,text='Preserve cumulative wins; show separate set score',variable=preserve).pack(anchor='w',pady=10)
    rainbow=tk.BooleanVar(value=cfg['rainbow']); ttk.Checkbutton(general,text='Rainbow color cycle on winner announcement',variable=rainbow).pack(anchor='w')
    def apply():
        try:
            n=int(target.get()); assert 1<=n<=999
            c.configure(dict(enabled=enabled.get(),preserve=preserve.get(),target=n,names=[v.get()[:256] for v in names],rainbow=rainbow.get()))
        except Exception as e: messagebox.showerror('Tournament settings',str(e) or 'Invalid target',parent=w)
    def toggle_ft():
        if c.snapshot()[0]['enabled']:
            c.configure({'enabled':False})
        else:
            enabled.set(True)
            apply()
        refresh_ft()
    ft_button.configure(command=toggle_ft)

    status=tk.StringVar(); ttk.Label(general,textvariable=status,wraplength=570).pack(anchor='w')
    ttk.Label(general,text='First to X stays active when this window closes, but resets when Continuo exits. Player names and queue are session-only. Format and appearance preferences are saved. Existing held wins are used in reset mode.',wraplength=570).pack(anchor='w',pady=10)
    ttk.Label(general,text='Native rendering temporarily modifies emulated memory. Save states and other memory tools may interfere. Disable native rendering before clean reverse-engineering captures.',wraplength=570).pack(anchor='w',pady=8)
    ttk.Button(general,text='Unload native HUD',command=lambda:(enabled.set(False),c.configure({'enabled':False}))).pack(anchor='w')
    mode=tk.StringVar(value=cfg['animation']); duration=tk.StringVar(value=str(cfg['duration']))
    ttk.Label(animations,text='Entrance / exit effect').pack(anchor='w')
    ttk.Combobox(animations,textvariable=mode,values=['slide','fade','pop','none'],state='readonly').pack(fill='x')
    ttk.Label(animations,text='Duration (milliseconds)').pack(anchor='w',pady=(8,0))
    ttk.Spinbox(animations,from_=100,to=1000,increment=50,textvariable=duration).pack(anchor='w')
    def apply_animation():
        try: c.configure({'animation':mode.get(),'duration':max(100,min(1000,int(duration.get())))})
        except ValueError: pass
    auto_commit(w,[duration],apply_animation)
    mode.trace_add('write',lambda *args:apply_animation())
    fit=tk.BooleanVar(value=cfg['autofit'])
    ttk.Checkbutton(layout,text='Auto-fit long text',variable=fit,command=lambda:c.configure({'autofit':fit.get()})).pack(anchor='w')
    key=tk.StringVar(value='p1'); fields=[tk.StringVar() for _ in range(6)]
    ttk.Label(layout,text='Element').pack(anchor='w'); combo=ttk.Combobox(layout,textvariable=key,values=list(c.DEFAULT_LAYOUT),state='readonly'); combo.pack(fill='x')
    preview_text=tk.StringVar(); preview_on=tk.BooleanVar(value=True)
    def sync_preview(*args):
        c.set_preview(key.get() if tabs.select()==str(layout) and preview_on.get() else None, preview_text.get()[:256])
    def load():
        for var,val in zip(fields,c.snapshot()[0]['layout'][key.get()]): var.set(str(val))
    combo.bind('<<ComboboxSelected>>',lambda e:(preview_text.set(''),load(),sync_preview()))
    for i,label in enumerate(['X (game units)','Y (game units)','Font size','RGB hex','Outline thickness','Alignment']):
        ttk.Label(layout,text=label).pack(anchor='w',pady=(8,0))
        if i==5: ttk.Combobox(layout,textvariable=fields[i],values=['left','center','right'],state='readonly').pack(fill='x')
        else: ttk.Entry(layout,textvariable=fields[i]).pack(fill='x')
    def choose():
        _,hexcolor=colorchooser.askcolor(parent=w)
        if hexcolor: fields[3].set(hexcolor[1:])
    ttk.Button(layout,text='Choose color',command=choose).pack(anchor='w')
    def apply_layout(quiet=False):
        try:
            x,y,size=map(float,[v.get() for v in fields[:3]]); color=fields[3].get().lstrip('#'); outline=float(fields[4].get()); align=fields[5].get()
            assert abs(x)<=1000 and abs(y)<=1000 and 8<=size<=60 and 0<=outline<=8 and len(bytes.fromhex(color))==3
            data=c.snapshot()[0]['layout']; data[key.get()]=[x,y,size,color,outline,align]; c.configure({'layout':data})
        except Exception:
            if not quiet: messagebox.showerror('In-Game Text','Invalid position, size, RGB or outline.',parent=w)

    ttk.Button(layout,text='Restore defaults',command=lambda:(c.configure({'layout':copy.deepcopy(c.DEFAULT_LAYOUT)}),load())).pack(anchor='w'); load()
    ttk.Checkbutton(layout,text='Force preview while editing',variable=preview_on,command=sync_preview).pack(anchor='w')
    ttk.Entry(layout,textvariable=preview_text).pack(fill='x')
    ttk.Label(layout,text='Optional sample text for selected element').pack(anchor='w')
    ttk.Button(layout,text='Replay animation',command=lambda:c.set_preview(key.get(),preview_text.get()[:256],replay=True) if preview_on.get() else None).pack(anchor='w')
    preview_text.trace_add('write',sync_preview)
    tabs.bind('<<NotebookTabChanged>>',sync_preview)
    pending_edit=None
    def live_edit(*args):
        nonlocal pending_edit
        if pending_edit is not None: w.after_cancel(pending_edit)
        def commit():
            nonlocal pending_edit
            pending_edit=None
            if tabs.select()==str(layout): apply_layout(quiet=True)
        pending_edit=w.after(250,commit)
    for field in fields: field.trace_add('write',live_edit)
    def close_preview(event):
        if event.widget is w: c.set_preview()
    w.bind('<Destroy>',close_preview,add='+')
    q=tk.Listbox(lobby,height=12); q.pack(fill='both',expand=True); entry=ttk.Entry(lobby); entry.pack(fill='x',pady=6)
    def refresh_queue():
        q.delete(0,'end'); [q.insert('end',n) for n in c.snapshot()[0]['queue']]
    def change(action):
        queue=c.snapshot()[0]['queue']; sel=q.curselection(); i=sel[0] if sel else -1
        if action=='add' and entry.get().strip(): queue.append(entry.get().strip()[:256]); entry.delete(0,'end')
        elif action=='remove' and i>=0: queue.pop(i)
        elif action in ('up','down') and i>=0:
            j=i+(-1 if action=='up' else 1)
            if 0<=j<len(queue): queue[i],queue[j]=queue[j],queue[i]; i=j
        elif action in ('P1','P2') and i>=0:
            ns=c.snapshot()[0]['names']; idx=int(action[-1])-1; old=ns[idx]; ns[idx]=queue.pop(i)
            if old and current['requeue']: queue.append(old)
            c.configure({'names':ns}); [v.set(n) for v,n in zip(names,ns)]
        c.configure({'queue':queue}); refresh_queue()
        if 0<=i<len(queue): q.selection_set(i)
    buttons=ttk.Frame(lobby); buttons.pack(fill='x')
    for action in ('add','remove','up','down','P1','P2'): ttk.Button(buttons,text=action,command=lambda a=action:change(a)).pack(side='left')
    rule=tk.StringVar(value=cfg['rotation']); ttk.Label(lobby,text='Rotate when next set begins').pack(anchor='w',pady=(10,0)); r=ttk.Combobox(lobby,textvariable=rule,values=['manual','winner','loser','both'],state='readonly'); r.pack(fill='x'); r.bind('<<ComboboxSelected>>',lambda e:c.configure({'rotation':rule.get()})); refresh_queue()
    def poll():
        if not w.winfo_exists(): return
        current,msg=c.snapshot(); status.set(msg); refresh_ft()
        if list(q.get(0,'end'))!=current['queue']: refresh_queue(); [v.set(n) for v,n in zip(names,current['names'])]
        w.after(500,poll)
    def theme(widget):
        kind=widget.winfo_class()
        mapping={'TFrame':'Frame','TLabel':'Label','TCheckbutton':'Checkbutton','TButton':'Button','TNotebook':'Notebook','TEntry':'Entry','TCombobox':'Combobox','TSpinbox':'Spinbox'}
        if kind in mapping: widget.configure(style='Native.T'+mapping[kind])
        elif kind=='Listbox': widget.configure(bg='#122138',fg='#e8f0f8',selectbackground='#24405a')
        for child in widget.winfo_children(): theme(child)
    def select_tab(tab, element=None):
        w.title('Continuo | In-Game Text' if tab == 'editor' else 'Continuo | Win Score/Queue')
        if tab == 'editor':
            for frame in (layout, animations, notices): tabs.tab(frame, state='normal')
            for frame in (general, lobby): tabs.hide(frame)
            if element in c.DEFAULT_LAYOUT:
                key.set(element); preview_text.set(''); load()
            tabs.select(layout)
        else:
            for frame in (general, lobby): tabs.tab(frame, state='normal')
            for frame in (layout, animations, notices): tabs.hide(frame)
            tabs.select(general)
        sync_preview()
    _select_tab=select_tab
    theme(w)
    refresh_ft()
    select_tab(tab, element)
    poll()


def build_score_panel(parent):
    """Embedded tournament and queue controls in the original Win Score window."""
    from tvcgui.features.overlay import editor as e
    cfg,_ = c.snapshot()
    names = [tk.StringVar(value=n) for n in cfg['names']]
    target = tk.StringVar(value=str(cfg['target']))
    preserve = tk.BooleanVar(value=cfg['preserve'])
    rainbow = tk.BooleanVar(value=cfg['rainbow'])
    rule = tk.StringVar(value=cfg['rotation'])
    dko = tk.StringVar(value=str(cfg['double_ko']))
    requeue = tk.BooleanVar(value=cfg['requeue'])
    status = tk.StringVar()
    score = tk.StringVar(value='0 - 0')
    top = e._card(parent); top.pack(fill='x', pady=(0,10)); panel=top.inner
    e._label(panel,'CURRENT SET',bold=True,size=12).pack(anchor='w')
    tk.Label(panel,textvariable=score,bg=e._PANEL,fg=e._ACCENT,font=('Segoe UI',24,'bold')).pack(pady=4)
    toggle=e._button(panel,'FIRST TO X: OFF'); toggle.pack(fill='x',pady=5)
    row=tk.Frame(panel,bg=e._PANEL); row.pack(fill='x',pady=8)
    for i,var in enumerate(names):
        side=tk.Frame(row,bg=e._PANEL); side.pack(side='left',fill='x',expand=True,padx=5)
        e._label(side,f'Player {i+1} (optional)',bold=True).pack(anchor='w')
        e._entry(side,var).pack(fill='x')
    opts=tk.Frame(panel,bg=e._PANEL); opts.pack(fill='x')
    e._label(opts,'First to').pack(side='left'); e._field(opts,target,width=6).pack(side='left',padx=8)
    e._check(opts,'Preserve cumulative wins',preserve).pack(side='left',padx=8)
    e._check(opts,'Rainbow winner',rainbow).pack(side='left',padx=8)
    def apply(active=None):
        try:
            n=int(target.get())
            if not 1<=n<=999: raise ValueError()
        except ValueError:
            return
        data=dict(target=n,names=[v.get()[:256] for v in names],preserve=preserve.get(),rainbow=rainbow.get())
        if active is not None: data['enabled']=active
        c.configure(data)
    def flip():
        if c.snapshot()[0]['enabled']: c.configure({'enabled':False})
        else: apply(True)
        refresh()
    toggle.configure(command=flip)
    auto_commit(parent,[target],apply)
    auto_commit(parent,names,lambda:c.configure({'names':[v.get()[:256] for v in names]}))
    for var,key in [(preserve,'preserve'),(rainbow,'rainbow'),(requeue,'requeue')]:
        var.trace_add('write',lambda *args,v=var,k=key:c.configure({k:v.get()}))
    dko.trace_add('write',lambda *args:c.configure({'double_ko':int(dko.get())}))
    e._label(panel,'Double KO scoring').pack(anchor='w')
    for value,label in [('0','+0 — neither player gets a win'),('1','+1 — both players get a win')]:
        tk.Radiobutton(panel,text=label,variable=dko,value=value,bg=e._PANEL,fg=e._TEXT,selectcolor=e._FIELD,activebackground=e._PANEL,activeforeground=e._TEXT).pack(anchor='w')
    e._label(panel,'Tied at the target? Continue until one player leads.',muted=True).pack(anchor='w')
    tk.Label(panel,textvariable=status,bg=e._PANEL,fg=e._MUTED,wraplength=950,justify='left').pack(anchor='w')
    card=e._card(parent); card.pack(fill='both',expand=True); box=card.inner
    e._label(box,'WAITING QUEUE',bold=True,size=12).pack(anchor='w')
    q=tk.Listbox(box,height=7,bg=e._FIELD,fg=e._TEXT,selectbackground=e._ACTIVE,highlightthickness=0,relief='flat',exportselection=False); q.pack(fill='both',expand=True,pady=6)
    entry=e._entry(box,tk.StringVar()); entry.pack(fill='x',pady=4)
    def change(action):
        current,_=c.snapshot(); queue=current['queue']; sel=q.curselection(); i=sel[0] if sel else -1
        if action=='Add' and entry.get().strip(): queue.append(entry.get().strip()[:256]); entry.delete(0,'end')
        elif action=='Remove' and i>=0: queue.pop(i)
        elif action in ('Up','Down') and i>=0:
            j=i+(-1 if action=='Up' else 1)
            if 0<=j<len(queue): queue[i],queue[j]=queue[j],queue[i]; i=j
        elif action in ('P1','P2') and i>=0:
            ns=current['names']; idx=int(action[-1])-1; old=ns[idx]; ns[idx]=queue.pop(i)
            if old and current['requeue']: queue.append(old)
            c.configure({'names':ns}); [v.set(n) for v,n in zip(names,ns)]
        c.configure({'queue':queue}); refresh()
        if 0<=i<len(queue): q.selection_set(i)
    buttons=tk.Frame(box,bg=e._PANEL); buttons.pack(fill='x',pady=5)
    for action in ('Add','Remove','Up','Down','P1','P2'): e._button(buttons,action,lambda a=action:change(a)).pack(side='left',padx=3)
    entry.bind('<Return>',lambda event:change('Add'))
    r=tk.Frame(box,bg=e._PANEL); r.pack(fill='x',pady=6)
    e._label(r,'Automatic rotation after a completed set',bold=True).pack(anchor='w')
    for value,label in [('winner','Winner stays — replace loser with next queued player'),('loser','Loser stays — replace winner with next queued player'),('both','Replace both players with next two queued players'),('manual','Manual rotation only')]:
        tk.Radiobutton(r,text=label,variable=rule,value=value,command=lambda:c.configure({'rotation':rule.get()}),bg=e._PANEL,fg=e._TEXT,selectcolor=e._FIELD,activebackground=e._PANEL,activeforeground=e._TEXT).pack(anchor='w')
    e._check(box,'Return outgoing players to back of queue',requeue).pack(anchor='w')
    e._label(box,'Session only: closing Continuo clears the active set and queue. Native text modifies emulated memory; save states and other tools may interfere.',muted=True,wraplength=950).pack(anchor='w',pady=5)
    last_names=list(cfg['names'])
    def refresh():
        nonlocal last_names
        current,msg=c.snapshot(); active=current['enabled']; state=e.get_hud_editor_runtime_state(); counts=state.get('first_to_counts',{}) if active else {}
        score.set(f"{counts.get('P1',0)} - {counts.get('P2',0)}")
        toggle.configure(text='FIRST TO X: ON' if active else 'FIRST TO X: OFF',bg='#173d32' if active else e._PANEL_2,fg='#8ce8bb' if active else e._TEXT)
        status.set(str(state.get('first_to_result') or msg) if active else 'Tournament inactive. Configure a set and turn First to X on.')
        if current['names']!=last_names:
            for v,n in zip(names,current['names']):
                if v.get()!=n: v.set(n)
            last_names=list(current['names'])
        if list(q.get(0,'end'))!=current['queue']:
            q.delete(0,'end')
            for n in current['queue']: q.insert('end',n)
    def poll():
        if parent.winfo_exists(): refresh(); parent.after(500,poll)
    poll()
