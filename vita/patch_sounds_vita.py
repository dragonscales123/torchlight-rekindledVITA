#!/usr/bin/env python3
"""A sound's first playing took 30 ms of a frame to read, and once a second when the card was slow: a thread reads it.
Run after the other patchers; safe to re-run.

usage: patch_sounds_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1]); O = "external/ogre/OgreMain/src/"

def edit(path, *pairs):
    p = root / path
    if path.startswith("external/") and not p.exists(): return  # a checkout without its submodules
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

# 1. Where in the pak a file lies: ZipArchive::open() asked with tlZipProbe set says so and reads nothing.
p = root / (O + "zip/zip.c")
if p.exists() and "tl_zip_where" not in p.read_text(encoding="utf-8"):
    p.write_text(p.read_text(encoding="utf-8").rstrip("\n") + """

/* tl: the offset of an entry's local header, its packed and full sizes and its method (0 or 8). */
int tl_zip_where(struct zip_t *zip, const char *name, int case_sensitive, unsigned long long out[4]) {
  mz_zip_archive_file_stat stat;
  int index = zip ? mz_zip_reader_locate_file(&zip->archive, name, NULL, case_sensitive ? MZ_ZIP_FLAG_CASE_SENSITIVE : 0) : -1;
  if (index < 0 || !mz_zip_reader_file_stat(&zip->archive, (mz_uint)index, &stat)) return -1;
  out[0] = stat.m_local_header_ofs;
  out[1] = stat.m_comp_size;
  out[2] = stat.m_uncomp_size;
  out[3] = stat.m_method;
  return 0;
}
""", encoding="utf-8")
edit(O + "OgreZip.cpp",
     ("    DataStreamPtr ZipArchive::open(const String& filename, bool readOnly) const\n    {\n        // zip is not threadsafe\n        OGRE_LOCK_AUTO_MUTEX;\n",
      """    TlZipPart* tlZipProbe = 0;
    DataStreamPtr ZipArchive::open(const String& filename, bool readOnly) const
    {
        // zip is not threadsafe
        OGRE_LOCK_AUTO_MUTEX;
        if (tlZipProbe && !mBuffer && mZipFile &&
            tl_zip_where(mZipFile, filename.c_str(), OGRE_RESOURCEMANAGER_STRICT, tlZipProbe->at) == 0)
        {
            tlZipProbe->archive = mName;
            return std::make_shared<MemoryDataStream>(filename, size_t(1));
        }
"""),
     ("#include <zip.h>\n", """#include <zip.h>
extern "C" int tl_zip_where(struct zip_t* zip, const char* name, int case_sensitive, unsigned long long out[4]);
namespace Ogre { struct TlZipPart { String archive; unsigned long long at[4]; }; }
"""))
edit("src/render/renderer_archive.cpp",
     ("namespace tl::render::renderer_detail {\n\n/// Every archive entry, indexed", """namespace Ogre {
struct TlZipPart {  // OgreZip.cpp
    String archive;
    unsigned long long at[4];
};
extern TlZipPart* tlZipProbe;
}  // namespace Ogre

namespace tl::core {
/// Where a file of the mounted pak lies, for a thread to read it (audio_load_later()). False for a
/// mod's file, or one that is not in an archive on the card.
bool locate_resource(const std::string& path, FilePart& part) {
    if (tl::render::mod_has_file(path)) return false;
    Ogre::TlZipPart found;
    Ogre::tlZipProbe = &found;
    try {
        (void)Ogre::ResourceGroupManager::getSingleton().openResource(path, tl::render::kGameGroup);
    } catch (const Ogre::Exception&) {}
    Ogre::tlZipProbe = nullptr;
    if (found.archive.empty() || found.at[2] == 0) return false;
    part.file = found.archive;
    part.offset = found.at[0];
    part.packed = static_cast<size_t>(found.at[1]);
    part.size = static_cast<size_t>(found.at[2]);
    part.method = static_cast<int>(found.at[3]);
    return part.method == 0 || part.method == 8;
}
}  // namespace tl::core

namespace tl::render::renderer_detail {

/// Every archive entry, indexed"""))

# 2. The thread, and a sample that is silent, and waits, until it is there.
edit("src/core/audio.h",
     ("SamplePtr audio_decode_ogg_later(std::vector<uint8_t> ogg, const std::string& name);\n", """SamplePtr audio_decode_ogg_later(std::vector<uint8_t> ogg, const std::string& name);

/// A file within a zip archive: its local header's place, its sizes, 0 stored or 8 deflated.
struct FilePart {
    std::string file;
    unsigned long long offset = 0;
    size_t packed = 0;
    size_t size = 0;
    int method = 0;
};
/// render/renderer_archive.cpp; weak, for a program without the renderer.
__attribute__((weak)) bool locate_resource(const std::string& path, FilePart& part);
/// The sound in it, .ogg or .wav by `name`, read and decoded by a thread. A voice already playing it
/// starts when it is there.
SamplePtr audio_load_later(const FilePart& part, const std::string& name);
"""))
edit("src/core/audio.cpp",
     ("bool audio_mix_voice(", """namespace {

extern "C" size_t tinfl_decompress_mem_to_mem(void* out, size_t out_size, const void* in, size_t in_size,
                                              int flags);  // OGRE's zip

/// Reads what is asked for, one after the other, from its own opened file.
class LateReader {
public:
    struct Work {
        FilePart part;
        std::string name;
        std::shared_ptr<Sample> sample;
    };
    void add(Work work) {
        {
            const std::lock_guard<std::mutex> hold(lock_);
            if (!started_) std::thread([this] { run(); }).detach();
            started_ = true;
            work_.push_back(std::move(work));
        }
        wake_.notify_one();
    }

private:
    void run() {
#if defined(TL_PLATFORM_VITA)
        sceKernelChangeThreadCpuAffinityMask(sceKernelGetThreadId(), SCE_KERNEL_CPU_MASK_USER_2);
        sceKernelChangeThreadPriority(sceKernelGetThreadId(), 0xB0);
#endif
        for (;;) {
            Work work;
            {
                std::unique_lock<std::mutex> hold(lock_);
                wake_.wait(hold, [this] { return !work_.empty(); });
                work = std::move(work_.front());
                work_.pop_front();
            }
            Sample& sample = *work.sample;
            bool good = false;
            try {
            std::vector<uint8_t> bytes = read(work.part);
            if (!bytes.empty()) {
                if (bytes.size() > 4 && std::memcmp(bytes.data(), "OggS", 4) == 0) {
                    // One of its own, then its contents into the one that is waited for: every
                    // sound but a long one is decoded within a few ms.
                    good = decode_ogg(std::move(bytes), work);
                } else {
                    tl::formats::WavSound wav = tl::formats::parse_wav(bytes.data(), bytes.size());
                    good = wav.ok;
                    if (good) {
                        sample.samples = std::move(wav.samples);
                        sample.channels = wav.channels;
                        sample.rate = wav.sample_rate;
                        sample.frames = wav.frames;
                        sample.decoded.store(SIZE_MAX, std::memory_order_release);
                    }
                }
            }
            } catch (const std::bad_alloc&) {
                TL_LOG_WARN("audio: no memory for '%s'", work.name.c_str());
                good = false;
            }
            if (!good) {
                TL_LOG_WARN("audio: could not read '%s'", work.name.c_str());
                sample.frames = 0;
                sample.decoded.store(SIZE_MAX, std::memory_order_release);
            }
        }
    }

    bool decode_ogg(std::vector<uint8_t> bytes, Work& work) {
#if defined(TL_HAVE_VORBIS)
        Sample& sample = *work.sample;
        LateDecoder::Work later;
        later.ogg = std::move(bytes);
        int error = 0;
        later.vorbis = stb_vorbis_open_memory(later.ogg.data(), static_cast<int>(later.ogg.size()), &error, nullptr);
        if (later.vorbis == nullptr) return false;
        const stb_vorbis_info info = stb_vorbis_get_info(later.vorbis);
        const int rate = info.sample_rate > 0 ? static_cast<int>(info.sample_rate) : 44100;
        const size_t frames = stb_vorbis_stream_length_in_samples(later.vorbis);
        if (frames < static_cast<size_t>(rate) / 4 ||
            static_cast<float>(frames) >= kMaxVoiceSeconds * static_cast<float>(rate)) {
            stb_vorbis_close(later.vorbis);
            const SamplePtr whole = audio_decode_ogg(later.ogg, work.name);
            if (!whole) return false;
            sample.samples = whole->samples;
            sample.channels = whole->channels;
            sample.rate = whole->rate;
            sample.frames = whole->frames;
            sample.decoded.store(SIZE_MAX, std::memory_order_release);
            return true;
        }
        sample.channels = 1;
        sample.rate = rate;
        sample.frames = frames;
        sample.samples.assign(frames, 0);
        later.sample = work.sample;
        late_decoder().add(std::move(later));
        return true;
#else
        (void)bytes;
        (void)work;
        return false;
#endif
    }

    std::vector<uint8_t> read(const FilePart& part) {
        if (file_ == nullptr || opened_ != part.file) {
            if (file_ != nullptr) std::fclose(file_);
            file_ = std::fopen(part.file.c_str(), "rb");
            opened_ = part.file;
        }
        if (file_ == nullptr) return {};
        uint8_t head[30];
        if (std::fseek(file_, static_cast<long>(part.offset), SEEK_SET) != 0 ||
            std::fread(head, 1, sizeof head, file_) != sizeof head || std::memcmp(head, "PK\\3\\4", 4) != 0) {
            return again();
        }
        const long skip = head[26] + head[27] * 256 + head[28] + head[29] * 256;
        std::vector<uint8_t> packed(part.packed);
        if (std::fseek(file_, skip, SEEK_CUR) != 0 ||
            std::fread(packed.data(), 1, packed.size(), file_) != packed.size()) {
            return again();
        }
        if (part.method == 0) return packed;
        std::vector<uint8_t> bytes(part.size);
        if (tinfl_decompress_mem_to_mem(bytes.data(), bytes.size(), packed.data(), packed.size(), 0) !=
            bytes.size()) {
            return {};
        }
        return bytes;
    }

    /// A read that failed (the console slept meanwhile): the file is opened anew for the next.
    std::vector<uint8_t> again() {
        std::fclose(file_);
        file_ = nullptr;
        return {};
    }

    std::FILE* file_ = nullptr;
    std::string opened_;
    std::mutex lock_;
    std::condition_variable wake_;
    std::deque<Work> work_;
    bool started_ = false;
};

LateReader& late_reader() {
    static LateReader* const reader = new LateReader;  // its thread outlives everything
    return *reader;
}

}  // namespace

SamplePtr audio_load_later(const FilePart& part, const std::string& name) {
    LateReader::Work work;
    work.part = part;
    work.name = name;
    work.sample = std::make_shared<Sample>();
    work.sample->decoded.store(0, std::memory_order_release);
    const SamplePtr sample = work.sample;
    late_reader().add(std::move(work));
    return sample;
}

bool audio_mix_voice("""),
     ("    if (sample.frames == 0 || sample.channels <= 0) return false;\n",
      "    if (sample.decoded.load(std::memory_order_acquire) == 0) return true;  // it waits for its first sound\n"
      "    if (sample.frames == 0 || sample.channels <= 0) return false;\n"),
     ("    if (!g_ready || !sample || sample->frames == 0) return false;\n",
      "    if (!g_ready || !sample) return false;\n"
      "    if (sample->decoded.load(std::memory_order_acquire) != 0 && sample->frames == 0) return false;\n"))
edit("src/core/audio.cpp", ('#include "formats/wav.h"\n', '#include "formats/wav.h"\n\n#include <cstdio>\n'))
edit("src/core/world_sound.cpp",
     ("    if (!resolved.empty()) {\n        std::vector<uint8_t> bytes = read_resource(resolved);\n", """    tl::core::FilePart part;
    if (!resolved.empty() && &tl::core::locate_resource != nullptr &&
        tl::core::locate_resource(resolved, part)) {
        decoded = tl::core::audio_load_later(part, archive_path);
    } else if (!resolved.empty()) {
        std::vector<uint8_t> bytes = read_resource(resolved);
"""))

# 3. The character's picture made copies of a worn set with the textures of all its pieces, shown or not: 0.1 s.
edit("src/render/renderer_screens.cpp",
     ("            preview_subject = scene->createEntity(source->getMesh());\n            rebind_materials(preview_subject);\n",
      "            Ogre::SubEntity::tlLoadLater = true;\n            preview_subject = scene->createEntity(source->getMesh());\n"
      "            rebind_materials(preview_subject);\n            Ogre::SubEntity::tlLoadLater = false;\n"),
     ("            return;\n        }\n    }\n\n    if (preview_subject != nullptr) {\n        const size_t sub_count =\n",
      "            Ogre::SubEntity::tlLoadLater = false;\n            return;\n        }\n    }\n\n"
      "    Ogre::SubEntity::tlLoadLater = true;  // what shows is loaded as it is drawn\n"
      "    if (preview_subject != nullptr) {\n        const size_t sub_count =\n"),
     ("    if (held != nullptr && preview_subject != nullptr) {\n        if (preview_weapon == nullptr ||",
      "    Ogre::SubEntity::tlLoadLater = false;\n\n    if (held != nullptr && preview_subject != nullptr) {\n        if (preview_weapon == nullptr ||"))
edit(O + "OgreEntity.cpp",
     ("            // Make sure it's loaded\n            m->load();\n            Technique* t = m->getBestTechnique(0, sub);\n",
      "            // tl: a piece that is left unloaded because it does not show has no say\n"
      "            if (!sub->isVisible() && !m->isLoaded()) continue;\n"
      "            // Make sure it's loaded\n            m->load();\n            Technique* t = m->getBestTechnique(0, sub);\n"))
edit("src/render/renderer_sound.cpp",
     ("    const size_t frames = sample->frames;\n    const int rate = sample->rate;\n",
      "    // tl: for the log line only; not looked at while it is still being read\n"
      "    const bool heard = sample->decoded.load(std::memory_order_acquire) != 0;\n"
      "    const size_t frames = heard ? sample->frames : 0;\n    const int rate = heard ? sample->rate : 0;\n"))
# 4. A track was read into one block of its whole size (12.6 MB for the mines'); after two long floors the heap had none so
# large, and the reader's std::bad_alloc ended the game as floor 3 opened. The tracks have a room of their own now: 13.5 MB
# of the 26 MB of memory vitaGL is given and never uses. And a thread of the sounds' that finds no memory leaves the sound out.
edit("src/core/audio.h",
     ("bool audio_play(Channel channel, std::vector<uint8_t> ogg, const std::string& name, bool loop,\n",
      "/// PS Vita: the same from memory that is the caller's, and stays as it is till the channel is stopped.\n"
      "bool audio_play_in_place(Channel channel, const uint8_t* ogg, size_t size, const std::string& name, bool loop,\n"
      "                         float gain);\n"
      "bool audio_play(Channel channel, std::vector<uint8_t> ogg, const std::string& name, bool loop,\n"))
edit("src/core/audio.cpp",
     ("bool audio_play(Channel channel, std::vector<uint8_t> ogg, const std::string& name, bool loop,\n                float gain) {\n",
      """bool audio_play_in_place(Channel channel, const uint8_t* ogg, size_t size, const std::string& name, bool loop,
                         float gain) {
#if !defined(TL_HAVE_VORBIS)
    (void)channel, (void)ogg, (void)size, (void)name, (void)loop, (void)gain;
    return false;
#else
    if (!g_ready || ogg == nullptr || size == 0) return false;
    auto track = std::make_unique<Track>();
    track->name = name;
    track->loop = loop;
    track->gain = gain;
    int error = 0;
    track->vorbis = stb_vorbis_open_memory(ogg, static_cast<int>(size), &error, nullptr);
    if (track->vorbis == nullptr) {
        TL_LOG_WARN("audio: could not decode '%s' (stb_vorbis error %d)", name.c_str(), error);
        return false;
    }
    const stb_vorbis_info info = stb_vorbis_get_info(track->vorbis);
    track->source_rate = static_cast<int>(info.sample_rate) > 0 ? static_cast<int>(info.sample_rate) : 44100;
    track->source.resize(kSourceCapacity * 2);
    Mixer& m = mixer();
    {
        const std::lock_guard<std::mutex> guard(m.lock);
        std::unique_ptr<Track>& slot = m.tracks[static_cast<size_t>(channel)];
        close_track(slot);
        slot = std::move(track);
    }
    TL_LOG_INFO("audio: music '%s' (%u Hz, %d ch, %s, in its own room)", name.c_str(), info.sample_rate,
                info.channels, loop ? "looping" : "one shot");
    return true;
#endif
}

bool audio_play(Channel channel, std::vector<uint8_t> ogg, const std::string& name, bool loop,
                float gain) {
"""))
edit("src/render/renderer_sound.cpp",
     ("struct MusicLoading {\n    std::mutex lock; ", "struct MusicLoading {\n    std::mutex reading;   ///< one track at a time into the tracks' room\n    std::mutex lock; "),
     ("void load_music(const std::string& full, const std::string& relative, bool loop) {\n", """/// PS Vita: the tracks' room, taken once and never given back. The longest is 13.2 MB.
constexpr size_t kMusicRoom = 13824 * 1024;
uint8_t* music_room() {
#if defined(TL_PLATFORM_VITA)
    static uint8_t* const room = static_cast<uint8_t*>(vglAlloc(kMusicRoom, 2));  // VGL_MEM_PHYCONT
#else
    static uint8_t* const room = static_cast<uint8_t*>(std::malloc(kMusicRoom));
#endif
    return room;
}

/// `full` into the tracks' room and played from there; false when it does not fit (or there is none).
bool play_from_room(uint8_t* room, const std::string& full, const std::string& relative, bool loop,
                    unsigned request, MusicLoading& loading) {
    if (room == nullptr) return false;
    std::FILE* file = std::fopen(full.c_str(), "rb");
    if (file == nullptr) return false;
    std::fseek(file, 0, SEEK_END);
    const long size = std::ftell(file);
    std::fseek(file, 0, SEEK_SET);
    if (size <= 0 || static_cast<size_t>(size) > kMusicRoom) {
        std::fclose(file);
        return false;
    }
    {
        const std::lock_guard<std::mutex> hold(loading.lock);
        if (loading.wanted != request) {
            std::fclose(file);
            return true;
        }
        tl::core::audio_stop(tl::core::Channel::Music);  // what plays reads from the room
    }
    const size_t got = std::fread(room, 1, static_cast<size_t>(size), file);
    std::fclose(file);
    const std::lock_guard<std::mutex> hold(loading.lock);
    if (loading.wanted != request) return true;
    if (got == static_cast<size_t>(size)) {
        tl::core::audio_play_in_place(tl::core::Channel::Music, room, got, relative, loop, 1.0f);
    }
    loading.under_way = false;
    return true;
}

void load_music(const std::string& full, const std::string& relative, bool loop) {
    uint8_t* const room = music_room();  // taken on the game's thread, as vitaGL's memory is
"""),
     ("    std::thread([full, relative, loop, request, &loading] {\n        std::vector<uint8_t> bytes = read_file(full);\n",
      """    std::thread([room, full, relative, loop, request, &loading] {
        const std::lock_guard<std::mutex> alone(loading.reading);
        if (play_from_room(room, full, relative, loop, request, loading)) return;
        std::vector<uint8_t> bytes;
        try {
            bytes = read_file(full);
        } catch (const std::bad_alloc&) {
            TL_LOG_WARN("music: no memory for '%s'", full.c_str());
        }
"""),
     ("/// PORT: the track on its way from the card", "#if defined(TL_PLATFORM_VITA)\n}  // namespace\nextern \"C\" void* vglAlloc(uint32_t size, int type);\nnamespace {\n#endif\n/// PORT: the track on its way from the card"))
print("sounds: read by a thread")
