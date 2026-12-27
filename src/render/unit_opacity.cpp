// A character's fade drawn; see unit_opacity.h.
#include "render/unit_opacity.h"

#include <OgreEntity.h>
#include <OgreMaterial.h>
#include <OgreMaterialManager.h>
#include <OgrePass.h>
#include <OgreRenderQueue.h>
#include <OgreSceneNode.h>
#include <OgreSubEntity.h>
#include <OgreTagPoint.h>
#include <OgreTechnique.h>

#include <algorithm>
#include <cstdint>
#include <memory>
#include <string>
#include <vector>

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include <OgreMesh.h>

#include <cstdlib>

#include "core/log.h"
#include "render/entity_tags.h"
#endif

namespace tl::render {
namespace {

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// PORT (ArkOS speed, wpc): a String made once, not one per lookup.
const Ogre::String kFadeKey = "tl/opacity";
#else
const char* const kFadeKey = "tl/opacity";
#endif
/// The opacity itself, kept for entity_opacity().
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// PORT (ArkOS speed, wpc): a String made once, not one per lookup.
const Ogre::String kOpacityKey = "tl/opacity_value";
#else
const char* const kOpacityKey = "tl/opacity_value";
#endif

/// An entity's materials, their faded clones and each clone's source diffuse alphas (pass
/// 0, technique order), in sub-entity order, and the queue group it is given back. Alphas,
/// not passes: RTSS remakes a clone's shader technique, so a held pass would go stale.
struct Faded {
    std::vector<Ogre::MaterialPtr> own;
    std::vector<Ogre::MaterialPtr> clones;
    std::vector<std::vector<float>> alphas;
    Ogre::uint8 group = Ogre::RENDER_QUEUE_MAIN;
    bool on = false;
};

unsigned g_clones = 0;

void set_entity_opacity(Ogre::Entity* entity, float raw_opacity) {
    Ogre::UserObjectBindings& tags = entity->getUserObjectBindings();
    // Each record keeps the opacity as given (`+0x134`, what the shadow pass
    // and the render-behind test read)...
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    // PORT (ArkOS speed, wpd r3tags): in the entity's typed tags.
    EntityTags* typed = entity_tags_on() ? &entity_tags_make(entity) : nullptr;
    if (typed != nullptr) {
        typed->opacity = raw_opacity;
        typed->has_opacity = true;
    } else {
        tags.setUserAny(kOpacityKey, Ogre::Any(raw_opacity));
    }
#else
    tags.setUserAny(kOpacityKey, Ogre::Any(raw_opacity));
#endif
    // The console fades in twelve steps: CGenericModel::setOpacity takes
    // opacity * 11 truncated (fctidz, low byte) and uses the material reInitialize
    // built for that step, step * 0.09090909 opaque; 11 is the model's own.
    const auto step = static_cast<std::uint8_t>(static_cast<std::int64_t>(raw_opacity * 11.0f));
    const float opacity = step >= 11 ? 1.0f : static_cast<float>(step) * 0.09090909f;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    std::shared_ptr<Faded> faded;
    if (typed != nullptr) {
        faded = std::static_pointer_cast<Faded>(typed->fade);
    } else {
        const Ogre::Any& held = tags.getUserAny(kFadeKey);
        if (held.has_value()) faded = Ogre::any_cast<std::shared_ptr<Faded>>(held);
    }
#else
    const Ogre::Any& held = tags.getUserAny(kFadeKey);
    std::shared_ptr<Faded> faded =
        held.has_value() ? Ogre::any_cast<std::shared_ptr<Faded>>(held) : nullptr;
#endif

    if (!(opacity < 1.0f)) {
        if (faded == nullptr || !faded->on) return;
        const size_t n = std::min(faded->own.size(), entity->getNumSubEntities());
        for (size_t i = 0; i < n; ++i) entity->getSubEntity(i)->setMaterial(faded->own[i]);
        entity->setRenderQueueGroup(faded->group);
        faded->on = false;
        return;
    }

    if (faded == nullptr || faded->own.size() != entity->getNumSubEntities()) {
        faded = std::make_shared<Faded>();
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
        if (typed != nullptr) {
            typed->fade = faded;
        } else {
            tags.setUserAny(kFadeKey, Ogre::Any(faded));
        }
#else
        tags.setUserAny(kFadeKey, Ogre::Any(faded));
#endif
    }
    if (!faded->on) {
        // Materials can change under an entity (the wardrobe, a highlight):
        // whatever it wears now is what it gets back.
        bool same = faded->clones.size() == entity->getNumSubEntities();
        for (size_t i = 0; same && i < faded->own.size(); ++i) {
            same = faded->own[i] == entity->getSubEntity(i)->getMaterial();
        }
        if (!same) {
            faded->own.clear();
            faded->clones.clear();
            faded->alphas.clear();
            for (Ogre::SubEntity* sub : entity->getSubEntities()) {
                const Ogre::MaterialPtr& own = sub->getMaterial();
                faded->own.push_back(own);
                Ogre::MaterialPtr clone =
                    own->clone(own->getName() + "/tl_fade/" + std::to_string(++g_clones));
                // Without the source's RTSS techniques (as highlight_entity() clones): a
                // frozen copy would never take GPU skinning. RTSS makes the clone's own on
                // its first draw.
                for (unsigned t = clone->getNumTechniques(); t-- > 0;) {
                    if (clone->getTechnique(t)->getSchemeName() != Ogre::MSN_DEFAULT)
                        clone->removeTechnique(t);
                }
                std::vector<float> alphas;
                // Pass 0 of each technique, as setOpacity fades only pass 0: blended,
                // rejecting only alpha <= 5 (cut-out fur and foliage would vanish). Depth
                // write left as it was, as setOpacity leaves it.
                for (Ogre::Technique* technique : clone->getTechniques()) {
                    if (technique->getNumPasses() == 0) continue;
                    Ogre::Pass* pass = technique->getPass(0);
                    if (!pass->isTransparent()) pass->setSceneBlending(Ogre::SBT_TRANSPARENT_ALPHA);
                    pass->setAlphaRejectSettings(Ogre::CMPF_GREATER, 5, false);
                    alphas.push_back(pass->getDiffuse().a);
                }
                faded->clones.push_back(clone);
                faded->alphas.push_back(std::move(alphas));
            }
        }
        for (size_t i = 0; i < faded->clones.size(); ++i) {
            entity->getSubEntity(i)->setMaterial(faded->clones[i]);
        }
        // DIVERGENCE: OGRE 14 draws the blended scenery in group 95, after the main group;
        // a faded model goes there too, as OGRE 1.6 sorted it with that scenery.
        faded->group = entity->getRenderQueueGroup();
        entity->setRenderQueueGroup(Ogre::RENDER_QUEUE_TRANSPARENTS);
        faded->on = true;
    }
    // Pass 0 of every technique the clone has now: its source techniques, each
    // from its own alpha, and RTSS's, made from the first source technique.
    for (size_t i = 0; i < faded->clones.size(); ++i) {
        const std::vector<float>& alphas = faded->alphas[i];
        const float first = alphas.empty() ? 1.0f : alphas.front();
        size_t source = 0;
        for (Ogre::Technique* technique : faded->clones[i]->getTechniques()) {
            if (technique->getNumPasses() == 0) continue;
            float alpha = first;
            if (technique->getSchemeName() == Ogre::MSN_DEFAULT) {
                if (source < alphas.size()) alpha = alphas[source];
                ++source;
            }
            Ogre::Pass* pass = technique->getPass(0);
            Ogre::ColourValue diffuse = pass->getDiffuse();
            diffuse.a = alpha * opacity;
            pass->setDiffuse(diffuse);
        }
    }
}

void fade_entity(Ogre::Entity* entity, float opacity) {
    set_entity_opacity(entity, opacity);
    for (Ogre::MovableObject* object : entity->getAttachedObjects()) {
        if (auto* worn = dynamic_cast<Ogre::Entity*>(object)) fade_entity(worn, opacity);
    }
}

}  // namespace

void set_node_opacity(Ogre::SceneNode* node, float opacity) {
    if (node == nullptr) return;
    for (Ogre::MovableObject* object : node->getAttachedObjects()) {
        if (auto* entity = dynamic_cast<Ogre::Entity*>(object)) fade_entity(entity, opacity);
    }
    for (Ogre::Node* child : node->getChildren()) {
        set_node_opacity(dynamic_cast<Ogre::SceneNode*>(child), opacity);
    }
}

void set_node_casts_shadows(Ogre::SceneNode* node, bool on) {
    if (node == nullptr) return;
    // The flag on what hangs off its bones too: OGRE 14 asks each attached
    // object's own flags of the viewport's mask (`MovableObject::isVisible`).
    const auto cast = [on](Ogre::MovableObject* movable) {
        movable->setCastShadows(on);
        if (on) {
            movable->addVisibilityFlags(kVisibilityShadowMap);
        } else {
            movable->removeVisibilityFlags(kVisibilityShadowMap);
        }
    };
    for (Ogre::MovableObject* object : node->getAttachedObjects()) {
        auto* entity = dynamic_cast<Ogre::Entity*>(object);
        if (entity == nullptr) continue;
        cast(entity);
        for (Ogre::MovableObject* worn : entity->getAttachedObjects()) cast(worn);
    }
    for (Ogre::Node* child : node->getChildren()) {
        set_node_casts_shadows(dynamic_cast<Ogre::SceneNode*>(child), on);
    }
}

namespace {
/// The outline flag set_entity_light() keeps for entity_outline_hidden().
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// PORT (ArkOS speed, wpc): a String made once, not one per lookup.
const Ogre::String kOutlineHiddenKey = "tl/outline_hidden";
#else
const char* const kOutlineHiddenKey = "tl/outline_hidden";
#endif
}  // namespace

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
bool wpd_r2_enabled(const char* part) {
    const char* env = std::getenv("TL_WPD_OFF");
    if (env == nullptr) return true;
    const std::string list(env);
    const std::string name(part);
    size_t start = 0;
    while (start <= list.size()) {
        size_t end = list.find(',', start);
        if (end == std::string::npos) end = list.size();
        const std::string token = list.substr(start, end - start);
        // Round 3's parts; "light" moved to round 3 and is still off with "r2" too.
        const bool r3 = name == "r3tags" || name == "light" || name == "r3skin";
        if (token == "1" || token == "all" || token == name) return false;
        if (token == "r2" && (!r3 || name == "light")) return false;
        if (token == "r3" && r3) return false;
        start = end + 1;
    }
    return true;
}

bool wpd_r2_check() {
    static const bool on = [] {
        const char* env = std::getenv("TL_WPD_CHECK");
        return env != nullptr && env[0] == '1';
    }();
    return on;
}

bool entity_tags_on() {
    static const bool on = [] {
        const bool enabled = wpd_r2_enabled("r3tags");
        TL_LOG_INFO("wpd r3tags: entity state %s",
                    enabled ? "in typed tags (TL_WPD_OFF=r3tags for the string-keyed bindings)"
                            : "in string-keyed bindings (TL_WPD_OFF)");
        return enabled;
    }();
    return on;
}

EntityTags* entity_tags(const Ogre::Entity* entity) {
    if (!entity_tags_on()) return nullptr;
    const Ogre::Any& any = entity->getUserObjectBindings().getUserAny();
    const auto* held = Ogre::any_cast<std::shared_ptr<EntityTags>>(&any);
    return held != nullptr ? held->get() : nullptr;
}

EntityTags& entity_tags_make(Ogre::Entity* entity) {
    if (EntityTags* held = entity_tags(entity)) return *held;
    auto made = std::make_shared<EntityTags>();
    EntityTags& tags = *made;
    entity->getUserObjectBindings().setUserAny(Ogre::Any(made));
    return tags;
}

bool wpd_light_enabled() {
    static const bool on = [] {
        // PORT (ArkOS speed, wpd round 3): exact (per entity, in its tags), so on by default.
        const bool enabled = wpd_r2_enabled("light") && entity_tags_on();
        TL_LOG_INFO("wpd light: unit lights %s",
                    enabled ? "written only where an entity holds another (TL_WPD_OFF=light to "
                              "write every frame)"
                            : "written every frame (TL_WPD_OFF)");
        return enabled;
    }();
    return on;
}

namespace {
/// Frames after which an entity's light is written again even unchanged: a net (1/30 of the
/// writes), staggered per entity.
constexpr std::uint32_t kLightNetFrames = 30;

struct LightCounts {
    std::uint32_t frame = kLightNetFrames;
    unsigned long written = 0;
    unsigned long skipped = 0;
    unsigned long mismatched = 0;
};

LightCounts g_light;

/// Whether every sub-entity of `entity` holds `scale` as its light (TL_WPD_CHECK).
bool light_held(const Ogre::Entity* entity, float scale) {
    const Ogre::Vector4 value(scale, 0.0f, 0.0f, 0.0f);
    for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
        const Ogre::SubEntity* sub = entity->getSubEntity(i);
        if (!sub->hasCustomParameter(kRunicLightScaleParam) ||
            !(sub->getCustomParameter(kRunicLightScaleParam) == value)) {
            return false;
        }
    }
    return true;
}

/// set_entity_light()'s parameter writes, skipped when the tags say every sub-entity holds `scale`
/// already. Exact: only set_entity_light() writes kRunicLightScaleParam (nothing removes it); the
/// sub-entities are made again only by Entity::_initialise() (a mesh reload), which the count, the
/// mesh, its state count and sub-entity 0's missing parameter show; and the tags die with the entity.
void write_entity_light(Ogre::Entity* entity, EntityTags& tags, float scale) {
    const size_t subs = entity->getNumSubEntities();
    const Ogre::Mesh* mesh = entity->getMesh().get();
    const size_t mesh_state = mesh != nullptr ? mesh->getStateCount() : 0;
    if (wpd_light_enabled() && tags.has_light && tags.light_scale == scale &&
        tags.light_subs == subs && tags.light_mesh == mesh && tags.light_mesh_state == mesh_state &&
        (subs == 0 || entity->getSubEntity(0)->hasCustomParameter(kRunicLightScaleParam)) &&
        g_light.frame - tags.light_written < kLightNetFrames) {
        if (wpd_r2_check()) {
            ++g_light.skipped;
            if (!light_held(entity, scale)) ++g_light.mismatched;
        }
        return;
    }
    const Ogre::Vector4 value(scale, 0.0f, 0.0f, 0.0f);
    for (size_t i = 0; i < subs; ++i) {
        entity->getSubEntity(i)->setCustomParameter(kRunicLightScaleParam, value);
    }
    // The first write's net comes back staggered by the entity's address, so entities made
    // together (a level's load) are not all written again in one frame.
    tags.light_written =
        tags.has_light ? g_light.frame
                       : g_light.frame - static_cast<std::uint32_t>(
                                             (reinterpret_cast<std::uintptr_t>(entity) >> 4) %
                                             kLightNetFrames);
    tags.has_light = true;
    tags.light_scale = scale;
    tags.light_subs = subs;
    tags.light_mesh = mesh;
    tags.light_mesh_state = mesh_state;
    if (wpd_r2_check()) ++g_light.written;
}
}  // namespace

void wpd_light_frame() { ++g_light.frame; }

void wpd_light_counts(unsigned long& written, unsigned long& skipped, unsigned long& mismatched) {
    written = g_light.written;
    skipped = g_light.skipped;
    mismatched = g_light.mismatched;
    g_light.written = g_light.skipped = g_light.mismatched = 0;
}
#endif

void set_entity_light(Ogre::Entity* entity, float scale, bool outline_hidden) {
    if (entity == nullptr) return;
    // Every record's SubEntity `+0x1c`; the outline flag only where a record
    // has a render-behind material, which here is every record of a model
    // set_render_behind() ran on.
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    if (entity_tags_on()) {
        // PORT (ArkOS speed, wpd r3tags + light): the flag in the typed tags; the light written
        // only where it differs (write_entity_light()).
        EntityTags& tags = entity_tags_make(entity);
        write_entity_light(entity, tags, scale);
        tags.outline_hidden = outline_hidden;
        tags.has_outline = true;
    } else {
        const Ogre::Vector4 value(scale, 0.0f, 0.0f, 0.0f);
        for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
            entity->getSubEntity(i)->setCustomParameter(kRunicLightScaleParam, value);
        }
        entity->getUserObjectBindings().setUserAny(kOutlineHiddenKey, Ogre::Any(outline_hidden));
    }
#else
    const Ogre::Vector4 value(scale, 0.0f, 0.0f, 0.0f);
    for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
        entity->getSubEntity(i)->setCustomParameter(kRunicLightScaleParam, value);
    }
    entity->getUserObjectBindings().setUserAny(kOutlineHiddenKey, Ogre::Any(outline_hidden));
#endif
    for (Ogre::MovableObject* object : entity->getAttachedObjects()) {
        if (auto* worn = dynamic_cast<Ogre::Entity*>(object)) {
            set_entity_light(worn, scale, outline_hidden);
        }
    }
}

void set_node_light(Ogre::SceneNode* node, float scale, bool outline_hidden) {
    if (node == nullptr) return;
    for (Ogre::MovableObject* object : node->getAttachedObjects()) {
        if (auto* entity = dynamic_cast<Ogre::Entity*>(object)) {
            set_entity_light(entity, scale, outline_hidden);
        }
    }
    for (Ogre::Node* child : node->getChildren()) {
        set_node_light(dynamic_cast<Ogre::SceneNode*>(child), scale, outline_hidden);
    }
}

bool entity_outline_hidden(const Ogre::Entity* entity) {
    if (entity == nullptr) return false;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    if (entity_tags_on()) {
        const EntityTags* tags = entity_tags(entity);
        return tags != nullptr && tags->has_outline && tags->outline_hidden;
    }
#endif
    const Ogre::Any& held = entity->getUserObjectBindings().getUserAny(kOutlineHiddenKey);
    return held.has_value() && Ogre::any_cast<bool>(held);
}

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
namespace {
std::size_t entity_light_mismatches(const Ogre::Entity* entity, float scale, bool outline_hidden) {
    if (entity == nullptr) return 0;
    std::size_t bad = 0;
    const Ogre::Vector4 value(scale, 0.0f, 0.0f, 0.0f);
    for (size_t i = 0; i < entity->getNumSubEntities(); ++i) {
        const Ogre::SubEntity* sub = entity->getSubEntity(i);
        if (!sub->hasCustomParameter(kRunicLightScaleParam) ||
            !(sub->getCustomParameter(kRunicLightScaleParam) == value)) {
            ++bad;
            break;
        }
    }
    if (entity_tags_on()) {
        const EntityTags* tags = entity_tags(entity);
        if (tags == nullptr || !tags->has_outline || tags->outline_hidden != outline_hidden) ++bad;
    } else {
        const Ogre::Any& held = entity->getUserObjectBindings().getUserAny(kOutlineHiddenKey);
        if (!held.has_value() || Ogre::any_cast<bool>(held) != outline_hidden) ++bad;
    }
    for (const Ogre::MovableObject* object : entity->getAttachedObjects()) {
        if (const auto* worn = dynamic_cast<const Ogre::Entity*>(object)) {
            bad += entity_light_mismatches(worn, scale, outline_hidden);
        }
    }
    return bad;
}
}  // namespace

std::size_t node_light_mismatches(const Ogre::SceneNode* node, float scale, bool outline_hidden) {
    if (node == nullptr) return 0;
    std::size_t bad = 0;
    for (const Ogre::MovableObject* object : node->getAttachedObjects()) {
        if (const auto* entity = dynamic_cast<const Ogre::Entity*>(object)) {
            bad += entity_light_mismatches(entity, scale, outline_hidden);
        }
    }
    for (const Ogre::Node* child : node->getChildren()) {
        bad += node_light_mismatches(dynamic_cast<const Ogre::SceneNode*>(child), scale,
                                     outline_hidden);
    }
    return bad;
}
#endif

float entity_opacity(const Ogre::Entity* entity) {
    if (entity == nullptr) return 1.0f;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    if (entity_tags_on()) {
        const EntityTags* tags = entity_tags(entity);
        return tags != nullptr && tags->has_opacity ? tags->opacity : 1.0f;
    }
#endif
    const Ogre::Any& held = entity->getUserObjectBindings().getUserAny(kOpacityKey);
    return held.has_value() ? Ogre::any_cast<float>(held) : 1.0f;
}

}  // namespace tl::render
