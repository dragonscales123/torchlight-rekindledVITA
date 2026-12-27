// PS Vita log sink: ux0:data/torchlight/torchlight.log, each line with the seconds since the
// start, flushed four times a second and at once for a warning; and the debug console.
#include "core/log.h"

#include <psp2/io/stat.h>
#include <psp2/kernel/clib.h>
#include <psp2/kernel/processmgr.h>

#include <cstdint>
#include <cstdio>
#include <mutex>
#include <string>

namespace tl::core::detail {

namespace {
std::mutex g_mutex;
std::FILE* g_file = nullptr;
std::uint64_t g_flushed = 0;
}  // namespace

void sink_open(const std::string& path_hint) {
    const std::lock_guard<std::mutex> lock(g_mutex);
    if (g_file != nullptr) return;
    sceIoMkdir("ux0:data/torchlight", 0777);
    g_file = std::fopen(path_hint.c_str(), "wb");
    if (g_file != nullptr) std::setvbuf(g_file, nullptr, _IOFBF, 32 * 1024);
}

void sink_write(LogLevel level, const std::string& line) {
    const std::lock_guard<std::mutex> lock(g_mutex);
    sceClibPrintf("[torchlight] %s\n", line.c_str());
    if (g_file == nullptr) return;
    const std::uint64_t now = sceKernelGetProcessTimeWide();
    std::fprintf(g_file, "%8.3f %s\n", static_cast<double>(now) / 1e6, line.c_str());
    if (level >= LogLevel::Warning || now - g_flushed > 250000) {
        std::fflush(g_file);
        g_flushed = now;
    }
}

void sink_close() {
    const std::lock_guard<std::mutex> lock(g_mutex);
    if (g_file != nullptr) std::fclose(g_file);
    g_file = nullptr;
}

}  // namespace tl::core::detail
