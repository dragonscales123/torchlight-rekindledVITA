#!/usr/bin/env python3
"""Skinning and particle systems on the Vita's other two cores. Run after the other patchers; safe to re-run.

usage: patch_threads_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1]); O = "external/ogre/OgreMain/"; PU = "external/particleuniverse/Plugins/ParticleUniverse/"

def edit(path, *pairs):
    p = root / path; s = p.read_text(encoding="utf-8", errors="surrogateescape")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(encoding="utf-8", errors="surrogateescape"): p.write_text(s, encoding="utf-8", errors="surrogateescape")

def write(path, s):
    p = root / path
    if not p.exists() or p.read_text() != s: p.write_text(s)

write(O + "include/OgreTlJobs.h", """// PS Vita: small jobs handed by the game's thread to two workers, on cores 1 and 2.
#pragma once
#include "OgrePrerequisites.h"

namespace Ogre {
/// Queues fn(arg); arg must stay valid until tlJobJoin(). The game's thread only.
_OgreExport void tlJobPush(void (*fn)(void*), void* arg);
/// Does what is left of the queue and waits for what the workers have begun.
_OgreExport void tlJobJoin();
/// Whether this thread is one of the workers.
_OgreExport bool tlJobWorker();
/// True while the renderer collects what is visible: characters are then skinned by the workers.
_OgreExport extern bool gTlSkinLater;
/// Waits for the skinning under way and hands its results to the GPU.
_OgreExport void tlSkinJoin();
/// Called once every controller has been updated.
_OgreExport extern void (*gTlBeforeControllers)();
_OgreExport extern void (*gTlAfterControllers)();
}
""")
write(O + "src/OgreTlJobs.cpp", """// PS Vita: see OgreTlJobs.h.
#include "OgreStableHeaders.h"
#include "OgreTlJobs.h"

#include <atomic>
#include <thread>

#if defined(__vita__)
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>
#endif

namespace Ogre {
bool gTlSkinLater = false;
void (*gTlBeforeControllers)() = nullptr;
void (*gTlAfterControllers)() = nullptr;

#if defined(__vita__)
namespace {
struct Job
{
    void (*fn)(void*);
    void* arg;
};
constexpr uint32 kSize = 1024;  // a power of two
Job gJobs[kSize];
std::atomic<uint32> gPushed{0}, gTaken{0}, gDone{0};
uint32 gJoined = 0;  // every job before this one is done
SceUID gWake = -1;
std::atomic<int> gWorkers[2];  // their thread ids

bool takeOne()
{
    uint32 t = gTaken.load(std::memory_order_acquire);
    do
    {
        if (t == gPushed.load(std::memory_order_acquire)) return false;
    } while (!gTaken.compare_exchange_weak(t, t + 1, std::memory_order_acq_rel, std::memory_order_acquire));
    const Job job = gJobs[t & (kSize - 1)];
    job.fn(job.arg);
    gDone.fetch_add(1, std::memory_order_acq_rel);
    return true;
}

void worker(int index)
{
    const int self = sceKernelGetThreadId();
    gWorkers[index] = self;
    sceKernelChangeThreadCpuAffinityMask(self, index == 0 ? SCE_KERNEL_CPU_MASK_USER_1 : SCE_KERNEL_CPU_MASK_USER_2);
    for (;;)
    {
        sceKernelWaitSema(gWake, 1, nullptr);
        while (takeOne()) {}
    }
}

void start()
{
    gWake = sceKernelCreateSema("tl_jobs", 0, 0, 0x7fffffff, nullptr);
    for (int i = 0; i < 2; ++i) std::thread(worker, i).detach();
}
}  // namespace

bool tlJobWorker()
{
    const int self = sceKernelGetThreadId();
    return self == gWorkers[0].load(std::memory_order_relaxed) || self == gWorkers[1].load(std::memory_order_relaxed);
}

void tlJobPush(void (*fn)(void*), void* arg)
{
    if (gWake < 0) start();
    const uint32 at = gPushed.load(std::memory_order_relaxed);
    if (at - gJoined >= kSize) tlJobJoin();
    gJobs[at & (kSize - 1)] = {fn, arg};
    gPushed.store(at + 1, std::memory_order_release);
    sceKernelSignalSema(gWake, 1);
}

void tlJobJoin()
{
    const uint32 end = gPushed.load(std::memory_order_relaxed);
    if (gJoined == end) return;
    while (takeOne()) {}
    for (int spins = 0; gDone.load(std::memory_order_acquire) != end; ++spins)
        if (spins > 2000) sceKernelDelayThread(50);
    gJoined = end;
}
#else
void tlJobPush(void (*fn)(void*), void* arg) { fn(arg); }
void tlJobJoin() {}
bool tlJobWorker() { return false; }
#endif
}  // namespace Ogre
""")

# --- skinning
edit(O + "include/OgreHardwareBuffer.h",
     ("            /// Returns whether or not this buffer is currently locked.\n",
      "            /// PS Vita: whether what a read lock gave stays readable, unchanged, once unlocked.\n"
      "            virtual bool tlStableRead() const { return mDelegate ? mDelegate->tlStableRead() : bool(mShadowBuffer); }\n"
      "            /// Returns whether or not this buffer is currently locked.\n"))
edit(O + "include/OgreDefaultHardwareBufferManager.h",
     ("        bool isSystemMemory(void) const override { return true; }\n    };\n\n    typedef DefaultHardwareBuffer DefaultHardwareUniformBuffer;",
      "        bool isSystemMemory(void) const override { return true; }\n        bool tlStableRead() const override { return true; }\n    };\n\n    typedef DefaultHardwareBuffer DefaultHardwareUniformBuffer;"))
edit("external/ogre/RenderSystems/GLES2/include/OgreGLES2HardwareBuffer.h",
     ("            uint8 mTlReads = 0;\n#endif\n",
      "            uint8 mTlReads = 0;\n#endif\n        public:\n#if defined(__vita__)\n"
      "            bool tlStableRead() const override { return mShadowBuffer || mTlCopyLocked; }\n#endif\n        private:\n"))
edit(O + "src/OgreMesh.cpp",
     ('#include "OgreDefaultHardwareBufferManager.h"\n', '''#include "OgreDefaultHardwareBufferManager.h"
#include "OgreTlJobs.h"

#include <deque>
#include <vector>

namespace Ogre {
namespace {
struct TlSkin  // PS Vita: one softwareVertexSkinning() call, and the buffers it works on
{
    const float *srcPos, *srcNorm, *weights;
    float *destPos, *destNorm;
    const unsigned char* indices;
    std::vector<const Affine3*> matrices;
    size_t srcPosStride, destPosStride, srcNormStride, destNormStride, weightStride, indexStride, perVertex, count;
    HardwareVertexBufferSharedPtr keep[6];  // the last two are the locked destinations
};
std::deque<TlSkin> gTlSkins;  // kept from frame to frame, for their vectors
size_t gTlSkinCount = 0;

void tlSkinOne(void* arg)
{
    const TlSkin& s = *static_cast<TlSkin*>(arg);
    OptimisedUtil::getImplementation()->softwareVertexSkinning(
        s.srcPos, s.destPos, s.srcNorm, s.destNorm, s.weights, s.indices, s.matrices.data(), s.srcPosStride,
        s.destPosStride, s.srcNormStride, s.destNormStride, s.weightStride, s.indexStride, s.perVertex, s.count);
}
}  // namespace

void tlSkinJoin()
{
    if (!gTlSkinCount) return;
    tlJobJoin();
    for (size_t i = 0; i < gTlSkinCount; ++i)
    {
        for (int k = 4; k < 6; ++k)
            if (gTlSkins[i].keep[k]) gTlSkins[i].keep[k]->unlock();  // uploads it
        for (auto& buffer : gTlSkins[i].keep) buffer.reset();
    }
    gTlSkinCount = 0;
}
}  // namespace Ogre
'''),
     ("        unsigned short numWeightsPerVertex = VertexElement::getTypeCount(srcElemBlendWeights->getType());\n\n        // Lock destination buffers for writing\n",
      '''        unsigned short numWeightsPerVertex = VertexElement::getTypeCount(srcElemBlendWeights->getType());

        // A buffer still being filled for an earlier call of this frame
        if (destPosBuf->isLocked() || (destNormBuf && destNormBuf->isLocked()))
            tlSkinJoin();
        const bool tlLater = gTlSkinLater && srcPosBuf->tlStableRead() && srcIdxBuf->tlStableRead() &&
                             srcWeightBuf->tlStableRead() && (!srcNormBuf || srcNormBuf->tlStableRead()) &&
                             destPosBuf->tlStableRead() && (!destNormBuf || destNormBuf->tlStableRead());

        // Lock destination buffers for writing
'''),
     ("        auto blendWeightStride = srcWeightBuf->getVertexSize();\n\n        OptimisedUtil::getImplementation()->softwareVertexSkinning(\n            pSrcPos, pDestPos,",
      '''        auto blendWeightStride = srcWeightBuf->getVertexSize();

        if (tlLater)
        {
            if (gTlSkinCount == gTlSkins.size()) gTlSkins.emplace_back();
            TlSkin& s = gTlSkins[gTlSkinCount++];
            s.srcPos = pSrcPos; s.srcNorm = pSrcNorm; s.weights = pBlendWeight; s.indices = pBlendIdx;
            s.destPos = pDestPos; s.destNorm = pDestNorm;
            s.matrices.assign(blendMatrices, blendMatrices + numMatrices);
            s.srcPosStride = srcPosStride; s.destPosStride = destPosStride;
            s.srcNormStride = srcNormStride; s.destNormStride = destNormStride;
            s.weightStride = blendWeightStride; s.indexStride = blendIdxStride;
            s.perVertex = numWeightsPerVertex; s.count = targetVertexData->vertexCount;
            s.keep[0] = srcPosBuf; s.keep[1] = srcNormBuf; s.keep[2] = srcIdxBuf; s.keep[3] = srcWeightBuf;
            // The locks on the destinations are tlSkinJoin()'s to release.
            s.keep[4] = destPosBuf; destPosLock.pBuf = 0;
            if (destNormLock.pBuf) { s.keep[5] = destNormBuf; destNormLock.pBuf = 0; }
            tlJobPush(tlSkinOne, &s);
            return;
        }

        OptimisedUtil::getImplementation()->softwareVertexSkinning(
            pSrcPos, pDestPos,'''))
edit(O + "src/OgreSceneManager.cpp",
     ('#include "OgreControllerManager.h"\n', '#include "OgreControllerManager.h"\n#include "OgreTlJobs.h"\n'),
     ("            _findVisibleObjects(camera, &(camVisObjIt->second),\n                mIlluminationStage == IRS_RENDER_TO_TEXTURE? true : false);\n",
      "            gTlSkinLater = true;\n            _findVisibleObjects(camera, &(camVisObjIt->second),\n                mIlluminationStage == IRS_RENDER_TO_TEXTURE? true : false);\n            gTlSkinLater = false;\n"),
     ("    mDestRenderSystem->_beginGeometryCount();\n    // Begin the frame\n    mDestRenderSystem->_beginFrame();\n    // Clear the viewport if required\n",
      "    tlSkinJoin();\n    mDestRenderSystem->_beginGeometryCount();\n    // Begin the frame\n    mDestRenderSystem->_beginFrame();\n    // Clear the viewport if required\n"))
edit(O + "src/OgreControllerManager.cpp",
     ("            auto controllersCopy = mControllers;\n            for (auto *ci : controllersCopy)\n            {\n                ci->update();\n            }\n",
      "            if (gTlBeforeControllers) gTlBeforeControllers();\n            auto controllersCopy = mControllers;\n            for (auto *ci : controllersCopy)\n            {\n                ci->update();\n            }\n            if (gTlAfterControllers) gTlAfterControllers();\n"),
     ('#include "OgreStableHeaders.h"\n', '#include "OgreStableHeaders.h"\n#include "OgreTlJobs.h"\n'))

# --- particle systems: only those that touch nothing but their own particles
if (root / PU / "include/ParticleUniverseSystem.h").exists():
    edit(PU + "include/ParticleUniverseTechnique.h",
         ("			size_t _getNumBehaviourTemplates (void) const;\n",
          "			size_t _getNumBehaviourTemplates (void) const;\n\n			/** PS Vita: whether an update reads and writes this technique alone. */\n			bool _tlAlone (void) const;\n"))
    edit(PU + "src/ParticleUniverseTechnique.cpp",
         ("	void ParticleTechnique::_prepareVisualParticles(void)\n", '''	bool ParticleTechnique::_tlAlone(void) const
	{
		if (_isMarkedForEmission() || !mExterns.empty() || !mObservers.empty() || !mTechniqueListenerList.empty() ||
			!mBehaviourTemplates.empty() || !mRenderer || !mRenderer->isRendererInitialised() ||
			mRenderer->getRendererType() != "Billboard" || mPrepareAffector || mPrepareEmitter ||
			!mParticleEmitterPoolIncreased || !mParticleTechniquePoolIncreased || !mParticleAffectorPoolIncreased ||
			!mParticleSystemPoolIncreased || mIsSpatialHashingUsed) // its table can still name particles that have gone to another system
			return false;
		for (const ParticleEmitter* emitter : mEmitters)
		{
			const String& type = emitter->getEmitterType();
			if (emitter->_isMarkedForEmission() || emitter->getEmitsType() != Particle::PT_VISUAL ||
				!(type == "Box" || type == "Circle" || type == "Line" || type == "Point" || type == "SphereSurface"))
				return false;
		}
		for (const ParticleAffector* affector : mAffectors)
			if (affector->_isMarkedForEmission()) return false;
		return true;
	}
	void ParticleTechnique::_prepareVisualParticles(void)
'''))
    edit(PU + "include/ParticleUniverseSystem.h",
         ("			unsigned long mLastVisibleFrame;\n",
          "			// PS Vita\n		public:\n"
          "			/// _update(), on another core if it can be; done when the frame's controllers are.\n"
          "			void _tlUpdate(Real timeElapsed);\n"
          "			signed char mTlNodeUpdate = 0; // owed to the parent node, on the game's thread. 1: needUpdate(false), 2: needUpdate()\n"
          "			bool mTlAway = false; // its update is a job's\n"
          "		protected:\n"
          "			unsigned long mLastVisibleFrame;\n"))
    edit(PU + "src/ParticleUniverseSystem.cpp",
         ("	class ParticleSystemUpdateValue : public ControllerValue<Real>\n", '''	namespace
	{
		struct TlStep // PS Vita: one system's updates of this frame
		{
			ParticleSystem* system;
			Real time[4];
			int count;
		};
		std::vector<TlStep> gTlSteps;
		bool gTlOpen = false;

		void tlStepOne(void* arg)
		{
			const TlStep& s = *static_cast<TlStep*>(arg);
			for (int i = 0; i < s.count; ++i) s.system->_update(s.time[i]);
		}

		void tlBegin(void)
		{
			gTlSteps.clear();
			gTlOpen = true;
		}

		void tlEnd(void)
		{
			gTlOpen = false;
			for (TlStep& s : gTlSteps)
				if (s.system)
				{
					s.system->mTlAway = true;
					Ogre::tlJobPush(tlStepOne, &s);
				}
			Ogre::tlJobJoin();
			for (TlStep& s : gTlSteps)
				if (s.system)
				{
					ParticleSystem& p = *s.system;
					p.mTlAway = false;
					if (p.mTlNodeUpdate && p.getParentNode()) p.getParentNode()->needUpdate(p.mTlNodeUpdate == 2);
					p.mTlNodeUpdate = 0;
				}
			gTlSteps.clear();
		}
	}

	void ParticleSystem::_tlUpdate(Real timeElapsed)
	{
		if (gTlOpen && !gTlSteps.empty() && gTlSteps.back().system == this) // never two jobs for one system
		{
			TlStep& s = gTlSteps.back();
			if (s.count < 4) s.time[s.count++] = timeElapsed;
			else s.time[3] += timeElapsed;
			return;
		}
		bool alone = gTlOpen && mParentNode && mState == ParticleSystem::PSS_STARTED && !mMarkedForEmission &&
			mParticleSystemListenerList.empty();
		for (size_t i = 0; alone && i < mTechniques.size(); ++i) alone = mTechniques[i]->_tlAlone();
		if (!alone)
		{
			_update(timeElapsed);
			return;
		}
		// What the update reads of the scene is worked out when first asked for: ask now.
		mParentNode->_getDerivedPosition();
		mParentNode->_getDerivedOrientation();
		mParentNode->_getDerivedScale();
		mParentNode->_getFullTransform();
		if (mCurrentCamera)
		{
			mCurrentCamera->getDerivedPosition();
			mCurrentCamera->getRealDirection();
			mCurrentCamera->getFrustumPlanes();
		}
		gTlSteps.push_back({this, {timeElapsed}, 1});
	}
	//-----------------------------------------------------------------------
	class ParticleSystemUpdateValue : public ControllerValue<Real>
'''),
         ("					mTarget->_update(step);\n", "					mTarget->_tlUpdate(step);\n"),
         ("					mTarget->_update(1.0f / ParticleSystemManager::getParticleFPS());\n", "					mTarget->_tlUpdate(1.0f / ParticleSystemManager::getParticleFPS());\n"),
         ("		mBoundingRadius = Math::Sqrt(sqDist);\n		mParentNode->needUpdate(false);\n",
          "		mBoundingRadius = Math::Sqrt(sqDist);\n		if (mTlAway) mTlNodeUpdate = std::max<signed char>(mTlNodeUpdate, 1);\n		else mParentNode->needUpdate(false);\n"),
         ("		if (mParentNode)\n		{\n			mParentNode->needUpdate();\n", "		if (mTlAway) mTlNodeUpdate = 2;\n		else if (mParentNode)\n		{\n			mParentNode->needUpdate();\n"),
         ("	ParticleSystem::~ParticleSystem(void)\n	{\n", "	ParticleSystem::~ParticleSystem(void)\n	{\n		for (TlStep& s : gTlSteps)\n			if (s.system == this) s.system = 0;\n"),
         ("			mTimeController = controllerManager.createFrameTimePassthroughController(particleSystemUpdateValue);\n		}\n	}\n	//-----------------------------------------------------------------------\n	// Torchlight: `ParticleSystem::isKeepLocal`",
          "			mTimeController = controllerManager.createFrameTimePassthroughController(particleSystemUpdateValue);\n		}\n	}\n	//-----------------------------------------------------------------------\n	namespace { const bool gTlHooked = (Ogre::gTlBeforeControllers = tlBegin, Ogre::gTlAfterControllers = tlEnd, true); } // PS Vita\n	//-----------------------------------------------------------------------\n	// Torchlight: `ParticleSystem::isKeepLocal`"))
    # The three things every system shares: the sorter, the store its particles come from and go back to, and the dice.
    edit(PU + "src/ParticleUniverseTechnique.cpp",
         ("			static Ogre::RadixSort<Pool<VisualParticle>::PoolList, Particle*, float> mRadixSorter;\n",
          "			static Ogre::RadixSort<Pool<VisualParticle>::PoolList, Particle*, float> mRadixSorter;\n"
          "			static std::mutex tlSorting; // PS Vita: its lists and counts are every system's\n"
          "			const std::lock_guard<std::mutex> tlHold(tlSorting);\n"))
    p = root / PU / "src/ParticleUniverseTechnique.cpp"; s = p.read_text(encoding="utf-8", errors="surrogateescape")
    if "#include <mutex>" not in s:
        at = s.index("#include"); p.write_text(s[:at] + s[at:].replace("\n", "\n#include <mutex>\n", 1), encoding="utf-8", errors="surrogateescape")
    edit(PU + "src/ParticleUniverseSystemManager.cpp",
         ("		while (count != 0 && !mVisualParticleStore.empty())\n", "		const std::lock_guard<std::mutex> tlHold(gTlStore);\n		while (count != 0 && !mVisualParticleStore.empty())\n"),
         ("		for (size_t i = 0; i < particles.size(); ++i)\n		{\n			particles[i]->visualData = 0;\n",
          "		const std::lock_guard<std::mutex> tlHold(gTlStore);\n		for (size_t i = 0; i < particles.size(); ++i)\n		{\n			particles[i]->visualData = 0;\n"),
         ("	static Real m_gReleasePCT = 1.0f;\n", "	static std::mutex gTlStore; // PS Vita: mVisualParticleStore, while systems are updated on several cores\n	static Real m_gReleasePCT = 1.0f;\n"))
    p = root / PU / "src/ParticleUniverseSystemManager.cpp"; s = p.read_text(encoding="utf-8", errors="surrogateescape")
    if "#include <mutex>" not in s:
        at = s.index("#include"); p.write_text(s[:at] + s[at:].replace("\n", "\n#include <mutex>\n", 1), encoding="utf-8", errors="surrogateescape")
    edit("src/render/particle_universe.cpp",
         ("    Ogre::Real getRandomUnit() override {\n", """    Ogre::Real getRandomUnit() override {
        // PS Vita: a system stepped on another core leaves the game's own stream alone.
        if (Ogre::tlJobWorker()) {
            static std::atomic<std::uint32_t> step{0};
            std::uint32_t x = step.fetch_add(0x9e3779b9u, std::memory_order_relaxed);
            x = (x ^ (x >> 16)) * 0x85ebca6bu;
            x = (x ^ (x >> 13)) * 0xc2b2ae35u;
            return static_cast<float>((x ^ (x >> 16)) >> 17) * 3.0518509e-05f;
        }
"""),
         ("namespace tl::render {\n\nnamespace {\n\n// `Ogre::Math::UnitRandom`", "#include <OgreTlJobs.h>\n\n#include <atomic>\n#include <cstdint>\n\nnamespace tl::render {\n\nnamespace {\n\n// `Ogre::Math::UnitRandom`"))
    p = root / PU / "src/ParticleUniverseSystem.cpp"; s = p.read_text(encoding="utf-8", errors="surrogateescape")
    if "OgreTlJobs.h" not in s:
        at = s.index("#include"); p.write_text(s[:at] + s[at:].replace("\n", "\n#include \"OgreTlJobs.h\"\n", 1), encoding="utf-8", errors="surrogateescape")
print("skinning and particles: on the other cores")
