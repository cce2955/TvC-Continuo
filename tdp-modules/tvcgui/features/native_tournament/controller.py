"""Native HUD client. Existing HUD editor owns scoring; worker owns text writes."""
from collections import deque
import atexit
import math
import re
from functools import lru_cache
import struct
import copy
import json
import threading
import time
from pathlib import Path
from tvcgui.core.paths import user_data_path
from . import installer as native
from . import fonts, quotes
from tvcgui.platform.dolphin import get_emulated_write_quarantine_state
from .notifications import Notifications, OPTIONS, SAMPLES

DEFAULT_LAYOUT = {'p1': [-225, 85, 20, 'FFFFFF', 2.0, 'right'],
                  'p2': [250, 85, 20, 'FFFFFF', 2.0, 'left'],
                  'winner': [25, 10, 24, 'FFFFFF', 2.0, 'center'],
                  'score': [25, 10, 24, 'FFFFFF', 2.0, 'center'],
                  'music': [-300, -340, 20, 'FFFFFF', 1.5, 'left']}
DEFAULT_LAYOUT['quote'] = [25, -225, 16, 'FFFFFF', 1.5, 'center']
DEFAULT_LAYOUT.update({k: [25, -180, 20, 'FFFFFF', 1.5, 'center'] for k in OPTIONS})
PATH = Path(user_data_path('native_tournament.json'))
NAME_DEFAULT = dict(text_visible=True, music_note=True, music_prefix='', music_upper=False, music_seconds=4.0, set_title='', wording={}, visibility='tournament', prefix='', suffix='', opacity=100, animation='inherit')
DEFAULT = dict(lobby_motion=True, lobby_celebration=4.0, lobby_duration=450, lobby_style="both", quotes=copy.deepcopy(quotes.DEFAULT), font=fonts.DEFAULT_FONT, score_display="named", casual_score=False, winner_visible=True, templates={}, text_visible=True, music_note=True, music_prefix='', music_upper=False, music_seconds=4.0, set_title='', wording={}, name_options=[copy.deepcopy(NAME_DEFAULT) for _ in range(2)], link_names=False, notifications={}, broadcast_text="", branding_text="", music_popup=False, enabled=False, names=['',''], target=3, preserve=False, queue=[], rotation='winner', double_ko=0, requeue=True, rainbow=False, layout=DEFAULT_LAYOUT, animation="slide", duration=300, autofit=True, layout_version=2)
SESSION_KEYS = frozenset({"enabled", "names", "queue"})
lock = threading.RLock()
config = copy.deepcopy(DEFAULT)
status = 'Disabled'
# Bounded, in-memory diagnostics. No emulator reads or disk writes.
_diag_errors = deque(maxlen=16)
_diag = {'ticks': 0, 'tick_ms': 0.0, 'tick_max_ms': 0.0,
         'renderer_updates': 0, 'renderer_ms': 0.0, 'renderer_max_ms': 0.0}

def record_error(source, exc):
    message = f'{source}: {type(exc).__name__}: {exc}'[:500]
    if not _diag_errors or _diag_errors[-1][1] != message:
        _diag_errors.append((time.strftime('%H:%M:%S'), message))

def diagnostics():
    return dict(_diag, status=status, worker_alive=bool(_thread and _thread.is_alive()),
                errors=list(_diag_errors.copy()))

def renderer_probe():
    """Read-only snapshot, requested explicitly from Diagnostics."""
    try:
        if native.read(0x80000000,6)!=b'STKE08':
            return 'Game: not attached to STKE08'
        mark=native.read(native.MARK,8)
        hooks=' / '.join(f'{native.u(slot):08X}' for slot in (0x803bb3a4,0x803bb3a8))
        lines=[f'Marker: {mark.hex()} | hooks: {hooks}']
        lines.append('Write quarantine: '+str(get_emulated_write_quarantine_state()))
        try:
            lines.append('Selected font matches guest: '+str(native.font_matches(config['font'])))
        except Exception as exc:
            lines.append('Font probe failed: '+str(exc))
        if mark in (b'TVCCNT12',b'TVCCNT13'):
            lines.append(f'Init state: {native.u(native.MARK+24)} | phase: {native.u(native.MARK+68)} | enabled: {native.u(native.MARK+480)}')
            lines.append(f'Init hook calls: {native.u(native.MARK+8)} | last pane name word: {native.u(native.MARK+20):08X} | font init return: {native.u(native.MARK+28)}')
            lines.append(f'Draw attempts: {native.u(native.MARK+468)} | returns: {native.u(native.MARK+472)} | pane: {native.u(native.MARK+476):08X}')
            offset,count=(0xde4,8) if mark==b'TVCCNT13' else (840,3)
            lines.append('Active slot flags: '+', '.join(str(native.u(native.MARK+offset+i*160)) for i in range(count)))
        else:
            lines.append(f'Base scratch zero: {not any(native.read(native.BASE,len(native.PAYLOAD)))} | expanded scratch zero: {not any(native.read(native.MARK+0xde4,1280))}')
        with lock:
            job=_pending
            lines.append('Text permission: '+str(_diag.get('text_gate','not sampled')))
            lines.append('Music notification active: '+str(bool(_music_text and time.monotonic()<_music_until)))
            lines.append(f'Quote tracker: {_quote_tracker.reason} | pending KO: {bool(_quote_tracker.pending)} | menu seen: {_quote_tracker.menu_seen} | quote active: {bool(_quote_text)}')
            lines.append(f'Pending: {"none" if job is None else "hidden" if job is False else str(sum(bool(r[0]) for r in job))+" nonempty rows"} | preview: {bool(_preview)}')
        return '\n'.join(lines)
    except Exception as exc:
        return f'Read-only probe: {type(exc).__name__}: {exc}'


_pending = None
_text_permitted = False
_pending_font = fonts.DEFAULT_FONT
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
_rotation_display = None
_armed = False
_casual = False
_reset_requested = False
_score_request = None
_manual_hud_sync = False
_saved_holds = None
_applied = None
try:
    loaded = json.loads(PATH.read_text(encoding='utf8'))
    if isinstance(loaded, dict):
        config.update({k: loaded[k] for k in DEFAULT if k in loaded and k not in SESSION_KEYS})
except (OSError, ValueError):
    pass

if not isinstance(config.get('templates'), dict): config['templates'] = {}

config['name_options'] = [dict(NAME_DEFAULT, **(config['name_options'][i] if isinstance(config['name_options'], list) and len(config['name_options']) > i and isinstance(config['name_options'][i], dict) else {})) for i in range(2)]

for key, value in DEFAULT_LAYOUT.items(): config['layout'].setdefault(key, copy.deepcopy(value))

# Migrate only untouched old defaults; preserve user edits.
for key, old in {'quote':[25,-205,18,'FFFFFF',1.5,'center'], 'music':[-300,-220,20,'FFFFFF',1.5,'left'], 'p1':[-235,95,20,'FFFFFF',2.0,'right'], 'p2':[235,95,20,'FFFFFF',2.0,'left'], 'winner':[0,125,24,'FFFFFF',2.0,'center'], 'score':[0,20,24,'FFFFFF',2.0,'center']}.items():
    if config['layout'].get(key)==old: config['layout'][key]=copy.deepcopy(DEFAULT_LAYOUT[key])
config['font']=fonts.resolve(config.get('font'))

def width(text,size,font_key=None):
    return fonts.width(text,size,font_key or config['font'])

# One short-lived writer, only when persistent preferences change.
_save_event = threading.Event()
_save_thread = None
_save_generation = 0
_save_written = 0

def _save_worker():
    global _save_written, _save_thread
    while True:
        _save_event.clear()
        _save_event.wait(.35)
        with lock:
            generation = _save_generation
            data = copy.deepcopy({k: v for k, v in config.items() if k not in SESSION_KEYS})
        try:
            PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = PATH.with_suffix('.tmp')
            tmp.write_text(json.dumps(data, indent=2), encoding='utf8')
            tmp.replace(PATH)
        except Exception as exc:
            record_error('preferences save', exc)
            with lock:
                if generation == _save_generation:
                    _save_thread = None
                    return
            continue
        with lock:
            _save_written = generation
            if generation == _save_generation:
                _save_thread = None
                return

def save():
    global _save_thread, _save_generation
    with lock:
        _save_generation += 1
        _save_event.set()
        if _save_thread is None:
            _save_thread = threading.Thread(target=_save_worker, name='Native preferences', daemon=True)
            _save_thread.start()

def _flush_preferences():
    with lock:
        worker = _save_thread
    if worker is not None:
        worker.join(2)

atexit.register(_flush_preferences)

def snapshot():
    with lock: return copy.deepcopy(config), status

def presentation(state, now=None):
    """Read-only next-set projection; the editor retains its native result latch."""
    with lock:
        now = time.monotonic() if now is None else now
        view = dict(state)
        c = copy.deepcopy(config)
        event = _rotation_display
        if event and c['enabled'] and state.get('first_to_winner') == event['winner']:
            if now < event['until']:
                c['names'] = list(event['old_names'])
                view['first_to_counts'] = dict(event['counts'])
            else:
                view.update(first_to_counts={'P1':0,'P2':0}, first_to_winner=None,
                            first_to_result='Next matchup ready — waiting for match')
        return c, view, copy.deepcopy(event)


def configure(values):
    global _applied, _manual_hud_sync
    if 'font' in values:
        values=dict(values, font=fonts.resolve(values['font']))
    with lock:
        changed = {k: v for k, v in values.items() if config.get(k) != v}
        if not changed: return
        if "preserve" in changed or "enabled" in changed:
            _manual_hud_sync = False
        config.update(copy.deepcopy(changed))
        if any(k not in SESSION_KEYS for k in changed): save()

def manual_hud_sync_active():
    with lock:
        return bool(_manual_hud_sync and config["enabled"])

def reset_score():
    global _reset_requested
    with lock: _reset_requested = True

def request_score(expected, names, values, complete=False):
    global _score_request
    with lock:
        if _score_request is not None: return False
        _score_request = (tuple(expected), tuple(names), tuple(values), bool(complete))
        return True

def score_enabled(c):
    return c.get('score_display') != 'hidden' and (c.get('casual_score', False) or (c['enabled'] and c['preserve']))

def commit_name(index, expected, value):
    """Compare and update one session-only name under the controller lock."""
    with lock:
        if config['names'][index] != expected:
            return False
        config['names'][index] = value[:256]
        return True


def swap_names():
    """Swap the two session-only player names atomically."""
    with lock:
        config['names'] = list(reversed(config['names']))
        return list(config['names'])


def rotate(winner):
    names, q, rule = list(config['names']), config['queue'], config['rotation']
    if rule == 'manual' or not q or (rule == 'both' and len(q)<2): return
    i = 0 if winner == 'P1' else 1
    if rule == 'both': config['names'] = q[:2]; config['queue'] = q[2:] + ([n for n in names if n] if config['requeue'] else [])
    else:
        out = 1-i if rule == 'winner' else i
        config['names'][out] = q.pop(0)
        if names[out] and config['requeue']: q.append(names[out])

def visible_names(c):
    return [n if n and (o['visibility']=='always' or (o['visibility']=='tournament' and c['enabled'])) else '' for n,o in zip(c['names'],c['name_options'])]

MESSAGE_DEFAULTS = {
    'winner': '{player} wins the set!', 'point': '{player} MATCH POINT',
    'double': 'DOUBLE MATCH POINT', 'streak': '{player}: {streak} SET WIN STREAK!',
    'next': 'Next: {p1} vs {p2}', 'music': '{note}{prefix}{song}',
    'stage': '{stage}', 'score': '{title_prefix}{p1} {score} {p2}',
    'branding': '{text}', 'broadcast': '{text}',
}
MESSAGE_FIELDS = {
    'winner': 'player winner loser p1 p2 score ft title',
    'point': 'player p1 p2 score ft title', 'double': 'p1 p2 score ft title',
    'streak': 'player winner loser streak p1 p2 score ft title',
    'next': 'next p1 p2 ft title', 'music': 'note prefix song', 'stage': 'stage',
    'score': 'title_prefix title p1 p2 score ft',
    'branding': 'text title p1 p2 ft', 'broadcast': 'text title p1 p2 ft',
}
def message_template(c, key):
    custom = c.get('templates', {})
    if isinstance(custom, dict) and isinstance(custom.get(key), str): return custom[key]
    old = c.get('wording', {}).get(key)
    if old:
        return {'winner':'{player} '+old, 'point':'{player} '+old,
                'double':old, 'next':old+' {p1} vs {p2}'}.get(key, MESSAGE_DEFAULTS[key])
    return MESSAGE_DEFAULTS[key]

@lru_cache(maxsize=128)
def _expand(template, values):
    mapping = dict(values)
    return re.sub(r'\{([a-z_][a-z_0-9]*)\}', lambda m: mapping.get(m[1], m[0]), template)

def message(c, key, counts=(0,0), **values):
    p1,p2 = [n.strip() or f'Player {i+1}' for i,n in enumerate(c['names'])]
    context = dict(p1=p1,p2=p2,score=f'{counts[0]} - {counts[1]}',ft=str(c['target']),
                   title=c['set_title'],title_prefix=c['set_title']+' | ' if c['set_title'] else '')
    context.update(values)
    return _expand(message_template(c,key), tuple((k,str(context.get(k,''))) for k in MESSAGE_FIELDS[key].split()))

def render_winner(c, counts, winner):
    i = 0 if winner == 'P1' else 1
    names = [n or f'Player {j+1}' for j,n in enumerate(c['names'])]
    return message(c,'winner',counts,player=names[i],winner=names[i],loser=names[1-i])

def render_score(c, counts):
    if c.get('score_display') == 'numeric':
        return f'{counts[0]} - {counts[1]}'
    return message(c,'score',counts)

def _base_rows(c, counts, winner, now, preview=None, music="", notice=None):
    if not c['text_visible'] and not preview:
        return [('',0,0,20,b'\xff'*4,0)]*3
    measure=lambda text,size: width(text,size,c.get('font',fonts.DEFAULT_FONT))
    names = c['names']; label = [names[i] or f'Player {i+1}' for i in range(2)]
    message = render_winner(c, counts, winner) if c['enabled'] and winner in ('P1','P2') and c.get('winner_visible', True) else ''
    def row(key, text):
        x,y,size,hexcolor,outline,align = c['layout'][key]
        opacity=255
        if key in ('p1','p2'):
            i=int(key[-1])-1; opt=c['name_options'][i]
            if i==1 and c['link_names']:
                _,_,size,hexcolor,outline,_=c['layout']['p1']
                opacity=round(255*c['name_options'][0]['opacity']/100)
            else: opacity=round(255*opt['opacity']/100)
            if text: text=opt['prefix']+text+opt['suffix']
        text = ''.join(ch if 32 <= ord(ch) <= 126 or ch == '♪' else '?' for ch in text)
        limit=150 if key in ('p1','p2') else 480
        if c['autofit'] and measure(text,size)>limit: size=max(8,size*limit/measure(text,size))
        if len(text)>63 or (c['autofit'] and measure(text,size)>limit):
            text=text[:60]
            while text and c['autofit'] and measure(text+'...',size)>limit: text=text[:-1]
            text+='...'
        x -= measure(text,size)*({'right':1,'center':.5}.get(align,0))
        rgb = bytes.fromhex(hexcolor)
        if text and c['rainbow'] and key=='winner': rgb=bytes(int(base + amp * math.sin(2 * math.pi * (now * .35 + offset))) for base, amp, offset in ((190,55,0),(185,55,.33),(220,35,.66)))
        return text,x,y,size,rgb+bytes([max(0,min(255,opacity))]),outline
    extra = row(*notice) if notice else row('music',music)
    if preview:
        key, custom = preview
        if key in OPTIONS: return [row('p1',names[0]),row('p2',names[1]),row(key,custom or SAMPLES[key])]
        if key == 'music': return [row('p1',names[0]),row('p2',names[1]),row('music',custom or format_music(c, 'Neon Skyline'))]
        # During a real set, never substitute a fabricated score or winner.
        # Preview only the selected name; retain the live third slot.
        if c['enabled'] or score_enabled(c):
            shown = visible_names(c)
            if key in ('p1', 'p2'):
                i = int(key[-1])-1
                shown[i] = custom or label[i]
            live_score = (row('winner', message) if message else
                          row('score', render_score(c, counts)) if score_enabled(c) else extra)
            return [row('p1', shown[0]), row('p2', shown[1]), live_score]
        samples = {'p1': label[0], 'p2': label[1], 'score': render_score(c,counts), 'winner': render_winner(c,(3,1),'P1')}
        if custom: samples[key] = custom
        return [row('p1',samples['p1']), row('p2',samples['p2']), row(key if key in ('score','winner') else 'score', samples[key if key in ('score','winner') else 'score'])]
    shown=visible_names(c)
    if score_enabled(c):
        # Three slots: separate set score has priority; names can occupy the
        # remaining slots when no transient notification needs one.
        score=row('winner' if message else 'score',message or render_score(c,counts))
        return [row('p1',shown[0]),row('p2',shown[1]),score,extra]
    return [row('p1',shown[0]),row('p2',shown[1]),row('winner',message) if message else extra,extra if message else row('music','')]

_quote_tracker = quotes.Tracker()
_quote_text = ''
EMPTY = ('',0,0,20,b'\xff'*4,0)

def quote_rows(c,text):
    if not text: return [EMPTY]*4
    x,y,size,color,outline,align=c['layout']['quote']
    size=max(8,min(40,float(size)))
    text=quotes.clean(text)
    measure=lambda t:width(t,size,c['font'])
    lines=[]; line=''
    for word in text.split():
        # Split long unbroken tokens, respecting native UTF-16 capacity.
        while len(word)>63 or measure(word)>480:
            n=min(63,len(word))
            while n>1 and measure(word[:n])>480: n-=1
            if line: lines.append(line); line=''
            lines.append(word[:n]); word=word[n:]
        trial=(line+' '+word).strip()
        if line and (len(trial)>63 or measure(trial)>480): lines.append(line); line=word
        else: line=trial
    if line: lines.append(line)
    if len(lines)>4:
        lines=lines[:4]; lines[-1]=lines[-1][:60]
        while lines[-1] and measure(lines[-1]+'...')>480: lines[-1]=lines[-1][:-1]
        lines[-1]+='...'
    return [(t,x-measure(t)*{'center':.5,'right':1}.get(align,0),y-i*size*1.25,size,bytes.fromhex(color)+b'\xff',outline) for i,t in enumerate(lines)]+[EMPTY]*(4-len(lines))

def rows(c,counts,winner,now,preview=None,music='',notice=None):
    quote_preview=preview and preview[0]=='quote'
    base=_base_rows(c,counts,winner,now,None if quote_preview else preview,music,notice)
    base=(base+[EMPTY]*4)[:4]
    text=(preview[1] or quotes.SAMPLE) if quote_preview else _quote_text if c['text_visible'] and c['quotes'].get('enabled') else ''
    return base+quote_rows(c,text)

def observe_quote(snaps,active,now):
    global _quote_text
    with lock:
        if not config['quotes'].get('enabled') or not active:
            _quote_tracker.clear(); _quote_text=''; return
        from tvcgui.platform import dolphin
        from tvcgui.features.audio.music_player import _read_director
        ptr,phase=_read_director(dolphin)
        _quote_text=_quote_tracker.tick(config,snaps,active,phase,ptr,now)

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
        if not _text_permitted or get_emulated_write_quarantine_state()['active']:
            raise RuntimeError('HUD animation cancelled: scene permission changed')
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
        if get_emulated_write_quarantine_state()['active']:
            return
        if native.owned() and native.read(0x80000000,6)==b'STKE08':
            native.hide()
            native.unload()
    except Exception as exc: print('Native HUD cleanup:',exc)

atexit.register(shutdown)

def _worker():
    global status, _last
    seen_replay = 0
    installed_font = None
    audit_at = 0.0
    last_draw = None
    last_draw_at = None
    while not _stop.is_set():
        with lock: job, replay, preview, font_key, permitted = _pending, _replay, _preview, _pending_font, _text_permitted
        if job is None: time.sleep(.1); continue
        try:
            if native.read(0x80000000,6)!=b'STKE08': raise RuntimeError('Waiting for TvC')
            if get_emulated_write_quarantine_state()['active']:
                # Never bypass character-select's transport guard. Invalidate
                # cached rows so the next safe tick republishes the full HUD.
                _last=None; installed_font=None; last_draw=None; last_draw_at=None
                status='Paused: character-select write quarantine'
                _stop.wait(.2); continue
            if not native.owned():
                _last=None; installed_font=None; last_draw=None; last_draw_at=None
            if job is False or not permitted:
                if native.owned():
                    if permitted:
                        # An expired song/notification is not a scene exit.
                        if _last and native.u(native.MARK+480): transition(_last,False)
                        native.hide()
                    else:
                        # Keep the existing scene safety policy; no fade writes
                        # while leaving the permitted battle route.
                        native.hide()
                        native.unload()
                        installed_font=None
                _last=None; last_draw=None; last_draw_at=None
                status='Hidden'; _stop.wait(.2); continue
            now=time.monotonic()
            if _last is None or installed_font != font_key or not native.owned():
                native.ensure_installed(font_key); _last=None; installed_font=font_key
                audit_at=now+1.0; last_draw=None; last_draw_at=None
            elif now >= audit_at:
                audit_at=now+1.0
                if not native.font_matches(font_key):
                    # Game may reload the original font during a rematch.
                    # Unknown bytes remain untouched by ensure_installed.
                    native.hide()
                    native.ensure_installed(font_key); _last=None
                    last_draw=None; last_draw_at=None
                elif native.u(native.MARK+24)==255 and native.u(native.MARK+68)==0:
                    native.ensure_installed(font_key); _last=None
            # Don't publish stale rows after the GUI's permission changes.
            with lock:
                still_allowed = _text_permitted and _pending is not False and _pending is not None
            if not still_allowed:
                continue
            if job != _last or replay != seen_replay or not native.u(native.MARK+480):
                started = time.monotonic()
                changed = _last is None
                # Capture-mode quotes must reach full opacity before the game
                # freezes the battle framebuffer. Avoid queued entrance fades.
                capture_quote = (not preview
                                 and any(r[0] for r in job[4:])
                                 and (_last is None or job[4:] != _last[4:]))
                if capture_quote:
                    native.update(job, previous=_last)
                elif (replay != seen_replay or (changed and not preview)) and config['animation']!='none':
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
                elapsed = (time.monotonic()-started)*1000
                _diag['renderer_updates'] += 1
                _diag['renderer_ms'] = elapsed
                _diag['renderer_max_ms'] = max(_diag['renderer_max_ms'], elapsed)
            health=native.health()
            if health is None:
                status='Renderer ownership lost'
            elif health['state']==255:
                status='Waiting for native font initialization retry'
            elif health['phase']!=4:
                status=f"Waiting for HUD initialization (state {health['state']}, phase {health['phase']})"
            else:
                draw=health['returns']
                if last_draw is not None and draw != last_draw:
                    last_draw_at=time.monotonic()
                last_draw=draw
                if health['enabled'] and last_draw_at is not None and time.monotonic()-last_draw_at<1.5:
                    status='Native HUD drawing | '+fonts.PRESETS.get(font_key,'Custom font')
                else:
                    status='HUD installed; waiting for draw callback' 
        except Exception as exc:
            status=str(exc); record_error('renderer', exc); _last=None; _stop.wait(1)
        time.sleep(.15)

_music_key = None
_music_until = 0.0
_music_text = ''

def format_music(c, title):
    title = title.upper() if c['music_upper'] else title
    return message(c,'music',note='♪ ' if c['music_note'] else '',prefix=c['music_prefix']+' ' if c['music_prefix'] else '',song=title)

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
        _music_text = format_music(config, Path(identity[1]).stem)
        _music_until = now + config['music_seconds'] + (0 if config['animation']=='none' else config['duration']/1000)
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
        _notices.post('stage', message(config,'stage',stage=STAGE_NAMES[stage].upper()), now, 15, 5)

def broadcast():
    with lock:
        if config['notifications'].get('broadcast'):
            _notices.post('broadcast',message(config,'broadcast',text=config['broadcast_text']),time.monotonic(),40)

def notice_for(c, now, music):
    enabled={k for k,v in c['notifications'].items() if v}
    if music: return ('music',music)
    chosen=_notices.choose(now,enabled)
    if chosen: return chosen
    if 'branding' in enabled and c['branding_text']: return ('branding',message(c,'branding',text=c['branding_text']))
    return None

def battle_text_allowed(update, observation, win_gate, *, character_select=False, unsafe=False):
    """Non-scoring native text may use a verified combat scene, not a score gate.

    Do not broaden the native resource or Yami safety checks. Uses only the
    already sampled runtime observation, never reads guest memory here.
    """
    if unsafe or character_select or not win_gate:
        return False
    if win_gate.get('unsafe_character_ids') or win_gate.get('reason') == 'yami_safeguard':
        return False
    if update is None or observation is None:
        return False
    from tvcgui.runtime.state_engine import valid
    return bool(observation.status == 'sampled' and valid(observation.director, 0x40)
                and observation.phase == 4 and update.state.scene == 'BATTLE'
                and update.state.phase == 4 and update.state.lifecycle == 'ACTIVE')


def _non_scoring_rows(c, now, music):
    """Only non-scoring text in additional combat modes; no editor mutations."""
    global _pending, _thread
    safe_notifications = {k: v for k, v in c['notifications'].items()
                          if k in ('stage', 'broadcast', 'branding')}
    display = dict(c, enabled=False, casual_score=False, score_display='hidden',
                   quotes=dict(c['quotes'], enabled=False), notifications=safe_notifications)
    preview = _preview if _preview and _preview[0] in ('music', 'stage', 'broadcast', 'branding') else None
    notice = notice_for(display, now, music)
    if preview or (display['text_visible'] and (notice or music or any(visible_names(display)))):
        _pending = rows(display, (0, 0), None, now, preview, music, notice)
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_worker, daemon=True, name='Native tournament HUD'); _thread.start()
    elif _thread:
        _pending = False


def tick(editor, *, active, unsafe=False, battle_text=False):
    started = time.monotonic()
    try:
        _tick(editor, active=active, unsafe=unsafe, battle_text=battle_text)
    except Exception as exc:
        record_error('tournament tick', exc)
        raise
    finally:
        elapsed = (time.monotonic()-started)*1000
        _diag['ticks'] += 1
        _diag['tick_ms'] = elapsed
        _diag['tick_max_ms'] = max(_diag['tick_max_ms'], elapsed)

def _tick(editor, *, active, unsafe=False, battle_text=False):
    global _manual_hud_sync,_score_request,_rotation_display,_pending,_pending_font,_thread,_result,_armed,_saved_holds,_applied,_point,_streak_name,_streak_count,_casual,_reset_requested,_text_permitted
    with lock:
        c=config; _pending_font=c['font']; state=editor.get_hud_editor_runtime_state()
        text_only = bool(battle_text and not active and not unsafe)
        text_allowed = bool((active or text_only) and not unsafe)
        _text_permitted = text_allowed
        _diag['text_gate'] = 'additional verified combat (non-scoring)' if text_only else 'existing HUD gate' if text_allowed else 'blocked'
        now=time.monotonic(); music=music_message(text_allowed,now)
        if not text_allowed:
            _notices.clear(); _point=None
        stage_intro(text_allowed, now)
        # Do not advance tournament state or queue in additional modes. The
        # disabled-set branch below still performs its existing cleanup.
        if text_only and c['enabled']:
            _non_scoring_rows(c, now, music)
            return
        notice=None if text_only else notice_for(c,now,music)
        if not c['enabled']:
            _manual_hud_sync=False
            _score_request=None
            _point=None; _streak_name=None; _streak_count=0; _result=None; _rotation_display=None
            if _armed:
                if _saved_holds is not None:
                    for p, hold in _saved_holds.items(): editor._runtime_hold(p).update(hold)
                editor.set_first_to_target(None); _armed=False; _applied=None
                _casual=False
            if text_only:
                _non_scoring_rows(c, now, music)
                return
            if active and not unsafe:
                if score_enabled(c) and not _casual:
                    editor.set_casual_score(); _casual=True
                if _reset_requested:
                    if _casual: editor.set_casual_score()
                    _reset_requested=False
                state=editor.get_hud_editor_runtime_state()
            counts=tuple(state['first_to_counts'][p] for p in ('P1','P2'))
            if (_preview or (c['text_visible'] and (notice or music or _quote_text or any(visible_names(c)) or score_enabled(c)))) and active and not unsafe:
                _pending=rows(c,counts,None,now,_preview,music,notice)
                if _thread is None or not _thread.is_alive():
                    _thread=threading.Thread(target=_worker,daemon=True,name='Native tournament HUD'); _thread.start()
            elif _thread: _pending=False
            return
        if (unsafe or not active) and not _armed:
            if _thread: _pending=False
            return
        signature=(int(c['target']),bool(c['preserve']))
        if not _armed:
            if not _armed: _saved_holds={p:dict(editor._runtime_hold(p)) for p in ('P1','P2')}
            editor.set_first_to_target(signature[0]); _casual=False; _armed=True; _applied=signature; _result=None
            state=editor.get_hud_editor_runtime_state(); _point=None; _streak_name=None; _streak_count=0; _notices.clear()
        if signature != _applied:
            editor._HUD_EDITOR_RUNTIME_STATE['first_to_target'] = signature[0]
            _applied = signature
        if _reset_requested:
            editor.set_first_to_target(signature[0]); _reset_requested=False; _result=None; _rotation_display=None
            state=editor.get_hud_editor_runtime_state()
        request, _score_request = _score_request, None
        if request and active and not unsafe and not state.get('first_to_winner'):
            expected, names, values, complete = request
            if tuple(c['names']) == names and tuple(state['first_to_counts'][p] for p in ('P1','P2')) == expected:
                target = signature[0]
                if all(0 <= n <= 999 for n in values) and (max(values)<target or (complete and values[0]!=values[1])):
                    editor._HUD_EDITOR_RUNTIME_STATE['first_to_counts'] = dict(zip(('P1','P2'),values))
                    _manual_hud_sync = True
                    editor._evaluate_first_to_result()
                    state=editor.get_hud_editor_runtime_state()
        winner=state.get('first_to_winner')
        # A stale result from a lower FT target must not consume the queue.
        if winner in ('P1','P2') and not _result:
            counts_now=state['first_to_counts']
            if counts_now[winner] < signature[0] or counts_now[winner] <= counts_now['P2' if winner=='P1' else 'P1']:
                state.update(first_to_winner=None, first_to_result='')
                winner=None
        if not winner:
            _rotation_display=None
        if winner in ('P1','P2') and not _result and active and not unsafe:
            name=c['names'][0 if winner=='P1' else 1] or winner
            if name==_streak_name: _streak_count+=1
            else: _streak_name=name; _streak_count=1
            if _streak_count>=3 and c['notifications'].get('streak'):
                _notices.post('streak',message(c,'streak',tuple(state['first_to_counts'][p] for p in ('P1','P2')),player=name,winner=name,loser=c['names'][1 if winner=='P1' else 0] or ('Player 2' if winner=='P1' else 'Player 1'),streak=_streak_count),now,30,8)
            old_names=list(c['names']); old_queue=list(c['queue'])
            rotate(winner)
            if old_names != c['names'] or old_queue != c['queue']:
                _rotation_display=dict(winner=winner, old_names=old_names,
                    counts=dict(state['first_to_counts']), until=now+max(0,min(15,float(c['lobby_celebration']))))
                if c['notifications'].get('lobby'):
                    _notices.post('lobby',message(c,'next',next=' / '.join(n for n in c['names'] if n not in old_names)),now,20)
        if not winner or (active and not unsafe): _result=winner
        counts=tuple(state['first_to_counts'][p] for p in ('P1','P2'))
        point=tuple(n==signature[0]-1 for n in counts) if signature[0]>1 and not winner else (False,False)
        if point!=_point and any(point) and c['notifications'].get('match_point'):
            label=c['names'][0 if point[0] else 1] or ('P1' if point[0] else 'P2')
            _notices.post('match_point',message(c,'double' if all(point) else 'point',counts,player=label),now,35)
        _point=point
        notice=notice_for(c,now,music)
        if not c['preserve'] or _manual_hud_sync:
            for p,n in zip(('P1','P2'),counts):
                editor._runtime_hold(p).update(enabled=True,auto=True,value=n)
        elif _saved_holds:
            for p in ('P1','P2'):
                hold=editor._runtime_hold(p)
                hold.update(enabled=_saved_holds[p]['enabled'],auto=_saved_holds[p]['auto'])
        if unsafe or not active:
            if _thread: _pending=False
            return
        if not c['text_visible'] and not _preview:
            if _thread: _pending=False
            return
        display_c, display_state, _ = presentation(state, now)
        display_counts=tuple(display_state['first_to_counts'][p] for p in ('P1','P2'))
        _pending=rows(display_c,display_counts,display_state.get('first_to_winner'),now,_preview,music,notice)
        if _thread is None or not _thread.is_alive():
            _thread=threading.Thread(target=_worker,daemon=True,name='Native tournament HUD'); _thread.start()
