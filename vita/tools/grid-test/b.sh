san=$1; f="-O2 -g -w -std=c++17"; [ $san != none ] && f="$f -fsanitize=$san"; mkdir -p o_$san; o=o_$san
g++ $f -Dtl=tl_old -DOLD -I/home/drago/torchlight-vita/src_v5/src -c t.cpp -o $o/o1.o; g++ $f -DTL_PLATFORM_VITA -I/home/drago/torchlight-vita/src/src -c t.cpp -o $o/n1.o
for x in passability collision runic_math ; do g++ $f -Dtl=tl_old -I/home/drago/torchlight-vita/src_v5/src -c /home/drago/torchlight-vita/src_v5/src/core/$x.cpp -o $o/o_$x.o; g++ $f -DTL_PLATFORM_VITA -I/home/drago/torchlight-vita/src/src -c /home/drago/torchlight-vita/src/src/core/$x.cpp -o $o/n_$x.o; done
g++ $f -D__vita__ -Ifake -c j.cpp -o $o/j.o; g++ $f $o/*.o main.cpp -o t_$san -lpthread 2>&1 | grep -E 'undefined|error' | sort -u | head -5
