// PC only: samples the thread that calls tl_prof_start() by frame pointers. TL_PROF=file
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <link.h>
#include <pthread.h>
#include <sys/syscall.h>
#include <ucontext.h>
#include <unistd.h>
static uintptr_t lo, hi, base, text_end; static uint32_t* buf; static size_t at, cap = 40u << 20;
static void on(int, siginfo_t*, void* c) {
    auto* u = static_cast<ucontext_t*>(c); uintptr_t pc = u->uc_mcontext.gregs[REG_RIP], fp = u->uc_mcontext.gregs[REG_RBP];
    if (at + 70 > cap) return; size_t s = at++; uint32_t n = 0;
    auto put = [&](uintptr_t a) { buf[at++] = a >= base && a < text_end ? uint32_t(a - base) : 0xffffffffu; ++n; };
    put(pc);
    while (n < 60 && fp > lo && fp + 16 < hi && !(fp & 7)) { auto* f = reinterpret_cast<uintptr_t*>(fp); put(f[1]); if (f[0] <= fp) break; fp = f[0]; }
    buf[s] = n;
}
void tl_prof_start() {
    static bool done = false; const char* name = getenv("TL_PROF"); if (done || !name) return; done = true;
    buf = static_cast<uint32_t*>(malloc(cap * 4)); pthread_attr_t a; pthread_getattr_np(pthread_self(), &a); void* s; size_t z; pthread_attr_getstack(&a, &s, &z); lo = (uintptr_t)s; hi = lo + z;
    dl_iterate_phdr([](dl_phdr_info* i, size_t, void*) { if (base) return 1; base = i->dlpi_addr; for (int k = 0; k < i->dlpi_phnum; ++k) if (i->dlpi_phdr[k].p_type == PT_LOAD) text_end = base + i->dlpi_phdr[k].p_vaddr + i->dlpi_phdr[k].p_memsz; return 1; }, nullptr);
    struct sigaction sa{}; sa.sa_sigaction = on; sa.sa_flags = SA_SIGINFO | SA_RESTART; sigaction(SIGPROF, &sa, nullptr);
    sigevent e{}; e.sigev_notify = SIGEV_THREAD_ID; e.sigev_signo = SIGPROF; e._sigev_un._tid = (int)syscall(SYS_gettid); timer_t t; timer_create(CLOCK_THREAD_CPUTIME_ID, &e, &t);
    itimerspec it{{0, 500000}, {0, 500000}}; timer_settime(t, 0, &it, nullptr);
}
void tl_prof_end() { const char* name = getenv("TL_PROF"); if (!name || !buf) return; signal(SIGPROF, SIG_IGN); if (FILE* f = fopen(name, "wb")) { fwrite(buf, 4, at, f); fclose(f); } }
