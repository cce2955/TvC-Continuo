"""Read-only contextual overviews for the new navigation shell."""
from collections import Counter
from .components import (GUI_TEXT, GUI_TEXT_MUTED, GUI_TEXT_DIM, GUI_CONFIRM,
                         GUI_APP_ACCENT, _fit_text, _DOCK_FONT_CACHE, draw_glass_button)
import pygame


def balance_summary(histories):
    edits=0; portable=0; counts=Counter()
    for h in tuple(histories.values()):
        for e in tuple(h.entries):
            edits+=1
            m=getattr(e,'portable',None)
            if m and all(m['start']<=a and a+len(old)<=m['end'] for a,old,_ in e.writes):
                counts[m['character']]+=1
                portable+=1
    return edits,portable,counts


def draw_overview(screen, rect, workspace, font, *, overlay, hitboxes, hurtboxes, ruler, scoring):
    controls={}
    if rect.width<60 or rect.height<45:return controls
    previous=screen.get_clip();screen.set_clip(rect.clip(previous))
    try:
        pygame.draw.rect(screen,(11,19,31),rect,border_radius=6)
        key=('overview',18)
        if key not in _DOCK_FONT_CACHE:_DOCK_FONT_CACHE[key]=pygame.font.SysFont('segoeui',18,bold=True)
        heading=_DOCK_FONT_CACHE[key]
        title={'Balance':'Balance Studio','Visuals':'Live display layers','Tournament':'Match & broadcast setup'}[workspace]
        title_width=rect.width-24
        if workspace=='Balance' and rect.width>=350:
            r=pygame.Rect(rect.right-196,rect.y+8,184,28)
            draw_glass_button(screen,r,'Export balance patch',font,hover=r.collidepoint(pygame.mouse.get_pos()),accent=GUI_APP_ACCENT)
            controls['export']=r
            title_width-=190
        screen.blit(_fit_text(heading,title,GUI_TEXT,title_width),(rect.x+12,rect.y+10))
        x=rect.x+12;y=rect.y+45;available=rect.width-24
        def line(label, detail='', active=None):
            nonlocal y
            if y+26>rect.bottom:return
            color=GUI_CONFIRM if active else GUI_TEXT_MUTED
            screen.blit(_fit_text(font,label,GUI_TEXT,available),(x,y))
            y+=font.get_height()+3
            if detail:
                screen.blit(_fit_text(font,detail,color,available),(x,y));y+=font.get_height()+4
            y+=7
        if workspace=='Balance':
            from tvcgui.features.frame_data.edit_history import SESSION_HISTORIES
            edits,portable,counts=balance_summary(SESSION_HISTORIES)
            line(f'Session journal: {edits} edits | {portable} portable',
                 'Recorded changes are scoped to the original fighter and script context.')
            line('Edit frame data on a fighter card','Move properties, geometry, bones, Undo and Reset to Default are in the editor.')
            if 'export' not in controls and y+35<=rect.bottom:
                r=pygame.Rect(x,y,min(184,available),28)
                draw_glass_button(screen,r,'Export balance patch',font,hover=r.collidepoint(pygame.mouse.get_pos()),accent=GUI_APP_ACCENT)
                controls['export']=r
                y+=36
            line('Import a shared patch','Place a verified JSON in fd_patches; Continuo offers loading at launch.')
            for char,num in sorted(counts.items()):line(f'{char}  |  {num} recorded edit(s)')
            if edits>portable:line(f'{edits-portable} edit(s) excluded from portable export')
        elif workspace=='Visuals':
            for name,on in [('Core HUD',overlay),('Hitboxes',any(hitboxes.values())),('Hurtboxes',any(hurtboxes.values())),('Range ruler',ruler)]:
                line(name,'ON' if on else 'OFF',bool(on))
            line('Hitbox Legend','Use the overlay legend for Enhanced, Precise, Trail and Box display modes.')
        else:
            line('Win Score / Queue','Scoring enabled' if scoring else 'Scoring not enabled',scoring)
            line('In-Game Text and Quick Display','Native text, tournament branding and broadcast notifications.')
            line('Custom Music','Configure sources, playlists and playback rules.')
    finally:screen.set_clip(previous)
    return controls
