#!/usr/bin/env python3
"""Particles' vertices written by the other two cores; hidden parts of the interface left alone; two kinds of 0.1-0.2 s
freezes in fights read with the level instead. Run after patch_floors_vita.py; safe to re-run.

usage: patch_cores_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    if path.startswith("external/") and not p.exists(): return  # a bare checkout: prepare_tree.sh fetches these first
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new, *count in pairs:
        if new in s: continue
        n = count[0] if count else 1
        if s.count(old) != n: sys.exit(f"{path}: expected {n} match(es), got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

# 1. While what is visible is collected, a set of billboards is queued for drawing at once, and its vertices are written by a
# worker; all are done, and handed to the GPU, before the first draw (as characters' skinning already is).
edit("external/ogre/OgreMain/src/OgreSceneManager.cpp",
     ("#include \"OgreStableHeaders.h\"\n", "#include \"OgreStableHeaders.h\"\nnamespace Ogre { _OgreExport void (*gTlFillJoin)() = nullptr; }  // PS Vita: ParticleUniverseBillboardRenderer.cpp\n"),
     ("            mAutoParamDataSource->setMainCamBoundsInfo(&(camVisObjIt->second));\n",
      "            mAutoParamDataSource->setMainCamBoundsInfo(&(camVisObjIt->second));\n            if (gTlFillJoin) gTlFillJoin();\n"))
B = "external/particleuniverse/Plugins/ParticleUniverse/"
edit(B + "include/ParticleRenderers/ParticleUniverseBillboardRenderer.h",
     ("			Ogre::BillboardSet* getBillboardSet(void) const { return mBillboardSet; }\n",
      "			Ogre::BillboardSet* getBillboardSet(void) const { return mBillboardSet; }\n\n"
      "			/** PS Vita: writes the vertices of the particles alive; the set's buffer is locked by the caller. */\n"
      "			void _tlFill(ParticlePool* pool);\n			bool mTlFilling = false;\n"))
edit(B + "src/ParticleRenderers/ParticleUniverseBillboardRenderer.cpp",
     ("""		mBillboardSet->beginBillboards(0);
		Billboard bb; // This is the Particle Universe Billboard and not the Ogre Billboard
		bool injected = false;
		VisualParticle* particle""", """		if (mTlFilling) tlFillJoin();
		mBillboardSet->beginBillboards(0);
		if (Ogre::gTlSkinLater)
		{
			tlFillLater(this, pool);
			mBillboardSet->setVisible(true);
			mBillboardSet->_updateRenderQueue(queue);
			return;
		}
		_tlFill(pool);
		mBillboardSet->endBillboards();
		mBillboardSet->setVisible(true);
		mBillboardSet->_updateRenderQueue(queue);
		// The original also adds the particle count to a statistic in the manager
		// (+0x4f4) that nothing reads.
	}
	//-----------------------------------------------------------------------
	void BillboardRenderer::_tlFill(ParticlePool* pool)
	{
		Billboard bb; // This is the Particle Universe Billboard and not the Ogre Billboard
		VisualParticle* particle"""),
     ("""				mBillboardSet->injectBillboard(bb);
				injected = true;
			}
			particle = static_cast<VisualParticle*>(pool->getNext(Particle::PT_VISUAL));
		}
		mBillboardSet->endBillboards();

		if (injected)
		{
			mBillboardSet->setVisible(true);
			mBillboardSet->_updateRenderQueue(queue);
			// The original also adds the particle count to a statistic in the manager
			// (+0x4f4) that nothing reads.
		}
	}
""", """				mBillboardSet->injectBillboard(bb);
			}
			particle = static_cast<VisualParticle*>(pool->getNext(Particle::PT_VISUAL));
		}
	}
"""),
     ('#include "ParticleUniverseFloatConvert.h"\n', '''#include "ParticleUniverseFloatConvert.h"
#include "OgreTlJobs.h"
#include <deque>

namespace Ogre { _OgreExport extern void (*gTlFillJoin)(); }
namespace ParticleUniverse
{
	namespace
	{
		// Sets whose vertices are being written: a job takes some 60 particles' worth of them.
		struct TlFills
		{
			struct One { BillboardRenderer* renderer; ParticlePool* pool; } sets[24];
			int count;
		};
		std::deque<TlFills> gTlFills;  // kept from frame to frame; a job holds its own by address
		size_t gTlUsed = 0;
		size_t gTlParticles = 0;       // in the last one, not handed out yet
		bool gTlOpen = false;

		void tlFillSome(void* arg)
		{
			const TlFills& f = *static_cast<TlFills*>(arg);
			for (int i = 0; i < f.count; ++i) f.sets[i].renderer->_tlFill(f.sets[i].pool);
		}

		void tlFillJoin()
		{
			if (gTlUsed == 0) return;
			if (gTlOpen) tlFillSome(&gTlFills[gTlUsed - 1]);
			gTlOpen = false;
			Ogre::tlJobJoin();
			for (size_t k = 0; k < gTlUsed; ++k)
				for (int i = 0; i < gTlFills[k].count; ++i)
				{
					gTlFills[k].sets[i].renderer->getBillboardSet()->endBillboards();
					gTlFills[k].sets[i].renderer->mTlFilling = false;
				}
			gTlUsed = 0;
		}

		void tlFillLater(BillboardRenderer* renderer, ParticlePool* pool)
		{
			Ogre::gTlFillJoin = &tlFillJoin;
			if (!gTlOpen)
			{
				if (gTlUsed == gTlFills.size()) gTlFills.emplace_back();
				gTlFills[gTlUsed++].count = 0;
				gTlParticles = 0;
				gTlOpen = true;
			}
			TlFills& f = gTlFills[gTlUsed - 1];
			f.sets[f.count++] = {renderer, pool};
			renderer->mTlFilling = true;
			gTlParticles += pool->getSize(Particle::PT_VISUAL);
			if (f.count == 24 || gTlParticles >= 60)
			{
				gTlOpen = false;
				Ogre::tlJobPush(&tlFillSome, &f);
			}
		}
	}
}
'''))

# 2. The interface: everything in a hidden window was gone through each frame. Every eighth frame does (a window shown is brought
# up to date before it is drawn).
edit("external/ogre/Components/Overlay/include/OgreOverlayContainer.h",
     ("        bool mChildrenProcessEvents;\n", "        bool mChildrenProcessEvents;\n        unsigned mTlHidden = 0;  ///< PS Vita: updates asked for while hidden\n"))
edit("external/ogre/Components/Overlay/src/OgreOverlayContainer.cpp",
     ("        OverlayElement::_update();\n\n        // Update children\n",
      "        if (mVisible) mTlHidden = 0;\n        else if (++mTlHidden > 2 && mTlHidden % 8 != 0) return;\n        OverlayElement::_update();\n\n        // Update children\n"))

# 3. A monster's first attack or fidget read every animation of its model for their names and lengths (0.1-0.2 s, once for each
# kind): asked with the level, and kept in a file between sessions.
edit("src/core/world_sound.cpp",
     ("// `CGenericModel::loadAnimations`'s set for a model, read once per mesh.\n", '''#if defined(TL_PLATFORM_VITA)
namespace {
struct KeptSets {
    std::unordered_map<std::string, tl::core::AnimationSet> of;
    std::string archive;
    bool loaded = false, grown = false;
};
KeptSets g_kept_sets;
const char* const kSetsFile = "ux0:data/torchlight/animations.idx";
void load_kept_sets() {
    if (g_kept_sets.loaded) return;
    g_kept_sets.loaded = true;
    struct stat pak {};
    ::stat((platform_data_root() + "Pak.zip").c_str(), &pak);
    g_kept_sets.archive = "1|" + std::to_string(pak.st_size) + '|' + std::to_string(pak.st_mtime);
    std::ifstream in(kSetsFile, std::ios::binary);
    std::string line;
    if (!in || !std::getline(in, line) || line != g_kept_sets.archive) return;
    std::string mesh;
    size_t left = 0;
    std::unordered_map<std::string, tl::core::AnimationSet> read;
    while (std::getline(in, line)) {
        const size_t a = line.find('\\t');
        const size_t b = a == std::string::npos ? a : line.find('\\t', a + 1);
        if (left == 0) {  // a mesh, and how many follow
            if (a == std::string::npos) return;
            mesh = line.substr(0, a);
            left = static_cast<size_t>(std::strtoul(line.c_str() + a + 1, nullptr, 10));
            if (mesh.empty() || left > 1000) return;
            read[mesh];
        } else {
            if (b == std::string::npos) return;
            tl::core::AnimationSetEntry entry;
            entry.name = line.substr(0, a);
            entry.file = line.substr(a + 1, b - a - 1);
            entry.length = std::strtof(line.c_str() + b + 1, nullptr);
            read[mesh].push_back(std::move(entry));
            --left;
        }
    }
    if (left == 0) g_kept_sets.of = std::move(read);
}
}  // namespace
void save_animation_sets() {
    if (!g_kept_sets.grown) return;
    g_kept_sets.grown = false;
    std::ofstream out(kSetsFile, std::ios::binary | std::ios::trunc);
    out << g_kept_sets.archive << '\\n';
    char seconds[32];
    for (const auto& kept : g_kept_sets.of) {
        out << kept.first << '\\t' << kept.second.size() << '\\n';
        for (const auto& entry : kept.second) {
            std::snprintf(seconds, sizeof seconds, "%.9g", static_cast<double>(entry.length));
            out << entry.name << '\\t' << entry.file << '\\t' << seconds << '\\n';
        }
    }
}
#endif

// `CGenericModel::loadAnimations`'s set for a model, read once per mesh.
'''),
     ("    if (known != animation_sets.end()) return known->second;\n    const std::string dir = dir_of_asset(mesh_path);\n",
      """    if (known != animation_sets.end()) return known->second;
#if defined(TL_PLATFORM_VITA)
    if (config.mod_data.empty()) {
        load_kept_sets();
        const auto kept = g_kept_sets.of.find(mesh_path);
        if (kept != g_kept_sets.of.end()) return animation_sets.emplace(mesh_path, kept->second).first->second;
    }
#endif
    const std::string dir = dir_of_asset(mesh_path);
"""),
     ("    return animation_sets.emplace(mesh_path, std::move(set)).first->second;\n", """#if defined(TL_PLATFORM_VITA)
    if (config.mod_data.empty()) {
        g_kept_sets.of[mesh_path] = set;
        g_kept_sets.grown = true;
    }
#endif
    return animation_sets.emplace(mesh_path, std::move(set)).first->second;
"""))
edit("src/render/renderer_world.cpp",
     ("    pet.spawn(unit, stats, tl::core::Vec3{at.x, at.y, at.z}, facing);\n",
      "    if (!pet_mesh.empty()) (void)animation_set_for(pet_mesh);\n    pet.spawn(unit, stats, tl::core::Vec3{at.x, at.y, at.z}, facing);\n"))
# 4. The first piece of armour to drop on a floor had all of its class's material scripts read (0.1 s): with the level too.
edit("src/render/renderer_diagnostics.cpp",
     ("            const unsigned long long sounds0 = ogre_tl_hitch_now();\n", """#if defined(TL_PLATFORM_VITA)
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
"""))
p = root / "src/render/renderer_diagnostics.cpp"; s = p.read_text(encoding="utf-8")
if "void save_animation_sets();" not in s:
    at = s.index("namespace tl::render {"); s = s[:at] + "namespace tl::core { void save_animation_sets(); }\n" + s[at:]
    p.write_text(s, encoding="utf-8")
print("cores: ok")
