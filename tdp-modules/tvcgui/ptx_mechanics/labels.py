"""User-facing names only. Keep native selector choice IDs unchanged."""
from .selector import CHOICES

PTX_NAMES={0:'No weapon',1:'Machine gun',2:'Shotgun',4:'Missile',8:'Super missile'}
PTX_UNITS={1:('bullet','bullets'),2:('shell','shells'),4:('missile','missiles'),8:('missile','missiles')}
CHOICE_NAMES=dict(zip(CHOICES,('Natural', 'Machine gun','Shotgun','Missile','Super missile')))

def weapon_name(flag):
    return PTX_NAMES.get(flag,f'Unknown weapon ({flag:#x})')

def ammo_unit(flag,n=None):
    units=PTX_UNITS.get(flag,('round','rounds'))
    return units[0 if n==1 else 1]

def ammo_count(flag,n):
    return f'{n} {ammo_unit(flag,n)}'

def ammo_status(flag, status):
    # Convert controller messages without changing mechanics or parsing internal IDs.
    import re
    m=re.match(r'^(Set|Auto-refill): (\d+) / (\d+) \| writes (\d+)$',status)
    if m:
        kind,actual,target,writes=m.groups()
        return f'{kind}: {ammo_count(flag,int(actual))} / {ammo_count(flag,int(target))} | writes {writes}'
    m=re.match(r'^Holding (\d+) \| refills (\d+)$',status)
    if m:return f'Maintaining {ammo_count(flag,int(m[1]))} | refills {m[2]}'
    return status


def choose_slot(selected, follow_active, entries, fighters, ptx_slot):
    """Prefer the active supported fighter on the selected team, or preserve manual selection."""
    active=[s for s in entries if fighters.get(s,{}).get('active')]
    if follow_active and active:
        team=(selected or 'P1').split('-')[0]
        chosen=next((s for s in active if s.split('-')[0]==team),None)
        if chosen is not None:selected=chosen
        elif selected not in entries:selected=active[0]
    if selected not in entries:
        selected=ptx_slot if ptx_slot in entries else next(iter(entries),None)
    return selected


# Raw ammunition units, never attack counts, are passed to memory writes.
def ammo_presets(flag):
    return {1:(10,30,60,120),2:(3,6,12,30),4:(1,3,10,30),8:(1,3,10,30)}.get(flag,())

def attack_equivalent(flag,n):
    if type(n) is not int or n<0:return ''
    if flag==1:
        bursts,left=divmod(n,10)
        return f'{bursts} full burst'+('' if bursts==1 else 's')+(f' + {left} spare bullet'+('' if left==1 else 's') if left else '')
    if flag in (4,8):return f'{n} shot'+('' if n==1 else 's')
    return ''

def preset_label(flag,n):
    if flag==1:return f'{n} bullets / {n//10} burst'+('' if n==10 else 's')
    if flag in (4,8):return f'{n} missile'+('' if n==1 else 's')
    return ammo_count(flag,n)
