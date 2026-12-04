"""Small Tk window, refreshed only while open; no guest-memory reads."""
from __future__ import annotations

import json
import time
from pathlib import Path
from tvcgui.runtime import performance as perf

_window=None


def open_window(root):
    global _window
    import tkinter as tk
    from tkinter import ttk, filedialog
    if _window is not None and _window.winfo_exists():
        _window.lift(); return
    w=_window=tk.Toplevel(root)
    w.title('Continuo | Performance Monitor')
    w.geometry('780x570')
    status=tk.StringVar(value='')
    ttk.Label(w,textvariable=status,wraplength=740).pack(fill='x',padx=12,pady=8)
    next_enabled=tk.BooleanVar(value=perf.FLAG.is_file())
    def toggle():
        try:
            perf.set_next_launch(next_enabled.get())
            feedback.set('Restart Continuo and its overlays to apply.')
        except OSError as exc:
            feedback.set('Could not save preference: '+type(exc).__name__)
    ttk.Checkbutton(w,text='Enable performance capture on next launch',variable=next_enabled,command=toggle).pack(anchor='w',padx=12)
    feedback=tk.StringVar(value='')
    ttk.Label(w,textvariable=feedback).pack(anchor='w',padx=12)
    text=tk.Text(w,font=('Consolas',10),wrap='none',height=23)
    text.pack(fill='both',expand=True,padx=12,pady=8)
    def display():
        if not w.winfo_exists(): return
        try:
            report=perf.reports()
            status.set(('Capture active — timings include measurement overhead.' if report['enabled'] else
                        'Capture disabled. Enable above and restart; no hot-path instrumentation is active.')+
                       ('  Log error: '+report['reporter_error'] if report['reporter_error'] else ''))
            lines=[]
            for rows in report['histories'].values():
                if not rows: continue
                r=rows[-1]; age=max(0,time.time()-r['time']); dt=max(.001,r['interval_sec']); metrics=r['metrics']
                read=[m for m in metrics if m['name']=='guest.read']; write=[m for m in metrics if m['name']=='guest.write']
                mib=lambda v:'n/a' if v is None else f'{v/1048576:.1f} MiB'
                lines.append(f"{r['role'].upper()}  PID {r['pid']}  CPU {r['cpu_pct_one_core']:.1f}% of one core  RSS {mib(r['rss_bytes'])}  threads {r['thread_count']}"+('  [stale]' if age>3 else ''))
                lines.append(f"  Guest reads {sum(m['calls'] for m in read)/dt:,.0f}/s  writes {sum(m['calls'] for m in write)/dt:,.0f}/s  read bytes {sum(m['transferred_bytes'] for m in read)/dt/1048576:.2f} MiB/s")
                if r.get('dolphin'):
                    d=r['dolphin']; lines.append(f"  Dolphin CPU {d['cpu_pct_one_core']}% of one core  RSS {mib(d['rss_bytes'])}")
                for t in r['thread_cpu'][:5]:
                    lines.append(f"  CPU thread {t['name'][:37]:37s} {t['cpu_pct_one_core']:6.2f}%")
                selected=[m for m in metrics if m['name'] in ('gui.frame','overlay.present','sampler.combat.tick','sampler.action.tick','audio.ax.apply','state.sample')]
                for m in selected:
                    lines.append(f"  {m['name']:25s} {m['calls']/dt:8.1f}/s  mean {m['mean_ms']:7.3f} ms  max {m['max_ms']:7.3f} ms")
                lines.append('')
            if not lines:lines=['No samples yet.']
            text.configure(state='normal');text.delete('1.0','end');text.insert('1.0','\n'.join(lines));text.configure(state='disabled')
        except Exception as exc:
            feedback.set('Monitor unavailable: '+type(exc).__name__)
        w.after(2000,display)
    def export():
        path=filedialog.asksaveasfilename(parent=w,defaultextension='.json',initialfile='Continuo_Performance.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            Path(path).write_text(json.dumps(perf.reports(detailed=True),indent=2),encoding='utf-8')
            feedback.set('Capture exported locally.')
        except Exception as exc:
            feedback.set('Export failed: '+type(exc).__name__)
    ttk.Button(w,text='Export recent samples',command=export).pack(pady=5)
    display()
