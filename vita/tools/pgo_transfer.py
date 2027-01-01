#!/usr/bin/env python3
"""A recording of the PC program (gcc 15.2, -fprofile-generate) written over for the Vita's compiler (the same version): the
functions are told apart by numbers made of their names and places, which differ (size_t is long there and int here); what
they look like inside is the same for some 95 %, and only those are taken.

usage: pgo_transfer.py <gcov-dump> <x86 objects> <arm objects> <out dir> [<x86 build>=<arm build>=<folder it will be built in>]...
"""
import collections, concurrent.futures as cf, os, re, struct, subprocess, sys
dump, xdir, adir, out = sys.argv[1:5]; pairs = [p.split("=") for p in sys.argv[5:]]
INT = [(re.compile(r"\bunsigned (?:long long|long|int|short|char)\b|\bunsigned\b"), "U"), (re.compile(r"\b(?:long long|long|int)\b"), "I"),
       (re.compile(r"(?<=\d)[uU]?[lL]{1,2}\b|(?<=\d)[uU]\b"), ""), (re.compile(r"\(U\)|\(I\)"), "")]
def plain(names):
    res = subprocess.run(["c++filt"], input="\n".join(names), capture_output=True, text=True).stdout.split("\n")
    o = []
    for n in res:
        for r, by in INT: n = r.sub(by, n)
        o.append(n)
    return o
FN = re.compile(r"FUNCTION ident=(\d+), lineno_checksum=0x(\w+), cfg_checksum=0x(\w+), `(.*?)' (.*?):(\d+):\d+-")
def notes(path):
    t = subprocess.run([dump, "-l", path], capture_output=True, text=True, errors="replace").stdout
    L = [(int(m[1]) & 0xffffffff, int(m[2], 16), int(m[3], 16), m[4], int(m[6])) for m in FN.finditer(t)]
    return [(n, *f) for n, f in zip(plain([f[3] for f in L]), L)]
def units():
    for xb, ab, _ in pairs:
        for d, _, fs in os.walk(os.path.join(xdir, xb)):
            for f in fs:
                if not f.endswith(".gcno"): continue
                rel = os.path.relpath(os.path.join(d, f), os.path.join(xdir, xb))
                a = os.path.join(adir, ab, rel)
                if os.path.exists(a): yield os.path.join(d, f), a, ab, rel
built = {ab: os.path.realpath(b) for _, ab, b in pairs}
U = list(units())
with cf.ThreadPoolExecutor(14) as pool:
    X = list(pool.map(lambda u: notes(u[0]), U)); A = list(pool.map(lambda u: notes(u[1]), U))
ids, match = {}, []
have = same = 0
for x, a in zip(X, A):
    by = collections.defaultdict(list)
    for f in a: by[f[0]].append(f)
    m = {}
    for f in x:
        c = by.get(f[0])
        if not c: continue
        have += 1
        k = next((i for i, g in enumerate(c) if g[3] == f[3]), None)
        g = c.pop(k) if k is not None else c[0]
        ids.setdefault(f[1], g[1])
        if k is not None: same += 1; m[f[1]] = g
    match.append(m)
print(len(U), "files,", sum(map(len, X)), "functions there,", sum(map(len, A)), "here,", have, "by name,", same, "of the same shape")
TOP = {0x01a10000 + (i << 17) for i in (3, 4)}; INDIR = 0x01a10000 + (4 << 17)
written = taken = ran = 0
for (xn, an, ab, rel), m in zip(U, match):
    g = xn[:-5] + ".gcda"
    if not os.path.exists(g): continue
    d = open(g, "rb").read(); w = bytearray(d[:16]); i = 16; on = False
    # the Vita's own stamp (gcno: magic, version, stamp)
    w[8:12] = open(an, "rb").read()[8:12]
    while i + 8 <= len(d):
        tag, ln = struct.unpack_from("<Ii", d, i); body = d[i + 8:i + 8 + max(ln, 0)]; i += 8 + max(ln, 0)
        if tag == 0: break
        if tag == 0x01000000:
            on = False
            if ln != 12: continue
            ident, _, cfg = struct.unpack("<III", body); f = m.get(ident)
            if f is None or f[3] != cfg: continue
            on = True; taken += 1; w += struct.pack("<IiIII", tag, 12, f[1], f[2], f[3])
        elif tag & 0xff000000 == 0x01000000 and tag > 0x01a00000:
            if not on: continue
            if tag == INDIR and ln > 0:
                q = list(struct.unpack(f"<{ln // 8}q", body)); k = 0
                while k + 1 < len(q):
                    n = q[k + 1]
                    for j in range(n): q[k + 2 + 2 * j] = ids.get(q[k + 2 + 2 * j] & 0xffffffff, q[k + 2 + 2 * j])
                    k += 2 + 2 * n
                body = struct.pack(f"<{len(q)}q", *q)
            w += struct.pack("<Ii", tag, ln) + body
        else: w += struct.pack("<Ii", tag, ln) + body
    w += b"\0\0\0\0"
    to = os.path.join(out, (os.path.join(built[ab], rel[:-5]) + ".gcda").replace("/", "#")); os.makedirs(out, exist_ok=True); open(to, "wb").write(w); written += 1
print(written, "recordings written,", taken, "functions in them")
