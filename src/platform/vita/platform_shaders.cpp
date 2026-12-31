// The shaders of every floor, monster and effect, compiled ahead. The console's compiler takes 0.4 to 0.9 s for one,
// which held the picture still at the first draw that needed it. app0:shaders.bin (port/tools/shader_list.py) has the
// sources, in pairs as OGRE links them; a thread below everything else on core 2 puts the ones not yet compiled into
// vitaGL's cache on the memory card. Once they are all there it only looks, for a few hundredths of a second.
#include "core/build_label.h"
#include "core/log.h"
#include "core/platform.h"

#include <psp2/io/fcntl.h>
#include <psp2/io/stat.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>

#include <pthread.h>

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <utility>
#include <vector>

extern "C" {  // this port's vitaGL (patch_vitagl.py)
void tlPrecompileInit(void);
int tlPrecompileHave(const char* vert, const char* frag);
int tlPrecompilePair(const char* vert, const char* frag);
}

namespace tl::core {
namespace {

// If the compiler takes the game down, or it is closed at it, three times without getting on, it is left alone.
constexpr const char* kTries = "ux0:data/torchlight/shaders_tries.txt";

int read_tries() {
    std::FILE* f = std::fopen(kTries, "r");
    if (f == nullptr) return 0;
    char build[64] = "";
    int n = 0;
    if (std::fscanf(f, "%d %63[^\n]", &n, build) != 2 || std::strcmp(build, TL_BUILD_LABEL) != 0) n = 0;
    std::fclose(f);
    return n;
}

void write_tries(int n) {
    if (n == 0) {
        sceIoRemove(kTries);
        return;
    }
    if (std::FILE* f = std::fopen(kTries, "w")) {
        std::fprintf(f, "%d %s\n", n, TL_BUILD_LABEL);
        std::fclose(f);
    }
}

void* prepare(void*) {
    sceKernelChangeThreadCpuAffinityMask(sceKernelGetThreadId(), SCE_KERNEL_CPU_MASK_USER_2);
    sceKernelChangeThreadPriority(sceKernelGetThreadId(), 191);
    std::vector<char> all;
    if (std::FILE* f = std::fopen("app0:/shaders.bin", "rb")) {
        std::fseek(f, 0, SEEK_END);
        const long size = std::ftell(f);
        std::fseek(f, 0, SEEK_SET);
        if (size > 0) {
            all.resize(static_cast<std::size_t>(size));
            if (std::fread(all.data(), 1, all.size(), f) != all.size()) all.clear();
        }
        std::fclose(f);
    }
    // "TLS1", the number of sources and of pairs; the sources' places; the pairs; the sources, each ended by a 0.
    std::uint32_t head[3] = {};
    if (all.size() > sizeof(head)) std::memcpy(head, all.data(), sizeof(head));
    const std::size_t table = sizeof(head) + (std::size_t{head[1]} + 2 * std::size_t{head[2]}) * 4;
    if (head[0] != 0x31534c54u || head[1] > 65535 || head[2] > 65535 || table >= all.size() || all.back() != 0) {
        TL_LOG_WARN("shaders ahead: no list in the app");
        return nullptr;
    }
    std::vector<std::uint32_t> numbers((table - sizeof(head)) / 4);
    std::memcpy(numbers.data(), all.data() + sizeof(head), numbers.size() * 4);
    std::vector<std::pair<const char*, const char*>> todo;
    for (std::uint32_t i = 0; i < head[2]; ++i) {
        const std::uint32_t v = numbers[head[1] + 2 * i], f = numbers[head[1] + 2 * i + 1];
        if (v >= head[1] || f >= head[1] || numbers[v] >= all.size() || numbers[f] >= all.size()) continue;
        const char* vert = all.data() + numbers[v];
        const char* frag = all.data() + numbers[f];
        if (!tlPrecompileHave(vert, frag)) todo.emplace_back(vert, frag);
    }
    int tries = read_tries();
    TL_LOG_INFO("shaders ahead: %u pairs known, %u to compile, %d tries without an end", static_cast<unsigned>(head[2]),
                static_cast<unsigned>(todo.size()), tries);
    if (tries >= 3) return nullptr;
    unsigned done = 0, failed = 0;
    const SceUInt64 start = sceKernelGetProcessTimeWide();
    for (const auto& pair : todo) {
        // The game's thread raises this one when it has to wait for it.
        sceKernelChangeThreadPriority(sceKernelGetThreadId(), 191);
        write_tries(tries + 1);
        const SceUInt64 t0 = sceKernelGetProcessTimeWide();
        const int got = tlPrecompilePair(pair.first, pair.second);
        const unsigned ms = static_cast<unsigned>((sceKernelGetProcessTimeWide() - t0) / 1000);
        if (got < 0) ++failed; else ++done;
        if (done >= 3) tries = 0;
        write_tries(tries);
        TL_LOG_INFO("shaders ahead: %u of %u, %u ms%s", done + failed, static_cast<unsigned>(todo.size()), ms,
                    got < 0 ? ", did not compile" : "");
        sceKernelDelayThread(50 * 1000);
    }
    if (!todo.empty()) {
        TL_LOG_INFO("shaders ahead: all done in %u s, %u did not compile",
                    static_cast<unsigned>((sceKernelGetProcessTimeWide() - start) / 1000000), failed);
    }
    return nullptr;
}

}  // namespace

// On the thread that draws, once the main menu is up.
void start_shaders_ahead() {
    tlPrecompileInit();
    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setstacksize(&attr, 1024 * 1024);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
    pthread_t thread;
    if (pthread_create(&thread, &attr, prepare, nullptr) != 0) TL_LOG_WARN("shaders ahead: no thread");
    pthread_attr_destroy(&attr);
}

}  // namespace tl::core
