#!/usr/bin/env python3
"""Drawing: what is worked out again for nothing each frame, and the "Effects" switch of the Pause Menu. Run after the other
patchers; safe to re-run.

usage: patch_draw_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1]); O = "external/ogre/OgreMain/"; V = "external/ogre/Components/Overlay/"

def edit(path, *pairs):
    p = root / path
    if path.startswith("external/") and not p.exists(): return  # a checkout without its submodules
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

# 1. The render queue has a group for every depth of every window of the interface, some hundred. The empty ones were
# cleared, sorted and walked, six lists each, in every pass of a frame.
edit(O + "include/OgreRenderQueueSortingGrouping.h",
     ("    class _OgreExport RenderPriorityGroup : public RenderQueueAlloc\n    {\n",
      "    class _OgreExport RenderPriorityGroup : public RenderQueueAlloc\n    {\n"
      "        bool mTlUsed = false;  ///< something was queued since it was last cleared\n"
      "    public:\n        bool _tlUsed() const { return mTlUsed; }\n    private:\n"))
edit(O + "src/OgreRenderQueueSortingGrouping.cpp",
     ("    void RenderPriorityGroup::addRenderable(Renderable* rend, Technique* pTech)\n    {\n",
      "    void RenderPriorityGroup::addRenderable(Renderable* rend, Technique* pTech)\n    {\n        mTlUsed = true;\n"),
     ("        // here\n        mSolidsBasic.clear();\n", "        // here\n        if (!mTlUsed)\n            return;\n        mTlUsed = false;\n        mSolidsBasic.clear();\n"),
     ("    void RenderPriorityGroup::sort(const Camera* cam)\n    {\n",
      "    void RenderPriorityGroup::sort(const Camera* cam)\n    {\n        if (!mTlUsed)\n            return;\n"),
     ("    void RenderPriorityGroup::merge( const RenderPriorityGroup* rhs )\n    {\n",
      "    void RenderPriorityGroup::merge( const RenderPriorityGroup* rhs )\n    {\n        mTlUsed = mTlUsed || rhs->mTlUsed;\n"),
     # 2. The distance of everything transparent, asked for twice in every comparison of the sort.
     ("""                std::stable_sort(
                    mSortedDescending.begin(), mSortedDescending.end(), 
                    DistanceSortDescendingLess(cam));
""", """                // The distances once each, not twice a comparison; the same order.
                struct Far { Real dist; RenderablePass item; };
                static std::vector<Far> far;
                far.clear();
                const Renderable* last = 0;
                for (const RenderablePass& p : mSortedDescending)
                {
                    const Real dist = p.renderable == last ? far.back().dist : p.renderable->getSquaredViewDepth(cam);
                    last = p.renderable;
                    far.push_back({dist, p});
                }
                std::stable_sort(far.begin(), far.end(), [](const Far& a, const Far& b) {
                    if (a.item.renderable == b.item.renderable)
                        return a.item.pass->getHash() < b.item.pass->getHash();
                    return !Math::RealEqual(a.dist, b.dist) && a.dist > b.dist;
                });
                for (size_t i = 0; i < far.size(); ++i)
                    mSortedDescending[i] = far[i].item;
"""))
edit(O + "src/OgreSceneManager.cpp",
     ("""        RenderPriorityGroup* pPriorityGrp = pg.second;

        // Sort the queue first
        pPriorityGrp->sort(mCameraInProgress);

        // Do solids
        visitor->renderObjects(pPriorityGrp->getSolidsBasic(), om, true, true);
        visitor->renderTransparents(pPriorityGrp, om);
    }// for each priority
""", """        RenderPriorityGroup* pPriorityGrp = pg.second;
        if (!pPriorityGrp->_tlUsed())
            continue;

        // Sort the queue first
        pPriorityGrp->sort(mCameraInProgress);

        // Do solids
        visitor->renderObjects(pPriorityGrp->getSolidsBasic(), om, true, true);
        visitor->renderTransparents(pPriorityGrp, om);
    }// for each priority
"""))

# 3. Every element of the interface worked out its place in its parent each frame. Now when it, or its parent, moved.
edit(V + "include/OgreOverlayElement.h",
     ("        RealRect mClippingRegion;\n", "        RealRect mClippingRegion;\n"
      "        /// What _updateFromParent() last saw: its own place, and the parent's count of these.\n"
      "        Real mTlSeen[4] = {0, 0, 0, 0};\n        unsigned mTlTurn = 0, mTlParentTurn = 0;\n"))
edit(V + "src/OgreOverlayElement.cpp",
     ("        _updateFromParent();\n        // NB container subclasses will update children too\n",
      """        if (mDerivedOutOfDate || mGeomPositionsOutOfDate || mTlTurn == 0 ||
            (mParent && static_cast<OverlayElement*>(mParent)->mTlTurn != mTlParentTurn) ||
            mTlSeen[0] != mLeft || mTlSeen[1] != mTop || mTlSeen[2] != mWidth || mTlSeen[3] != mHeight)
            _updateFromParent();
        // NB container subclasses will update children too
"""),
     ("        mDerivedOutOfDate = false;\n\n        if (mParent != 0)\n", """        mDerivedOutOfDate = false;
        ++mTlTurn;
        mTlSeen[0] = mLeft;
        mTlSeen[1] = mTop;
        mTlSeen[2] = mWidth;
        mTlSeen[3] = mHeight;
        mTlParentTurn = mParent ? static_cast<OverlayElement*>(mParent)->mTlTurn : 0;

        if (mParent != 0)
"""))

# 4. "Effects: Fast" on the Pause Menu (its Leaderboards button, which this port leaves out). While frames come late the
# engine's own governor has the shadows drawn every other frame, as the light map always is here, and far units move at half the rate; from its second
# step the outline through walls is only the hero's, the pet's and the target's, and particles move every other frame.
# It never ran here: it goes by the frame lock, which this port does not use. Its third step and its thinner particles are off.
edit("src/core/settings_menu.h",
     ("    bool show_blood = true;                 ///< `KSETTINGS_SHOW_BLOOD`\n",
      "    bool show_blood = true;                 ///< `KSETTINGS_SHOW_BLOOD`\n"
      "    bool fast_effects = true;               ///< PS Vita: \"Effects: Fast\" on the Pause Menu\n"),
     ("inline constexpr int kPortFunctionDebugMenu = -2;\n", "inline constexpr int kPortFunctionDebugMenu = -2;\n"
      "/// PS Vita: \"Effects: Fast\" / \"Effects: Full\", on the Leaderboards slot.\ninline constexpr int kPortFunctionEffects = -3;\n"),
     ("    bool open_debug = false;     ///< the port's debug menu (`kPortFunctionDebugMenu`)\n",
      "    bool open_debug = false;     ///< the port's debug menu (`kPortFunctionDebugMenu`)\n"
      "    bool toggle_effects = false;  ///< `kPortFunctionEffects`; the menu stays\n"))
edit("src/core/settings_menu.cpp",
     ('                  "TEXT_SIZE:%d\\n",\n', '                  "TEXT_SIZE:%d\\nFAST_EFFECTS:%d\\n",\n'),
     ("static_cast<double>(s.contrast), std::clamp(s.text_size, 0, 2));", "static_cast<double>(s.contrast), std::clamp(s.text_size, 0, 2),\n                  s.fast_effects ? 1 : 0);"),
     ('        else if (key == "TEXT_SIZE")', '        else if (key == "FAST_EFFECTS") s.fast_effects = number != 0.0f;\n        else if (key == "TEXT_SIZE")'),
     ('    {"Leaderboards", 4, -1, false},\n', '#if defined(TL_PLATFORM_VITA)\n    {"Leaderboards", 4, kPortFunctionEffects, true},\n#else\n    {"Leaderboards", 4, -1, false},\n#endif\n'),
     ("    } else if (function == kPortFunctionDebugMenu) {\n", "    } else if (function == kPortFunctionEffects) {\n        click.handled = true;\n"
      "        click.toggle_effects = true;\n    } else if (function == kPortFunctionDebugMenu) {\n"))
edit("src/render/renderer_options.cpp",
     ('constexpr const char* kAchievementsCaption = "Text1_clone309121";\n', 'constexpr const char* kAchievementsCaption = "Text1_clone309121";\n'
      'constexpr const char* kLeaderboardsCaption = "Text1_clone309092";\n'),
     ("void Renderer::Impl::refresh_pause_menu() {\n", """void Renderer::Impl::refresh_pause_menu() {
    pause_screen.set_caption(kLeaderboardsCaption,
                             game_settings().fast_effects ? "Effects: Fast" : "Effects: Full");
"""),
     ("    if (!click.closed) return;\n\n    if (click.open_settings) {\n", """    if (click.toggle_effects) {
        tl::core::GameSettings& settings = game_settings();
        settings.fast_effects = !settings.fast_effects;
        if (!config.settings_path.empty()) {
            std::ofstream file(config.settings_path, std::ios::binary | std::ios::trunc);
            file << tl::core::write_game_settings(settings);
        }
        TL_LOG_INFO("pause menu: effects %s", settings.fast_effects ? "fast" : "full");
        play_ui(tl::core::InterfaceSound::Navigate);
        refresh_pause_menu();
        return;
    }
    if (!click.closed) return;

    if (click.open_settings) {
"""))
edit("src/render/renderer_level.cpp",
     ("    static const int lock = tl::perf::frame_lock();\n    using Governor", """#if defined(TL_PLATFORM_VITA)
    // Late: a frame of more than 1.25 / 35 s, 36 ms.
    const int lock = game_settings().fast_effects ? 35 : 0;
#else
    static const int lock = tl::perf::frame_lock();
#endif
    using Governor"""),
     ("        if (flying >= need_missiles) bits |= Governor::kCombatMissiles;\n", """        if (flying >= need_missiles) bits |= Governor::kCombatMissiles;
#if defined(TL_PLATFORM_VITA)
        bits |= Governor::kCombatUnits;  // the town as well: it is the slowest place here
#endif
"""),
     ("    const bool draw_shadow = s.fresh || !odd || (mode == 1 && !shadow_half);\n",
      "    const bool draw_shadow =\n        s.fresh || !odd || (mode == 1 && !shadow_half && tl::core::wpd_r4_level() < 1);\n"),
     ("    const int level = governor.level();\n    static const bool outline_on", """    const int level = governor.level();
    set_particles_half_rate(level >= 2);
    static const bool outline_on"""))
edit("src/core/wpd_r4_governor.h",
     ("        if (fighting && over && level_ < kLevels - 1 && since_change_ >= hold_) {\n", """#if defined(TL_PLATFORM_VITA)
        constexpr int kHighest = 2;
#else
        constexpr int kHighest = kLevels - 1;
#endif
        if (fighting && over && level_ < kHighest && since_change_ >= hold_) {
"""))
edit("src/core/wpb_r5_switch.h",
     ("inline float wpb_r5_scale(int level) {\n", "inline float wpb_r5_scale(int level) {\n#if defined(TL_PLATFORM_VITA)\n    if (level < 4) return 1.0f;\n#endif\n"))
edit("src/render/particle_wrappers.h",
     ("void sweep_idle_torchlight_particles();\n", "void sweep_idle_torchlight_particles();\n"
      "/// PS Vita: each particle system moves every other frame, half of them in one, half in the next.\nvoid set_particles_half_rate(bool on);\n"))
P = "external/particleuniverse/Plugins/ParticleUniverse/"
edit("src/render/particle_wrappers.cpp",
     ("void sweep_idle_torchlight_particles() {}\n", "void sweep_idle_torchlight_particles() {}\nvoid set_particles_half_rate(bool) {}\n"),
     ("void wpb_poll_emission_scale() {\n    if (", "void set_particles_half_rate(bool on) { PU::ParticleSystem::tlHalfRate = on; }\nvoid wpb_poll_emission_scale() {\n    if ("))
edit(P + "include/ParticleUniverseSystem.h",
     ("when it was last queued to be drawn\n\n		protected:\n", "when it was last queued to be drawn\n\n		protected:\n"
      "\n		public:\n			static bool tlHalfRate; // PS Vita: updates every other frame\n\n		protected:\n"))
edit(P + "src/ParticleUniverseSystem.cpp",
     ("	ParticleSystem::ParticleSystem(const String& name) :\n", "	bool ParticleSystem::tlHalfRate = false;\n	ParticleSystem::ParticleSystem(const String& name) :\n"),
     ("			// Torchlight: time not yet stepped (+0x10)", "			Real mTlHalf = 0.0f; // PS Vita: of the frame left out\n			// Torchlight: time not yet stepped (+0x10)"),
     ("				mTimeToStep += step;\n				if (step >=", """				if (ParticleSystem::tlHalfRate && mTlSteps >= 30)
				{
					mTlHalf += step;
					if ((Ogre::Root::getSingleton().getNextFrameNumber() + (reinterpret_cast<size_t>(this) >> 5)) & 1) return;
					step = mTlHalf;
					mTlHalf = 0.0f;
				}
				else if (mTlHalf > 0.0f)
				{
					step += mTlHalf;
					mTlHalf = 0.0f;
				}
				mTimeToStep += step;
				if (step >="""))
# An effect that rides something is started at the world's origin and hung on it after. Its emitters that release by the
# distance covered count from where they were at their first update: with a frame shorter than a particle step (1/30 s) that
# was the origin still, and a spider's spit drew a line from there. They count from their first update that draws.
edit(P + "include/ParticleUniverseEmitter.h",
     ("			Vector3 mPreviousDerivedPosition;       // +0x268\n",
      "			Vector3 mPreviousDerivedPosition;       // +0x268\n			bool mTlFresh = false;                  // PS Vita: started, not yet updated\n"))
edit(P + "src/ParticleUniverseEmitter.cpp",
     ("		mDistanceTravelled = 0;\n		mPreviousDerivedPosition = latestPosition;\n",
      "		mDistanceTravelled = 0;\n		mPreviousDerivedPosition = latestPosition;\n		mTlFresh = true;\n"),
     ("		mEmittedThisFrame = 0;\n		getDerivedPosition();\n",
      "		mEmittedThisFrame = 0;\n		getDerivedPosition();\n		if (mTlFresh)\n		{\n			mPreviousDerivedPosition = mDerivedPosition;\n			mTlFresh = false;\n		}\n"))
# While a camera draws it does not move: whether its view is out of date was asked again for every node, object and draw
# (its node's position and orientation compared each time). It is worked out once, then held till the pass ends; anything
# set on the camera itself still counts.
if (root / "external/ogre/OgreMain/include/OgreFrustum.h").exists():
    edit("external/ogre/OgreMain/include/OgreFrustum.h",
         ("            farDist = mFarDist;\n            return mFrustumPlanes;\n        }\n",
          "            farDist = mFarDist;\n            return mFrustumPlanes;\n        }\n"
          "        /// PS Vita: the one that is drawing now, its view and planes up to date (SceneManager::_renderScene).\n"
          "        static const Frustum* tlHeld;\n"))
    edit("external/ogre/OgreMain/src/OgreFrustum.cpp",
         ("    void Frustum::updateView(void) const\n    {\n",
          "    const Frustum* Frustum::tlHeld = nullptr;\n    void Frustum::updateView(void) const\n    {\n"
          "        if (tlHeld == this && !mRecalcView) return;\n"),
         ("    void Frustum::updateFrustumPlanes(void) const\n    {\n",
          "    void Frustum::updateFrustumPlanes(void) const\n    {\n"
          "        if (tlHeld == this && !mRecalcView && !mRecalcFrustum && !mRecalcFrustumPlanes) return;\n"))
    edit("external/ogre/OgreMain/src/OgreSceneManager.cpp",
         ("void SceneManager::_renderScene(Camera* camera, Viewport* vp, bool includeOverlays)\n{\n",
          """namespace {
struct TlHold // a camera's view and planes, held while it draws
{
    const Frustum* was;
    TlHold(const Camera* camera) : was(Frustum::tlHeld)
    {
        float farDist;
        camera->_tlCullPlanes(farDist);
        Frustum::tlHeld = camera;
    }
    ~TlHold() { Frustum::tlHeld = was; }
};
}
void SceneManager::_renderScene(Camera* camera, Viewport* vp, bool includeOverlays)
{
"""),
         ("    {\n        // Lock scene graph mutex, no more changes until we're ready to render\n            OGRE_LOCK_MUTEX(sceneGraphMutex);\n",
          "    std::unique_ptr<TlHold> tlHold;\n    {\n        // Lock scene graph mutex, no more changes until we're ready to render\n            OGRE_LOCK_MUTEX(sceneGraphMutex);\n"),
         ("        // Invert vertex winding?\n        mDestRenderSystem->setInvertVertexWinding(camera->isReflected());\n\n        // Set the viewport - ",
          "        tlHold.reset(new TlHold(camera));\n\n        // Invert vertex winding?\n        mDestRenderSystem->setInvertVertexWinding(camera->isReflected());\n\n        // Set the viewport - "))
print("drawing: empty groups skipped, distances once, still windows left alone; Effects: Fast")
