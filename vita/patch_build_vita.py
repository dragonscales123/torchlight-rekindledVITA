#!/usr/bin/env python3
"""The build's number where it can be seen: before the main menu's copyright line, in the Pause Menu's title and in the
log's first line. It is what build_label.txt beside this file says. Run after the other patchers; safe to re-run.

usage: patch_build_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])
label = (pathlib.Path(__file__).parent / "build_label.txt").read_text(encoding="utf-8").strip()

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

header = root / "src/core/build_label.h"
text = f'#pragma once\n/// Written by patch_build_vita.py from build_label.txt.\n#define TL_BUILD_LABEL "{label}"\n#define TL_BUILD_SHORT "{label.split(" (")[0]}"\n'
if not header.exists() or header.read_text(encoding="utf-8") != text: header.write_text(text, encoding="utf-8")
edit("src/render/menu.cpp",
     ('#include "render/menu.h"\n', '#include "render/menu.h"\n#include "core/build_label.h"\n'),
     ("                                            : window->property(\"Text\", std::string());\n        copyright_ = ",
      "                                            : window->property(\"Text\", std::string());\n"
      "        copyright_text_ = TL_BUILD_LABEL \"   \" + copyright_text_;\n        copyright_ = "))
edit("src/render/renderer_options.cpp",
     ("    }\n    pause_screen.refresh();\n}\n",
      "    }\n    pause_screen.set_caption(\"Title\", \"Pause - \" TL_BUILD_SHORT);\n    pause_screen.refresh();\n}\n"))
s = (root / "src/render/renderer_options.cpp").read_text(encoding="utf-8")
if "build_label.h" not in s:
    at = s.index("#include")
    (root / "src/render/renderer_options.cpp").write_text(s[:at] + '#include "core/build_label.h"\n' + s[at:], encoding="utf-8")
edit("src/main.cpp",
     ('    TL_LOG_INFO("torchlight starting (%s build)", kBuildName);\n',
      '    TL_LOG_INFO("torchlight starting (%s build): %s", kBuildName, TL_BUILD_LABEL);\n'))
s = (root / "src/main.cpp").read_text(encoding="utf-8")
if "build_label.h" not in s:
    at = s.index("#include")
    (root / "src/main.cpp").write_text(s[:at] + '#include "core/build_label.h"\n' + s[at:], encoding="utf-8")
# And the heap once a minute of play, beside the frame rate.
edit("src/render/renderer_world.cpp",
     ("                            static_cast<double>(seconds), frames);\n                m.log_scene_census(\"\");\n",
      "                            static_cast<double>(seconds), frames);\n"
      "                if (windows % 12 == 0) log_memory(\"in play\");\n                m.log_scene_census(\"\");\n"))
print("build: " + label)
