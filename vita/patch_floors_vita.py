#!/usr/bin/env python3
"""The big floors (the mines' fifth: 13 fps, 8260 objects, 468 small scripts, 212 of 224 MB in use): questions that were put
to every script of the level, many times a frame, and memory held for nothing. Run after patch_gold_vita.py; safe to re-run.
TL_FLOOR_CHECK=1 asks the old way as well and logs any difference.

usage: patch_floors_vita.py <checkout>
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

# 1. Which script runs a character: a table, made again when a script gains or loses one, instead of asking all of them (the
# player's target was looked for that way once for each running script, 171 x 468 questions a frame).
edit("src/core/script.h",
     ("    /// Whether `id` is one of this machine's characters.\n    bool has_character(int64_t id) const { return character(id) != nullptr; }\n",
      """    /// Whether `id` is one of this machine's characters.
    bool has_character(int64_t id) const { return character(id) != nullptr; }
    /// PORT: goes up whenever any machine gains or loses a character.
    static unsigned& characters_changed() {
        static unsigned count = 0;
        return count;
    }
    /// PORT: this machine's characters' ids, in the map's order.
    template <typename Take>
    void each_character_id(Take take) const {
        for (const auto& entry : characters_) take(entry.first);
    }
"""))
edit("src/core/script.cpp", ("    characters_.clear();\n", "    characters_.clear();\n    ++characters_changed();\n"))
edit("src/core/script_units.cpp",
     ("    characters_.erase(id);\n", "    characters_.erase(id);\n    ++characters_changed();\n"),
     ("    Character& character = characters_[o.id] = std::move(fresh);\n",
      "    ++characters_changed();\n    Character& character = characters_[o.id] = std::move(fresh);\n"))
edit("src/core/world_state.h",
     ("    std::unordered_map<const tl::core::LevelScript*, size_t> nodes_of_memo;\n",
      """    std::unordered_map<const tl::core::LevelScript*, size_t> nodes_of_memo;
    /// PORT: the machine that runs a character: -1 the level's own, else the index of the first in
    /// `nested_scripts`; `more` when another has one of the same id.
    struct CharacterPlace {
        int machine = -1;
        bool more = false;
    };
    mutable std::unordered_map<int64_t, CharacterPlace> character_places;
    mutable unsigned character_places_made = 0;
    mutable size_t character_places_of = static_cast<size_t>(-1);
"""))
edit("src/core/world.h",
     ("    tl::core::LevelScript* script_owning(int64_t node);\n",
      "    tl::core::LevelScript* script_owning(int64_t node);\n    tl::core::LevelScript* search_script_owning(int64_t node);\n    /// PORT: where a character is run, null for a node that is none.\n    const CharacterPlace* character_place(int64_t node) const;\n"))
edit("src/core/world_world.cpp",
     ("#include <cmath>\n", "#include <cmath>\n#include <cstdlib>\n"),
     ("""tl::core::LevelScript* World::script_owning(int64_t node) {
    float hp = 0.0f;
    float max = 0.0f;
""", """const World::CharacterPlace* World::character_place(int64_t node) const {
    const unsigned now = tl::core::LevelScript::characters_changed();
    if (character_places_made != now || character_places_of != nested_scripts.size()) {
        character_places.clear();
        const auto take = [this](const tl::core::LevelScript& from, int machine) {
            from.each_character_id([this, machine](int64_t id) {
                const auto put = character_places.emplace(id, CharacterPlace{machine, false});
                if (!put.second) put.first->second.more = true;
            });
        };
        take(script, -1);
        int index = 0;
        for (const NestedScript& machine : nested_scripts) {
            if (!machine.retired && machine.script.has_characters()) take(machine.script, index);
            ++index;
        }
        character_places_made = now;
        character_places_of = nested_scripts.size();
    }
    const auto found = character_places.find(node);
    return found != character_places.end() ? &found->second : nullptr;
}

tl::core::LevelScript* World::script_owning(int64_t node) {
    static const bool check = std::getenv("TL_FLOOR_CHECK") != nullptr;
    const CharacterPlace* const place = character_place(node);
    tl::core::LevelScript* const kept =
        place == nullptr       ? nullptr
        : place->machine < 0 ? &script
                             : &nested_scripts[static_cast<size_t>(place->machine)].script;
    if (!check) return kept;
    tl::core::LevelScript* const searched = search_script_owning(node);
    static unsigned asked = 0;
    if (++asked % 20000 == 1) TL_LOG_INFO("floor check: script_owning asked");
    if (searched != kept) TL_LOG_ERROR("floor check: script_owning differs");
    return searched;
}

tl::core::LevelScript* World::search_script_owning(int64_t node) {
    float hp = 0.0f;
    float max = 0.0f;
"""),
     ("""    if (node != 0) {
        if (const auto side = script.unit_side(node)) return *side;
""", """    const CharacterPlace* const place = node != 0 ? character_place(node) : nullptr;
    if (node != 0 && place == nullptr) return stats.alignment;
    if (place != nullptr && place->machine >= 0 && !place->more) {
        const auto side = nested_scripts[static_cast<size_t>(place->machine)].script.unit_side(node);
        return side ? *side : stats.alignment;
    }
    if (node != 0) {
        if (const auto side = script.unit_side(node)) return *side;
"""),
     ("""    if (node == 0) return false;
    if (script.unit_is_player_pet(node)) return true;
""", """    if (node == 0) return false;
    const CharacterPlace* const place = character_place(node);
    if (place == nullptr) return false;
    if (place->machine >= 0 && !place->more)
        return nested_scripts[static_cast<size_t>(place->machine)].script.unit_is_player_pet(node);
    if (script.unit_is_player_pet(node)) return true;
    if (!place->more) return false;
"""))
edit("src/core/world_player.cpp",
     ("""    if (node == 0) return true;
    for (const NestedScript& machine : nested_scripts) {
        if (!machine.script.has_character(node)) continue;
""", """    if (node == 0) return true;
    const CharacterPlace* const place = character_place(node);
    const size_t from = place != nullptr && place->machine > 0 ? static_cast<size_t>(place->machine) : 0;
    const size_t end = place == nullptr || (place->machine < 0 && !place->more) ? 0
                       : place->more ? nested_scripts.size()
                                     : from + 1;
    for (size_t i = from; i < end; ++i) {
        const NestedScript& machine = nested_scripts[i];
        if (!machine.script.has_character(node)) continue;
"""))

# 2. The script a linked one hangs from: remembered.
edit("src/core/world_nested.h",
     ("    const NodeMap* owner_nodes = nullptr;\n",
      "    const NodeMap* owner_nodes = nullptr;\n    mutable size_t owner_at = 0;  ///< PORT: where that file's machine was last found\n"))
edit("src/core/world_spawners.cpp",
     ("    for (const NestedScript& parent : nested_scripts) {\n        if (&parent.nodes == machine.owner_nodes) return parent.script.node_enabled(machine.owner);\n    }\n",
      """    if (machine.owner_at >= nested_scripts.size() ||
        &nested_scripts[machine.owner_at].nodes != machine.owner_nodes) {
        size_t at = 0;
        while (at < nested_scripts.size() && &nested_scripts[at].nodes != machine.owner_nodes) ++at;
        if (at == nested_scripts.size()) return true;
        machine.owner_at = at;
    }
    return nested_scripts[machine.owner_at].script.node_enabled(machine.owner);
"""),
     ("    return nested_scripts[machine.owner_at].script.node_enabled(machine.owner);\n    return true;\n",
      "    return nested_scripts[machine.owner_at].script.node_enabled(machine.owner);\n"))

# 3. What the player can pick up or use: a line of sight was traced through the level to every barrel and chest on the whole
# floor each frame. second_pick() takes nothing farther than 3.8.
edit("src/render/renderer_items.cpp",
     ("""            const auto add = [&](const Ogre::Vector3& at, bool fishing_hole, const Source& source) {
""", """            const auto too_far = [&here](float x, float z) {
                return (x - here.x) * (x - here.x) + (z - here.z) * (z - here.z) > 4.5f * 4.5f;
            };
            const auto add = [&](const Ogre::Vector3& at, bool fishing_hole, const Source& source) {
                if (too_far(at.x, at.z)) return;
"""),
     ("""                    const int64_t key = instance_key(view.id, machine);
                    if (!view.armed) continue;
""", """                    if (too_far(view.at.x, view.at.z)) continue;
                    const int64_t key = instance_key(view.id, machine);
                    if (!view.armed) continue;
"""),
     # 4. Only the units whose effects bring a look of their own.
     ("""            const tl::core::EffectManager* effects = view.script->unit_effects(node);
            const SceneUnit* drawn = scene_unit_of(view.script, node);
""", """            const tl::core::EffectManager* effects = view.script->unit_effects(node);
            if (effects == nullptr || effects->themes().empty()) continue;
            const SceneUnit* drawn = scene_unit_of(view.script, node);
"""))

# A unit's weapon trails and what it holds: is it still placed? One list a frame, not all the units for each.
edit("src/render/renderer_weapon_trail.cpp",
     ("""    const auto placed = [this](Ogre::Entity* entity) {
        return std::any_of(scene_units.begin(), scene_units.end(),
                           [entity](const auto& e) { return e.second.entity == entity; });
    };
""", """    static std::vector<const Ogre::Entity*> here;
    here.clear();
    for (const auto& entry : scene_units) here.push_back(entry.second.entity);
    std::sort(here.begin(), here.end());
    const auto placed = [](const Ogre::Entity* entity) {
        return std::binary_search(here.begin(), here.end(), entity);
    };
"""))

# 5. Memory. A script's objects: the room left over from adding them one by one. A monster's bag: 50 empty places, which
# nothing fills after it is made (what it wears is in the places before them).
edit("src/core/script.cpp",
     ("#endif\n    build_update_order();\n}\n", "#endif\n    objects_.shrink_to_fit();\n    build_update_order();\n}\n"))
edit("src/core/inventory.h",
     ("    size_t item_capacity() const { return capacity_; }\n",
      "    size_t item_capacity() const { return capacity_; }\n    /// PORT: a monster's, once it is dressed: the empty places at the end of its bag given back.\n    void trim_bag();\n"))
edit("src/core/inventory.cpp",
     ("// PORT: the port's inventory laid out, a pane after the last.\n",
      """void Inventory::trim_bag() {
    size_t keep = slots_.size();
    while (keep > kFixedSlotCount && slots_[keep - 1].count <= 0) --keep;
    if (keep == slots_.size() || panes_.size() > 1) return;
    std::vector<InventorySlot> kept;
    kept.reserve(keep);
    for (size_t i = 0; i < keep; ++i) kept.push_back(std::move(slots_[i]));
    slots_.swap(kept);
}

// PORT: the port's inventory laid out, a pane after the last.
"""))
edit("src/core/script_units.cpp",
     ("                                                 unit_equipment_.roll, unit_equipment_.enchant);\n",
      "                                                 unit_equipment_.roll, unit_equipment_.enchant);\n        made.inventory->trim_bag();\n"))
print("floors: ok")
