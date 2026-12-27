#!/usr/bin/env python3
"""Texture uploads in vitaGL made safe for a level load. Safe to re-run.

usage: patch_vitagl.py <vitaGL checkout>

A compressed texture was grown by a realloc() per mip level, while the GPU's transfer unit could
still be writing the level before into the block being moved: DXT data landed in freed memory, and
so in the allocator's own records. A realloc() in the newlib heap also loses the alignment. Each
transfer took a copy of the source, too, that is only freed frames later, and a level load has no
frames. Now the whole chain is allocated once and the CPU writes it.
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path; s = p.read_text()
    for old, new, count in pairs:
        if new in s: continue
        if s.count(old) != count: sys.exit(f"{path}: expected {count} match(es), got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(): p.write_text(s)

edit("source/shared.h", ("\tuint8_t faces_counter;\n", "\tuint8_t faces_counter;\n\tuint8_t tl_levels; // compressed levels the block has room for\n", 1))
edit("source/utils/gpu_utils.c",
("""			texture_data = vgl_realloc(tex->data, tex_size);
			if (!texture_data) {
				// Reallocation in the same mspace failed, try manually.
				texture_data = gpu_alloc_mapped_for_gpu(tex_size);
				const int old_data_size = gpu_get_compressed_mipchain_size(mip_count, aligned_max_width, aligned_max_height, format);
				vgl_memcpy(texture_data, tex->data, old_data_size);
				gpu_free_texture_data(tex);
			}
""", """			texture_data = tex->data;
			if (mip_level >= tex->tl_levels) {
				const int full = 32 - __builtin_clz(MAX(aligned_max_width, aligned_max_height));
				const int levels = MAX(full, mip_level + 1);
				texture_data = gpu_alloc_mapped_for_gpu(gpu_get_compressed_mipchain_size(levels - 1, aligned_max_width, aligned_max_height, format));
				if (!texture_data) return;
				const int old_data_size = gpu_get_compressed_mipchain_size(mip_count, aligned_max_width, aligned_max_height, format);
				vgl_memcpy(texture_data, tex->data, old_data_size);
				gpu_free_texture_data(tex);
				tex->tl_levels = levels;
			}
""", 1),
("""		tex_width = w;
		tex_height = h;
		texture_data = gpu_alloc_mapped_for_gpu(tex_size);
""", """		tex_width = w;
		tex_height = h;
		// The renderer says how many levels are coming; without that, room for all of them.
		int levels = 32 - __builtin_clz(MAX(aligned_max_width, aligned_max_height));
		if (tl_vgl_levels > 0 && tl_vgl_levels < levels) levels = tl_vgl_levels;
		tl_vgl_levels = 0;
		tex->tl_levels = levels;
		texture_data = gpu_alloc_mapped_for_gpu(gpu_get_compressed_mipchain_size(levels - 1, aligned_max_width, aligned_max_height, format));
""", 1),
("void gpu_alloc_compressed_cube_texture(", "int tl_vgl_levels = 0;\nvoid gpu_alloc_compressed_cube_texture(", 1),
("if (aligned_width == w && aligned_height == h && h <= 2048 && w <= 2048) {", "if (0) { // swizzled by the CPU, at once (128 bpp)", 2),
("if (aligned_width == w && aligned_height == h && h <= 2048) {", "if (0) { // swizzled by the CPU, at once (64 bpp)", 4),
# The same for a plain texture's chain, with room for the last levels of one that is not square.
("void *texture_data = count <= 0 ? vgl_realloc(tex->data, size) : tex->data;", "void *texture_data = count <= 0 ? NULL : tex->data;", 1),
("""			texture_data = gpu_alloc_mapped_for_gpu(size);
			vgl_memcpy(""", """			texture_data = gpu_alloc_mapped_for_gpu(size + 1024);
			if (!texture_data) return;
			vgl_memcpy(""", 1))
# A cube map keeps vitaGL's count of 0, "no levels": its six faces lie back to back only then. With a count of 1
# the GPU takes each face to have room for all its levels, on 2 KB, and read the last ones from outside the map:
# noise on everything with a rim light. The same 0 where a filter is set.
edit("source/textures.c", ("vglSetTexMipmapCount(&tex->gxm_tex, tex->use_mips ? tex->mip_count : 1);", "vglSetTexMipmapCount(&tex->gxm_tex, tex->use_mips ? tex->mip_count : 0); // none", 3))
print("vitaGL: texture uploads patched")
