#!/usr/bin/env python3
"""Loading: the walkable grid cast on three cores, the game's tables kept from level to level, fma() without a call.
Run after patch_freezes_vita.py; safe to re-run.

usage: patch_load_vita.py <checkout>
"""
import pathlib, re, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path; s = first = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != first: p.write_text(s, encoding="utf-8")

def put(path, text):
    p = root / path
    if not p.exists() or p.read_text(encoding="utf-8") != text: p.write_text(text, encoding="utf-8")

# 1. The walkable grid: 245,000 casts, 6 s in the mines. A cell's cast depends on no other cell's, so columns go to three
# cores; only the set of faces a sort gathers was shared, and each slice has its own.
edit("src/core/collision.h",
     ("""    bool pre_sorted_ray_collision(const Vec3& start, const Vec3& end, bool objects,
                                  CollisionHit& hit) const;
""", """    bool pre_sorted_ray_collision(const Vec3& start, const Vec3& end, bool objects,
                                  CollisionHit& hit) const;

    /// PORT: `sort_for_collision` into a set of the caller's, and the two casts over such a set:
    /// for casts on several threads at once.
    void sort_into(const Vec3& low, const Vec3& high, std::vector<uint32_t>& sorted) const;
    bool sorted_sphere(const std::vector<uint32_t>& sorted, const Vec3& start, const Vec3& end,
                       float radius, bool objects, CollisionHit& hit) const;
    bool sorted_ray(const std::vector<uint32_t>& sorted, const Vec3& start, const Vec3& end,
                    bool objects, CollisionHit& hit) const;
"""))
edit("src/core/collision.cpp",
     ("""    // CLevel::sortForCollision: the set is
    // emptied, room for 0x80 kept, and the root sorted with its test on.
    sorted_.clear();
    sorted_.reserve(0x80);
    if (indexed_ != level_faces_.size() || quad_.empty()) return;  // not built
    quadtree_sort(0, low, high, true, sorted_);
}
""", """    sort_into(low, high, sorted_);
}

void CollisionWorld::sort_into(const Vec3& low, const Vec3& high,
                               std::vector<uint32_t>& sorted) const {
    // CLevel::sortForCollision: the set is
    // emptied, room for 0x80 kept, and the root sorted with its test on.
    sorted.clear();
    sorted.reserve(0x80);
    if (indexed_ != level_faces_.size() || quad_.empty()) return;  // not built
    quadtree_sort(0, low, high, true, sorted);
}
"""),
     ("""bool CollisionWorld::pre_sorted_sphere_collision(const Vec3& start, const Vec3& end, float radius,
                                                 bool objects, CollisionHit& hit) const {
""", """bool CollisionWorld::pre_sorted_sphere_collision(const Vec3& start, const Vec3& end, float radius,
                                                 bool objects, CollisionHit& hit) const {
    return sorted_sphere(sorted_, start, end, radius, objects, hit);
}

bool CollisionWorld::sorted_sphere(const std::vector<uint32_t>& sorted, const Vec3& start,
                                   const Vec3& end, float radius, bool objects,
                                   CollisionHit& hit) const {
"""),
     ("if (list_sphere({sorted_, level_faces_", "if (list_sphere({sorted, level_faces_"),
     ("""bool CollisionWorld::pre_sorted_ray_collision(const Vec3& start, const Vec3& end, bool objects,
                                              CollisionHit& hit) const {
""", """bool CollisionWorld::pre_sorted_ray_collision(const Vec3& start, const Vec3& end, bool objects,
                                              CollisionHit& hit) const {
    return sorted_ray(sorted_, start, end, objects, hit);
}

bool CollisionWorld::sorted_ray(const std::vector<uint32_t>& sorted, const Vec3& start,
                                const Vec3& end, bool objects, CollisionHit& hit) const {
"""),
     ("if (list_ray({sorted_, level_faces_", "if (list_ray({sorted, level_faces_"))
edit("src/core/passability.cpp",
     ('#include "core/passability.h"\n\n#include <algorithm>\n', '#include "core/passability.h"\n\n#include "core/job_pool.h"\n\n#include <algorithm>\n#include <atomic>\n'),
     ("\nnamespace tl::core {\n\nnamespace {\n\n// `CLevel::mapPassable`", "\n#if defined(TL_PLATFORM_VITA)\nnamespace Ogre {  // OgreTlJobs.h\nvoid tlJobPush(void (*fn)(void*), void* arg);\nvoid tlJobJoin();\n}  // namespace Ogre\n#endif\n\nnamespace tl::core {\n\nnamespace {\n\n// `CLevel::mapPassable`"),
     ("bool probe_meets_nocollide(const CollisionWorld& world, const CollisionHit& ground) {",
      "bool probe_meets_nocollide(const CollisionWorld& world, const std::vector<uint32_t>& sorted,\n                           const CollisionHit& ground) {"),
     ("world.pre_sorted_ray_collision(from, end, false, probe)", "world.sorted_ray(sorted, from, end, false, probe)"),
     ("}  // namespace\n\n// PORT: an accessor.\nvoid PassabilityMap::Box::merge", """/// PORT: `columns` columns cast in slices, by this thread and two more; back when all are done.
#if defined(TL_PLATFORM_VITA)
// Not a JobPool: its round ends only when every worker has woken for it, and in the mines (some
// fifty rounds in a row, two workers) one never did: the load hung. OGRE's jobs wait for the
// slices alone, whoever does them.
struct ColumnSlice {
    const std::function<void(size_t, size_t)>* cast;
    size_t first, last;
};
void share_columns(size_t columns, const std::function<void(size_t, size_t)>& cast) {
    std::vector<ColumnSlice> slices;
    for (size_t at = 0; at < columns; at += 2) slices.push_back({&cast, at, std::min(columns, at + 2)});
    for (ColumnSlice& slice : slices) {
        Ogre::tlJobPush(
            [](void* arg) {
                const ColumnSlice& mine = *static_cast<const ColumnSlice*>(arg);
                (*mine.cast)(mine.first, mine.last);
            },
            &slice);
    }
    Ogre::tlJobJoin();
}
#else
void share_columns(size_t columns, const std::function<void(size_t, size_t)>& cast) {
    static JobPool pool(2);
    pool.parallel_for(columns, 2, cast);
}
#endif

}  // namespace

// PORT: an accessor.
void PassabilityMap::Box::merge"""),
     ("""    // First pass: cast every cell, and count the ones left open.
    for (int x = x0; x < x1; ++x) {
        for (int z = z0; z < z1; ++z) {
            if (z < 0 || x < 0 || width_ <= x || height_ <= z) continue;

            int8_t& cell""", """    // First pass: cast every cell, and count the ones left open. PORT: no cell reads another's here,
    // so the columns are shared out between threads.
    std::atomic<uint32_t> all_casts{0}, all_open{0};
    const auto cast_columns = [&](size_t first_column, size_t last_column) {
    std::vector<uint32_t> sorted;
    Pass pass;  // this slice's counts
    const int x_end = x0 + static_cast<int>(last_column);
    for (int x = x0 + static_cast<int>(first_column); x < x_end; ++x) {
        for (int z = z0; z < z1; ++z) {
            if (z < 0 || x < 0 || width_ <= x || height_ <= z) continue;

            int8_t& cell"""),
     ("            world.sort_for_collision({(px - 0.2f) - 1.0f, -200.0f, (pz - 0.2f) - 1.0f},\n                                     {px + 1.2f, 200.0f, pz + 1.2f});",
      "            world.sort_into({(px - 0.2f) - 1.0f, -200.0f, (pz - 0.2f) - 1.0f},\n                            {px + 1.2f, 200.0f, pz + 1.2f}, sorted);"),
     ("world.pre_sorted_sphere_collision({px, 200.0f, pz}, {px, -200.0f, pz},\n                                                               0.1f, false, ground);",
      "world.sorted_sphere(sorted, {px, 200.0f, pz}, {px, -200.0f, pz},\n                                                 0.1f, false, ground);"),
     ("if (probe_meets_nocollide(world, ground)) value = 1;", "if (probe_meets_nocollide(world, sorted, ground)) value = 1;"),
     ("""            report_cast(px, pz, hit, ground, value);
        }
    }
""", """            report_cast(px, pz, hit, ground, value);
        }
    }
    all_casts += pass.ray_casts;
    all_open += pass.passable;
    };
    const size_t columns = x0 < x1 ? static_cast<size_t>(x1 - x0) : 0;
    // A small box is not worth waking anyone for, and a check that watches the casts wants them in order.
    if (after_cast || columns * static_cast<size_t>(std::max(0, z1 - z0)) < 600) {
        cast_columns(0, columns);
    } else {
        share_columns(columns, cast_columns);
    }
    pass.ray_casts += all_casts;
    pass.passable += all_open;
"""))

# 2. fma() is a library call on the Vita (its processor has none), which also costs the caller every register it had in
# use. The same arithmetic, in place.
put("src/core/fma_inline.h", '''// PORT: std::fma() where the processor has no such instruction. The Vita's C library works a float's
// out in double, as here; written in place it is a few instructions instead of a call, in code
// that does little else.
#pragma once

#include <cmath>

namespace tl::core {

inline float fma_inline(float a, float b, float c) {
#if defined(TL_PLATFORM_VITA)
    return static_cast<float>(static_cast<double>(a) * static_cast<double>(b) + static_cast<double>(c));
#else
    return std::fma(a, b, c);
#endif
}
inline double fma_inline(double a, double b, double c) { return std::fma(a, b, c); }

}  // namespace tl::core
''')
for name in ("collision.cpp", "fused.h", "ogre_math.h", "route.cpp", "navigation.cpp", "missile.cpp", "script_units.cpp", "passability.cpp"):
    p = root / "src/core" / name; s = first = p.read_text(encoding="utf-8")
    if "std::fma(" in re.sub(r"//.*", "", s):
        s = re.sub(r"^(?!\s*//)(.*)$", lambda m: m[1].replace("std::fma(", "::tl::core::fma_inline("), s, flags=re.M)
        at = s.index("#include ")
        s = s[:at] + '#include "core/fma_inline.h"\n' + s[at:]
        p.write_text(s, encoding="utf-8")

# 3. A level change makes a new renderer, whose world read the same 5,000 small files again (4 s). The tables made of them
# say the same for every level: they go from the old one to the new, unless the data behind them changed.
put("src/core/kept_tables.h", '''// PORT: the game data that is the same on every level, taken over from the world of the last one.
#pragma once

#include "core/world.h"

#include <utility>

namespace tl::core {

// Each group with the flag that says it was read. Nothing in them points outside the groups.
#define TL_KEPT_TABLES(X)                                                                       \\
    X(skills) X(skill_files_loaded)                                                             \\
    X(player_skill_files) X(player_skill_files_loaded)                                          \\
    X(effect_types) X(unit_types) X(unit_types_loaded) X(affixes) X(item_sets) X(effect_data_loaded) \\
    X(monster_files) X(monster_files_loaded) X(prop_files) X(prop_files_loaded)                 \\
    X(sound_info) X(sound_files_loaded) X(samples)                                              \\
    X(tileset) X(tileset_collision) X(tileset_render_phase) X(tileset_known)                    \\
    X(tileset_default_guid) X(tileset_loaded)                                                   \\
    X(items) X(master_unit_by_guid) X(master_guid_by_unit) X(items_loaded)                      \\
    X(spawn_class_paths) X(spawn_classes_indexed)

struct KeptTables {
#define X(name) decltype(World::name) name;
    TL_KEPT_TABLES(X)
#undef X

    explicit KeptTables(World& from) {
#define X(name) name = std::move(from.name);
        TL_KEPT_TABLES(X)
#undef X
        // The sounds heard so far, up to 12 MB of them; past that they are read again as they come.
        size_t bytes = 0;
        for (const auto& [path, sample] : samples)
            if (sample) bytes += sample->samples.size() * sizeof(sample->samples[0]);
        if (bytes > 12u * 1024u * 1024u) samples.clear();
    }

    void give(World& to) {
#define X(name) to.name = std::move(name);
        TL_KEPT_TABLES(X)
#undef X
    }
};

}  // namespace tl::core
''')
edit("src/render/renderer_session.cpp",
     ("""    // A fresh Impl, not the old one reset: no level-state field can be missed.
    impl_ = std::make_unique<Impl>();
""", """    // A fresh Impl, not the old one reset: no level-state field can be missed. PORT: but for the
    // game's own tables, the same on every level.
    std::unique_ptr<tl::core::KeptTables> kept;
    if (impl_->config.game_data == config.game_data && impl_->config.pak == config.pak &&
        impl_->config.console_ui == config.console_ui &&
        impl_->config.extra_data == config.extra_data && impl_->config.mod_data == config.mod_data) {
        kept = std::make_unique<tl::core::KeptTables>(*impl_);
    } else {
        forget_menu_resources();
    }
    impl_ = std::make_unique<Impl>();
    if (kept) kept->give(*impl_);
"""))
p = root / "src/render/renderer_session.cpp"; s = p.read_text(encoding="utf-8")
if "core/kept_tables.h" not in s:
    at = s.index("#include "); p.write_text(s[:at] + '#include "core/kept_tables.h"\n' + s[at:], encoding="utf-8")

# 4. Debug lines (5,000 in a level's load) are not written on the Vita.
s = (root / "src/core/log.h").read_text(encoding="utf-8")
if "TL_PLATFORM_VITA" not in s:
    old = "#define TL_LOG_DEBUG(...) TL_LOG(::tl::core::LogLevel::Debug, __VA_ARGS__)"
    if s.count(old) != 1: sys.exit("log.h: TL_LOG_DEBUG")
    s = s.replace(old, "#if defined(TL_PLATFORM_VITA)\n#define TL_LOG_DEBUG(...) \\\n    do {                  \\\n        if (false) TL_LOG(::tl::core::LogLevel::Debug, __VA_ARGS__); \\\n    } while (false)\n#else\n" + old + "\n#endif")
    (root / "src/core/log.h").write_text(s, encoding="utf-8")
# 5. The menus' own files. Eleven screens each read and parse the same 35 lists of images, at every level change: kept, by
# path and by content.
edit("src/formats/cegui.cpp",
     ("Imageset parse_imageset(const uint8_t* data, size_t size) {\n    Imageset set;\n",
      """namespace {
Imageset parse_imageset_text(const uint8_t* data, size_t size);
}

Imageset parse_imageset(const uint8_t* data, size_t size) {
    // PORT: what was parsed before, by its text (the main thread's alone).
    static std::unordered_map<std::string, Imageset> parsed;
    std::string text(reinterpret_cast<const char*>(data), size);
    const auto found = parsed.find(text);
    if (found != parsed.end()) return found->second;
    Imageset set = parse_imageset_text(data, size);
    if (set.ok) parsed.emplace(std::move(text), set);
    return set;
}

namespace {
Imageset parse_imageset_text(const uint8_t* data, size_t size) {
    Imageset set;
"""))
s = (root / "src/formats/cegui.cpp").read_text(encoding="utf-8")
if "}  // parse_imageset_text" not in s:
    at = s.index("Imageset parse_imageset_text(const uint8_t* data, size_t size) {")
    end = s.index("\n}\n", at) + 3
    s = s[:end] + "}  // parse_imageset_text's namespace\n" + s[end:]
    if "#include <unordered_map>" not in s:
        i = s.index("#include <"); s = s[:i] + "#include <unordered_map>\n" + s[i:]
    (root / "src/formats/cegui.cpp").write_text(s, encoding="utf-8")
edit("src/render/menu_chrome.h",
     ("bool read_menu_resource(const std::string& path, const std::string& group,\n",
      "/// PORT: forget what read_menu_resource() has read, when other data is mounted.\nvoid forget_menu_resources();\n\nbool read_menu_resource(const std::string& path, const std::string& group,\n"))
edit("src/render/menu_chrome.cpp",
     ("""bool read_menu_resource(const std::string& path, const std::string& group,
                        std::vector<uint8_t>& bytes) {
""", """namespace {
// PORT: the menus' files as read, from one level to the next.
std::unordered_map<std::string, std::vector<uint8_t>>& menu_resources() {
    static std::unordered_map<std::string, std::vector<uint8_t>> kept;
    return kept;
}
}  // namespace

void forget_menu_resources() { menu_resources().clear(); }

bool read_menu_resource(const std::string& path, const std::string& group,
                        std::vector<uint8_t>& bytes) {
    const auto kept = menu_resources().find(path);
    if (kept != menu_resources().end()) {
        bytes = kept->second;
        return true;
    }
"""),
     ("        if (!bytes.empty()) stream->read(bytes.data(), bytes.size());\n        return true;\n",
      "        if (!bytes.empty()) stream->read(bytes.data(), bytes.size());\n        if (bytes.size() < 256u * 1024u) menu_resources()[path] = bytes;\n        return true;\n"))
p = root / "src/render/menu_chrome.cpp"; s = p.read_text(encoding="utf-8")
if "#include <unordered_map>" not in s:
    i = s.index("#include <"); p.write_text(s[:i] + "#include <unordered_map>\n" + s[i:], encoding="utf-8")
print("loading: the grid on three cores, tables kept, fma in place")
