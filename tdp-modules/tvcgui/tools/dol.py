"""DOL executable loader for Wii/GameCube main.dol."""
import struct

class Section:
    def __init__(self, name, off, addr, size, is_text):
        self.name, self.off, self.addr, self.size, self.is_text = name, off, addr, size, is_text
    def __repr__(self):
        return f"{self.name} {self.addr:08X}-{self.addr+self.size:08X}"

class Dol:
    def __init__(self, path):
        self.data = d = open(path, 'rb').read()
        off = struct.unpack('>18I', d[0:72]); addr = struct.unpack('>18I', d[72:144]); size = struct.unpack('>18I', d[144:216])
        self.bss, self.bss_size, self.entry = struct.unpack('>3I', d[216:228])
        self.sections = []
        for i in range(18):
            if size[i]:
                t = i < 7
                self.sections.append(Section(f"T{i}" if t else f"D{i-7}", off[i], addr[i], size[i], t))
        self.text = [s for s in self.sections if s.is_text]

    def section_at(self, a):
        for s in self.sections:
            if s.addr <= a < s.addr + s.size:
                return s
        return None

    def is_code(self, a):
        s = self.section_at(a)
        return s is not None and s.is_text

    def u32(self, a):
        s = self.section_at(a)
        if s is None:
            return None
        o = s.off + (a - s.addr)
        return struct.unpack('>I', self.data[o:o+4])[0]

    def bytes_at(self, a, n):
        s = self.section_at(a)
        o = s.off + (a - s.addr)
        return self.data[o:o+n]

    def text_words(self):
        for s in self.text:
            for i in range(0, s.size, 4):
                a = s.addr + i
                yield a, struct.unpack('>I', self.data[s.off+i:s.off+i+4])[0]
