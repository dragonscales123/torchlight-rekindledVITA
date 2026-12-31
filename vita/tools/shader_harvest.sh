# harv.sh <slot> <seconds> <parade> <args…>: one PC run that adds its shaders to host-game/sh
S=$1 T=$2 P=$3; shift 3; H=~/torchlight-vita/host-game; D=$H/h_$S; mkdir -p $D/save $H/sh/v $H/sh/f
[ -e $D/pak.zip ] || { ln -s $H/run/pak.zip $D/pak.zip; ln -s $H/run/music $D/music; cp $H/w_new/config.txt $D/; }
rm -rf $D/save/*.svt $D/shadercache.bin; cd $D
export MESA_GLES_VERSION_OVERRIDE=2.0 LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=2 HOME=$D TL_SHADER_DUMP=$H/sh PARADE=$P
timeout $T script -qfec "$H/bgl/torchlight --game-data $D --pak pak.zip --auto-new-game --class ${CL:-Vanquisher} --pet ${PET:-Dog} --no-intro --width 960 --height 544 --mute --play --no-tips --invulnerable $*" out.txt > /dev/null 2>&1
echo "$* rc $? v $(ls $H/sh/v | wc -l) f $(ls $H/sh/f | wc -l) $(grep -a 'PARADE done\|uncaught' out.txt | cut -c1-150 | tr '\n' ' ')"
