// PORT: the game data that is the same on every level, taken over from the world of the last one.
#pragma once

#include "core/world.h"

#include <utility>

namespace tl::core {

// Each group with the flag that says it was read. Nothing in them points outside the groups.
#define TL_KEPT_TABLES(X)                                                                       \
    X(skills) X(skill_files_loaded)                                                             \
    X(player_skill_files) X(player_skill_files_loaded)                                          \
    X(effect_types) X(unit_types) X(unit_types_loaded) X(affixes) X(item_sets) X(effect_data_loaded) \
    X(monster_files) X(monster_files_loaded) X(prop_files) X(prop_files_loaded)                 \
    X(sound_info) X(sound_files_loaded) X(samples)                                              \
    X(tileset) X(tileset_collision) X(tileset_render_phase) X(tileset_known)                    \
    X(tileset_default_guid) X(tileset_loaded)                                                   \
    X(items) X(master_unit_by_guid) X(master_guid_by_unit) X(items_loaded)                      \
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
