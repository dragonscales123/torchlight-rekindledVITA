#!/bin/bash
# The same program with every function noting itself (platform_profiler.cpp), in build dirs of its own.
# Slower than the game itself; for where the time goes, not how much. Output: ~/torchlight-vita/build-game-prof/eboot.bin
set -e
export VITASDK=${VITASDK:-$HOME/vitasdk}; export PATH=$VITASDK/bin:$PATH
P=$(cd "$(dirname "$0")" && pwd); W=$HOME/torchlight-vita
I="-finstrument-functions -finstrument-functions-exclude-file-list=.h,/include/,platform_profiler,arm-vita-eabi/,ogre/OgreMain/src/zip,stb_ -DTL_VITA_INSTRUMENT=1"
mkdir -p $W/prefix-prof $W/vitaGL-prof; cp -r $W/prefix/. $W/prefix-prof/; cp -r $W/vitaGL/source $W/vitaGL/Makefile $W/vitaGL-prof/
flags=$(grep -m1 -o 'HAVE_SHADER_CACHE=1.*NO_SPLASHSCREEN=1' "$P/build_deps.sh")
flags=${flags/\$\{PROFILE:+HAVE_PROFILING=1\}/HAVE_PROFILING=1}
(cd $W/vitaGL-prof && make clean > /dev/null && make -j12 $flags CC="arm-vita-eabi-gcc $I" > ../vitagl-prof.log 2>&1 && cp libvitaGL.a ../prefix-prof/lib/)
sed "s#build-ogre#build-ogre-prof#g; s#F=\"#F=\"$I #; s#\$W/prefix#\$W/prefix-prof#" "$P/build_ogre.sh" | sed "s#^P=.*#P=$P; W=$W; X=$W/prefix-prof#" > /tmp/bo.sh
sed -i "s/^cmake -S/cmake -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -S/" /tmp/bo.sh  # the hooks are not in a test program
bash /tmp/bo.sh
cmake -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -S $W/src -B $W/build-game-prof -G Ninja -DCMAKE_TOOLCHAIN_FILE=$VITASDK/share/vita.toolchain.cmake -DCMAKE_BUILD_TYPE=Release \
  -DTL_VITA_PORT="$P" -DTL_VITA_PREFIX=$W/prefix-prof -DTL_OGRE_BUILD_DIR=$W/build-ogre-prof -DCMAKE_CXX_FLAGS="-Wl,-q -ffunction-sections -fdata-sections -Wno-psabi $I"
rm -f $W/build-game-prof/torchlight; ninja -C $W/build-game-prof -k 0
