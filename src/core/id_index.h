// Object id to place: open addressing in one block of memory, with the calls LevelScript makes of
// std::unordered_map. Nothing is erased one at a time. PORT (PS Vita).
#pragma once

#include <cstddef>
#include <cstdint>
#include <utility>
#include <vector>

namespace tl::core {

class IdIndex {
public:
    using value_type = std::pair<int64_t, size_t>;
    using iterator = const value_type*;

    iterator end() const { return nullptr; }
    iterator find(int64_t id) const {
        if (slots_.empty()) return nullptr;
        for (size_t at = place(id);; at = (at + 1) & mask_) {
            const value_type& slot = slots_[at];
            if (slot.second == kFree) return nullptr;
            if (slot.first == id) return &slot;
        }
    }
    size_t count(int64_t id) const { return find(id) != nullptr ? 1 : 0; }
    /// Only ever asked for an id that count() found.
    size_t at(int64_t id) const { return find(id)->second; }
    /// The first of an id is kept, as the map's emplace() keeps it.
    void emplace(int64_t id, size_t value) {
        if ((used_ + 1) * 2 > slots_.size()) grow();
        size_t at = place(id);
        while (slots_[at].second != kFree) {
            if (slots_[at].first == id) return;
            at = (at + 1) & mask_;
        }
        slots_[at] = {id, value};
        ++used_;
    }
    void clear() {
        for (value_type& slot : slots_) slot.second = kFree;
        used_ = 0;
    }

private:
    static constexpr size_t kFree = static_cast<size_t>(-1);
    size_t place(int64_t id) const {
        const uint64_t bits = static_cast<uint64_t>(id);
        uint32_t h = static_cast<uint32_t>(bits) * 0x9E3779B1u;
        h ^= static_cast<uint32_t>(bits >> 32) * 0x85EBCA77u;
        return (h ^ (h >> 15)) & mask_;
    }
    void grow() {
        std::vector<value_type> old = std::move(slots_);
        slots_.assign(old.empty() ? 64 : old.size() * 2, value_type{0, kFree});
        mask_ = slots_.size() - 1;
        used_ = 0;
        for (const value_type& slot : old)
            if (slot.second != kFree) emplace(slot.first, slot.second);
    }

    std::vector<value_type> slots_;
    size_t mask_ = 0;
    size_t used_ = 0;
};

}  // namespace tl::core
