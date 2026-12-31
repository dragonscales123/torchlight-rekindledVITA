#!/usr/bin/env python3
"""Work that grew with the size of the level (18 fps on the mines' fourth floor, 5900 objects; later floors have 9000),
and the monsters that only another one's loot brings. Run after patch_memory_vita.py; safe to re-run.

usage: patch_walks_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new, *count in pairs:
        if new in s: continue
        n = count[0] if count else 1
        if s.count(old) != n: sys.exit(f"{path}: expected {n} match(es), got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

# 1. Placed effects whose systems are gone were looked for every frame: all the level's ids copied, sorted and asked for.
# Nothing reads a dead one, so now and then does.
edit("src/render/renderer_effects.cpp",
     ("    if (placed_particles.size() < 256) return;\n",
      "    if (placed_particles.size() < 256) return;\n    static unsigned frames = 0;\n    if (++frames % 32 != 0) return;\n"))
# 2. Whether a stopped effect has died out: every sixteenth frame, and those that have taken down together. Each such call
# moves the whole list of systems and its four indexes.
edit("src/core/world_missiles.cpp",
     ("    std::vector<size_t> due_at;\n    for (size_t i = 0; i < transient_particles.size(); ++i) {\n",
      "    std::vector<size_t> due_at;\n    static unsigned frames = 0;\n    const bool ask_stopped = ++frames % 16 == 0;\n    for (size_t i = 0; i < transient_particles.size(); ++i) {\n"),
     ("        if (transient.left > 0.0f) continue;\n        // `CParticle::Stop(false)`",
      "        if (transient.left > 0.0f) continue;\n        if (transient.stopped && !ask_stopped) continue;\n        // `CParticle::Stop(false)`"))
# 3. A unit's worn effects follow its bones: the bone by number once found, not by name in a map; a node only when its bone
# has moved (each made the scene graph work it out again); not for a unit that is not shown.
edit("src/core/world_state.h",
     ("            Ogre::SceneNode* tag = nullptr;\n            bool configured = false;\n",
      "            Ogre::SceneNode* tag = nullptr;\n            bool configured = false;\n            int bone_at = -1;  ///< PORT: the bone's handle, checked by name before use\n"))
edit("src/render/renderer_items.cpp",
     ("""        if (drawn.tag == nullptr || !skeleton->hasBone(trigger.bone)) continue;
        Ogre::Bone* bone = skeleton->getBone(trigger.bone);
        if (trigger.attaches) {
            drawn.tag->setPosition(bone->_getDerivedPosition());
            if (!trigger.follows) drawn.tag->setOrientation(bone->_getDerivedOrientation());
        } else if (trigger.follows) {
            drawn.tag->setPosition(unit_node->_getFullTransform() * bone->_getDerivedPosition());
        }
""", """        if (drawn.tag == nullptr) continue;
        Ogre::Bone* bone = nullptr;
        if (drawn.bone_at >= 0 && drawn.bone_at < static_cast<int>(skeleton->getNumBones())) {
            bone = skeleton->getBone(static_cast<unsigned short>(drawn.bone_at));
            if (bone->getName() != trigger.bone) bone = nullptr;
        }
        if (bone == nullptr) {
            if (!skeleton->hasBone(trigger.bone)) continue;
            bone = skeleton->getBone(trigger.bone);
            drawn.bone_at = bone->getHandle();
        }
        if (trigger.attaches) {
            const Ogre::Vector3& at = bone->_getDerivedPosition();
            if (drawn.tag->getPosition() != at) drawn.tag->setPosition(at);
            if (!trigger.follows) {
                const Ogre::Quaternion& turn = bone->_getDerivedOrientation();
                if (drawn.tag->getOrientation() != turn) drawn.tag->setOrientation(turn);
            }
        } else if (trigger.follows) {
            const Ogre::Vector3 at = unit_node->_getFullTransform() * bone->_getDerivedPosition();
            if (drawn.tag->getPosition() != at) drawn.tag->setPosition(at);
        }
"""),
     ("            update_theme_particle_positions(su.themes, su.entity);\n",
      "            if (su.themes.shown) update_theme_particle_positions(su.themes, su.entity);\n"))
s = (root / "src/render/renderer_items.cpp").read_text(encoding="utf-8")
if s.count("update_theme_particle_positions(su.themes, su.entity);") != s.count("if (su.themes.shown) update_theme_particle_positions(su.themes, su.entity);"):
    import re
    s = re.sub(r"(?<!shown\) )update_theme_particle_positions\(su\.themes, su\.entity\);", "if (su.themes.shown) update_theme_particle_positions(su.themes, su.entity);", s)
    (root / "src/render/renderer_items.cpp").write_text(s, encoding="utf-8")
# 4. The units' entities, made into a hash set every frame: a sorted list that keeps its memory.
edit("src/render/renderer_world.cpp",
     ("    static std::unordered_set<const Ogre::Entity*> wpc_live;\n", "    static std::vector<const Ogre::Entity*> wpc_live;\n"),
     ("        for (const auto& e : scene_units) wpc_live.insert(e.second.entity);\n",
      "        for (const auto& e : scene_units) wpc_live.push_back(e.second.entity);\n        std::sort(wpc_live.begin(), wpc_live.end());\n"),
     ("            live = wpc_live.count(held.entity) != 0;\n", "            live = std::binary_search(wpc_live.begin(), wpc_live.end(), held.entity);\n"))
# 4b. The effects of a unit that is not shown (health coming back, a poison running out): every fourth frame, by the time
# of four.
edit("src/core/world_unit_effects.cpp",
     ("    const tl::core::UnitTheme* stun_theme = nullptr;\n    bool stun_known = false;\n    for (const MachineView& view : machines()) {\n",
      """    const tl::core::UnitTheme* stun_theme = nullptr;
    bool stun_known = false;
    static unsigned frame = 0;
    static float last[4] = {};
    const float shown_dt = dt;
    last[++frame % 4] = dt;
    const float hidden_dt = last[0] + last[1] + last[2] + last[3];
    for (const MachineView& view : machines()) {
"""),
     ("            if (wpd_prof) ++prof.tick_units;\n", """            if (machine->unit_visible(node) == 0) {
                if ((static_cast<unsigned>(node) + frame) % 4 != 0) continue;
                dt = hidden_dt;
            } else {
                dt = shown_dt;
            }
            if (wpd_prof) ++prof.tick_units;
"""))
# 5. Monsters in another's loot (three skeletons where an archer falls: 0.52 s) are read with the level, as a spawner's are.
edit("src/render/renderer_diagnostics.cpp",
     ('        if (variants && std::getenv("TL_WQC_STEP_OFF") == nullptr) {\n            warm_self->gpu_skinning.step(scene);\n', """        try {
            const auto await_unit = [&](const std::string& unit) {
                for (const auto& placed : warm_self->scene_units)
                    if (lowered(placed.first) == unit) return;
                const std::string mesh = warm_self->unit_mesh_path(unit);
                if (mesh.empty()) return;
                awaited[unit] = warm_self->view_spawn_unit_model(
                    unit, mesh, -4000000 - static_cast<int64_t>(awaited.size()),
                    tl::core::ogre::Vector3(0.0f, -5000.0f, 0.0f), tl::core::ogre::Quaternion::IDENTITY, 1.0f, false);
                (void)warm_self->unit_catalog(mesh);
                (void)warm_self->animation_set_for(mesh);
                const tl::core::UnitStats& stats = warm_self->stats_for_unit(unit);
                (void)warm_self->manifest_for(stats.mesh);
                if (stats.spawn_anim.empty()) return;
                const std::string dir = dir_of_asset(mesh);
                for (const std::string& stem : archive_animation_stems_matching(dir, stats.spawn_anim)) {
                    const std::string path = archive_path_in_dir(stem + ".SKELETON", dir);
                    if (!path.empty()) Ogre::SkeletonManager::getSingleton().load(path, kGameGroup);
                }
            };
            if (!warm_self->loot_tables_built) {
                warm_self->loot_tables_built = true;
                warm_self->build_spawn_context(warm_self->loot_tables, /*items_by_type=*/true);
            }
            std::set<const tl::core::SpawnClass*> asked;
            std::set<std::string> in_loot;
            const std::function<void(const tl::core::SpawnClass*)> look = [&](const tl::core::SpawnClass* loot) {
                if (loot == nullptr || !asked.insert(loot).second) return;
                for (const auto& entry : loot->entries()) {
                    if (entry.data == nullptr) continue;
                    look(entry.data->sub_class());
                    if (entry.data->units().size() > 8) continue;  // a whole type of item
                    for (const auto& held : entry.data->units())
                        if (warm_self->monster_files.count(lowered(held.name)) != 0) in_loot.insert(lowered(held.name));
                }
            };
            if (warm_self->loot_tables.context.get_spawn_class) {
                for (const auto& placed : warm_self->scene_units) {
                    if (placed.second.node == 0) continue;
                    const std::string& loot = warm_self->stats_for_unit(placed.first).treasure_class;
                    if (!loot.empty()) look(warm_self->loot_tables.context.get_spawn_class(loot));
                }
            }
            for (const std::string& unit : in_loot)
                if (awaited.size() < 8 && awaited.count(unit) == 0) await_unit(unit);
            if (!in_loot.empty())
                TL_LOG_INFO("level warm-up: %u monster(s) in others' loot, '%s' first", static_cast<unsigned>(in_loot.size()),
                            in_loot.begin()->c_str());
        } catch (const std::exception& e) {
            TL_LOG_WARN("level warm-up: a monster in loot (%s)", e.what());
        }
        if (variants && std::getenv("TL_WQC_STEP_OFF") == nullptr) {
            warm_self->gpu_skinning.step(scene);
"""))
p = root / "src/render/renderer_diagnostics.cpp"; s = p.read_text(encoding="utf-8")
for inc in ("#include <functional>\n", "#include <set>\n"):
    if inc not in s: at = s.index("#include <Ogre"); s = s[:at] + inc + s[at:]
p.write_text(s, encoding="utf-8")
# 6. For the log: a decision of the AI that took over 40 ms (0.24 s once, not explained), and the update's parts by name.
edit("src/core/script_units.cpp",
     ("        force ? std::nullopt : std::optional<SectionScope>(std::in_place, Section::Ai);\n", """        force ? std::nullopt : std::optional<SectionScope>(std::in_place, Section::Ai);
    struct Slow {
        const Object& o;
        const int was;
        const std::chrono::steady_clock::time_point start = std::chrono::steady_clock::now();
        ~Slow() {
            const auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - start).count();
            if (ms > 40) TL_LOG_INFO("ai: slow, %d ms: '%s' from state %d to %d", static_cast<int>(ms), o.unit.c_str(), was, static_cast<int>(o.ai));
        }
    };
    const Slow slow{o, static_cast<int>(o.ai)};
"""))
s = (root / "src/core/script_units.cpp").read_text(encoding="utf-8")
if "#include <chrono>" not in s:
    at = s.index("#include <"); (root / "src/core/script_units.cpp").write_text(s[:at] + "#include <chrono>\n" + s[at:], encoding="utf-8")
edit("src/core/wpc_r3_switch.h",
     ('        const char* v = std::getenv("TL_WPC_PROF");\n', '#if defined(TL_PLATFORM_VITA)\n        return true;\n#endif\n        const char* v = std::getenv("TL_WPC_PROF");\n'))
print("walks: less work for what is far away")
