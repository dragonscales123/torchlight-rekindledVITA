// PS Vita: softwareVertexSkinning() for the Cortex-A9. What the SSE version becomes there takes each weight from a NEON
// register to an ARM one and back (some 20 cycles lost each time, 16 times for four vertices), blends four matrices for
// vertices that follow one bone, and waits for the memory. Here: weights go straight into NEON, those of 0 and a first one
// of 1 are seen before anything is loaded, what comes next is asked for ahead, and two vertices are worked on at a time.
#pragma once
#include <arm_neon.h>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace Ogre {
namespace tlskin {
#define TL_INLINE inline __attribute__((always_inline))

struct Rows { float32x4_t x, y, z; };

static TL_INLINE std::uint32_t bits(const float* f) { std::uint32_t b; std::memcpy(&b, f, 4); return b; }

template <class Matrix>
static TL_INLINE void blend(Rows& r, const float* w, const unsigned char* at, const Matrix* const* bones, std::size_t n)
{
    const float* m = reinterpret_cast<const float*>(bones[at[0]]);
    if (n == 1 || bits(w) == 0x3f800000u)
    {
        r.x = vld1q_f32(m); r.y = vld1q_f32(m + 4); r.z = vld1q_f32(m + 8);
        return;
    }
    float32x4_t q = vld1q_dup_f32(w);
    r.x = vmulq_f32(vld1q_f32(m), q); r.y = vmulq_f32(vld1q_f32(m + 4), q); r.z = vmulq_f32(vld1q_f32(m + 8), q);
    for (std::size_t k = 1; k < n; ++k)
    {
        if (bits(w + k) == 0) continue;
        m = reinterpret_cast<const float*>(bones[at[k]]);
        q = vld1q_dup_f32(w + k);
        r.x = vmlaq_f32(r.x, vld1q_f32(m), q); r.y = vmlaq_f32(r.y, vld1q_f32(m + 4), q); r.z = vmlaq_f32(r.z, vld1q_f32(m + 8), q);
    }
}

static const float kOneZero[2] = {1.0f, 0.0f};

/// x y z and `last` (1 for a place, 0 for a direction)
static TL_INLINE float32x4_t load3(const float* p, const float* last)
{
    return vcombine_f32(vld1_f32(p), vld1_lane_f32(last, vld1_dup_f32(p + 2), 1));
}

static TL_INLINE void store3(float* p, float32x2_t xy, float32x2_t z) { vst1_f32(p, xy); vst1_lane_f32(p + 2, z, 0); }

static TL_INLINE float32x2_t fold(float32x4_t v) { return vadd_f32(vget_low_f32(v), vget_high_f32(v)); }

template <bool Normals, class Matrix>
static void run(const float* srcPos, float* destPos, const float* srcNorm, float* destNorm, const float* w,
                const unsigned char* at, const Matrix* const* bones, std::size_t srcPosStride, std::size_t destPosStride,
                std::size_t srcNormStride, std::size_t destNormStride, std::size_t wStride, std::size_t atStride,
                std::size_t n, std::size_t count)
{
#define TL_STEP(p, by) p = reinterpret_cast<decltype(p)>(reinterpret_cast<std::uintptr_t>(p) + (by))
#define TL_NEXT(p, by) reinterpret_cast<decltype(p)>(reinterpret_cast<std::uintptr_t>(p) + (by))
    const float* const one = kOneZero;
    const float* const zero = kOneZero + 1;
    for (; count >= 2; count -= 2)
    {
        __builtin_prefetch(TL_NEXT(srcPos, 5 * srcPosStride));
        __builtin_prefetch(TL_NEXT(srcPos, 6 * srcPosStride));
        __builtin_prefetch(TL_NEXT(w, 6 * wStride));
        if (atStride != wStride) __builtin_prefetch(TL_NEXT(at, 8 * atStride));
        Rows a, b;
        blend(a, w, at, bones, n);
        blend(b, TL_NEXT(w, wStride), TL_NEXT(at, atStride), bones, n);
        const float32x4_t pa = load3(srcPos, one), pb = load3(TL_NEXT(srcPos, srcPosStride), one);
        const float32x2_t ax = fold(vmulq_f32(a.x, pa)), ay = fold(vmulq_f32(a.y, pa));
        const float32x2_t bx = fold(vmulq_f32(b.x, pb)), by = fold(vmulq_f32(b.y, pb));
        const float32x2_t az = fold(vmulq_f32(a.z, pa)), bz = fold(vmulq_f32(b.z, pb));
        const float32x2_t axy = vpadd_f32(ax, ay), bxy = vpadd_f32(bx, by), z = vpadd_f32(az, bz);
        if (Normals)
        {
            const float32x4_t na = load3(srcNorm, zero), nb = load3(TL_NEXT(srcNorm, srcNormStride), zero);
            const float32x2_t cx = fold(vmulq_f32(a.x, na)), cy = fold(vmulq_f32(a.y, na));
            const float32x2_t dx = fold(vmulq_f32(b.x, nb)), dy = fold(vmulq_f32(b.y, nb));
            const float32x2_t cz = fold(vmulq_f32(a.z, na)), dz = fold(vmulq_f32(b.z, nb));
            float32x2_t cxy = vpadd_f32(cx, cy), dxy = vpadd_f32(dx, dy), nz = vpadd_f32(cz, dz);  // nz: a's, b's
            float32x2_t s = vmla_f32(vpadd_f32(vmul_f32(cxy, cxy), vmul_f32(dxy, dxy)), nz, nz);
            float32x2_t q = vrsqrte_f32(s);
            q = vmul_f32(q, vrsqrts_f32(vmul_f32(s, q), q));
            store3(destNorm, vmul_lane_f32(cxy, q, 0), vmul_f32(nz, q));
            float* const other = TL_NEXT(destNorm, destNormStride);
            vst1_f32(other, vmul_lane_f32(dxy, q, 1));
            vst1_lane_f32(other + 2, vmul_f32(nz, q), 1);
            TL_STEP(srcNorm, 2 * srcNormStride); TL_STEP(destNorm, 2 * destNormStride);
        }
        store3(destPos, axy, z);
        float* const other = TL_NEXT(destPos, destPosStride);
        vst1_f32(other, bxy);
        vst1_lane_f32(other + 2, z, 1);
        TL_STEP(srcPos, 2 * srcPosStride); TL_STEP(destPos, 2 * destPosStride);
        TL_STEP(w, 2 * wStride); TL_STEP(at, 2 * atStride);
    }
    if (count)
    {
        Rows a;
        blend(a, w, at, bones, n);
        const float32x4_t pa = load3(srcPos, one);
        const float32x2_t az = fold(vmulq_f32(a.z, pa));
        store3(destPos, vpadd_f32(fold(vmulq_f32(a.x, pa)), fold(vmulq_f32(a.y, pa))), vpadd_f32(az, az));
        if (Normals)
        {
            const float32x4_t na = load3(srcNorm, zero);
            const float32x2_t cz = fold(vmulq_f32(a.z, na));
            const float32x2_t cxy = vpadd_f32(fold(vmulq_f32(a.x, na)), fold(vmulq_f32(a.y, na))), nz = vpadd_f32(cz, cz);
            const float32x2_t sq = vmul_f32(cxy, cxy);
            const float32x2_t s = vmla_f32(vpadd_f32(sq, sq), nz, nz);
            float32x2_t q = vrsqrte_f32(s);
            q = vmul_f32(q, vrsqrts_f32(vmul_f32(s, q), q));
            store3(destNorm, vmul_lane_f32(cxy, q, 0), vmul_f32(nz, q));
        }
    }
#undef TL_STEP
#undef TL_NEXT
}
#undef TL_INLINE
}  // namespace tlskin
}  // namespace Ogre
