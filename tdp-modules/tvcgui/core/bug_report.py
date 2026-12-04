"""Opt-in, bounded local diagnostic export. No network or periodic work."""
import collections
import datetime
import json
import platform
import sys
import threading
import traceback
import zipfile
import re
from pathlib import Path

_errors = collections.deque(maxlen=32)
_window = None

def record(source, exc):
    # Stack locations only: exception messages and source lines can contain secrets.
    frames = traceback.extract_tb(exc.__traceback__, limit=12)
    _errors.append(dict(time=datetime.datetime.now().isoformat(timespec='seconds'),
                        source=source, error=type(exc).__name__,
                        stack=[f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in frames]))

def install_thread_hook():
    old = threading.excepthook
    def hook(args):
        record('background thread', args.exc_value)
        old(args)
    threading.excepthook = hook

def collect(category, description, advanced=False):
    report = {'summary': {'category':category, 'description':description, 'time':datetime.datetime.now().isoformat(),
                          'os':platform.system(), 'os_release':platform.release(), 'python':platform.python_version(),
                          'packaged':bool(getattr(sys,'frozen',False)), 'schema':1},
              'errors':list(_errors.copy())}
    def section(name, fn):
        try: report[name] = fn()
        except Exception as exc: report[name] = {'unavailable':type(exc).__name__}
    def tournament():
        from tvcgui.features.native_tournament import controller as c
        d = c.diagnostics()
        # Native error messages may contain paths; retain only source and exception class.
        d['errors'] = [(t, ':'.join(m.split(':',2)[:2])) for t,m in d.get('errors',[])]
        d['status'] = d['status'] if d['status'] in ('Disabled','Hidden','Native HUD active') else 'Other (see errors)'
        if c.lock.acquire(blocking=False):
            try:
                d['settings'] = {k:c.config.get(k) for k in ('enabled','target','preserve','rotation','double_ko','requeue','music_popup','animation','duration','autofit','rainbow')}
                d['queue_length'] = len(c.config['queue'])
                d['name_lengths'] = [len(n) for n in c.config['names']]
                d['winner'] = c._result
            finally: c.lock.release()
        else: d['settings'] = 'Controller busy'
        return d
    def music():
        from tvcgui.features.audio.music_player import controller as m
        if not m._lock.acquire(blocking=False): return {'busy':True}
        try:
            return {'enabled':m.enabled,'desired_enabled':m._desired_enabled,'scene':m._observed.get('scene'),
                    'stage':m._observed.get('stage'),'track_active':bool(m._current_file),
                    'bgm_verified':m._native_zero_confirmed,'transition_ready':m._transition_ready,
                    'match_serial':m._match_serial,'played_match_serial':m._played_match_serial}
        finally: m._lock.release()
    def dolphin():
        from tvcgui.platform.dolphin import connection_info
        d=connection_info()
        return {k:d.get(k) for k in ('hooked','mem2_latched')}
    section('native_tournament',tournament); section('music',music); section('dolphin',dolphin)
    from tvcgui.runtime import state_service
    section('runtime_state',state_service.diagnostics)
    from tvcgui.runtime import performance as _perf_monitor  # CONTINUO_V29_PERFORMANCE
    section('performance',lambda:_perf_monitor.reports(detailed=True))
    if advanced:
        def native_words():
            from tvcgui.features.native_tournament import installer as n
            if n.read(0x80000000,6)!=b'STKE08': return {'unavailable':'Game not verified'}
            return {'owned':n.owned(), 'state':n.u(n.MARK+24),'phase':n.u(n.MARK+68),
                    'attempts':n.u(n.MARK+468),'returns':n.u(n.MARK+472),'enabled':n.u(n.MARK+480)}
        section('advanced_native',native_words)
    return report

def export(path, report):
    path=Path(path)
    tmp=path.with_name(path.name+'.tmp')
    try:
        with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
            for key,value in report.items(): z.writestr(key+'.json',json.dumps(value,indent=2,default=str))
        tmp.replace(path)
    finally:
        if tmp.exists(): tmp.unlink()

def open_window():
    from tvcgui.core.tk_host import tk_call
    tk_call(_show)

def _show(root):
    global _window
    import tkinter as tk
    from tkinter import ttk, filedialog
    from tvcgui.core.tk_host import tk_call
    if _window is not None and _window.winfo_exists():
        _window.lift(); return
    w=_window=tk.Toplevel(root); w.title('Continuo | Report a Bug'); w.geometry('620x470'); w.configure(bg='#101827')
    def label(s): tk.Label(w,text=s,bg='#101827',fg='#e8f0f8',wraplength=580,justify='left').pack(anchor='w',padx=14,pady=5)
    label('Report a Bug — export locally and send the report to the developer.')
    category=ttk.Combobox(w,state='readonly',values=('Other / Unknown','Custom Music','Tournament / Queue','In-Game Text','Performance / Freezing','Dolphin Connection','Core HUD')); category.current(0); category.pack(fill='x',padx=14)
    label('What happened? Avoid including personal information.')
    desc=tk.Text(w,height=6,bg='#192638',fg='#e8f0f8',insertbackground='white'); desc.pack(fill='x',padx=14)
    advanced=tk.BooleanVar(value=False)
    tk.Checkbutton(w,text='Include read-only native renderer counters',variable=advanced,bg='#101827',fg='#e8f0f8',selectcolor='#192638',activebackground='#101827',activeforeground='white').pack(anchor='w',padx=14,pady=8)
    label('Includes feature state, timings and recent errors. No names, song paths, raw RAM, or automatic uploads. Your description is included verbatim.')
    status=tk.StringVar(value='Ready'); tk.Label(w,textvariable=status,bg='#101827',fg='#e8f0f8',wraplength=580).pack(pady=6)
    buttons=tk.Frame(w,bg='#101827'); buttons.pack()
    def open_perf():
        from tvcgui.ui.performance_window import open_window
        open_window(root)
    ttk.Button(buttons,text='Performance Monitor',command=open_perf).pack(side='left',padx=5)
    def start(copy):
        path=None if copy else filedialog.asksaveasfilename(parent=w,defaultextension='.zip',initialfile='Continuo_BugReport_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip',filetypes=[('ZIP report','*.zip')])
        if not copy and not path:return
        args=(category.get(),desc.get('1.0','end-1c'),advanced.get())
        for b in (copy_btn,export_btn):b.configure(state='disabled')
        status.set('Collecting report…')
        def work():
            result=None; error=None
            try:
                report=collect(*args)
                if copy: result=json.dumps(report,indent=2,default=str)
                else: export(path,report)
            except Exception as exc: error=type(exc).__name__; record('bug report',exc)
            def finish(_):
                if not w.winfo_exists():return
                if result is not None: w.clipboard_clear(); w.clipboard_append(result)
                status.set('Report failed: '+error if error else 'Copied to clipboard' if copy else 'Report saved. Attach the ZIP to your bug report.')
                for b in (copy_btn,export_btn):b.configure(state='normal')
            tk_call(finish)
        threading.Thread(target=work,daemon=True,name='BugReportExport').start()
    copy_btn=ttk.Button(buttons,text='Copy Report',command=lambda:start(True)); copy_btn.pack(side='left',padx=5)
    export_btn=ttk.Button(buttons,text='Export ZIP',command=lambda:start(False)); export_btn.pack(side='left',padx=5)
