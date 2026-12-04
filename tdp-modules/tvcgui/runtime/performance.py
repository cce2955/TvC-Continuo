"""Opt-in, bounded performance telemetry. No guest-memory access or writes.
Enable before launch; when off, decorators return original functions unchanged.
Timing metrics are inclusive wall times; CPU percentages are process/thread CPU.
"""
from __future__ import annotations

from collections import deque
from functools import wraps
import atexit
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

from tvcgui.core.paths import user_data_path

ROOT = Path(user_data_path('runtime_diagnostics', 'performance'))
FLAG = ROOT / 'enable.flag'
try:
    ENABLED = os.environ.get('CONTINUO_PERF', '').strip().lower() in ('1','true','on','yes') or (
        'CONTINUO_PERF' not in os.environ and (os.environ.get('CONTINUO_PERF_ACTIVE') == '1' or FLAG.is_file()))
except OSError:
    ENABLED = False
SESSION = ''
if ENABLED:
    SESSION = os.environ.get('CONTINUO_PERF_SESSION','')
    if not re.fullmatch(r'[0-9a-f]{32}', SESSION):
        SESSION = uuid.uuid4().hex
    os.environ['CONTINUO_PERF_SESSION'] = SESSION
    os.environ['CONTINUO_PERF_ACTIVE'] = '1'

# One short lock per recorded operation, only in measurement mode. Disk work
# happens on the reporter thread, never on a memory / audio / render worker.
_lock = threading.Lock()
_report_lock = threading.Lock()
_metrics = {}
_context = {}
_history = deque(maxlen=120)
_dropped = 0
_last_wall = time.monotonic()
_last_cpu = time.process_time()
_thread_cpu = {}
_role = 'worker'
_stop = threading.Event()
_worker = None
_proc = None
_psutil = None
_dolphin_proc = None
_dolphin_pid_fn = None
_last_dolphin_cpu = None
_error = None
_MAX_GROUPS = 256
_MAX_LOG = 2_000_000
# Upper bounds in milliseconds; last bucket is overflow.
_BUCKETS = (.01, .05, .1, .25, .5, 1, 2, 5, 10, 16.67, 33.33, 100)


def _add(key, ns=0, requested=0, transferred=0, failed=False, units=0):
    global _dropped
    row = _metrics.get(key)
    if row is None:
        if len(_metrics) >= _MAX_GROUPS:
            _dropped += 1
            return
        row = _metrics[key] = [0,0,0,0,0,0,0,[0]*(len(_BUCKETS)+1)]
    row[0] += 1
    row[1] += ns
    row[2] = max(row[2], ns)
    row[3] += requested
    row[4] += transferred
    row[5] += int(failed)
    row[6] += units
    ms = ns / 1_000_000
    i = 0
    while i < len(_BUCKETS) and ms > _BUCKETS[i]:
        i += 1
    row[7][i] += 1


def record(label, ns=0, *, requested=0, transferred=0, failed=False, units=0):
    if not ENABLED:
        return
    try:
        key = (threading.current_thread().name, label)
        with _lock:
            _add(key, ns, requested, transferred, failed, units)
    except Exception:
        # Never interfere with an instrumented operation.
        pass


def span(label):
    def decorate(fn):
        if not ENABLED:
            return fn
        @wraps(fn)
        def wrapped(*args, **kwargs):
            started = time.perf_counter_ns()
            failed = True
            try:
                result = fn(*args, **kwargs)
                failed = False
                return result
            finally:
                record(label, time.perf_counter_ns()-started, failed=failed)
        return wrapped
    return decorate


def memory_io(kind):
    """Instrument public guest I/O requests, not internal DME/OS operations."""
    def decorate(fn):
        if not ENABLED:
            return fn
        @wraps(fn)
        def wrapped(*args, **kwargs):
            started = time.perf_counter_ns()
            result = None
            raised = True
            try:
                result = fn(*args, **kwargs)
                raised = False
                return result
            finally:
                elapsed = time.perf_counter_ns()-started
                try:
                    arg = args[1] if len(args)>1 else kwargs.get('size' if kind=='read' else 'data')
                    requested = max(0, int(arg)) if kind=='read' else len(arg)
                    transferred = (len(result) if result is not None else 0) if kind=='read' else (requested if result else 0)
                    record('guest.'+kind, elapsed, requested=requested, transferred=transferred,
                           failed=raised or transferred != requested or requested == 0)
                except Exception:
                    record('guest.'+kind, elapsed, failed=True)
        return wrapped
    return decorate


def gui_frame(sections, **context):
    if not ENABLED:
        return
    try:
        name = threading.current_thread().name
        with _lock:
            for key, ms in sections.items():
                _add((name, 'gui.'+key), max(0,int(ms*1_000_000)))
            _context.update(context)
    except Exception:
        pass


def _format(row):
    n, total, peak, req, size, fail, units, hist = row
    return dict(calls=n, total_ms=round(total/1e6,3), mean_ms=round(total/max(1,n)/1e6,4),
                max_ms=round(peak/1e6,3), requested_bytes=req, transferred_bytes=size,
                failures=fail, units=units, latency_buckets=hist)


def _process_stats(interval):
    global _thread_cpu, _dolphin_proc, _last_dolphin_cpu
    result = {'rss_bytes':None,'thread_count':threading.active_count(),'thread_cpu':[], 'dolphin':None}
    if _proc is None:
        return result
    try:
        result['rss_bytes'] = _proc.memory_info().rss
        rows = _proc.threads()
        result['thread_count'] = len(rows)
        names = {t.native_id:t.name for t in threading.enumerate() if t.native_id is not None}
        current = {t.id:t.user_time+t.system_time for t in rows}
        result['thread_cpu'] = sorted([
            {'tid':tid,'name':names.get(tid,'native'), 'cpu_pct_one_core':round(max(0,val-_thread_cpu[tid])/interval*100,2)}
            for tid,val in current.items() if tid in _thread_cpu
        ], key=lambda x:x['cpu_pct_one_core'],reverse=True)[:32]
        _thread_cpu = current
    except Exception:
        pass
    if _dolphin_pid_fn is not None:
        try:
            pid = _dolphin_pid_fn()
            if not pid:
                _dolphin_proc = _last_dolphin_cpu = None
            else:
                if _dolphin_proc is None or _dolphin_proc.pid != pid or not _dolphin_proc.is_running():
                    _dolphin_proc = _psutil.Process(pid)
                    _last_dolphin_cpu = None
                cpu = _dolphin_proc.cpu_times()
                total = cpu.user+cpu.system
                prior = _last_dolphin_cpu
                _last_dolphin_cpu = total
                result['dolphin'] = {'pid':pid, 'rss_bytes':_dolphin_proc.memory_info().rss,
                    'cpu_pct_one_core':None if prior is None else round(max(0,total-prior)/interval*100,2)}
        except Exception:
            _dolphin_proc = _last_dolphin_cpu = None
    return result


def _log_path():
    return ROOT / f'performance_{SESSION}_{_role}_{os.getpid()}.jsonl'


def collect():
    """Drain the current interval, with no lock held during OS/disk queries."""
    global _metrics, _dropped, _last_wall, _last_cpu, _error
    if not ENABLED:
        return None
    with _report_lock:
        wall, cpu = time.monotonic(), time.process_time()
        interval = max(1e-6, wall-_last_wall)
        cpu_pct = max(0,cpu-_last_cpu)/interval*100
        _last_wall,_last_cpu = wall,cpu
        with _lock:
            metrics,_metrics = _metrics,{}
            dropped,_dropped = _dropped,0
            ctx = dict(_context)
        row = dict(schema=1, session=SESSION, pid=os.getpid(), role=_role, time=time.time(),
                   interval_sec=round(interval,6), cpu_pct_one_core=round(cpu_pct,2),
                   logical_cores=os.cpu_count(), dropped_groups=dropped,
                   latency_bucket_upper_ms=list(_BUCKETS), context=ctx,
                   metrics=[dict(thread=key[0],name=key[1],**_format(value)) for key,value in sorted(metrics.items())])
        row.update(_process_stats(interval))
        with _lock:
            _history.append(row)
        try:
            ROOT.mkdir(parents=True,exist_ok=True)
            path = _log_path()
            if path.exists() and path.stat().st_size >= _MAX_LOG:
                path.replace(path.with_suffix('.previous.jsonl'))
            with path.open('a',encoding='utf-8') as stream:
                stream.write(json.dumps(row,separators=(',',':'))+'\n')
            _error = None
        except Exception as exc:
            _error = type(exc).__name__
        return row


def _loop():
    global _error
    while not _stop.wait(1):
        try:
            collect()
        except Exception as exc:
            _error = type(exc).__name__


def start(role, dolphin_pid=None):
    global _worker, _role, _proc, _psutil, _dolphin_pid_fn, _last_wall, _last_cpu, _error
    if not ENABLED or _worker is not None:
        return
    try:
        _role = role if role in ('main','overlay') else 'worker'
        _dolphin_pid_fn = dolphin_pid
        try:
            import psutil
            _psutil = psutil
            _proc = psutil.Process(os.getpid())
        except Exception:
            pass
        _last_wall, _last_cpu = time.monotonic(), time.process_time()
        _worker = threading.Thread(target=_loop,name='ContinuoPerformanceReporter',daemon=True)
        _worker.start()
        atexit.register(stop)
    except Exception as exc:
        _error = type(exc).__name__


def stop():
    if not ENABLED or _worker is None or _stop.is_set():
        return
    _stop.set()
    if _worker is not threading.current_thread():
        _worker.join(timeout=1.5)
    if not _worker.is_alive() and time.monotonic()-_last_wall > .1:
        try:
            collect()
        except Exception:
            pass


def set_next_launch(enabled):
    if enabled:
        ROOT.mkdir(parents=True,exist_ok=True)
        FLAG.touch()
    else:
        FLAG.unlink(missing_ok=True)


def _tail(path, limit=65536):
    try:
        with path.open('rb') as f:
            f.seek(0,2)
            start=max(0,f.tell()-limit)
            f.seek(start)
            data=f.read()
        lines=data.splitlines()
        if start:
            lines=lines[1:]
        return [json.loads(line) for line in lines if line.startswith(b'{') and line.endswith(b'}')]
    except (OSError,ValueError):
        return []


def reports(*, detailed=False):
    """Only current-session files. No RAM, filenames of songs, or user paths."""
    with _lock:
        own=list(_history)
    histories={str(os.getpid()):own[-120:] if detailed else own[-1:]}
    if SESSION:
        try:
            for path in ROOT.glob(f'performance_{SESSION}_*.jsonl'):
                if path.name.endswith('.previous.jsonl') or path==_log_path():
                    continue
                rows=_tail(path, _MAX_LOG+524288 if detailed else 131072)
                if rows:
                    histories[str(rows[-1]['pid'])]=rows[-120:] if detailed else rows[-1:]
        except OSError:
            pass
    return dict(enabled=ENABLED, session=SESSION, reporter_error=_error, histories=histories,
                next_launch_enabled=FLAG.is_file())
