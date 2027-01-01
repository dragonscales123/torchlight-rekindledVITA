# train.sh <slot> <frames> <args>
S=$1 N=$2; shift 2; H=~/torchlight-vita/host-game; D=$H/h_$S; mkdir -p $D/save; [ -e $D/pak.zip ] || { ln -s $H/run/pak.zip $D/pak.zip; ln -s $H/run/music $D/music; cp $H/w_new/config.txt $D/; }
rm -rf $D/save/*.svt $D/shadercache.bin; cd $D
export LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=3 HOME=$D TL_GCOV_N=$N
timeout ${T:-600} $H/../pgo/x86/torchlight --game-data $D --pak pak.zip --auto-new-game --class ${CL:-Vanquisher} --pet Dog --no-intro --width 320 --height 180 --mute --play --invulnerable "$@" > out.txt 2>&1; echo "$* rc $? $(grep -a -c 'GCOV dumped' out.txt) $(grep -a 'fps over' out.txt | tail -1 | cut -c30-90)"
