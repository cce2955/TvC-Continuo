"""Experimental Dolphin Qt menu automation; no emulator settings changes."""
import argparse
import re
import time


def normalized(s):
    return re.sub(r'\s+', ' ', s.split('\t')[0].replace('&', '')).strip().casefold()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['inspect', 'clear'])
    p.add_argument('--pid', type=int, help='Select Dolphin process if multiple instances exist')
    args = p.parse_args()
    from pywinauto import Desktop
    import psutil
    desktop = Desktop(backend='uia')
    windows = []
    for w in desktop.windows():
        try:
            pid = w.element_info.process_id
            name = psutil.Process(pid).name().casefold()
            if name not in ('dolphin.exe', 'dolphinqt.exe'): continue
            if args.pid is not None and pid != args.pid: continue
            bars = w.descendants(control_type='MenuBar')
            if bars: windows.append((w, pid))
        except (psutil.Error, RuntimeError, OSError): continue
    def menu_items(w):
        return [i for b in w.descendants(control_type='MenuBar') for i in b.descendants(control_type='MenuItem')]
    candidates = []
    for w, pid in windows:
        items = menu_items(w)
        print(f'Candidate PID={pid} HWND={w.handle:#x}: {w.window_text()} menus={[i.window_text() for i in items]}')
        if any(normalized(i.window_text()) == 'jit' and i.is_visible() and i.is_enabled() for i in items):
            candidates.append((w,pid))
    if len(candidates) != 1:
        raise SystemExit(f'Expected one window with enabled JIT menu; found {len(candidates)}. Ensure debugging UI is visible.')
    w,pid = candidates[0]
    print(f'Dolphin PID={pid}: {w.window_text()}')
    def top_items():
        return menu_items(w)
    def unique(items, names):
        matches = [i for i in items if normalized(i.window_text()) in names and i.is_visible() and i.is_enabled()]
        if len(matches)!=1: raise RuntimeError(f'Expected one enabled item {names}, found {len(matches)}')
        return matches[0]
    def open_menu(item):
        try: item.iface_expand_collapse.Expand()
        except Exception: item.click_input()
        time.sleep(.3)
    def popup_items():
        items = []
        seen = set()
        for root in [x for x in desktop.windows() if x.element_info.process_id==pid]:
            for i in root.descendants(control_type='MenuItem'):
                if i.is_visible():
                    key = tuple(i.element_info.runtime_id or [])
                    if key and key in seen: continue
                    if key: seen.add(key)
                    items.append(i)
        return items
    print('Menu items:', [i.window_text() for i in top_items()])
    jit = unique(top_items(), {'jit'})
    open_menu(jit)
    items = popup_items()
    print('Visible menu items:', [i.window_text() for i in items])
    if args.action=='inspect':
        print('Inspection only; no cache command invoked.')
        return
    clear = unique(items, {'clear cache', 'clear jit cache'})
    try:
        clear.iface_invoke.Invoke()
        print('Clear Cache invoked through UI Automation.')
    except Exception as exc:
        raise SystemExit(f'Invoke unavailable or failed: {exc}. No blind keyboard fallback attempted.')
    print('Verify actual execution with native_direct_live.py watch. Invocation alone is not proof.')

if __name__=='__main__': main()
