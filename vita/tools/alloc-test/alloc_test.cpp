// g++ -O2 -g alloc_test.cpp ../../../src/platform/vita/platform_alloc.cpp -lpthread: blocks taken on one thread, freed on others
#include <malloc.h>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <deque>
#include <mutex>
#include <random>
#include <thread>
#include <vector>
bool tl_shelve_small_blocks();
struct B { unsigned char* p; size_t n; unsigned char v; };
std::mutex m; std::deque<B> across; std::atomic<bool> stop{false}; std::atomic<long> bad{0};
void check(const B& b) { for (size_t i = 0; i < b.n; ++i) if (b.p[i] != b.v) { ++bad; break; } }
void work(unsigned seed, long rounds) {
    std::mt19937 r(seed); std::vector<B> held;
    for (long i = 0; i < rounds && !stop; ++i) {
        if (r() % 2 || held.empty()) {
            const size_t n = r() % 8 ? r() % 200 : r() % 3000; B b{new unsigned char[n], n, (unsigned char)r()};
            if ((uintptr_t)b.p % 8 || malloc_usable_size(b.p) < n) ++bad;
            memset(b.p, b.v, n);
            if (r() % 4 == 0) { std::lock_guard<std::mutex> l(m); across.push_back(b); } else held.push_back(b);
        } else {
            std::swap(held[r() % held.size()], held.back()); check(held.back()); delete[] held.back().p; held.pop_back();
        }
        if (r() % 4 == 0) { B b{nullptr, 0, 0}; { std::lock_guard<std::mutex> l(m); if (!across.empty()) { b = across.front(); across.pop_front(); } } if (b.p) { check(b); delete[] b.p; } }
    }
    for (B& b : held) { check(b); delete[] b.p; }
}
int main() {
    printf("shelves %d\n", tl_shelve_small_blocks());
    std::vector<std::thread> t; for (int i = 0; i < 3; ++i) t.emplace_back(work, i + 1, 3000000L);
    work(99, 3000000L); for (auto& x : t) x.join();
    auto a = std::chrono::steady_clock::now(); std::vector<void*> v(200);
    for (int k = 0; k < 50000; ++k) { for (int i = 0; i < 200; ++i) v[i] = operator new(8 + i % 120); for (void* p : v) operator delete(p); }
    printf("bad %ld, %.1f ns a pair\n", bad.load(), std::chrono::duration<double>(std::chrono::steady_clock::now() - a).count() * 1e9 / 1e7);
    return bad != 0;
}
