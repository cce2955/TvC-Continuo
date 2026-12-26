"""Tk controls for the persistent native tournament client."""
import copy
import time
import tkinter as tk
from tkinter import ttk, colorchooser, messagebox, filedialog
import json
import queue
import threading
from pathlib import Path
from tvcgui.core.tk_host import tk_call
from . import controller as c
from . import fonts, quotes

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


def scroll_page(parent, bg):
    """A vertically scrollable page with no application-wide wheel binding."""
    outer = tk.Frame(parent, bg=bg)
    canvas = tk.Canvas(outer, bg=bg, highlightthickness=0, bd=0)
    bar = tk.Scrollbar(outer, orient='vertical', command=canvas.yview, bg='#303b53', troughcolor=bg, activebackground='#455573', relief='flat', bd=0, highlightthickness=0)
    def scroll_status(first,last):
        bar.set(first,last)
        if float(first)<=0 and float(last)>=1:
            bar.pack_forget()
        elif not bar.winfo_manager():
            bar.pack(side='right',fill='y',before=canvas)
    canvas.configure(yscrollcommand=scroll_status)
    canvas.pack(side='left', fill='both', expand=True)
    content = tk.Frame(canvas, bg=bg)
    item = canvas.create_window(0, 0, window=content, anchor='nw')
    content.bind('<Configure>', lambda ev: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.bind('<Configure>', lambda ev: canvas.itemconfigure(item, width=ev.width))
    def wheel(ev):
        if canvas.yview() == (0.0, 1.0): return
        delta = -1 if getattr(ev, 'num', None) == 4 else 1 if getattr(ev, 'num', None) == 5 else -int(ev.delta / 120) or (-1 if ev.delta > 0 else 1)
        canvas.yview_scroll(delta, 'units')
        return 'break'
    def bind_children(widget):
        # Preserve native scrolling and selection in editable controls.
        if widget.winfo_class() not in ('Listbox','Text','TCombobox','Spinbox','TSpinbox','Scale','TScale'):
            for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                widget.bind(event, wheel, add='+')
        for child in widget.winfo_children(): bind_children(child)
    outer.after_idle(lambda: bind_children(outer) if outer.winfo_exists() else None)
    return outer, content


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
    w=_window=tk.Toplevel(root); w.title('Continuo | In-Game Text' if tab == 'editor' else 'Continuo | Win Score/Queue'); w.geometry('850x760'); w.minsize(760, 480)
    from tvcgui.features.frame_data.widgets import apply_titlebar_icon
    apply_titlebar_icon(w,root)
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
    style.configure('Native.TButton',background=getattr(palette, '_PANEL_2', palette._PANEL_ALT),padding=(9,5))
    style.configure('Native.TNotebook.Tab',padding=(7,7))
    style.map('Native.TNotebook.Tab',background=[('selected',getattr(palette, '_PANEL_2', palette._PANEL_ALT)),('active',palette._PANEL_ALT)],foreground=[('selected',palette._ACCENT)])
    style.map('Native.TButton',background=[('active','#315A87'),('pressed','#2C5E91')])
    style.map('Native.TCombobox',fieldbackground=[('readonly',field)],foreground=[('readonly',fg)],selectbackground=[('readonly',field)],selectforeground=[('readonly',fg)])
    style.map('Native.TCheckbutton',background=[('active',panel)],indicatorcolor=[('selected','#315A87'),('!selected',field)])
    w.option_add('*TCombobox*Listbox.background',field)
    w.option_add('*TCombobox*Listbox.foreground',fg)
    w.option_add('*TCombobox*Listbox.selectBackground','#315A87')

    tabs=ttk.Notebook(w); tabs.pack(fill='both',expand=True,padx=10,pady=10)
    general=ttk.Frame(tabs,padding=12); layout=ttk.Frame(tabs,padding=12); lobby=ttk.Frame(tabs,padding=12); animations=ttk.Frame(tabs,padding=12)
    for frame,label in [(general,'Tournament'),(layout,'Text appearance'),(lobby,'Lobby queue'),(animations,'Animations')]: tabs.add(frame,text=label)
    name_tab=ttk.Frame(tabs,padding=12); tabs.add(name_tab,text='Player names')
    notices=ttk.Frame(tabs,padding=12); tabs.add(notices,text='Notifications')
    ttk.Button(notices,text='Win Quotes settings…',command=open_quotes).pack(anchor='w',pady=5)
    quote_tab=ttk.Frame(tabs,padding=6); tabs.add(quote_tab,text='Win Quotes')
    quote_page, quote_content=scroll_page(quote_tab,panel); quote_page.pack(fill='both',expand=True)
    _build_quotes(quote_content,w)
    ttk.Label(name_tab,text='Names work independently of First to X. Edit actual names in Win Score/Queue.',wraplength=540).pack(anchor='w',pady=(0,10))
    extras=ttk.Frame(tabs,padding=12); tabs.add(extras,text='Formatting')
    master=tk.BooleanVar(value=cfg['text_visible']); note=tk.BooleanVar(value=cfg['music_note']); upper=tk.BooleanVar(value=cfg['music_upper'])
    for label,var,k in [('Show native text (scoring and audio remain active)',master,'text_visible'),('Show music note ♪',note,'music_note'),('Uppercase song titles',upper,'music_upper')]:
        ttk.Checkbutton(extras,text=label,variable=var,command=lambda v=var,k=k:c.configure({k:v.get()})).pack(anchor='w')
    for label,k in [('Music prefix','music_prefix'),('Music duration (seconds)','music_seconds'),('Set title (separate score mode)','set_title')]:
        ttk.Label(extras,text=label).pack(anchor='w',pady=(8,0))
        v=tk.StringVar(value=str(cfg[k])); ttk.Entry(extras,textvariable=v).pack(fill='x')
        def commit(v=v,k=k):
            try: value=max(1,min(30,float(v.get()))) if k=='music_seconds' else v.get()[:80]
            except ValueError: return
            c.configure({k:value})
        auto_commit(w,[v],commit)
    messages=ttk.Frame(tabs,padding=12); tabs.add(messages,text='Messages')
    labels=dict(winner='Set victory',point='Match point',double='Double match point',streak='Win streak',next='Queue rotation',music='Music notification',stage='Stage introduction',score='Separate set score',branding='Persistent custom text',broadcast='Broadcast')
    selected=tk.StringVar(value=labels['winner']); text=tk.StringVar(); example=tk.StringVar(); warning=tk.StringVar()
    ttk.Label(messages,text='Customize messages using optional dynamic variables.',wraplength=540).pack(anchor='w')
    picker=ttk.Combobox(messages,textvariable=selected,values=list(labels.values()),state='readonly'); picker.pack(fill='x',pady=8)
    entry=ttk.Entry(messages,textvariable=text); entry.pack(fill='x')
    ttk.Label(messages,text='Insert a variable:').pack(anchor='w',pady=(10,4))
    tokens=ttk.Frame(messages); tokens.pack(fill='x')
    ttk.Label(messages,text='Example preview').pack(anchor='w',pady=(16,4))
    ttk.Label(messages,textvariable=example,wraplength=540).pack(anchor='w')
    ttk.Label(messages,textvariable=warning,wraplength=540).pack(anchor='w')
    active_key='winner'; loading=False; pending=None
    def commit_message():
        nonlocal pending
        if pending is not None: w.after_cancel(pending); pending=None
        data=c.snapshot()[0].get('templates', {}); data[active_key]=text.get()[:256]; c.configure({'templates':data})
    def preview_message():
        names = c.snapshot()[0]['names']
        p1, p2 = (str(name).strip() or f'Player {i+1}' for i, name in enumerate(names))
        sample=dict(player=p1,winner=p1,loser=p2,p1=p1,p2=p2,score='3 - 1',ft='3',streak='5',next='New player',stage='WASTELAND',song='Neon Skyline',note='♪ ',prefix='',title='Grand Finals',title_prefix='Grand Finals | ',text='Welcome to TvC!')
        fields=c.MESSAGE_FIELDS[active_key].split()
        example.set(c._expand(text.get()[:256],tuple((k,sample[k]) for k in fields)))
        unknown=set(c.re.findall(r'\{([a-z_][a-z_0-9]*)\}',text.get()))-set(fields)
        warning.set('Unknown variables remain literal: '+', '.join(sorted(unknown)) if unknown else '')
    def changed_message(*args):
        nonlocal pending
        if loading:return
        preview_message()
        if pending is not None:w.after_cancel(pending)
        pending=w.after(250,commit_message)
    def insert_variable(key):
        updated = text.get() + '{' + key + '}'
        if len(updated) > 256:
            warning.set('Message is limited to 256 characters.')
            return
        text.set(updated)
        def restore_caret():
            if entry.winfo_exists():
                entry.focus_set()
                entry.selection_clear()
                entry.icursor('end')
                entry.xview_moveto(1.0)
        restore_caret()
        entry.after_idle(restore_caret)
    def load_message(event=None):
        nonlocal active_key,loading
        if pending is not None:commit_message()
        active_key=next(k for k,v in labels.items() if v==selected.get())
        loading=True; text.set(c.message_template(c.snapshot()[0],active_key)); loading=False
        entry.icursor('end')
        for child in tokens.winfo_children():child.destroy()
        friendly={'player':'Player name','winner':'Winner','loser':'Loser','p1':'Player 1','p2':'Player 2','ft':'Set target','next':'Incoming player','note':'Music note','prefix':'Music prefix','title_prefix':'Title + separator','text':'Custom text'}
        for i,k in enumerate(c.MESSAGE_FIELDS[active_key].split()):
            button = ttk.Button(tokens,text=friendly.get(k,k.title()),command=lambda k=k:insert_variable(k))
            button.grid(row=i//3,column=i%3,sticky='ew',padx=2,pady=2)
        preview_message()
    ttk.Button(messages,text='Restore default message',command=lambda:text.set(c.MESSAGE_DEFAULTS[active_key])).pack(anchor='w',pady=12)
    text.trace_add('write',changed_message); picker.bind('<<ComboboxSelected>>',load_message); load_message()
    def flush_message(event):
        if event.widget is w and pending is not None:commit_message()
    w.bind('<Destroy>',flush_message,add='+')
    name_vars=[]
    def save_name_options():
        options=c.snapshot()[0]['name_options']
        for i,(visibility,prefix,suffix,opacity) in enumerate(name_vars):
            try: alpha=max(0,min(100,int(opacity.get())))
            except ValueError: continue
            options[i].update(visibility=visibility.get(),prefix=prefix.get()[:32],suffix=suffix.get()[:32],opacity=alpha)
        c.configure({'name_options':options})
    for i,opt in enumerate(cfg['name_options']):
        ttk.Label(name_tab,text=f'Player {i+1}',font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(10,4))
        vs=[tk.StringVar(value=str(opt[k])) for k in ('visibility','prefix','suffix','opacity')]; name_vars.append(vs)
        for label,var in zip(('Visibility (always = during matches)','Prefix / team tag','Suffix','Opacity (%)'),vs):
            ttk.Label(name_tab,text=label).pack(anchor='w')
            if var is vs[0]:
                cb=ttk.Combobox(name_tab,textvariable=var,values=['always','tournament','hidden'],state='readonly'); cb.pack(fill='x'); cb.bind('<<ComboboxSelected>>',lambda e:save_name_options())
            else: ttk.Entry(name_tab,textvariable=var).pack(fill='x')
        auto_commit(w,vs[1:],save_name_options)
    linked=tk.BooleanVar(value=cfg['link_names'])
    ttk.Checkbutton(name_tab,text='Link P2 font size, color, outline and opacity to P1',variable=linked,command=lambda:c.configure({'link_names':linked.get()})).pack(anchor='w',pady=10)
    ttk.Label(name_tab,text='Position and alignment remain independent. Edit them in Text appearance. Separate set score and notifications use the native text renderer.',wraplength=540).pack(anchor='w')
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
    legacy_names=list(cfg['names'])
    def apply():
        try:
            n=int(target.get()); assert 1<=n<=999
            with c.lock:
                for i,v in enumerate(names):
                    if v.get()!=legacy_names[i]: c.commit_name(i,legacy_names[i],v.get())
                legacy_names[:]=c.snapshot()[0]['names']
                for v,value in zip(names,legacy_names): v.set(value)
                c.configure(dict(enabled=enabled.get(),preserve=preserve.get(),target=n,rainbow=rainbow.get()))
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
    # Font is deliberately global, never part of an individual element layout.
    ttk.Label(layout,text='Global in-game font (all text)').pack(anchor='w')
    font_row=ttk.Frame(layout); font_row.pack(fill='x',pady=(2,6))
    font_name=tk.StringVar(); font_choices={}
    font_picker=ttk.Combobox(font_row,textvariable=font_name,state='readonly',width=24)
    font_picker.pack(side='left',fill='x',expand=True)
    def refresh_fonts():
        font_choices.clear(); font_choices.update(fonts.catalogue())
        chosen=fonts.resolve(c.snapshot()[0]['font'])
        font_picker.configure(values=list(font_choices.values()))
        font_name.set(font_choices.get(chosen,fonts.PRESETS.get(chosen,'Legacy')))
        remove_btn.configure(state='normal' if chosen.startswith('user_') else 'disabled')
    def select_font(event=None):
        chosen=next((k for k,v in font_choices.items() if v==font_name.get()),None)
        if chosen is not None: c.configure({'font':chosen})
        refresh_fonts()
    def import_font():
        path=filedialog.askopenfilename(parent=w,title='Import in-game font',filetypes=[('Font files',('*.ttf','*.otf'))])
        if not path: return
        import_btn.configure(state='disabled',text='Importing…')
        result=queue.Queue(maxsize=1)
        def convert():
            try: result.put((fonts.import_font(path),None))
            except Exception as exc: result.put((None,str(exc)))
        threading.Thread(target=convert,name='Native font import',daemon=True).start()
        def completed():
            if not w.winfo_exists(): return
            try: chosen,error=result.get_nowait()
            except queue.Empty:
                w.after(100,completed); return
            import_btn.configure(state='normal',text='Import font…')
            if error: messagebox.showerror('Font import failed',error,parent=w)
            else: c.configure({'font':chosen})
            refresh_fonts()
        w.after(100,completed)
    def remove_font():
        chosen=c.snapshot()[0]['font']
        if not chosen.startswith('user_'): return
        if not messagebox.askyesno('Remove imported font','Remove this font from the selector and use the default font?',parent=w): return
        try:
            c.configure({'font':fonts.DEFAULT_FONT})
            fonts.remove_font(chosen)
        except Exception as exc: messagebox.showerror('Font removal failed',str(exc),parent=w)
        refresh_fonts()
    import_btn=ttk.Button(font_row,text='Import font…',command=import_font); import_btn.pack(side='left',padx=(5,0))
    remove_btn=ttk.Button(font_row,text='Remove',command=remove_font); remove_btn.pack(side='left',padx=(5,0))
    font_picker.bind('<<ComboboxSelected>>',select_font)
    refresh_fonts()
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
    step_var=tk.StringVar(value='5')
    position=ttk.Frame(layout); position.pack(fill='x',pady=4)
    inputs=ttk.Frame(position); inputs.pack(side='left',fill='x',expand=True)
    pad=ttk.Frame(position); pad.pack(side='right',padx=8)
    ttk.Label(pad,text='Move by').grid(row=0,column=0,columnspan=3)
    ttk.Combobox(pad,textvariable=step_var,values=['1','5','10','25'],state='readonly',width=5).grid(row=1,column=0,columnspan=3)
    def nudge(i, direction):
        try: fields[i].set(str(max(-1000,min(1000,float(fields[i].get())+direction*int(step_var.get())))))
        except ValueError: return
    for label,r,col,i,d in [('↑',2,1,1,1),('←',3,0,0,-1),('→',3,2,0,1),('↓',4,1,1,-1)]:
        ttk.Button(pad,text=label,width=3,command=lambda i=i,d=d:nudge(i,d)).grid(row=r,column=col,padx=1,pady=1)
    for i,label in enumerate(['X (game units)','Y (game units)','Font size','RGB hex','Outline thickness','Alignment']):
        parent=inputs if i<2 else layout
        line=ttk.Frame(parent); line.pack(fill='x',pady=3)
        ttk.Label(line,text=label,width=19).pack(side='left')
        if i==5:
            ttk.Combobox(line,textvariable=fields[i],values=['left','center','right'],state='readonly').pack(side='left',fill='x',expand=True)
        elif i==3:
            ttk.Entry(line,textvariable=fields[i]).pack(side='left',fill='x',expand=True)
        else:
            lo,hi,inc={0:(-1000,1000,1),1:(-1000,1000,1),2:(8,60,1),4:(0,8,.5)}[i]
            ttk.Spinbox(line,textvariable=fields[i],from_=lo,to=hi,increment=inc,width=8).pack(side='right')
            slider=tk.Scale(line,from_=lo,to=hi,resolution=inc,orient='horizontal',showvalue=False,highlightthickness=0,bg=panel,fg=fg,troughcolor=field,activebackground=border,bd=0)
            slider.pack(side='left',fill='x',expand=True)
            def slider_change(value,i=i):
                try:
                    if float(fields[i].get())==float(value): return
                except ValueError: pass
                fields[i].set(value)
            def sync_slider(*args,i=i,slider=slider,lo=lo,hi=hi):
                try:
                    value=float(fields[i].get())
                    if lo<=value<=hi and slider.get()!=value: slider.set(value)
                except (ValueError,tk.TclError): pass
            slider.configure(command=slider_change)
            fields[i].trace_add('write',sync_slider)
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

    def reset_element():
        data=c.snapshot()[0]['layout']; data[key.get()]=copy.deepcopy(c.DEFAULT_LAYOUT[key.get()]); c.configure({'layout':data}); load()
    def copy_player(source,dest,mirror=False):
        data=c.snapshot()[0]['layout']; src=data[source]; dst=data[dest]
        if mirror: dst[0]=-src[0]; dst[1]=src[1]; dst[5]={'left':'right','right':'left','center':'center'}[src[5]]
        else: dst[2:5]=src[2:5]
        c.configure({'layout':data}); load()
    tools=ttk.Frame(layout); tools.pack(fill='x')
    for label,fn in [('Reset element',reset_element),('P1 → P2 style',lambda:copy_player('p1','p2')),('P2 → P1 style',lambda:copy_player('p2','p1')),('Mirror P1 → P2',lambda:copy_player('p1','p2',True))]:
        ttk.Button(tools,text=label,command=fn).pack(side='left')
    colors=ttk.Frame(layout); colors.pack(fill='x')
    for label,color in [('White','FFFFFF'),('Gold','F4CC77'),('Pastel blue','A8D5ED'),('Pastel red','F4B6A4')]:
        ttk.Button(colors,text=label,command=lambda color=color:fields[3].set(color)).pack(side='left')
    def preset(export):
        path=(filedialog.asksaveasfilename(parent=w,defaultextension='.json') if export else filedialog.askopenfilename(parent=w,filetypes=[('JSON','*.json')]))
        if not path:return
        try:
            from pathlib import Path
            if export:
                cfg_export=c.snapshot()[0]; Path(path).write_text(json.dumps({'layout':cfg_export['layout'],'templates':{k:c.message_template(cfg_export,k) for k in c.MESSAGE_DEFAULTS}},indent=2),encoding='utf8'); return
            if Path(path).stat().st_size>65536: raise ValueError('Preset too large')
            raw=json.loads(Path(path).read_text(encoding='utf8')); data=c.snapshot()[0]['layout']
            for k,v in raw.get('layout',raw).items():
                if k not in c.DEFAULT_LAYOUT: continue
                x,y,size,color,outline,align=v; x,y,size,outline=map(float,(x,y,size,outline))
                if not(abs(x)<=1000 and abs(y)<=1000 and 8<=size<=60 and 0<=outline<=8 and len(bytes.fromhex(color))==3 and align in ('left','right','center')): raise ValueError('Invalid preset')
                data[k]=[x,y,size,color,outline,align]
            updates={'layout':data}
            if 'templates' in raw:
                if not isinstance(raw['templates'],dict) or any(k not in c.MESSAGE_DEFAULTS or not isinstance(v,str) or len(v)>256 for k,v in raw['templates'].items()): raise ValueError('Invalid templates')
                updates['templates']=raw['templates']
            c.configure(updates); load(); load_message()
        except Exception: messagebox.showerror('Preset','Could not read or write a valid appearance preset.',parent=w)
    presets=ttk.Frame(layout); presets.pack(fill='x')
    ttk.Button(presets,text='Export layout',command=lambda:preset(True)).pack(side='left')
    ttk.Button(presets,text='Import layout',command=lambda:preset(False)).pack(side='left')
    load()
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
        if tabs.select() in (str(general),str(lobby)):
            current,msg=c.snapshot(); status.set(msg); refresh_ft()
            if list(q.get(0,'end'))!=current['queue']: refresh_queue()
            if current['names']!=legacy_names:
                legacy_names[:]=current['names']
                for v,n in zip(names,legacy_names): v.set(n)
        w.after(500,poll)
    def theme(widget):
        kind=widget.winfo_class()
        mapping={'TFrame':'Frame','TLabel':'Label','TCheckbutton':'Checkbutton','TButton':'Button','TNotebook':'Notebook','TEntry':'Entry','TCombobox':'Combobox','TSpinbox':'Spinbox'}
        if kind in mapping: widget.configure(style='Native.T'+mapping[kind])
        elif kind=='Listbox': widget.configure(bg='#122138',fg='#e8f0f8',selectbackground='#24405a')
        for child in widget.winfo_children(): theme(child)
    diag = ttk.Frame(tabs,padding=12); tabs.add(diag,text='Diagnostics')
    ttk.Label(diag,text='Native text diagnostics (session only)').pack(anchor='w')
    report = tk.StringVar()
    ttk.Label(diag,textvariable=report,wraplength=570,justify='left').pack(anchor='w',pady=8)
    def refresh_diag():
        d=c.diagnostics()
        report.set(f"Renderer: {d['status']}\nWorker alive: {d['worker_alive']}\n"
                   f"HUD ticks: {d['ticks']} | last {d['tick_ms']:.2f} ms | peak {d['tick_max_ms']:.2f} ms\n"
                   f"Renderer updates: {d['renderer_updates']} | last {d['renderer_ms']:.1f} ms | peak {d['renderer_max_ms']:.1f} ms\n\n"
                   + ('\n'.join(f'{t} {msg}' for t,msg in d['errors']) or 'No recorded errors')
                   + '\n\n' + c.renderer_probe())
    def copy_diag():
        refresh_diag(); w.clipboard_clear(); w.clipboard_append(report.get())
    ttk.Button(diag,text='Refresh diagnostics',command=refresh_diag).pack(anchor='w')
    ttk.Button(diag,text='Copy diagnostics',command=copy_diag).pack(anchor='w',pady=4)
    def select_tab(tab, element=None):
        w.title('Continuo | In-Game Text' if tab == 'editor' else 'Continuo | Win Score/Queue')
        if tab == 'editor':
            for frame in (layout, animations, notices, name_tab, extras, messages, diag, quote_tab): tabs.tab(frame, state='normal')
            for frame in (general, lobby): tabs.hide(frame)
            if element in c.DEFAULT_LAYOUT:
                key.set(element); preview_text.set(''); load()
            tabs.select(quote_tab if element=='__quotes__' else layout)
        else:
            for frame in (general, lobby): tabs.tab(frame, state='normal')
            for frame in (layout, animations, notices, name_tab, extras, messages, diag, quote_tab): tabs.hide(frame)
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
    from tvcgui.features.frame_data.widgets import apply_titlebar_icon
    apply_titlebar_icon(parent.winfo_toplevel())
    motion=tk.BooleanVar(value=c.snapshot()[0]['lobby_motion'])
    jobs={}
    def animate(widget, option, start, end, duration=240):
        key=(widget,option)
        if key in jobs:
            try: widget.after_cancel(jobs.pop(key))
            except tk.TclError: pass
        if not motion.get():
            widget.configure(**{option:end}); return
        rgb1=widget.winfo_rgb(start); rgb2=widget.winfo_rgb(end)
        steps=max(1,duration//30)
        def frame(i):
            if not widget.winfo_exists(): jobs.pop(key,None); return
            t=1-(1-i/steps)**2
            color='#'+''.join(f'{round((x+(y-x)*t)/257):02x}' for x,y in zip(rgb1,rgb2))
            widget.configure(**{option:color})
            if i<steps and motion.get(): jobs[key]=widget.after(30,lambda:frame(i+1))
            else: widget.configure(**{option:end}); jobs.pop(key,None)
        frame(0)
    def button(parent,text,command=None):
        b=e._button(parent,text,command)
        b.configure(relief='flat',bd=0,pady=5,activebackground='#24405a')
        return b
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
    # Scoped styles: do not change the global ttk theme for other windows.
    style=ttk.Style(parent)
    style.configure('Lobby.TNotebook',background=e._PANEL,borderwidth=0)
    style.configure('Lobby.TNotebook.Tab',background=e._PANEL_2,foreground=e._TEXT,padding=(12,7))
    style.map('Lobby.TNotebook.Tab',background=[('selected','#194257'),('active','#24405a')],foreground=[('selected',e._TEXT)])
    style.configure('Lobby.TCombobox',fieldbackground=e._FIELD,background=e._PANEL_2,foreground=e._TEXT)
    style.map('Lobby.TCombobox',fieldbackground=[('readonly',e._FIELD)],foreground=[('readonly',e._TEXT)],selectbackground=[('readonly',e._FIELD)],selectforeground=[('readonly',e._TEXT)])
    nav=tk.Frame(parent,bg=e._PANEL); nav.pack(fill='x',pady=(0,6))
    body=tk.Frame(parent,bg=e._PANEL); body.pack(fill='both',expand=True)
    pages=[tk.Frame(body,bg=e._PANEL) for _ in range(3)]
    nav_buttons=[]
    def show_page(index):
        for page in pages: page.pack_forget()
        pages[index].pack(fill='both',expand=True)
        for i,b in enumerate(nav_buttons): b.configure(bg='#194257' if i==index else e._PANEL_2,fg=e._TEXT)
    for i,label in enumerate(('Lobby / Rotation','Rules','Display')):
        b=button(nav,label,lambda i=i:show_page(i)); b.pack(side='left',padx=(0,5)); nav_buttons.append(b)
    show_page(0)
    lobby,rules,display=pages
    top = e._card(lobby); top.pack(fill='x', pady=(0,10)); panel=top.inner
    e._label(panel,'CURRENT SET',bold=True,size=12).pack(anchor='w')
    header=tk.Frame(panel,bg=e._PANEL); header.pack(pady=5)
    header.grid_columnconfigure(0,weight=1,uniform='score_names')
    header.grid_columnconfigure(2,weight=1,uniform='score_names')
    header_names=[tk.StringVar(),tk.StringVar()]
    name_labels=[]
    for i,var in enumerate(names):
        def update_header(*_,i=i,var=var):
            value=var.get().strip() or f'Player {i+1}'
            header_names[i].set(value if len(value)<=40 else value[:39]+'…')
        var.trace_add('write',update_header); update_header()
        label=tk.Label(header,textvariable=header_names[i],bg=e._PANEL,fg=e._TEXT,font=('Segoe UI',16,'bold'),anchor='center',wraplength=240)
        label.grid(row=0,column=i*2,sticky='ew',padx=12); name_labels.append(label)
    score_parts=[tk.StringVar(value='0'),tk.StringVar(value='0')]
    score_labels=[]
    for i in range(2):
        label=tk.Label(header,textvariable=score_parts[i],bg=e._PANEL,fg=e._ACCENT,font=('Segoe UI',20,'bold'))
        label.grid(row=1,column=i*2); score_labels.append(label)
    tk.Label(header,text='–',bg=e._PANEL,fg=e._ACCENT,font=('Segoe UI',20,'bold')).grid(row=1,column=1,padx=12)
    def split_score(*_):
        parts=score.get().split(' - ',1)
        if len(parts)==2:
            for var,value in zip(score_parts,parts): var.set(value)
    score.trace_add('write',split_score); split_score()
    def adjust_score(index=None, delta=0, action=None):
        current,_=c.snapshot(); raw=e.get_hud_editor_runtime_state()
        if not current['enabled'] or raw.get('first_to_target') is None or raw.get('first_to_winner'):
            messagebox.showinfo('Score adjustment','Wait for an active, unfinished set.',parent=parent.winfo_toplevel()); return
        old=tuple(raw['first_to_counts'][p] for p in ('P1','P2')); values=list(old)
        if action=='reset': values=[0,0]
        elif action=='swap': values.reverse()
        else: values[index]=max(0,min(999,values[index]+delta))
        complete=max(values)>=current['target']
        if complete and not messagebox.askyesno('Complete set?','This correction reaches the FT target. Complete the set and apply rotation?',parent=parent.winfo_toplevel()): return
        if not c.request_score(old,current['names'],values,complete):
            messagebox.showinfo('Score adjustment','A correction is already pending.',parent=parent.winfo_toplevel())
    for i in range(2):
        side=tk.Frame(header,bg=e._PANEL); side.grid(row=2,column=i*2,pady=(3,0))
        for delta in (-1,1): button(side,'−' if delta<0 else '+',lambda i=i,d=delta:adjust_score(i,d)).pack(side='left',padx=2)
    corrections=tk.Frame(panel,bg=e._PANEL); corrections.pack(pady=(4,0))
    button(corrections,'Swap scores',lambda:adjust_score(action='swap')).pack(side='left',padx=2)
    button(corrections,'Reset scores',lambda:adjust_score(action='reset')).pack(side='left',padx=2)
    notice=tk.StringVar()
    notice_label=tk.Label(panel,textvariable=notice,bg=e._PANEL,fg='#8ce8bb',font=('Segoe UI',10,'bold')); notice_label.pack()
    notice_job=None
    row=tk.Frame(panel,bg=e._PANEL); row.pack(fill='x',pady=4)
    for i,var in enumerate(names):
        side=tk.Frame(row,bg=e._PANEL); side.pack(side='left',fill='x',expand=True,padx=5)
        e._label(side,f'Player {i+1} (optional)',bold=True).pack(anchor='w')
        e._entry(side,var).pack(fill='x')
    display_names=tk.Frame(display,bg=e._PANEL); display_names.pack(fill='x',pady=8)
    visibility_labels={'always':'Always during matches','tournament':'Tournament only','hidden':'Hidden'}
    visibility_vars=[]
    for i in range(2):
        side=tk.Frame(display_names,bg=e._PANEL); side.pack(side='left',fill='x',expand=True,padx=5)
        e._label(side,f'Player {i+1} visibility').pack(anchor='w')
        var=tk.StringVar(value=visibility_labels[cfg['name_options'][i]['visibility']])
        visibility_vars.append(var)
        cb=ttk.Combobox(side,textvariable=var,values=list(visibility_labels.values()),state='readonly',style='Lobby.TCombobox'); cb.pack(fill='x',pady=3)
        def change_visibility(event,i=i,var=var):
            opts=c.snapshot()[0]['name_options']; opts[i]['visibility']=next(k for k,v in visibility_labels.items() if v==var.get()); c.configure({'name_options':opts})
        cb.bind('<<ComboboxSelected>>',change_visibility)
    button(panel,'Swap P1 / P2',lambda:sync_names(c.swap_names())).pack(pady=(0,5))
    display_row=tk.Frame(display,bg=e._PANEL); display_row.pack(fill='x',pady=(0,5))
    e._label(display_row,'Separate set score:').pack(side='left',padx=(0,6))
    score_modes={'named':'Names + score (custom template)','numeric':'Score only (0 - 0)','hidden':'Hidden'}
    score_mode=tk.StringVar(value=score_modes.get(cfg.get('score_display'),'Names + score (custom template)'))
    score_cb=ttk.Combobox(display_row,textvariable=score_mode,values=list(score_modes.values()),state='readonly',width=34,style='Lobby.TCombobox')
    score_cb.pack(side='left',padx=(0,8))
    score_cb.bind('<<ComboboxSelected>>',lambda event:c.configure({'score_display':next(k for k,v in score_modes.items() if v==score_mode.get()), 'casual_score':score_mode.get()!=score_modes['hidden']}))
    winner_visible=tk.BooleanVar(value=cfg.get('winner_visible',True))
    e._check(display_row,'Set victory message',winner_visible).pack(side='left',padx=4)
    winner_visible.trace_add('write',lambda *args:c.configure({'winner_visible':winner_visible.get()}))
    e._label(display,'Separate score also works without First to X. Name visibility is independent.',muted=True).pack(anchor='w')
    opts=tk.Frame(rules,bg=e._PANEL); opts.pack(fill='x')
    e._label(opts,'Set rules',bold=True).pack(side='left')
    e._check(opts,'Preserve cumulative wins',preserve).pack(side='left',padx=8)
    e._check(display,'Rainbow winner',rainbow).pack(anchor='w',padx=8)
    e._check(display,'Enable UI animations',motion).pack(anchor='w',padx=8)
    motion.trace_add('write',lambda *_:c.configure({'lobby_motion':motion.get()}))
    celebration=tk.StringVar(value=str(cfg['lobby_celebration']))
    transition_duration=tk.StringVar(value=str(cfg['lobby_duration']))
    transition_style=tk.StringVar(value=cfg['lobby_style'])
    for label,var,lo,hi,step in [('Victory celebration (seconds)',celebration,0,15,.5),('Player transition (ms)',transition_duration,100,1500,50)]:
        line=tk.Frame(display,bg=e._PANEL); line.pack(fill='x',pady=3)
        e._label(line,label).pack(side='left'); ttk.Spinbox(line,from_=lo,to=hi,increment=step,textvariable=var,width=8).pack(side='right')
    line=tk.Frame(display,bg=e._PANEL); line.pack(fill='x',pady=3)
    e._label(line,'Transition style').pack(side='left')
    ttk.Combobox(line,textvariable=transition_style,values=['both','fade','slide','instant'],state='readonly',style='Lobby.TCombobox').pack(side='right')
    def save_motion():
        try: c.configure({'lobby_celebration':max(0,min(15,float(celebration.get()))),'lobby_duration':max(100,min(1500,int(transition_duration.get()))),'lobby_style':transition_style.get()})
        except ValueError: pass
    auto_commit(display,[celebration,transition_duration],save_motion)
    transition_style.trace_add('write',lambda *_:save_motion())
    def defaults_motion():
        motion.set(True); celebration.set('4'); transition_duration.set('450'); transition_style.set('both'); save_motion()
    button(display,'Restore animation defaults',defaults_motion).pack(anchor='w')
    def apply_target():
        try: n=int(target.get())
        except ValueError: return
        if 1<=n<=999: c.configure({'target':n})
    presets=tk.Frame(panel,bg=e._PANEL); presets.pack(fill='x',pady=5)
    toggle=button(presets,'FIRST TO X: OFF')
    toggle.pack(side='left',padx=(0,12))
    preset_buttons={}
    for n in (2,3,5,10):
        b=button(presets,f'FT{n}',lambda n=n:(target.set(str(n)),apply_target()))
        b.pack(side='left',padx=3); preset_buttons[n]=b
    e._label(presets,'Custom FT').pack(side='left',padx=(16,5))
    field=e._field(presets,target,width=6); field.configure(from_=1); field.pack(side='left')
    hint=tk.StringVar(value='')
    tk.Label(presets,textvariable=hint,bg=e._PANEL,fg=e._MUTED).pack(side='left',padx=8)
    def update_presets(*_):
        try: n=int(target.get())
        except ValueError: n=0
        hint.set('Auto-applied' if 1<=n<=999 else 'Enter 1–999')
        for value,b in preset_buttons.items():
            b.configure(bg='#194257' if value==n else e._ACTIVE,highlightbackground=e._ACCENT if value==n else e._BORDER)
    target.trace_add('write',update_presets); update_presets()
    field.bind('<Return>',lambda event:apply_target())
    field.bind('<FocusOut>',lambda event:apply_target())
    def flip():
        apply_target()
        c.configure({'enabled':not c.snapshot()[0]['enabled']})
        refresh()
    toggle.configure(command=flip)
    auto_commit(parent,[target],apply_target)
    # Session-only names are cheap atomic updates; no timer or disk write.
    # Guard programmatic refreshes and reject edits against a replaced player.
    last_names=list(cfg['names'])
    syncing=False
    def name_changed(index):
        if syncing: return
        value=names[index].get()[:256]
        if c.commit_name(index,last_names[index],value):
            last_names[index]=value
        else:
            sync_names(c.snapshot()[0]['names'])
    def sync_names(values):
        nonlocal syncing
        syncing=True
        try:
            for i,value in enumerate(values):
                last_names[i]=value
                if names[i].get()!=value: names[i].set(value)
        finally: syncing=False
    for i,var in enumerate(names):
        var.trace_add('write',lambda *args,i=i:name_changed(i))
    for var,key in [(preserve,'preserve'),(rainbow,'rainbow'),(requeue,'requeue')]:
        var.trace_add('write',lambda *args,v=var,k=key:c.configure({k:v.get()}))
    dko.trace_add('write',lambda *args:c.configure({'double_ko':int(dko.get())}))
    e._label(rules,'Double KO scoring').pack(anchor='w')
    for value,label in [('0','+0 — neither player gets a win'),('1','+1 — both players get a win')]:
        tk.Radiobutton(rules,text=label,variable=dko,value=value,bg=e._PANEL,fg=e._TEXT,selectcolor=e._FIELD,activebackground=e._PANEL,activeforeground=e._TEXT).pack(anchor='w')
    e._label(rules,'Tied at the target? Continue until one player leads.',muted=True).pack(anchor='w')
    tk.Label(panel,textvariable=status,bg=e._PANEL,fg=e._MUTED,wraplength=950,justify='left').pack(anchor='w')
    card=e._card(lobby); card.pack(fill='x'); box=card.inner
    e._label(box,'WAITING QUEUE',bold=True,size=12).pack(anchor='w')
    q=tk.Listbox(box,height=5,font=('Segoe UI',12),bg=e._FIELD,fg=e._TEXT,selectbackground=e._ACTIVE,highlightthickness=0,relief='flat',exportselection=False); q.pack(fill='both',expand=True,pady=6)
    entry=e._entry(box,tk.StringVar()); entry.pack(fill='x',pady=4)
    def change(action):
        with c.lock:
            current,_=c.snapshot(); queue=current['queue']; sel=q.curselection(); i=sel[0] if sel else -1
            if shown!=queue or drag['index'] is not None: refresh(); return
            if action=='Add' and entry.get().strip(): queue.extend(n.strip()[:256] for n in entry.get().split(',') if n.strip()); entry.delete(0,'end')
            elif action=='Skip next' and queue: queue.append(queue.pop(0))
            elif action=='Remove' and i>=0: queue.pop(i)
            elif action in ('Up','Down') and i>=0:
                j=i+(-1 if action=='Up' else 1)
                if 0<=j<len(queue): queue[i],queue[j]=queue[j],queue[i]; i=j
            elif action in ('P1','P2') and i>=0:
                ns=current['names']; idx=int(action[-1])-1; old=ns[idx]; ns[idx]=queue.pop(i)
                if old and current['requeue']: queue.append(old)
                c.configure({'names':ns,'queue':queue}); sync_names(ns)
            c.configure({'queue':queue}); refresh()
            if 0<=i<len(queue): q.selection_set(i)
    buttons=tk.Frame(box,bg=e._PANEL); buttons.pack(fill='x',pady=5)
    for action in ('Add','Remove','Up','Down','P1','P2','Skip next'): button(buttons,action,lambda a=action:change(a)).pack(side='left',padx=3)
    def bulk():
        from tkinter import simpledialog
        raw=simpledialog.askstring('Add players','Paste names separated by commas or newlines:',parent=parent)
        if raw:
            with c.lock:
                current,_=c.snapshot(); c.configure({'queue':current['queue']+[n.strip()[:256] for n in raw.replace('\n',',').split(',') if n.strip()]})
            refresh()
    def copy_queue():
        current,_=c.snapshot(); parent.clipboard_clear(); parent.clipboard_append('\n'.join(f'{i+1}. {n}' for i,n in enumerate(current['queue'])))
    button(buttons,'Bulk add',bulk).pack(side='left',padx=3)
    button(buttons,'Copy queue',copy_queue).pack(side='left',padx=3)
    # Keep raw names separate from numbered display rows.
    shown=[]
    drag={'index':None,'queue':None,'target':None}
    marker=tk.Frame(q,bg='#69b9e8',height=2)
    def drag_start(event):
        i=q.nearest(event.y); bounds=q.bbox(i) if shown else None
        if not bounds or not bounds[1]<=event.y<bounds[1]+bounds[3]: return 'break'
        q.focus_set(); q.selection_clear(0,'end'); q.selection_set(i)
        drag.update(index=i,queue=list(shown),target=i)
        q.configure(cursor='fleur')
        return 'break'
    def drag_motion(event):
        if drag['index'] is None: return 'break'
        if event.y<0: q.yview_scroll(-1,'units')
        elif event.y>=q.winfo_height(): q.yview_scroll(1,'units')
        j=q.nearest(event.y); bounds=q.bbox(j)
        if bounds:
            after=event.y>=bounds[1]+bounds[3]/2
            slot=j+int(after)
            drag['target']=slot-int(slot>drag['index'])
            marker.place(x=0,y=bounds[1]+(bounds[3] if after else 0)-1,relwidth=1)
            marker.lift()
        return 'break'
    def drag_end(event):
        i=drag['index']; original=drag['queue']
        if i is None: return 'break'
        drag_motion(event); j=drag['target']
        drag.update(index=None,queue=None,target=None)
        marker.place_forget(); q.configure(cursor='')
        if j is not None and i!=j:
            with c.lock:
                current,_=c.snapshot(); items=current['queue']
                if items==original:
                    items.insert(j,items.pop(i)); c.configure({'queue':items})
                else: j=None
        refresh()
        if j is not None and j<len(shown):
            q.selection_clear(0,'end'); q.selection_set(j); q.see(j)
        return 'break'
    def drag_cancel(event):
        drag.update(index=None,queue=None,target=None)
        marker.place_forget(); q.configure(cursor=''); refresh()
        return 'break'
    q.bind('<ButtonPress-1>',drag_start)
    q.bind('<B1-Motion>',drag_motion)
    q.bind('<ButtonRelease-1>',drag_end)
    q.bind('<Escape>',drag_cancel)
    q.bind('<Delete>',lambda event:(change('Remove'),'break')[1])
    q.bind('<Alt-Up>',lambda event:(change('Up'),'break')[1])
    q.bind('<Alt-Down>',lambda event:(change('Down'),'break')[1])
    e._label(box,'Drag to reorder • Delete to remove • Alt+Up/Down to move',muted=True).pack(anchor='w')
    next_label=tk.StringVar(); tk.Label(box,textvariable=next_label,bg=e._PANEL,fg=e._TEXT).pack(anchor='w')
    entry.bind('<Return>',lambda event:change('Add'))
    r=tk.Frame(rules,bg=e._PANEL); r.pack(fill='x',pady=6)
    e._label(r,'Automatic rotation after a completed set',bold=True).pack(anchor='w')
    for value,label in [('winner','Winner stays — replace loser with next queued player'),('loser','Loser stays — replace winner with next queued player'),('both','Replace both players with next two queued players'),('manual','Manual rotation only')]:
        tk.Radiobutton(r,text=label,variable=rule,value=value,command=lambda:c.configure({'rotation':rule.get()}),bg=e._PANEL,fg=e._TEXT,selectcolor=e._FIELD,activebackground=e._PANEL,activeforeground=e._TEXT).pack(anchor='w')
    e._check(rules,'Return outgoing players to back of queue',requeue).pack(anchor='w')
    e._label(rules,'Session only: closing Continuo clears the active set and queue. Native text modifies emulated memory; save states and other tools may interfere.',muted=True,wraplength=950).pack(anchor='w',pady=5)
    last_display=None
    shown_names=list(cfg['names'])
    transition_id=0
    def matchup_motion(new_names, new_counts):
        nonlocal transition_id
        transition_id+=1; token=transition_id
        old_names=list(shown_names)
        shown_names[:]=new_names
        try: old_counts=[int(x.strip()) for x in score.get().split('-')]
        except ValueError: old_counts=list(new_counts)
        settings=c.snapshot()[0]; started=time.monotonic(); duration=max(.1,float(settings['lobby_duration'])/1000); effect=settings['lobby_style']
        def frame(i):
            if token!=transition_id or not header.winfo_exists(): return
            f=min(1,(time.monotonic()-started)/duration) if motion.get() and effect!='instant' else 1
            f=f*f*(3-2*f)
            for j,label in enumerate(name_labels):
                changed=old_names[j]!=new_names[j]
                value=(old_names[j] if f<.5 else new_names[j]) if changed else new_names[j]
                value=value.strip() or f'Player {j+1}'
                header_names[j].set(value if len(value)<=40 else value[:39]+'…')
                strength=abs(2*f-1) if changed and effect in ('both','fade') else 1
                rgb1=label.winfo_rgb(e._PANEL); rgb2=label.winfo_rgb(e._TEXT)
                color='#'+''.join(f'{round((a+(b-a)*strength)/257):02x}' for a,b in zip(rgb1,rgb2))
                offset=round(36*(1-abs(2*f-1))) if changed and effect in ('both','slide') else 0; label.configure(fg=color)
                label.grid_configure(padx=(12+offset,12) if j else (12,12+offset))
            score.set(' - '.join(str(round(a+(b-a)*f)) for a,b in zip(old_counts,new_counts)))
            if f<1: header.after(16,lambda:frame(i+1))
        frame(0)
    def refresh():
        nonlocal last_display, notice_job, transition_id
        current,msg=c.snapshot(); active=current['enabled']; raw=e.get_hud_editor_runtime_state(); view,state,event=c.presentation(raw); counts=state.get('first_to_counts',{})
        if not active:
            set_status='First to X inactive. Ordinary scorekeeping is available.'
        elif state.get('first_to_target') is None:
            set_status=f"First to {current['target']} enabled — waiting for eligible game state."
        else:
            set_status=str(state.get('first_to_result') or f"First to {current['target']} active.")
        if active and c.manual_hud_sync_active():
            set_status += " | Native wins synced to set"
        display=(f"{counts.get('P1',0)} - {counts.get('P2',0)}",active,set_status)
        changed_match = view['names'] != shown_names
        if last_display is None or display[0]!=last_display[0]:
            if not changed_match:
                if last_display is not None and display[0]!=last_display[0]: transition_id+=1
                score.set(display[0])
            if last_display is not None:
                for label in score_labels: animate(label,'fg','#ffffff',e._ACCENT,300)
        if last_display is not None and changed_match:
            incoming=[n for n,old in zip(view['names'],shown_names) if n and n!=old]
            if incoming:
                notice.set(' / '.join(incoming)+' enters the match')
                if notice_job is not None: parent.after_cancel(notice_job)
                notice_job=parent.after(1800,lambda:notice.set(''))
        if last_display is not None and display[2]!=last_display[2] and state.get('first_to_winner'):
            for label in score_labels: animate(label,'fg','#8ce8bb',e._ACCENT,650)
            winner_index=0 if state['first_to_winner']=='P1' else 1
            notice.set((view['names'][winner_index] or f'Player {winner_index+1}')+' wins the set!')
            if notice_job is not None: parent.after_cancel(notice_job)
            notice_job=parent.after(round(1000*float(current['lobby_celebration'])),lambda:notice.set(''))
        if last_display is None or active!=last_display[1]:
            toggle.configure(text='FIRST TO X: ON' if active else 'FIRST TO X: OFF',bg='#173d32' if active else e._PANEL_2,fg='#8ce8bb' if active else e._TEXT)
        if last_display is None or display[2]!=last_display[2]: status.set(display[2])
        last_display=display
        if current['names']!=last_names: sync_names(current['names'])
        if changed_match: matchup_motion(view['names'], (counts.get('P1',0),counts.get('P2',0)))
        elif event and view['names'] != current['names']:
            for i,n in enumerate(view['names']): header_names[i].set(n or f'Player {i+1}')
        for i,var in enumerate(visibility_vars):
            value=visibility_labels[current['name_options'][i]['visibility']]
            if var.get()!=value: var.set(value)
        value=score_modes[current['score_display']] if c.score_enabled(current) else score_modes['hidden']
        if score_mode.get()!=value: score_mode.set(value)
        next_label.set('Next: '+(current['queue'][0] if current['queue'] else 'No waiting players')+'  |  '+str(len(current['queue']))+' waiting  |  '+current['rotation'].title()+' stays' if current['rotation'] in ('winner','loser') else 'Next: '+(current['queue'][0] if current['queue'] else 'No waiting players')+'  |  '+current['rotation'].title())
        if drag['index'] is None and shown!=current['queue']:
            selected=q.curselection(); old=list(shown); name=old[selected[0]] if selected and selected[0]<len(old) else None
            shown[:]=current['queue']
            q.delete(0,'end')
            for i,n in enumerate(shown): q.insert('end',f'≡  {i+1}.  {n}'+('   — Next to play' if i==0 else ''))
            if old and motion.get(): animate(q,'bg','#20334a',e._FIELD,240)
            if name is not None and current['queue'].count(name)==1:
                q.selection_set(current['queue'].index(name))
    def poll():
        if parent.winfo_exists(): refresh(); parent.after(100,poll)
    poll()


_quick_window=None

def open_quick_display():
    tk_call(_show_quick_display)

def _show_quick_display(root):
    global _quick_window
    from tvcgui.features.overlay import editor as e
    if _quick_window is not None and _quick_window.winfo_exists():
        _quick_window.lift(); return
    w=_quick_window=tk.Toplevel(root)
    from tvcgui.features.frame_data.widgets import apply_titlebar_icon
    apply_titlebar_icon(w,root)
    w.title('Continuo | Quick Display'); w.geometry('460x510'); w.configure(bg=e._BG)
    panel=e._card(w); panel.pack(fill='both',expand=True,padx=12,pady=12); box=panel.inner
    cfg,_=c.snapshot(); last=list(cfg['names']); syncing=False
    names=[tk.StringVar(value=n) for n in last]
    def edit(i):
        if syncing: return
        value=names[i].get()[:256]
        if c.commit_name(i,last[i],value): last[i]=value
    for i,var in enumerate(names):
        e._label(box,f'Player {i+1}').pack(anchor='w')
        e._entry(box,var).pack(fill='x',pady=(0,5))
        var.trace_add('write',lambda *args,i=i:edit(i))
    def toggle_names():
        cfg,_=c.snapshot(); opts=cfg['name_options']
        value='hidden' if all(o['visibility']=='always' for o in opts) else 'always'
        for o in opts: o['visibility']=value
        c.configure({'name_options':opts}); refresh()
    def toggle_score():
        cfg,_=c.snapshot(); on=c.score_enabled(cfg) and cfg['score_display']=='named'
        c.configure({'casual_score':not on,'score_display':'hidden' if on else 'named'}); refresh()
    def toggle_music():
        cfg,_=c.snapshot(); c.configure({'music_popup':not cfg['music_popup']}); refresh()
    def toggle_quotes():
        cfg,_=c.snapshot(); settings=quotes.settings(cfg)
        settings['enabled']=not bool(settings['enabled'])
        c.configure({'quotes':settings}); refresh()
    buttons=[]
    for label,fn in [('Show names next to wins',toggle_names),('Show named X-X score',toggle_score),('Show custom music notification',toggle_music),('Show win quotes',toggle_quotes)]:
        row=tk.Frame(box,bg=e._PANEL); row.pack(fill='x',pady=3)
        e._label(row,label).pack(side='left'); b=e._button(row,'OFF',fn,width=7); b.pack(side='right'); buttons.append(b)
    e._button(box,'Win Quotes settings',open_quotes).pack(anchor='w',pady=3)
    score=tk.StringVar(value='0 - 0')
    tk.Label(box,textvariable=score,bg=e._PANEL,fg=e._ACCENT,font=('Segoe UI',22,'bold')).pack(pady=4)
    e._button(box,'Reset Score',c.reset_score).pack()
    def refresh():
        nonlocal syncing
        cfg,_=c.snapshot(); syncing=True
        try:
            for i,n in enumerate(cfg['names']):
                last[i]=n
                if names[i].get()!=n: names[i].set(n)
        finally: syncing=False
        flags=[all(o['visibility']=='always' for o in cfg['name_options']),c.score_enabled(cfg) and cfg['score_display']=='named',cfg['music_popup'],bool(quotes.settings(cfg)['enabled'])]
        for b,on in zip(buttons,flags): b.configure(text='ON' if on else 'OFF',bg='#173d32' if on else e._PANEL_2,fg='#8ce8bb' if on else e._TEXT)
        counts=e.get_hud_editor_runtime_state()['first_to_counts']; score.set(f"{counts['P1']} - {counts['P2']}")
    def poll():
        if w.winfo_exists(): refresh(); w.after(500,poll)
    poll()

def open_quotes():
    tk_call(lambda root: _show(root, 'editor', '__quotes__'))


def _build_quotes(box, w):
    from tvcgui.features.overlay import editor as e
    cfg=quotes.settings(c.snapshot()[0]); roster={n:i for i,n in quotes.ROSTER.items()}
    def update(**kw):
        current=quotes.settings(c.snapshot()[0]); current.update(kw); c.configure({'quotes':current})
    e._label(box,'WIN QUOTES',bold=True,size=12).pack(anchor='w',pady=(0,6))
    enabled=tk.BooleanVar(value=cfg['enabled'])
    tk.Checkbutton(box,text='Show win quotes after victory',variable=enabled,command=lambda:update(enabled=enabled.get()),bg=e._PANEL,fg=e._TEXT,selectcolor=e._FIELD,activebackground=e._PANEL).pack(anchor='w')
    ratio=tk.IntVar(value=cfg['ratio']); ratio_label=tk.StringVar()
    def change_ratio(*args):
        n=ratio.get(); ratio_label.set(f'General {100-n}%   |   Character-specific {n}%'); update(ratio=n)
    tk.Label(box,textvariable=ratio_label,bg=e._PANEL,fg=e._TEXT).pack(anchor='w')
    tk.Scale(box,from_=0,to=100,orient='horizontal',variable=ratio,showvalue=False,bg=e._PANEL,fg=e._TEXT,highlightthickness=0,command=change_ratio).pack(fill='x'); ratio_label.set(f'General {100-ratio.get()}%   |   Character-specific {ratio.get()}%')
    e._label(box,'Quotes appear after KO and stay until match exit.').pack(anchor='w',pady=(2,4))
    e._label(box,'Quote source').pack(anchor='w'); source=tk.StringVar(value=cfg['source'])
    src=ttk.Combobox(box,textvariable=source,values=['Original only','Original + Custom','Prefer Custom','Custom only'],state='readonly'); src.pack(fill='x'); src.bind('<<ComboboxSelected>>',lambda ev:update(source=source.get()))
    e._button(box,'Customize quote appearance',lambda:open_editor('quote')).pack(anchor='w',pady=5)
    e._label(box,'Browse original quotes / choose custom context',bold=True).pack(anchor='w',pady=(8,2))
    speaker=tk.StringVar(value='Ryu'); kind=tk.StringVar(value='general'); target=tk.StringVar(value='Chun-Li')
    for label,var,values in [('Speaker',speaker,list(roster)),('Context',kind,['general','matchup','teammate']),('Target (ignored for general)',target,list(roster))]:
        row=tk.Frame(box,bg=e._PANEL); row.pack(fill='x',pady=2); e._label(row,label).pack(side='left'); ttk.Combobox(row,textvariable=var,values=values,state='readonly',width=23).pack(side='right')
    e._label(box,'Original Quote Browser',bold=True).pack(anchor='w',pady=(6,2))
    browser_status=tk.StringVar()
    tk.Label(box,textvariable=browser_status,bg=e._PANEL,fg=e._TEXT,anchor='w',justify='left',wraplength=530).pack(fill='x')
    browser_frame=tk.Frame(box,bg=e._PANEL); browser_frame.pack(fill='x')
    browser=tk.Listbox(browser_frame,height=4,bg=e._FIELD,fg=e._TEXT,exportselection=False)
    browser_bar=ttk.Scrollbar(browser_frame,orient='vertical',command=browser.yview)
    browser.configure(yscrollcommand=browser_bar.set); browser_bar.pack(side='right',fill='y'); browser.pack(side='left',fill='both',expand=True)
    preview=tk.Text(box,height=4,bg=e._FIELD,fg=e._TEXT,wrap='word',state='disabled'); preview.pack(fill='x',pady=3)
    originals=[]
    def selected_original():
        sel=browser.curselection()
        return originals[sel[0]] if sel and sel[0]<len(originals) else None
    def show_original(ev=None):
        item=selected_original()
        preview.configure(state='normal'); preview.delete('1.0','end')
        if item: preview.insert('1.0',item['text'])
        preview.configure(state='disabled')
        copy_button.configure(state='normal' if item else 'disabled')
    def refresh_original(*args):
        originals[:]=quotes.original_quotes(roster.get(speaker.get()),kind.get(),roster.get(target.get()))
        browser.delete(0,'end')
        for item in originals:
            browser.insert('end',f"Slot {item['slot']} | {item['text']}")
        note='General slot meanings are provisional.' if kind.get()=='general' else 'Only eligible original quotes are shown.'
        browser_status.set(f'{len(originals)} original quote(s). {note}' if originals else 'No eligible original quote for this context. You can still create your own.')
        if originals: browser.selection_set(0)
        show_original()
    def copy_original():
        item=selected_original()
        if not item: return
        if entry.get('1.0','end-1c').strip() and not messagebox.askyesno('Win Quotes','Replace the current draft with this original quote?',parent=w): return
        listing.selection_clear(0,'end'); entry.delete('1.0','end'); entry.insert('1.0',item['text']); entry.focus_set()
    copy_button=e._button(box,'Use as custom draft',copy_original); copy_button.pack(anchor='w',pady=(0,5))
    browser.bind('<<ListboxSelect>>',show_original)
    e._label(box,'Custom quotes (up to 240 characters)',bold=True).pack(anchor='w')
    entry=tk.Text(box,height=4,bg=e._FIELD,fg=e._TEXT,insertbackground=e._TEXT,wrap='word'); entry.pack(fill='x',pady=4)
    list_frame=tk.Frame(box,bg=e._PANEL); list_frame.pack(fill='x')
    listing=tk.Listbox(list_frame,height=6,bg=e._FIELD,fg=e._TEXT,exportselection=False)
    list_bar=ttk.Scrollbar(list_frame,orient='vertical',command=listing.yview); listing.configure(yscrollcommand=list_bar.set)
    list_bar.pack(side='right',fill='y'); listing.pack(side='left',fill='both',expand=True)
    def refresh():
        listing.delete(0,'end')
        for item in quotes.settings(c.snapshot()[0])['custom']:
            listing.insert('end',f"{quotes.ROSTER[item['speaker']]} | {item['kind']} | {quotes.ROSTER.get(item['target'],'-')} | {item['text']}")
    def selection():
        sel=listing.curselection(); return sel[0] if sel else None
    def load_selected(ev=None):
        i=selection()
        if i is None:return
        item=quotes.settings(c.snapshot()[0])['custom'][i]; speaker.set(quotes.ROSTER[item['speaker']]); kind.set(item['kind']); target.set(quotes.ROSTER.get(item['target'],'Chun-Li')); entry.delete('1.0','end'); entry.insert('1.0',item['text'])
    listing.bind('<<ListboxSelect>>',load_selected)
    def save_item(replace=False):
        items=quotes.settings(c.snapshot()[0])['custom']; item=dict(speaker=roster[speaker.get()],kind=kind.get(),target=roster[target.get()],text=entry.get('1.0','end-1c'))
        i=selection()
        if replace and i is not None: items[i]=item
        else: items.append(item)
        try: update(custom=quotes.validate_custom(items)); refresh()
        except ValueError as exc: messagebox.showerror('Win Quotes',str(exc),parent=w)
    def remove():
        i=selection()
        if i is not None:
            items=quotes.settings(c.snapshot()[0])['custom']; del items[i]; update(custom=items); refresh()
    def transfer(export):
        try:
            if export:
                path=filedialog.asksaveasfilename(parent=w,defaultextension='.json',filetypes=[('Quote pack','*.json')])
                if path: Path(path).write_text(json.dumps(quotes.settings(c.snapshot()[0])['custom'],indent=2),encoding='utf8')
            else:
                path=filedialog.askopenfilename(parent=w,filetypes=[('Quote pack','*.json')])
                if path:
                    if Path(path).stat().st_size>2_000_000: raise ValueError('Quote pack too large')
                    items=quotes.validate_custom(json.loads(Path(path).read_text(encoding='utf8')))
                    update(custom=quotes.validate_custom(quotes.settings(c.snapshot()[0])['custom']+items)); refresh()
        except (OSError,ValueError,TypeError) as exc: messagebox.showerror('Win Quotes',str(exc),parent=w)
    buttons=tk.Frame(box,bg=e._PANEL); buttons.pack(fill='x',pady=4)
    for label,fn in [('Add',save_item),('Update',lambda:save_item(True)),('Remove',remove),('Import',lambda:transfer(False)),('Export',lambda:transfer(True))]: e._button(buttons,label,fn).pack(side='left',padx=2)
    refresh()
    for var in (speaker,kind,target): var.trace_add('write',refresh_original)
    refresh_original()
