"""Small, local Frame Data glossary. No emulator access."""
import tkinter as tk
from tkinter import ttk

# Plain-language descriptions of supported fields; conditional values are
# deliberately distinguished from measured gameplay.
TERMS = {
    'move': ('Move','Action or projectile definition label. One definition can be referenced by several moves.'),
    'damage': ('Damage','Base damage before scaling, defenses, or script overrides. For multi-hit attacks this is not necessarily the total damage.'),
    'startup': ('Startup','Time before the attack first becomes active. Check the frame numbering and source of the displayed timing.'),
    'active': ('Active','Frames during which an attack can register a contact; a move can have several separate active windows.'),
    'active2': ('Active 2','Candidate or additional active window; not automatically a second hit.'),
    'recovery': ('Recovery','Time after the attack’s active period before normal action becomes available; cancel routes may allow earlier actions.'),
    'hitstun': ('Hitstun','Time a hit victim is unable to act normally.'),
    'blockstun': ('Blockstun','Time a blocking victim is held in the guard reaction.'),
    'proj_hitstop_operand': ('Hitstop operand (base)','-1 or 0 select native defaults, 1 suppresses ordinary freeze, >=2 specifies a duration in the examined branch. Other reaction paths can add freeze.'),
    'native_cancel_prerequisites': ('Native cancel prerequisites','Partial native gate snapshot, not a guarantee of cancel acceptance. Queue thresholds are not cancel windows.'),
    'native_baroque_lockout': ('Baroque script lockout','Positive fighter +44D8 can veto Baroque. A zero value only clears this one restriction.'),
    'native_jump_allowance': ('Jump allowance','Consumed and maximum native jump counters; the jump resolver also tests movement, state and input.'),
    'native_air_dash_allowance': ('Air-dash allowance','Native directional and three-button routes use different counter thresholds, plus character and height restrictions.'),
    'native_pending_freeze': ('Pending freeze','Pending contact freeze that may transfer to the active countdown; distinct from hitstun.'),
    'proj_steer_base_turn': ('Steering base turn','Family-4 turn parameter; exact effective angular units not yet confirmed.'),
    'proj_steer_distance_turn': ('Distance-related turn','Family-4 distance-dependent steering parameter.'),
    'proj_steer_angle_threshold': ('Steering angle threshold','Family-4 angular gate, not screen degrees.'),
    'proj_steer_delay': ('Initial steering delay','Native steering delay operand, not measured frames.'),
    'hitstop': ('Hitstop','Temporary freeze on contact, distinct from hitstun or blockstun.'),
    'untech': ('Untech','Time before an eligible airborne victim can recover; native reductions and overrides may apply.'),
    'meter': ('Meter','Base resource gain associated with an action; actual gain may depend on the situation.'),
    'invuln': ('Invulnerability','Protection against eligible hits for a range of frames. Not mapped does not mean no protection.'),
    'guard_point': ('Guard point','A move-specific guard or defensive reaction during a mapped interval.'),
    'armor': ('Armor','Protection that can absorb eligible hits without the usual interruption. Damage may still occur.'),
    'counter': ('Counter','A move-specific counter or response condition; not a universal invulnerability flag.'),
    'baroque_probe': ('Baroque cancel','Observed frames in which the tested Baroque cancel succeeded. Resource and state restrictions still apply.'),
    'custom_cancel_window': ('Cancel window','Frames associated with a transition into another action; depends on route and conditions.'),
    'adv_block_observed': ('Observed block advantage','Measured recovery difference after a blocked hit. Positive means the attacker can act sooner.'),
    'adv_block_derived': ('Derived block advantage','Estimated block advantage from cached timing, not an observed result.'),
    'adv_hit_derived': ('Derived hit advantage','Estimated hit advantage from cached timing, not an observed result.'),
    'atlas_countdown': ('Atlas countdown','Native script countdown assignment. Not proof that a cancel is permitted.'),
    'source': ('Value source / edit access','Live editable means a supported write route exists for some fields. Live base means current script bytes; stock means archive values, not current RAM.'),
    'proj_engine_resource': ('Resource / value source','Fighter SEQ values are read from live script memory. Stock effect SEQ values come from the original archive and may differ in game.'),
    'proj_engine_route': ('Creation path','Direct: explicit definition. Prepared: temporary parameters may be overridden. Effect: separate effect script. Child: another projectile can create it.'),
    'proj_speed': ('Initial travel speed','Starting motion parameter. Native units; not pixels per second. Motion family and preparation overrides can change the effective speed.'),
    'proj_accel': ('Speed multiplier','Family-0 multiplicative speed change per update. 1 is neutral; below 1 slows; above 1 accelerates, subject to limits and engine timing.'),
    'proj_min_speed': ('Minimum speed','Lower bound used by the mapped speed update.'),
    'proj_max_speed': ('Maximum speed','Upper bound used by the mapped speed update. Not a collision radius.'),
    'proj_arc': ('Initial secondary-axis velocity','Initial velocity on the secondary motion axis, for the mapped family-0 layout.'),
    'proj_arc2': ('Secondary-axis acceleration','Additive secondary-axis velocity change in the mapped family-0 layout.'),
    'proj_engine_contact_limit': ('Contact limit (base)','Configured contact-count threshold. Not necessarily the number of damaging hits or projectile durability alone.'),
    'proj_engine_interval': ('Contact interval (base)','Native repeat-contact parameter. -1 selects a special victim-state eligibility path, not unlimited hits.'),
    'proj_engine_hitstun': ('Default hitstun (conditional)','Fallback duration selected by attack flags (12, 17 or 21 frames). Overrides and reaction logic may change it.'),
    'proj_engine_blockstun': ('Default blockstun (conditional)','Fallback duration selected by attack flags (9, 12 or 15 frames). Calculated branches may replace it.'),
    'proj_engine_clash_class': ('Initial clash class','Base property bits used in an eligible equal-priority clash. 0x100 beats 0x40 in the mapped branch; other pairs affect both.'),
    'proj_engine_priority': ('Clash priority (default)','Default comparison priority is 100. Higher signed priority wins the examined eligible branch, after flag checks; overrides can change it.'),
    'proj_engine_reflection_veto': ('Base reflection veto bit','Bit that blocks one examined reflection path. Clear does not guarantee reflectability.'),
    'proj_engine_reflection_request': ('Base reflection request bit','Attack property associated with an examined reflection path. Not proof a reflection occurs.'),
    'proj_engine_flags': ('Base attack flags','Raw attack property words. Multiple native conditions depend on these bits; do not infer all effects from the number alone.'),
    'proj_radius': ('Base collision scale','Scale parameter, not necessarily the actual world-space hitbox radius.'),
    'proj_engine_geometry': ('Raw geometry / shared definitions','Source coordinates and radii, before runtime transforms. A shared block can affect multiple definitions; unresolved layouts stay candidates.'),
    'proj_engine_motion': ('Motion variants (base)','Separate motion blocks used with the same primary definition, labeled by constructor family.'),
    'proj_timer_init': ('Timer initialization','Signed retirement-counter initializer. -1 is a sentinel; -2 selects calculated initialization. Not guaranteed travel lifetime.'),
    'proj_engine_timer': ('Timer initialization (per motion)','Retirement initializer for each referenced motion block; not total active time.'),
    'proj_spawn_selector': ('Spawn attachment selector','Native attachment lookup operand; not projectile lifetime.'),
    'proj_spawn_offset_1': ('Spawn offset 1','First component of the mapped spawn offset vector, before transforms.'),
    'proj_spawn_offset_2': ('Spawn offset 2','Second component of the mapped spawn offset vector, before transforms.'),
    'proj_spawn_offset_3': ('Spawn offset 3','Third component of the mapped spawn offset vector, before transforms.'),
    'proj_fixed_scale': ('Fixed-point scale (candidate)','Raw configuration value; 1024 is the observed baseline. Exact effect can vary by definition.'),
    'proj_native_actions': ('Referencing actions','Action IDs whose script regions reference this definition. Static references do not prove execution.'),
    'proj_native_owner': ('Owner slot','Fighter slot associated with this script, not necessarily the current allegiance of a reflected live projectile.'),
    'proj_native_refs': ('SEQ reference sites','Resource-relative positions of commands referencing the definition.'),
    'proj_native_secondary': ('Motion block offsets','Resource-relative addresses of the associated motion data.'),
    'proj_engine_definition': ('Definition offset','Position of the primary definition within its resource. Not an absolute RAM address.'),
    'proj_engine_overrides': ('Cataloged preparation overrides','Script commands that can modify base parameters before spawn. Listed evidence is not a fully evaluated execution path.'),
    'proj_engine_actions': ('All cataloged action references','Expanded static action associations from the engine catalog.'),
    'proj_engine_sites': ('All cataloged creation sites','Expanded static creation command positions from the engine catalog.'),
    'proj_final_damage': ('Final-hit damage (candidate)','Alternate base damage used by an eligible finishing-contact replacement branch; legacy card field may require confirmation.'),
    'proj_kb_y': ('Projectile knockback Y','Mapped vertical knockback parameter; final movement depends on victim and reaction logic.'),
    'kb_x': ('Knockback X','Mapped horizontal knockback parameter; final movement depends on direction and reaction logic.'),
    'proj_super_hit_count': ('Super hit count','Legacy card contact-count mapping; not a guaranteed number of hits.'),
    'proj_super_hit_interval': ('Super hit interval','Legacy card contact-interval mapping; engine eligibility still applies.'),
    'proj_super_radius': ('Super hit radius','Legacy beam geometry mapping; actual collision may depend on the geometry block and constructor.'),
    'proj_super_speed': ('Super speed','Legacy beam motion parameter, not necessarily ordinary projectile travel speed.'),
    'proj_super_accel': ('Super secondary motion','Legacy beam motion parameter; exact physical meaning varies by constructor.'),
    'proj_super_lifetime': ('Super lifetime (legacy)','Timer-like value from the legacy beam card mapping, not guaranteed total lifetime.'),
}

def description(key):
    return TERMS.get(key, ('', ''))[1]

def entries():
    from . import projectile_integration as FPI
    rows=dict(TERMS)
    for key,(_,label,_) in FPI.PROJECTILE_FIELD_INFO.items():
        rows.setdefault(key,(FPI.NATIVE_LABELS.get(key,label),'Legacy or raw property. Exact gameplay meaning is not established for every format.'))
    return sorted(rows.items(),key=lambda item:item[1][0].casefold())

def open_glossary(parent):
    window=tk.Toplevel(parent);window.title('Frame Data glossary');window.geometry('810x565');window.minsize(490,340);window.configure(bg='#111923')
    frame=tk.Frame(window,bg='#111923',padx=14,pady=12);frame.pack(fill='both',expand=True)
    tk.Label(frame,text='Frame Data glossary',bg='#111923',fg='#e2e8f0',font=('TkDefaultFont',13,'bold')).pack(anchor='w')
    bar=tk.Frame(frame,bg='#111923');bar.pack(fill='x',pady=(10,8))
    tk.Label(bar,text='Search',bg='#111923',fg='#aabdd3').pack(side='left',padx=(0,8))
    query=tk.StringVar(master=window);search=ttk.Entry(bar,textvariable=query);search.pack(side='left',fill='x',expand=True)
    ttk.Button(bar,text='Clear',command=lambda:query.set('')).pack(side='left',padx=(6,0))
    body=tk.Frame(frame,bg='#172438');body.pack(fill='both',expand=True)
    text=tk.Text(body,wrap='word',bg='#172438',fg='#dbe5f2',relief='flat',padx=12,pady=10,font=('TkDefaultFont',10),cursor='arrow')
    scroll=ttk.Scrollbar(body,command=text.yview);scroll.pack(side='right',fill='y');text.pack(side='left',fill='both',expand=True);text.configure(yscrollcommand=scroll.set)
    text.tag_configure('term',foreground='#93c5fd',font=('TkDefaultFont',10,'bold'),spacing1=8)
    rows=entries(); count=tk.StringVar(master=window)
    tk.Label(frame,textvariable=count,bg='#111923',fg='#91a7c1').pack(anchor='w',pady=(6,0))
    def refresh(*_):
        q=query.get().casefold().strip(); matches=[(name,meaning) for key,(name,meaning) in rows if q in f'{key} {name} {meaning}'.casefold()]
        text.configure(state='normal');text.delete('1.0','end')
        for name,meaning in matches:text.insert('end',name+'\n','term');text.insert('end',meaning+'\n\n')
        if not matches:text.insert('end','No matching terms.')
        text.configure(state='disabled');count.set(f'{len(matches)} terms')
    query.trace_add('write',refresh);refresh();search.focus_set();window.bind('<Escape>',lambda _e:window.destroy());return window
