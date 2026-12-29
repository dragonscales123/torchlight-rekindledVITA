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
# A buffer given new contents every frame (each effect's, each software-skinned piece's) got new memory every time, from a
# heap whose lock and lists cost more than the rest of the draw. One the GPU has not been given since is written again in
# place; the others' blocks come back from the garbage collector into a few lists by size, 2 MB at most.
edit("source/shared.h", ("\tuint32_t last_frame;\n#if defined(HAVE_SCRATCH_MEMORY) && !defined(DISABLE_CIRCULAR_POOL)\n\tGLboolean scratch;\n#endif\n\tGLboolean mapped;\n} vbo;\n",
    "\tuint32_t last_frame;\n#if defined(HAVE_SCRATCH_MEMORY) && !defined(DISABLE_CIRCULAR_POOL)\n\tGLboolean scratch;\n#endif\n\tGLboolean mapped;\n"
    "\tvoid *tl_ptr; // the block tl_cap is of\n\tint32_t tl_cap; // what it has room for\n} vbo;\n"
    "void *tl_pool_take(size_t size, int32_t *cap);\nint tl_pool_give(void *ptr);\n", 1))
edit("source/utils/gpu_utils.c", ("void *gpu_alloc_mapped_aligned_for_cpu(size_t alignment, size_t size) {\n", """// Blocks for buffers that change every frame, by size: 256, 384, 512, 768 ... 48K, 64K.
#define TL_POOL_CLASSES 17
#define TL_POOL_DEPTH 48
static void *tl_pool[TL_POOL_CLASSES][TL_POOL_DEPTH];
static int tl_pool_count[TL_POOL_CLASSES];
static size_t tl_pool_bytes;
static volatile int tl_pool_lock; // the drawing thread's and the garbage collector's: neither waits

static size_t tl_pool_size(int c) {
	return (c & 1) ? ((size_t)384 << (c >> 1)) : ((size_t)256 << (c >> 1));
}

void *tl_pool_take(size_t size, int32_t *cap) {
	*cap = size;
	int c = 0;
	while (c < TL_POOL_CLASSES && tl_pool_size(c) < size) c++;
	if (c == TL_POOL_CLASSES) return gpu_alloc_mapped_for_cpu(size);
	void *res = NULL;
	if (!__atomic_exchange_n(&tl_pool_lock, 1, __ATOMIC_ACQUIRE)) {
		if (tl_pool_count[c]) {
			res = tl_pool[c][--tl_pool_count[c]];
			tl_pool_bytes -= tl_pool_size(c);
		}
		__atomic_store_n(&tl_pool_lock, 0, __ATOMIC_RELEASE);
	}
	if (!res) res = gpu_alloc_mapped_for_cpu(tl_pool_size(c));
	*cap = tl_pool_size(c);
	return res;
}

int tl_pool_give(void *ptr) {
	if (vgl_mem_get_type_by_addr(ptr) != VGL_MEM_RAM || ((uintptr_t)ptr & (MEM_ALIGNMENT - 1))) return 0;
	const size_t room = vgl_malloc_usable_size(ptr);
	int c = TL_POOL_CLASSES - 1;
	while (c >= 0 && tl_pool_size(c) > room) c--;
	// Only what was made for a class: a much larger block would be lost to everyone else.
	if (c < 0 || room > tl_pool_size(c) + 64) return 0;
	int taken = 0;
	if (!__atomic_exchange_n(&tl_pool_lock, 1, __ATOMIC_ACQUIRE)) {
		if (tl_pool_count[c] < TL_POOL_DEPTH && tl_pool_bytes + tl_pool_size(c) <= 2 * 1024 * 1024) {
			tl_pool[c][tl_pool_count[c]++] = ptr;
			tl_pool_bytes += tl_pool_size(c);
			taken = 1;
		}
		__atomic_store_n(&tl_pool_lock, 0, __ATOMIC_RELEASE);
	}
	return taken;
}

void *gpu_alloc_mapped_aligned_for_cpu(size_t alignment, size_t size) {
""", 1))
edit("source/gxm.c", ("\t\tvgl_free(frame_purge_list[slot][i]);\n", "\t\tif (!tl_pool_give(frame_purge_list[slot][i])) vgl_free(frame_purge_list[slot][i]);\n", 1))
edit("source/buffers.c", ("""	// Marking previous content for deletion or deleting it straight if unused
#if defined(HAVE_SCRATCH_MEMORY) && !defined(DISABLE_CIRCULAR_POOL)
	if (gpu_buf->ptr && !was_scratch) {
#else
	if (gpu_buf->ptr) {
#endif
""", """	// Written again in place if the GPU has not been given it since and it fits
	const GLboolean tl_moving = gpu_buf->alloc_func == gpu_alloc_mapped_for_cpu;
	const GLboolean tl_ours = tl_moving && gpu_buf->ptr && gpu_buf->ptr == gpu_buf->tl_ptr;
	const GLboolean tl_free = gpu_buf->last_frame == OBJ_NOT_USED || vgl_framecount - gpu_buf->last_frame > FRAME_PURGE_FREQ;
	const GLboolean tl_stay = tl_ours && tl_free && size <= gpu_buf->tl_cap && size > gpu_buf->tl_cap / 4;

	// Marking previous content for deletion or deleting it straight if unused
#if defined(HAVE_SCRATCH_MEMORY) && !defined(DISABLE_CIRCULAR_POOL)
	if (gpu_buf->ptr && !was_scratch && !tl_stay) {
#else
	if (gpu_buf->ptr && !tl_stay) {
#endif
""", 1),
("		gpu_buf->ptr = gpu_buf->alloc_func(size);	\n\n#ifndef SKIP", """	if (!tl_stay) {
		if (tl_moving) {
			gpu_buf->ptr = tl_pool_take(size, &gpu_buf->tl_cap);
			gpu_buf->tl_ptr = gpu_buf->ptr;
		} else {
			gpu_buf->ptr = gpu_buf->alloc_func(size);
			gpu_buf->tl_ptr = NULL;
		}
	}

#ifndef SKIP""", 1),
("\t\tgpu_buf->ptr = NULL;\n\t\tgpu_buf->size = 0;\n", "\t\tgpu_buf->ptr = NULL;\n\t\tgpu_buf->tl_ptr = NULL;\n\t\tgpu_buf->size = 0;\n", 1),
("\t\tgpu_buf->ptr = ptr;\n", "\t\tgpu_buf->tl_ptr = NULL;\n\t\tgpu_buf->ptr = ptr;\n", 3),
("\tgpu_buf->ptr = (GLvoid *)data;\n", "\tgpu_buf->tl_ptr = NULL;\n\tgpu_buf->ptr = (GLvoid *)data;\n", 1))
print("vitaGL: texture uploads patched")
