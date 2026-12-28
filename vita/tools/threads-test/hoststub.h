#pragma once
#include <semaphore.h>
#include <unistd.h>
#include <sys/syscall.h>
typedef int SceUID; enum{SCE_KERNEL_CPU_MASK_USER_1,SCE_KERNEL_CPU_MASK_USER_2};
static sem_t gS; inline int sceKernelGetThreadId(){static thread_local int id=syscall(SYS_gettid);return id;} inline void sceKernelChangeThreadCpuAffinityMask(int,int){}
inline void sceKernelWaitSema(int,int,void*){while(sem_wait(&gS));} inline int sceKernelCreateSema(const char*,int,int,int,void*){sem_init(&gS,0,0);return 1;}
inline void sceKernelSignalSema(int,int){sem_post(&gS);} inline void sceKernelDelayThread(int u){usleep(u);}
