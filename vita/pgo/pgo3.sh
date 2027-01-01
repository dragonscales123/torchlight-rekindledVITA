# the Vita's build with the recording
set -e
cd ~/torchlight-vita; W=$PWD; export VITASDK=~/vitasdk PATH=~/vitasdk/bin:$PATH; P=${PORT:?the folder with the patchers}
rm -rf pgo/prof; python3 $P/tools/pgo_transfer.py pgo/gcc15/bin/x86_64-conda-linux-gnu-gcov-dump pgo/x86 pgo/arm pgo/prof build-ogre-desktop=build-ogre=build-ogre-pgo bgl=build-game=build-game-pgo
U="-fprofile-use=$W/pgo/prof -fprofile-partial-training -fprofile-correction -Wno-missing-profile -Wno-coverage-mismatch"
sed "s#build-ogre#build-ogre-pgo#g; s#F=\"#F=\"$U #" run/bo6.sh > run/bop.sh
bash run/bop.sh > run/bop.log 2>&1 || { tail -5 run/bop.log; exit 1; }
sed "s#build-game#build-game-pgo#g; s#-Wno-psabi\"#-Wno-psabi $U\" -DTL_OGRE_BUILD_DIR=$W/build-ogre-pgo#; s#-j6#-j12#" run/bg6.sh > run/bgp.sh
bash run/bgp.sh > run/bgp.log 2>&1 || { grep -m5 -A3 'error' run/bgp.log; exit 1; }
ls -l build-game-pgo/eboot.bin build-game-pgo/torchlight; echo PGODONE
