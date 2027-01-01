cd ~/torchlight-vita/pgo/x86; rm -f *.a
for l in OgreMain RenderSystem_GLES2 OgreGLSupport Codec_STBI OgreRTShaderSystem OgreOverlay; do :; done
find build-ogre-desktop -name '*.o' | xargs ar qc libogre.a
find bgl/CMakeFiles/tl_core.dir bgl/CMakeFiles/tl_particleuniverse.dir bgl/CMakeFiles/tl_formats.dir bgl/CMakeFiles/tl_stb.dir -name '*.o' | xargs ar qc libtl.a
O=$(find bgl/CMakeFiles/torchlight.dir -name '*.o')
../gcc15/bin/x86_64-conda-linux-gnu-g++ --sysroot=/ -fprofile-generate -Wl,-u,__gcov_dump -static-libstdc++ -static-libgcc -B/usr/lib/x86_64-linux-gnu -L/usr/lib/x86_64-linux-gnu -L/lib/x86_64-linux-gnu -L$HOME/torchlight-vita/host-game/pre/lib $HOME/torchlight-vita/host-game/hs.o $O -o torchlight -Wl,--start-group libtl.a libogre.a -Wl,--end-group -lfreetype -lz -lGLESv2 -lX11 -ldl -lpthread /usr/lib/x86_64-linux-gnu/libEGL.so /usr/lib/x86_64-linux-gnu/libXrandr.so -lasound 2>&1 | tail -8 | cut -c1-400
ls -l torchlight
