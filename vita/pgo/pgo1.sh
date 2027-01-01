# the PC game, by the compiler version that makes the Vita's, noting how often each branch is taken
cd ~/torchlight-vita/pgo; T=${PORT:?the folder with the patchers}/tools; G=$PWD/gcc15/bin/x86_64-conda-linux-gnu-g++
python3 $T/pgo_objects.py $PWD/x86 $G "--sysroot=/ -idirafter /usr/include/x86_64-linux-gnu -idirafter /usr/include -fprofile-generate -ftest-coverage -fprofile-update=prefer-atomic" ../host-game/srcg/build-ogre-desktop ../host-game/bgl
