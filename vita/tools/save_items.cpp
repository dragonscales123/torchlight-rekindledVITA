// savetool list <svt> | same <svt> | add <into.svt> <out.svt> <from.svt> <name> [<from.svt> <name>]...
#include "formats/save_file.h"
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iterator>
#include <set>
#include <string>
#include <vector>
using namespace tl::formats;
static std::vector<uint8_t> rd(const char* p) { std::ifstream f(p, std::ios::binary); return {std::istreambuf_iterator<char>(f), {}}; }
static CharacterFile load(const char* p) { auto b = rd(p); CharacterFile f; if (!read_character_file(b.data(), b.size(), f)) { printf("cannot read %s\n", p); exit(1); } return f; }
int main(int n, char** a) {
    CharacterFile f = load(a[2]);
    const auto orig = rd(a[2]); const auto plain = write_character_file(f);
    if (!strcmp(a[1], "list")) {
        printf("%s level %d gold %d\n", f.player.name.c_str(), (int)f.player.level, (int)f.player.i164[4]);
        for (auto& i : f.player.inventory) printf("  slot %4d x%d %s (%u gems, b5c %d b74 %d b75 %d)\n", (int)i.slot, (int)i.value, i.name.c_str(), (unsigned)i.sockets.size(), i.b5c, i.b74, i.b75);
    } else if (!strcmp(a[1], "same")) {
        auto o = write_character_file(f), b = rd(a[2]); size_t d = 0; for (size_t i = 0; i < std::min(o.size(), b.size()); ++i) d += o[i] != b[i];
        printf("%zu bytes, written again %zu, %zu differ\n", b.size(), o.size(), d);
    } else {
        for (int k = 4; k + 1 < n; k += 2) {
            CharacterFile g = load(a[k]); bool done = false;
            for (auto& i : g.player.inventory) if (i.name == a[k + 1]) {
                std::set<int> used; for (auto& h : f.player.inventory) used.insert((int)h.slot);
                int s = SLOT0; while (used.count(s)) ++s;
                if (s >= SLOT1) { puts("bag full"); return 1; }
                i.slot = s; i.b75 = 1; f.player.inventory.push_back(i); printf("%s -> slot %d\n", i.name.c_str(), s); done = true; break;
            }
            if (!done) { printf("no %s in %s\n", a[k + 1], a[k]); return 1; }
        }
        auto o = write_character_file(f);
        // The new records lie together: what is after them is the old file's, moved. The bytes a rewrite would change go back.
        const size_t more = o.size() - plain.size(); size_t p = 0; while (p < plain.size() && plain[p] == o[p]) ++p;
        size_t tail = 0; while (tail < 4 || plain[plain.size() - 1 - tail] == o[o.size() - 1 - tail]) if (++tail >= plain.size()) break;
        size_t back = 0, odd = 0;
        for (size_t i = 0; i < plain.size(); ++i) if (orig[i] != plain[i]) {
            size_t at = i >= plain.size() - tail ? i + more : i; (void)p;
            if (o[at] != plain[i]) { ++odd; continue; }
            o[at] = orig[i]; ++back;
        }
        printf("%zu bytes more, %zu bytes kept as they were, %zu not placed\n", more, back, odd);
        std::ofstream(a[3], std::ios::binary).write((const char*)o.data(), o.size());
    }
}
