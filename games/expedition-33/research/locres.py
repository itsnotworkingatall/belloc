"""Аднаразовы скрыпт ацэнкі (2026-10-20), не падтрымліваецца; рухавік — core/belloc/engines/unreal_locres/.

UE .locres (версія 3): чытанне ў {прастора: {ключ: тэкст}} і падлікі.

    python -X utf8 locres.py <Game.locres>            # сводка па прасторах імёнаў
"""
import struct, sys, io, re, collections

def fstr(b):
    n = struct.unpack('<i', b.read(4))[0]
    if n == 0: return ''
    if n < 0: return b.read(-n * 2)[:-2].decode('utf-16-le')
    return b.read(n)[:-1].decode('utf-8', 'replace')

def read(path):
    b = io.BytesIO(open(path, 'rb').read())
    b.read(16); ver = b.read(1)[0]; assert ver == 3, ver
    soff = struct.unpack('<q', b.read(8))[0]
    b.read(4)  # EntriesCount
    pos = b.tell(); b.seek(soff)
    strings = []
    for _ in range(struct.unpack('<i', b.read(4))[0]):
        strings.append(fstr(b)); b.read(4)
    b.seek(pos)
    out = {}
    for _ in range(struct.unpack('<I', b.read(4))[0]):
        b.read(4); ns = fstr(b); d = out.setdefault(ns, {})
        for _ in range(struct.unpack('<I', b.read(4))[0]):
            b.read(4); k = fstr(b); b.read(4)
            d[k] = strings[struct.unpack('<i', b.read(4))[0]]
    return out

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
TAG = re.compile(r'<[^>]*>|\{[^}]*\}')

def words(t): return len(WORD.findall(TAG.sub(' ', t)))

if __name__ == '__main__':
    d = read(sys.argv[1])
    rows = sorted(((ns, len(kv), sum(words(v) for v in kv.values()), sum(len(v) for v in kv.values()))
                   for ns, kv in d.items()), key=lambda r: -r[2])
    tot = [0, 0, 0]
    for ns, n, w, c in rows:
        tot[0] += n; tot[1] += w; tot[2] += c
    print(f'прастор {len(d)}, радкоў {tot[0]}, слоў {tot[1]}, сімвалаў {tot[2]}')
    for r in rows[:60]: print(f'{r[1]:7} {r[2]:8} {r[3]:9}  {r[0]}')
