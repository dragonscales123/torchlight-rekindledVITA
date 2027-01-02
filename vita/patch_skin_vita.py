#!/usr/bin/env python3
"""Characters' vertices by NEON written for the Cortex-A9 (ogre-vita/OgreTlSkin.h; tools/skin_test.cpp), and where the part
of the drawing goes that was in none of the log's phases. Run after patch_scripts_vita.py; safe to re-run.

usage: patch_skin_vita.py <checkout>
"""
import pathlib, shutil, sys
root = pathlib.Path(sys.argv[1]); here = pathlib.Path(__file__).resolve().parent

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

O = "external/ogre/OgreMain/src/"
if (root / O).exists():
    a, b = here / "ogre-vita/OgreTlSkin.h", root / O / "OgreTlSkin.h"
    if not b.exists() or a.read_bytes() != b.read_bytes(): shutil.copyfile(a, b)
edit(O + "OgreOptimisedUtilSSE.cpp",
     ('#include "OgreSIMDHelper.h"\n', '#include "OgreSIMDHelper.h"\n#if defined(__vita__)\n#include "OgreTlSkin.h"\n#include <atomic>\nnamespace Ogre { std::atomic<unsigned> gTlSkinned{0}; }  // vertices, for the log\n#endif\n'),
     ("        size_t numWeightsPerVertex,\n        size_t numVertices)\n    {\n\n        __OGRE_CHECK_STACK_ALIGNED_FOR_SSE();\n",
      """        size_t numWeightsPerVertex,
        size_t numVertices)
    {
#if defined(__vita__)
        gTlSkinned.fetch_add(static_cast<unsigned>(numVertices), std::memory_order_relaxed);
        if (pSrcNorm)
            tlskin::run<true>(pSrcPos, pDestPos, pSrcNorm, pDestNorm, pBlendWeight, pBlendIndex, blendMatrices, srcPosStride,
                              destPosStride, srcNormStride, destNormStride, blendWeightStride, blendIndexStride,
                              numWeightsPerVertex, numVertices);
        else
            tlskin::run<false>(pSrcPos, pDestPos, pSrcNorm, pDestNorm, pBlendWeight, pBlendIndex, blendMatrices, srcPosStride,
                               destPosStride, srcNormStride, destNormStride, blendWeightStride, blendIndexStride,
                               numWeightsPerVertex, numVertices);
        return;
#endif

        __OGRE_CHECK_STACK_ALIGNED_FOR_SSE();
"""))
edit(O + "OgreSceneManager.cpp",
     ('#include "OgreInstanceBatch.h"\n', '#include "OgreInstanceBatch.h"\n#include "OgreTimer.h"\n'),
     ("void SceneManager::prepareRenderQueue(void)\n",
      """// PS Vita: microseconds spent getting the queue ready, waiting for the workers, clearing, ending and sending vertices, for the game's log
_OgreExport unsigned long long gTlSpent[5] = {};
static unsigned long long tlNow() { return static_cast<unsigned long long>(Root::getSingleton().getTimer()->getMicroseconds()); }
static unsigned long long gTlMark = 0;
static void tlSpent(int on) { const auto now = tlNow(); if (on >= 0) gTlSpent[on] += now - gTlMark; gTlMark = now; }
void SceneManager::prepareRenderQueue(void)
"""),
     ("            prepareRenderQueue();\n", "            tlSpent(-1);\n            prepareRenderQueue();\n            tlSpent(0);\n"),
     ("            mAutoParamDataSource->setMainCamBoundsInfo(&(camVisObjIt->second));\n", "            tlSpent(-1);\n            mAutoParamDataSource->setMainCamBoundsInfo(&(camVisObjIt->second));\n"),
     ("    } // end lock on scene graph mutex\n\n", "    } // end lock on scene graph mutex\n    tlJobJoin();\n    tlSpent(1);\n\n"),
     ("    if (mCurrentViewport->getClearEveryFrame())\n", "    tlSpent(4);\n    if (mCurrentViewport->getClearEveryFrame())\n"),
     ('        OgreProfileGroup("_renderVisibleObjects", OGREPROF_RENDERING);\n', '        OgreProfileGroup("_renderVisibleObjects", OGREPROF_RENDERING);\n        tlSpent(2);\n'),
     ("    // End frame\n    mDestRenderSystem->_endFrame();\n", "    // End frame\n    tlSpent(-1);\n    mDestRenderSystem->_endFrame();\n    tlSpent(3);\n"))
edit("src/render/renderer_world.cpp",
     ("                // Which part of core 0's frame is worth another core: the\n", """#if defined(TL_PLATFORM_VITA)
                {
                    static unsigned long long was[5] = {};
                    double ms[5];
                    for (int i = 0; i < 5; ++i) {
                        ms[i] = static_cast<double>(Ogre::gTlSpent[i] - was[i]) / n / 1000.0;
                        was[i] = Ogre::gTlSpent[i];
                    }
                    TL_LOG_INFO("  rest of submit: queue made ready %.2f, skinning and particles waited for %.2f, sent to the GPU in %.2f, clears %.2f, "
                                "scenes ended %.2f ms; %.0f vertices skinned a frame", ms[0], ms[1], ms[4], ms[2], ms[3],
                                static_cast<double>(Ogre::gTlSkinned.exchange(0)) / n);
                }
#endif
                // Which part of core 0's frame is worth another core: the
"""))
p = root / "src/render/renderer_world.cpp"; s = p.read_bytes().decode("utf-8")
if "extern unsigned long long gTlSpent" not in s:
    nl = "\r\n" if "\r\n" in s else "\n"; at = s.index("namespace tl::render {")
    s = s[:at] + "#if defined(TL_PLATFORM_VITA)" + nl + "#include <atomic>" + nl + "namespace Ogre { extern unsigned long long gTlSpent[5]; extern std::atomic<unsigned> gTlSkinned; }" + nl + "#endif" + nl + s[at:]
    p.write_bytes(s.encode("utf-8"))
print("skin: ok")
