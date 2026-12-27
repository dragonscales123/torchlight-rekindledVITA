// A character's fade drawn: CGenericModel::setOpacity in
// OGRE 14 terms. Each entity gets, on its first fade, a clone of each material (its RTSS
// technique included) drawn blended at diffuse alpha times the opacity; at 1 it gets its
// own materials back.
#pragma once

#include <OgrePrerequisites.h>

#include <cstddef>
#include <cstdint>

namespace tl::render {

/// The shadow map's visibility flag. CGenericModel::setCastsShadows gives a
/// caster 4, and CGameClient::preRenderTargetUpdate masks 4 for the shadow map;
/// the port's 4 is the light map's (kVisibilityLightMap), so a caster carries 8.
constexpr std::uint32_t kVisibilityShadowMap = 0x8;

/// Every entity attached under `node`, and every object attached to those
/// entities' bones (a worn weapon), at `opacity` (0..1).
void set_node_opacity(Ogre::SceneNode* node, float opacity);

/// The same entities cast a shadow or not (`CGenericModel::setCastsShadows`):
/// each record's `+0x1` and the visibility flag (kVisibilityShadowMap).
void set_node_casts_shadows(Ogre::SceneNode* node, bool on);

/// The opacity set_node_opacity() last gave `entity`, 1 if never: the
/// `CRenderableStates +0x34` (X360 `+0x134`) `CGenericModel::setOpacity`
/// writes and the shadow map's caster pass reads.
float entity_opacity(const Ogre::Entity* entity);

/// The renderable custom parameter that carries Runic's per-renderable light
/// (`Renderable +0x1c` on the console), read by the patched
/// `AutoParamDataSource` (patches/ogre/0017): the surface ambient and emissive
/// colours are multiplied by its x.
constexpr std::size_t kRunicLightScaleParam = 0x52554e43;

/// `CGenericModel::setLightOverride` on every entity under
/// `node` and what hangs off their bones: each sub-entity's light `scale`, and
/// whether its render-behind outline is hidden (the record's `[0]`).
void set_node_light(Ogre::SceneNode* node, float scale, bool outline_hidden);
/// The same on one entity and what hangs off its bones.
void set_entity_light(Ogre::Entity* entity, float scale, bool outline_hidden);

/// Whether the last set_node_light() hid `entity`'s outline; false if never.
bool entity_outline_hidden(const Ogre::Entity* entity);

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
/// PORT (ArkOS speed, wpd rounds 2-3): TL_WPD_OFF read as round 1's switch: unset = every part on;
/// "1" or "all" = all off; "r2" = round 2's parts ("sweep", "light", "skin") off; "r3" = round 3's
/// ("r3tags", "light", "r3skin") off; otherwise a comma list of the parts that are off. Not
/// cached: callers keep the answer in a static.
bool wpd_r2_enabled(const char* part);
/// TL_WPD_CHECK=1: this round's parts verify what they skip (read once).
bool wpd_r2_check();
/// Part "light" (wpd round 3, read once, logged at first use): set_entity_light() writes an
/// entity's light parameter only when its EntityTags say it holds another value. Needs r3tags.
bool wpd_light_enabled();
/// Part "light": a new frame for the staggered net write (once a frame, before the lights).
void wpd_light_frame();
/// TL_WPD_CHECK counts of part "light" since the last call: entities written, skipped, and
/// skipped while some sub-entity held another value (must stay 0). Resets them.
void wpd_light_counts(unsigned long& written, unsigned long& skipped, unsigned long& mismatched);
/// TL_WPD_CHECK: how many entities under `node` (and off their bones) do not hold what
/// set_node_light(node, scale, outline_hidden) would write.
std::size_t node_light_mismatches(const Ogre::SceneNode* node, float scale, bool outline_hidden);
#endif

}  // namespace tl::render
