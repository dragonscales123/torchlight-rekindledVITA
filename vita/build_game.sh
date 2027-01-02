#!/bin/bash
# The game and its VPK. Output: ~/torchlight-vita/build-game, VPK copied to TorchlightVita/dist
set -e
export VITASDK=${VITASDK:-$HOME/vitasdk}; export PATH=$VITASDK/bin:$PATH
P=$(cd "$(dirname "$0")" && pwd); W=$HOME/torchlight-vita
python3 "$P/patch_engine_vita.py" $W/src; python3 "$P/patch_speed_vita.py" $W/src; python3 "$P/patch_threads_vita.py" $W/src; python3 "$P/patch_batches_vita.py" $W/src; python3 "$P/patch_freezes_vita.py" $W/src; python3 "$P/patch_load_vita.py" $W/src; python3 "$P/patch_text_vita.py" $W/src; python3 "$P/patch_update_vita.py" $W/src; python3 "$P/patch_draw_vita.py" $W/src; python3 "$P/patch_sounds_vita.py" $W/src; python3 "$P/patch_camera_vita.py" $W/src; python3 "$P/patch_bundle_vita.py" $W/src; python3 "$P/patch_buttons_vita.py" $W/src; python3 "$P/patch_map_vita.py" $W/src; python3 "$P/patch_memory_vita.py" $W/src; python3 "$P/patch_walks_vita.py" $W/src; python3 "$P/patch_gold_vita.py" $W/src; python3 "$P/patch_floors_vita.py" $W/src; python3 "$P/patch_cores_vita.py" $W/src; python3 "$P/patch_scripts_vita.py" $W/src; python3 "$P/patch_skin_vita.py" $W/src; python3 "$P/patch_build_vita.py" $W/src
[ -f $W/build-game/build.ninja ] || cmake -S $W/src -B $W/build-game -G Ninja -DCMAKE_TOOLCHAIN_FILE=$VITASDK/share/vita.toolchain.cmake \
  -DCMAKE_BUILD_TYPE=Release -DTL_VITA_PORT="$P" -DCMAKE_CXX_FLAGS="-Wl,-q -ffunction-sections -fdata-sections -Wno-psabi"
rm -f $W/build-game/torchlight  # OGRE and vitaGL are linked by name, so CMake does not see them change
ninja -C $W/build-game -k 0
cd $W/build-game
M=$W/src/external/ogre/Media
rm -rf app; mkdir -p app/RTShaderLib
cp -r $M/RTShaderLib/. app/RTShaderLib/; cp -r $M/Main app/RTShaderLib/Main; cp -r ui_pack app/ui_pack; cp -r "$P/sce_sys" app/sce_sys
# The pack's 2048x2048 sheets took 4 s each to decode, and 22 MB each as RGBA: DXT5 instead.
gcc -O2 -w -I$W/vitaGL/source/utils -o $W/dxt5 "$P/tools/dxt5.c" -lm
python3 "$P/tools/sheet_to_dds.py" $W/dxt5 app/ui_pack/media/UI/icons2/pack_widgets*.png
cp "$P/shaders/shaders.bin" shaders.bin
vita-mksfoex -d ATTRIBUTE2=12 -s APP_VER=00.01 -s TITLE_ID=TLVT00001 Torchlight param.sfo
vita-pack-vpk -s param.sfo -b eboot.bin -a app/RTShaderLib=RTShaderLib -a app/ui_pack=ui_pack -a app/sce_sys=sce_sys -a shaders.bin=shaders.bin TorchlightVita.vpk
mkdir -p "$P/../dist"; cp TorchlightVita.vpk "$P/../dist/"; ls -la "$P/../dist"
