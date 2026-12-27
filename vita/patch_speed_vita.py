#!/usr/bin/env python3
"""Turns the RG353V port's speed work (GPL-3.0, github.com/retrogameworld/Torchlight-RG353V-Port) on for
the Vita, in a tree that has its patch and then patch_engine_vita.py / patch_ogre_vita.py. Safe to re-run.

usage: patch_speed_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path; s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(encoding="utf-8"): p.write_text(s, encoding="utf-8")

# The one hunk of the patch that upstream has moved.
edit("src/core/script.cpp",
     ("    if (o.type == type::kUnitTrigger) ++unit_trigger_objects_;\n    objects_.push_back(std::move(o));\n}",
      "    if (o.type == type::kUnitTrigger) ++unit_trigger_objects_;\n    objects_.push_back(std::move(o));\n    ++objects_version_;\n}"),
     ("    objects_.clear();\n    unit_trigger_objects_ = 0;\n    index_.clear();\n    update_order_.clear();",
      "    objects_.clear();\n    unit_trigger_objects_ = 0;\n    ++objects_version_;\n    index_.clear();\n    update_order_.clear();"))
# The parts that are about a 4:3 screen, SDL or a GLES 3 driver stay off.
edit("src/render/renderer_session.cpp", ("    m.title_menu_running = true;\n#if defined(TL_PLATFORM_ARKOS)", "    m.title_menu_running = true;\n#if defined(TL_PLATFORM_ARKOS) && 1  // 4:3"))
SKIP = {"main.cpp", "menu.cpp", "renderer_options.cpp", "renderer_window.cpp", "gl_thread.cpp", "layout_screen.cpp", "cinematic_menu.cpp"}
A, V = "defined(TL_PLATFORM_ARKOS)", "(defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))"
for p in (root / "src").rglob("*"):
    if p.suffix not in (".h", ".cpp") or p.name in SKIP or "platform" in p.parts: continue
    s = t = p.read_text(encoding="utf-8")
    out = []
    for line in t.split("\n"):
        if A in line and V not in line and "// 4:3" not in line and "defined(TL_PLATFORM_SWITCH) || " + A != line[4:].strip():
            line = line.replace(A, V)
        out.append(line)
    t = "\n".join(out)
    if t != s: p.write_text(t, encoding="utf-8")
O, W = b"defined(OGRE_EGL_ARKOS)", b"(defined(OGRE_EGL_ARKOS) || defined(__vita__))"
for p in (root / "external/ogre").rglob("*"):
    if p.suffix not in (".h", ".c", ".cpp") or "EGL" in p.parts: continue
    b = p.read_bytes()
    if O in b and W not in b: p.write_bytes(b.replace(O, W))
# newlib has no per-thread CPU clock; the governor only logs it.
edit("src/core/wpd_r4_governor.h", ("#include <ctime>\n", "#include <ctime>\n#if !defined(CLOCK_THREAD_CPUTIME_ID)\n#define CLOCK_THREAD_CPUTIME_ID CLOCK_MONOTONIC\n#endif\n"))
# Settings: beside the game's data, with what this machine wants when there is no file.
edit("src/core/perf_tuning.cpp",
     ("namespace tl::perf {\nnamespace {\n", """namespace tl::perf {
namespace {
#if defined(TL_PLATFORM_VITA)
constexpr const char* kConfig = "ux0:data/torchlight/config.txt";
constexpr float kParticles = 0.6f, kMapRes = 256, kAniso = 1;
#else
constexpr const char* kConfig = "config.txt";
constexpr float kParticles = 1.0f, kMapRes = 512, kAniso = 4;
#endif
"""),
     ('        std::ifstream f("config.txt");\n        std::string line;\n        while (std::getline(f, line)) {', '        std::ifstream f(kConfig);\n        std::string line;\n        while (std::getline(f, line)) {'),
     ('        std::ifstream f("config.txt");\n        std::string line;\n        while (std::getline(f, line)) lines', '        std::ifstream f(kConfig);\n        std::string line;\n        while (std::getline(f, line)) lines'),
     ('std::ofstream out("config.txt"', 'std::ofstream out(kConfig'),
     ('number("particles", 1.0f,', 'number("particles", kParticles,'),
     ('number("map_res", 512,', 'number("map_res", kMapRes,'),
     ('number("aniso", 4,', 'number("aniso", kAniso,'))
edit("src/render/renderer.cpp", ("setDefaultAnisotropy(4);", "setDefaultAnisotropy(static_cast<unsigned>(tl::perf::aniso()));"),
     ("    Ogre::MaterialManager::getSingleton().setDefaultTextureFiltering(Ogre::TFO_ANISOTROPIC);",
      "    Ogre::MaterialManager::getSingleton().setDefaultTextureFiltering(\n        tl::perf::aniso() > 1 ? Ogre::TFO_ANISOTROPIC : Ogre::TFO_BILINEAR);"))


# Every start and level change measured every quest line's recording by unpacking it: four seconds. The
# lengths are kept on the card, for the archive they were measured in.
edit("src/core/world_sound.cpp",
     ("float World::sound_length(const std::string& name) {\n", """#if defined(TL_PLATFORM_VITA)
namespace {
struct SoundLengths {
    std::unordered_map<std::string, float> of;
    std::string archive;
    bool loaded = false, grown = false;
};
SoundLengths g_lengths;
const char* const kLengthsFile = "ux0:data/torchlight/sounds.idx";
void load_sound_lengths() {
    if (g_lengths.loaded) return;
    g_lengths.loaded = true;
    struct stat pak {};
    ::stat((platform_data_root() + "Pak.zip").c_str(), &pak);
    g_lengths.archive = "1|" + std::to_string(pak.st_size) + '|' + std::to_string(pak.st_mtime);
    std::ifstream in(kLengthsFile, std::ios::binary);
    std::string line;
    if (!in || !std::getline(in, line) || line != g_lengths.archive) return;
    while (std::getline(in, line)) {
        const size_t tab = line.find('\\t');
        if (tab != std::string::npos)
            g_lengths.of[line.substr(0, tab)] = std::strtof(line.c_str() + tab + 1, nullptr);
    }
}
}  // namespace
void save_sound_lengths() {
    if (!g_lengths.grown) return;
    g_lengths.grown = false;
    std::ofstream out(kLengthsFile, std::ios::binary | std::ios::trunc);
    out << g_lengths.archive << '\\n';
    char seconds[32];
    for (const auto& [path, length] : g_lengths.of) {
        std::snprintf(seconds, sizeof seconds, "%.9g", static_cast<double>(length));
        out << path << '\\t' << seconds << '\\n';
    }
}
#endif

float World::sound_length(const std::string& name) {
"""),
     ("    if (path.empty()) return 0.0f;\n    const std::vector<uint8_t> bytes = read_resource(path);\n    if (bytes.empty()) return 0.0f;\n    return tl::formats::ogg_duration(bytes.data(), bytes.size());\n",
      """    if (path.empty()) return 0.0f;
#if defined(TL_PLATFORM_VITA)
    if (config.mod_data.empty()) {
        load_sound_lengths();
        const auto kept = g_lengths.of.find(path);
        if (kept != g_lengths.of.end()) return kept->second;
        const std::vector<uint8_t> file = read_resource(path);
        const float seconds = file.empty() ? 0.0f : tl::formats::ogg_duration(file.data(), file.size());
        g_lengths.of[path] = seconds;
        g_lengths.grown = true;
        return seconds;
    }
#endif
    const std::vector<uint8_t> bytes = read_resource(path);
    if (bytes.empty()) return 0.0f;
    return tl::formats::ogg_duration(bytes.data(), bytes.size());
"""),
     ("#include <cstring>\n", "#include <cstring>\n#if defined(TL_PLATFORM_VITA)\n#include \"core/platform.h\"\n\n#include <sys/stat.h>\n\n#include <cstdio>\n#include <cstdlib>\n#include <fstream>\n#include <unordered_map>\n#endif\n"))
edit("src/core/world_combat.cpp",
     ("void World::load_quest_book() {\n", "#if defined(TL_PLATFORM_VITA)\nvoid save_sound_lengths();  // world_sound.cpp\n#endif\nvoid World::load_quest_book() {\n"),
     ("    quest_log.set_book(&quest_book);\n", "#if defined(TL_PLATFORM_VITA)\n    save_sound_lengths();\n#endif\n    quest_log.set_book(&quest_book);\n"))
# A frame over 50 ms is every frame in the town: writing about each took a tenth of it.
edit("src/core/world_diagnostics.cpp", ("    if (total_us <= 50000) return;\n",
     "#if defined(TL_PLATFORM_VITA)\n    if (total_us <= 250000) return;\n#else\n    if (total_us <= 50000) return;\n#endif\n"))
# The level machine finds its objects by id thousands of times a frame: half its time went into the map.
edit("src/core/script.h",
     ("    std::unordered_map<int64_t, size_t> index_;\n", "#if defined(TL_PLATFORM_VITA)\n    IdIndex index_;\n#else\n    std::unordered_map<int64_t, size_t> index_;\n#endif\n"),
     ("#include \"formats/save_file.h\"\n", "#include \"formats/save_file.h\"\n#if defined(TL_PLATFORM_VITA)\n#include \"core/id_index.h\"\n#endif\n"))
INDEX = """// Object id to place: open addressing in one block of memory, with the calls LevelScript makes of
// std::unordered_map. Nothing is erased one at a time. PORT (PS Vita).
#pragma once

#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace tl::core {

class IdIndex {
public:
    using value_type = std::pair<int64_t, size_t>;
    using iterator = const value_type*;

    iterator end() const { return nullptr; }
    iterator find(int64_t id) const {
        if (slots_.empty()) return nullptr;
        for (size_t at = place(id);; at = (at + 1) & mask_) {
            const value_type& slot = slots_[at];
            if (slot.second == kFree) return nullptr;
            if (slot.first == id) return &slot;
        }
    }
    size_t count(int64_t id) const { return find(id) != nullptr ? 1 : 0; }
    /// Only ever asked for an id that count() found.
    size_t at(int64_t id) const { return find(id)->second; }
    /// The first of an id is kept, as the map's emplace() keeps it.
    void emplace(int64_t id, size_t value) {
        if ((used_ + 1) * 2 > slots_.size()) grow();
        size_t at = place(id);
        while (slots_[at].second != kFree) {
            if (slots_[at].first == id) return;
            at = (at + 1) & mask_;
        }
        slots_[at] = {id, value};
        ++used_;
    }
    void clear() {
        for (value_type& slot : slots_) slot.second = kFree;
        used_ = 0;
    }

private:
    static constexpr size_t kFree = static_cast<size_t>(-1);
    size_t place(int64_t id) const {
        const uint64_t bits = static_cast<uint64_t>(id);
        uint32_t h = static_cast<uint32_t>(bits) * 0x9E3779B1u;
        h ^= static_cast<uint32_t>(bits >> 32) * 0x85EBCA77u;
        return (h ^ (h >> 15)) & mask_;
    }
    void grow() {
        std::vector<value_type> old = std::move(slots_);
        slots_.assign(old.empty() ? 64 : old.size() * 2, value_type{0, kFree});
        mask_ = slots_.size() - 1;
        used_ = 0;
        for (const value_type& slot : old)
            if (slot.second != kFree) emplace(slot.first, slot.second);
    }

    std::vector<value_type> slots_;
    size_t mask_ = 0;
    size_t used_ = 0;
};

}  // namespace tl::core
"""
h = root / "src/core/id_index.h"
if not h.exists() or h.read_text() != INDEX: h.write_text(INDEX)
# Particle systems nobody sees: stepped four times a second. One that has just started runs every frame first,
# so that it has the bounds it is found by.
PU = "external/particleuniverse/Plugins/ParticleUniverse/"
HAVE_PU = (root / PU / "include/ParticleUniverseSystem.h").exists()  # not in a checkout without its submodules
HAVE_PU and edit(PU + "include/ParticleUniverseSystem.h", ("			unsigned long mLastVisibleFrame;\n",
     "			unsigned long mLastVisibleFrame;\n\n		public:\n			unsigned long mTlQueuedFrame = 0; // PS Vita: when it was last queued to be drawn\n\n		protected:\n"))
HAVE_PU and edit(PU + "src/ParticleUniverseSystem.cpp",
     ("			Real mTimeToStep;\n		\n		public:\n", "			Real mTimeToStep;\n			Real mTlOwed = 0.0f; // PS Vita\n			int mTlSteps = 0;\n		\n		public:\n"),
     ("				if (state == ParticleSystem::PSS_STOPPED || state == ParticleSystem::PSS_PAUSED)\n					return;\n\n				ParticleSystemManager* manager",
      "				if (state == ParticleSystem::PSS_STOPPED || state == ParticleSystem::PSS_PAUSED)\n				{\n					mTlSteps = 0;\n					return;\n				}\n\n				ParticleSystemManager* manager"),
     ("				const Real step = cap < scaled ? cap : scaled;\n", """				Real step = cap < scaled ? cap : scaled;
				if (mTlSteps < 30)
					++mTlSteps;
				else if (Ogre::Root::getSingleton().getNextFrameNumber() - mTarget->mTlQueuedFrame > 4)
				{
					mTlOwed += step;
					if (mTlOwed < 0.25f * speed) return;
				}
				if (mTlOwed > 0.0f)
				{
					step = mTlOwed < step ? step : mTlOwed;
					mTlOwed = 0.0f;
				}
"""),
     ("		if (!mParentNode || !getVisible())\n			return;\n		if (!mBoundsAutoUpdate && mFalloffTimer > 0.0f)\n			return;\n",
      "		if (!mParentNode || !getVisible())\n			return;\n		mTlQueuedFrame = Ogre::Root::getSingleton().getNextFrameNumber();\n		if (!mBoundsAutoUpdate && mFalloffTimer > 0.0f)\n			return;\n"))
print("speed work: on for the Vita")
