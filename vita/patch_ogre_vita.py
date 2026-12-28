#!/usr/bin/env python3
"""Adds the PS Vita to an OGRE 14.5.2 tree that already has Rekindled's patches. Safe to re-run.

usage: patch_ogre_vita.py <external/ogre>
"""
import pathlib, re, shutil, sys
ogre = pathlib.Path(sys.argv[1]); here = pathlib.Path(__file__).resolve().parent
gls = ogre / "RenderSystems/GLSupport"
BOTH = "(defined(__SWITCH__) || defined(__vita__))"

def edit(path, *pairs):
    p = ogre / path; b = p.read_bytes(); crlf = b"\r\n" in b
    s = b.decode("utf-8", "surrogateescape").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    out = (s.replace("\n", "\r\n") if crlf else s).encode("utf-8", "surrogateescape")
    if out != b: p.write_bytes(out)

# 1. What the Switch patches do, the Vita wants too: newlib, no loader, ES 2, little memory.
for p in ogre.rglob("*"):
    if p.suffix not in (".h", ".c", ".cpp") or "GL3Plus" in p.parts or "Switch" in p.parts: continue
    b = p.read_bytes()
    if b"__SWITCH__" not in b or b"__vita__" in b: continue
    b = re.sub(rb"defined\(__SWITCH__\)", BOTH.encode(), b)
    b = re.sub(rb"#ifdef __SWITCH__", b"#if " + BOTH.encode(), b)
    p.write_bytes(b)

# 2. The window backend and the GL start-up/shim.
for d in ("include/EGL/Vita", "src/EGL/Vita"):
    shutil.copytree(here / "ogre-vita" / d, gls / d, dirs_exist_ok=True)
shutil.copy(here / "ogre-vita/tl_vita_gl.c", gls / "src/EGL/Vita/tl_vita_gl.c")
edit("RenderSystems/GLSupport/CMakeLists.txt", ("elseif (NINTENDO_SWITCH)\n", '''elseif (VITA)
  file(GLOB PLATFORM_HEADERS "include/EGL/Vita/*.h" "include/EGL/*.h")
  file(GLOB PLATFORM_SOURCES "src/EGL/Vita/*.cpp" "src/EGL/Vita/*.c" "src/EGL/*.cpp")
  set(NATIVE_INCLUDES
      ${CMAKE_CURRENT_SOURCE_DIR}/include/EGL
      ${CMAKE_CURRENT_SOURCE_DIR}/include/EGL/Vita)
elseif (NINTENDO_SWITCH)
'''))
# vita-elf-create has no GOT relocations.
edit("RenderSystems/GLSupport/CMakeLists.txt", ("set_property(TARGET OgreGLSupport PROPERTY POSITION_INDEPENDENT_CODE ON)",
     "if(NOT VITA)\n  set_property(TARGET OgreGLSupport PROPERTY POSITION_INDEPENDENT_CODE ON)\nendif()"))
edit("OgreMain/CMakeLists.txt", ("if (EMSCRIPTEN OR NINTENDO_SWITCH)", "if (EMSCRIPTEN OR NINTENDO_SWITCH OR VITA)"))
edit("RenderSystems/GLES2/src/glesw.c", ("    return (GLESWglProc)eglGetProcAddress(proc);", '''#if defined(__vita__)
    extern void *tl_vita_gl_proc(const char *name);
    return (GLESWglProc)tl_vita_gl_proc(proc);
#else
    return (GLESWglProc)eglGetProcAddress(proc);
#endif'''))
# 3. Compressed levels are allocated by the upload itself. Zero-filling them first, level by level,
#    would allocate every texture twice, and vitaGL drops the chain when level 0 is sent again.
edit("RenderSystems/GLES2/src/OgreGLES2Texture.cpp", ("        if (PixelUtil::isCompressed(mFormat))\n        {\n            // Compressed formats", '''#if defined(__vita__)
        if (PixelUtil::isCompressed(mFormat))
        {
            // Allocated by the upload (tl_vita_gl.c, compressed_sub_image).
            return;
        }
        else
#endif
        if (PixelUtil::isCompressed(mFormat))
        {
            // Compressed formats'''))

# The Vita's printf has no %z: it prints "zu", takes no argument, and the next %s reads the wrong
# one. size_t is unsigned int there.
edit("RenderSystems/GLES2/src/OgreGLES2FBORenderTexture.cpp",
     ("#if OGRE_PLATFORM == OGRE_PLATFORM_EMSCRIPTEN\n        memset(mProps", "#if OGRE_PLATFORM == OGRE_PLATFORM_EMSCRIPTEN || defined(__vita__)\n        memset(mProps"))
# vitaGL caches compiled shaders by itself, one file each.
edit("RenderSystems/GLES2/src/OgreGLES2RenderSystem.cpp",
     ("            if(formats > 0)\n                rsc->setCapability(RSC_CAN_GET", "#if defined(__vita__)\n            formats = 0;\n#endif\n            if(formats > 0)\n                rsc->setCapability(RSC_CAN_GET"))
# vitaGL answers these two as integers only.
edit("RenderSystems/GLES2/src/OgreGLES2RenderSystem.cpp",
     ("        glGetFloatv(GL_MAX_VERTEX_UNIFORM_VECTORS, &floatConstantCount);", "        GLint vectors = 0;\n        glGetIntegerv(GL_MAX_VERTEX_UNIFORM_VECTORS, &vectors);\n        floatConstantCount = GLfloat(vectors);"),
     ("        glGetFloatv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &floatConstantCount);", "        glGetIntegerv(GL_MAX_FRAGMENT_UNIFORM_VECTORS, &vectors);\n        floatConstantCount = GLfloat(vectors);"))
def no_z_formats(tree):
    for p in tree.rglob("*"):
        if p.suffix not in (".h", ".c", ".cpp"): continue
        b = p.read_bytes()
        out = re.sub(rb"(%[-+ #0]*(?:\d+|\*)?(?:\.(?:\d+|\*))?)z([udxi])", rb"\1\2", b)
        if out != b: p.write_bytes(out)
for d in ("OgreMain", "RenderSystems/GLES2", "RenderSystems/GLSupport", "Components/RTShaderSystem"):
    no_z_formats(ogre / d)
print("OGRE: PS Vita added")
# 4. How many levels a compressed texture will have, for the one allocation (patch_vitagl.py).
edit("RenderSystems/GLES2/src/OgreGLES2Texture.cpp",
     ("            // Allocated by the upload (tl_vita_gl.c, compressed_sub_image).\n            return;",
      "            // Allocated by the upload (tl_vita_gl.c, compressed_sub_image).\n            tl_vgl_levels = int(mNumMipmaps) + 1;\n            return;"),
     ('#include "OgreLogManager.h"\n\nnamespace Ogre {', '#include "OgreLogManager.h"\n\n#if defined(__vita__)\nextern "C" int tl_vgl_levels;\n#endif\n\nnamespace Ogre {'))
# 5. The interface pack's big sheets are packed as deflated DDS under their own .png names (build_game.sh).
edit("OgreMain/src/OgreImage.cpp", ("\nnamespace Ogre {", "\nextern \"C\" size_t tinfl_decompress_mem_to_mem(void*, size_t, const void*, size_t, int);  // zip/miniz.h\n\nnamespace Ogre {"),
     ("            // use named codec\n            pCodec = Codec::getCodec(type);", """            // use named codec
#if defined(__vita__)
            // "DDSZ", the DDS's size, and the DDS deflated.
            uint32 head[2] = {};
            if (type == "png" && stream->read(head, 8) == 8 && memcmp(head, "DDSZ", 4) == 0)
            {
                std::vector<uchar> packed(stream->size() - 8);
                stream->read(packed.data(), packed.size());
                auto dds = std::make_shared<MemoryDataStream>(stream->getName(), head[1], true, true);
                if (tinfl_decompress_mem_to_mem(dds->getPtr(), head[1], packed.data(), packed.size(), 1) != head[1])
                    OGRE_EXCEPT(Exception::ERR_INTERNAL_ERROR, "broken sheet " + stream->getName());
                return load(dds, "dds");
            }
            stream->seek(0);
#endif
            pCodec = Codec::getCodec(type);"""))
# 6. pow(0, 0) is exp2(0 * log2(0)) here, not a number; a light without a spot falloff asks for pow(x, 0).
edit("Media/RTShaderLib/RTSLib_Lighting.glsl",
     ("    return pow(fSpotE, params.z);\n", "    return pow(max(fSpotE, 0.000001), params.z);\n"))
# 7. vitaGL's memory is not cached for the CPU, and a character's own vertices, weights and indices are read from it
#    every time it is skinned. A buffer that is locked for reading a second time keeps a copy in cached memory.
edit("RenderSystems/GLES2/include/OgreGLES2HardwareBuffer.h",
     ("            void writeDataImpl(size_t offset, size_t length, const void* pSource, bool discardWholeBuffer);\n",
      """            void writeDataImpl(size_t offset, size_t length, const void* pSource, bool discardWholeBuffer);
#if defined(__vita__)
            uint8* mTlCopy = nullptr;    // the buffer's content, while mTlCopyGood
            bool mTlCopyGood = false;
            bool mTlCopyLocked = false;  // the lock held is on the copy
            uint8 mTlReads = 0;
#endif
"""))
edit("RenderSystems/GLES2/src/OgreGLES2HardwareBuffer.cpp",
     ("    GLES2HardwareBuffer::~GLES2HardwareBuffer()\n    {\n", "    GLES2HardwareBuffer::~GLES2HardwareBuffer()\n    {\n#if defined(__vita__)\n        free(mTlCopy);\n#endif\n"),
     ("        GLenum access = 0;\n\n        // Use glMapBuffer\n", """        GLenum access = 0;
#if defined(__vita__)
        if (options != HBL_READ_ONLY)
            mTlCopyGood = false;
        else if (mTlCopyGood || mTlReads >= 1)
        {
            if (!mTlCopy)
                mTlCopy = static_cast<uint8*>(memalign(32, mSizeInBytes));
            if (mTlCopy)
            {
                if (!mTlCopyGood)
                    readData(0, mSizeInBytes, mTlCopy);
                mTlCopyGood = mTlCopyLocked = true;
                return mTlCopy + offset;
            }
        }
        else
            ++mTlReads;
#endif

        // Use glMapBuffer
"""),
     ("    void GLES2HardwareBuffer::unlockImpl()\n    {\n", """    void GLES2HardwareBuffer::unlockImpl()
    {
#if defined(__vita__)
        if (mTlCopyLocked)
        {
            mTlCopyLocked = false;
            return;
        }
#endif
"""),
     ("                                        bool discardWholeBuffer)\n    {\n        mRenderSystem->_getStateCacheManager()->bindGLBuffer(mTarget, mBufferId);\n",
      "                                        bool discardWholeBuffer)\n    {\n#if defined(__vita__)\n        mTlCopyGood = false;\n#endif\n        mRenderSystem->_getStateCacheManager()->bindGLBuffer(mTarget, mBufferId);\n"),
     ("            OGRE_EXCEPT(Exception::ERR_RENDERINGAPI_ERROR, \"GLES3 needed\");\n", "            OGRE_EXCEPT(Exception::ERR_RENDERINGAPI_ERROR, \"GLES3 needed\");\n#if defined(__vita__)\n        mTlCopyGood = false;\n#endif\n"),
     ("#include <memory>\n", "#include <memory>\n#if defined(__vita__)\n#include <malloc.h>\n#endif\n"))

# A level change takes OGRE down and up again, and the pak's 27,000 names were read from the card each time (1 s): the open
# archive and its list wait for the next one of that name.
edit("OgreMain/src/OgreZip.cpp",
     ("    void ZipArchive::load()\n    {\n        OGRE_LOCK_AUTO_MUTEX;\n", """    namespace {
    struct TlKeptZip { zip_t* file = 0; FileInfoList list; std::unordered_set<String> names; };
    std::map<String, TlKeptZip>& tlKeptZips() { static auto* kept = new std::map<String, TlKeptZip>; return *kept; }
    }
    void ZipArchive::load()
    {
        OGRE_LOCK_AUTO_MUTEX;
#if defined(__vita__)
        auto tlKept = tlKeptZips().find(mName);
        if (!mZipFile && !mBuffer && tlKept != tlKeptZips().end())
        {
            mZipFile = tlKept->second.file;
            mFileList.swap(tlKept->second.list);
            mLowerNames.swap(tlKept->second.names);
            tlKeptZips().erase(tlKept);
            for (auto& f : mFileList) f.archive = this;
            return;
        }
#endif
"""),
     ("        if (mZipFile)\n        {\n            zip_close(mZipFile);\n", """        if (mZipFile)
        {
#if defined(__vita__)
            if (!mBuffer && !tlKeptZips().count(mName))
            {
                TlKeptZip& kept = tlKeptZips()[mName];
                kept.file = mZipFile;
                kept.list.swap(mFileList);
                kept.names.swap(mLowerNames);
                mZipFile = 0;
                return;
            }
#endif
            zip_close(mZipFile);
"""))
p = ogre / "OgreMain/src/OgreZip.cpp"; s = p.read_text(encoding="utf-8")
if "#include <map>  // tl" not in s:
    i = s.index("#include "); p.write_text(s[:i] + "#include <map>  // tl\n#include <unordered_set>\n" + s[i:], encoding="utf-8")

# A worn set is one mesh of seven pieces of which one may show: what the game hides is not loaded, and a material that
# is drawn after all is loaded by the render queue's touch().
edit("OgreMain/include/OgreSubEntity.h",
     ("        SubEntity(Entity* parent, SubMesh* subMeshBasis);\n", "        SubEntity(Entity* parent, SubMesh* subMeshBasis);\n    public:\n"
      "        static bool tlLoadLater;  ///< setMaterial() leaves the material unloaded\n    private:\n"))
edit("OgreMain/src/OgreSubEntity.cpp",
     ("        mMaterialPtr->load();\n\n        // tell parent", "        if (!tlLoadLater) mMaterialPtr->load();\n\n        // tell parent"),
     ("    void SubEntity::setMaterial( const MaterialPtr& material )\n", "    bool SubEntity::tlLoadLater = false;\n    void SubEntity::setMaterial( const MaterialPtr& material )\n"))
