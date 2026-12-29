#!/usr/bin/env python3
"""profile_report.py <profile.bin> <elf> [label regex] [only under this function] [who calls ...]: self and inclusive time by function."""
import re, bisect, collections, os, struct, subprocess, sys
d = open(sys.argv[1], "rb").read(); elf = sys.argv[2]; want = sys.argv[3] if len(sys.argv) > 3 else ""; under = sys.argv[4] if len(sys.argv) > 4 else ""
T = os.path.expanduser("~/vitasdk/bin/arm-vita-eabi-")
syms = sorted({(int(a, 16) & ~1, n) for a, t, n in (l.split(" ", 2) for l in subprocess.run([T + "nm", "-C", elf], capture_output=True, text=True).stdout.splitlines() if l[0] != " ") if t in "tTwWV"})
addr = [a for a, _ in syms]; here = next(a for a, n in syms if n == "tl::core::start_profiler()")
import io
from elftools.elf.elffile import ELFFile
f = ELFFile(open(elf, "rb")); text = [(s["sh_addr"], s.data()) for s in f.iter_sections() if s["sh_flags"] & 4 and s["sh_type"] == "SHT_PROGBITS"]
lo, hi = min(a for a, _ in text), max(a + len(b) for a, b in text)
def code(a, n):
    for b, data in text:
        if b <= a < b + len(data): return data[a - b:a - b + n]
    return b""
memo = {}
def called(ret):  # is the word before this address a call?
    if ret in memo: return memo[ret]
    a = ret & ~1; ok = False
    if ret & 1:
        b = code(a - 4, 4)
        if len(b) == 4:
            h, l = struct.unpack("<HH", b); ok = (h & 0xF800) == 0xF000 and (l & 0xC000) == 0xC000 or (l & 0xFF87) == 0x4780
    else:
        b = code(a - 4, 4)
        if len(b) == 4: w, = struct.unpack("<I", b); ok = (w & 0x0F000000) == 0x0B000000 or (w & 0xFE000000) == 0xFA000000 or (w & 0x0FFFFFF0) == 0x012FFF30
    memo[ret] = ok; return ok
def name(a):
    i = bisect.bisect_right(addr, a & ~1) - 1
    return syms[i][1] if lo <= a < hi and i >= 0 else "(system) "
i = 0; base = 0; label = ""; selft = collections.Counter(); incl = collections.Counter(); callers = collections.defaultdict(collections.Counter); total = 0; edge = collections.defaultdict(collections.Counter); labels = collections.Counter()
while i + 4 <= len(d):
    k, n = struct.unpack_from("<HH", d, i); i += 4
    if k == 2: label = d[i:i + n].decode("latin1"); i += n; continue
    w = struct.unpack_from(f"<{n}I", d, i) if i + 4 * n <= len(d) else (); i += 4 * n
    if k == 3: base = w[0] - here; print("base", hex(base), "context", " ".join("%x" % x for x in w[1:20])); continue
    if not w: break
    if k == 4:  # an instrumented build's notes: whole and exact
        labels[label] += 1
        if not re.search(want, label): continue
        total += 1; chain = [name(x - base) for x in w]; me = chain[0]
        if under and not any(c.startswith(under) for c in chain): total -= 1; continue
        selft[me] += 1
        for c in set(chain): incl[c] += 1
        for q, c in enumerate(chain[:-1]):
            if c not in chain[q + 1:]: edge[c][" < ".join(x[:70] for x in chain[q + 1:q + 3])] += 1
        callers[me][" < ".join(chain[1:4])] += 1
        continue
    labels[label] += 1
    if not re.search(want, label): continue
    w = [x - base for x in w]; total += 1; me = name(w[0]); chain = [me]
    for j, x in enumerate(w[1:]):
        if not lo <= x < hi or not called(x): continue
        c = name(x)
        if c != chain[-1]: chain.append(c)
    if me == "(system) " and len(chain) > 1: me = "(system) from " + chain[1]
    selft[me] += 1
    for c in set(chain): incl[c] += 1
    if len(chain) > 1: callers[me][" < ".join(chain[1:4])] += 1
print(total, "samples;", dict(labels.most_common(12)))
print("--- self"); [print("%5.1f%%  %s" % (100 * c / total, n[:150])) for n, c in selft.most_common(70)]
print("--- inclusive"); [print("%5.1f%%  %s" % (100 * c / total, n[:150])) for n, c in incl.most_common(110)]
print("--- callers of the top")
for n, c in selft.most_common(22):
    print(n[:90]); [print("     %5.1f%% %s" % (100 * k / total, w[:230])) for w, k in callers[n].most_common(4)]
print("=== edges")
for k in sys.argv[5:]:
    for n in edge:
        if n.startswith(k):
            print(n[:100], "%.1f%%" % (100 * incl[n] / total)); [print("     %5.2f%% %s" % (100 * v / total, e)) for e, v in edge[n].most_common(7)]
