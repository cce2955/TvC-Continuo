"""Native HUD client. Existing HUD editor owns scoring; worker owns text writes."""
import atexit
import math
import struct
import copy
import json
import threading
import time
from pathlib import Path
from tvcgui.core.paths import user_data_path
from . import installer as native
from .notifications import Notifications, OPTIONS, SAMPLES

DEFAULT_LAYOUT = {'p1': [-225, 85, 20, 'FFFFFF', 2.0, 'right'],
                  'p2': [250, 85, 20, 'FFFFFF', 2.0, 'left'],
                  'winner': [25, 10, 24, 'FFFFFF', 2.0, 'center'],
                  'score': [25, 10, 24, 'FFFFFF', 2.0, 'center'],
                  'music': [-300, -340, 20, 'FFFFFF', 1.5, 'left']}
DEFAULT_LAYOUT.update({k: [25, -180, 20, 'FFFFFF', 1.5, 'center'] for k in OPTIONS})
PATH = Path(user_data_path('native_tournament.json'))
DEFAULT = dict(notifications={}, broadcast_text="", branding_text="", music_popup=False, enabled=False, names=['',''], target=3, preserve=False, queue=[], rotation='winner', double_ko=0, requeue=True, rainbow=False, layout=DEFAULT_LAYOUT, animation="slide", duration=300, autofit=True, layout_version=2)
SESSION_KEYS = frozenset({"enabled", "names", "queue"})
lock = threading.RLock()
config = copy.deepcopy(DEFAULT)
status = 'Disabled'
_pending = None
_preview = None
_replay = 0

def set_preview(key=None, text="", replay=False):
    global _preview, _replay
    with lock:
        _preview = (key, text) if key in DEFAULT_LAYOUT else None
        if replay: _replay += 1

_thread = None
_last = None
_result = None
_armed = False
_saved_holds = None
_applied = None
try:
    loaded = json.loads(PATH.read_text(encoding='utf8'))
    if isinstance(loaded, dict):
        config.update({k: loaded[k] for k in DEFAULT if k in loaded and k not in SESSION_KEYS})
except (OSError, ValueError):
    pass

for key, value in DEFAULT_LAYOUT.items(): config['layout'].setdefault(key, copy.deepcopy(value))

# Migrate only untouched old defaults; preserve user edits.
for key, old in {'music':[-300,-220,20,'FFFFFF',1.5,'left'], 'p1':[-235,95,20,'FFFFFF',2.0,'right'], 'p2':[235,95,20,'FFFFFF',2.0,'left'], 'winner':[0,125,24,'FFFFFF',2.0,'center'], 'score':[0,20,24,'FFFFFF',2.0,'center']}.items():
    if config['layout'].get(key)==old: config['layout'][key]=copy.deepcopy(DEFAULT_LAYOUT[key])
_font=(Path(__file__).parent/'tvc_font_v10.bin').read_bytes()
_glyph={chr(i):struct.unpack_from('>H',_font,0xe1c8+2*(i-39))[0] for i in range(39,123)}
_glyph.update({chr(c):g for c,g in (struct.unpack_from('>HH',_font,0xe286+4*i) for i in range(24))})
def width(text,size):
    return sum(_font[0xe070+3*_glyph.get(ch,_glyph['?'])+2] for ch in text)*size/29

def save():
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix('.tmp')
    tmp.write_text(json.dumps({k: v for k, v in config.items() if k not in SESSION_KEYS}, indent=2), encoding='utf8')
    tmp.replace(PATH)

def snapshot():
    with lock: return copy.deepcopy(config), status

def configure(values):
    global _applied
    with lock:
        config.update(copy.deepcopy(values)); save()

def rotate(winner):
    names, q, rule = list(config['names']), config['queue'], config['rotation']
    if rule == 'manual' or not q or (rule == 'both' and len(q)<2): return
    i = 0 if winner == 'P1' else 1
    if rule == 'both': config['names'] = q[:2]; config['queue'] = q[2:] + ([n for n in names if n] if config['requeue'] else [])
    else:
        out = 1-i if rule == 'winner' else i
        config['names'][out] = q.pop(0)
        if names[out] and config['requeue']: q.append(names[out])
    save()

def rows(c, counts, winner, now, preview=None, music="", notice=None):
    names = c['names']; label = [names[i] or f'Player {i+1}' for i in range(2)]
    message = (label[0 if winner=='P1' else 1]+' wins the set!') if winner in ('P1','P2') else ''
    def row(key, text):
        x,y,size,hexcolor,outline,align = c['layout'][key]
        text = ''.join(ch if 32 <= ord(ch) <= 126 else '?' for ch in text)
        limit=150 if key in ('p1','p2') else 480
        if c['autofit'] and width(text,size)>limit: size=max(8,size*limit/width(text,size))
        if len(text)>63 or (c['autofit'] and width(text,size)>limit):
            text=text[:60]
            while text and c['autofit'] and width(text+'...',size)>limit: text=text[:-1]
            text+='...'
        x -= width(text,size)*({'right':1,'center':.5}.get(align,0))
        rgb = bytes.fromhex(hexcolor)
        if text and c['rainbow'] and key=='winner': rgb=bytes(int(base + amp * math.sin(2 * math.pi * (now * .35 + offset))) for base, amp, offset in ((190,55,0),(185,55,.33),(220,35,.66)))
        return text,x,y,size,rgb+b'\xff',outline
    extra = row(*notice) if notice else row('music',music)
    if preview:
        key, custom = preview
        if key in OPTIONS: return [row('p1',names[0]),row('p2',names[1]),row(key,custom or SAMPLES[key])]
        if key == 'music': return [row('p1',names[0]),row('p2',names[1]),row('music',custom or 'Neon Skyline')]
        samples = {'p1': label[0], 'p2': label[1], 'score': f'{label[0]} 2 - 1 {label[1]}', 'winner': label[0]+' wins the set!'}
        if custom: samples[key] = custom
        return [row('p1',samples['p1']), row('p2',samples['p2']), row(key if key in ('score','winner') else 'score', samples[key if key in ('score','winner') else 'score'])]
    if not c['enabled']:
        return [row('p1',''),row('p2',''),extra]
    if c['preserve']:
        return [row('winner' if message else 'score',message or f'{label[0]} {counts[0]} - {counts[1]} {label[1]}'),extra,row('p2','')]
    return [row('p1',names[0]),row('p2',names[1]),row('winner',message) if message else extra]

_stop=threading.Event()

def animated(rows, fraction, mode):
    f=max(0,min(1,fraction)); f=f*f*(3-2*f)
    return [(t,x,y+(1-f)*12 if mode=='slide' else y, size*(.8+.2*f) if mode=='pop' else size, rgb[:3]+bytes([round(rgb[3]*f)]), outline if f>=1 else 0) for t,x,y,size,rgb,outline in rows]

def animated_selected(rows, fraction, mode, indices=None):
    changed = animated(rows, fraction, mode)
    return [new if indices is None or i in indices else old for i,(old,new) in enumerate(zip(rows,changed))]

def transition(rows, entering=True, indices=None):
    mode=config['animation']; duration=max(.1,min(1,float(config['duration'])/1000))
    if mode=='none': return rows
    start=time.monotonic()
    while True:
        f=min(1,(time.monotonic()-start)/duration)
        native.update_live(animated_selected(rows,f if entering else 1-f,mode,indices))
        if f>=1: break
        time.sleep(.016)
    return rows

def shutdown():
    _stop.set()
    if _thread and _thread.is_alive(): _thread.join(2)
    if _thread and _thread.is_alive(): return
    try:
        if native.owned() and native.read(0x80000000,6)==b'STKE08':
            if _last and native.u(native.MARK+480): transition(_last,False)
            native.unload()
    except Exception as exc: print('Native HUD cleanup:',exc)

atexit.register(shutdown)

def _worker():
    global status, _last
    seen_replay = 0
    while not _stop.is_set():
        with lock: job, replay, preview = _pending, _replay, _preview
        if job is None: time.sleep(.1); continue
        try:
            if native.read(0x80000000,6)!=b'STKE08': raise RuntimeError('Waiting for TvC')
            if not native.owned(): _last=None
            if job is False:
                if native.owned() and native.u(native.MARK+480):
                    if _last: transition(_last,False)
                    native.unload()
                _last=None; status='Hidden'; time.sleep(.2); continue
            if _last is None or not native.owned():
                native.ensure_installed(); _last=None
            if job != _last or replay != seen_replay or not native.u(native.MARK+480):
                changed = _last is None
                if (replay != seen_replay or (changed and not preview)) and config['animation']!='none':
                    if _last: transition(_last,False)
                    native.update(animated(job,0,config['animation']), previous=None)
                    transition(job)
                else:
                    # Only animate slots whose string changes; leave names and color-only updates alone.
                    outgoing = {i for i,(old,new) in enumerate(zip(_last or [],job)) if old[0] and old[0]!=new[0]}
                    incoming = {i for i,(old,new) in enumerate(zip(_last or [],job)) if new[0] and old[0]!=new[0]}
                    if config['animation']!='none' and not preview and (outgoing or incoming):
                        if outgoing: transition(_last,False,outgoing)
                        native.update(animated_selected(job,0,config['animation'],incoming), previous=None)
                        if incoming: transition(job,True,incoming)
                    else: native.update(job, previous=_last)
                _last=job; seen_replay=replay
            status='Native HUD active'
        except Exception as exc:
            status=str(exc); _last=None; time.sleep(1)
        time.sleep(.15)

_music_key = None
_music_until = 0.0
_music_text = ''

def music_message(active, now):
    global _music_key, _music_until, _music_text
    if not active or not config['music_popup']:
        _music_key = None; _music_until = 0; _music_text = ''
        return ''
    from tvcgui.features.audio.music_player import controller as audio
    identity = audio.native_notification_identity()
    if identity is False:  # audio lock busy; never block the HUD tick
        return _music_text if now < _music_until else ''
    if identity is None:
        _music_key = None; _music_until = 0; _music_text = ''
        return ''
    if identity != _music_key:
        _music_key = identity
        _music_text = Path(identity[1]).stem
        _music_until = now + 4.0 + (0 if config['animation']=='none' else config['duration']/1000)
    return _music_text if now < _music_until else ''

_notices = Notifications()
_point = None
_stage_identity = None
_stage_sample_at = 0.0
_streak_name = None
_streak_count = 0

def stage_intro(active, now):
    global _stage_identity, _stage_sample_at
    if not active or not config['notifications'].get('stage'):
        _stage_identity = None
        return
    if now < _stage_sample_at: return
    _stage_sample_at = now + .15
    from tvcgui.platform import dolphin
    from tvcgui.features.audio.music_player import _read_director, STAGE_RESULT, STAGE_NAMES
    ptr, phase = _read_director(dolphin)
    if phase != 4:
        if ptr == 0 or phase is not None: _stage_identity = None
        return
    stage = dolphin.rd32(STAGE_RESULT)
    if stage not in STAGE_NAMES: return
    identity = (ptr, stage)
    if identity != _stage_identity:
        _stage_identity = identity
        _notices.post('stage', STAGE_NAMES[stage].upper(), now, 15, 5)

def broadcast():
    with lock:
        if config['notifications'].get('broadcast'):
            _notices.post('broadcast',config['broadcast_text'],time.monotonic(),40)

def notice_for(c, now, music):
    enabled={k for k,v in c['notifications'].items() if v}
    if music: return ('music',music)
    chosen=_notices.choose(now,enabled)
    if chosen: return chosen
    if 'branding' in enabled and c['branding_text']: return ('branding',c['branding_text'])
    return None

def tick(editor, *, active, unsafe=False):
    global _pending,_thread,_result,_armed,_saved_holds,_applied,_point,_streak_name,_streak_count
    with lock:
        c=config; state=editor.get_hud_editor_runtime_state()
        now=time.monotonic(); music=music_message(active and not unsafe,now)
        if unsafe or not active:
            _notices.clear(); _point=None
        stage_intro(active and not unsafe, now)
        notice=notice_for(c,now,music)
        if not c['enabled']:
            _point=None; _streak_name=None; _streak_count=0; _result=None
            if _armed:
                if _saved_holds is not None:
                    for p, hold in _saved_holds.items(): editor._runtime_hold(p).update(hold)
                editor.set_first_to_target(None); _armed=False; _applied=None
            if (_preview or notice) and active and not unsafe:
                _pending=rows(c,(0,0),None,now,_preview,music,notice)
                if _thread is None:
                    _thread=threading.Thread(target=_worker,daemon=True,name='Native tournament HUD'); _thread.start()
            elif _thread: _pending=False
            return
        if unsafe or not active:
            if _thread: _pending=False
            return
        signature=(int(c['target']),bool(c['preserve']))
        if not _armed:
            if not _armed: _saved_holds={p:dict(editor._runtime_hold(p)) for p in ('P1','P2')}
            editor.set_first_to_target(signature[0]); _armed=True; _applied=signature; _result=None
            state=editor.get_hud_editor_runtime_state(); _point=None; _streak_name=None; _streak_count=0; _notices.clear()
        if signature != _applied:
            editor._HUD_EDITOR_RUNTIME_STATE['first_to_target'] = signature[0]
            _applied = signature
        winner=state.get('first_to_winner')
        if _result and not winner:
            old_names=list(c['names']); rotate(_result)
            if old_names != c['names'] and c['notifications'].get('lobby'):
                _notices.post('lobby','Next: '+ ' vs '.join(n or f'Player {i+1}' for i,n in enumerate(c['names'])),now,20)
        if winner and not _result:
            name=c['names'][0 if winner=='P1' else 1] or winner
            if name==_streak_name: _streak_count+=1
            else: _streak_name=name; _streak_count=1
            if _streak_count>=3 and c['notifications'].get('streak'):
                _notices.post('streak',f'{name}: {_streak_count} SET WIN STREAK!',now,30,8)
        _result=winner
        counts=tuple(state['first_to_counts'][p] for p in ('P1','P2'))
        point=tuple(n==signature[0]-1 for n in counts) if signature[0]>1 and not winner else (False,False)
        if point!=_point and any(point) and c['notifications'].get('match_point'):
            label=c['names'][0 if point[0] else 1] or ('P1' if point[0] else 'P2')
            _notices.post('match_point','DOUBLE MATCH POINT' if all(point) else label+' MATCH POINT',now,35)
        _point=point
        notice=notice_for(c,now,music)
        if not c['preserve']:
            for p,n in zip(('P1','P2'),counts):
                editor._runtime_hold(p).update(enabled=True,auto=True,value=n)
        elif _saved_holds:
            for p in ('P1','P2'):
                hold=editor._runtime_hold(p)
                hold.update(enabled=_saved_holds[p]['enabled'],auto=_saved_holds[p]['auto'])
        _pending=rows(c,counts,winner,now,_preview,music,notice)
        if _thread is None:
            _thread=threading.Thread(target=_worker,daemon=True,name='Native tournament HUD'); _thread.start()
