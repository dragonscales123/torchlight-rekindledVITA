cd ~/torchlight-vita/host-tsan; D=pu/Plugins/ParticleUniverse; mkdir -p op
F="-std=c++17 -fsanitize=thread -O1 -g -w -DNDEBUG -DOGRE_STATIC_LIB -D_GNU_SOURCE -I$D/include -I$D/src -Iogre/OgreMain/include -Ibo/include"
grep -n "PU_SOURCES" -A6 ~/torchlight-vita/src/CMakeLists.txt | head -20
[ -n "$NOPU" ] || find $D/src -name '*.cpp' | grep -v PhysX | xargs -P14 -I{} sh -c 'g++ '"$F"' -c {} -o op/$(basename {} .cpp).o 2>>pu.log'
g++ $F t.cpp op/*.o bo/lib/libOgreMainStatic.a -o t -lz -lpthread -ldl -lX11 -lXrandr 2>&1 | head -30; ls -la t
