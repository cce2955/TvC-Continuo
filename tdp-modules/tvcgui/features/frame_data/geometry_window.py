"""Explicit live collision/bone inspector; no writes from refresh callbacks."""
import tkinter as tk
from tkinter import ttk,simpledialog,messagebox
from .geometry_tools import live_bones,live_attack_boxes,set_descriptor,set_matrix,exact
import struct

def open_geometry_window(parent,base,guard,read,write,slot):
    win=tk.Toplevel(parent);win.title(f'Live bones & collision — {slot}');win.geometry('1040x550')
    tabs=ttk.Notebook(win);tabs.pack(fill='both',expand=True,padx=8,pady=8)
    bones=ttk.Frame(tabs);attack=ttk.Frame(tabs);tabs.add(bones,text='Bone / hurtbox properties');tabs.add(attack,text='Current attack hitboxes')
    status=tk.StringVar(value='Reading current fighter…');ttk.Label(win,textvariable=status,wraplength=980).pack(fill='x',padx=8,pady=5)
    controls=ttk.Frame(bones);controls.pack(fill='x');rows={};running=True
    def make_tree(parent,cols):
        frame=ttk.Frame(parent);frame.pack(fill='both',expand=True)
        tree=ttk.Treeview(frame,columns=[k for k,_,_ in cols],show='headings',selectmode='browse');tree.grid(row=0,column=0,sticky='nsew')
        sy=ttk.Scrollbar(frame,orient='vertical',command=tree.yview);sy.grid(row=0,column=1,sticky='ns');tree.configure(yscrollcommand=sy.set)
        sx=ttk.Scrollbar(frame,orient='horizontal',command=tree.xview);sx.grid(row=1,column=0,sticky='ew');tree.configure(xscrollcommand=sx.set)
        frame.rowconfigure(0,weight=1);frame.columnconfigure(0,weight=1)
        for k,label,w in cols:tree.heading(k,text=label);tree.column(k,width=w,stretch=False)
        return tree
    tree=make_tree(bones,[('id','Bone / descriptor',120),('ptr','Matrix address',115),('type','Type',65),('x','Local X',85),('y','Local Y',85),('z','Local Z',85),('r','Hurtbox radius',105),('matrix','Matrix (3×4)',470)])
    attack_tree=make_tree(attack,[('id','Hitbox',90),('state','State',120),('x','World X',120),('y','World Y',120),('radius','Live radius',120),('addr','Radius address',140)])
    ttk.Label(attack,text='Live allocated attack shapes only; attack animations may regenerate these values. Edit the move geometry for persistent changes.').pack(fill='x',padx=6)
    def sync(t,items):
        existing=set(t.get_children());new=set(items)
        for k in existing-new:t.delete(k)
        for k,v in items.items():
            if t.exists(k):t.item(k,values=v)
            else:t.insert('','end',iid=k,values=v)
    def refresh():
        guard();r=live_bones(read,base);rows.clear();rows.update({str(a['index']):a for a in r})
        sync(tree,{str(a['index']):(a['index'],f"0x{a['ptr']:08X}",f"0x{a['type']:X}",*(f'{v:.4g}' for v in a['local']),f"{a['radius']:.4g}",', '.join(f'{v:.3g}' for v in a['matrix'])) for a in r})
        shapes=live_attack_boxes(read,base);sync(attack_tree,{str(a['index']):(a['index']+1,'Active' if a['flag']&3==3 else 'Allocated',f"{a['x']:.5g}",f"{a['y']:.5g}",f"{a['radius']:.5g}",f"0x{a['address']:08X}") for a in shapes})
        status.set(f'{len(r)} live skeletal descriptors | {len(shapes)} allocated attack shapes. Select a bone to edit. No named skeleton mapping is assumed.')
    def selected():
        sel=tree.selection()
        if not sel:raise ValueError('Select a bone descriptor first')
        guard();key=int(sel[0]);return next(a for a in live_bones(read,base) if a['index']==key)
    def edit_descriptor(_evt=None):
        nonlocal running
        previous=running;running=False
        try:
            row=selected();vals=(*row['local'],row['radius']);text=simpledialog.askstring('Edit hurtbox properties','Local X, local Y, local Z, radius (four values)',initialvalue=', '.join(map(str,vals)),parent=win)
            if text is not None:set_descriptor(read,write,base,row,[float(x.strip()) for x in text.split(',')],guard);refresh();status.set('Hurtbox descriptor write verified.')
        except Exception as exc:messagebox.showerror('Bone edit',str(exc),parent=win)
        finally:running=previous
    def edit_matrix(scale=False):
        nonlocal running
        previous=running;running=False
        try:
            row=selected();old=exact(read,row['ptr'],48)
            if scale:
                from tvcgui.tools.scanners.bone_scanner import scale_matrix_basis
                v=simpledialog.askfloat('Scale bone basis','Factor (1 = current size; translation is unchanged)',initialvalue=1.0,minvalue=0.01,maxvalue=10,parent=win)
                if v is None:return
                guard();row2=selected()
                if row2['ptr']!=row['ptr']:raise ValueError('Bone pointer changed')
                old=exact(read,row['ptr'],48);vals=struct.unpack('>12f',scale_matrix_basis(old,v))
            else:
                text=simpledialog.askstring('Edit 3×4 bone matrix','12 floats, row order (X basis + X, Y basis + Y, Z basis + Z)',initialvalue=', '.join(f'{x:.9g}' for x in struct.unpack('>12f',old)),parent=win)
                if text is None:return
                vals=[float(x.strip()) for x in text.split(',')]
            set_matrix(read,write,row,vals,guard,old);refresh();status.set('Matrix write verified. Native animation may overwrite it.')
        except Exception as exc:messagebox.showerror('Bone edit',str(exc),parent=win)
        finally:running=previous
    def toggle():
        nonlocal running
        running=not running;pause.configure(text='Pause refresh' if running else 'Resume refresh')
    ttk.Button(controls,text='Edit local offset / radius',command=edit_descriptor).pack(side='left',padx=4,pady=4)
    ttk.Button(controls,text='Edit 3×4 matrix',command=edit_matrix).pack(side='left',padx=4)
    ttk.Button(controls,text='Scale bone',command=lambda:edit_matrix(True)).pack(side='left',padx=4)
    pause=ttk.Button(controls,text='Pause refresh',command=toggle);pause.pack(side='left',padx=4)
    tree.bind('<Double-1>',edit_descriptor)
    state={'after':None}
    def tick():
        if not win.winfo_exists():return
        if running:
            try:refresh()
            except Exception as exc:sync(tree,{});sync(attack_tree,{});status.set(str(exc)+' — retrying; no writes allowed.')
        state['after']=win.after(200,tick)
    def cleanup(event):
        if event.widget==win and state['after'] is not None:
            try:win.after_cancel(state['after'])
            except tk.TclError:pass
    win.bind('<Destroy>',cleanup);tick()


def open_move_geometry_window(parent, title, get_packets, guard, read, write, changed, *, undo=None, reset=None, transaction=None):
    """Authoring editor, separate from the live bone inspector."""
    from .geometry_tools import edit_shape, GEOMETRY_COMPONENTS
    win=tk.Toplevel(parent);win.title('Move hitbox geometry — '+title);win.geometry('1120x480')
    ttk.Label(win,text='Native attack shapes · bone-relative endpoints and radius (script units). Applies next time the move creates the shape.',wraplength=1050).pack(fill='x',padx=10,pady=8)
    cols=('address','bones','ax','ay','az','bx','by','bz','radius')
    headers=('Packet address','Bone A / B',*GEOMETRY_COMPONENTS)
    tree=ttk.Treeview(win,columns=cols,show='headings',selectmode='browse',height=9)
    for key,label in zip(cols,headers):
        tree.heading(key,text=label);tree.column(key,width=135 if key=='address' else 95,anchor='center')
    tree.pack(fill='both',expand=True,padx=10)
    status=tk.StringVar(value='Select a shape.');ttk.Label(win,textvariable=status,wraplength=1050).pack(fill='x',padx=10,pady=4)
    fields=ttk.Frame(win);fields.pack(fill='x',padx=10,pady=4)
    vals=[tk.StringVar() for _ in GEOMETRY_COMPONENTS]
    for i,(label,var) in enumerate(zip(GEOMETRY_COMPONENTS,vals)):
        ttk.Label(fields,text=label).grid(row=0,column=i,sticky='w',padx=4)
        ttk.Entry(fields,textvariable=var,width=12).grid(row=1,column=i,sticky='ew',padx=4)
        fields.columnconfigure(i,weight=1)
    packets={}
    def select(_event=None):
        sel=tree.selection()
        if not sel or sel[0] not in packets:return
        row=packets[sel[0]]
        for v,x in zip(vals,(*row['endpoints'],row['radius'])):v.set(f'{x:.9g}')
    def refresh(preferred=None):
        try:
            guard();rows=get_packets();packets.clear();tree.delete(*tree.get_children())
            for row in rows:
                key=str(row['packet']);packets[key]=row
                tree.insert('','end',iid=key,values=(f"0x{row['packet']:08X}",f"{row['bones'][0]} / {row['bones'][1]}",*(f'{v:.7g}' for v in (*row['endpoints'],row['radius']))))
            if rows:
                key=preferred if preferred in packets else str(rows[0]['packet']);tree.selection_set(key);tree.focus(key);select()
            else:
                for v in vals:v.set('')
            status.set(f'{len(rows)} verified shapes. No speculative raw-coordinate writes. Verified move edits can be exported; live bone poses cannot.')
        except Exception as exc:status.set(str(exc))
    def apply(_event=None):
        try:
            sel=tree.selection()
            if not sel:raise ValueError('Select a verified shape first')
            key=sel[0];row=packets[key];new=[float(v.get()) for v in vals]
            result = (transaction or (lambda f,*a: f(*a)))(edit_shape,read,write,row,new,guard)
            if result is False:raise ValueError('Geometry edit failed')
            changed(row,new);refresh(key);status.set('Native geometry write verified. Perform the move again to see the change.')
        except Exception as exc:status.set(str(exc));messagebox.showerror('Move geometry',str(exc),parent=win)
    def scale():
        try:
            factor=simpledialog.askfloat('Scale selected shape','Scale both endpoints and radius around their bone origins (1 = current size).',initialvalue=1,minvalue=0.01,maxvalue=10,parent=win)
            if factor is None:return
            for v in vals:v.set(f'{float(v.get())*factor:.9g}')
            status.set('Scaled values staged; click Apply shape to write.')
        except Exception as exc:status.set(str(exc))
    buttons=ttk.Frame(win);buttons.pack(fill='x',padx=10,pady=8)
    ttk.Button(buttons,text='Apply shape',command=apply).pack(side='left',padx=4)
    ttk.Button(buttons,text='Scale shape…',command=scale).pack(side='left',padx=4)
    ttk.Button(buttons,text='Refresh',command=refresh).pack(side='left',padx=4)
    if undo: ttk.Button(buttons,text='Undo last edit',command=lambda: undo() and refresh()).pack(side='left',padx=4)
    if reset: ttk.Button(buttons,text='Reset to default',command=lambda: reset() and refresh()).pack(side='left',padx=4)
    ttk.Button(buttons,text='Close',command=win.destroy).pack(side='right',padx=4)
    tree.bind('<<TreeviewSelect>>',select);win.bind('<Return>',apply);refresh()
