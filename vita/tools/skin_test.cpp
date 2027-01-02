// The Vita's skinning (ogre-vita/OgreTlSkin.h) against the plain sums, on a PC: NEON through SIMDe.
// g++ -O1 -fsanitize=address -I<folder with an arm_neon.h that includes simde> -I../ogre-vita skin_test.cpp && ./a.out
#include "OgreTlSkin.h"

#include <cmath>
#include <cstdio>
#include <random>
#include <vector>

struct alignas(16) Matrix { float m[16]; };

int main() {
    std::mt19937 r(1);
    const auto f = [&](float a, float b) { return std::uniform_real_distribution<float>(a, b)(r); };
    double worst_pos = 0, worst_norm = 0;
    long vertices = 0;
    for (int round = 0; round < 4000; ++round) {
        std::vector<Matrix> bones(60);
        std::vector<const Matrix*> list;
        for (auto& b : bones) {
            for (float& v : b.m) v = f(-1, 1);
            b.m[3] = f(-20, 20); b.m[7] = f(-20, 20); b.m[11] = f(-20, 20);
            list.push_back(&b);
        }
        const size_t n = 1 + r() % 4, count = r() % 23, extra = r() % 3, wextra = r() % 2;
        const bool normals = r() % 4 != 0, apart = r() % 3 == 0;
        const size_t sp = (apart ? 3 : 6) + extra, sn = apart ? 3 + extra : sp, wp = n + wextra;  // in floats
        // Exact sizes, so that a read or write past the end is seen.
        std::vector<float> src(count * sp), nrm(apart ? count * sn : 0), dst(src.size(), -7.f), dnrm(nrm.size(), -7.f), w(count * wp);
        std::vector<unsigned char> at(count * 4);
        for (float& v : src) v = f(-3, 3);
        for (float& v : nrm) v = f(-1, 1);
        for (auto& a : at) a = static_cast<unsigned char>(r() % bones.size());
        for (size_t i = 0; i < count; ++i) {
            float* q = &w[i * wp];
            const int kind = r() % 4;
            float sum = 0;
            for (size_t k = 0; k < n; ++k) { q[k] = kind == 0 ? (k == 0) : kind == 1 ? (k == n - 1) : kind == 2 && k > 1 ? 0.f : f(0.01f, 1); sum += q[k]; }
            for (size_t k = 0; k < n; ++k) q[k] /= sum;
        }
        const float* sN = apart ? nrm.data() : src.data() + 3;
        float* dN = apart ? dnrm.data() : dst.data() + 3;
        if (normals) Ogre::tlskin::run<true>(src.data(), dst.data(), sN, dN, w.data(), at.data(), list.data(), sp * 4, sp * 4, sn * 4, sn * 4, wp * 4, 4, n, count);
        else Ogre::tlskin::run<false>(src.data(), dst.data(), (const float*)nullptr, (float*)nullptr, w.data(), at.data(), list.data(), sp * 4, sp * 4, 0, 0, wp * 4, 4, n, count);
        for (size_t i = 0; i < count; ++i) {
            double p[3] = {}, q[3] = {};
            for (size_t k = 0; k < n; ++k)
                for (int c = 0; c < 3; ++c) {
                    const float* row = bones[at[i * 4 + k]].m + 4 * c;
                    const double by = n == 1 ? 1.0 : w[i * wp + k];
                    for (int e = 0; e < 3; ++e) { p[c] += by * row[e] * src[i * sp + e]; if (normals) q[c] += by * row[e] * sN[i * sn + e]; }
                    p[c] += by * row[3];
                }
            const double l = std::sqrt(q[0] * q[0] + q[1] * q[1] + q[2] * q[2]);
            for (int c = 0; c < 3; ++c) {
                worst_pos = std::max(worst_pos, std::fabs(p[c] - dst[i * sp + c]));
                if (normals && l > 1e-3) worst_norm = std::max(worst_norm, std::fabs(q[c] / l - dN[i * sn + c]));
            }
            for (size_t e = normals && !apart ? 6 : 3; e < sp; ++e) if (dst[i * sp + e] != -7.f) { std::printf("wrote past a vertex\n"); return 1; }
        }
        vertices += static_cast<long>(count);
    }
    std::printf("%ld vertices: places off by at most %.2g, normals by %.2g\n", vertices, worst_pos, worst_norm);
    return worst_pos < 1e-4 && worst_norm < 1e-3 ? 0 : 1;
}
