"""Shared, read-only runtime observations; consumers use the same serialized engine."""
from __future__ import annotations
from collections import deque
from dataclasses import asdict, replace
from pathlib import Path
import json, threading, time, traceback, sys
from .state_engine import Engine, Reader, Observation, native_result
from .score_shadow import ScoreShadow
from tvcgui.runtime import performance as _perf_monitor  # CONTINUO_V29_PERFORMANCE

_lock=threading.RLock()
_engine=Engine(history_size=2048)
_score_shadow=ScoreShadow()
_score_shadow_error=None
_last=None
_observation=None
_at=-1e9
_score_events=deque(maxlen=512)
_history=deque(maxlen=512)
_unknown=None
_hooks=False
_attached=False
_last_prompt=-1e9

def _path():
    from tvcgui.core.paths import user_data_path
    p=Path(user_data_path('runtime_diagnostics','runtime.jsonl'));p.parent.mkdir(parents=True,exist_ok=True);return p

@_perf_monitor.span('state.log')
def record(kind, **details):
    with _lock:
        row=dict(time=time.time(),kind=kind,**details);_history.append(row)
        try:
            p=_path()
            if p.exists() and p.stat().st_size>2_000_000:
                p.replace(p.with_suffix('.previous.jsonl'))
            with p.open('a',encoding='utf8') as f:f.write(json.dumps(row,default=str,separators=(',',':'))+'\n')
        except Exception:pass

def diagnostics():
    with _lock:return dict(state=asdict(_last.state) if _last else None,observation=asdict(_observation) if _observation else None,events=list(_history),unknown=_unknown,score_shadow=_score_shadow.export(),score_shadow_error=_score_shadow_error)

def _prompt(text):
    global _last_prompt
    if time.monotonic()-_last_prompt<15:return
    _last_prompt=time.monotonic()
    try:
        from tvcgui.core.tk_host import tk_call
        from tkinter import messagebox
        tk_call(lambda root:messagebox.showwarning('Continuo — Runtime error',text,parent=root))
    except Exception:pass

def error(source,exc,prompt=False):
    record('ERROR',source=source,error=type(exc).__name__,stack=[f'{Path(x.filename).name}:{x.lineno} {x.name}' for x in traceback.extract_tb(exc.__traceback__,limit=15)])
    if prompt:_prompt('Continuo encountered an error in '+source+'. A local diagnostic log was saved. Use Report a Bug to export it. The source of an external Dolphin crash may be unknown.')

def install_hooks():
    global _hooks
    if _hooks:return
    _hooks=True
    old=sys.excepthook; old_thread=threading.excepthook
    def fatal(t,e,tb):
        error('main thread',e)
        try:
            if sys.platform=='win32':
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,'Continuo encountered an unexpected error. See data/runtime_diagnostics/runtime.jsonl.','Continuo — Unexpected error',0x10)
        except Exception:pass
        old(t,e,tb)
    def thread(args):
        error('background thread',args.exc_value,True);old_thread(args)
    sys.excepthook=fatal;threading.excepthook=thread

def _step(o):
    global _last,_observation,_unknown,_attached,_score_shadow_error
    previous=_last
    u=_engine.step(o);_observation=o;_last=u
    # Shadow failures must never prevent the existing score consumer from running.
    if _score_shadow_error is None:
        try:
            _score_shadow.step(o,u.events)
        except Exception as exc:
            _score_shadow_error=repr(exc)
    # Unknowns are logged in episodes, with first and last samples, rather than every poll.
    unknown=u.state.scene=='UNKNOWN' or u.state.lifecycle=='UNKNOWN' or u.state.action.endswith('CANDIDATE')
    key=(u.state.scene,u.state.action,o.status)
    if _unknown and (not unknown or _unknown['key']!=key):
        record('UNMAPPED_END',**_unknown,duration=o.t-_unknown['start'],next_state=u.state.scene+'.'+u.state.action);_unknown=None
    if unknown:
        if _unknown is None:
            _unknown=dict(key=key,start=o.t,count=1,first=asdict(o),last=asdict(o),previous=previous.state.scene+'.'+previous.state.action if previous else None)
            record('UNMAPPED_START',**_unknown)
        else:_unknown['count']+=1;_unknown['last']=asdict(o)
    for e in u.events:
        if e.kind!='STATE_CHANGED' or not unknown:record('EVENT',event=asdict(e))
        if e.kind in ('LIFECYCLE_INIT','MATCH_ARMED','RESULT_OBSERVED','RESULT_COUNTER_CORROBORATED','RESULT_UNCORROBORATED_AT_EXIT','RESULT_REWOUND','RESULT_COUNTER_REVERSED_OR_CHANGED','RESULT_CONFLICT'):_score_events.append(e)
    if o.status=='sampled':_attached=True
    elif o.status=='disconnected' and _attached:
        _attached=False;record('DOLPHIN_DISCONNECTED',last_state=asdict(previous.state) if previous else None);_prompt('Dolphin disconnected unexpectedly or was closed. Continuo has preserved a local runtime log. This does not establish the cause of a crash.')
    return u

@_perf_monitor.span('state.sample')
def sample(force=False):
    global _at
    with _lock:
        now=time.monotonic()
        if not force and _last is not None and now-_at<.025:return _last
        _at=now
        try:
            from tvcgui.platform import dolphin as io
            if not io.dme.is_hooked():o=Observation(now,'disconnected')
            else:o=Reader(io).sample(now,bool(io.mem2_latch_info().get('latched')))
        except Exception as exc:
            error('runtime reader',exc);o=Observation(now,'partial_sample')
        return _step(o)

def snapshot():
    with _lock:return _last,_observation

def drain_score_events():
    with _lock:
        events=tuple(_score_events);_score_events.clear();return events

def music_reading(reading,u,o):
    """Preserve existing stage/fighter identity routing; override only verified scene ownership.
    None means hold current context, not 'menu'."""
    if u is None or o is None or o.status!='sampled':return None
    s=u.state
    if s.scene=='UNKNOWN' or s.audio_context=='HOLD':return None
    ev=dict(reading.get('evidence') or {})
    expected_phase = None if not o.director or o.phase==-1 else o.phase
    if ev.get('director_pointer')!=o.director or ev.get('native_phase')!=expected_phase:return None
    if s.scene=='BATTLE':
        scene='battle' if o.phase==4 else 'loading' if o.phase in (-1,0,1,2,3) else 'winner' if o.phase in (9,12,11) else None
    elif s.scene=='STAGE_SELECT':scene='stage_select'
    elif s.scene=='CHARACTER_SELECT':scene='character_select';ev['character_ui_live']=True
    elif s.scene=='FRONTEND':scene='menu';ev['menu_object']=True
    elif s.scene=='RESULTS':scene='winner' # existing winner SSD and post-match policy
    else:scene=None
    if scene is None:return None
    # Stage transition policy remains with existing music controller.
    if s.scene=='STAGE_SELECT' and s.action=='CONFIRM_TRANSITION':return None
    if s.scene=='BATTLE' and o.phase==-1:return None
    ev['runtime_generation']=s.generation
    return dict(reading,scene=scene,evidence=ev)

def ko_policy(u,o,enabled):
    if not enabled or u is None or o is None or o.status!='sampled':return 'off',None
    r=native_result(o)
    if o.director and o.phase in (9,12,11) and r in ('P1','P2') and (o.timer_remaining or 0)>0:
        return 'full',r
    if o.director and o.phase in (0,1,2,3,4):
        return 'safe',None
    return 'off',None
