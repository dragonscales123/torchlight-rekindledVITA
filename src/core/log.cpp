#include "core/log.h"

#include <algorithm>
#include <cstdarg>
#include <cstdio>
#include <string>
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
#include <cstdlib>
#include <cstring>
#endif

namespace tl::core {
namespace {

const char* level_tag(LogLevel level) {
    switch (level) {
        case LogLevel::Debug: return "DEBUG";
        case LogLevel::Info: return "INFO ";
        case LogLevel::Warning: return "WARN ";
        case LogLevel::Error: return "ERROR";
        case LogLevel::Off: return "OFF  ";
    }
    return "?????";
}

/// Trim to the basename so log lines stay readable; __FILE__ is an absolute
/// path in this build.
const char* short_file(const char* path) {
    const char* out = path;
    for (const char* p = path; *p; ++p) {
        if (*p == '/' || *p == '\\') out = p + 1;
    }
    return out;
}

bool g_open = false;

#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
// Torchlight (RG353V, wpd r6): TL_LOG_QUIET=1 (read once) drops Debug and Info lines before
// they are formatted, so a measurement with the log on pays what a player's build pays (logs
// off: nothing formatted). Kept: a line whose text starts with two spaces (the periodic
// reports: '  sections', '  per character', '  wpX r6: ...'), or that holds 'check' or 'r6';
// every warning and error.
bool quiet_drops(LogLevel level, const char* text) {
    static const bool quiet = [] {
        const char* v = std::getenv("TL_LOG_QUIET");
        return v != nullptr && *v != '\0' && std::strcmp(v, "0") != 0;
    }();
    if (!quiet || text == nullptr) return false;
    if (level != LogLevel::Debug && level != LogLevel::Info) return false;
    if (text[0] == ' ' && text[1] == ' ') return false;
    return std::strstr(text, "check") == nullptr && std::strstr(text, "r6") == nullptr;
}
#endif
LogLevel g_min_level = LogLevel::Debug;

}  // namespace

void log_set_min_level(LogLevel level) { g_min_level = level; }

void log_init(const std::string& path_hint) {
    detail::sink_open(path_hint);
    g_open = true;
}

void log_shutdown() {
    if (!g_open) return;
    detail::sink_close();
    g_open = false;
}

void log_write(LogLevel level, const char* file, int line, const std::string& message) {
    if (level < g_min_level) return;
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    if (quiet_drops(level, message.c_str())) return;
#endif
    char prefix[256];
    std::snprintf(prefix, sizeof(prefix), "[%s] %s:%d: ", level_tag(level), short_file(file), line);
    detail::sink_write(level, std::string(prefix) + message);
}

void log_writef(LogLevel level, const char* file, int line, const char* fmt, ...) {
    if (level < g_min_level) return;  // before the formatting, not after it
#if (defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))
    // wpd r6 TL_LOG_QUIET, before the formatting too; a line logged as ("%s", text) is judged by its text
    // (the section and PROF reports are logged that way and must stay).
    if (fmt != nullptr && std::strcmp(fmt, "%s") == 0) {
        va_list peek;
        va_start(peek, fmt);
        const char* text = va_arg(peek, const char*);
        va_end(peek);
        if (quiet_drops(level, text)) return;
    } else if (quiet_drops(level, fmt)) {
        return;
    }
#endif
    // The prefix and the message formatted once into the stack, which holds nearly every line;
    // a longer one is formatted again into a string of its length.
    char stack[512];
    const int prefix = std::snprintf(stack, sizeof(stack), "[%s] %s:%d: ", level_tag(level),
                                     short_file(file), line);
    const size_t at = prefix > 0 ? std::min(static_cast<size_t>(prefix), sizeof(stack) - 1) : 0;
    va_list ap;
    va_start(ap, fmt);
    va_list again;
    va_copy(again, ap);
    const int needed = std::vsnprintf(stack + at, sizeof(stack) - at, fmt, ap);
    va_end(ap);
    std::string out;
    if (needed <= 0) {
        out.assign(stack, at);
    } else if (at + static_cast<size_t>(needed) < sizeof(stack)) {
        out.assign(stack, at + static_cast<size_t>(needed));
    } else {
        out.assign(stack, at);
        out.resize(at + static_cast<size_t>(needed) + 1);
        std::vsnprintf(&out[at], static_cast<size_t>(needed) + 1, fmt, again);
        out.resize(at + static_cast<size_t>(needed));
    }
    va_end(again);
    detail::sink_write(level, out);
}

}  // namespace tl::core
