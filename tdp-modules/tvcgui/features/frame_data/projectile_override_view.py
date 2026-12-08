"""Explicit site-specific edits using the existing scoped edit journal."""
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog
from . import native_projectiles as NP, projectile_editable as EDIT
from .edit_history import tracked_call


def open_overrides(owner):
    from tvcgui.platform.dolphin import rbytes,wbytes
    mv=owner._selected_move or {};hit=mv.get('_proj_hit') or {}
    if not hit.get('atlas_catalog_edit') or not hit.get('atlas_override_labels'):
        messagebox.showinfo('Script overrides','Select a live projectile variant with cataloged preparation overrides.',parent=owner.root);return
    win=tk.Toplevel(owner.root);win.title('Projectile script overrides');win.geometry('880x490')
    outer=ttk.Frame(win,padding=10);outer.pack(fill='both',expand=True)
    ttk.Label(outer,text=hit.get('move','Projectile'),font=('Segoe UI',13,'bold')).pack(anchor='w')
    ttk.Label(outer,text='Edits affect a creation-command site, including every action that shares that site. Raw action references and flags are experimental.',wraplength=820).pack(anchor='w',pady=5)
    frame=ttk.Frame(outer);frame.pack(fill='both',expand=True);frame.rowconfigure(0,weight=1);frame.columnconfigure(0,weight=1)
    tree=ttk.Treeview(frame,columns=('operand','value','offset'),show='headings');tree.grid(row=0,column=0,sticky='nsew');scroll=ttk.Scrollbar(frame,command=tree.yview);scroll.grid(row=0,column=1,sticky='ns');tree.configure(yscrollcommand=scroll.set)
    for k,w in [('operand',550),('value',120),('offset',100)]:tree.heading(k,text=k.title());tree.column(k,width=w)
    def fresh():
        binding=owner._bound_actor();h=NP.verify_live(rbytes,binding[1],hit)
        if owner._bound_actor()!=binding:raise ValueError('Fighter changed during verification')
        return binding,h
    def refresh():
        try:
            _,h=fresh();tree.delete(*tree.get_children())
            for k,label in h['atlas_override_labels'].items():
                p,t=h['atlas_field_map'][k];v=h[k];tree.insert('','end',iid=k,values=(label,f'{v:g}' if t=='f' else hex(v),hex(p)))
        except Exception as e:messagebox.showerror('Script overrides',str(e),parent=win)
    def edit(_event=None):
        selected=tree.selection()
        if not selected:return
        k=selected[0]
        try:
            binding,h=fresh();p,t=h['atlas_field_map'][k]
            text=simpledialog.askstring('Edit script operand',h['atlas_override_labels'][k],initialvalue=str(h[k]) if t=='f' else hex(h[k]),parent=win)
            if text is None:return
            binding2,h=fresh()
            if binding2!=binding:raise ValueError('Fighter changed during edit')
            blob=EDIT.payload(h,k,float(text) if t=='f' else int(text,0));addr=EDIT.address(h,k)
            if not tracked_call(owner,mv,wbytes,addr,blob):raise ValueError('Write failed')
            owner._refresh_projectile_aliases();owner._refresh_visible_inspector_tab();refresh()
        except Exception as e:messagebox.showerror('Script overrides',str(e),parent=win)
    tree.bind('<Double-1>',edit)
    bar=ttk.Frame(outer);bar.pack(fill='x',pady=6);ttk.Button(bar,text='Edit selected',command=edit).pack(side='left');ttk.Button(bar,text='Refresh',command=refresh).pack(side='left',padx=5);ttk.Button(bar,text='Close',command=win.destroy).pack(side='right');refresh()
    return win
