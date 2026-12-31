// Where the game's thread spends its time, sampled: a thread on core 2 suspends it a hundred times a second,
// reads its registers and the top of its stack, and resumes it. Only when `ux0:data/torchlight/profile`
// exists. Samples go to `profile.bin` there; vita/tools/profile_report.py reads them against the ELF.
//
// profile.bin: records of a u16 kind and a u16 count. Kind 1: `count` u32: the pc, the lr, then the stack's
// words that point into the program (some are stale; the reader keeps those that follow a call). Kind 2:
// `count` bytes of label. Kind 3: u32s, the run-time address of start_profiler, then the first raw context.
#include "core/platform.h"

#include "core/log.h"

#include <psp2/io/fcntl.h>
#include <psp2/kernel/clib.h>
#include <psp2/kernel/threadmgr.h>

#include <atomic>
#include <cstdint>
#include <cstring>

extern "C" {
int sceKernelSuspendThreadForVM(SceUID thread);
int sceKernelResumeThreadForVM(SceUID thread);
int sceKernelGetThreadContextForVM(SceUID thread, void* cpu, void* vfp);
}

namespace tl::core {
namespace {

constexpr unsigned kIntervalUs = 9700;  // an hour fits in kMostBytes
constexpr int kStackWords = 384;
constexpr int kMaxWords = 30;
constexpr size_t kBuffer = 256 * 1024;
constexpr size_t kMostBytes = 48u << 20;
constexpr std::uintptr_t kReach = 0x1400000;  // the program's text lies this near any of its functions

SceUID g_game = -1, g_sampler = -1, g_file = -1;
std::atomic<bool> g_running{false};
std::uintptr_t g_here = 0, g_stack_low = 0, g_stack_high = 0;
alignas(8) std::uint8_t g_buffer[kBuffer];
size_t g_used = 0, g_written = 0;
unsigned g_samples = 0, g_failures = 0;
char g_label[64];
std::atomic<unsigned> g_label_seq{0};

void flush() {
    if (g_used > 0 && g_written < kMostBytes) sceIoWrite(g_file, g_buffer, g_used);
    g_written += g_used;
    g_used = 0;
}

void record(std::uint16_t kind, std::uint16_t count, const void* data, size_t bytes) {
    if (g_used + 4 + bytes > kBuffer) flush();
    std::memcpy(g_buffer + g_used, &kind, 2);
    std::memcpy(g_buffer + g_used + 2, &count, 2);
    std::memcpy(g_buffer + g_used + 4, data, bytes);
    g_used += 4 + bytes;
}

bool in_text(std::uint32_t address) { return address > g_here - kReach && address < g_here + kReach; }

#if defined(TL_VITA_INSTRUMENT)
// The system lets no thread look at another's registers, so in a profiling build (port/build_profile.sh)
// every function of ours notes itself on the way in and out, and the sampler reads the notes.
}  // namespace
}  // namespace tl::core
extern "C" {
void* volatile tl_prof_stack[512];
volatile unsigned tl_prof_depth = 0;
std::uintptr_t tl_prof_low = 1, tl_prof_size = 0;  // the game's thread's stack: only it takes notes
__attribute__((no_instrument_function)) void __cyg_profile_func_enter(void* function, void*) {
    const std::uintptr_t sp = reinterpret_cast<std::uintptr_t>(__builtin_frame_address(0));
    if (sp - tl_prof_low >= tl_prof_size) return;
    const unsigned d = tl_prof_depth;
    tl_prof_stack[d & 511] = function;
    tl_prof_depth = d + 1;
}
__attribute__((no_instrument_function)) void __cyg_profile_func_exit(void*, void*) {
    const std::uintptr_t sp = reinterpret_cast<std::uintptr_t>(__builtin_frame_address(0));
    if (sp - tl_prof_low >= tl_prof_size) return;
    tl_prof_depth = tl_prof_depth - 1;
}
}
namespace tl::core {
namespace {
int sampler(SceSize, void*) {
    static std::uint32_t words[kMaxWords];
    unsigned label_done = 0;
    const std::uint32_t head = static_cast<std::uint32_t>(g_here);
    record(3, 1, &head, 4);
    while (g_running.load(std::memory_order_acquire)) {
        sceKernelDelayThread(kIntervalUs);
        const unsigned seq = g_label_seq.load(std::memory_order_acquire);
        if (seq != label_done) {
            label_done = seq;
            const size_t length = strnlen(g_label, sizeof g_label);
            record(2, static_cast<std::uint16_t>(length), g_label, length);
        }
        const unsigned depth = tl_prof_depth;
        int n = 0;
        for (unsigned d = depth; d > 0 && d <= 512 && n < kMaxWords; --d)
            words[n++] = static_cast<std::uint32_t>(reinterpret_cast<std::uintptr_t>(tl_prof_stack[d - 1]));
        if (n == 0) continue;
        ++g_samples;
        record(4, static_cast<std::uint16_t>(n), words, static_cast<size_t>(n) * 4);
    }
    flush();
    return sceKernelExitDeleteThread(0);
}
#else
int sampler(SceSize, void*) {
    alignas(16) static std::uint32_t cpu[128], vfp[128];
    static std::uint32_t words[kMaxWords];
    unsigned label_done = 0;
    bool described = false;
    while (g_running.load(std::memory_order_acquire)) {
        sceKernelDelayThread(kIntervalUs);
        const unsigned seq = g_label_seq.load(std::memory_order_acquire);
        if (seq != label_done) {
            label_done = seq;
            const size_t length = strnlen(g_label, sizeof g_label);
            record(2, static_cast<std::uint16_t>(length), g_label, length);
        }
        if (sceKernelSuspendThreadForVM(g_game) < 0) {
            ++g_failures;
            continue;
        }
        const int got = sceKernelGetThreadContextForVM(g_game, cpu, vfp);
        int n = 0;
        if (got >= 0) {
            const std::uint32_t sp = cpu[13];
            words[n++] = cpu[15];
            words[n++] = cpu[14];
            if (sp >= g_stack_low && sp < g_stack_high && (sp & 3) == 0) {
                const auto* at = reinterpret_cast<const std::uint32_t*>(sp);
                const auto* end = reinterpret_cast<const std::uint32_t*>(g_stack_high);
                for (int i = 0; i < kStackWords && at + i < end && n < kMaxWords; ++i)
                    if ((at[i] & 1) != 0 ? in_text(at[i]) : (at[i] & 3) == 0 && in_text(at[i])) words[n++] = at[i];
            }
        }
        sceKernelResumeThreadForVM(g_game);
        if (got < 0) {
            ++g_failures;
            if (g_failures == 1) TL_LOG_WARN("profiler: no context (0x%x)", static_cast<unsigned>(got));
            continue;
        }
        if (!described) {
            described = true;
            std::uint32_t head[41];
            head[0] = static_cast<std::uint32_t>(g_here);
            std::memcpy(head + 1, cpu, 40 * 4);
            record(3, 41, head, sizeof head);
        }
        ++g_samples;
        record(1, static_cast<std::uint16_t>(n), words, static_cast<size_t>(n) * 4);
    }
    flush();
    return sceKernelExitDeleteThread(0);
}
#endif

}  // namespace

void start_profiler() {
    const SceUID asked = sceIoOpen("ux0:data/torchlight/profile", SCE_O_RDONLY, 0);
    if (asked < 0 || g_running) return;
    sceIoClose(asked);
    g_file = sceIoOpen("ux0:data/torchlight/profile.bin", SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0777);
    if (g_file < 0) return;
    g_game = sceKernelGetThreadId();
    g_here = reinterpret_cast<std::uintptr_t>(&start_profiler) & ~std::uintptr_t{1};
    SceKernelThreadInfo info{};
    info.size = sizeof info;
    if (sceKernelGetThreadInfo(g_game, &info) >= 0) {
        g_stack_low = reinterpret_cast<std::uintptr_t>(info.stack);
        g_stack_high = g_stack_low + info.stackSize;
    }
#if defined(TL_VITA_INSTRUMENT)
    tl_prof_low = g_stack_low;
    tl_prof_size = g_stack_high - g_stack_low;
#endif
    g_running = true;
    g_sampler = sceKernelCreateThread("profiler", &sampler, 0x40, 0x4000, 0, SCE_KERNEL_CPU_MASK_USER_2, nullptr);
    if (g_sampler >= 0) sceKernelStartThread(g_sampler, 0, nullptr);
    TL_LOG_INFO("profiler: sampling to profile.bin (thread 0x%x, stack %u KB)", static_cast<unsigned>(g_sampler),
                static_cast<unsigned>(info.stackSize / 1024));
}

void stop_profiler() { g_running = false; }

void profiler_mark(const char* label) {
    if (!g_running) return;
    sceClibStrncpy(g_label, label, sizeof g_label - 1);
    g_label_seq.fetch_add(1, std::memory_order_release);
    TL_LOG_INFO("  profiler: %u sample(s), %u failed", g_samples, g_failures);
}

}  // namespace tl::core
