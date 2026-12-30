#!/usr/bin/env python3
"""A long floor filled the heap: sounds kept for good, the scripts of skills that had ended, the effects on the bodies of
frozen monsters. Each is let go here, and the log says where the memory is. Run after patch_sounds_vita.py; safe to re-run.

usage: patch_memory_vita.py <checkout>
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

# 1. The sounds heard longest ago go once those kept pass 12 MB. A sound that plays, or is still being read, stays.
edit("src/core/world_sound.cpp",
     ("tl::core::SamplePtr World::sample_for(const std::string& archive_path) {\n    const auto found = samples.find(archive_path);\n    if (found != samples.end()) return found->second;\n",
      """namespace {
std::unordered_map<std::string, uint32_t> g_heard;  // when each sound was last asked for
uint32_t g_hearings = 0;
}  // namespace

size_t World::trim_samples(size_t most) {
    using Kept = std::map<std::string, tl::core::SamplePtr>::iterator;
    size_t bytes = 0;
    std::vector<std::pair<uint32_t, Kept>> idle;
    for (Kept it = samples.begin(); it != samples.end(); ++it) {
        const tl::core::SamplePtr& sample = it->second;
        if (!sample || sample->decoded.load(std::memory_order_acquire) != SIZE_MAX) continue;
        bytes += sample->samples.size() * sizeof(int16_t);
        if (sample.use_count() == 1) idle.emplace_back(g_heard[it->first], it);
    }
    if (bytes <= most) return bytes;
    std::sort(idle.begin(), idle.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
    for (const auto& [when, it] : idle) {
        bytes -= it->second->samples.size() * sizeof(int16_t);
        g_heard.erase(it->first);
        samples.erase(it);
        if (bytes <= most - most / 6) break;
    }
    return bytes;
}

tl::core::SamplePtr World::sample_for(const std::string& archive_path) {
    g_heard[archive_path] = ++g_hearings;
    const auto found = samples.find(archive_path);
    if (found != samples.end()) return found->second;
    trim_samples(12u * 1024u * 1024u);
"""))
s = (root / "src/core/world_sound.cpp").read_text(encoding="utf-8")
if "#include <unordered_map>" not in s:
    at = s.index("#include")
    (root / "src/core/world_sound.cpp").write_text(s[:at] + "#include <algorithm>\n#include <map>\n#include <unordered_map>\n" + s[at:], encoding="utf-8")
edit("src/core/world.h",
     ("    tl::core::SamplePtr sample_for(const std::string& archive_path);\n",
      "    tl::core::SamplePtr sample_for(const std::string& archive_path);\n"
      "    /// PORT: lets go the sounds heard longest ago past `most` bytes; what is kept, in bytes.\n"
      "    size_t trim_samples(size_t most);\n"))

# 2. An ended skill's machine is only ever skipped: what it holds goes 15 s later. It stays where it is, empty: the list
#    is addressed by index and its machines by address.
edit("src/core/world_nested.h",
     ("    bool retired = false;  ///< an ended skill event's: not stepped, off `level_machines`\n",
      "    bool retired = false;  ///< an ended skill event's: not stepped, off `level_machines`\n"
      "    float empty_in = 15.0f;  ///< PORT: once retired, until its script is emptied; 0 when it has been\n"))
edit("src/core/world_skill_events.cpp",
     ("void World::update_live_skill_events(float delta) {\n",
      """void World::update_live_skill_events(float delta) {
    for (NestedScript& machine : nested_scripts) {
        if (!machine.retired || machine.empty_in <= 0.0f) continue;
        machine.empty_in -= delta;
        if (machine.empty_in > 0.0f) continue;
        machine.empty_in = 0.0f;
        using Script = tl::core::LevelScript;
        machine.script.~Script();
        new (&machine.script) Script();
    }
"""))
s = (root / "src/core/world_skill_events.cpp").read_text(encoding="utf-8")
if "#include <new>" not in s:
    at = s.index("#include")
    (root / "src/core/world_skill_events.cpp").write_text(s[:at] + "#include <new>\n" + s[at:], encoding="utf-8")

edit("src/core/world_world.cpp",
     ("        if (machine.script.unit_health(node, hp, max)) return &machine.script;", "        if (machine.retired) continue;\n        if (machine.script.unit_health(node, hp, max)) return &machine.script;"),
     ("            if (const auto side = machine.script.unit_side(node)) return *side;", "            if (machine.retired) continue;\n            if (const auto side = machine.script.unit_side(node)) return *side;"))

# 3. A theme's particles that stop when their unit dies (thirty systems of snow on a frozen one) stayed on the body.
edit("src/core/world_state.h",
     ("        bool stopped_by_death = false;\n",
      "        bool stopped_by_death = false;\n        int since_death = 0;  ///< PORT: frames, until what death stopped is taken down; -1 after\n"))
edit("src/render/renderer_items.cpp",
     ("                apply_trigger_steps(su.themes, su.themes.triggers.die());\n            }\n",
      """                apply_trigger_steps(su.themes, su.themes.triggers.die());
            }
            if (su.themes.since_death >= 0 && ++su.themes.since_death % 30 == 0) {
                bool left = false;
                for (const tl::core::ThemeParticleTrigger& trigger : su.themes.triggers.triggers()) {
                    if (!trigger.stop_on_death || trigger.particle < 0) continue;
                    UnitThemeState::Drawn& drawn = su.themes.drawn[static_cast<size_t>(trigger.particle)];
                    if (drawn.holders.empty()) continue;
                    if (su.themes.since_death < 450 && view_particles_alive(drawn.holders)) {
                        left = true;
                        continue;
                    }
                    destroy_particle_holders(drawn.holders);
                    drawn.holders.clear();
                    if (drawn.tag != nullptr) scene->destroySceneNode(drawn.tag);
                    drawn.tag = nullptr;
                }
                if (!left) su.themes.since_death = -1;
            }
"""))

# 4. 3 MB put by for the moment an allocation fails, and what is allocated by size, for the log.
p = root / "src/platform/vita/platform_alloc.cpp"
if p.exists():
    edit("src/platform/vita/platform_alloc.cpp",
         ("void* from_malloc(size_t size) {\n    for (;;) {\n        if (void* block = std::malloc(size != 0 ? size : 1)) return block;\n",
          """std::atomic<int> g_live[5];  // KB in blocks of up to 64, 512, 4 K, 64 K and more; shelved ones count
std::atomic<int> g_odd[5];   // and the bytes short of a KB
std::atomic<void*> g_put_by{nullptr};

inline void count(size_t whole, int sign) {
    const int at = whole <= 64 ? 0 : whole <= 512 ? 1 : whole <= 4096 ? 2 : whole <= 65536 ? 3 : 4;
    if (at >= 3) { g_live[at].fetch_add(sign * static_cast<int>(whole >> 10), std::memory_order_relaxed); return; }
    const int odd = g_odd[at].fetch_add(sign * static_cast<int>(whole), std::memory_order_relaxed);
    if (odd > (1 << 28) || odd < -(1 << 28)) {
        g_odd[at].fetch_sub(odd & ~1023, std::memory_order_relaxed);
        g_live[at].fetch_add((odd & ~1023) / 1024, std::memory_order_relaxed);
    }
}

// Who asked for each block past 2 KB: its last word is a place in this table.
constexpr size_t kNamed = 2048, kAsked = 2000;
struct Holder {
    std::atomic<uintptr_t> who{0};
    std::atomic<int> bytes{0};
};
Holder g_holders[512];

inline uint32_t& last_word(void* block, size_t whole) {
    return *reinterpret_cast<uint32_t*>(static_cast<char*>(block) + whole - 2 * kHeader - 8);
}

void name_block(void* block, size_t whole, void* who) {
    const uintptr_t caller = reinterpret_cast<uintptr_t>(who);
    uint32_t at = static_cast<uint32_t>(caller >> 1) * 2654435761u >> 23;
    for (int tries = 0; tries < 512; ++tries, at = (at + 1) & 511) {
        uintptr_t there = g_holders[at].who.load(std::memory_order_relaxed);
        if (there == 0 && g_holders[at].who.compare_exchange_strong(there, caller)) there = caller;
        if (there != caller) continue;
        g_holders[at].bytes.fetch_add(static_cast<int>(whole), std::memory_order_relaxed);
        last_word(block, whole) = at;
        return;
    }
    last_word(block, whole) = 512;
}

inline void let_go(void* block) {
    const size_t whole = block_size(block);
    count(whole, -1);
    if (whole < kNamed) return;
    const uint32_t at = last_word(block, whole);
    if (at < 512) g_holders[at].bytes.fetch_sub(static_cast<int>(whole), std::memory_order_relaxed);
}

void* from_malloc(size_t size, void* who) {
    if (size >= kAsked) size += 16;  // and a mapped block ends a word sooner
    for (;;) {
        if (void* block = std::malloc(size != 0 ? size : 1)) {
            const size_t whole = block_size(block);
            count(whole, 1);
            if (whole >= kNamed) name_block(block, whole, who);
            return block;
        }
        if (void* spare = g_put_by.exchange(nullptr)) {
            std::free(spare);
            continue;
        }
"""),
         ("    std::free(block);\n}\n\nvoid* operator new[]", "    let_go(block);\n    std::free(block);\n}\n\nvoid* operator new[]"),
         ("    return from_malloc(size);\n", "    return from_malloc(size, __builtin_return_address(0));\n"),
         ("void* operator new[](size_t size) { return operator new(size); }",
          "void* operator new[](size_t size) {\n    return size >= kAsked ? from_malloc(size, __builtin_return_address(0)) : operator new(size);\n}"),
         ("/// From here on the calling thread has the shelves.",
          """/// The memory put by, taken (again) if it is not there. False: it had been used, or cannot be had.
bool tl_put_memory_by() {
    if (g_put_by.load() != nullptr) return true;
    g_put_by.store(std::malloc(3u << 20));
    return false;
}

/// The callers that hold the most in blocks past 2 KB: up to `most` of them, the largest first.
int tl_large_holders(uintptr_t who[], int bytes[], int most) {
    int n = 0;
    for (const Holder& holder : g_holders) {
        const int held = holder.bytes.load(std::memory_order_relaxed);
        if (held <= 0 || (n == most && held <= bytes[n - 1])) continue;
        int at = n < most ? n++ : n - 1;
        for (; at > 0 && bytes[at - 1] < held; --at) {
            bytes[at] = bytes[at - 1];
            who[at] = who[at - 1];
        }
        bytes[at] = held;
        who[at] = holder.who.load(std::memory_order_relaxed);
    }
    return n;
}

/// The MB in blocks of up to 64 bytes, 512, 4 K, 64 K, and in larger ones.
void tl_live_blocks(float mb[5]) {
    for (int i = 0; i < 5; ++i)
        mb[i] = (static_cast<float>(g_live[i].load()) + static_cast<float>(g_odd[i].load()) / 1024.0f) / 1024.0f;
}

/// From here on the calling thread has the shelves."""),
         ("#include <cstddef>\n", "#include <atomic>\n#include <cstddef>\n"))

# 5. The log's line a minute, with the sounds and the machines; short of memory, every idle sound goes.
p = root / "src/render/renderer_world.cpp"
s = p.read_text(encoding="utf-8")
if '                if (windows % 12 == 0) log_memory("in play");\n' in s:  # build 28's
    p.write_text(s.replace('                if (windows % 12 == 0) log_memory("in play");\n', ""), encoding="utf-8")
edit("src/render/renderer_world.cpp",
     ("                            static_cast<double>(seconds), frames);\n                m.log_scene_census(\"\");\n",
      """                            static_cast<double>(seconds), frames);
                if (windows % 12 == 0) {
                    log_memory("in play");
                    size_t ended = 0;
                    for (const auto& machine : m.nested_scripts) ended += machine.retired ? 1 : 0;
                    TL_LOG_INFO("memory of it: %u sound(s) %.1f MB; %u machine(s), %u ended",
                                static_cast<unsigned>(m.samples.size()),
                                static_cast<double>(m.trim_samples(12u << 20)) / 1048576.0,
                                static_cast<unsigned>(m.nested_scripts.size()), static_cast<unsigned>(ended));
#if defined(TL_PLATFORM_VITA)
                    float mb[5];
                    tl_live_blocks(mb);
                    TL_LOG_INFO("memory by block: to 64 B %.1f MB, 512 B %.1f, 4 KB %.1f, 64 KB %.1f, larger %.1f",
                                static_cast<double>(mb[0]), static_cast<double>(mb[1]), static_cast<double>(mb[2]),
                                static_cast<double>(mb[3]), static_cast<double>(mb[4]));
                    uintptr_t who[16];
                    int bytes[16];
                    const int holders = tl_large_holders(who, bytes, 16);
                    std::string line;
                    for (int i = 0; i < holders; ++i) {
                        char one[40];
                        std::snprintf(one, sizeof one, " %x:%d", static_cast<unsigned>(who[i]), bytes[i] / 1024);
                        line += one;
                    }
                    TL_LOG_INFO("memory held (KB, this function at %x):%s",
                                static_cast<unsigned>(reinterpret_cast<uintptr_t>(&tl_live_blocks)), line.c_str());
#endif
                }
#if defined(TL_PLATFORM_VITA)
                if (!tl_put_memory_by()) {
                    static bool first = true;
                    if (!first) {
                        TL_LOG_WARN("memory ran out and what was put by was used; sounds let go");
                        m.trim_samples(0);
                    }
                    first = false;
                }
#endif
                m.log_scene_census("");
"""))
s = (root / "src/render/renderer_world.cpp").read_text(encoding="utf-8")
if "tl_put_memory_by();" not in s.split("namespace")[0]:
    at = s.index("namespace")
    s = s[:at] + "#if defined(TL_PLATFORM_VITA)\nbool tl_put_memory_by();  // platform_alloc.cpp\nvoid tl_live_blocks(float mb[5]);\nint tl_large_holders(uintptr_t who[], int bytes[], int most);\n#endif\n\n" + s[at:]
    (root / "src/render/renderer_world.cpp").write_text(s, encoding="utf-8")

# 6. Three releases of one spawner took 1.1 s each and nothing says at what: the steps, timed.
steps = [("    world_.script.mark_dropped(made.id);\n    world_.spawner_units", "added"),
         ("    const int minion_level = level > 0 ? level", "create skills"),
         ("    const ogre::Vector3 place =\n        settled(world_.character_to_ground(at, world_.stats_for_unit(name).radius));\n    if (place != at) {", "minions"),
         ("    std::vector<tl::core::ScriptEvent> range_events;\n    const bool entrance", "ground"),
         ("    if (entrance) {\n        // The animation first", "range"),
         ("    if (release.target_player) world_.script.hunt_player", "entrance sound"),
         ("    world_.apply_spawn_level(made.id);\n    if (!release.give_loot)", "hunt"),
         ("    // `DESTROY BODY` (`CUnitSpawner", "level"),
         ("    if (entrance && world_.view_begin_spawn_entrance", "effects"),
         ("    world_.ensure_prop_index();\n    const bool prop", "entrance")]
edit("src/core/world_spawners.cpp",
     ("    const ogre::Vector3 forward = facing * ogre::Vector3::UNIT_Z;\n    world_.script.add_spawned_unit(made.id",
      """    auto step_at = std::chrono::steady_clock::now();
    const auto timed = [&](const char* step) {
        const auto now = std::chrono::steady_clock::now();
        const float ms = std::chrono::duration<float, std::milli>(now - step_at).count();
        step_at = now;
        if (ms > 40.0f) TL_LOG_WARN("spawner: slow at '%s', %.0f ms", step, static_cast<double>(ms));
    };
    const ogre::Vector3 forward = facing * ogre::Vector3::UNIT_Z;
    world_.script.add_spawned_unit(made.id"""),
     *[(old, f'    timed("{name}");\n' + old) for old, name in steps])
s = (root / "src/core/world_spawners.cpp").read_text(encoding="utf-8")
if "#include <chrono>" not in s:
    at = s.index("#include")
    (root / "src/core/world_spawners.cpp").write_text(s[:at] + "#include <chrono>\n" + s[at:], encoding="utf-8")
print("memory: sounds within 12 MB, ended skills emptied, bodies' effects taken down")
