"""Bounded, synchronized stun snapshot transport. No guest-memory access."""
from __future__ import annotations
import ctypes
import hashlib
import mmap
import os
import struct
import time
from contextlib import contextmanager

CAPACITY = 4 * 1024 * 1024
HEADER = struct.Struct('<8sQI')
MAGIC = b'TVCSTN21'
MAX_AGE_NS = 2_000_000_000

class Snapshot:
    """Protocol operations; caller holds the interprocess mutex."""
    def __init__(self, buffer):
        self.buffer = buffer
    def clear(self):
        self.buffer[:HEADER.size] = bytes(HEADER.size)
    def write(self, payload: bytes, stamp: int):
        if not payload or len(payload) > len(self.buffer) - HEADER.size:
            raise ValueError('Stun IPC payload exceeds mapping capacity')
        self.clear() # a process dying mid-copy cannot expose a partial message
        self.buffer[HEADER.size:HEADER.size+len(payload)] = payload
        self.buffer[8:HEADER.size] = HEADER.pack(MAGIC, stamp, len(payload))[8:]
        self.buffer[:8] = MAGIC # commit marker written last
    def read(self, previous: int, now: int):
        magic, stamp, length = HEADER.unpack(self.buffer[:HEADER.size])
        if (magic != MAGIC or not 0 < length <= len(self.buffer)-HEADER.size
                or not 0 <= now-stamp <= MAX_AGE_NS):
            return None
        return stamp, None if previous == stamp else bytes(self.buffer[HEADER.size:HEADER.size+length])

class Channel:
    def __init__(self, path):
        from ctypes import wintypes
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        k = self.kernel
        k.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        k.CreateMutexW.restype = wintypes.HANDLE
        k.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        k.WaitForSingleObject.restype = wintypes.DWORD
        k.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        k.ReleaseMutex.restype = wintypes.BOOL
        k.CloseHandle.argtypes = (wintypes.HANDLE,)
        k.CloseHandle.restype = wintypes.BOOL
        name = 'Local\\ContinuoStun21-' + hashlib.sha256(os.path.normcase(os.path.abspath(path)).encode()).hexdigest()[:24]
        self.handle = k.CreateMutexW(None, False, name+'-lock')
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.mapping = mmap.mmap(-1, CAPACITY, tagname=name, access=mmap.ACCESS_WRITE)
            self.snapshot = Snapshot(self.mapping)
        except BaseException:
            k.CloseHandle(self.handle)
            self.handle = None
            raise
    @contextmanager
    def locked(self, timeout):
        result = self.kernel.WaitForSingleObject(self.handle, timeout)
        if result == 258:
            raise BlockingIOError('Stun IPC busy')
        if result not in (0, 0x80):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            yield
        finally:
            self.kernel.ReleaseMutex(self.handle)
    def publish(self, payload):
        # Copy under mutex; JSON encoding is performed by caller before locking.
        with self.locked(2):
            self.snapshot.write(payload, time.monotonic_ns())
    def read(self, previous):
        with self.locked(0):
            return self.snapshot.read(previous, time.monotonic_ns())
    def clear(self):
        with self.locked(10):
            self.snapshot.clear()
    def close(self):
        if self.handle:
            try:
                self.mapping.close()
            finally:
                self.kernel.CloseHandle(self.handle)
                self.handle = None

def open_channel(path):
    if os.name != 'nt' or os.environ.get('CONTINUO_STUN_FILE_IPC') == '1':
        return None
    try:
        return Channel(path)
    except (OSError, ValueError, AttributeError):
        return None
