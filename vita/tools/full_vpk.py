#!/usr/bin/env python3
"""A VPK with your own copy of the game in it, to install in one step. For yourself: never publish it.

usage: full_vpk.py <the built .vpk> <folder with pak.zip and music/> <out.vpk>
"""
import pathlib, shutil, sys, zipfile, zlib
vpk, game, out = map(pathlib.Path, sys.argv[1:4])
pak = next(p for p in game.iterdir() if p.name.lower() == "pak.zip")
files = [(pak, "game/pak.zip")] + [(p, "game/music/" + p.name) for p in sorted((game / "music").iterdir()) if p.is_file()]
part = out.with_suffix(".part")
shutil.copyfile(vpk, part)
with zipfile.ZipFile(part, "a", zipfile.ZIP_STORED, allowZip64=False) as z:
    for path, name in files:
        z.write(path, name)
def crc(path):
    c = 0
    with open(path, "rb") as f:
        while b := f.read(1 << 20): c = zlib.crc32(b, c)
    return c
with zipfile.ZipFile(part) as z:
    bad = z.testzip()
    if bad: sys.exit(f"{bad} is damaged")
    for path, name in files:
        if z.getinfo(name).CRC != crc(path): sys.exit(f"{name} differs from {path}")
    print(len(z.namelist()), "files,", len(files), "of the game's, all checked")
part.replace(out)
print(out, out.stat().st_size)
