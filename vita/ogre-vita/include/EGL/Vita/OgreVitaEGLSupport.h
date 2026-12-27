// PS Vita EGL support for OGRE: vitaGL's EGL emulation, one fullscreen surface.
#ifndef __VitaEGLSupport_H__
#define __VitaEGLSupport_H__

#include "OgreEGLSupport.h"

namespace Ogre {
    class _OgrePrivate VitaEGLSupport : public EGLSupport
    {
    public:
        explicit VitaEGLSupport(int profile);
        RenderWindow* newWindow(const String& name, unsigned int width, unsigned int height,
                                bool fullScreen, const NameValuePairList* miscParams = 0) override;
        void* getProcAddress(const char* name) const override;
    };
}
#endif
