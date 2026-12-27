#!/usr/bin/env python3
"""Adds the PS Vita target to a Torchlight Rekindled tree. Safe to re-run.

usage: patch_engine_vita.py <rekindled checkout>
"""
import os, pathlib, re, shutil, sys
root = pathlib.Path(sys.argv[1]); here = pathlib.Path(__file__).resolve().parent

def edit(path, *pairs):
    p = root / path; s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(encoding="utf-8"): p.write_text(s, encoding="utf-8")

# Where every GLES2 device takes the same branch, the Vita joins them.
for f in ("src/main.cpp", *(str(p.relative_to(root)) for p in (root / "src/render").glob("*.[ch]*"))):
    p = root / f; s = p.read_text(encoding="utf-8"); before = s
    if "TL_PLATFORM_VITA" in s: continue
    for a in ("defined(TL_PLATFORM_ANDROID)", "defined(TL_PLATFORM_SWITCH)"):
        s = s.replace(f"!{a} && !defined(TL_PLATFORM_IOS)", f"!{a} && !defined(TL_PLATFORM_IOS) && !defined(TL_PLATFORM_VITA)")
        s = s.replace(f"{a} || defined(TL_PLATFORM_IOS)", f"{a} || defined(TL_PLATFORM_IOS) || defined(TL_PLATFORM_VITA)")
    if s != before: p.write_text(s, encoding="utf-8")

edit("src/main.cpp",
     ('#elif defined(TL_PLATFORM_IOS)\nconstexpr const char* kBuildName = "ios";',
      '#elif defined(TL_PLATFORM_VITA)\nconstexpr const char* kBuildName = "vita";\n#elif defined(TL_PLATFORM_IOS)\nconstexpr const char* kBuildName = "ios";'),
     ("    o.game_data = root;\n#if defined(__SWITCH2__)",
      "    o.game_data = root;\n#if defined(TL_PLATFORM_VITA)\n    o.width = 960;\n    o.height = 544;\n#endif\n#if defined(__SWITCH2__)"),
     ("    device_defaults.fps_limit = 60;\n#endif",
      "    device_defaults.fps_limit = 60;\n#endif\n#if defined(TL_PLATFORM_VITA)\n    device_defaults.logs = true;  // the only way to see what a console run did\n#endif"))
edit("src/console_interface.cpp", ("#elif defined(TL_PLATFORM_ANDROID)",
     '#elif defined(TL_PLATFORM_VITA)\n    (void)extra_data;\n    if (!is_directory(asked) && is_directory("app0:/ui_pack")) return "app0:/ui_pack";\n#elif defined(TL_PLATFORM_ANDROID)'))
# "ux0:data" is not rooted to std::filesystem, so relative() would go through the working directory.
edit("src/core/asset_path.cpp", ("fs::relative(entry.path(), base, file_ec).generic_string();",
     "entry.path().lexically_relative(base).generic_string();"))
edit("CMakeLists.txt",
     ("if(NINTENDO_SWITCH)\n    set(TL_PLATFORM switch)", "if(VITA)\n    set(TL_PLATFORM vita)\nelseif(NINTENDO_SWITCH)\n    set(TL_PLATFORM switch)"),
     ("if(NINTENDO_SWITCH)\n    target_compile_definitions(tl_core PUBLIC TL_PLATFORM_SWITCH=1 _GNU_SOURCE)",
      "if(VITA)\n    target_compile_definitions(tl_core PUBLIC TL_PLATFORM_VITA=1 _GNU_SOURCE)\nelseif(NINTENDO_SWITCH)\n    target_compile_definitions(tl_core PUBLIC TL_PLATFORM_SWITCH=1 _GNU_SOURCE)"),
     ("if(NOT NINTENDO_SWITCH AND NOT ANDROID AND NOT (APPLE_IOS", "if(NOT VITA AND NOT NINTENDO_SWITCH AND NOT ANDROID AND NOT (APPLE_IOS"),
     ("            -Wall -Wextra -Wpedantic -Werror\n", "            -Wall -Wextra $<$<NOT:$<BOOL:${VITA}>>:-Werror>\n"))
edit("cmake/particleuniverse.cmake", ("    if(NINTENDO_SWITCH)\n",
     "    if(VITA)\n        target_compile_definitions(tl_particleuniverse PRIVATE _GNU_SOURCE)\n    endif()\n    if(NINTENDO_SWITCH)\n"))
# Text Size, iOS's row in the settings, with sizes for a 5 inch screen: Medium, the default, is 1.2.
for f in ("src/render/renderer_options.cpp", "src/render/renderer_interface.cpp"):
    p = root / f; s = p.read_text(encoding="utf-8")
    t = s.replace("#if defined(TL_PLATFORM_IOS)\n", "#if defined(TL_PLATFORM_IOS) || defined(TL_PLATFORM_VITA)\n")
    if t != s: p.write_text(t, encoding="utf-8")
edit("src/render/menu_chrome.cpp", ("    constexpr float kTextSizes[] = {0.9f, 1.0f, 1.25f};\n",
     "#if defined(TL_PLATFORM_VITA)\n    constexpr float kTextSizes[] = {1.0f, 1.2f, 1.4f};\n#else\n    constexpr float kTextSizes[] = {0.9f, 1.0f, 1.25f};\n#endif\n"))
# The archive does not change while the game runs, nor between runs: its index stays across a
# renderer restart, and the material scripts' names stay on the card.
edit("src/render/renderer_archive.h", ("extern bool g_archive_indexed;\n",
     "extern bool g_archive_indexed;\n/// Whether the indexes kept are of this mount list; it is the one they are for from here on.\nbool archive_index_is_for(const std::string& mounts);\n"))
edit("src/render/renderer_mount.cpp",
     ("    forget_archive_index();\n", """#if defined(TL_PLATFORM_VITA)
    struct stat pak_file {};
    ::stat(game_pak(config).c_str(), &pak_file);
    if (!renderer_detail::archive_index_is_for(mount_list(config) + '\\n' + std::to_string(pak_file.st_size) +
                                               '\\n' + std::to_string(pak_file.st_mtime)))
#endif
    forget_archive_index();
"""),
     ("namespace tl::render {\n", "#include <sys/stat.h>\n\nnamespace tl::render {\n"))
edit("src/render/renderer_archive.cpp",
     ("bool g_archive_indexed = false;\n", """bool g_archive_indexed = false;
std::string g_index_mounts;
bool archive_index_is_for(const std::string& mounts) {
    if (mounts == g_index_mounts) return true;
    g_index_mounts = mounts;
    return false;
}
"""),
     ("void index_material_scripts() {\n    g_material_scripts_indexed = true;\n    ensure_archive_index();\n    Ogre::Timer timer;\n", """void index_material_scripts() {
#if defined(TL_PLATFORM_VITA)
    if (g_material_scripts_indexed) return;
#endif
    g_material_scripts_indexed = true;
    ensure_archive_index();
    Ogre::Timer timer;
#if defined(TL_PLATFORM_VITA)
    // Every script read and parsed is three seconds here; the answer is a small file.
    std::string key = "1|" + std::to_string(g_archive_index.size()) + '|' + g_index_mounts;
    std::replace(key.begin(), key.end(), '\\n', '|');
    const char* const kept = "ux0:data/torchlight/materials.idx";
    if (g_mod_roots.empty()) {
        std::ifstream in(kept, std::ios::binary);
        std::string line;
        if (in && std::getline(in, line) && line == key) {
            bool whole = false;
            while (std::getline(in, line)) {
                const size_t tab = line.find('\\t');
                if (tab == std::string::npos) { whole = line == "end"; break; }
                g_material_scripts.emplace(line.substr(0, tab), line.substr(tab + 1));
            }
            if (whole) {
                TL_LOG_INFO("material index: %u material(s) as kept, %llu ms", g_material_scripts.size(),
                            static_cast<unsigned long long>(timer.getMilliseconds()));
                return;
            }
            g_material_scripts.clear();
        }
    }
#endif
"""),
     ("            ++scripts;\n        }\n    }\n", """            ++scripts;
        }
    }
#if defined(TL_PLATFORM_VITA)
    if (g_mod_roots.empty()) {
        std::ofstream out(kept, std::ios::binary | std::ios::trunc);
        out << key << '\\n';
        for (const auto& [name, script] : g_material_scripts) out << name << '\\t' << script << '\\n';
        out << "end\\n";
    }
#endif
"""),
     ("#include <dirent.h>\n", "#include <dirent.h>\n\n#include <algorithm>\n#include <fstream>\n"))
if (here / "platform/vita").is_dir():  # in the repository they are already in place
    shutil.copytree(here / "platform/vita", root / "src/platform/vita", dirs_exist_ok=True)
    shutil.copy(here / "vita.cmake", root / "cmake/vita.cmake")

# The Vita's printf has no %z: it prints "zu", takes no argument, and the next %s reads the wrong
# one. size_t is unsigned int there.
def no_z_formats(tree):
    for p in tree.rglob("*"):
        if p.suffix not in (".h", ".c", ".cpp"): continue
        b = p.read_bytes()
        out = re.sub(rb"(%[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?)z([udxi])", rb"\1\2", b)
        if out != b: p.write_bytes(out)
if "TL_KEEP_Z" not in os.environ:  # set for a commit: the other platforms want their %zu
    no_z_formats(root / "src")
# A long quest text at the bigger text sizes ran into the rewards and buttons under it: made to fit its frame.
edit("src/render/quest_dialog.cpp",
     ("    const float line = points * ui_points_to_pixels() * scale_ / down;\n\n    Ogre::FontPtr font",
      "    float line = points * ui_points_to_pixels() * scale_ / down;\n\n    Ogre::FontPtr font"),
     ("    const std::vector<std::vector<TextSpan>> lines =\n        wrap_runs(font, tl::core::markup_runs(state_.text), box.width, line, across, down);\n",
      "    std::vector<std::vector<TextSpan>> lines =\n        wrap_runs(font, tl::core::markup_runs(state_.text), box.width, line, across, down);\n"
      "    float room = box.height;\n"
      "    for (const char* below : {\"Accept\", \"Ok\", \"RewardsTooltip\"}) {\n"
      "        const int at = find_widget(below);\n"
      "        if (at >= 0) room = std::min(room, nodes_[static_cast<size_t>(at)].top - box.top);\n"
      "    }\n"
      "    float spacing = 1.35f;\n"
      "    for (const float most = line; room > 0.0f && line > most * 0.6f &&\n"
      "                                  static_cast<float>(lines.size()) * line * spacing > room;) {\n"
      "        if (spacing > 1.2f) spacing -= 0.05f;\n"
      "        else line *= 0.96f;\n"
      "        lines = wrap_runs(font, tl::core::markup_runs(state_.text), box.width, line, across, down);\n"
      "    }\n"),
     ("    const float leading = line * 1.35f;\n", "    const float leading = line * spacing;\n"))
print("engine: PS Vita added")
