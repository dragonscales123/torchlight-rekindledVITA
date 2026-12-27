// PS Vita EGL window for OGRE.
#ifndef __VitaEGLWindow_H__
#define __VitaEGLWindow_H__

#include "OgreEGLWindow.h"
#include "OgreVitaEGLSupport.h"

namespace Ogre {
    class _OgrePrivate VitaEGLWindow : public EGLWindow
    {
    protected:
        void resize(unsigned int width, unsigned int height) override {}
        void windowMovedOrResized() override {}

    public:
        explicit VitaEGLWindow(VitaEGLSupport* glsupport) : EGLWindow(glsupport) {}
        void create(const String& name, unsigned int width, unsigned int height, bool fullScreen,
                    const NameValuePairList* miscParams) override;
        void swapBuffers() override;
    };
}
#endif
