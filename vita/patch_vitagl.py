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
# Shaders compiled ahead by a thread of the game's own (tlPrecompilePair, tools/shader list), into the same cache files
# glLinkProgram reads. The translator, vitaShaRK and SceShaccCg have one state each, so a lock is held for a pair, by the
# game's thread too when it has to compile. If it waits, the other thread runs at its priority meanwhile.
g = root / "source/utils/glsl_utils.c"; s = g.read_text()
if "tl_pair_now" not in s:
    at = s.index("glsl_sema_mode = VGL_MODE_POSTPONED;\n") + len("glsl_sema_mode = VGL_MODE_POSTPONED;\n")
    s = s[:at] + "GLboolean tl_pair_now = GL_FALSE; // the pair in hand is tlPrecompilePair's\n#define tl_sema_mode (tl_pair_now ? VGL_MODE_SHADER_PAIR : glsl_sema_mode)\n" + s[at:].replace("glsl_sema_mode", "tl_sema_mode")
    g.write_text(s)
edit("source/vitaGL.h", ("void vglSetSemanticBindingMode(GLenum mode);\n", "void vglSetSemanticBindingMode(GLenum mode);\nvoid tlPrecompileInit(void); // on the GL thread, before a thread calls the next\nint tlPrecompileHave(const char *vert, const char *frag); // whether both are in the cache\nint tlPrecompilePair(const char *vert, const char *frag); // 0 in the cache already, 1 compiled, -1 failed\n", 1))
edit("source/custom_shaders.c",
("#ifdef HAVE_SHADER_CACHE\n#define vgl_compile_shader(shd, sv)", """static SceKernelLwMutexWork tl_compile_mutex;
static GLboolean tl_compile_shared = GL_FALSE;
static volatile SceUID tl_compile_owner = 0;
extern GLboolean tl_pair_now;

static void tl_compile_lock(void) {
	if (!tl_compile_shared) return;
	if (sceKernelTryLockLwMutex(&tl_compile_mutex, 1) >= 0) return;
	SceUID other = tl_compile_owner;
	if (other) sceKernelChangeThreadPriority(other, 0x40);
	sceKernelLockLwMutex(&tl_compile_mutex, 1, NULL);
}

static void tl_compile_unlock(void) {
	if (tl_compile_shared) sceKernelUnlockLwMutex(&tl_compile_mutex, 1);
}

#ifdef HAVE_SHADER_CACHE
#define vgl_compile_shader(shd, sv)""", 1),
("""		if (!p->vshader->prog || !p->fshader->prog) {
			if (p->vshader->is_glsl || p->fshader->is_glsl) {
""", """		const GLboolean tl_locked = !p->vshader->prog || !p->fshader->prog;
		if (tl_locked) {
			tl_compile_lock();
			// The other thread may have been compiling this very one
			for (int k = 0; k < 2; k++) {
				shader *s = k ? p->fshader : p->vshader;
				if (s->prog) continue;
				SceUID f = sceIoOpen(k ? frag_fname : vert_fname, SCE_O_RDONLY, 0777);
				if (f < 0) continue;
				size_t sz = sceIoLseek(f, 0, SCE_SEEK_END);
				sceIoLseek(f, 0, SCE_SEEK_SET);
				void *buf = vglMalloc(sz);
				sceIoRead(f, buf, sz);
				sceIoClose(f);
				unserialize_shader(buf, sz, s, GL_TRUE);
				vgl_free(buf);
			}
		}
		if (!p->vshader->prog || !p->fshader->prog) {
			if (p->vshader->is_glsl || p->fshader->is_glsl) {
""", 1),
("""				glsl_sema_mode = VGL_MODE_POSTPONED;
				return;
			}
#endif
		}

		// Setting progressive""", """				glsl_sema_mode = VGL_MODE_POSTPONED;
				tl_compile_unlock();
				return;
			}
#endif
		}
		if (tl_locked) tl_compile_unlock();

		// Setting progressive""", 1),
("void reset_custom_shaders(void) {\n", """void tlPrecompileInit(void) {
	if (tl_compile_shared) return;
	sceKernelCreateLwMutex(&tl_compile_mutex, "tl shader compiler", 0, 0, NULL);
	tl_compile_shared = GL_TRUE;
}

static void tl_cache_name(char *out, char kind, const char *src) {
	uint64_t hash = XXH3_64bits(src, strlen(src));
	sprintf(out, "%s/%c/%02X/%016llX.gxp", vgl_shader_cache_path, kind, (unsigned int)(hash >> 56), hash);
}

int tlPrecompileHave(const char *vert, const char *frag) {
	char name[256];
	SceIoStat st;
	tl_cache_name(name, 'v', vert);
	if (sceIoGetstat(name, &st) < 0) return 0;
	tl_cache_name(name, 'f', frag);
	return sceIoGetstat(name, &st) >= 0;
}

// The varyings' places a cached shader was compiled with. It is not registered: only its partner's translation needs them.
static GLboolean tl_cached_places(shader *s, const char *name) {
	SceUID f = sceIoOpen(name, SCE_O_RDONLY, 0777);
	if (f < 0) return GL_FALSE;
	uint32_t matrices = 0;
	sceIoRead(f, &matrices, sizeof(matrices));
	sceIoLseek(f, sizeof(uint32_t) * (matrices + 1), SCE_SEEK_SET);
	const GLboolean ok = sceIoRead(f, &s->semantics, sizeof(binds_map)) == sizeof(binds_map);
	sceIoClose(f);
	if (ok) s->prog = (SceGxmProgram *)-1;
	return ok;
}

// compile_shader() without the shader patcher, which is the GL thread's; written beside and renamed, as that thread may look.
static int tl_compile_to_cache(shader *s, char *name) {
	s->prog = shark_compile_shader_extended((const char *)s->source, &s->size, s->type == GL_FRAGMENT_SHADER ? SHARK_FRAGMENT_SHADER : SHARK_VERTEX_SHADER, compiler_opts, compiler_fastmath, compiler_fastprecision, compiler_fastint);
	int res = -1;
	if (s->prog) {
		SceShaccCgParameter param = sceShaccCgGetFirstParameter((SceShaccCgCompileOutput *)shark_get_internal_compile_output());
		while (param) {
			if (sceShaccCgGetParameterClass(param) == SCE_SHACCCG_PARAMETERCLASS_MATRIX) {
				matrix_uniform *m = (matrix_uniform *)vglMalloc(sizeof(matrix_uniform));
				m->ptr = sceGxmProgramFindParameterByName(s->prog, sceShaccCgGetParameterName(param));
				m->chain = s->mat;
				s->mat = m;
			} else if (sceShaccCgGetParameterClass(param) == SCE_SHACCCG_PARAMETERCLASS_UNIFORMBLOCK) {
				block_uniform *b = (block_uniform *)vglMalloc(sizeof(block_uniform));
				b->idx = sceShaccCgGetParameterBufferIndex(param);
				strcpy(b->name, sceShaccCgGetParameterName(param));
				const char *block_name = sceShaccCgGetParameterUserType(param);
				strcpy(b->block_name, block_name ? block_name : "");
				b->chain = s->unif_blk;
				s->unif_blk = b;
			}
			param = sceShaccCgGetNextParameter(param);
		}
		size_t sz;
		void *buf = serialize_shader(NULL, &sz, s, GL_TRUE);
		char tmp[260];
		char *slash = strrchr(name, '/');
		*slash = 0;
		sceIoMkdir(name, 0777);
		*slash = '/';
		sprintf(tmp, "%s.new", name);
		SceUID f = sceIoOpen(tmp, SCE_O_CREAT | SCE_O_WRONLY | SCE_O_TRUNC, 0777);
		if (f >= 0) {
			const int wrote = sceIoWrite(f, buf, sz);
			sceIoClose(f);
			if (wrote == (int)sz && sceIoRename(tmp, name) >= 0) res = 1;
			else sceIoRemove(tmp);
		}
		vgl_free(buf);
		while (s->mat) { matrix_uniform *m = s->mat; s->mat = (matrix_uniform *)m->chain; vgl_free(m); }
		while (s->unif_blk) { block_uniform *b = s->unif_blk; s->unif_blk = (block_uniform *)b->chain; vgl_free(b); }
	}
#ifdef HAVE_SHARK_LOG
	if (shark_log) {
		vgl_free(shark_log);
		shark_log = NULL;
	}
#endif
	shark_clear_output();
	return res;
}

int tlPrecompilePair(const char *vert, const char *frag) {
	if (tlPrecompileHave(vert, frag)) return 0;
	if (!is_shark_online) return -1;
	char names[2][256];
	tl_cache_name(names[0], 'v', vert);
	tl_cache_name(names[1], 'f', frag);
	shader *two = (shader *)vglCalloc(2, sizeof(shader));
	int res = 0;
	sceKernelLockLwMutex(&tl_compile_mutex, 1, NULL);
	tl_compile_owner = sceKernelGetThreadId();
	for (int k = 0; k < 2; k++) {
		const char *src = k ? frag : vert;
		two[k].type = k ? GL_FRAGMENT_SHADER : GL_VERTEX_SHADER;
		if (tl_cached_places(&two[k], names[k])) continue;
		two[k].is_glsl = GL_TRUE;
		two[k].size = strlen(src);
		two[k].source = (char *)vglMalloc(two[k].size + 1);
		vgl_fast_memcpy(two[k].source, src, two[k].size + 1);
	}
	if (!two[0].prog || !two[1].prog) {
		tl_pair_now = GL_TRUE;
		glsl_translator_set_process(&two[0], &two[1]);
		tl_pair_now = GL_FALSE;
		res = 1;
		for (int k = 0; k < 2; k++) {
			if (!two[k].prog && tl_compile_to_cache(&two[k], names[k]) < 0) res = -1;
		}
	}
	tl_compile_owner = 0;
	sceKernelUnlockLwMutex(&tl_compile_mutex, 1);
	for (int k = 0; k < 2; k++) {
		if (two[k].source) vgl_free(two[k].source);
	}
	vgl_free(two);
	return res;
}

void reset_custom_shaders(void) {
""", 1))
print("vitaGL: texture uploads patched")
