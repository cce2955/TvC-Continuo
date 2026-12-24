"""Background loudness measurement; original files are never modified."""
import json, math, os, threading
from pathlib import Path

class LoudnessCache:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.pending = False
        try:
            self.data = json.loads(self.path.read_text())
            if not isinstance(self.data, dict): self.data = {}
        except Exception: self.data = {}
        self.failed = set()

    def key(self, song):
        try:
            p = Path(song); s = p.stat()
            return f'{p.resolve()}|{s.st_size}|{s.st_mtime_ns}'
        except OSError: return None

    def request(self, song, mixer):
        key = self.key(song)
        if not key: return
        with self.lock:
            if self.pending or key in self.data or key in self.failed: return
            self.pending = True
        threading.Thread(target=self._measure, args=(str(song), key, mixer), daemon=True).start()

    def _measure(self, song, key, mixer):
        try:
            import numpy as np
            import pygame
            sound = mixer.Sound(song)
            samples = pygame.sndarray.samples(sound)
            rate, fmt, _ = mixer.get_init()
            if fmt != -16: raise ValueError('Expected signed 16-bit mixer')
            block = max(1, int(rate * .4)); powers = []; peak = 0.
            for i in range(0, len(samples), block):
                x = samples[i:i+block].astype(np.float32) / 32768.
                if not x.size: continue
                peak = max(peak, float(np.max(np.abs(x))))
                p = float(np.mean(x*x))
                if p > 1e-7: powers.append(p)
            if not powers or not peak: raise ValueError('Silent track')
            mean = sum(powers)/len(powers)
            gated = [p for p in powers if p >= mean*.1]
            rms = 10*math.log10(sum(gated)/len(gated))
            with self.lock:
                self.data[key] = [rms, peak]
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix('.tmp')
                tmp.write_text(json.dumps(self.data)); os.replace(tmp, self.path)
        except Exception:
            with self.lock: self.failed.add(key)
        finally:
            with self.lock: self.pending = False

    def gain(self, song, target=-18):
        key = self.key(song)
        with self.lock: value = self.data.get(key)
        if not value: return 1.
        try:
            rms, peak = value
            return min(10**(6/20), 10**((target-rms)/20), .891/max(peak, 1e-9))
        except Exception: return 1.

    def library_status(self, root):
        songs = [p for p in Path(root).rglob('*') if p.suffix.lower() in {'.mp3', '.ogg', '.wav'} and p.is_file()]
        keys = [self.key(p) for p in songs]
        with self.lock:
            done = sum(k in self.data for k in keys)
        return songs, done

    def analyze_library(self, root, mixer, progress, cancel=None):
        songs, _ = self.library_status(root)
        if not mixer.get_init():
            mixer.init(frequency=44100, size=-16, channels=2, buffer=1024)
        for i, song in enumerate(songs):
            if cancel is not None and cancel.is_set(): break
            key = self.key(song)
            with self.lock:
                cached = key in self.data
            if key and not cached:
                self._measure(str(song), key, mixer)
            progress(i+1, len(songs))
        return self.library_status(root)[1], len(songs)
