// The grid as the Vita casts it (OGRE's jobs) against the original's one thread. args: seconds
#include "core/passability.h"
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <random>
using namespace tl::core;
#ifdef OLD
#define NAME bake_old
#else
#define NAME bake_new
#endif
std::vector<int> NAME(unsigned seed, unsigned& casts){
 std::mt19937 r(seed); auto f=[&](float a,float b){return a+(b-a)*(r()%10000)/10000.f;};
 CollisionWorld w; float X=f(20,60),Z=f(20,60); int n=200+r()%400;
 for(int i=0;i<n;i++){float x=f(0,X),z=f(0,Z),y=f(-1,3),s=f(1,9); Vec3 a{x,y,z},b{x+f(-s,s),y+f(-1,1),z+f(0,s)},c{x+f(0,s),y+f(-1,1),z+f(-s,s)}; w.add_triangle(a,b,c,r()%8==0?kNoCollideMaterial:r()%3);}
 w.build(); std::vector<PassabilityMap::Box> rooms; int k=1+r()%10; for(int i=0;i<k;i++){float x=f(0,X-12),z=f(0,Z-12);PassabilityMap::Box b;b.merge({x,-5,z},{x+f(4,12),5,z+f(4,12)});rooms.push_back(b);}
 PassabilityMap m; m.bake(w,&rooms); std::vector<int> o; casts=0; for(auto&p:m.passes()){casts+=p.ray_casts;o.push_back(p.ray_casts);o.push_back(p.passable);} for(int x=0;x<m.width();x++)for(int z=0;z<m.height();z++){o.push_back(m.map_value(x,z));float g=m.ground_at(x,z,-9);int gi;__builtin_memcpy(&gi,&g,4);o.push_back(gi);} o.push_back(m.passable_cells()); return o;}
