// PS Vita audio output: one 48 kHz stereo port, double buffered. sceAudioOutOutput blocks until
// the block before has been taken, which paces the mixer thread.
#include "core/audio.h"

#include "core/log.h"

#include <psp2/audioout.h>
#include <psp2/kernel/threadmgr.h>

#include <atomic>
#include <cstring>

namespace tl::core::audio_device {

namespace {
constexpr size_t kBlockFrames = 1024;  // the port wants a multiple of 64
constexpr int kRate = 48000;
std::atomic<int> g_port{-1};
alignas(64) int16_t g_blocks[2][kBlockFrames * 2];
unsigned g_next = 0;
}  // namespace

int open() {
    if (g_port >= 0) return kRate;
    const int port = sceAudioOutOpenPort(SCE_AUDIO_OUT_PORT_TYPE_BGM, static_cast<int>(kBlockFrames),
                                         kRate, SCE_AUDIO_OUT_MODE_STEREO);
    if (port < 0) {
        TL_LOG_WARN("sceAudioOutOpenPort failed (0x%x)", static_cast<unsigned>(port));
        return 0;
    }
    g_port = port;
    return kRate;
}

// The port stays: the mixer thread can still be inside sceAudioOutOutput() when New Game restarts
// everything, the release then fails, and no second BGM port opens. open() gives this one back.
void close() {}

size_t block_frames() { return kBlockFrames; }

void prepare_mixer_thread() {
    const int self = sceKernelGetThreadId();
    sceKernelChangeThreadCpuAffinityMask(self, SCE_KERNEL_CPU_MASK_USER_2);
    sceKernelChangeThreadPriority(self, 0x40);  // above the default: a late block is heard
}

bool write(const int16_t* interleaved, size_t frames) {
    const int port = g_port;
    if (port < 0) return false;
    if (frames > kBlockFrames) frames = kBlockFrames;
    int16_t* block = g_blocks[g_next];
    g_next ^= 1u;
    std::memcpy(block, interleaved, frames * 2 * sizeof(int16_t));
    std::memset(block + frames * 2, 0, (kBlockFrames - frames) * 2 * sizeof(int16_t));
    return sceAudioOutOutput(port, block) >= 0;
}

}  // namespace tl::core::audio_device
