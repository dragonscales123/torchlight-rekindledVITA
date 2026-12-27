// Skinning on the GPU; see gpu_skinning.h.
#include "render/gpu_skinning.h"

#include "core/log.h"
#include "render/skinned_entities.h"

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include "render/entity_tags.h"
#include "render/unit_opacity.h"

#include <OgreTlEpoch.h>
#endif

#include <OgreEntity.h>
#include <OgreGpuProgramManager.h>
#include <OgreMaterialManager.h>
#include <OgreMesh.h>
#include <OgrePass.h>
#include <OgreRenderSystem.h>
#include <OgreRenderSystemCapabilities.h>
#include <OgreRoot.h>
#include <OgreSceneManager.h>
#include <OgreShaderExHardwareSkinning.h>
#include <OgreShaderGenerator.h>
#include <OgreShaderRenderState.h>
#include <OgreShaderSubRenderState.h>
#include <OgreSubEntity.h>
#include <OgreSubMesh.h>
#include <OgreTechnique.h>

#include <algorithm>
#include <cstdlib>
#include <vector>

namespace tl::render {
namespace {

bool g_enabled = true;

/// What an entity carries to remember it was looked at: the round and the
/// materials it had then, so it is looked at again only when either changes.
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// PORT (ArkOS speed, wpc): a String made once, not one per lookup.
const Ogre::String kTriedKey = "tl/gpu_skinning";
#else
const char* const kTriedKey = "tl/gpu_skinning";
#endif

/// Set beside `kTriedKey` when the hand-over at that signature succeeded, so
/// an entity OGRE still skins on the CPU afterwards can be told apart from one
/// that was refused.
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// PORT (ArkOS speed, wpc): Strings made once, not one per lookup.
const Ogre::String kHandedKey = "tl/gpu_skinning_handed";
/// PORT (ArkOS speed, wpc): the signature an entity's refusal was noted at, so it is not
/// rebuilt every frame only for note() to find it logged already.
const Ogre::String kNotedKey = "tl/gpu_skinning_noted";
bool wpc_off() {
    static const bool off = [] {
        const char* v = std::getenv("TL_WPC_OFF");
        return v != nullptr && v[0] == '1';
    }();
    return off;
}
#else
const char* const kHandedKey = "tl/gpu_skinning_handed";
#endif

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
/// PORT (ArkOS speed, wpd r3tags): the marks kTriedKey, kHandedKey and kNotedKey stand for, in the
/// entity's typed tags (or under those keys with r3tags off), with the same "never set" meaning.
enum class SkinMark { Tried, Handed, Noted };

const Ogre::String& skin_mark_key(SkinMark mark) {
    switch (mark) {
        case SkinMark::Tried: return kTriedKey;
        case SkinMark::Handed: return kHandedKey;
        case SkinMark::Noted: break;
    }
    return kNotedKey;
}

bool skin_mark_is(const Ogre::Entity* entity, SkinMark mark, std::uint64_t now) {
    if (entity_tags_on()) {
        const EntityTags* tags = entity_tags(entity);
        if (tags == nullptr) return false;
        switch (mark) {
            case SkinMark::Tried: return tags->has_skin_tried && tags->skin_tried == now;
            case SkinMark::Handed: return tags->has_skin_handed && tags->skin_handed == now;
            case SkinMark::Noted: break;
        }
        return tags->has_skin_noted && tags->skin_noted == now;
    }
    const Ogre::Any& held = entity->getUserObjectBindings().getUserAny(skin_mark_key(mark));
    return held.has_value() && Ogre::any_cast<std::uint64_t>(held) == now;
}

void skin_mark_set(Ogre::Entity* entity, SkinMark mark, std::uint64_t now) {
    if (!entity_tags_on()) {
        entity->getUserObjectBindings().setUserAny(skin_mark_key(mark), Ogre::Any(now));
        return;
    }
    EntityTags& tags = entity_tags_make(entity);
    switch (mark) {
        case SkinMark::Tried:
            tags.skin_tried = now;
            tags.has_skin_tried = true;
            return;
        case SkinMark::Handed:
            tags.skin_handed = now;
            tags.has_skin_handed = true;
            return;
        case SkinMark::Noted: break;
    }
    tags.skin_noted = now;
    tags.has_skin_noted = true;
}

void skin_marks_erase(Ogre::Entity* entity) {
    if (!entity_tags_on()) {
        entity->getUserObjectBindings().eraseUserAny(kTriedKey);
        entity->getUserObjectBindings().eraseUserAny(kHandedKey);
        entity->getUserObjectBindings().eraseUserAny(kNotedKey);
        return;
    }
    if (EntityTags* tags = entity_tags(entity)) {
        tags->has_skin_tried = tags->has_skin_handed = tags->has_skin_noted = false;
    }
}

/// Part "r3skin" (read once, logged at first use).
bool skip_steps_on() {
    static const bool on = [] {
        const bool enabled = wpd_r2_enabled("r3skin");
        TL_LOG_INFO("wpd r3skin: gpu skinning step %s",
                    enabled ? "skipped while nothing it reads changed (TL_WPD_OFF=r3skin to walk "
                              "every frame)"
                            : "walks every frame (TL_WPD_OFF)");
        return enabled;
    }();
    return on;
}

/// A full walk at least this often, skipped or not.
constexpr unsigned kFullStepFrames = 30;
#endif

/// The suffix of guard()'s copies.
const char* const kCpuSuffix = "/tl_cpuskin";

/// Uniform vectors kept back from the bones for everything else a vertex
/// shader of this port's binds: matrices, lights, fog, texture transforms.
constexpr unsigned kOtherUniforms = 64;

/// What a submesh asks of a skinning shader.
struct SubmeshSkin {
    unsigned bones = 0;
    unsigned weights = 0;
};

/// `HardwareSkinningFactory`'s private `extractSkeletonData`, without the
/// side effects: blend data present, and how many bones and weights.
bool submesh_skin(const Ogre::Entity* entity, const Ogre::SubMesh* sub, SubmeshSkin& out) {
    const Ogre::Mesh* mesh = entity->getMesh().get();
    const Ogre::VertexData* data =
        sub->useSharedVertices ? mesh->sharedVertexData : sub->vertexData;
    if (data == nullptr || data->vertexDeclaration == nullptr) return false;
    const Ogre::VertexElement* weights =
        data->vertexDeclaration->findElementBySemantic(Ogre::VES_BLEND_WEIGHTS);
    const Ogre::VertexElement* indices =
        data->vertexDeclaration->findElementBySemantic(Ogre::VES_BLEND_INDICES);
    if (weights == nullptr || indices == nullptr) return false;
    out.weights = Ogre::VertexElement::getTypeCount(weights->getType());
    out.bones = static_cast<unsigned>(std::max(mesh->sharedBlendIndexToBoneIndexMap.size(),
                                               sub->blendIndexToBoneIndexMap.size()));
    return out.weights >= 1 && out.weights <= 4 && out.bones >= 1;
}

/// The technique RTSS builds a material's shaders from.
Ogre::Technique* source_technique(const Ogre::Material& material) {
    for (Ogre::Technique* technique : material.getTechniques()) {
        if (technique->getSchemeName() == Ogre::MSN_DEFAULT) return technique;
    }
    return nullptr;
}

/// Whether a technique's vertex program skins.
bool skins(const Ogre::Technique* technique) {
    if (technique == nullptr || technique->getNumPasses() == 0) return false;
    const Ogre::Pass* pass = technique->getPass(0);
    return pass->hasVertexProgram() && pass->getVertexProgram()->isSkeletalAnimationIncluded();
}

/// What a submesh's material would draw it with, for the log: the material,
/// the technique's scheme, its vertex program and whether that program skins.
std::string describe(Ogre::SubEntity* sub) {
    const Ogre::MaterialPtr& material = sub->getMaterial();
    if (!material) return "no material";
    const Ogre::Technique* technique = material->getBestTechnique(0, sub);
    std::string out = "'" + material->getName() + "'";
    if (technique == nullptr) return out + " has no usable technique";
    out += " draws with technique '" + technique->getSchemeName() + "'";
    if (technique->getNumPasses() == 0 || !technique->getPass(0)->hasVertexProgram()) {
        return out + ", no vertex program";
    }
    const Ogre::GpuProgramPtr& program = technique->getPass(0)->getVertexProgram();
    out += ", vertex program '" + program->getName() + "'";
    out += program->isSkeletalAnimationIncluded() ? " (skins)" : " (does not skin)";
    if (program->hasCompileError()) out += ", which failed to compile";
    return out;
}

/// The entity's materials and the round, as one number.
std::uint64_t signature(const Ogre::Entity* entity, std::uint64_t round) {
    std::uint64_t h = round * 0x9e3779b97f4a7c15ULL;
    for (const Ogre::SubEntity* sub : entity->getSubEntities()) {
        h ^= reinterpret_cast<std::uintptr_t>(sub->getMaterial().get()) + 0x9e3779b97f4a7c15ULL +
             (h << 6) + (h >> 2);
    }
    return h;
}

/// OGRE re-decides software or hardware skinning when a submesh's material is
/// set; this is the public way to make it decide again.
void reconsider(Ogre::Entity* entity) {
    if (entity->getNumSubEntities() == 0) return;
    Ogre::SubEntity* sub = entity->getSubEntity(0);
    sub->setMaterial(sub->getMaterial());
}

/// RTSS answers for the scheme MaterialManager has active, which after a frame
/// is whatever the last viewport drew with. This port draws everything with
/// the generator's.
class ShaderScheme {
public:
    ShaderScheme() : was_(Ogre::MaterialManager::getSingleton().getActiveScheme()) {
        Ogre::MaterialManager::getSingleton().setActiveScheme(Ogre::MSN_SHADERGEN);
    }
    ~ShaderScheme() { Ogre::MaterialManager::getSingleton().setActiveScheme(was_); }
    ShaderScheme(const ShaderScheme&) = delete;
    ShaderScheme& operator=(const ShaderScheme&) = delete;

private:
    Ogre::String was_;
};

}  // namespace

bool GpuSkinning::enabled() { return g_enabled; }

void GpuSkinning::set_enabled(bool on) {
    if (g_enabled == on) return;
    g_enabled = on;
    TL_LOG_INFO("gpu skinning: %s", on ? "on" : "off");
}

void GpuSkinning::start(Ogre::RTShader::ShaderGenerator* generator) {
    generator_ = generator;
    available_ = false;
    if (generator_ == nullptr ||
        Ogre::RTShader::HardwareSkinningFactory::getSingletonPtr() == nullptr) {
        TL_LOG_INFO("gpu skinning: unavailable (no RTSS skinning); characters skin on the CPU");
        return;
    }
    // RTSS's own condition: its skinning shader needs GLSL ES 3.00 on GLES.
    if (generator_->getTargetLanguage() == "glsles" &&
        !Ogre::GpuProgramManager::getSingleton().isSyntaxSupported("glsl300es")) {
        TL_LOG_INFO("gpu skinning: unavailable (no glsl300es); characters skin on the CPU");
        return;
    }
    // Three uniform vectors a bone (a 3x4 matrix), out of what the device
    // gives a vertex shader, less what the rest of the shader binds.
    unsigned vectors = 0;
    if (const Ogre::RenderSystem* rs = Ogre::Root::getSingleton().getRenderSystem()) {
        if (const Ogre::RenderSystemCapabilities* caps = rs->getCapabilities()) {
            vectors = caps->getConstantFloatCount(Ogre::GPT_VERTEX_PROGRAM);
        }
    }
    max_bones_ = vectors > kOtherUniforms ? (vectors - kOtherUniforms) / 3 : 0;
    max_bones_ = std::min<unsigned>(max_bones_, OGRE_MAX_NUM_BONES - 1);
    if (max_bones_ == 0) {
        TL_LOG_INFO("gpu skinning: unavailable (%u vertex uniforms); characters skin on the CPU",
                    vectors);
        return;
    }
    Ogre::RTShader::HardwareSkinningFactory::setMaxCalculableBoneCount(
        static_cast<Ogre::ushort>(max_bones_));
    available_ = true;
    TL_LOG_INFO("gpu skinning: available, up to %u bones a submesh (%u vertex uniforms); %s",
                max_bones_, vectors, g_enabled ? "on" : "off");
}

void GpuSkinning::stop() {
    // MaterialPtrs, and they must go while the MaterialManager is still there.
    marked_.clear();
    cpu_copies_.clear();
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    ++marked_version_;
    agree_memo_.clear();
#endif
    generator_ = nullptr;
    available_ = false;
    active_ = false;
}

bool GpuSkinning::mark(const Ogre::MaterialPtr& material, unsigned bones, unsigned weights) {
    const auto found = marked_.find(material.get());
    // One weight count to a material: the shader reads exactly that many, so
    // a mesh with fewer would take the unused components as weights.
    if (found != marked_.end() && found->second.weights != weights) {
        refusal_ = "its material already skins for another weight count";
        return false;
    }

    Ogre::Technique* source = source_technique(*material);
    if (source == nullptr || source->getNumPasses() == 0) {
        refusal_ = "its material has no default technique";
        return false;
    }
    for (const Ogre::Pass* pass : source->getPasses()) {
        if (pass->isProgrammable()) {  // its own shaders, not RTSS's
            refusal_ = "its material carries its own shaders";
            return false;
        }
    }
    if (!generator_->createShaderBasedTechnique(*material, Ogre::MSN_DEFAULT,
                                                Ogre::MSN_SHADERGEN)) {
        refusal_ = "RTSS would not make its material a technique";
        return false;
    }

    const unsigned want = found != marked_.end() ? std::max(found->second.bones, bones) : bones;
    bool changed = found == marked_.end() || want != found->second.bones;
    if (!apply(*material, want, weights, changed)) {
        refusal_ = "RTSS has no render state for its material";
        return false;
    }
    if (changed) generator_->invalidateMaterial(Ogre::MSN_SHADERGEN, *material);
    marked_[material.get()] = Marked{material, want, weights};
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    ++marked_version_;
#endif
    return true;
}

bool GpuSkinning::apply(const Ogre::Material& material, unsigned bones, unsigned weights,
                        bool& changed) {
    const Ogre::Technique* source = source_technique(material);
    if (source == nullptr) return false;
    for (size_t i = 0; i < source->getNumPasses(); ++i) {
        // The shader generator numbers passes in 16 bits.
        Ogre::RTShader::RenderState* state =
            generator_->getRenderState(Ogre::MSN_SHADERGEN, material, static_cast<Ogre::uint16>(i));
        if (state == nullptr) return false;
        Ogre::RTShader::SubRenderState* skin =
            state->getSubRenderState(Ogre::RTShader::SRS_HARDWARE_SKINNING);
        bool fresh = false;
        if (skin == nullptr) {
            // RTSS's entry for the material was made again since it was marked.
            skin = generator_->createSubRenderState(Ogre::RTShader::SRS_HARDWARE_SKINNING);
            state->addTemplateSubRenderState(skin);
            fresh = true;
            changed = true;
        }
        if (fresh || changed) {
            skin->setParameter("type", "linear");
            skin->setParameter("max_bone_count", std::to_string(bones));
            skin->setParameter("weight_count", std::to_string(weights));
        }
    }
    return true;
}

void GpuSkinning::regenerating(const Ogre::Material& material) {
    if (!active_ || generator_ == nullptr) return;
    const auto found = marked_.find(&material);
    if (found == marked_.end()) return;
    // RTSS dropped the material's shaders and is about to write new ones (`apply_rim_light()`
    // does, for every placed character's materials); without its skinning back first, every
    // entity on the GPU wearing it would draw its bind pose until step() noticed.
    bool changed = false;
    apply(material, found->second.bones, found->second.weights, changed);
}

bool GpuSkinning::gpu_skin(const Ogre::Renderable* renderable, unsigned& bones,
                           unsigned& weights) const {
    const auto* sub = dynamic_cast<const Ogre::SubEntity*>(renderable);
    if (sub == nullptr) return false;
    Ogre::Entity* entity = sub->getParent();
    if (!entity->hasSkeleton() || !entity->isHardwareAnimationEnabled()) return false;
    SubmeshSkin skin;
    if (!submesh_skin(entity, sub->getSubMesh(), skin)) return false;
    bones = skin.bones;
    weights = skin.weights;
    return true;
}

Ogre::MaterialPtr GpuSkinning::weight_variant(const Ogre::MaterialPtr& held, unsigned weights) {
    auto& materials = Ogre::MaterialManager::getSingleton();
    const std::string name = held->getName() + "/tl_w" + std::to_string(weights);
    Ogre::MaterialPtr variant = materials.getByName(name, held->getGroup());
    if (variant) {
        // Taken again from `held` every time: the wardrobe replaces the skin
        // texture and the rim light adds a unit to the material it was given.
        // Its mark stays: other submeshes still wear it, and mark() skins for
        // the most bones any of them asked (a worn set's boots ask 8 of the
        // copy the Destroyer's gloves skin 18 with).
        if (generator_ != nullptr) generator_->removeAllShaderBasedTechniques(*variant);
        held->copyDetailsTo(variant);
    } else {
        variant = held->clone(name);
    }
    // Not the shaders RTSS made for `held`, which skin for its own count; mark()
    // has RTSS make this one's.
    for (unsigned t = variant->getNumTechniques(); t-- > 0;) {
        if (variant->getTechnique(t)->getSchemeName() != Ogre::MSN_DEFAULT)
            variant->removeTechnique(t);
    }
    variant->load();
    return variant;
}

bool GpuSkinning::weights_agree(const Ogre::Entity* entity) const {
    for (const Ogre::SubEntity* sub : entity->getSubEntities()) {
        SubmeshSkin skin;
        if (!submesh_skin(entity, sub->getSubMesh(), skin)) return false;
        const auto found = marked_.find(sub->getMaterial().get());
        if (found == marked_.end() || found->second.weights != skin.weights) return false;
        // A shader with fewer bones than the submesh indexes reads past its
        // bone array: vertices thrown off as spikes.
        if (found->second.bones < skin.bones) return false;
    }
    return true;
}

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
bool GpuSkinning::weights_agree_memo(const Ogre::Entity* entity) {
    static const bool on = [] {
        const bool enabled = wpd_r2_enabled("skin");
        TL_LOG_INFO("wpd skin: weights_agree %s",
                    enabled ? "remembered per entity (TL_WPD_OFF=skin to ask every frame)"
                            : "asked every frame (TL_WPD_OFF)");
        return enabled;
    }();
    if (!on) return weights_agree(entity);
    const Ogre::Mesh* mesh = entity->getMesh().get();
    const size_t mesh_state = mesh != nullptr ? mesh->getStateCount() : 0;
    const auto& subs = entity->getSubEntities();
    AgreeMemo& memo = agree_memo_[entity];
    memo.seen = steps_;
    bool same = memo.valid && memo.mesh == mesh && memo.mesh_state == mesh_state &&
                memo.marked_version == marked_version_ && memo.materials.size() == subs.size();
    for (size_t i = 0; same && i < subs.size(); ++i) {
        same = memo.materials[i] == subs[i]->getMaterial().get();
    }
    if (same) {
        if (wpd_r2_check() && weights_agree(entity) != memo.agree) {
            if (++agree_mismatches_ <= 8) {
                TL_LOG_WARN("wpd skin check: '%s' remembered weights_agree %d, now %d",
                            mesh != nullptr ? mesh->getName().c_str() : "?", memo.agree ? 1 : 0,
                            memo.agree ? 0 : 1);
            }
        }
        return memo.agree;
    }
    memo.valid = true;
    memo.mesh = mesh;
    memo.mesh_state = mesh_state;
    memo.marked_version = marked_version_;
    memo.materials.resize(subs.size());
    for (size_t i = 0; i < subs.size(); ++i) memo.materials[i] = subs[i]->getMaterial().get();
    memo.agree = weights_agree(entity);
    return memo.agree;
}
#endif

bool GpuSkinning::hand_over(Ogre::Entity* entity) {
    // Every submesh first, before any material changes: all or nothing.
    const unsigned count = static_cast<unsigned>(entity->getNumSubEntities());
    std::vector<SubmeshSkin> skin(count);
    std::vector<Ogre::MaterialPtr> held(count);
    for (unsigned i = 0; i < count; ++i) {
        const Ogre::SubEntity* sub = entity->getSubEntity(i);
        if (!submesh_skin(entity, sub->getSubMesh(), skin[i])) {
            refusal_ = "a submesh has no blend weights or indices";
            return false;
        }
        if (skin[i].bones > max_bones_) {
            refusal_ = "a submesh has more bones than the shader takes";
            return false;
        }
        held[i] = sub->getMaterial();
        if (!held[i]) {
            refusal_ = "a submesh has no material";
            return false;
        }
    }
    // One weight count to a material, so a submesh whose material skins (or is about to, for an
    // earlier submesh) for another count wears a copy for its own: the wardrobe gives the body's
    // skin material to the hair's neck too.
    std::vector<Ogre::MaterialPtr> wear(held);
    for (unsigned i = 0; i < count; ++i) {
        const auto found = marked_.find(held[i].get());
        bool clash = found != marked_.end() && found->second.weights != skin[i].weights;
        for (unsigned j = 0; j < i && !clash; ++j) {
            clash = wear[j] == held[i] && skin[j].weights != skin[i].weights;
        }
        if (!clash) continue;
        for (unsigned j = 0; j < i; ++j) {
            if (held[j] == held[i] && skin[j].weights == skin[i].weights && wear[j] != held[i]) {
                wear[i] = wear[j];
                break;
            }
        }
        if (wear[i] == held[i]) wear[i] = weight_variant(held[i], skin[i].weights);
        if (!wear[i]) {
            refusal_ = "no copy of its material for another weight count";
            return false;
        }
    }
    for (unsigned i = 0; i < count; ++i) {
        if (wear[i] != held[i]) entity->getSubEntity(i)->setMaterial(wear[i]);
    }
    for (unsigned i = 0; i < count; ++i) {
        if (!mark(wear[i], skin[i].bones, skin[i].weights)) {
            // Those already marked stay so; this entity stays on the CPU, and
            // guard() keeps its marked ones from drawing with a skinning shader.
            return false;
        }
    }
    reconsider(entity);
    return true;
}

void GpuSkinning::unmark_all() {
    for (auto& entry : marked_) {
        const Ogre::MaterialPtr& material = entry.second.material;
        const Ogre::Technique* source = source_technique(*material);
        if (source == nullptr) continue;
        for (size_t i = 0; i < source->getNumPasses(); ++i) {
            Ogre::RTShader::RenderState* state = generator_->getRenderState(
                Ogre::MSN_SHADERGEN, *material, static_cast<Ogre::uint16>(i));
            if (state == nullptr) continue;
            if (Ogre::RTShader::SubRenderState* skin =
                    state->getSubRenderState(Ogre::RTShader::SRS_HARDWARE_SKINNING)) {
                state->removeSubRenderState(skin);
            }
        }
        generator_->invalidateMaterial(Ogre::MSN_SHADERGEN, *material);
    }
    marked_.clear();
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    ++marked_version_;
#endif
}

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
GpuSkinning::SkipKey GpuSkinning::skip_key(Ogre::SceneManager* scene, bool wanted) const {
    SkipKey key;
    key.epoch = Ogre::_tlEpoch();
    skinned_entities().of(scene);  // the list made now, so its version is this frame's
    key.listed = skinned_entities().version();
    key.marked = marked_version_;
    key.round = round_;
    key.scene = scene;
    key.scheme = Ogre::MaterialManager::getSingleton()._getActiveSchemeIndex();
    key.active = active_;
    key.wanted = wanted;
    return key;
}
#endif

void GpuSkinning::step(Ogre::SceneManager* scene) {
    if (!available_ || scene == nullptr) return;
    const bool wanted = g_enabled;
    if (wanted != active_) {
        if (!wanted) unmark_all();
        active_ = wanted;
        ++round_;
    }
    const ShaderScheme scheme;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    static const bool tl_wqc_diag = std::getenv("TL_WQC_DIAG") != nullptr;
    static unsigned tl_wqc_diag_steps = 0;
    if (tl_wqc_diag && tl_wqc_diag_steps++ % 90 == 0) {
        for (Ogre::Entity* entity : skinned_entities().of(scene)) {
            const std::string& mesh = entity->getMesh()->getName();
            if (mesh.find("player") == std::string::npos) continue;
            std::string subs;
            for (Ogre::SubEntity* sub : entity->getSubEntities()) {
                subs += " [" + sub->getMaterial()->getName() +
                        (skins(sub->getMaterial()->getBestTechnique(0, sub)) ? " skins]" : " plain]");
            }
            TL_LOG_INFO("wqc diag: step %u '%s' gpu %d%s", tl_wqc_diag_steps - 1, mesh.c_str(),
                        entity->isHardwareAnimationEnabled() ? 1 : 0, subs.c_str());
        }
    }
#endif
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    // PORT (ArkOS speed, wpd r3skin): nothing the walk reads has moved since a full walk that
    // changed nothing: the same verdicts, so skinned_/on_gpu_ stand. TL_WPD_CHECK walks anyway
    // and warns if such a walk would have done anything.
    const SkipKey key = skip_key(scene, wanted);
    if (key.epoch != last_epoch_) ++epoch_moves_;
    last_epoch_ = key.epoch;
    const bool may_skip = skip_steps_on() && skip_valid_ && key == skip_key_ &&
                          ++frames_since_full_ < kFullStepFrames;
    if (may_skip) ++skip_steps_;
    if (!may_skip) {
        frames_since_full_ = 0;
        ++full_steps_;
    }
    if (may_skip && !wpd_r2_check()) return;
    bool wrote = false;
    ++steps_;
#endif
    size_t on_gpu = 0;
    size_t skinned = 0;
    size_t handed = 0;
    for (Ogre::Entity* entity : skinned_entities().of(scene)) {
        if (!entity->hasSkeleton() || entity->hasVertexAnimation()) continue;
        ++skinned;

        if (entity->isHardwareAnimationEnabled()) {
            // On the GPU. Still so only while every material's shader skins:
            // one RTSS rebuilt without its skinning (a redeclared script) would
            // otherwise be handed bones it does not read, and draw the bind pose.
            bool intact = active_;
            for (Ogre::SubEntity* sub : entity->getSubEntities()) {
                if (!intact) break;
                intact = skins(sub->getMaterial()->getBestTechnique(0, sub));
            }
            // And for its own weight and bone counts: the wardrobe puts the body's
            // skin material back on a submesh that was wearing a weight_variant().
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
            intact = intact && weights_agree_memo(entity);
#else
            intact = intact && weights_agree(entity);
#endif
            if (intact) {
                ++on_gpu;
                continue;
            }
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
            wrote = true;
#endif
            if (refit(entity)) ++handed;
            continue;
        }
        if (!active_) continue;

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
        const std::uint64_t now = signature(entity, round_);
        if (skin_mark_is(entity, SkinMark::Tried, now)) {
#else
        Ogre::UserObjectBindings& tags = entity->getUserObjectBindings();
        const std::uint64_t now = signature(entity, round_);
        const Ogre::Any& tried = tags.getUserAny(kTriedKey);
        if (tried.has_value() && Ogre::any_cast<std::uint64_t>(tried) == now) {
#endif
            // Handed over at this signature, and still not on the GPU: OGRE
            // decided against it when the materials were set (a technique
            // that did not skin at that moment), and nothing asks it again.
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
            if (!wpc_off()) {
                if (skin_mark_is(entity, SkinMark::Noted, now)) continue;
            }
#endif
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
            if (skin_mark_is(entity, SkinMark::Handed, now)) {
#else
            const Ogre::Any& handed_at = tags.getUserAny(kHandedKey);
            if (handed_at.has_value() && Ogre::any_cast<std::uint64_t>(handed_at) == now) {
#endif
                std::string why = "every material skins, yet OGRE did not take it";
                for (Ogre::SubEntity* sub : entity->getSubEntities()) {
                    if (!skins(sub->getMaterial()->getBestTechnique(0, sub))) {
                        why = describe(sub);
                        break;
                    }
                }
                note(entity, "was handed over but OGRE still skins it on the CPU: " + why);
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
                if (!wpc_off()) {
                    skin_mark_set(entity, SkinMark::Noted, now);
                    wrote = true;
                }
#endif
            }
            continue;
        }
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
        skin_mark_set(entity, SkinMark::Tried, now);
        wrote = true;
        refusal_ = nullptr;
        if (hand_over(entity)) {
            ++handed;
            skin_mark_set(entity, SkinMark::Handed, now);
#else
        tags.setUserAny(kTriedKey, Ogre::Any(now));
        refusal_ = nullptr;
        if (hand_over(entity)) {
            ++handed;
            tags.setUserAny(kHandedKey, Ogre::Any(now));
#endif
        } else if (refusal_ != nullptr) {
            note(entity, std::string("stays on the CPU: ") + refusal_);
        }
    }
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    for (auto it = agree_memo_.begin(); it != agree_memo_.end();) {
        if (it->second.seen != steps_) {
            it = agree_memo_.erase(it);
        } else {
            ++it;
        }
    }
#endif
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    {
        // Clean only if the walk changed nothing and nothing moved under it (a technique RTSS
        // made while asked, a hand-over's materials): then the next walk would answer the same.
        const SkipKey after = skip_key(scene, wanted);
        const bool clean = !wrote && handed == 0 && after == key;
        if (may_skip && (!clean || skinned != skinned_ || on_gpu != on_gpu_)) {
            // TL_WPD_CHECK: a walk the skip would have left out did something.
            if (++skip_mismatches_ <= 8) {
                TL_LOG_WARN("wpd r3skin check: a skipped step would have %s (handed %zu, "
                            "skinned %zu->%zu, on gpu %zu->%zu)",
                            wrote ? "written marks" : "changed state", handed, skinned_,
                            skinned, on_gpu_, on_gpu);
            }
        }
        skip_valid_ = clean;
        skip_key_ = after;
        last_epoch_ = after.epoch;
        if (wpd_r2_check()) {
            const auto now = std::chrono::steady_clock::now();
            if (now - skip_report_ >= std::chrono::seconds(5)) {
                TL_LOG_INFO("wpd r3skin check: %lu full steps, %lu skippable, %lu with a "
                            "mismatch; epoch moved in %lu steps (5 s)",
                            full_steps_, skip_steps_, skip_mismatches_, epoch_moves_);
                full_steps_ = skip_steps_ = epoch_moves_ = 0;
                skip_report_ = now;
            }
        }
    }
#endif
    skinned_ = skinned;
    on_gpu_ = on_gpu;
    if (handed > 0) {
        TL_LOG_INFO("gpu skinning: %zu entit%s handed over, %zu already on the GPU", handed,
                    handed == 1 ? "y" : "ies", on_gpu);
    }
}

bool GpuSkinning::refit(Ogre::Entity* entity) {
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    skin_marks_erase(entity);
#else
    entity->getUserObjectBindings().eraseUserAny(kTriedKey);
    entity->getUserObjectBindings().eraseUserAny(kHandedKey);
#endif
    std::string why = "its weight or bone counts no longer agree";
    bool skins_all = true;
    for (Ogre::SubEntity* sub : entity->getSubEntities()) {
        if (!skins(sub->getMaterial()->getBestTechnique(0, sub))) {
            why = "no longer skins: " + describe(sub);
            skins_all = false;
            break;
        }
    }
    // A material that still skins keeps OGRE skinning the entity on the GPU, whatever this
    // says: with a shader for other weights (vertices thrown off as spikes) or fewer bones
    // (OGRE writes the submesh's bone matrices past the shader's array, into the heap). So
    // fitted again now, as a fresh hand-over does it.
    if (active_ && skins_all) {
        refusal_ = nullptr;
        if (hand_over(entity)) {
            note(entity, "was fitted again, " + why);
            return true;
        }
        why += std::string(", and could not be fitted again: ") +
               (refusal_ != nullptr ? refusal_ : "?");
    }
    // Back to the CPU for now, and looked at afresh next frame.
    if (active_) note(entity, "went back to the CPU, " + why);
    reconsider(entity);
    return false;
}

void GpuSkinning::note(const Ogre::Entity* entity, const std::string& what) {
    // Once a run for each mesh and message.
    const std::string& mesh = entity->getMesh()->getName();
    if (refusals_logged_.insert(mesh + '|' + what).second) {
        TL_LOG_INFO("gpu skinning: '%s' %s", mesh.c_str(), what.c_str());
    }
}

Ogre::Technique* GpuSkinning::cpu_technique(Ogre::Renderable* renderable) {
    const Ogre::MaterialPtr& held = renderable->getMaterial();
    if (!held) return nullptr;
    auto found = cpu_copies_.find(held.get());
    if (found == cpu_copies_.end()) {
        auto& materials = Ogre::MaterialManager::getSingleton();
        const std::string name = held->getName() + kCpuSuffix;
        Ogre::MaterialPtr copy = materials.getByName(name, held->getGroup());
        if (!copy) {
            copy = held->clone(name);
            // Not the shaders RTSS made for the original - they skin - but its
            // source technique, from which RTSS makes ones that do not.
            for (unsigned t = copy->getNumTechniques(); t-- > 0;) {
                if (copy->getTechnique(t)->getSchemeName() != Ogre::MSN_DEFAULT) {
                    copy->removeTechnique(t);
                }
            }
            if (generator_ != nullptr) generator_->removeAllShaderBasedTechniques(*copy);
            copy->load();
        }
        found = cpu_copies_.emplace(held.get(), std::make_pair(held, copy)).first;
    }
    Ogre::Material& copy = *found->second.second;
    // A copy unloaded since it was made (a material reload) has no technique until loaded again,
    // and nothing else loads it; without this the submesh kept the skinning shader.
    if (!copy.isLoaded()) copy.load();
    return copy.getBestTechnique(0, renderable);
}

bool GpuSkinning::material_fits(const Ogre::SubEntity* sub) const {
    SubmeshSkin skin;
    if (!submesh_skin(sub->getParent(), sub->getSubMesh(), skin)) return true;
    const auto found = marked_.find(sub->getMaterial().get());
    // Unmarked: nothing is known of its shader, and it is left as it is.
    return found == marked_.end() ||
           (found->second.weights == skin.weights && found->second.bones >= skin.bones);
}

Ogre::Technique* GpuSkinning::fitting_technique(Ogre::SubEntity* sub) const {
    SubmeshSkin skin;
    if (!submesh_skin(sub->getParent(), sub->getSubMesh(), skin)) return nullptr;
    const auto fits = [&](const Ogre::Material* material) {
        const auto found = marked_.find(material);
        return found != marked_.end() && found->second.weights == skin.weights &&
               found->second.bones >= skin.bones;
    };
    const Ogre::MaterialPtr& held = sub->getMaterial();
    // Unmarked: nothing is known of its shader, and it is left as it is.
    if (!held || fits(held.get()) || marked_.find(held.get()) == marked_.end()) return nullptr;
    // The material weight_variant() copied from, and its copy for this weight count.
    std::string base = held->getName();
    const size_t cut = base.rfind("/tl_w");
    if (cut != std::string::npos) base.erase(cut);
    auto& materials = Ogre::MaterialManager::getSingleton();
    for (const std::string& name : {base + "/tl_w" + std::to_string(skin.weights), base}) {
        const Ogre::MaterialPtr candidate = materials.getByName(name, held->getGroup());
        if (!candidate || !fits(candidate.get())) continue;
        if (Ogre::Technique* technique = candidate->getBestTechnique(0, sub)) return technique;
    }
    return nullptr;
}

void GpuSkinning::guard(Ogre::Renderable* renderable, Ogre::Technique** technique) {
    if (!available_ || renderable == nullptr || technique == nullptr || !skins(*technique)) return;
    // Anything but a submesh of an entity skinned on the GPU: one the CPU
    // skins, one with no skeleton, or the merged scenery sharing a material.
    auto* sub = dynamic_cast<Ogre::SubEntity*>(renderable);
    if (sub != nullptr && sub->getParent()->isHardwareAnimationEnabled()) {
        // On the GPU, but its material skins for another weight count or fewer bones: a
        // material set since step() looked (the wardrobe's, the inventory doll copying the
        // player's every frame). That shader throws the vertices off as spikes; the copy
        // marked for this submesh draws it as it is.
        if (Ogre::Technique* fitting = fitting_technique(sub)) {
            *technique = fitting;
            return;
        }
        // Nothing fits it yet (step() fits it at the frame's end): its shader's bone array may be
        // smaller than the submesh's bones, and OGRE would write past it. Unskinned this once.
        if (!material_fits(sub)) {
            if (Ogre::Technique* plain = cpu_technique(renderable)) *technique = plain;
        }
        return;
    }
    if (Ogre::Technique* plain = cpu_technique(renderable)) *technique = plain;
}

}  // namespace tl::render
