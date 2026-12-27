// What newlib declares and the Vita's libc does not have.
#include <fnmatch.h>

#include <sys/stat.h>

#include <cctype>
#include <string>

// `*` and `?`, which is all OGRE's file search asks for. Vita paths are not case sensitive.
extern "C" int fnmatch(const char* pattern, const char* text, int flags) {
    (void)flags;
    const char* star = nullptr;
    const char* resume = nullptr;
    while (*text != '\0') {
        if (*pattern == '*') {
            star = ++pattern;
            resume = text;
        } else if (*pattern == '?' ||
                   std::tolower(static_cast<unsigned char>(*pattern)) ==
                       std::tolower(static_cast<unsigned char>(*text))) {
            ++pattern;
            ++text;
        } else if (star != nullptr) {
            pattern = star;
            text = ++resume;
        } else {
            return FNM_NOMATCH;
        }
    }
    while (*pattern == '*') ++pattern;
    return *pattern == '\0' ? 0 : FNM_NOMATCH;
}

// Every stat() in the program (-Wl,--wrap=stat). The engine names folders with a slash at the end
// ("ux0:data/torchlight/"), which the Vita's file system may not take. "app0:/" keeps its own.
extern "C" int __real_stat(const char* path, struct stat* out);
extern "C" int __wrap_stat(const char* path, struct stat* out) {
    std::string plain = path != nullptr ? path : "";
    while (plain.size() > 1 && plain.back() == '/' && plain[plain.size() - 2] != ':') plain.pop_back();
    return __real_stat(plain.c_str(), out);
}
