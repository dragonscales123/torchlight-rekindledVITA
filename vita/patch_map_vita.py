#!/usr/bin/env python3
"""The small map stays in its circle. The Vita's GPU does not cut a drawing off at the viewport's edge, as GL says it is, so
the map went on past the square its mask covers: the mask is drawn six times as wide, the edge of its picture held. And a
track's length is read before the track is: the read of a few KB waited for the one of the whole file (1 s as a boss died).
Run after patch_sounds_vita.py; safe to re-run.

usage: patch_map_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

edit("src/render/automap.cpp",
     ("        pass->createTextureUnitState(\"media/sharedtextures/automapmask.dds\");\n",
      "        pass->createTextureUnitState(\"media/sharedtextures/automapmask.dds\")\n"
      "            ->setTextureAddressingMode(Ogre::TextureUnitState::TAM_CLAMP);  // place_circle()\n"),
     ("    if (mCullQuad) mCullQuad->setCorners(left * 1.01f, top * 1.01f, right * 1.01f, bottom * 1.01f);\n",
      """#if defined(TL_PLATFORM_VITA)
    // The GPU draws past the viewport: the mask as well, its picture's edge (all mask) carried on.
    constexpr float kWide = 6.0f;
#else
    constexpr float kWide = 1.0f;
#endif
    if (mCullQuad) {
        const float x = (left + right) * 0.5f, y = (top + bottom) * 0.5f;
        const float w = (right - left) * 0.5f * 1.01f * kWide, h = (top - bottom) * 0.5f * 1.01f * kWide;
        if (kWide == 1.0f) mCullQuad->setCorners(left * 1.01f, top * 1.01f, right * 1.01f, bottom * 1.01f);
        else mCullQuad->setCorners(x - w, y + h, x + w, y - h);
        const float from = 0.5f - 0.5f * kWide, to = 0.5f + 0.5f * kWide;
        mCullQuad->setUVs({from, from}, {from, to}, {to, from}, {to, to});
    }
"""))
edit("src/render/renderer_sound.cpp",
     ("            relative = \"../music/\" + relative;\n        }\n",
      "            relative = \"../music/\" + relative;\n        }\n"
      "        // Its length, before a thread reads the whole of it: this read would wait for that one.\n"
      "        if (!loops && !renderer_detail::mod_has_file(music_tail(relative)))\n"
      "            (void)music_seconds(music_file(config, relative));\n"))
print("map: in its circle; a track's length read first")
