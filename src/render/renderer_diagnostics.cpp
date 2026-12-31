// The renderer's diagnostics: timing windows, long frames and the scene, for the log.
#include "core/platform.h"
#include "core/section_profile.h"
#include "render/gl_thread.h"
#include "render/renderer_impl.h"
#include "render/skinned_entities.h"

#include <functional>
#include <OgreEntity.h>
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include <OgreMaterialManager.h>
#include <OgrePass.h>
#include <OgreSceneManager.h>
#include <OgreSkeletonManager.h>
#include <OgreSubEntity.h>
#include <OgreTechnique.h>
#include <OgreTlHitch.h>
#include "core/audio.h"
#include <atomic>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <set>
#include <thread>
#include <unordered_set>
#include <OgreShaderGenerator.h>
namespace Ogre { class GpuProgram; }
extern "C" __attribute__((weak)) void ogre_tl_warm_link(Ogre::GpuProgram* vp, Ogre::GpuProgram* fp);
extern "C" __attribute__((weak)) void tl_arkos_hold_level_start();
namespace {
// TL wqc: OGRE decides an entity's skinning (GPU or CPU) the first time it is asked after a
// material is set, from the shaders the materials hold then, and keeps that answer
// (Entity::isHardwareAnimationEnabled, per scheme) until a material is set again. A GPU
// hand-over marks the materials and RTSS rewrites their shaders only at the next frame's
// validateScheme; the warm-up asks before that (gpu_skin(), the materials' techniques), so
// the answer was the old shaders': CPU. The entity stayed on the CPU while its materials got
// skinning shaders, drawn on vertex data without blend weights: the hero gone but for his
// weapon. So: the skeletal entities' shaders written now (validate), then OGRE's answer
// dropped (a material set again) so it is taken afresh from the shaders they will draw with.
void tl_wqc_settle_skinning(Ogre::SceneManager* scene, bool validate) {
    auto* generator = Ogre::RTShader::ShaderGenerator::getSingletonPtr();
    for (const auto& entry : scene->getMovableObjects("Entity")) {
        auto* entity = static_cast<Ogre::Entity*>(entry.second);
        if (!entity->hasSkeleton() || entity->getNumSubEntities() == 0) continue;
        if (validate && generator != nullptr) {
            for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
                const Ogre::MaterialPtr& material = entity->getSubEntity(i)->getMaterial();
                if (material) generator->validateMaterial(Ogre::MSN_SHADERGEN, *material);
            }
        }
        Ogre::SubEntity* first = entity->getSubEntity(0);
        first->setMaterial(first->getMaterial());
    }
}
}  // namespace
#endif

#include <map>
#include <string>
#include <vector>

namespace tl::core { void save_animation_sets(); }
namespace tl::render {

// PORT: diagnostics, the end of a timing window: glthread's waits, the shaders made, and
// where the driver waited on the GPU. Each is taken every window, so the next starts empty.
void Renderer::Impl::log_driver_costs(bool print, unsigned frames) {
    const double n = frames > 0 ? static_cast<double>(frames) : 1.0;
    tl::render::GlThread::Costs gl_costs;
    const bool have_gl_costs = tl::render::GlThread::take_costs(gl_costs);
    tl::render::GlThread::ShaderCosts shader_costs;
    const bool new_shaders = tl::render::GlThread::take_shader_costs(shader_costs) &&
                             (shader_costs.compiles > 0 || shader_costs.links > 0);
    tl::core::GpuWaitTimes waits_game;
    tl::core::GpuWaitTimes waits_others;
    const bool have_waits = tl::core::gpu_wait_times(waits_game, waits_others);
    if (!print) {
        if (!new_shaders) return;
        TL_LOG_INFO(
            "  shaders in the load and the first window: %u compiled in %.1f ms (worst "
            "%.1f), %u linked in %.1f ms (worst %.1f)",
            shader_costs.compiles, shader_costs.compile_ms, shader_costs.worst_compile_ms,
            shader_costs.links, shader_costs.link_ms, shader_costs.worst_link_ms);
        return;
    }
    // What glthread made the game's thread wait for, a frame, and the large uploads it
    // queued as copies.
    if (have_gl_costs) {
        TL_LOG_INFO(
            "  gl thread: %.1f syncs (%.2f ms) and %.2f ms waiting on a full queue a "
            "frame; "
            "%.1f large uploads (%.0f KiB) queued as copies; syncs by call: %s",
            static_cast<double>(gl_costs.syncs) / n, gl_costs.sync_ms / n, gl_costs.full_ms / n,
            static_cast<double>(gl_costs.heap_uploads) / n, gl_costs.heap_kib / n,
            gl_costs.by_call.empty() ? "none" : gl_costs.by_call.c_str());
    }
    // New shaders over the window, and what they cost the game's
    // thread in all (not a frame): the compile-once question.
    if (new_shaders) {
        TL_LOG_INFO(
            "  shaders: %u compiled in %.1f ms (worst %.1f), %u linked in %.1f ms "
            "(worst %.1f), on the game's thread",
            shader_costs.compiles, shader_costs.compile_ms, shader_costs.worst_compile_ms,
            shader_costs.links, shader_costs.link_ms, shader_costs.worst_link_ms);
    }
    // Where the driver waited on the GPU, a frame: on the game's thread
    // and on the others (glthread's worker), by call.
    if (have_waits) {
        for (int who = 0; who < 2; ++who) {
            const tl::core::GpuWaitTimes& w = who == 0 ? waits_game : waits_others;
            char line[480];
            int used = std::snprintf(
                line, sizeof line, "  gpu waits, %s:", who == 0 ? "game thread" : "other threads");
            for (int kind = 0;
                 kind < tl::core::kGpuWaitKinds && used < static_cast<int>(sizeof line); ++kind) {
                used += std::snprintf(line + used, sizeof line - static_cast<size_t>(used),
                                      " %s %.2f ms (%.1f);", tl::core::gpu_wait_name(kind),
                                      w.ms[kind] / n, static_cast<double>(w.calls[kind]) / n);
            }
            TL_LOG_INFO("%s", line);
        }
    }
}

// PORT: diagnostics, what the scene holds; logged every timing window and as a
// level begins (what the last one left behind).
void Renderer::Impl::log_scene_census(const char* when) const {
    if (scene == nullptr) return;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    // TL wqc: the level is placed and the loading screen is still up: every material its entities
    // draw with gets its shaders and its GL program now (the shader cache's binary, or a link),
    // not on the frame it first shows. Then the cache is written, links and all.
    // (" as put back": a level from a save, or one visited before.)
    if ((std::strcmp(when, " as placed") == 0 || std::strcmp(when, " as put back") == 0) &&
        ogre_tl_warm_link != nullptr &&
        std::getenv("TL_WQC_OFF") == nullptr) {
        const unsigned long long t0 = ogre_tl_hitch_now();
        const unsigned links0 = &ogre_tl_hitch != nullptr ? ogre_tl_hitch.links : 0;
        Ogre::MaterialManager& materials = Ogre::MaterialManager::getSingleton();
        const Ogre::String old_scheme = materials.getActiveScheme();
        materials.setActiveScheme(Ogre::MSN_SHADERGEN);
        std::unordered_set<const Ogre::Material*> seen;
        std::set<std::pair<Ogre::GpuProgram*, Ogre::GpuProgram*>> pairs;
        unsigned failed = 0;
        auto warm_technique = [&](Ogre::Technique* technique) {
            if (technique == nullptr) return;
            for (Ogre::Pass* pass : technique->getPasses()) {
                if (!pass->hasVertexProgram() || !pass->hasFragmentProgram()) continue;
                Ogre::GpuProgram* vp = pass->getVertexProgram()->_getBindingDelegate();
                Ogre::GpuProgram* fp = pass->getFragmentProgram()->_getBindingDelegate();
                if (vp == nullptr || fp == nullptr || !pairs.insert({vp, fp}).second) continue;
                vp->load();
                fp->load();
                ogre_tl_warm_link(vp, fp);
            }
        };
        auto warm = [&](const Ogre::MaterialPtr& material, Ogre::Renderable* rend) {
            if (!material || !seen.insert(material.get()).second) return;
            try {
                material->load();
                Ogre::Technique* technique = material->getBestTechnique(0, rend);
                if (technique == nullptr && material->getCompilationRequired()) {
                    material->touch();
                    technique = material->getBestTechnique(0, rend);
                }
                warm_technique(technique);
            } catch (const std::exception& e) {
                if (failed++ == 0)
                    TL_LOG_WARN("shader warm-up: '%s' (%s)", material->getName().c_str(), e.what());
            }
        };
        Renderer::Impl* warm_self = const_cast<Renderer::Impl*>(this);
        // GPU skinning takes the level's characters now (else in the first frames), so what is
        // warmed below is the skinned materials the frames will draw. Their shaders are then
        // written and OGRE asked again (tl_wqc_settle_skinning); TL_WQC_SETTLE_OFF=1 leaves that
        // out (the hero drew only his weapon), TL_WQC_STEP_OFF=1 the hand-over itself.
        const bool variants = std::getenv("TL_WQC_VARIANTS_OFF") == nullptr;
        const bool settle = std::getenv("TL_WQC_SETTLE_OFF") == nullptr;
        // PS Vita: one of each monster that only the level's spawners release, out of sight.
        std::map<std::string, Ogre::Entity*> awaited;
        const unsigned long long awaited0 = ogre_tl_hitch_now();
        try {
            warm_self->ensure_monster_index();
            for (const Impl::MachineView& view : warm_self->machines()) {
                const auto spawners = view.script->unit_spawner_list();
                for (const auto& entry : *spawners) {
                    const std::string unit = lowered(entry.second->spec().resource);
                    if (awaited.size() >= 6 || lowered(entry.second->spec().group) != "monsters" ||
                        warm_self->monster_files.count(unit) == 0 || awaited.count(unit) != 0)
                        continue;
                    bool here = false;
                    for (const auto& placed : warm_self->scene_units) here = here || lowered(placed.first) == unit;
                    if (here) continue;
                    const std::string mesh = warm_self->unit_mesh_path(unit);
                    if (mesh.empty()) continue;
                    awaited[unit] = warm_self->view_spawn_unit_model(
                        unit, mesh, -4000000 - static_cast<int64_t>(awaited.size()),
                        tl::core::ogre::Vector3(0.0f, -5000.0f, 0.0f), tl::core::ogre::Quaternion::IDENTITY, 1.0f, false);
                    (void)warm_self->unit_catalog(mesh);
                    // The list its entrance is looked for in, and the entrances, which the model's own list leaves out.
                    (void)warm_self->animation_set_for(mesh);
                    const tl::core::UnitStats& stats = warm_self->stats_for_unit(unit);
                    (void)warm_self->manifest_for(stats.mesh);
                    if (stats.spawn_anim.empty()) continue;
                    const std::string dir = dir_of_asset(mesh);
                    for (const std::string& stem : archive_animation_stems_matching(dir, stats.spawn_anim)) {
                        const std::string path = archive_path_in_dir(stem + ".SKELETON", dir);
                        if (!path.empty()) Ogre::SkeletonManager::getSingleton().load(path, kGameGroup);
                    }
                }
            }
        } catch (const std::exception& e) {
            TL_LOG_WARN("level warm-up: a spawner's monster (%s)", e.what());
        }
        if (!awaited.empty())
            TL_LOG_INFO("level warm-up: %u monster(s) that spawners release, '%s' first, in %.0f ms",
                        static_cast<unsigned>(awaited.size()), awaited.begin()->first.c_str(),
                        static_cast<double>(ogre_tl_hitch_now() - awaited0) * 1e-6);
        try {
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
            if (settle) tl_wqc_settle_skinning(scene, true);
        }
        auto* shadow_target =
            dynamic_cast<renderer_detail::ShadowMapTarget*>(warm_self->shadow_map.listener.get());
        std::unordered_set<const Ogre::Entity*> monsters;
        for (const auto& owned : warm_self->spawned)
            for (const auto& unit : owned.second)
                if (unit.entity != nullptr) monsters.insert(unit.entity);
        for (const auto& unit : awaited)
            if (unit.second != nullptr) monsters.insert(unit.second);
        const size_t made0 = seen.size();
        for (const auto& entry : scene->getMovableObjects("Entity")) {
            auto* entity = static_cast<Ogre::Entity*>(entry.second);
            for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
                Ogre::SubEntity* sub = entity->getSubEntity(i);
                warm(sub->getMaterial(), sub);
                if (!variants) continue;
                // What play makes for it later: the outline through walls (blue and red) and the
                // shadow-map caster, both per skeleton size when GPU-skinned.
                try {
                    unsigned bones = 0, weights = 0;
                    const bool skinned = warm_self->gpu_skinning.gpu_skin(sub, bones, weights);
                    if (warm_self->render_behind_materials) {
                        for (const bool hostile : {false, true})
                            warm(warm_self->render_behind_materials->material(
                                     hostile, skinned ? bones : 0u, skinned ? weights : 0u),
                                 sub);
                    }
                    if (shadow_target != nullptr && entity->getCastShadows()) {
                        Ogre::Technique* caster = nullptr;
                        if (shadow_target->tl_casters().renderableQueued(
                                sub, Ogre::RENDER_QUEUE_MAIN, 0, &caster, nullptr))
                            warm_technique(caster);
                    }
                } catch (const std::exception& e) {
                    if (failed++ == 0) TL_LOG_WARN("shader warm-up: a variant (%s)", e.what());
                }
            }
            // A monster's highlight when it is targeted (a clone per material): made and drawn
            // ready, then the entity put back.
            if (variants && monsters.count(entity) != 0) {
                renderer_detail::highlight_entity(entity, true, true, std::string());
                for (size_t i = 0; i < entity->getNumSubEntities(); ++i)
                    warm(entity->getSubEntity(i)->getMaterial(), entity->getSubEntity(i));
                renderer_detail::highlight_entity(entity, false, true, std::string());
            }
        }
        TL_LOG_INFO("shader warm-up: %zu monster(s), %zu material(s) and variant(s)", monsters.size(),
                    seen.size() - made0);
        {
            int64_t id = -4000000;
            for (const auto& unit : awaited)
                if (unit.second != nullptr) warm_self->destroy_spawned_unit(unit.second, 0);
            for (size_t i = 0; i < awaited.size(); ++i) warm_self->scripted_nodes.erase(id - static_cast<int64_t>(i));
        }
        // Whatever the variants asked of OGRE above (gpu_skin()) is dropped too: the first frame
        // decides from the shaders it draws with, as a level without the warm-up does.
        if (variants && settle) tl_wqc_settle_skinning(scene, false);
        materials.setActiveScheme(old_scheme);
        // The game's lazy tables, read on first use: the first kill of a session built the
        // spawn-class index (388 files) and the camera-shake curves in one frame (~200 ms).
        {
            const unsigned long long tables0 = ogre_tl_hitch_now();
            Renderer::Impl* self = const_cast<Renderer::Impl*>(this);
            (void)self->spawn_class_path("");
            self->load_camera_shake_graphs();
            self->load_game_speed();
            self->load_stat_graphs();
            self->ensure_monster_index();
            self->ensure_item_index();
            self->ensure_prop_index();
            self->ensure_skill_index();
            // TL wqf: the missile index (the first spawner missile of a session) and wqd's item-by-type
            // list (the first kill's loot roll), made here behind the loading screen.
            if (std::getenv("TL_WQF_WARM_OFF") == nullptr) {
                (void)self->missile_named(std::string());
                SpawnTables tl_tables;
                self->build_spawn_context(tl_tables, true);
                if (tl_tables.context.get_units_by_type) (void)tl_tables.context.get_units_by_type(0u);
            }
            self->ensure_player_skill_files();
            self->ensure_effect_data();
            self->ensure_sound_index();
            self->build_player_catalog();
            // The level's monsters' sounds, decoded now: an Ogg one-shot is decoded whole the
            // first time it plays (~100 ms: the first kill of a monster type stalled on its
            // death sound). Read here, decoded on three threads (stb_vorbis on its own buffer).
#if defined(TL_PLATFORM_VITA)
            try {
                const unsigned long long sets0 = ogre_tl_hitch_now();
                std::set<std::string> models;
                for (const auto& placed : self->scene_units)
                    if (placed.second.node != 0 && placed.second.entity != nullptr && placed.second.entity->hasSkeleton())
                        models.insert(placed.second.mesh);
                for (const auto& owned : self->spawned)
                    for (const auto& unit : owned.second)
                        if (unit.entity != nullptr && unit.entity->hasSkeleton()) models.insert(self->unit_mesh_path(unit.unit));
                models.insert(self->pet_mesh);
                for (const std::string& model : models)
                    if (!model.empty()) (void)self->animation_set_for(model);
                tl::core::save_animation_sets();
                const unsigned long long scripts0 = ogre_tl_hitch_now();
                if (self->level_depth > 0 || !self->in_town())
                    for (const char* const worn : {"destroyer", "alchemist", "vanquisher"}) {
                        const auto drops = renderer_detail::archive_paths_under(std::string("media/wardrobe/") + worn, "_drop.mesh");
                        if (!drops.empty()) parse_sibling_material(drops.front());
                    }
                TL_LOG_INFO("level warm-up: %u model(s)' animations in %.0f ms, the wardrobe's materials in %.0f ms",
                            static_cast<unsigned>(models.size()), static_cast<double>(scripts0 - sets0) * 1e-6,
                            static_cast<double>(ogre_tl_hitch_now() - scripts0) * 1e-6);
            } catch (const std::exception& e) {
                TL_LOG_WARN("level warm-up: animations or wardrobe (%s)", e.what());
            }
#endif
            const unsigned long long sounds0 = ogre_tl_hitch_now();
            std::set<std::string> units;
            for (const auto& owned : self->spawned)
                for (const auto& unit : owned.second) units.insert(unit.unit);
            for (const auto& unit : awaited) units.insert(unit.first);
            std::set<std::string> files;
            for (const std::string& unit : units) {
                const tl::core::UnitStats& stats = self->stats_for_unit(unit);
                for (size_t slot = 0; slot < tl::core::kSoundSlots; ++slot) {
                    const std::string& name = stats.sounds[static_cast<tl::core::SoundSlot>(slot)];
                    if (name.empty()) continue;
                    const auto* definition = self->sound_by_name(name);
                    if (definition == nullptr) continue;
                    for (const std::string& file : definition->files)
                        if (self->samples.find(file) == self->samples.end()) files.insert(file);
                }
            }
            struct SoundJob { std::string file; std::vector<uint8_t> bytes; tl::core::SamplePtr out; };
            std::vector<SoundJob> jobs;
            size_t wavs = 0;
            for (const std::string& file : files) {
                if (jobs.size() + wavs >= 600) break;
                const std::string resolved = self->resolve_archive_path(file);
                std::string tail = resolved.size() > 4 ? resolved.substr(resolved.size() - 4) : "";
                for (char& c : tail) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
                if (tail == ".ogg") {
                    jobs.push_back(SoundJob{file, self->read_resource(resolved), nullptr});
                } else {
                    (void)self->sample_for(file);
                    ++wavs;
                }
            }
            std::atomic<size_t> next_job{0};
            auto decode = [&jobs, &next_job] {
                for (size_t i; (i = next_job++) < jobs.size();)
                    jobs[i].out = tl::core::audio_decode_ogg(jobs[i].bytes, jobs[i].file);
            };
            std::thread helper1(decode), helper2(decode);
            decode();
            helper1.join();
            helper2.join();
            for (SoundJob& job : jobs) self->samples.emplace(job.file, std::move(job.out));
            TL_LOG_INFO("level warm-up: %zu unit type(s), %zu Ogg and %zu other sound(s) in %.0f ms",
                        units.size(), jobs.size(), wavs,
                        static_cast<double>(ogre_tl_hitch_now() - sounds0) * 1e-6);
            // The preload list's effects (hits, blood, criticals, deaths: media/particles/preload.dat)
            // placed once out of sight and taken down at once: ParticleStart::Cached keeps them for the
            // next placement, so their layouts, particle materials and textures are ready before the
            // first fight (a first kill loaded the blood burst's in its frame). Silent, as a slot
            // particle's placement is.
            if (std::getenv("TL_WQC_FX_OFF") == nullptr) {
                const unsigned long long fx0 = ogre_tl_hitch_now();
                (void)self->preloaded_particle_file("");
                std::set<std::string> fx_files;
                for (const auto& named : self->preloaded_particles)
                    if (!named.second.empty()) fx_files.insert(named.second);
                const bool sounds_were = self->slot_sounds_played;
                self->slot_sounds_played = true;
                size_t fx_made = 0;
                for (const std::string& file : fx_files) {
                    try {
                        std::vector<Ogre::SceneNode*> holders = self->place_particle_layout(
                            file, Ogre::Vector3(0.0f, -5000.0f, 0.0f), Ogre::Quaternion::IDENTITY,
                            nullptr, ParticleStart::Cached);
                        if (holders.empty()) continue;
                        ++fx_made;
                        self->destroy_particle_holders(holders);
                    } catch (const std::exception& e) {
                        TL_LOG_WARN("level warm-up: effect '%s' (%s)", file.c_str(), e.what());
                    }
                }
                self->slot_sounds_played = sounds_were;
                TL_LOG_INFO("level warm-up: %zu of %zu preload effect(s) in %.0f ms", fx_made,
                            fx_files.size(), static_cast<double>(ogre_tl_hitch_now() - fx0) * 1e-6);
            }
            TL_LOG_INFO("level warm-up: game tables in %.0f ms",
                        static_cast<double>(ogre_tl_hitch_now() - tables0) * 1e-6);
        }
#if defined(TL_PLATFORM_VITA)
        // The menus' own art.
        {
            materials.setActiveScheme(Ogre::MSN_SHADERGEN);
            std::vector<Ogre::MaterialPtr> art;
            auto all = materials.getResourceIterator();
            while (all.hasMoreElements()) {
                auto material = std::static_pointer_cast<Ogre::Material>(all.getNext());
                if (material->getName().compare(0, 7, "tl/inv/") == 0 || material->getName().compare(0, 6, "Fonts/") == 0)
                    art.push_back(material);
            }
            for (const Ogre::MaterialPtr& material : art) warm(material, nullptr);
            TL_LOG_INFO("shader warm-up: %u materials of the menus",
                        static_cast<unsigned>(art.size()));
            materials.setActiveScheme(old_scheme);
        }
#endif
        const unsigned long long t1 = ogre_tl_hitch_now();
        const_cast<Renderer::Impl*>(this)->save_shader_cache();
        // The level's first frames, which still make what this could not, behind the loading screen.
        if (tl_arkos_hold_level_start != nullptr) tl_arkos_hold_level_start();
        TL_LOG_INFO("shader warm-up: %zu materials, %zu programs (%u linked) in %.0f ms, %u failed; "
                    "cache save %.0f ms",
                    seen.size(), pairs.size(),
                    (&ogre_tl_hitch != nullptr ? ogre_tl_hitch.links : 0) - links0,
                    static_cast<double>(t1 - t0) * 1e-6, failed,
                    static_cast<double>(ogre_tl_hitch_now() - t1) * 1e-6);
    }
#endif
    size_t nodes = 0;
    std::vector<Ogre::Node*> stack{scene->getRootSceneNode()};
    while (!stack.empty()) {
        Ogre::Node* n = stack.back();
        stack.pop_back();
        ++nodes;
        for (Ogre::Node* child : n->getChildren()) stack.push_back(child);
    }
    size_t pu_total = 0, pu_started = 0, pu_attached = 0;
    count_particle_systems(scene, pu_total, pu_started, pu_attached);
    const auto count = [&](const char* type) { return scene->getMovableObjects(type).size(); };
    const size_t map_billboards = automap_initialized ? automap.billboard_count() : 0;
    TL_LOG_INFO(
        "  scene%s: %zu nodes in the graph; %zu entities, %zu particle systems (%zu started, %zu "
        "attached), "
        "%zu billboard sets, %zu lights, %zu manual objects; automap %zu billboards",
        when, nodes, count("Entity"), pu_total, pu_started, pu_attached, count("BillboardSet"),
        count("Light"), count("ManualObject"), map_billboards);
}

// PORT: diagnostics, the end of a timing window: its sections (printed when `print`), and
// both they and OGRE's phases start over.
void Renderer::Impl::log_sections(unsigned frames, bool print) {
    if (print) print_sections(frames);
    tl::core::section_totals() = tl::core::SectionTotals{};
    frame_phases.reset();
    pose_pass.reset();
}

// PORT: diagnostics, a headless run's own timing windows, every 300 frames (it never reaches
// run()'s).
void Renderer::Impl::step_headless_sections() {
    if (!config.headless) return;
    // The sampler's samples from here on belong to the window that starts.
    const auto mark = [this] {
        char label[48];
        std::snprintf(label, sizeof label, "headless window %u", ++headless_profile_windows);
        tl::core::profiler_mark(label);
    };
    if (headless_profile_frames == 0) mark();
    if (++headless_profile_frames <= 300) return;
    log_sections(headless_profile_frames - 1, true);
    headless_profile_frames = 1;
    mark();
}

// PORT: diagnostics, the live skill events by skill.
template <class Events>
void log_skill_events(const Events& live) {
    // The live skill events by skill: how many, how many of a looping skill, and how many
    // whose caster is dead or gone.
    struct Tally {
        size_t count = 0;
        size_t loop = 0;
        size_t orphan = 0;
    };
    std::map<std::string, Tally> by_skill;
    for (const auto& event : live) {
        Tally& tally = by_skill[event.skill];
        ++tally.count;
        if (event.loop) ++tally.loop;
        if (event.caster_machine != nullptr &&
            (event.caster_machine->unit_is_dead(event.caster_node) ||
             event.caster_machine->unit_casting(event.caster_node) == nullptr)) {
            ++tally.orphan;
        }
    }
    std::string events;
    for (const auto& entry : by_skill) {
        if (entry.second.count < 2) continue;
        events += " " + entry.first + " " + std::to_string(entry.second.count) + " (loop " +
                  std::to_string(entry.second.loop) + ", caster dead " +
                  std::to_string(entry.second.orphan) + ");";
    }
    if (!events.empty()) TL_LOG_INFO("  skill events by skill:%s", events.c_str());
}

// PORT: diagnostics, the update's sections (core/section_profile.h) and OGRE's phases a frame
// over a timing window, and what the level holds that they scale with.
void Renderer::Impl::print_sections(unsigned frames) {
    const double n = frames > 0 ? static_cast<double>(frames) : 1.0;
    const tl::core::SectionTotals& totals = tl::core::section_totals();
    char line[512];
    int used = std::snprintf(line, sizeof line, "  sections (ms a frame):");
    for (int i = 0; i < static_cast<int>(tl::core::Section::Count); ++i) {
        if (used >= static_cast<int>(sizeof line)) break;
        used += std::snprintf(line + used, sizeof line - static_cast<size_t>(used), " %s %.2f",
                              tl::core::section_name(static_cast<tl::core::Section>(i)),
                              static_cast<double>(totals.ns[i]) / n / 1e6);
    }
    TL_LOG_INFO("%s", line);
    // Per character: how many ran a frame and what each cost.
    using tl::core::Section;
    const auto per = [&](Section s) {
        const int i = static_cast<int>(s);
        return totals.calls[i] > 0
                   ? static_cast<double>(totals.ns[i]) / static_cast<double>(totals.calls[i]) / 1e3
                   : 0.0;
    };
    const auto calls = [&](Section s) {
        return static_cast<double>(totals.calls[static_cast<int>(s)]) / n;
    };
    TL_LOG_INFO(
        "  per character: ai %.1f a frame at %.1f us, pathing %.1f at %.1f us, "
        "motion %.1f at %.1f us, route searches %.1f at %.1f us; render: poses %.2f (%.1f a "
        "frame), "
        "particles+controllers %.2f, scene graph %.2f, cull+animate %.2f, draw calls %.2f ms; "
        "poses handed out in %.2f, joined in %.2f ms",
        calls(Section::Ai), per(Section::Ai), calls(Section::Pathing), per(Section::Pathing),
        calls(Section::Motion), per(Section::Motion), calls(Section::Route), per(Section::Route),
        static_cast<double>(pose_pass.prep_us + pose_pass.join_us) / n / 1000.0,
        static_cast<double>(pose_pass.posed) / n,
        static_cast<double>(frame_phases.controllers) / n / 1000.0,
        static_cast<double>(frame_phases.scene_graph) / n / 1000.0,
        static_cast<double>(frame_phases.cull) / n / 1000.0,
        static_cast<double>(frame_phases.draw) / n / 1000.0,
        static_cast<double>(pose_pass.prep_us) / n / 1000.0,
        static_cast<double>(pose_pass.join_us) / n / 1000.0);
    const auto ms = [n](unsigned long long us) { return static_cast<double>(us) / n / 1000.0; };
    TL_LOG_INFO(
        "  cull+animate / draw calls: view %.2f / %.2f, render textures %.2f / %.2f, "
        "minimap %.2f / %.2f ms",
        ms(frame_phases.cull_by[FramePhases::kView]), ms(frame_phases.draw_by[FramePhases::kView]),
        ms(frame_phases.cull_by[FramePhases::kTexture]),
        ms(frame_phases.draw_by[FramePhases::kTexture]),
        ms(frame_phases.cull_by[FramePhases::kMinimap]),
        ms(frame_phases.draw_by[FramePhases::kMinimap]));
    const size_t running = static_cast<size_t>(
        std::count_if(nested_scripts.begin(), nested_scripts.end(),
                      [](const NestedScript& machine) { return machine.running; }));
    size_t entities = 0;
    std::vector<Ogre::Entity*> skinned;
    if (scene != nullptr) {
        for (const auto& entry : scene->getMovableObjects(Ogre::MOT_ENTITY)) {
            ++entities;
            auto* entity = static_cast<Ogre::Entity*>(entry.second);
            if (entity->hasSkeleton()) skinned.push_back(entity);
        }
        std::vector<Ogre::Entity*> listed;
        for (Ogre::Entity* entity : skinned_entities().of(scene)) {
            if (entity->hasSkeleton()) listed.push_back(entity);
        }
        if (listed != skinned) {
            TL_LOG_WARN("  skinned entities: the registry has %zu, the scene %zu", listed.size(),
                        skinned.size());
        }
    }
    TL_LOG_INFO(
        "  held: %zu linked machine(s), %zu running, %zu on the level's list; %zu "
        "particle system(s), %zu waiting to die out; %zu skill event(s), %zu missile(s); "
        "%zu entities, %zu skinned",
        nested_scripts.size(), running, level_machines.size(), particle_systems.size(),
        transient_particles.size(), live_skill_events.size(), missiles.size(), entities,
        skinned.size());
    log_skill_events(live_skill_events);
}

}  // namespace tl::render
