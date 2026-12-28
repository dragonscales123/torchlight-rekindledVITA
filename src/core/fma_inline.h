// PORT: std::fma() where the processor has no such instruction. The Vita's C library works a float's
// out in double, as here; written in place it is a few instructions instead of a call, in code
// that does little else.
#pragma once

#include <cmath>

namespace tl::core {

inline float fma_inline(float a, float b, float c) {
#if defined(TL_PLATFORM_VITA)
    return static_cast<float>(static_cast<double>(a) * static_cast<double>(b) + static_cast<double>(c));
#else
    return std::fma(a, b, c);
#endif
}
inline double fma_inline(double a, double b, double c) { return std::fma(a, b, c); }

}  // namespace tl::core
