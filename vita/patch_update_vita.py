#!/usr/bin/env python3
"""The level's update: work done over for every monster on the floor. Run after the other patchers; safe to re-run.

usage: patch_update_vita.py <checkout>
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

# 1. Every unit with a skill, near or far, had the hero's skills and stats worked out again each frame, a tenth of the
# update. Once a frame does; a unit with nothing on it is then left alone unless the hero's stats have changed.
edit("src/core/script.h",
     ("        bool create_fired = false;\n    };\n    /// What a placed unit's skills ask",
      "        bool create_fired = false;\n        /// World::prepare_unit_cast() has been through it (PS Vita).\n        bool prepared = false;\n"
      "    };\n    /// What a placed unit's skills ask"))
edit("src/render/renderer_impl.h",
     ("    void dress_player(bool force = false) override;\n", "    void dress_player(bool force = false) override;\n"
      "    /// PS Vita: the hero's stats as the idle units' effect managers last had them, and whether\n"
      "    /// they are the same this frame (step_unit_skills()).\n"
      "    tl::core::EffectOwner idle_units_owner;\n    bool idle_units_current = false;\n"))
edit("src/render/renderer_unit_skills.cpp",
     ("    for (const MachineView& view : machines()) {\n        tl::core::LevelScript* const owner = view.script;\n"
      "        for (int64_t node : owner->casting_units()) step_unit_skill_manager(*owner, node, delta);\n    }\n",
      """#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    refresh_skill_effects();
    {
        const tl::core::EffectOwner& now = skill_effects.owner;
        const tl::core::EffectOwner& then = idle_units_owner;
        idle_units_current = then.present && now.present && now.strength == then.strength &&
                             now.dexterity == then.dexterity && now.defense == then.defense &&
                             now.magic == then.magic && now.level == then.level;
        idle_units_owner = now;
    }
#endif
    for (const MachineView& view : machines()) {
        tl::core::LevelScript* const owner = view.script;
        for (int64_t node : owner->casting_units()) step_unit_skill_manager(*owner, node, delta);
    }
"""),
     ("        prepare_unit_cast(*owner, node);\n        k->runner.update(delta, tl::core::SkillCastContext{}, lookup);\n",
      """#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
        const tl::core::EffectManager* const held =
            idle_units_current && k->prepared ? owner->unit_effects(node) : nullptr;
        if (held == nullptr || !held->wpd_idle()) {
            prepare_unit_cast(*owner, node);
            k->prepared = true;
        }
#else
        prepare_unit_cast(*owner, node);
#endif
        k->runner.update(delta, tl::core::SkillCastContext{}, lookup);
"""))

# 2. Small blocks of memory from a shelf (platform_alloc.cpp).
edit("src/main.cpp",
     ("    tl::core::start_profiler();\n", """    tl::core::start_profiler();
#if defined(TL_PLATFORM_VITA)
    if (!tl_shelve_small_blocks()) TL_LOG_WARN("small blocks: not laid out as expected, no shelves");
#endif
"""))
s = (root / "src/main.cpp").read_text(encoding="utf-8")
if "bool tl_shelve_small_blocks();" not in s:
    i = s.index("#include "); s = s[:i] + "bool tl_shelve_small_blocks();  // platform/vita/platform_alloc.cpp\n" + s[i:]
    (root / "src/main.cpp").write_text(s, encoding="utf-8")
print("update: idle casters left alone, small blocks shelved")
