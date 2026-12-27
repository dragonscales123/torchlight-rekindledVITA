// RGBA8 on stdin, DXT5 blocks on stdout: dxt5 <width> <height>, both multiples of 4 (or 1, 2).
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define _MEM_UTILS_H_  // vitaGL's own header, not wanted here
#define vgl_fast_memcpy memcpy
#define sceClibMemcpy memcpy
#define sceClibMemset memset
#define vgl_memset memset
#define STB_DXT_IMPLEMENTATION
#include "stb_dxt.h"
int main(int argc, char **argv) {
    int w = atoi(argv[1]), h = atoi(argv[2]);
    uint8_t *p = malloc(w * h * 4), block[64], out[16];
    if (fread(p, 4, w * h, stdin) != (size_t)(w * h)) return 1;
    for (int y = 0; y < h; y += 4)
        for (int x = 0; x < w; x += 4) {
            for (int j = 0; j < 16; ++j) {
                int px = x + (j & 3), py = y + (j >> 2);
                if (px >= w) px = w - 1;
                if (py >= h) py = h - 1;
                memcpy(block + j * 4, p + (py * w + px) * 4, 4);
            }
            stb_compress_dxt_block(out, block, 1, STB_DXT_HIGHQUAL);
            fwrite(out, 1, 16, stdout);
        }
    return 0;
}
