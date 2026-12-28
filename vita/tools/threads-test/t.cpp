#include <unistd.h>
#include <Ogre.h>
#include <OgreTlJobs.h>
#include <OgreDefaultHardwareBufferManager.h>
#include "ParticleUniverseRoot.h"
#include "ParticleUniverseSystem.h"
#include "ParticleUniverseRenderer.h"
#include "ParticleUniverseTechnique.h"
#include "ParticleUniverseSystemManager.h"
#include "ParticleAffectors/ParticleUniverseColourAffector.h"
#include <atomic>
#include <random>
#include <cstdio>
using namespace Ogre; namespace PU = ParticleUniverse;
static std::mt19937 rng(7); static float R(float a,float b){return a+(b-a)*(rng()%10000)/10000.f;}
struct Rnd:Math::RandomValueProvider{uint32 s=1;Real getRandomUnit() override{
 if(tlJobWorker()){static std::atomic<uint32>st{0};uint32 x=st.fetch_add(0x9e3779b9u,std::memory_order_relaxed);x=(x^(x>>16))*0x85ebca6bu;return ((x^(x>>16))>>17)*3.05e-5f;}
 s=s*214013+2531011;return ((s>>16)&0x7fff)*3.05e-5f;}} rnd;
static PU::DynamicAttribute* fx(float v){auto*a=PU_NEW_T(PU::DynamicAttributeFixed,MEMCATEGORY_SCENE_OBJECTS)();a->setValue(v);return a;}
struct Sys{PU::ParticleSystem*p;SceneNode*n;};
static int num=0; static std::atomic<long> par{0};
static Sys make(PU::ParticleSystemManager*m,SceneManager*sc,Camera*cam){
 static const char*E[]={"Point","Box","Circle","Line","SphereSurface"};
 static const char*A[]={"Colour","Gravity","LinearForce","Scale","ScaleVelocity","Randomiser","SineForce","TextureRotator","Vortex","Jet","TextureAnimator","Align","Line","VelocityMatching","FlockCentering","PlaneCollider"};
 auto*p=m->createParticleSystem("s"+std::to_string(num++),sc);
 for(int t=0;t<1+int(rng()%2);t++){auto*q=p->createTechnique();q->setMaterialName("m");q->setVisualParticleQuota(20+rng()%100);q->getRenderer()->setSorted(rng()%2);
  auto*e=q->createEmitter(E[rng()%5]);e->setNumberOfLoops(rng()%4?-1:1);e->setDynDuration(fx(1));e->setDynEmissionRate(fx(R(5,60)));e->setDynTotalTimeToLive(fx(R(.2,2)));e->setDynVelocity(fx(3));e->setDynAngle(fx(25));
  for(int k=rng()%4;k-->0;){auto*a=q->createAffector(A[rng()%16]);if(a->getAffectorType()=="Colour"){auto*c=static_cast<PU::ColourAffector*>(a);c->addColour(0,ColourValue(1,.5,0,1));c->addColour(1,ColourValue(0,0,0,0));}}}
 auto*root=sc->getRootSceneNode();auto*n=root->createChildSceneNode(Vector3(R(-60,60),R(-5,5),R(-60,60)));auto*o=rng()%2?n->createChildSceneNode(Vector3(1,0,0)):n;
 o->attachObject(p);p->prepare();p->notifyCurrentCamera(cam);p->start();return{p,n};}
int main(int c,char**v){
 int frames=c>1?atoi(v[1]):3000;
 LogManager lm;lm.createLog("t.log",true,false,false);Root root("","","t.log");DefaultHardwareBufferManager hb;
 auto*sc=root.createSceneManager();auto*cam=sc->createCamera("c");auto*cn=sc->getRootSceneNode()->createChildSceneNode();cn->attachObject(cam);cam->setNearClipDistance(.1);cam->setFarClipDistance(60);cam->setAspectRatio(1.7);
 MaterialManager::getSingleton().initialise();ControllerManager cm; MaterialManager::getSingleton().create("m",RGN_DEFAULT);
 auto*pr=new PU::ParticleUniverseRoot();pr->initialise();Math::SetRandomValueProvider(&rnd);auto*m=PU::ParticleSystemManager::getSingletonPtr();m->setMaxNumberOfParticles(3000);m->setParticleFalloff(50);
 std::vector<Sys> ss;long parts=0;
 // skinning
 const int NV=403;auto mk=[&](bool src){auto*d=new VertexData;d->vertexCount=NV;d->vertexDeclaration->addElement(0,0,VET_FLOAT3,VES_POSITION);d->vertexDeclaration->addElement(0,12,VET_FLOAT3,VES_NORMAL);
  auto b=hb.createVertexBuffer(24,NV,HBU_CPU_ONLY,true);d->vertexBufferBinding->setBinding(0,b);if(src){d->vertexDeclaration->addElement(1,0,VET_UBYTE4,VES_BLEND_INDICES);d->vertexDeclaration->addElement(1,4,VET_FLOAT2,VES_BLEND_WEIGHTS);
  std::vector<float>f(NV*6);for(auto&x:f)x=R(-1,1);b->writeData(0,f.size()*4,f.data());auto w=hb.createVertexBuffer(12,NV,HBU_CPU_ONLY,true);d->vertexBufferBinding->setBinding(1,w);
  std::vector<uint8>g(NV*12);for(int i=0;i<NV;i++){for(int k=0;k<4;k++)g[i*12+k]=rng()%20;float a=R(0,1),bb=1-a;memcpy(&g[i*12+4],&a,4);memcpy(&g[i*12+8],&bb,4);}w->writeData(0,g.size(),g.data());}return d;};
 std::vector<VertexData*>src,dst,ref;for(int i=0;i<8;i++)src.push_back(mk(true));for(int i=0;i<40;i++){dst.push_back(mk(false));ref.push_back(mk(false));}
 long wrong=0,skins=0;std::vector<Affine3>bones(20*40);
 for(int f=0;f<frames;f++){
  while(ss.size()<70)ss.push_back(make(m,sc,cam));
  if(rng()%5==0){int i=rng()%ss.size();m->destroyParticleSystem(ss[i].p,sc);ss[i].n->removeAndDestroyAllChildren();sc->destroySceneNode(ss[i].n);ss[i]=ss.back();ss.pop_back();}
  cn->setPosition(Vector3(40*sinf(f*.02),2,40*cosf(f*.03)));cn->yaw(Radian(.05));ss[rng()%ss.size()].n->translate(Vector3(R(-1,1),0,0));
  FrameEvent e;e.timeSinceLastFrame=e.timeSinceLastEvent=R(.015,.12);root._fireFrameStarted(e);
  ControllerManager::getSingleton().updateAllControllers();sc->getRootSceneNode()->_update(true,false);
  for(auto&s:ss)s.p->notifyCurrentCamera(cam),parts+=s.p->getNumberOfEmittedParticles();
  root._fireFrameRenderingQueued(e);
  if(f%4==0){for(auto&b:bones)b=Affine3(Vector3(R(-1,1),R(-1,1),R(-1,1)),Quaternion(Radian(R(0,3)),Vector3(0.6,0.8,0)));
   int n=1+rng()%40;for(int later=0;later<2;later++){gTlSkinLater=later;for(int i=0;i<n;i++){const Affine3*mm[20];for(int k=0;k<20;k++)mm[k]=&bones[i*20+k];Mesh::softwareVertexBlend(src[i%8],(later?dst:ref)[i],mm,20,true);if(later&&i==n/2)Mesh::softwareVertexBlend(src[i%8],dst[i],mm,20,true);}gTlSkinLater=false;tlSkinJoin();}
   for(int i=0;i<n;i++){float a[NV*6],b[NV*6];dst[i]->vertexBufferBinding->getBuffer(0)->readData(0,sizeof a,a);ref[i]->vertexBufferBinding->getBuffer(0)->readData(0,sizeof b,b);wrong+=memcmp(a,b,sizeof a)!=0;skins++;}}
 }
 printf("%d systems made, %ld particle-frames, %ld skins (%ld wrong)\n",num,parts,skins,wrong);fflush(stdout);
 for(auto&s:ss)m->destroyParticleSystem(s.p,sc);pr->shutdown();delete pr;puts("shut down");fflush(stdout);_exit(0);}
