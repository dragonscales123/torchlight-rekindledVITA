#!/usr/bin/env python3
"""Replaces each PNG given with a DXT5 DDS, all mips, deflated, under the same name: sheet_to_dds.py <dxt5> <png>..."""
import struct, subprocess, sys, zlib
from PIL import Image

def shrink(im):
    # Colour weighted by alpha, or clear texels bleed into the edges.
    size = (max(1, im.width // 2), max(1, im.height // 2))
    return im.convert("RGBa").resize(size, Image.BOX).convert("RGBA")

for path in sys.argv[2:]:
    im = Image.open(path).convert("RGBA"); w, h = im.size; levels = []
    while True:
        levels.append(subprocess.run([sys.argv[1], str(im.width), str(im.height)], input=im.tobytes(), stdout=subprocess.PIPE, check=True).stdout)
        if im.size == (1, 1): break
        im = shrink(im)
    head = struct.pack("<4s7I44x", b"DDS ", 124, 0xA1007, h, w, len(levels[0]), 0, len(levels))
    head += struct.pack("<2I4s5I", 32, 4, b"DXT5", 0, 0, 0, 0, 0) + struct.pack("<5I", 0x401008, 0, 0, 0, 0)
    assert len(head) == 128
    dds = head + b"".join(levels)
    open(path, "wb").write(b"DDSZ" + struct.pack("<I", len(dds)) + zlib.compress(dds, 9)); print(path, w, h, len(levels), "levels")
