// The gameplay half of render/renderer_diagnostics.cpp (core/world.h).
#include "core/platform.h"
#include "core/world.h"

#include <algorithm>
#include <cmath>
#include <cstring>
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include "../../external/ogre/OgreMain/include/OgreTlHitch.h"
#include "core/section_profile.h"
#include <cstdio>
#include <utility>
// TL wqb: the stutter lines go to stderr whatever logs= says (the launcher keeps it as log.txt);
// a frame under 50 ms writes nothing.
#if defined(TL_PLATFORM_VITA)
#define TL_STUTTER(fmt, ...) TL_LOG_INFO("stutter:" fmt, __VA_ARGS__)
#else
#define TL_STUTTER(fmt, ...) std::fprintf(stderr, "stutter:" fmt "\n", __VA_ARGS__)
#endif
#endif

namespace tl::core {

// PORT: diagnostics, a stutter the five-second averages would hide: a frame
// over 50 ms, split as run() times it.
void World::log_long_frame(unsigned long long drive_us, unsigned long long advance_us,
                           unsigned long long render_us, unsigned long long total_us) {
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    // TL wqb: what this frame made for the first time (deltas of OGRE's running totals).
    static ogre_tl_hitch_t prev{};
    ogre_tl_hitch_t now{};
    if (&ogre_tl_hitch != nullptr) {
        now = ogre_tl_hitch;
        ogre_tl_hitch.worst_load_ns = 0;
        ogre_tl_hitch.worst_rtss_ns = 0;
        ogre_tl_hitch.worst_load[0] = 0;
        ogre_tl_hitch.worst_rtss[0] = 0;
    }
    const ogre_tl_hitch_t before = prev;
    prev = now;
    static SectionTotals sections_prev{};
    const SectionTotals sections_now = section_totals();
    const SectionTotals sections_before = sections_prev;
    sections_prev = sections_now;
#endif
#if defined(TL_PLATFORM_VITA)
    if (total_us <= 250000) return;
#else
    if (total_us <= 50000) return;
#endif
    TL_LOG_INFO("long frame: %.1f ms (drive %.1f, advance %.1f, render %.1f)",
                static_cast<double>(total_us) * 0.001, static_cast<double>(drive_us) * 0.001,
                static_cast<double>(advance_us) * 0.001, static_cast<double>(render_us) * 0.001);
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    TL_STUTTER(" %.1f ms on %s %d (drive %.1f, advance %.1f, render %.1f)",
               static_cast<double>(total_us) * 0.001,
               level_dungeon.empty() ? "town" : level_dungeon.c_str(), level_depth,
               static_cast<double>(drive_us) * 0.001, static_cast<double>(advance_us) * 0.001,
               static_cast<double>(render_us) * 0.001);
    auto ms = [](unsigned long long a, unsigned long long b) { return static_cast<double>(a - b) * 1e-6; };
    TL_STUTTER("  made: rtss %u %.1f ms (worst %.1f %s); compiles %u %.1f ms; links %u %.1f ms; "
                "programs %u (%u cached) %.1f ms",
                now.rtss - before.rtss, ms(now.rtss_ns, before.rtss_ns), now.worst_rtss_ns * 1e-6,
                now.worst_rtss, now.compiles - before.compiles, ms(now.compile_ns, before.compile_ns),
                now.links - before.links, ms(now.link_ns, before.link_ns), now.progs - before.progs,
                now.binaries - before.binaries, ms(now.prog_ns, before.prog_ns));
    TL_STUTTER("  loads: tex %u %.1f, mesh %u %.1f, mat %u %.1f, skel %u %.1f, prog %u %.1f, other %u "
                "%.1f ms; worst %.1f ms %s",
                now.load_n[0] - before.load_n[0], ms(now.load_ns[0], before.load_ns[0]),
                now.load_n[1] - before.load_n[1], ms(now.load_ns[1], before.load_ns[1]),
                now.load_n[2] - before.load_n[2], ms(now.load_ns[2], before.load_ns[2]),
                now.load_n[3] - before.load_n[3], ms(now.load_ns[3], before.load_ns[3]),
                now.load_n[4] - before.load_n[4], ms(now.load_ns[4], before.load_ns[4]),
                now.load_n[5] - before.load_n[5], ms(now.load_ns[5], before.load_ns[5]),
                now.worst_load_ns * 1e-6, now.worst_load);
#endif
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    {
        // The update's sections in this frame, largest first (top 5 over 2 ms).
        constexpr int kSections = static_cast<int>(Section::Count);
        std::pair<double, int> parts[kSections];
        for (int i = 0; i < kSections; ++i) {
            const uint64_t a = sections_now.ns[i], b = sections_before.ns[i];
            parts[i] = {a >= b ? static_cast<double>(a - b) * 1e-6 : static_cast<double>(a) * 1e-6, i};
        }
        std::sort(parts, parts + kSections, [](const auto& x, const auto& y) { return x.first > y.first; });
        char line[256];
        int used = std::snprintf(line, sizeof line, "  sections:");
        for (int i = 0; i < 5 && parts[i].first >= 2.0 && used < static_cast<int>(sizeof line); ++i)
            used += std::snprintf(line + used, sizeof line - static_cast<size_t>(used), " %s %.1f;",
                                  section_name(static_cast<Section>(parts[i].second)), parts[i].first);
        TL_STUTTER("%s", line);
    }
#endif
}

}  // namespace tl::core
