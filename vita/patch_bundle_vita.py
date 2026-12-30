#!/usr/bin/env python3
"""The game's files may lie in the app itself (app0:/game: pak.zip and music/, tools/full_vpk.py). An app's folder cannot be
written, so what the engine keeps beside its data stays in ux0:data/torchlight. Run after the engine's patcher; safe to re-run.

usage: patch_bundle_vita.py <checkout>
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

edit("src/main.cpp",
     ("    // A PC archive's console interface (none beside the Xbox pak); else the built-in pack.\n", """#if defined(TL_PLATFORM_VITA)
    // The game's files in the app itself, when it was packed with them.
    if (is_regular_file("app0:/game/pak.zip")) o.game_data = "app0:/game/";
    ::mkdir("ux0:data/torchlight", 0777);  // a first start has none
#endif
    // A PC archive's console interface (none beside the Xbox pak); else the built-in pack.
"""),
     ("    std::string folder = o.game_data;\n    if (!folder.empty() && folder.back() != '/') folder += '/';\n    tl::core::RunConfig device_defaults;\n",
      "#if defined(TL_PLATFORM_VITA)\n    std::string folder = tl::core::platform_data_root();\n#else\n    std::string folder = o.game_data;\n#endif\n"
      "    if (!folder.empty() && folder.back() != '/') folder += '/';\n    tl::core::RunConfig device_defaults;\n"))
s = (root / "src/main.cpp").read_text(encoding="utf-8")
if "#include <sys/stat.h>" not in s:
    at = s.index("#include")
    (root / "src/main.cpp").write_text(s[:at] + "#include <sys/stat.h>\n" + s[at:], encoding="utf-8")
edit("src/core/mods.cpp",
     ("    const std::string root = with_slash(game_data.empty() ? std::string(\"./\") : game_data);\n    for (",
      "#if defined(TL_PLATFORM_VITA)\n    (void)game_data;\n    const std::string root = platform_data_root();\n#else\n"
      "    const std::string root = with_slash(game_data.empty() ? std::string(\"./\") : game_data);\n#endif\n    for ("))
s = (root / "src/core/mods.cpp").read_text(encoding="utf-8")
if '"core/platform.h"' not in s:
    at = s.index("#include")
    (root / "src/core/mods.cpp").write_text(s[:at] + '#include "core/platform.h"\n' + s[at:], encoding="utf-8")
print("bundle: the game's files may lie in the app")
