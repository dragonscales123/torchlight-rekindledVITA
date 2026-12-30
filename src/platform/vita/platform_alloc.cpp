// operator new and delete with a shelf of small blocks for the game's own thread. A frame asks for
// some 1500 of them and gives them back; newlib's malloc takes a lock and walks its lists for each.
// The blocks stay ordinary malloc blocks: any thread may free what the game's thread took.
#include <malloc.h>

#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <new>
#include <thread>

namespace {

constexpr size_t kHeader = sizeof(size_t);  // dlmalloc keeps a block's size in the word before it
#if defined(__vita__)
constexpr size_t kAlign = 8, kSmallest = 16;
#else
constexpr size_t kAlign = 16, kSmallest = 32;
#endif
constexpr size_t kLargest = 512;  // with its header
constexpr unsigned kKept = 96;    // of a size
constexpr size_t kKeptBytes = 12 * 1024;

struct Shelf {
    void* first = nullptr;
    unsigned held = 0;
};
Shelf g_shelves[kLargest / kAlign + 1];
uintptr_t g_owner = 0;  // the thread whose shelves these are; 0: nobody's

/// The running thread's storage: its own address for each thread, in a register.
inline uintptr_t this_thread() {
    uintptr_t at;
#if defined(__vita__)
    __asm__ volatile("mrc p15, 0, %0, c13, c0, 3" : "=r"(at));
#else
    __asm__ volatile("mov %%fs:0, %0" : "=r"(at));
#endif
    return at;
}

inline size_t block_size(void* block) {
    __asm__ volatile("" : "+r"(block));  // what lies before it is not the compiler's to reason about
    return static_cast<size_t*>(block)[-1] & ~static_cast<size_t>(7);
}

std::atomic<int> g_live[5];  // KB in blocks of up to 64, 512, 4 K, 64 K and more; shelved ones count
std::atomic<int> g_odd[5];   // and the bytes short of a KB
std::atomic<void*> g_put_by{nullptr};

inline void count(size_t whole, int sign) {
    const int at = whole <= 64 ? 0 : whole <= 512 ? 1 : whole <= 4096 ? 2 : whole <= 65536 ? 3 : 4;
    if (at >= 3) { g_live[at].fetch_add(sign * static_cast<int>(whole >> 10), std::memory_order_relaxed); return; }
    const int odd = g_odd[at].fetch_add(sign * static_cast<int>(whole), std::memory_order_relaxed);
    if (odd > (1 << 28) || odd < -(1 << 28)) {
        g_odd[at].fetch_sub(odd & ~1023, std::memory_order_relaxed);
        g_live[at].fetch_add((odd & ~1023) / 1024, std::memory_order_relaxed);
    }
}

// Who asked for each block past 2 KB: its last word is a place in this table.
constexpr size_t kNamed = 2048, kAsked = 2000;
struct Holder {
    std::atomic<uintptr_t> who{0};
    std::atomic<int> bytes{0};
};
Holder g_holders[512];

inline uint32_t& last_word(void* block, size_t whole) {
    return *reinterpret_cast<uint32_t*>(static_cast<char*>(block) + whole - 2 * kHeader - 8);
}

void name_block(void* block, size_t whole, void* who) {
    const uintptr_t caller = reinterpret_cast<uintptr_t>(who);
    uint32_t at = static_cast<uint32_t>(caller >> 1) * 2654435761u >> 23;
    for (int tries = 0; tries < 512; ++tries, at = (at + 1) & 511) {
        uintptr_t there = g_holders[at].who.load(std::memory_order_relaxed);
        if (there == 0 && g_holders[at].who.compare_exchange_strong(there, caller)) there = caller;
        if (there != caller) continue;
        g_holders[at].bytes.fetch_add(static_cast<int>(whole), std::memory_order_relaxed);
        last_word(block, whole) = at;
        return;
    }
    last_word(block, whole) = 512;
}

inline void let_go(void* block) {
    const size_t whole = block_size(block);
    count(whole, -1);
    if (whole < kNamed) return;
    const uint32_t at = last_word(block, whole);
    if (at < 512) g_holders[at].bytes.fetch_sub(static_cast<int>(whole), std::memory_order_relaxed);
}

void* from_malloc(size_t size, void* who) {
    if (size >= kAsked) size += 16;  // and a mapped block ends a word sooner
    for (;;) {
        if (void* block = std::malloc(size != 0 ? size : 1)) {
            const size_t whole = block_size(block);
            count(whole, 1);
            if (whole >= kNamed) name_block(block, whole, who);
            return block;
        }
        if (void* spare = g_put_by.exchange(nullptr)) {
            std::free(spare);
            continue;
        }
        const std::new_handler handler = std::get_new_handler();
        if (handler == nullptr) throw std::bad_alloc();
        handler();
    }
}

}  // namespace

/// The memory put by, taken (again) if it is not there. False: it had been used, or cannot be had.
bool tl_put_memory_by() {
    if (g_put_by.load() != nullptr) return true;
    g_put_by.store(std::malloc(3u << 20));
    return false;
}

/// The callers that hold the most in blocks past 2 KB: up to `most` of them, the largest first.
int tl_large_holders(uintptr_t who[], int bytes[], int most) {
    int n = 0;
    for (const Holder& holder : g_holders) {
        const int held = holder.bytes.load(std::memory_order_relaxed);
        if (held <= 0 || (n == most && held <= bytes[n - 1])) continue;
        int at = n < most ? n++ : n - 1;
        for (; at > 0 && bytes[at - 1] < held; --at) {
            bytes[at] = bytes[at - 1];
            who[at] = who[at - 1];
        }
        bytes[at] = held;
        who[at] = holder.who.load(std::memory_order_relaxed);
    }
    return n;
}

/// The MB in blocks of up to 64 bytes, 512, 4 K, 64 K, and in larger ones.
void tl_live_blocks(float mb[5]) {
    for (int i = 0; i < 5; ++i)
        mb[i] = (static_cast<float>(g_live[i].load()) + static_cast<float>(g_odd[i].load()) / 1024.0f) / 1024.0f;
}

/// From here on the calling thread has the shelves. False: this system is not laid out as expected.
bool tl_shelve_small_blocks() {
    for (size_t size = 1; size < kLargest; size += 7) {
        void* block = std::malloc(size);
        const bool as_expected = block != nullptr && block_size(block) - kHeader == malloc_usable_size(block);
        std::free(block);
        if (!as_expected) return false;
    }
    const uintptr_t mine = this_thread();
    uintptr_t other = 0;
    std::thread([&other] { other = this_thread(); }).join();
    if (mine == 0 || other == 0 || mine == other) return false;
    g_owner = mine;
    return true;
}

void* operator new(size_t size) {
    if (size <= kLargest - kHeader && this_thread() == g_owner) {
        size_t whole = (size + kHeader + kAlign - 1) & ~(kAlign - 1);
        if (whole < kSmallest) whole = kSmallest;
        Shelf& shelf = g_shelves[whole / kAlign];
        if (void* block = shelf.first) {
            shelf.first = *static_cast<void**>(block);
            --shelf.held;
            return block;
        }
    }
    return from_malloc(size, __builtin_return_address(0));
}

void operator delete(void* block) noexcept {
    if (block == nullptr) return;
    if (this_thread() == g_owner) {
        const size_t whole = block_size(block);
        if (whole <= kLargest) {
            Shelf& shelf = g_shelves[whole / kAlign];
            if (shelf.held < kKept && shelf.held * whole < kKeptBytes) {
                *static_cast<void**>(block) = shelf.first;
                shelf.first = block;
                ++shelf.held;
                return;
            }
        }
    }
    let_go(block);
    std::free(block);
}

void* operator new[](size_t size) {
    return size >= kAsked ? from_malloc(size, __builtin_return_address(0)) : operator new(size);
}
void operator delete[](void* block) noexcept { operator delete(block); }
void operator delete(void* block, size_t) noexcept { operator delete(block); }
void operator delete[](void* block, size_t) noexcept { operator delete(block); }
