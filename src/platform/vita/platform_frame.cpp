// PS Vita frame lifecycle, memory, clocks and worker placement.
#include "core/platform.h"

#include "core/log.h"

#include <psp2/kernel/clib.h>
#include <psp2/kernel/processmgr.h>
#include <psp2/kernel/threadmgr.h>
#include <psp2/message_dialog.h>
#include <psp2/power.h>

#include <malloc.h>

#include <thread>

// Read by the SDK's startup code. The heap holds everything OGRE and the game allocate on the
// CPU; vitaGL takes GPU memory from what is left, so this is the main tuning knob for memory.
extern "C" {
unsigned int _newlib_heap_size_user = 224 * 1024 * 1024;
unsigned int sceUserMainThreadStackSize = 2 * 1024 * 1024;
unsigned int _pthread_stack_default_user = 512 * 1024;
}

namespace tl::core {

const std::string& platform_data_root() {
    static const std::string root = "ux0:data/torchlight/";
    return root;
}

std::string platform_program_folder() { return "app0:/"; }

// OGRE's Vita window backend makes the one fullscreen window itself.
void platform_window_params(std::map<std::string, std::string>& params) { (void)params; }

// The log is the channel for now: a dialog needs the GPU up, and most fatal errors precede it.
void platform_error_message(const std::string& summary, const std::string& detail) {
    TL_LOG_ERROR("%s: %s", summary.c_str(), detail.c_str());
    sceClibPrintf("[torchlight] %s: %s\n", summary.c_str(), detail.c_str());
}

void start_shaders_ahead();  // platform_shaders.cpp

void pump_events() {
    // Some frames into the main menu: loading pumps too, but a few times only.
    static int pumps = 0;
    if (pumps < 120 && ++pumps == 120) start_shaders_ahead();
    sceKernelPowerTick(SCE_KERNEL_POWER_TICK_DEFAULT);
    note_events_pumped();
}

// The system suspends or kills the application itself; there is no exit request to poll.
bool should_keep_running() { return true; }

void platform_set_frame_rate(float fps) { (void)fps; }

void platform_sleep_until(std::chrono::steady_clock::time_point deadline) {
    std::this_thread::sleep_until(deadline);
}

bool memory_usage(unsigned long long& used, unsigned long long& total) {
    const struct mallinfo info = mallinfo();
    used = static_cast<unsigned long long>(info.uordblks);
    total = _newlib_heap_size_user;
    return true;
}

// Loading and play both want the highest clocks the console allows, so they are set once.
void set_loading_boost(bool on) {
    static bool set = false;
    if (set || !on) return;
    set = true;
    scePowerSetArmClockFrequency(444);
    scePowerSetBusClockFrequency(222);
    scePowerSetGpuClockFrequency(222);
    scePowerSetGpuXbarClockFrequency(166);
}

bool core_busy(float busy[kCoreCount]) {
    (void)busy;
    return false;
}

bool clock_rates(unsigned& cpu_mhz, unsigned& gpu_mhz, unsigned& memory_mhz) {
    cpu_mhz = static_cast<unsigned>(scePowerGetArmClockFrequency());
    gpu_mhz = static_cast<unsigned>(scePowerGetGpuClockFrequency());
    memory_mhz = static_cast<unsigned>(scePowerGetBusClockFrequency());
    return true;
}

// The game has core 0. Core 2 is shared with the mixer; other workers take core 1.
void prepare_worker_thread(unsigned index) {
    const int mask = index == 0 ? SCE_KERNEL_CPU_MASK_USER_1 : SCE_KERNEL_CPU_MASK_USER_2;
    const int rc = sceKernelChangeThreadCpuAffinityMask(sceKernelGetThreadId(), mask);
    TL_LOG_INFO("jobs: worker %u, affinity 0x%x (0x%x)", index, static_cast<unsigned>(mask),
                static_cast<unsigned>(rc));
}

void start_gpu_waits() {}
bool gpu_wait_times(GpuWaitTimes& game, GpuWaitTimes& others) {
    (void)game;
    (void)others;
    return false;
}
const char* gpu_wait_name(int kind) {
    (void)kind;
    return "";
}

}  // namespace tl::core

// The RG353V speed work's hooks into its own platform layer: the swap is not held back here.
extern "C" void tl_arkos_flush_present() {}
extern "C" void tl_arkos_defer_present(int) {}
// Weak where they are asked for, and an undefined weak symbol has no address the Vita's loader keeps at 0.
extern "C" float tl_arkos_paced_delta(float measured) { return measured; }
extern "C" void tl_arkos_hold_level_start() {}
