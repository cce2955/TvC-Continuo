"""On-demand native prerequisites and stock command routes, not a cancel oracle."""
import struct
import tkinter as tk
from tkinter import ttk
from .native_cancel_catalog import CATALOG, LOCKOUTS
from . import native_projectiles as NP
from .binding import binding_from_row


def snapshot(read, slot_ptr, binding):
    def u(a):
        b=read(a,4)
        if b is None or len(b)!=4:raise ValueError('Memory unavailable')
        return struct.unpack('>I',b)[0]
    if read(0x80000000,6)!=b'STKE08':raise ValueError('TvC is not connected')
    director=u(0x803EFB4C)
    if not (0x80000000<=director<0x81800000-64 or 0x90000000<=director<0x94000000-64) or u(director+12)!=4:raise ValueError('Not in an active match')
    base=u(slot_ptr)
    if not 0x90000000<=base<=0x94000000-0x4664:raise ValueError('No current fighter')
    blob=read(base,0x4664)
    if blob is None or len(blob)!=0x4664:raise ValueError('Incomplete fighter sample')
    def word(o):return struct.unpack_from('>I',blob,o)[0]
    if word(0x14)!=binding.get('char_id') or binding.get('fighter_base_abs') not in (None,base):raise ValueError('Fighter changed; reopen this tool')
    table=binding.get('chr_tbl_abs')
    if not table or word(0x1e0)!=table:raise ValueError('Action table not verified; refresh fighter data')
    if u(slot_ptr)!=base or u(base+0x14)!=word(0x14) or u(base+0x1e0)!=table or u(base+0x1e8)!=word(0x1e8) or u(0x803EFB4C)!=director or u(director+12)!=4:raise ValueError('Fighter changed during snapshot; refresh')
    return base,table,blob


def prerequisites(blob):
    u=lambda o:struct.unpack_from('>I',blob,o)[0]
    i=lambda o:struct.unpack_from('>i',blob,o)[0]
    f=lambda o:struct.unpack_from('>f',blob,o)[0]
    checks=[]
    def add(group,label,passed,value):checks.append((group,label,'Pass' if passed else 'Blocked',str(value)))
    a=u(0x58); b=u(0x5c); c=u(0x60); action=u(0x1e8); char=u(0x14)
    add('Baroque','General permission',bool(a&0x400000),f'0x{a:08X}')
    add('Baroque','Action veto clear',not a&0x02000000,f'0x{a:08X}')
    for o,label in [(0x44a4,'State restriction'),(0x444c,'Global freeze lockout'),(0x2120,'Pending freeze'),(0x4438,'Freeze transfer gate'),(0x4440,'Restriction 4440'),(0x4444,'Restriction 4444'),(0x4450,'Restriction 4450'),(0x4454,'Restriction 4454')]:add('Baroque',label,u(o)==0,u(o))
    add('Baroque','Script lockout',i(0x44d8)<=0,i(0x44d8))
    add('Baroque (normal)','Red health available',u(0x2c)>u(0x28),max(0,u(0x2c)-u(0x28)))
    add('Baroque (normal)','Not already active',u(0x44bc)==0,u(0x44bc))
    add('Baroque','Result veto bits clear',not b&0x300000,f'0x{b:08X}')
    add('Baroque','Excluded character check',char not in (23,24,25),char)
    add('Baroque','Excluded action check',action not in {*range(0x1c0,0x1c5),*range(0x160,0x163),*range(0x170,0x173),0xa1},hex(action))
    add('Jump','Remaining allowance',u(0x44d0)<u(0x44d4),f'{u(0x44d0)} / {u(0x44d4)} used')
    for o in (0x11fc,0x1200):add('Jump',f'Movement lockout +{o:X}',i(o)<=0,i(o))
    add('Jump','Movement veto clear',not (u(0x64)&0x40000 or a&0x21 or u(0x7c)&0x20000),'native flags')
    add('Attack jump','General permission',bool(a&0x400000),hex(a))
    add('Attack jump','Additional permission',bool(c&0x14),hex(c))
    add('Attack jump','Character/source helper',char!=16 and not (char==3 and action==0x10b) and not (char==29 and action in (0x10b,0x110)),f'{char} / 0x{action:X}')
    add('Air dash','Directional allowance',i(0x44c4)<=0,i(0x44c4))
    add('Air dash','Three-button allowance',i(0x44c4)<=1,i(0x44c4))
    add('Air dash','Base height check',f(0x90)>0.35,f'{f(0x90):.3f}')
    add('Air dash','Additional conditional height',bool(a&0x800) or f(0x90)>0.75,f'{f(0x90):.3f}')
    checks.append(('Air dash','Counter cost','Observed', '+2' if char in (1,8,27) else '+1'))
    if char==28:add('Three-button dash','Yatterman-2 height',f(0x90)>0.9,f'{f(0x90):.3f}')
    timing=i(0x1204)<=2 if 0x30<=action<=0x35 else 2<=f(0x1d8)<3
    add('Three-button dash (conditional)','Narrow timing branch',timing,str(i(0x1204)) if 0x30<=action<=0x35 else f'{f(0x1d8):.3f}')
    checks.extend([('State','Native action clock','Observed',f'{f(0x1d8):.3f}'),('State','Source token','Observed',hex(u(0x204))),('State','Active freeze','Observed',str(i(0x211c))),('State','Pending freeze','Observed',str(i(0x2120))),('Queue','Candidate / threshold raw','Observed',f'0x{u(0x1eac):X} / {i(0x1eb4)}'),('Queue','Read / write / tracked cursor','Observed',f'{i(0x1ec4)} / {i(0x1ec8)} / {i(0x1ecc)}')])
    return checks


def find_programs(data, relative_table):
    matches=[]
    for asset,(size,table,head,programs) in CATALOG.items():
        if len(data)<size or relative_table!=table:continue
        try:
            if NP.resource_extent(data)!=size:continue
        except (ValueError,struct.error):continue
        raw=bytes.fromhex(head)
        if data[table:table+len(raw)]!=raw:continue
        # Exact stock program bytes; other script edits do not invalidate this table.
        if all(data[p:e]==b''.join(struct.pack('>I',w) for cmd in cmds for w in cmd) for p,e,src,dst,t,cmds in programs):matches.append((asset,programs))
    return matches[0] if len(matches)==1 else (None,[])


def open_native_cancels(parent, slot, row, source=None, target=None):
    from tvcgui.core.constants import SLOTS
    from tvcgui.platform.dolphin import rbytes
    ptr=next((p for s,p,_ in SLOTS if s==slot),None)
    win=tk.Toplevel(parent);win.title(f'Native cancels | {slot}');win.geometry('920x640')
    outer=ttk.Frame(win,padding=10);outer.pack(fill='both',expand=True)
    ttk.Label(outer,text='Native cancel analysis',font=('Segoe UI',15,'bold')).pack(anchor='w')
    ttk.Label(outer,text='Prerequisites only — input, contact and linked-state checks remain incomplete. No forced actions or automatic writes.',wraplength=860).pack(anchor='w',pady=5)
    status=tk.StringVar(master=win,value='');ttk.Label(outer,textvariable=status,wraplength=860).pack(anchor='w')
    tabs=ttk.Notebook(outer);tabs.pack(fill='both',expand=True,pady=6)
    def tree(title,cols,widths):
        frame=ttk.Frame(tabs);tabs.add(frame,text=title);frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        t=ttk.Treeview(frame,columns=cols,show='headings');t.grid(row=0,column=0,sticky='nsew');s=ttk.Scrollbar(frame,command=t.yview);s.grid(row=0,column=1,sticky='ns');t.configure(yscrollcommand=s.set)
        for col,w in zip(cols,widths):t.heading(col,text=col);t.column(col,width=w,stretch=True)
        return t
    gates=tree('Live prerequisites',('System','Check','Result','Value'),(125,270,90,230));routes=tree('Stock command routes',('Source token','Target action','Threshold operands','Conditions','Program'),(125,125,150,265,90))
    markers=tree('Baroque script markers',('Action','Timing operand','Assignment','Marker offset'),(170,170,230,150))
    gates.tag_configure('Blocked',foreground='#e57979');gates.tag_configure('Pass',foreground='#70bb98')
    filt=tk.BooleanVar(master=win,value=source is not None or target is not None)
    def refresh():
        for t in (gates,routes,markers):t.delete(*t.get_children())
        try:
            if ptr is None:raise ValueError('Unknown fighter slot')
            base,table,blob=snapshot(rbytes,ptr,binding_from_row(row));rb,data=NP.read_resource(rbytes,table)
            command=struct.unpack_from('>I',blob,0x1ea0)[0];asset,programs=find_programs(data,command-rb)
            for g,l,r,v in prerequisites(blob):gates.insert('', 'end',values=(g,l,r,v),tags=(r,))
            for p,e,src,dst,timing,cmds in programs:
                if filt.get() and ((source is not None and ((source-256)&4095) not in src) or (target is not None and target not in dst)):continue
                conditions=[]
                for cmd in cmds:
                    if cmd[0] in (6,7,17,18,19,20,21):
                        kind={6:'Own flags',7:'Linked flags',17:'State !=',18:'State ==',19:'State bits set',20:'State bits clear',21:'Result flags'}[cmd[0]]
                        conditions.append(kind+' '+','.join(f'{v:X}' for v in cmd[1:]))
                    if cmd[0]==2:conditions.append('input')
                routes.insert('','end',values=(', '.join(map(hex,src)),', '.join(map(hex,dst)),str(timing),'; '.join(conditions),hex(p)))
            for a,p,q,guard,guard2 in LOCKOUTS.get(asset,()):
                if filt.get() and source is not None and a!=source:continue
                if q+8>len(data) or data[p:p+4].hex()!=guard or data[q:q+4].hex()!=guard2:continue
                timing=struct.unpack_from('>i',data,p+4)[0];value=struct.unpack_from('>i',data,q+4)[0]
                markers.insert('','end',values=(hex(a),timing,f'{value} — '+('lockout' if value>0 else 'clear/nonpositive'),hex(q)))
            status.set(f'{asset or "Unmatched stock command table"} | {len(programs)} stock programs | snapshot only; refresh while paused for best consistency')
        except Exception as exc:status.set(str(exc))
    bar=ttk.Frame(outer);bar.pack(fill='x');ttk.Button(bar,text='Refresh live snapshot',command=refresh).pack(side='left');ttk.Checkbutton(bar,text='Filter selected source/target',variable=filt,command=refresh).pack(side='left',padx=10);ttk.Button(bar,text='Close',command=win.destroy).pack(side='right')
    refresh();return win
