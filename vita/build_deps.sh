#!/bin/bash
# vitaGL into a prefix of our own (the installed SDK's copy is left alone). Shader logs on: turn
# HAVE_SHARK_LOG and LOG_ERRORS off, and NO_DEBUG=1 on, for speed once the game runs.
set -e
P=$(cd "$(dirname "$0")" && pwd)
export VITASDK=${VITASDK:-$HOME/vitasdk}; export PATH=$VITASDK/bin:$PATH
cd $HOME/torchlight-vita/vitaGL; make clean > /dev/null
# Messages to a file (ogre-vita/tl_vita_gl.c), and the source of any shader the compiler refuses.
sed -i 's/^#define vgl_log sceClibPrintf$/void tl_vgl_log(const char *format, ...);\nvoid tl_vgl_dump(const char *what, const char *source);\n#define vgl_log tl_vgl_log/' source/utils/debug_utils.h
grep -q tl_vgl_dump source/custom_shaders.c || sed -i 's/^\ts->prog = shark_compile_shader_extended(.*$/&\n\tif (!s->prog) tl_vgl_dump(s->type == GL_FRAGMENT_SHADER ? "fragment shader" : "vertex shader", (const char *)s->source);/' source/custom_shaders.c
# OGRE names 17 attributes before a link; the table has room for 16, and the 17th went over the
# allocator's own records.
sed -i 's/vglMalloc(sizeof(attr_mapping) \* VERTEX_ATTRIBS_NUM)/vglMalloc(sizeof(attr_mapping) * 64)/; s/^\t\tp->glsl_attr_map\[p->num_glsl_attr\]\.idx = index;$/\t\tif (p->num_glsl_attr >= 64) return;\n&/' source/custom_shaders.c
# GLSL ES 1.00 has no transpose(), so OGRE writes its own; Cg has one, and they would clash.
grep -q vgl_transpose source/shaders/glsl_translator_hdr.h || sed -i 's/^#define fract(x) frac(x)$/&\n#define transpose vgl_transpose/' source/shaders/glsl_translator_hdr.h
python3 "$P/patch_vitagl.py" .
# Not HAVE_VERTEX_LAYOUT_CACHE: it knows a vertex array by its address, and a new one at a deleted one's got
# the old layout; 1% of draws hit it.
# With PROFILE=1, its report every 300 frames, not 30. Not in play: it goes to the memory card from the drawing thread,
# which held a frame for up to 0.5 s, and it reads the clock at every draw.
sed -i 's/vgl_framecount % 30) == 0/vgl_framecount % 300) == 0/; s/Last 30 frames/Last 300 frames/' source/gxm.c
make -j12 HAVE_SHADER_CACHE=1 ${PROFILE:+HAVE_PROFILING=1} NO_TILE_CLIPPER=1 HAVE_SHARK_LOG=1 LOG_ERRORS=2 NO_SPLASHSCREEN=1 > ../vitagl.log 2>&1
cp libvitaGL.a ../prefix/lib/; cp source/vitaGL.h ../prefix/include/; echo "vitaGL built"
