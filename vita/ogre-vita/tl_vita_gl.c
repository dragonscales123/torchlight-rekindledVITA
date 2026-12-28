// vitaGL start-up, and entry points OGRE's GLES2 render system asks for that vitaGL spells
// differently or lacks. In OgreGLSupport, which every GL user links.
#include <vitaGL.h>
#include <psp2/io/fcntl.h>
#include <psp2/io/stat.h>
#include <psp2/kernel/clib.h>

#include <stdarg.h>
#include <string.h>

// vitaGL's own messages (port/build_deps.sh points vgl_log here), and shaders it could not compile.
static SceUID log_file(void) {
    static SceUID file = -1;
    if (file < 0)
        file = sceIoOpen("ux0:data/torchlight/vitagl.log", SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0777);
    return file;
}
void tl_vgl_log(const char *format, ...) {
    static int lines = 0;
    if (strstr(format, "unimplemented function") != NULL) return;  // OGRE's loader asks for them all
    if (++lines > 4000) return;  // an error on every draw would fill the card
    char text[1024];
    va_list args;
    va_start(args, format);
    sceClibVsnprintf(text, sizeof text, format, args);
    va_end(args);
    sceClibPrintf("%s", text);
    sceIoWrite(log_file(), text, strlen(text));
}
void tl_vgl_dump(const char *what, const char *source) {
    static int dumps = 0;
    if (source == NULL || ++dumps > 12) return;
    tl_vgl_log("==== %s that did not compile, as given to the compiler ====\n", what);
    // The translator's own header is the same every time; from its last line on is the shader.
    const char *body = strstr(source, "varying out float4 gl_FragColor : COLOR;");
    if (body == NULL) body = source;
    sceIoWrite(log_file(), body, strlen(body));
    tl_vgl_log("\n==== end ====\n");
}

int tl_vita_gl_start(unsigned width, unsigned height, int msaa) {
    static int started = 0;  // OGRE's window is made again on New Game; vitaGL starts once
    if (started) return 1;
    // The two places vitaGL looks in.
    SceIoStat compiler;
    if (sceIoGetstat("ur0:/data/libshacccg.suprx", &compiler) < 0 &&
        sceIoGetstat("ur0:data/external/libshacccg.suprx", &compiler) < 0) {
        tl_vgl_log("no libshacccg.suprx in ur0:data/ or ur0:data/external/\n");
        return 0;
    }
    vglSetupGarbageCollector(127, 0x20000);
    vglUseTripleBuffering(GL_TRUE);  // two made the swap wait 5 ms a frame for the panel
    // For attributes a mesh does not have, which nothing here sets: every vertex array had 64 KB of the
    // GPU's memory for them, 35 MB with the bag open. Sixteen vectors are what is written.
    vglSetVertexAttribPoolSize(4096, 512);
    vglSetParamBufferSize(6 * 1024 * 1024);
    // Whatever RAM the newlib heap left goes to vitaGL's pools, less 12 MB for threads and system use.
    vglInitExtended(0, width, height, 12 * 1024 * 1024,
                    msaa >= 4 ? SCE_GXM_MULTISAMPLE_4X
                              : msaa >= 2 ? SCE_GXM_MULTISAMPLE_2X : SCE_GXM_MULTISAMPLE_NONE);
    // vglInit's own result is about the resolution, not failure; a live string means a context.
    started = glGetString(GL_VERSION) != NULL;
    return started;
}

// OGRE uploads a compressed level whole. The level was not allocated beforehand (GLES2Texture
// skips that on the Vita), so this both allocates and fills it.
static void compressed_sub_image(GLenum target, GLint level, GLint x, GLint y, GLsizei w, GLsizei h,
                                 GLenum format, GLsizei size, const void *data) {
    if (x != 0 || y != 0) {
        sceClibPrintf("[torchlight] partial compressed upload at %d,%d ignored\n", x, y);
        return;
    }
    glCompressedTexImage2D(target, level, format, w, h, 0, size, data);
}

// A frame while a system dialog is up: black, with the dialog drawn over it by the swap.
void tl_vita_gl_dialog_frame(void) {
    GLint framebuffer = 0;
    GLfloat colour[4] = {0, 0, 0, 1};
    glGetIntegerv(GL_FRAMEBUFFER_BINDING, &framebuffer);
    glGetFloatv(GL_COLOR_CLEAR_VALUE, colour);
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glClearColor(0, 0, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    vglSwapBuffers(GL_TRUE);
    glClearColor(colour[0], colour[1], colour[2], colour[3]);
    glBindFramebuffer(GL_FRAMEBUFFER, (GLuint)framebuffer);
}

// What vitaGL's pools have left, to the game's log (the window writes it every 10 s).
int tl_vita_gl_memory(char *out, unsigned size) {
    return sceClibSnprintf(out, size, "GPU memory free/total KB: VRAM %u/%u, RAM %u/%u, phycont %u/%u, budget %u/%u",
        (unsigned)vglMemFree(VGL_MEM_VRAM) >> 10, (unsigned)vglMemTotal(VGL_MEM_VRAM) >> 10,
        (unsigned)vglMemFree(VGL_MEM_RAM) >> 10, (unsigned)vglMemTotal(VGL_MEM_RAM) >> 10,
        (unsigned)vglMemFree(VGL_MEM_PHYCONT) >> 10, (unsigned)vglMemTotal(VGL_MEM_PHYCONT) >> 10,
        (unsigned)vglMemFree(VGL_MEM_BUDGET) >> 10, (unsigned)vglMemTotal(VGL_MEM_BUDGET) >> 10);
}

// Asked for on every pass, and not in ES 2: an error line each time, thousands in a level.
static void gl_enable(GLenum cap) { if (cap != 0x809E /* sample alpha to coverage */) glEnable(cap); }
static void gl_disable(GLenum cap) { if (cap != 0x809E) glDisable(cap); }
static void pixel_store_i(GLenum name, GLint value) {
    if (name == 0x0CF5 /* GL_UNPACK_ALIGNMENT */ || name == 0x0D05 /* PACK */) return;  // rows are always tight
    glPixelStorei(name, value);
}

static void tex_parameter_fv(GLenum target, GLenum pname, const GLfloat *params) {
    if (pname == 0x1004 /* GL_TEXTURE_BORDER_COLOR */) return;  // no border colour in sceGxm
    glTexParameterf(target, pname, params[0]);
}

static void tex_storage_2d(GLenum target, GLsizei levels, GLenum internal, GLsizei w, GLsizei h) {
    (void)target; (void)levels; (void)internal; (void)w; (void)h;
    sceClibPrintf("[torchlight] glTexStorage2D called on an ES 2 context\n");
}

// ES 2 has these; vitaGL does not. OGRE only asks for a message, or tidies up, with them.
static void validate_program(GLuint program) { (void)program; }
static void detach_shader(GLuint program, GLuint shader) { (void)program; (void)shader; }
static GLboolean is_program_pipeline(GLuint pipeline) { (void)pipeline; return GL_FALSE; }

void *tl_vita_gl_proc(const char *name) {
    static const struct { const char *name; void *proc; } own[] = {
        {"glCompressedTexSubImage2D", (void *)compressed_sub_image},
        {"glEnable", (void *)gl_enable},
        {"glDisable", (void *)gl_disable},
        {"glPixelStorei", (void *)pixel_store_i},
        {"glTexParameterfv", (void *)tex_parameter_fv},
        {"glValidateProgram", (void *)validate_program},
        {"glDetachShader", (void *)detach_shader},
        {"glIsProgramPipelineEXT", (void *)is_program_pipeline},
        {"glTexStorage2D", (void *)tex_storage_2d},
    };
    for (unsigned i = 0; i < sizeof own / sizeof own[0]; ++i)
        if (strcmp(own[i].name, name) == 0) return own[i].proc;
    void *proc = (void *)vglGetProcAddress(name);
    if (proc != NULL) return proc;
    // An extension's name for what vitaGL has under the core one (glBindVertexArrayOES).
    size_t n = strlen(name);
    char core[96];
    if (n > 3 && n < sizeof core && (!strcmp(name + n - 3, "OES") || !strcmp(name + n - 3, "EXT"))) {
        memcpy(core, name, n - 3);
        core[n - 3] = 0;
        return (void *)vglGetProcAddress(core);
    }
    return NULL;
}

// Offscreen EGL surfaces: vitaGL has none, and OGRE renders to textures through framebuffers.
void *eglCreatePbufferSurface(void *display, void *config, const int *attribs) {
    (void)display; (void)config; (void)attribs;
    return NULL;
}
