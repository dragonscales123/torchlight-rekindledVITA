// operator new and delete with a shelf of small blocks for the game's own thread. A frame asks for
// some 1500 of them and gives them back; newlib's malloc takes a lock and walks its lists for each.
// The blocks stay ordinary malloc blocks: any thread may free what the game's thread took.
#include <malloc.h>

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

void* from_malloc(size_t size) {
    for (;;) {
        if (void* block = std::malloc(size != 0 ? size : 1)) return block;
        const std::new_handler handler = std::get_new_handler();
        if (handler == nullptr) throw std::bad_alloc();
        handler();
    }
}

}  // namespace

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
    return from_malloc(size);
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
    std::free(block);
}

void* operator new[](size_t size) { return operator new(size); }
void operator delete[](void* block) noexcept { operator delete(block); }
void operator delete(void* block, size_t) noexcept { operator delete(block); }
void operator delete[](void* block, size_t) noexcept { operator delete(block); }
