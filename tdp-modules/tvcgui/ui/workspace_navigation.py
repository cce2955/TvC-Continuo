"""UI-only workspace navigation. No Dolphin or gameplay service dependencies.

Layout is defined as integer rectangles so it can be regression-tested without SDL.
Existing command handlers remain the sole owners of gameplay operations.
"""
from dataclasses import dataclass
from functools import lru_cache

WORKSPACES = ('Dashboard', 'Tournament', 'Training', 'Visuals', 'Balance', 'Research')
DESCRIPTIONS = {
    'Dashboard': 'Live match overview and quick controls',
    'Training': 'Practice, character resources and assists',
    'Visuals': 'Collision display, HUD and range rulers',
    'Balance': 'Edit moves, geometry and portable balance patches',
    'Tournament': 'Match scoring, queues, branding and music',
    'Research': 'Capture, timing, diagnostics and memory tools',
}
# Section keys match the existing DockRegions / mouse bridges.
HUD = {'hud_btn': 110, 'info_set_btn': 115, 'settings_btn': 84,
       'character_tools': 130, 'assist': 118, 'win': 135, 'quick_display': 112,
       'native_editor': 112, 'bug_report': 110, 'custom_music': 120}
VISUAL = {'hb_btn': 110, **{f'hb_P{i}': 26 for i in range(1,5)},
          'hurt_btn': 120, **{f'hurt_P{i}': 26 for i in range(1,5)},
          'ruler_btn': 88, 'ruler_h': 86, 'ruler_v': 76, 'ruler_envelope': 90,
          'ruler_lock': 100, **{f'ruler_P{i}': 26 for i in range(1,5)}, 'tools_btn': 82}
TRAINING = {'analysis': 116, 'cancel_mapper': 124, 'cancel_lab': 112,
            'action_recorder': 140, 'timing_probe': 132, 'punish': 152, 'megacrash': 184}
LAB = {'research_recorder': 158, 'ko': 138, 'extra': 174, 'stage': 126,
       'visuals': 148, 'dump': 128, 'status': 112}
SECTIONS = {'hud': HUD, 'visuals': VISUAL, 'training': TRAINING, 'lab': LAB}
GROUPS = {
    'Dashboard': (('hud','hud_btn'), ('visuals','hb_btn'), ('visuals','hurt_btn'), ('hud','quick_display'), ('hud','custom_music'), ('hud','win'), ('hud','info_set_btn')),
    'Training': (('hud','character_tools'), ('hud','assist'), ('training','cancel_lab'), ('training','punish'), ('training','megacrash'), ('lab','ko')),
    'Visuals': (('hud','info_set_btn'), ('hud','hud_btn'), *[('visuals', k) for k in VISUAL if k!='tools_btn'], ('lab','visuals')),
    'Balance': (('hud','assist'), ('hud','character_tools')),
    'Tournament': (('hud','win'), ('hud','native_editor'), ('hud','quick_display'), ('hud','custom_music'), ('lab','extra'), ('lab','stage')),
    'Research': (('training','analysis'), ('training','cancel_mapper'), ('training','action_recorder'), ('training','timing_probe'), ('lab','research_recorder'), ('lab','dump'), ('lab','status'), ('hud','bug_report')),
}
# Settings and help are independent of the selected workspace.
OFF = (-10000, -10000, 0, 0)

@dataclass(frozen=True)
class WorkspaceLayout:
    left: int
    top: int
    height: int
    nav: dict
    global_controls: dict
    commands: dict
    header: tuple
    context: tuple


@lru_cache(maxsize=96)
def layout(width, height, workspace):
    width, height = max(1,int(width)), max(1,int(height))
    workspace = workspace if workspace in WORKSPACES else 'Dashboard'
    # Keep four-fighter comparison usable in small windows.
    left = 148 if width >= 1160 and height >= 530 else 0
    nav = {}
    global_controls = {}
    if left:
        for i, name in enumerate(WORKSPACES):
            nav[name] = (9, 76+i*43, left-18, 36)
        global_controls['settings_btn']=(9, 76+len(WORKSPACES)*43+20,left-18,31)
        global_controls['help']=(9, 76+len(WORKSPACES)*43+57,left-18,31)
        top = 0
    else:
        pad, gap = 6, 4
        count = len(WORKSPACES)+2
        columns = min(count,max(2,(width-2*pad+gap)//96))
        cell = max(1,(width-2*pad-(columns-1)*gap)//columns)
        for i,name in enumerate((*WORKSPACES,'settings_btn','help')):
            rect = (pad+(i%columns)*(cell+gap), 6+(i//columns)*31,cell,27)
            (nav if name in WORKSPACES else global_controls)[name]=rect
        top = 8+((count+columns-1)//columns)*31
    header=(left+12,top+8,max(1,width-left-24),42)
    commands={sec:{k:OFF for k in specs} for sec,specs in SECTIONS.items()}
    commands['hud']['settings_btn']=global_controls['settings_btn']
    # One shared, wrapping control deck. Widths capped at available space.
    x0=left+12; right=max(x0+1,width-12); x=x0; y=top+57
    for sec,key in GROUPS[workspace]:
        want=min(SECTIONS[sec][key],right-x0)
        if x+want>right and x>x0:
            x=x0; y+=35
        commands[sec][key]=(x,y,want,29)
        x+=want+6
    end=y+39
    context=(left+6,top+51,max(1,width-left-12),max(1,end-top-51))
    return WorkspaceLayout(left,top,end,nav,global_controls,commands,header,context)


def choose_workspace(current, nav_rects, click):
    if click is None:return current
    x,y=click
    for name,(rx,ry,rw,rh) in nav_rects.items():
        if rx<=x<rx+rw and ry<=y<ry+rh:return name
    return current


# Per-fighter shortcuts depend on intent; services themselves never do.
def card_tools(workspace):
    return {
        'Dashboard': ('quick','frame','mission'),
        'Training': ('quick','mission'),
        'Visuals': (),
        'Balance': ('frame',),
        'Tournament': (),
        'Research': ('profile',),
    }.get(workspace,('quick',))


def default_inspector(workspace):
    return {'Research':'debug','Training':'scan','Dashboard':'scan',
            'Balance':'balance','Visuals':'visuals','Tournament':'tournament'}.get(workspace,'scan')


def inspector_tabs(workspace):
    return {'Dashboard':('scan','advantage','events','activity'),
            'Training':('scan','advantage','events','activity'),
            'Research':('debug','events','activity')}.get(workspace,())
