#include "render/depth_buffer.h"

#include "core/log.h"

#include <cmath>

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>

#include <cstring>
#endif

#if defined(TL_PLATFORM_ANDROID) || defined(TL_PLATFORM_SWITCH) || defined(TL_PLATFORM_IOS) || defined(TL_PLATFORM_VITA) || (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#define TL_HAS_GLES_DEPTH_BITS 1
#if defined(TL_PLATFORM_IOS)
#include <OpenGLES/ES2/gl.h>
#else
#include <GLES2/gl2.h>
#endif
#endif

namespace tl::render {

float depth_buffer_units() {
    static float units = 0.0f;
    if (units > 0.0f) return units;
    int bits = 24;
#if defined(TL_HAS_GLES_DEPTH_BITS)
    GLint got = 0;
    glGetIntegerv(GL_DEPTH_BITS, &got);
    if (got > 0) bits = static_cast<int>(got);
#endif
    units = std::ldexp(1.0f, bits);
    TL_LOG_INFO("depth buffer: %d bits", bits);
    return units;
}

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
namespace renderer_detail {

// PORT (ArkOS speed work, PERF.md stage 1.2): see renderer_impl.h. glInvalidateFramebuffer on a
// GLES 3 context, else GL_EXT_discard_framebuffer's glDiscardFramebufferEXT (the same call for
// a frame buffer object), else nothing; chosen once, with the map's context current.
void discard_map_depth() {
    static const PFNGLDISCARDFRAMEBUFFEREXTPROC discard = [] {
        const char* version = reinterpret_cast<const char*>(glGetString(GL_VERSION));
        const char* extensions = reinterpret_cast<const char*>(glGetString(GL_EXTENSIONS));
        PFNGLDISCARDFRAMEBUFFEREXTPROC fn = nullptr;
        const char* how = "kept";
        if (version != nullptr && std::strncmp(version, "OpenGL ES 3", 11) == 0) {
            fn = reinterpret_cast<PFNGLDISCARDFRAMEBUFFEREXTPROC>(
                eglGetProcAddress("glInvalidateFramebuffer"));
            how = "invalidated (glInvalidateFramebuffer)";
        }
        if (fn == nullptr && extensions != nullptr &&
            std::strstr(extensions, "GL_EXT_discard_framebuffer") != nullptr) {
            fn = reinterpret_cast<PFNGLDISCARDFRAMEBUFFEREXTPROC>(
                eglGetProcAddress("glDiscardFramebufferEXT"));
            how = "discarded (glDiscardFramebufferEXT)";
        }
        TL_LOG_INFO("projector maps: depth and stencil %s after each draw (%s)",
                    fn != nullptr ? how : "kept", version != nullptr ? version : "no version");
        return fn;
    }();
    if (discard == nullptr) return;
    // The map's own frame buffer, never the window's (0, whose names differ).
    GLint bound = 0;
    glGetIntegerv(GL_FRAMEBUFFER_BINDING, &bound);
    if (bound == 0) return;
    static const GLenum kAttachments[] = {GL_DEPTH_ATTACHMENT, GL_STENCIL_ATTACHMENT};
    discard(GL_FRAMEBUFFER, 2, kAttachments);
}

}  // namespace renderer_detail
#endif

}  // namespace tl::render
