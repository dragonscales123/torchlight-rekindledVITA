// PS Vita log sink: ux0:data/torchlight/torchlight.log, each line with the seconds since the
// start. Writing to the memory card is a thread's work, ten times a second, so that no frame
// waits for it; a crash can lose the last tenth of a second.
#include "core/log.h"

#include <psp2/io/fcntl.h>
#include <psp2/io/stat.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>

#include <cstdint>
#include <cstdio>
#include <mutex>
#include <string>
#include <thread>

namespace tl::core::detail {

namespace {
std::mutex g_mutex;     // g_pending
std::mutex g_file_mutex;  // g_file; taken before the other
std::string g_pending;
SceUID g_file = -1;

void write_pending() {
    const std::lock_guard<std::mutex> file(g_file_mutex);
    std::string lines;
    {
        const std::lock_guard<std::mutex> lock(g_mutex);
        lines.swap(g_pending);
    }
    if (g_file >= 0 && !lines.empty()) sceIoWrite(g_file, lines.data(), lines.size());
}

void writer() {
    sceKernelChangeThreadCpuAffinityMask(sceKernelGetThreadId(), SCE_KERNEL_CPU_MASK_USER_2);
    for (;;) {
        sceKernelDelayThread(100000);
        write_pending();
    }
}
}  // namespace

void sink_open(const std::string& path_hint) {
    {
        const std::lock_guard<std::mutex> file(g_file_mutex);
        if (g_file >= 0) return;
        sceIoMkdir("ux0:data/torchlight", 0777);
        g_file = sceIoOpen(path_hint.c_str(), SCE_O_WRONLY | SCE_O_CREAT | SCE_O_TRUNC, 0777);
        if (g_file < 0) return;
    }
    static bool started = false;
    if (!started) std::thread(writer).detach();
    started = true;
}

void sink_write(LogLevel level, const std::string& line) {
    (void)level;
    char time[24];
    const int n = std::snprintf(time, sizeof(time), "%8.3f ", static_cast<double>(sceKernelGetProcessTimeWide()) / 1e6);
    const std::lock_guard<std::mutex> lock(g_mutex);
    g_pending.append(time, static_cast<size_t>(n)).append(line).push_back('\n');
}

void sink_close() {
    write_pending();
    const std::lock_guard<std::mutex> file(g_file_mutex);
    if (g_file >= 0) sceIoClose(g_file);
    g_file = -1;
}

}  // namespace tl::core::detail
