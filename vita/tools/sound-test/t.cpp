// Sounds decoded later must be the ones decoded whole. Arguments: some .ogg files of the game.
// g++ -std=c++17 -O1 -g -fsanitize=thread (then address) -DTL_HAVE_VORBIS=1 -Isrc <this> src/platform/desktop/platform_{audio,log,frame,profiler}.cpp
//     libtl_core.a libtl_formats.a libtl_stb.a -lasound -lpthread -ldl -lz; with no sound card, an asound.conf whose default is "type null".
#include "core/audio.h"
#include "core/log.h"
#include <chrono>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <thread>
#include <vector>
using namespace tl::core; using C=std::chrono::steady_clock;
int main(int c,char**v){ audio_init(); int bad=0,n=0; double sync=0,later=0; std::vector<SamplePtr> a,b; size_t peakwait=0;
 for(int i=1;i<c;i++){std::ifstream f(v[i],std::ios::binary);std::vector<uint8_t> d((std::istreambuf_iterator<char>(f)),{});
  auto t0=C::now();auto s=audio_decode_ogg(d,v[i]);auto t1=C::now();auto l=audio_decode_ogg_later(d,v[i]);auto t2=C::now();
  sync+=std::chrono::duration<double>(t1-t0).count();later+=std::chrono::duration<double>(t2-t1).count();
  if(l) audio_play_voice(l,std::to_string(i),0.01f,0,i%5==0); a.push_back(s);b.push_back(l);}
 for(size_t i=0;i<a.size();i++){ if(!a[i]||!b[i]){bad+=(!a[i])!=(!b[i]);continue;} n++; while(b[i]->decoded.load()!=SIZE_MAX&&b[i]->decoded.load()<b[i]->frames)std::this_thread::sleep_for(std::chrono::milliseconds(2));
  size_t m=std::min(a[i]->frames,b[i]->frames); bool same=std::equal(a[i]->samples.begin(),a[i]->samples.begin()+m,b[i]->samples.begin()); long df=(long)a[i]->frames-(long)b[i]->frames; if(!same||labs(df)>4096){bad++;printf("%s same %d frames %zu %zu\n",v[i+1],same,a[i]->frames,b[i]->frames);} }
 for(int k=0;k<300;k++){std::vector<uint8_t> d;std::ifstream f(v[1+k%(c-1)],std::ios::binary);d.assign((std::istreambuf_iterator<char>(f)),{});auto l=audio_decode_ogg_later(std::move(d),"x");if(k%3)audio_play_voice(l,"k"+std::to_string(k%7),0.01f,0);if(k%11==0)audio_stop_voices();}
 printf("%d sounds, %d wrong; whole %.3f s, later %.3f s\n",n,bad,sync,later);audio_stop_voices();std::this_thread::sleep_for(std::chrono::milliseconds(300));fflush(stdout);_Exit(bad);}
