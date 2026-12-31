#!/usr/bin/env python3
"""The list of shaders the Vita compiles ahead (platform/vita/platform_shaders.cpp).

usage: shader_list.py <folder> <shaders.bin>

The folder is what a PC build with tools/shader_dump.patch writes with TL_SHADER_DUMP=<folder> and Mesa held at OpenGL ES 2
(MESA_GLES_VERSION_OVERRIDE=2.0): v/<hash>.glsl, f/<hash>.glsl and pairs.txt. There the engine writes the same text as on the
Vita, to the letter: the hash is vitaGL's name for the compiled file. Make it anew when a shader changes, or the list is of
no use: "shaders ahead" in the log then goes on finding none to compile while play still does.
"""
import pathlib, re, struct, sys
src, out = map(pathlib.Path, sys.argv[1:3])
pairs = list(dict.fromkeys(tuple(l.split()) for l in (src / "pairs.txt").read_text().splitlines() if len(l.split()) == 2))
text = {}
for v, f in pairs:
    for kind, h in (("v", v), ("f", f)):
        text[kind, h] = (src / kind / f"{h}.glsl").read_bytes()
names = list(text)
place = {n: i for i, n in enumerate(names)}
# vitaGL gives the varyings their places in the order the vertex shader declares them, and the partner takes those over.
# Two vertex shaders that share a fragment shader and declare them in another order would not fit it both.
def varyings(b):
    return tuple(re.findall(rb"^\s*varying\s+(?:\w+\s+)?\w+\s+(\w+)\s*(?:\[[^\]]*\])?;", b, re.M))
of = {}
for v, f in pairs:
    of.setdefault(f, {}).setdefault(varyings(text["v", v]), []).append(v)
clash = 0
for f, orders in of.items():
    used = varyings(text["f", f])
    if len({tuple(o.index(x) if x in o else -1 for x in used) for o in orders}) > 1: clash += 1; print("order differs for", f, list(orders))
offsets, blob, at = [], b"", 12 + 4 * (len(names) + 2 * len(pairs))
for n in names:
    offsets.append(at + len(blob)); blob += text[n] + b"\0"
numbers = offsets + [place[k, h] for v, f in pairs for k, h in (("v", v), ("f", f))]
out.write_bytes(struct.pack("<4sII", b"TLS1", len(names), len(pairs)) + struct.pack(f"<{len(numbers)}I", *numbers) + blob)
print(f"{len(pairs)} pairs of {len(names)} shaders, {out.stat().st_size} bytes, {clash} order clash(es)")
