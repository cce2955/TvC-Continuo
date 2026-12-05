"""Host-owned PTX controller. One instance per Dolphin attachment; no threads or hook calls."""
import time
from .memory import Reject, ROOT, DIRECTOR, MODE, SLOTS, valid, word
from .ammo import Jobs, LiveAmmo, live_sample, actor
from .selector import NativeSelector, scan, CHOICES, NATURAL, ORIG

class PtxController:
    def __init__(self, read, write, emit=lambda *a, **kw: None):
        self.read, self.emit = read, emit
        self.ammo = LiveAmmo(read, write, emit)
        self.selector = NativeSelector(read, write, emit)
        self.jobs = Jobs()
        self.slot = None
        self.snapshot = None
        self.fresh = False
        self.read_status = ''
        self.bound = None
        self.pending = None
        self.scanner = None
        self.hits = []
        self.status = 'Waiting for PTX'
        self.bank_status = {}
        self.choices = dict.fromkeys(('A','B'), NATURAL)
        self.closed = False

    def select_fighter(self, slot):
        if slot != self.slot:
            self.jobs.clear(); self.bank_status.clear(); self.slot = slot

    def request_ammo(self, bank, value=255, unlimited=False):
        if self.closed or self.ammo.locked: raise Reject('Ammo controller locked or closed')
        s = live_sample(self.read); a = actor(s, self.slot)
        self.jobs.arm(s, a, bank, value, unlimited)
        self.bank_status[bank] = 'Auto-refill armed' if unlimited else 'Ammo change queued'

    def stop_bank(self, bank):
        self.jobs.stop(bank); self.bank_status[bank] = 'Off'

    def request_reload(self, choices):
        if self.closed or self.selector.locked: raise Reject('Reload controller locked or closed')
        if set(choices) != {'A','B'} or any(v not in CHOICES for v in choices.values()): raise Reject('Invalid weapon choices')
        s = live_sample(self.read); actor(s, self.slot)
        bound = (s['director'], s['mode'])
        if self.bound is not None and self.bound != bound:
            self._scene_lost()
            if self.selector.locked: raise Reject(self.status)
        self.bound = bound
        self.pending = dict(choices)
        if self.selector.base is None and self.scanner is None:
            if choices == dict.fromkeys(('A','B'), NATURAL): self.pending = None; return
            self.scanner = scan(self.read); self.hits = []; self.status = 'Finding native reload script'
        else: self.status = 'Queued native reload choice'

    def _scene_lost(self):
        self.pending = self.scanner = None
        self.jobs.clear(); self.bank_status.clear(); self.snapshot = None
        if self.selector.words != ORIG or self.selector.locked:
            self.selector.locked = True
            self.status = 'Scene lost with patch active: fresh game boot required'
        else: self.status = 'Waiting for active battle'
        self.selector.base = None; self.bound = None
        if not self.selector.locked:
            self.choices = dict.fromkeys(('A','B'), NATURAL)
        self.fresh = False

    def _precheck(self):
        if not self.bound: raise Reject('No active script binding')
        r = self.read; d = int(self.bound[0], 16)
        if r(0x80000000,6)!=b'STKE08' or word(r,DIRECTOR)!=d or word(r,MODE)!=self.bound[1] or word(r,d+12)!=4: raise Reject('Battle changed; selector patch refused')
        for i in range(len(SLOTS)):
            p = word(r,ROOT+i*8)
            if valid(p,0x4664) and word(r,p+0x14)==22 and (word(r,p+0x1e8)!=1 or word(r,p+0x20c)!=0): raise Reject('Waiting for all PTX fighters to stand idle')

    def _scan_step(self):
        if self.scanner is None: return
        until = time.monotonic()+.008
        try:
            for _ in range(32):
                k,v = next(self.scanner)
                if k=='found': self.hits.append(v)
                else: self.status = f'Finding native reload script: {v:.0%}'
                if time.monotonic()>=until: break
        except StopIteration:
            self.scanner = None
            if len(self.hits)==1:
                self.selector.adopt(self.hits[0]); self.status='Native script located'
            else:
                self.pending=None; self.status=f'{len(self.hits)} matches; selector disabled'

    def tick(self):
        """Call on the existing host-owned serialized memory loop (~20 ms)."""
        if self.closed: return self.view()
        self.fresh = False
        self.read_status = ''
        try: s = live_sample(self.read)
        except Exception as e:
            reason = str(e)
            # An actor can change actions while sampling or a memory read can
            # briefly fail. Do not treat that as a confirmed scene transition.
            # Keep the last view read-only and retry next tick, with no writes.
            previous = self.bound or ((self.snapshot['director'],self.snapshot['mode']) if self.snapshot else None)
            definitely_lost = reason in ('STKE08 required','active battle phase required','no supported fighter present')
            if previous and not definitely_lost:
                try:
                    d = word(self.read,DIRECTOR)
                    game_id = self.read(0x80000000,6)
                    if game_id is None or len(game_id)!=6:raise Reject('Short game ID read')
                    definitely_lost = (game_id!=b'STKE08' or (f'0x{d:08X}',word(self.read,MODE))!=previous or not valid(d,0x40) or word(self.read,d+12)!=4)
                except Exception:
                    pass  # unknown, never authorize writes
            if definitely_lost:
                self._scene_lost()
                self.slot = None
                if not self.selector.locked and reason == 'no supported fighter present':
                    self.status = 'No supported fighter in this battle'
            else:
                self.read_status = 'Refreshing fighter data — writes temporarily paused'
            return self.view()
        if self.bound and self.bound != (s['director'],s['mode']): self._scene_lost()
        self.snapshot=s
        self.fresh=True
        slots=[a['slot'] for a in s['actors'] if 'ptx' in a]
        if self.slot not in slots: self.select_fighter(slots[0] if slots else None)
        if self.slot is None: return self.view()
        a=actor(s,self.slot)
        try:
            self._scan_step()
            if self.pending and self.selector.base is not None and self.scanner is None:
                try: self._precheck()
                except Reject as e: self.status=str(e)
                else:
                    try:
                        self.selector.apply(self.pending,self._precheck)
                        self.choices=dict(self.pending); self.status='Native choices applied; reload normally'
                    except Exception as e: self.status='Selector failed: '+str(e)
                    finally: self.pending=None
        except Exception as e:
            self.pending=self.scanner=None; self.status='Selector failed: '+str(e)
        try:
            states,_=self.jobs.tick(s,a,self.ammo); self.bank_status.update(states)
        except Exception as e:
            self.jobs.clear(); self.bank_status.clear(); self.status='Refill stopped: '+str(e)
        return self.view()

    def view(self):
        actors = [a for a in (self.snapshot or {}).get('actors',[]) if 'ptx' in a]
        a=next((a for a in actors if a['slot']==self.slot),None)
        return dict(fresh=self.fresh, read_status=self.read_status, slots=[x['slot'] for x in actors], slot=self.slot, ptx=dict(a['ptx']) if a else None,
                    bank_status=dict(self.bank_status), refills=dict(self.jobs.counts), choices=dict(self.choices),
                    pending=dict(self.pending) if self.pending else None, status=self.status, scanning=self.scanner is not None,
                    ammo_locked=self.ammo.locked, selector_locked=self.selector.locked, patched=self.selector.words!=ORIG)

    def stop_all(self):
        self.jobs.clear(); self.bank_status.clear(); self.scanner=None; self.pending=None
        if self.selector.words!=ORIG:
            if self.selector.locked: self.status='Fresh game boot required'; return
            self.pending=dict.fromkeys(('A','B'),NATURAL); self.status='Restore queued; stand idle'
        else: self.status='All writes stopped'

    def close(self):
        """Call before host detaches. Return False if restore failed; host must warn/reboot."""
        self.jobs.clear(); self.pending=self.scanner=None; self.closed=True
        if self.selector.words!=ORIG or self.selector.locked:
            try:
                self.selector.apply(dict.fromkeys(('A','B'),NATURAL),self._precheck)
            except Exception as e:
                self.status='Could not restore native script: '+str(e); return False
        return not self.ammo.locked
