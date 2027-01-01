# the PC game with the recording used, and the same without, to compare
cd ~/torchlight-vita/pgo; T=${PORT:?the folder with the patchers}/tools; G=$PWD/gcc15/bin/x86_64-conda-linux-gnu-g++; I="--sysroot=/ -idirafter /usr/include/x86_64-linux-gnu -idirafter /usr/include"
rm -rf xprof; mkdir xprof; (cd x86; find . -name '*.gcda') | while read f; do r=${f#./}; n=$(echo "$PWD/x86u/$r" | tr / '#'); cp "x86/$r" "xprof/$n"; done; ls xprof | wc -l
python3 $T/pgo_objects.py $PWD/x86u $G "$I -fprofile-use=$PWD/xprof -fprofile-partial-training -fprofile-correction -Wno-missing-profile -Wno-coverage-mismatch" ../host-game/srcg/build-ogre-desktop ../host-game/bgl
python3 $T/pgo_objects.py $PWD/x86n $G "$I" ../host-game/srcg/build-ogre-desktop ../host-game/bgl
for v in u n; do sed "s#/x86;#/x86$v;#; s#-fprofile-generate -Wl,-u,__gcov_dump##" ~/torchlight-vita/run/pgolink.sh > /tmp/l$v.sh; bash /tmp/l$v.sh; done; echo XDONE
