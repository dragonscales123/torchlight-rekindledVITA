#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <vector>
std::vector<int> bake_old(unsigned,unsigned&); std::vector<int> bake_new(unsigned,unsigned&);
int main(int c,char**v){auto t=std::chrono::steady_clock::now();unsigned long rounds=0,casts=0;unsigned s=1;int bad=0;for(;std::chrono::steady_clock::now()-t<std::chrono::seconds(atoi(v[1]));s++){unsigned a,b;auto o=bake_old(s,a),n=bake_new(s,b);if(o!=n){bad++;}casts+=b;}printf("%u levels, %lu casts, %d differ\n",s-1,casts,bad);fflush(stdout);_Exit(bad!=0);}
