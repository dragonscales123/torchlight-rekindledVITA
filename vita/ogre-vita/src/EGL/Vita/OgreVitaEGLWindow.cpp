#include "OgreException.h"
#include "OgreGLRenderSystemCommon.h"
#include "OgreLogManager.h"
#include "OgreRoot.h"
#include "OgreStringConverter.h"

#include "OgreVitaEGLSupport.h"
#include "OgreVitaEGLWindow.h"

extern "C" int tl_vita_gl_start(unsigned width, unsigned height, int msaa);  // tl_vita_gl.c
extern "C" int tl_vita_gl_memory(char* out, unsigned size);

namespace Ogre {
    void VitaEGLWindow::swapBuffers()
    {
        EGLWindow::swapBuffers();
        static unsigned frames = 0;
        if (frames++ % 300 != 0) return;
        char line[256];
        tl_vita_gl_memory(line, sizeof line);
        LogManager::getSingleton().logMessage(line);
    }

    void VitaEGLWindow::create(const String& name, uint width, uint height, bool fullScreen,
                               const NameValuePairList* miscParams)
    {
        mName = name;
        mLeft = mTop = 0;
        mIsFullScreen = true;
        int msaa = 0;
        if (miscParams)
        {
            auto opt = miscParams->find("FSAA");
            if (opt != miscParams->end()) msaa = StringConverter::parseInt(opt->second);
        }

        // The panel's own size is the only one that needs no scaling by the display.
        if (!tl_vita_gl_start(960, 544, msaa))
            OGRE_EXCEPT(Exception::ERR_RENDERINGAPI_ERROR,
                        "vitaGL did not start; see vitagl.log",
                        "VitaEGLWindow::create");

        mWindow = 0;
        mEglDisplay = mGLSupport->getGLDisplay();
        EGLint attribs[] = {EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_NONE};
        mEglConfig = mGLSupport->selectGLConfig(attribs, NULL);
        mEglSurface = createSurfaceFromWindow(mEglDisplay, mWindow);
        mContext = createEGLContext();
        mContext->setCurrent();

        mWidth = 960;
        mHeight = 544;
        mActive = mVisible = true;
        mClosed = false;
        LogManager::getSingleton().logMessage("VitaEGLWindow: 960x544, FSAA " +
                                              StringConverter::toString(msaa));
        finaliseWindow();
    }
}
