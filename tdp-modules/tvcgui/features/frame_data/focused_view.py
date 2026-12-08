"""Cache-only presentation for the existing Frame Data editor.

Static Atlas markers are shown as points, never converted into cancel windows.
All edit actions are delegated to the existing workbench.
"""
from __future__ import annotations
import tkinter as tk
import math
from tkinter import ttk
from . import projectile_integration as FPI
from . import native_projectiles as NP
from tvcgui.engine.knowledge import asset_for_name, asset_for_id, get_knowledge, parse_action

FULL_CORE = ('move','startup','active','recovery','damage','meter','hitstun','blockstun',
             'hitstop','invuln','baroque_probe','guard_point','armor','counter',
             'adv_block_observed','adv_block_derived','adv_hit_derived','hits','active2',
             'animation_total_frames','custom_cancel_window','atlas_countdown','attack_property',
             'hit_reaction','hb_main','speed_mod','superbg','active_windows','cancel_window_count')

PROTECTION = (
    ('Invulnerability','invuln_ranges','invuln_ranges','invuln','#60a5fa'),
    ('Guard point','guard_point_segments','guard_segments','guard_point','#84cc16'),
    ('Armor','armor_segments','armor_segments','armor','#a78bfa'),
    ('Counter','counter_segments','counter_segments','counter','#fb923c'),
    ('Baroque cancel','baroque_ranges','baroque_ranges','baroque_probe','#f472b6'),
)

def frame_int(v):
    if isinstance(v,bool): return None
    try:
        n=int(v)
        if float(v)!=n or not 0<=n<=100000: return None
        return n
    except (ValueError,TypeError,OverflowError): return None

def ranges(raw):
    out=[]
    if isinstance(raw,(list,tuple)):
        for r in raw:
            if not isinstance(r,(list,tuple)) or len(r)<2: continue
            a,b=frame_int(r[0]),frame_int(r[1])
            if a is not None and b is not None and a<=b: out.append((a,b))
    return sorted(set(out))

def active_ranges(mv):
    # Match the existing scanner's policy: Active 2 alone is not proof of
    # another hit. Prefer the primary and owned hit segments.
    result=ranges([(mv.get('active_start'),mv.get('active_end'))])
    segments=mv.get('hit_segments') or []
    if isinstance(segments,(tuple,list)) and segments:
        result+=ranges([(r.get('active_start'),r.get('active_end')) for r in segments if isinstance(r,dict)])
    else:
        result+=ranges(mv.get('active_windows'))
    if not result:result=ranges([(mv.get('active2_start'),mv.get('active2_end'))])
    return sorted(set(result))

def protection_rows(mv):
    runtime=mv.get('runtime_protection')
    runtime=runtime if isinstance(runtime,dict) else {}
    result=[]
    for name,key,rkey,summary,color in PROTECTION:
        raw=mv[key] if key in mv else runtime.get(rkey)
        rr=ranges(raw)
        # An explicit negative probe is different from missing data.
        text=str(mv.get(summary) or '').strip()
        if rr: label=', '.join(str(a) if a==b else f'{a}–{b}' for a,b in rr)
        elif text.lower()=='none': label='None observed'
        elif text: label=text
        else: label='Not mapped'
        result.append((name,rr,label,color))
    return result

def atlas_markers(target,mv):
    # Do not attach a root to an ambiguous character or a projectile/template row.
    if str(mv.get('kind') or '').lower() in ('projectile','super_dispatch') or mv.get('super_dispatch_row') or mv.get('proj_tpl'):
        return None
    asset=asset_for_name(target.get('char_name'))
    if not asset:return None
    cid=next((target.get(k) for k in ('char_id','character_id','id') if target.get(k) is not None),None)
    if cid is not None:
        try: other=asset_for_id(int(cid))
        except (ValueError,TypeError):return None
        if other!=asset:return None
    try: return get_knowledge().markers(asset,parse_action(mv.get('id')))
    except (ValueError,TypeError,KeyError): return None

def marker_text(markers):
    if markers is None:return 'Unmapped identity'
    if not markers:return 'No exported markers'
    return ', '.join(f'{t}: {v}' for t,v in sorted({(r[1],r[3]) for r in markers}))

def range_text(rr):
    return '  •  '.join(f'{a}–{b} ({b-a+1}f)' if a != b else f'{a} (1f)' for a,b in rr)


def ruler_ticks(end, pixels, min_spacing=38):
    """1/2/5-based readable major ticks; always keep both endpoints."""
    end=max(1,int(end)); pixels=max(1,pixels)
    target=max(1,math.ceil(end*min_spacing/pixels))
    scale=10**int(math.floor(math.log10(target)))
    step=next(n*scale for n in (1,2,5,10) if n*scale>=target)
    middle=[v for v in range(step,end,step) if (end-v)*pixels/(end+1)>=min_spacing]
    return [0,*middle,end]


PROJECTILE_FIRST = ('damage', 'proj_engine_resource', 'proj_engine_route', 'proj_engine_contact_limit', 'proj_engine_interval',
                    'proj_engine_hitstun', 'proj_engine_blockstun', 'proj_hitstop_operand', 'proj_engine_clash_class', 'proj_speed', 'proj_accel', 'proj_min_speed', 'proj_max_speed', 'proj_timer_init', 'proj_life', 'proj_radius',
                    'kb_x', 'air_kb', 'proj_hitbox', 'proj_arc', 'proj_arc2')

def projectile_properties(mv):
    """Cached legacy projectile fields, including zero; no live reads."""
    if not FPI.is_projectile_row(mv):
        return []
    result = []
    if (mv.get('_proj_hit') or {}).get('atlas_native'):
        for key,label in [('proj_native_owner','Owner slot'),('proj_native_actions','Referencing actions'),('proj_native_refs','SEQ reference sites'),('proj_native_header','Definition header (raw)')]:
            result.append((key,label,mv.get(key,''),False))
    for key in dict.fromkeys(PROJECTILE_FIRST + FPI.PROJECTILE_COLUMNS):
        value = FPI.format_projectile_value(mv, key)
        if value in ('', None, 'not found'):
            continue
        info = FPI.PROJECTILE_FIELD_INFO.get(key)
        label = info[1] if info else FPI.PROJECTILE_LABELS.get(key, key)
        try:
            editable = bool(FPI.projectile_field_addresses(mv, key))
            hit=mv.get("_proj_hit") or {}
            if hit.get("atlas_native"):
                label=FPI.NATIVE_LABELS.get(key,label)
                expected=NP.expected_field_address(hit,info[0]) if info else None
                editable=bool(expected and FPI.projectile_field_addr(mv,key)==expected)
        except (ValueError, TypeError, KeyError, OverflowError):
            editable = False
        result.append((key, label, value, editable))
    return result

class FocusedOverview:
    def __init__(self,parent,owner):
        self.owner=owner; self.mv=None; self.markers=None
        parent.columnconfigure(0,weight=1); parent.rowconfigure(0,weight=1)
        self.scroll=tk.Canvas(parent,bg='#152033',highlightthickness=0)
        self.scroll.grid(row=0,column=0,sticky='nsew')
        bar=ttk.Scrollbar(parent,orient='vertical',command=self.scroll.yview);bar.grid(row=0,column=1,sticky='ns')
        self.scroll.configure(yscrollcommand=bar.set)
        self.content=ttk.Frame(self.scroll,style='Inspector.TFrame',padding=9)
        self.win=self.scroll.create_window(0,0,anchor='nw',window=self.content)
        self.scroll.bind('<Configure>',lambda e:self.scroll.itemconfigure(self.win,width=e.width))
        self.content.bind('<Configure>',lambda e:self.scroll.configure(scrollregion=self.scroll.bbox('all')))
        for col in range(3):self.content.columnconfigure(col,weight=1,uniform='overview')
        self.values={};self.edit_buttons={};self.tiles=[];self.projectile_keys=set()
        style=ttk.Style(parent)
        style.configure('FocusedValue.TLabel',background='#16253A',foreground='#F0F6FF',font=('Segoe UI Semibold',17))
        for i,(key,label) in enumerate((('startup','Startup / first active'),('active','Active range'),('recovery','Recovery estimate'),('damage','Damage'),('hitstun','Hitstun'),('blockstun','Blockstun'),('hitstop','Hitstop'),('meter','Meter'),('adv_block_observed','Block advantage (observed)'))):
            tile=ttk.Frame(self.content,style='QuickTile.TFrame',padding=5);tile.grid(row=i//3,column=i%3,sticky='nsew',padx=3,pady=3)
            self.tiles.append(tile)
            ttk.Label(tile,text=label,style='QuickTileLabel.TLabel').pack(anchor='w')
            var=tk.StringVar(master=parent,value='—');self.values[key]=var
            line=ttk.Frame(tile,style='QuickTile.TFrame');line.pack(fill='x')
            ttk.Label(line,textvariable=var,style='FocusedValue.TLabel').pack(side='left',anchor='w')
            if key in ('startup','active','damage','hitstun','blockstun','hitstop','meter'):
                button=ttk.Button(line,text='Edit',style='Toolbar.TButton',width=4,command=lambda k=key:owner._edit_overview_value(k))
                button.pack(side='right');self.edit_buttons[key]=button
        self.note=tk.StringVar(master=parent,value='Cached values; not confirmed frame advantage.')
        ttk.Label(self.content,textvariable=self.note,style='InspectorSub.TLabel',wraplength=650,justify='left').grid(row=3,column=0,columnspan=3,sticky='ew',pady=5)
        self.timeline=tk.Canvas(self.content,bg='#0F1724',height=232,highlightthickness=0)
        self.timeline.grid(row=4,column=0,columnspan=3,sticky='ew',pady=4)
        self.timeline.bind('<Configure>',lambda _e:self.draw())
        self.details=ttk.Treeview(self.content,columns=('value','source'),show='tree headings',height=12,selectmode='browse')
        self.details.heading('#0',text='Move behavior');self.details.column('#0',width=160,minwidth=120,stretch=False)
        self.details.heading('value',text='Value / ranges');self.details.column('value',width=285,minwidth=130,stretch=True)
        self.details.heading('source',text='Evidence');self.details.column('source',width=155,minwidth=100,stretch=False)
        self.details.grid(row=5,column=0,columnspan=3,sticky='ew',pady=4)
        self.details.bind('<Double-1>',self.edit_projectile)
        h=ttk.Scrollbar(self.content,orient='horizontal',command=self.details.xview);h.grid(row=6,column=0,columnspan=3,sticky='ew');self.details.configure(xscrollcommand=h.set)
        buttons=ttk.Frame(self.content);buttons.grid(row=7,column=0,columnspan=3,sticky='ew',pady=6)
        ttk.Button(buttons,text='All properties',command=owner._open_properties).pack(side='left',padx=3)
        self.geometry_button=ttk.Button(buttons,text='Edit hitboxes',command=owner._edit_selected_geometry);self.geometry_button.pack(side='left',padx=3)
        self.atlas_button=ttk.Button(buttons,text='Atlas evidence',command=owner._open_atlas_evidence);self.atlas_button.pack(side='left',padx=3)
        ttk.Button(buttons,text='Projectile table',command=owner._open_projectile_table).pack(side='left',padx=3)
        self.help_text=tk.StringVar(master=parent,value='')
        ttk.Label(self.content,textvariable=self.help_text,style='InspectorSub.TLabel',wraplength=650,justify='left').grid(row=8,column=0,columnspan=3,sticky='ew')
        def wheel(event):
            delta = getattr(event, 'delta', 0)
            direction = -1 if delta > 0 or getattr(event,'num',None)==4 else 1
            self.scroll.yview_scroll(direction * 3, 'units')
            return 'break'
        def bind_wheel(widget):
            for event in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
                widget.bind(event,wheel,add='+')
            for child in widget.winfo_children():bind_wheel(child)
        bind_wheel(self.scroll)

    def edit_projectile(self,event):
        key=self.details.identify_row(event.y)
        if key not in self.projectile_keys or self.owner._selected_move is not self.mv:
            return
        self.owner._edit_projectile_value(key,self.owner._selected_item,self.mv)
        self.refresh(self.mv)
        return 'break'

    def refresh(self,mv):
        self.mv=mv if isinstance(mv,dict) else None
        m=self.mv or {};projectile=FPI.is_projectile_row(m)
        self.markers=atlas_markers(self.owner.target_slot,m) if self.mv is not None and not projectile else None
        self.projectile_keys.clear()
        for tile in self.tiles:
            if projectile:tile.grid_remove()
            else:tile.grid()
        for button in (self.geometry_button,self.atlas_button):
            button.configure(state='disabled' if projectile else 'normal')
        self.details.heading('#0',text='Projectile property' if projectile else 'Move behavior')
        self.details.heading('source',text='Edit access' if projectile else 'Evidence')
        self.details.heading('value',text='Value' if projectile else 'Value / ranges')
        self.details.configure(height=22 if projectile else 12)
        self.help_text.set(('Base and conditional properties. Double-click editable values. Stock effect records are read-only.' if (m.get('_proj_hit') or {}).get('atlas_native') else 'Legacy candidate: field meanings and ownership are not verified. Double-click an editable value.') if projectile else 'Blank ranges are unknown, not proof of no protection. Atlas countdown marks are script thresholds, not cancel permission.')
        if projectile:
            self.timeline.grid_remove()
            self.note.set((m.get('source') or 'Native script-linked definition') + ' • base values, not measured gameplay' if (m.get('_proj_hit') or {}).get('atlas_native') else 'Legacy candidate • ownership not verified • cached properties')
            self.details.delete(*self.details.get_children())
            for key,label,value,editable in projectile_properties(m):
                self.details.insert('','end',iid=key,text=label,values=(value,'Editable' if editable else 'Read only'))
                if editable:self.projectile_keys.add(key)
            return
        self.timeline.grid()
        for key,var in self.values.items():
            v=self.owner._format_column(m,key) if self.mv is not None else ''
            var.set(v if v not in ('','not found',None) else '—')
            if key in self.edit_buttons:self.edit_buttons[key].configure(state='normal' if v not in ('','not found',None) else 'disabled')
        clip=m.get('animation_total_frames');self.note.set('Cached candidates • Clip: '+(str(clip)+' frames' if clip is not None else 'unknown')+' • Recovery source: '+str(m.get('recovery_source') or 'unverified')+' • Observed and derived advantage are separate.')
        self.details.delete(*self.details.get_children())
        if self.mv is not None:
            for name,rr,label,_ in protection_rows(m):
                source={'Invulnerability':'invuln_confidence','Guard point':'guard_point_source','Armor':'armor_source','Counter':'counter_source','Baroque cancel':'baroque_source'}[name]
                self.details.insert('','end',text=name,values=(label,m.get(source) or 'Cached / unmapped'))
            for key,label in [('custom_cancel_window','Cancel window'),('adv_block_derived','Block advantage (derived)'),('adv_hit_derived','Hit advantage (derived)'),('attack_property','Attack property'),('hit_reaction','Hit reaction'),('hb_main','Hitbox geometry')]:
                val=self.owner._format_column(m,key)
                self.details.insert('','end',text=label,values=(val if val not in ('','not found',None) else 'Not mapped','Cached candidate'))
            self.details.insert('','end',text='Atlas countdown',values=(marker_text(self.markers),'Static script only'))
        self.draw()
    def draw(self):
        c=self.timeline;c.delete('all');m=self.mv
        if m is None:
            c.configure(height=70)
            c.create_text(12,12,anchor='nw',text='Select a move',fill='#94a3b8');return
        active=active_ranges(m);protection=protection_rows(m);marks=self.markers or []
        marker_pairs=sorted({(r[1],r[3]) for r in marks if frame_int(r[1]) is not None})
        end=max([1,frame_int(m.get('animation_total_frames')) or 0]+[b for a,b in active]+[b for _,rr,_,_ in protection for a,b in rr]+[t for t,v in marker_pairs])
        width=max(120,c.winfo_width());left=120 if width>=360 else 12;right=width-12
        span=right-left
        def x(v):return left+span*v/(end+1)
        def center(v):return x(v+.5)
        font=('Segoe UI',9);small=('Segoe UI',8)
        c.create_text(12,12,anchor='w',text=f'Cached timing / protection • frames 0–{end}',fill='#c9d7e8',font=('Segoe UI',9,'bold'))
        ticks=ruler_ticks(end,span)
        c.create_line(left,43,right,43,fill='#475569')
        for t in ticks:
            xx=center(t)
            c.create_line(xx,37,xx,43,fill='#64748b')
            c.create_text(xx,33,text=str(t),anchor='s' if 0<t<end else ('sw' if t==0 else 'se'),fill='#c9d7e8',font=small)
        y=49
        for name,rr,label,color in [('Active',active,'Not mapped','#fb7185')]+protection:
            # Use a separate wrapping line so very short / multi-hit ranges stay legible.
            c.create_text(12,y,anchor='nw',text=name,fill=color,font=('Segoe UI',9,'bold'))
            if left==12:y+=17
            item=c.create_text(left,y,anchor='nw',text=range_text(rr) if rr else label,width=span,fill='#c9d7e8' if rr else '#94a3b8',font=small)
            bounds=c.bbox(item);y=(bounds[3] if bounds else y+12)+3
            c.create_rectangle(left,y,right,y+12,fill='#223247',outline='')
            for t in ticks:
                xx=center(t);c.create_line(xx,y,xx,y+12,fill='#35465a')
            for a,b in rr:c.create_rectangle(x(a),y,max(x(a)+1,x(b+1)),y+12,fill=color,outline='')
            y+=19
        c.create_text(12,y,anchor='nw',text='Atlas countdown markers (not cancel windows)',fill='#c9d7e8',font=('Segoe UI',9,'bold'));y+=17
        label='  •  '.join(f'F{t}: {v}' for t,v in marker_pairs) or ('No exported marker' if self.markers is not None else 'Unmapped identity')
        item=c.create_text(left,y,anchor='nw',text=label,width=span,fill='#94a3b8',font=small);bounds=c.bbox(item);y=(bounds[3] if bounds else y+12)+3
        c.create_line(left,y+7,right,y+7,fill='#475569')
        for t,v in marker_pairs:
            xx=center(t);c.create_line(xx,y,xx,y+14,fill='#fbbf24' if v==0 else '#a78bfa',width=2)
        y+=20
        item=c.create_text(12,y,anchor='nw',text='Ranges include both endpoints. Purple: set / other; gold: clear.',width=width-24,fill='#94a3b8',font=small)
        bounds=c.bbox(item);height=(bounds[3] if bounds else y+12)+8
        if int(c.cget('height'))!=height:c.configure(height=height)
