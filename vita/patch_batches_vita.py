#!/usr/bin/env python3
"""Fewer draw calls for the scenery, which was 185 of the town's 307. Run after the other patchers; safe to re-run.

usage: patch_batches_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1]); O = "external/ogre/OgreMain/"

def edit(path, *pairs):
    p = root / path; s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(encoding="utf-8"): p.write_text(s, encoding="utf-8")

# 1. A batch knows its own box: one that is out of the view is not drawn, whatever its region is.
edit(O + "include/OgreStaticGeometry.h",
     ("            /// Maximum vertex indexable\n            size_t mMaxVertexIndex;\n        public:\n",
      "            /// Maximum vertex indexable\n            size_t mMaxVertexIndex;\n"
      "            /// PS Vita: the batch's own box, about its region's centre\n            AxisAlignedBox mTlBox;\n        public:\n"
      "            const AxisAlignedBox& _tlGetBox(void) const { return mTlBox; }\n"))
edit(O + "src/OgreStaticGeometry.cpp",
     ("                            *pDstReal++ = tmp.x;\n                            *pDstReal++ = tmp.y;\n                            *pDstReal++ = tmp.z;\n                            break;\n                        case VES_NORMAL:\n",
      "                            mTlBox.merge(tmp);\n"
      "                            *pDstReal++ = tmp.x;\n                            *pDstReal++ = tmp.y;\n                            *pDstReal++ = tmp.z;\n                            break;\n                        case VES_NORMAL:\n"),
     ("        for (i = mGeometryBucketList.begin(); i != iend; ++i)\n        {\n            queue->addRenderable(*i, group);\n        }\n",
      """        const bool tlTest = region->mCamera && region->getParentNode();
        const Affine3 tlWorld = tlTest ? region->_getParentNodeFullTransform() : Affine3::IDENTITY;
        for (i = mGeometryBucketList.begin(); i != iend; ++i)
        {
            if (tlTest && (*i)->_tlGetBox().isFinite())
            {
                AxisAlignedBox box = (*i)->_tlGetBox();
                box.transform(tlWorld);
                if (!region->mCamera->isVisible(box))
                    continue;
            }
            queue->addRenderable(*i, group);
        }
"""))
# 2. The regions' grid, and materials that are the same under several names.
edit("src/render/renderer.cpp",
     ("""    size_t triangles = 0;
    for (const BakeablePiece& piece : bakeable_room_pieces) {
        Ogre::Entity* entity = piece.entity;""", """    // PORT: the regions' grid starts beside the level, not in its middle. From OGRE's own origin the
    // town's centre was the corner eight regions met at, and every material a batch in each. A level
    // of many triangles (a mine floor has up to three times the town's) is cut in slices along its
    // longer side, so that not all of it is drawn at once.
    constexpr size_t kSliceTriangles = 150000;
    Ogre::AxisAlignedBox extent;
    size_t all_triangles = 0;
    for (const BakeablePiece& piece : bakeable_room_pieces) {
        const Ogre::SceneNode* node = piece.entity->getParentSceneNode();
        if (node == nullptr || !piece.entity->getVisible()) continue;
        const Ogre::AxisAlignedBox& own = piece.entity->getMesh()->getBounds();
        Ogre::AxisAlignedBox box(own);
        box.transform(node->_getFullTransform());
        extent.merge(box);
        for (const Ogre::SubMesh* sub : piece.entity->getMesh()->getSubMeshes()) {
            if (sub->indexData) all_triangles += sub->indexData->indexCount / 3;
        }
    }
    if (extent.isFinite()) {
        const Ogre::Vector3 size = extent.getSize() + Ogre::Vector3(2.0f);
        const int longer = size.x >= size.z ? 0 : 2;
        const size_t slices = std::min<size_t>(all_triangles / kSliceTriangles + 1, 6);
        Ogre::Vector3 region(std::max(1000.0f, size.x), std::max(1000.0f, size.y), std::max(1000.0f, size.z));
        if (slices > 1) region[longer] = size[longer] / static_cast<float>(slices);
        for (Set& set : sets) {
            set.geometry->setRegionDimensions(region);
            set.geometry->setOrigin(extent.getMinimum() - Ogre::Vector3(1.0f));
        }
        TL_LOG_INFO("static scenery: the level is %.0f x %.0f x %.0f, %u slice(s)",
                    static_cast<double>(size.x), static_cast<double>(size.y),
                    static_cast<double>(size.z), slices);
    }
    // PORT: and what looks the same is one batch: the town's `town_building_02` alone came in under
    // seven materials' names.
    const size_t same_looks = share_equal_materials(bakeable_room_pieces);

    size_t triangles = 0;
    for (const BakeablePiece& piece : bakeable_room_pieces) {
        Ogre::Entity* entity = piece.entity;"""),
     ("""        "stgeompost_, %u region(s), %u triangles; %u bakeable of %u room pieces",
        sets[0].pieces, sets[1].pieces, sets[2].pieces, regions, triangles,
        bakeable_room_pieces.size(), room_piece_meshes.size());
""", """        "stgeompost_, %u region(s), %u triangles; %u bakeable of %u room pieces; %u material(s) "
        "drawn with another that looks the same",
        sets[0].pieces, sets[1].pieces, sets[2].pieces, regions, triangles,
        bakeable_room_pieces.size(), room_piece_meshes.size(), same_looks);
"""),
     ("// CLevel::bake, its room pieces: every\n", """namespace {

// Not LayerBlendModeEx's own ==: it compares the manual arguments too, which are never set in most.
bool same_blend(const Ogre::LayerBlendModeEx& a, const Ogre::LayerBlendModeEx& b) {
    return a.blendType == b.blendType && a.operation == b.operation && a.source1 == b.source1 &&
           a.source2 == b.source2 && a.operation != Ogre::LBX_BLEND_MANUAL && a.source1 != Ogre::LBS_MANUAL &&
           a.source2 != Ogre::LBS_MANUAL;
}

bool same_unit(const Ogre::TextureUnitState& a, const Ogre::TextureUnitState& b) {
    if (a.getContentType() != b.getContentType() || a.getNumFrames() != 1 || b.getNumFrames() != 1 ||
        a.getTextureName() != b.getTextureName() || a.getTextureCoordSet() != b.getTextureCoordSet() ||
        !same_blend(a.getColourBlendMode(), b.getColourBlendMode()) ||
        !same_blend(a.getAlphaBlendMode(), b.getAlphaBlendMode()) ||
        a.getTextureTransform() != b.getTextureTransform() || a.getTextureType() != b.getTextureType() ||
        a.isHardwareGammaEnabled() != b.isHardwareGammaEnabled() || a.getGamma() != b.getGamma()) {
        return false;
    }
    const Ogre::Sampler& s = *a.getSampler();
    const Ogre::Sampler& t = *b.getSampler();
    const Ogre::Sampler::UVWAddressingMode& u = s.getAddressingMode();
    const Ogre::Sampler::UVWAddressingMode& v = t.getAddressingMode();
    if (u.u != v.u || u.v != v.v || u.w != v.w || s.getBorderColour() != t.getBorderColour() ||
        s.getFiltering(Ogre::FT_MIN) != t.getFiltering(Ogre::FT_MIN) ||
        s.getFiltering(Ogre::FT_MAG) != t.getFiltering(Ogre::FT_MAG) ||
        s.getFiltering(Ogre::FT_MIP) != t.getFiltering(Ogre::FT_MIP) || s.getAnisotropy() != t.getAnisotropy() ||
        s.getMipmapBias() != t.getMipmapBias() || s.getCompareEnabled() != t.getCompareEnabled()) {
        return false;
    }
    // What a controller moves keeps its own material.
    const auto& e = a.getEffects();
    const auto& f = b.getEffects();
    if (e.size() != f.size()) return false;
    for (auto i = e.begin(), j = f.begin(); i != e.end(); ++i, ++j) {
        if (i->first != j->first || i->second.subtype != j->second.subtype || i->second.frustum != j->second.frustum ||
            i->second.controller != nullptr || j->second.controller != nullptr) {
            return false;
        }
    }
    return true;
}

bool same_pass(const Ogre::Pass& a, const Ogre::Pass& b) {
    if (a.isTransparent() || b.isTransparent() || a.isProgrammable() || b.isProgrammable()) return false;
    if (a.getAmbient() != b.getAmbient() || a.getDiffuse() != b.getDiffuse() || a.getSpecular() != b.getSpecular() ||
        a.getEmissive() != b.getEmissive() || a.getShininess() != b.getShininess() ||
        a.getVertexColourTracking() != b.getVertexColourTracking() || a.getLightingEnabled() != b.getLightingEnabled() ||
        a.getSourceBlendFactor() != b.getSourceBlendFactor() || a.getDestBlendFactor() != b.getDestBlendFactor() ||
        a.getSourceBlendFactorAlpha() != b.getSourceBlendFactorAlpha() ||
        a.getDestBlendFactorAlpha() != b.getDestBlendFactorAlpha() ||
        a.getSceneBlendingOperation() != b.getSceneBlendingOperation() ||
        a.getDepthCheckEnabled() != b.getDepthCheckEnabled() || a.getDepthWriteEnabled() != b.getDepthWriteEnabled() ||
        a.getDepthFunction() != b.getDepthFunction() || a.getDepthBiasConstant() != b.getDepthBiasConstant() ||
        a.getDepthBiasSlopeScale() != b.getDepthBiasSlopeScale() || a.getCullingMode() != b.getCullingMode() ||
        a.getManualCullingMode() != b.getManualCullingMode() || a.getShadingMode() != b.getShadingMode() ||
        a.getPolygonMode() != b.getPolygonMode() || a.getAlphaRejectFunction() != b.getAlphaRejectFunction() ||
        a.getAlphaRejectValue() != b.getAlphaRejectValue() || a.getFogOverride() != b.getFogOverride() ||
        a.getFogOverride() || a.getMaxSimultaneousLights() != b.getMaxSimultaneousLights() ||
        a.getStartLight() != b.getStartLight() || a.getLightMask() != b.getLightMask() ||
        a.getIteratePerLight() != b.getIteratePerLight() || a.getPassIterationCount() != b.getPassIterationCount() ||
        a.getNumTextureUnitStates() != b.getNumTextureUnitStates()) {
        return false;
    }
    const Ogre::ColourBlendState& s = a.getBlendState();
    const Ogre::ColourBlendState& t = b.getBlendState();
    if (s.writeR != t.writeR || s.writeG != t.writeG || s.writeB != t.writeB || s.writeA != t.writeA) return false;
    for (unsigned i = 0; i < a.getNumTextureUnitStates(); ++i) {
        if (!same_unit(*a.getTextureUnitState(i), *b.getTextureUnitState(i))) return false;
    }
    return true;
}

/// Names a material is told apart by elsewhere: add_light_pass() skips `nolight`, and `shadow` receives them.
int told_by_name(const Ogre::Material& material) {
    std::string name = material.getName();
    Ogre::StringUtil::toLowerCase(name);
    return (name.find("nolight") != std::string::npos ? 1 : 0) + (name.find("shadow") != std::string::npos ? 2 : 0);
}

bool same_look(const Ogre::Material& a, const Ogre::Material& b) {
    if (a.getNumTechniques() == 0 || b.getNumTechniques() == 0 || a.getLodValues().size() > 1 || b.getLodValues().size() > 1 ||
        a.getReceiveShadows() != b.getReceiveShadows() ||
        a.getTransparencyCastsShadows() != b.getTransparencyCastsShadows() || told_by_name(a) != told_by_name(b)) {
        return false;
    }
    // The first technique is the material as written; what follows it is made from it.
    const Ogre::Technique& s = *a.getTechnique(0);
    const Ogre::Technique& t = *b.getTechnique(0);
    if (s.getNumPasses() != t.getNumPasses() || s.getSchemeName() != t.getSchemeName()) return false;
    for (unsigned i = 0; i < s.getNumPasses(); ++i) {
        if (!same_pass(*s.getPass(i), *t.getPass(i))) return false;
    }
    return true;
}

/// Hands every piece the first of the materials that look the same; how many were given up.
template <class Pieces>
size_t share_equal_materials(const Pieces& pieces) {
    std::vector<Ogre::MaterialPtr> kept;
    std::map<const Ogre::Material*, Ogre::MaterialPtr> answers;
    size_t given_up = 0;
    for (const auto& piece : pieces) {
        for (Ogre::SubEntity* sub : piece.entity->getSubEntities()) {
            const Ogre::MaterialPtr material = sub->getMaterial();
            if (!material) continue;
            Ogre::MaterialPtr& answer = answers[material.get()];
            if (!answer) {
                for (const Ogre::MaterialPtr& other : kept) {
                    if (same_look(*other, *material)) {
                        answer = other;
                        ++given_up;
                        break;
                    }
                }
                if (!answer) {
                    answer = material;
                    kept.push_back(material);
                }
            }
            if (answer != material) sub->setMaterial(answer);
        }
    }
    return given_up;
}

}  // namespace

// CLevel::bake, its room pieces: every
"""))
print("scenery: fewer batches")
