"""Аднаразовы скрыпт ацэнкі (2026-10-20), не падтрымліваецца; рухавік — core/belloc/engines/unreal_locres/.

Чытанне UE .pak v11 (без шыфравання): спіс файлаў і выманне.

    python -X utf8 pak.py <файл.pak> list [фільтр]
    python -X utf8 pak.py <файл.pak> get <фільтр> <папка>

Сціск Oodle — праз pyooz (`pip install pyooz`, адкрыты порт ooz) або
oo2core_9_win64.dll (шлях у OODLE_DLL).
"""
import struct, sys, os, io, ctypes

def fstr(b):
    n = struct.unpack('<i', b.read(4))[0]
    if n == 0: return ''
    if n < 0: return b.read(-n * 2)[:-2].decode('utf-16-le')
    return b.read(n)[:-1].decode('utf-8', 'replace')

class Pak:
    def __init__(self, path):
        self.f = f = open(path, 'rb')
        f.seek(0, 2); n = f.tell()
        f.seek(n - 300); t = f.read()
        i = t.rfind(struct.pack('<I', 0x5A6F12E1))
        ft = io.BytesIO(t[i:])
        magic, ver, ioff, isz = struct.unpack('<IIqq', ft.read(24))
        assert ver == 11, ver
        ft.read(20)
        self.methods = [''] + [ft.read(32).rstrip(b'\0').decode() for _ in range(5)]
        assert t[i - 1] == 0, 'encrypted index'
        f.seek(ioff); b = io.BytesIO(f.read(isz))
        self.mount = fstr(b)
        nent, seed = struct.unpack('<iQ', b.read(12))
        if struct.unpack('<i', b.read(4))[0]: b.read(8 + 8 + 20)
        assert struct.unpack('<i', b.read(4))[0]
        doff, dsz = struct.unpack('<qq', b.read(16)); b.read(20)
        n = struct.unpack('<i', b.read(4))[0]
        self.enc = b.read(n)
        f.seek(doff); d = io.BytesIO(f.read(dsz))
        self.files = {}
        for _ in range(struct.unpack('<i', d.read(4))[0]):
            dn = fstr(d)
            for _ in range(struct.unpack('<i', d.read(4))[0]):
                fn = fstr(d); off = struct.unpack('<i', d.read(4))[0]
                self.files[(self.mount + dn + fn).replace('../../../', '')] = off

    def entry(self, off):
        e = io.BytesIO(self.enc[off:])
        v = struct.unpack('<I', e.read(4))[0]
        bs = (v & 0x3f) << 11
        if (v & 0x3f) == 0x3f: bs = struct.unpack('<I', e.read(4))[0]
        rd = lambda safe: struct.unpack('<I' if safe else '<q', e.read(4 if safe else 8))[0]
        o = rd(v >> 31 & 1); usz = rd(v >> 30 & 1)
        m = v >> 23 & 0x3f
        sz = rd(v >> 29 & 1) if m else usz
        return dict(offset=o, size=sz, usize=usz, method=self.methods[m], blocks=v >> 6 & 0xffff,
                    encrypted=bool(v >> 22 & 1), bs=bs)

    def read(self, name):
        en = self.entry(self.files[name]); f = self.f
        f.seek(en['offset']); h = io.BytesIO(f.read(53 + 16 * en['blocks'] + 8))
        o, sz, usz, m = struct.unpack('<qqqI', h.read(28)); h.read(20)
        if not m:
            hdr = 53; f.seek(en['offset'] + hdr); return f.read(usz)
        nb = struct.unpack('<i', h.read(4))[0]
        blocks = [struct.unpack('<qq', h.read(16)) for _ in range(nb)]
        out = bytearray()
        for k, (s, t) in enumerate(blocks):
            f.seek(en['offset'] + s); raw = f.read(t - s)
            want = min(en['bs'], usz - len(out))
            out += oodle(raw, want)
        return bytes(out)

_oo = None
def oodle(raw, n):
    global _oo
    if _oo is None and not os.environ.get('OODLE_DLL'):
        try:
            import ooz; _oo = ooz
        except ImportError: pass
    if _oo is not None and hasattr(_oo, 'decompress'):
        r = _oo.decompress(raw, n); assert len(r) == n; return r
    if _oo is None:
        _oo = ctypes.CDLL(os.environ.get('OODLE_DLL', 'oo2core_9_win64.dll'))
        _oo.OodleLZ_Decompress.restype = ctypes.c_int64
    out = ctypes.create_string_buffer(n)
    r = _oo.OodleLZ_Decompress(raw, ctypes.c_int64(len(raw)), out, ctypes.c_int64(n),
                               1, 0, 0, None, 0, None, None, None, 0, 3)
    assert r == n, (r, n)
    return out.raw

if __name__ == '__main__':
    p = Pak(sys.argv[1]); cmd = sys.argv[2]; flt = sys.argv[3] if len(sys.argv) > 3 else ''
    if cmd == 'list':
        for k, off in p.files.items():
            if flt in k:
                e = p.entry(off); print(f"{e['usize']:>10} {e['size']:>10} {e['method']:6} {k}")
    else:
        dst = sys.argv[4]
        for k in p.files:
            if flt in k:
                path = os.path.join(dst, k); os.makedirs(os.path.dirname(path), exist_ok=True)
                open(path, 'wb').write(p.read(k)); print(k)
