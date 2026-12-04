"""Read-only quote selection; no game dialogue writes."""
import json, random
from pathlib import Path
from functools import lru_cache
from tvcgui.core.constants import CHAR_NAMES

@lru_cache(maxsize=1)
def bank():
    return json.loads(Path(__file__).with_name('quote_bank.json').read_text(encoding='utf8'))

ROSTER={i:n for i,n in CHAR_NAMES.items() if i not in (23,24,25)}
DEFAULT=dict(enabled=False, ratio=70, source='Original + Custom', custom=[])
SAMPLE="I'm still not good enough... I need to keep improving!"

def settings(c):
    return {k: c.get('quotes', {}).get(k, v) for k, v in DEFAULT.items()}

def clean(text):
    text=text.translate(str.maketrans({'’':"'",'‘':"'",'“':'"','”':'"','…':'...','–':'-','—':'-'}))
    return ' '.join(''.join(ch if 32<=ord(ch)<=126 or ch=='♪' else ' ' if ch.isspace() else '?' for ch in text).split())

def validate_custom(items):
    if not isinstance(items,list) or len(items)>2000: raise ValueError('Expected a list of at most 2000 quotes')
    result=[]
    for item in items:
        if not isinstance(item,dict): raise ValueError('Invalid quote')
        speaker,kind,target,text=(item.get(k) for k in ('speaker','kind','target','text'))
        if speaker not in ROSTER or kind not in ('general','matchup','teammate') or (kind!='general' and target not in ROSTER) or not isinstance(text,str) or not text.strip() or len(text)>240: raise ValueError('Invalid character, context or quote (240 characters maximum)')
        result.append(dict(speaker=speaker,kind=kind,target=target if kind!='general' else None,text=clean(text)))
    return result

def original_quotes(speaker, kind, target=None):
    """Return the same original candidates used by live selection, with provenance."""
    result=[]
    for s in bank():
        if s['speaker_id'] != speaker: continue
        text=s['text']
        if kind=='matchup' and s['selector']=='opponent_specific' and s['target_id']==target and '{name}' not in text:
            pass
        elif kind=='general' and s['selector']=='general_slot' and s['slot'] in range(6) and '{name}' not in text:
            pass
        elif kind=='teammate' and s['name_role']=='teammate' and target in ROSTER:
            text=text.replace('{name}',ROSTER[target])
        else: continue
        result.append(dict(s, text=clean(text)))
    return result

def choose(c,speaker,opponent,teammate,last='',rng=random):
    cfg=settings(c); original=[]; custom=[]
    for kind,target in (('general',None),('matchup',opponent),('teammate',teammate)):
        original.extend(('general' if kind=='general' else 'matchup',s['text']) for s in original_quotes(speaker,kind,target))
    for s in validate_custom(cfg['custom']):
        if s['speaker']!=speaker: continue
        kind=s['kind']; target=s['target']
        if kind=='general' or (kind=='matchup' and target==opponent) or (kind=='teammate' and target==teammate): custom.append(('general' if kind=='general' else 'matchup',s['text']))
    source=cfg['source']; pool=original if source=='Original only' else custom if source=='Custom only' else (custom or original) if source=='Prefer Custom' else original+custom
    kind='matchup' if rng.random()*100 < float(cfg['ratio']) else 'general'
    choices=list(dict.fromkeys(t for k,t in pool if k==kind)) or list(dict.fromkeys(t for k,t in pool))
    return rng.choice([t for t in choices if t!=last] or choices) if choices else ''

def point(rows):
    live=[r for r in rows if int(r.get('cur',0))>0]
    if len(live)==1: return live[0]['id']
    def standby(r):
        return 'assist standby' in str(r.get('mv_label','')).lower() or str(r.get('mv_id_display',r.get('cur_anim','')))=='430'
    active=[r for r in live if not standby(r)]
    return active[0]['id'] if len(active)==1 else None

class Tracker:
    def __init__(self): self.clear(); self.last=''
    def clear(self): self.armed=False; self.pending=None; self.text=''; self.previous=None; self.director=None; self.menu_seen=False; self.reason='Waiting for live match'
    def tick(self,c,snaps,active,phase,director,now):
        if not settings(c)['enabled'] or not active or phase is None or phase<4 or not director:
            self.clear(); return ''
        if self.director!=director: self.clear(); self.director=director
        # Phase 11 is the observed VS END MENU in STKE08.
        if self.menu_seen and phase!=11:
            self.clear(); self.director=director
        cfg=settings(c)
        teams=[[snaps.get(f'P{i}-C{j}') for j in (1,2)] for i in (1,2)] if isinstance(snaps,dict) else []
        valid=bool(teams) and all(isinstance(r,dict) and r.get('base') and r.get('max',0)>0 and isinstance(r.get('cur'),int) and r.get('id') in ROSTER for team in teams for r in team)
        if valid:
            dead=[all(r['cur']<=0 for r in team) for team in teams]
            if phase==4 and not any(dead):
                self.armed=True; self.pending=None; self.text=''
                self.previous=teams; self.reason='Armed'
            elif self.text:
                pass  # Ignore post-KO health changes while the quote is latched.
            elif all(dead): self.armed=False; self.pending=None; self.text=''
            elif self.armed and any(dead) and self.previous:
                loser=dead.index(True); winner=1-loser
                speaker=point(teams[winner]); speaker=point(self.previous[winner]) if speaker is None else speaker; opponent=point(self.previous[loser]); teammate=next((r['id'] for r in teams[winner] if r['id']!=speaker),None)
                self.pending=(speaker,opponent,teammate) if speaker in ROSTER else None; self.armed=False
                self.reason='KO captured' if self.pending else 'KO: ambiguous winning character'
        # Confirm a post-battle phase before publishing the captured KO.
        # Hold the selected quote without a timer until match exit/reset.
        if self.pending and phase>=5:
            self.text=choose(c,*self.pending,last=self.last); self.pending=None
            self.reason='Quote held until exit' if self.text else 'No eligible quote'
            if self.text: self.last=self.text
        if phase==11: self.menu_seen=True
        return self.text
