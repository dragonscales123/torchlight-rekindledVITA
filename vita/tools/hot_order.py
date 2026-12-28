#!/usr/bin/env python3
"""hot_order.py <instrumented profile.bin> <its elf> <elf of the plain build> <out>: a section ordering file for ld that
puts what runs every frame side by side. The program is 8 MB of code spread over 4 KB pages, and the processor
remembers 128 of them. What the recording could not name (code from headers, libraries) comes in as callees."""
import bisect, collections, os, re, struct, subprocess, sys
prof, elf, plain, out = sys.argv[1:5]; T = os.path.expanduser("~/vitasdk/bin/arm-vita-eabi-")
def nm(e, *a): return [l.split() for l in subprocess.run([T + "nm", *a, e], capture_output=True, text=True).stdout.splitlines()]
syms = sorted((int(p[0], 16) & ~1, p[2]) for p in nm(elf) if len(p) == 3 and p[1] in "tTwWV"); addr = [a for a, _ in syms]
here = next(a for a, n in syms if n == "_ZN2tl4core14start_profilerEv")
d = open(prof, "rb").read(); i = 0; base = 0; label = ""; w8 = collections.Counter(); per = collections.Counter()
while i + 4 <= len(d):
    k, n = struct.unpack_from("<HH", d, i); i += 4
    if k == 2: label = d[i:i + n].decode("latin1"); i += n; continue
    w = struct.unpack_from(f"<{n}I", d, i) if i + 4 * n <= len(d) else (); i += 4 * n
    if k == 3: base = w[0] - here; continue
    if k != 4 or not w or not label: continue
    names = [syms[max(0, bisect.bisect_right(addr, (x - base) & ~1) - 1)][1] for x in w]
    if not any(m.startswith("_ZN2tl6render8Renderer3runEv") for m in names): continue
    per[label] += 1
    for m in set(names): w8[m] += 1
    w8[names[0]] += 4
# the plain build: sizes and who calls whom
size = {p[3]: int(p[1], 16) for p in nm(plain, "-S") if len(p) == 4 and p[2] in "tTwWV"}
calls = collections.defaultdict(list); me = None
for l in subprocess.run([T + "objdump", "-d", "--no-show-raw-insn", plain], capture_output=True, text=True).stdout.splitlines():
    m = re.match(r"^[0-9a-f]+ <(.+)>:$", l)
    if m: me = m[1]; continue
    m = re.search(r"\tb(?:l|lx|\.w|\.n)?\s+[0-9a-f]+ <([^>+]+)>", l)
    if m and m[1] != me: calls[me].append(m[1])
order = []; seen = set(); total = 0
def put(n):
    global total
    if n in seen or n not in size or size[n] > 24000: return False
    seen.add(n); order.append(n); total += size[n]; return True
least = 3
for n, c in w8.most_common():
    if c < least or total > 900_000: break
    put(n)
    for a in dict.fromkeys(calls[n]):
        if size.get(a, 0) <= 1200 and a not in w8:
            put(a)
            for b in dict.fromkeys(calls[a]):
                if size.get(b, 0) <= 400 and b not in w8: put(b)
with open(out, "w", newline="\n") as f:
    # A constructor's section carries the name of its base-object twin; vitaGL and libc have a section a file.
    twin = lambda n: re.sub(r"([CD])1(E|I)", r"\g<1>2\2", n)
    lines = [f"  *(.text.{n})\n" + (f"  *(.text.{twin(n)})\n" if twin(n) != n else "") for n in order]
    lines[300:300] = [f"  *{o}.o(.text .text.*)\n" for o in ("custom_shaders", "draw", "buffers", "gxm", "mem_utils", "gpu_utils", "gxm_utils", "mallocr", "freer", "mlock")]
    f.write(".text : {\n" + "".join(lines) + "}\n")
print(len(order), "functions,", total, "bytes of", sum(size.values()))
