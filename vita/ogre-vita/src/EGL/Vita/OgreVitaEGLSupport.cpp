#include "OgreException.h"
#include "OgreLogManager.h"
#include "OgreRoot.h"
#include "OgreStringConverter.h"

#include "OgreGLUtil.h"
#include "OgreVitaEGLSupport.h"
#include "OgreVitaEGLWindow.h"

extern "C" void* tl_vita_gl_proc(const char* name);  // tl_vita_gl.c

namespace Ogre {
    GLNativeSupport* getGLSupport(int profile) { return new VitaEGLSupport(profile); }

    VitaEGLSupport::VitaEGLSupport(int profile) : EGLSupport(profile)
    {
        mNativeDisplay = EGL_DEFAULT_DISPLAY;
        mGLDisplay = getGLDisplay();
    }

    void* VitaEGLSupport::getProcAddress(const char* name) const { return tl_vita_gl_proc(name); }

    RenderWindow* VitaEGLSupport::newWindow(const String& name, unsigned int width,
                                            unsigned int height, bool fullScreen,
                                            const NameValuePairList* miscParams)
    {
        VitaEGLWindow* window = new VitaEGLWindow(this);
        window->create(name, width, height, fullScreen, miscParams);
        return window;
    }
}
