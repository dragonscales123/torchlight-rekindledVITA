#!/usr/bin/env python3
"""Work that stopped the game for up to a second: long sounds decoded whole, music read whole, the hero's attacks loaded
at his first swing. Run after the other patchers; safe to re-run.

usage: patch_freezes_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path; s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != p.read_text(encoding="utf-8"): p.write_text(s, encoding="utf-8")

# 1. Voices and ambient loops: playable at once, decoded ahead of the mixer by a thread.
edit("src/core/audio.h",
     ("#include <cstdint>\n", "#include <atomic>\n#include <cstdint>\n"),
     ("    int rate = 44100;\n    size_t frames = 0;\n};\n", """    int rate = 44100;
    size_t frames = 0;
    /// How many frames can be heard yet (audio_decode_ogg_later()); what is not there is silence.
    std::atomic<size_t> decoded{SIZE_MAX};
};
"""),
     ("SamplePtr audio_decode_ogg(const std::vector<uint8_t>& ogg, const std::string& name);\n",
      """SamplePtr audio_decode_ogg(const std::vector<uint8_t>& ogg, const std::string& name);

/// The same, but back as soon as its length is known: a thread decodes it, some thirty times faster
/// than it plays, while a voice may already be playing it. 25 s of speech took 0.85 s on the Vita.
SamplePtr audio_decode_ogg_later(std::vector<uint8_t> ogg, const std::string& name);
"""))
edit("src/core/audio.cpp",
     ("#include <atomic>\n#include <cmath>\n#include <cstring>\n#include <memory>\n#include <mutex>\n",
      "#include <atomic>\n#include <cmath>\n#include <condition_variable>\n#include <cstring>\n#include <deque>\n#include <memory>\n#include <mutex>\n"),
     ("#if defined(TL_HAVE_VORBIS)\n// stb_vorbis is a C file", "#if defined(TL_PLATFORM_VITA)\n#include <psp2/kernel/threadmgr.h>\n#endif\n\n#if defined(TL_HAVE_VORBIS)\n// stb_vorbis is a C file"),
     ("typedef struct {\n    unsigned int sample_rate;\n", "unsigned int stb_vorbis_stream_length_in_samples(struct stb_vorbis* f);\ntypedef struct {\n    unsigned int sample_rate;\n"),
     ("        const float t = static_cast<float>(cursor - static_cast<double>(index));\n",
      "        if (index + 1 >= ready) {  // not decoded yet\n            cursor += ratio;\n            continue;\n        }\n"
      "        const float t = static_cast<float>(cursor - static_cast<double>(index));\n"),
     ("    constexpr float kToFloat = 1.0f / 32768.0f;\n\n    for (size_t produced",
      "    constexpr float kToFloat = 1.0f / 32768.0f;\n    const size_t ready = sample.decoded.load(std::memory_order_acquire);\n\n    for (size_t produced"),
     ("SamplePtr audio_decode_ogg(const std::vector<uint8_t>& ogg, const std::string& name) {\n", """#if defined(TL_HAVE_VORBIS)
namespace {

/// One thread for every sound under way, a stretch of each in turn, so that a voice does not wait
/// for a long ambient loop to be done.
class LateDecoder {
public:
    struct Work {
        std::vector<uint8_t> ogg;  ///< what `vorbis` reads from
        stb_vorbis* vorbis = nullptr;
        std::shared_ptr<Sample> sample;
        size_t done = 0;
    };
    void add(Work work) {
        {
            const std::lock_guard<std::mutex> hold(lock_);
            if (!started_) std::thread([this] { run(); }).detach();
            started_ = true;
            work_.push_front(std::move(work));  // the newest is the one about to be heard
        }
        wake_.notify_one();
    }

private:
    void run() {
#if defined(TL_PLATFORM_VITA)
        // Beside the mixer, and below everything a frame waits for.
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
            bool more = true;
            const size_t stretch = std::min(sample.frames, work.done + static_cast<size_t>(sample.rate));
            while (more && work.done < stretch) {
                short* into[1] = {sample.samples.data() + work.done};
                const int got = stb_vorbis_get_samples_short(
                    work.vorbis, 1, into, static_cast<int>(std::min<size_t>(4096, sample.frames - work.done)));
                more = got > 0;
                if (more) work.done += static_cast<size_t>(got);
                sample.decoded.store(work.done, std::memory_order_release);
            }
            if (more && work.done < sample.frames && work.sample.use_count() > 1) {
                const std::lock_guard<std::mutex> hold(lock_);
                work_.push_back(std::move(work));
                continue;
            }
            stb_vorbis_close(work.vorbis);
            sample.decoded.store(SIZE_MAX, std::memory_order_release);  // the rest, if any, is silence
        }
    }

    std::mutex lock_;
    std::condition_variable wake_;
    std::deque<Work> work_;
    bool started_ = false;
};

LateDecoder& late_decoder() {
    static LateDecoder* const decoder = new LateDecoder;  // its thread outlives everything
    return *decoder;
}

}  // namespace
#endif

SamplePtr audio_decode_ogg_later(std::vector<uint8_t> ogg, const std::string& name) {
#if !defined(TL_HAVE_VORBIS)
    (void)ogg;
    (void)name;
    return nullptr;
#else
    if (ogg.empty()) return nullptr;
    LateDecoder::Work work;
    work.ogg = std::move(ogg);
    int error = 0;
    work.vorbis = stb_vorbis_open_memory(work.ogg.data(), static_cast<int>(work.ogg.size()), &error, nullptr);
    if (work.vorbis == nullptr) {
        TL_LOG_WARN("audio: could not decode '%s' (stb_vorbis error %d)", name.c_str(), error);
        return nullptr;
    }
    const stb_vorbis_info info = stb_vorbis_get_info(work.vorbis);
    const int rate = info.sample_rate > 0 ? static_cast<int>(info.sample_rate) : 44100;
    const size_t frames = stb_vorbis_stream_length_in_samples(work.vorbis);
    // A length the file does not tell, a short sound, or too long a one: as before.
    if (frames < static_cast<size_t>(rate) / 4 ||
        static_cast<float>(frames) >= kMaxVoiceSeconds * static_cast<float>(rate)) {
        stb_vorbis_close(work.vorbis);
        return audio_decode_ogg(work.ogg, name);
    }
    work.sample = std::make_shared<Sample>();
    work.sample->channels = 1;
    work.sample->rate = rate;
    work.sample->frames = frames;
    work.sample->samples.assign(frames, 0);
    work.sample->decoded.store(0, std::memory_order_release);
    const SamplePtr sample = work.sample;
    late_decoder().add(std::move(work));
    return sample;
#endif
}

SamplePtr audio_decode_ogg(const std::vector<uint8_t>& ogg, const std::string& name) {
"""))
edit("src/core/world_sound.cpp",
     ("        const std::vector<uint8_t> bytes = read_resource(resolved);\n        if (!bytes.empty()) {\n            // A quarter",
      "        std::vector<uint8_t> bytes = read_resource(resolved);\n        if (!bytes.empty()) {\n            // A quarter"),
     ("                decoded = tl::core::audio_decode_ogg(bytes, archive_path);\n",
      "                decoded = tl::core::audio_decode_ogg_later(std::move(bytes), archive_path);\n"))

# 2. Music: read by a thread; the track before it plays on until then.
if "kMusicRoom" not in (root / "src/render/renderer_sound.cpp").read_text(encoding="utf-8"):  # else patch_sounds_vita.py has been through it
  edit("src/render/renderer_sound.cpp",
     ("""    return read_file(music_file(config, relative));
}
}  // namespace
""", """    return read_file(music_file(config, relative));
}

/// PORT: the track on its way from the card (the town's is 7.7 MB, 0.65 s on the Vita).
struct MusicLoading {
    std::mutex lock;      ///< held over "is it still wanted" and the start or stop that follows
    unsigned wanted = 0;  ///< the newest request
    std::atomic<bool> under_way{false};
};
MusicLoading& music_loading() {
    static MusicLoading* const loading = new MusicLoading;  // a reader may outlive the renderer
    return *loading;
}

void stop_music() {
    MusicLoading& loading = music_loading();
    const std::lock_guard<std::mutex> hold(loading.lock);
    ++loading.wanted;
    loading.under_way = false;
    tl::core::audio_stop(tl::core::Channel::Music);
}

void load_music(const std::string& full, const std::string& relative, bool loop) {
    MusicLoading& loading = music_loading();
    unsigned request;
    {
        const std::lock_guard<std::mutex> hold(loading.lock);
        request = ++loading.wanted;
        loading.under_way = true;
    }
    std::thread([full, relative, loop, request, &loading] {
        std::vector<uint8_t> bytes = read_file(full);
        const std::lock_guard<std::mutex> hold(loading.lock);
        if (loading.wanted != request) return;
        if (!bytes.empty()) {
            tl::core::audio_play(tl::core::Channel::Music, std::move(bytes), relative, loop, 1.0f);
        }
        loading.under_way = false;
    }).detach();
}

/// A track's length from the two ends of its file.
float music_seconds(const std::string& full) {
    static std::map<std::string, float> known;
    const auto found = known.find(full);
    if (found != known.end()) return found->second;
    float seconds = 0.0f;
    if (std::FILE* file = std::fopen(full.c_str(), "rb")) {
        std::vector<uint8_t> head(8192), tail(131072);
        head.resize(std::fread(head.data(), 1, head.size(), file));
        std::fseek(file, 0, SEEK_END);
        const long size = std::ftell(file);
        std::fseek(file, std::max(0L, size - static_cast<long>(tail.size())), SEEK_SET);
        tail.resize(std::fread(tail.data(), 1, tail.size(), file));
        std::fclose(file);
        uint32_t rate = 0;
        for (size_t at = 0; at + 16 <= head.size() && rate == 0; ++at) {
            if (std::memcmp(head.data() + at, "\\x01vorbis", 7) == 0) {
                for (int i = 0; i < 4; ++i) rate |= static_cast<uint32_t>(head[at + 12 + i]) << (8 * i);
            }
        }
        for (size_t at = tail.size() < 27 ? 0 : tail.size() - 27 + 1; at-- > 0 && rate != 0;) {
            if (std::memcmp(tail.data() + at, "OggS", 4) != 0) continue;
            uint64_t granule = 0;
            for (int i = 0; i < 8; ++i) granule |= static_cast<uint64_t>(tail[at + 6 + i]) << (8 * i);
            if (static_cast<int64_t>(granule) < 0) continue;
            seconds = static_cast<float>(granule) / static_cast<float>(rate);
            break;
        }
    }
    known.emplace(full, seconds);
    return seconds;
}
}  // namespace
"""),
     ("        if (!silent && !tl::core::audio_is_channel_playing(tl::core::Channel::Music)) {\n",
      "        if (!silent && !music_loading().under_way &&\n            !tl::core::audio_is_channel_playing(tl::core::Channel::Music)) {\n"),
     ("        if (loops) return 0.0f;\n        const std::vector<uint8_t> bytes",
      "        if (loops) return 0.0f;\n        if (!renderer_detail::mod_has_file(music_tail(relative))) {\n"
      "            const float seconds = music_seconds(music_file(config, relative));\n            if (seconds > 0.0f) return seconds;\n        }\n"
      "        const std::vector<uint8_t> bytes"),
     ("        if (!silent) tl::core::audio_stop(tl::core::Channel::Music);\n", "        if (!silent) stop_music();\n"),
     ("    std::vector<uint8_t> bytes = music_bytes(config, relative);\n    if (bytes.empty()) {\n        // Not an error",
      """    if (!renderer_detail::mod_has_file(music_tail(relative)) && is_file(full)) {
        TL_LOG_INFO("music: %s (%s)", full.c_str(), loop ? "looping" : "once");
        load_music(full, relative, loop);
        music_track = relative;
        return true;
    }

    std::vector<uint8_t> bytes = music_bytes(config, relative);
    if (bytes.empty()) {
        // Not an error"""))
p = root / "src/render/renderer_sound.cpp"; s = p.read_text(encoding="utf-8")
if "#include <condition_variable>  // music" not in s and "#include <atomic>  // music" not in s:
    at = s.index("\nnamespace tl::render {")
    p.write_text(s[:at] + "\n#include <atomic>  // music on its way\n#include <cstdio>\n#include <cstring>\n#include <map>\n#include <mutex>\n#include <thread>\n" + s[at:], encoding="utf-8")

# 3. The hero's animations, read at his first swing (0.24 s): behind the loading screen.
edit("src/render/renderer_diagnostics.cpp",
     ("            self->ensure_effect_data();\n            self->ensure_sound_index();\n",
      "            self->ensure_effect_data();\n            self->ensure_sound_index();\n            self->build_player_catalog();\n"))

# 5. The character's picture (bag, stash, shops) has a light of its own. OGRE's shader generator then counted two lights
# for the whole scheme and wrote every material's shaders again (301 techniques: 2.0 s on the Vita at the first menu of a
# session), and the town drew with the longer two-light shaders from then on. A scheme of the picture's own instead.
edit("src/render/renderer_impl.h",
     ("class ShaderResolver : public Ogre::MaterialManager::Listener {\n",
      """class ShaderResolver : public Ogre::MaterialManager::Listener {
public:
#if defined(TL_PLATFORM_VITA)
    /// The scheme of the character's picture in the menus: its second light is no one else's.
    static constexpr const char* kPictureScheme = "tl/picture";
#endif
"""))
edit("src/render/renderer.cpp",
     ("""    shader_resolver = std::make_unique<ShaderResolver>(shader_generator, &gpu_skinning);
""", """#if defined(TL_PLATFORM_VITA)
    {
        shader_generator->createScheme(ShaderResolver::kPictureScheme);
        Ogre::RTShader::RenderState* state =
            shader_generator->getRenderState(ShaderResolver::kPictureScheme);
        if (auto* fog = state->getSubRenderState("FFP_Fog")) {
            fog->setParameter("calc_mode", "per_pixel");
        }
        if (auto* per_pixel = state->getSubRenderState("SGX_PerPixelLighting")) {
            state->removeSubRenderState(per_pixel);
            state->addTemplateSubRenderState(
                shader_generator->createSubRenderState("FFP_Lighting"));
        }
    }
#endif

    shader_resolver = std::make_unique<ShaderResolver>(shader_generator, &gpu_skinning);
"""))
edit("src/render/renderer_screens.cpp",
     ("""    apply_scheme(vp);
    vp->setClearEveryFrame(true);
    vp->setBackgroundColour(Ogre::ColourValue(0.05f""", """    apply_scheme(vp);
#if defined(TL_PLATFORM_VITA)
    vp->setMaterialScheme(ShaderResolver::kPictureScheme);
#endif
    vp->setClearEveryFrame(true);
    vp->setBackgroundColour(Ogre::ColourValue(0.05f"""))
edit("src/render/renderer_diagnostics.cpp",
     ("""        const unsigned long long t1 = ogre_tl_hitch_now();
        const_cast<Renderer::Impl*>(this)->save_shader_cache();
""", """#if defined(TL_PLATFORM_VITA)
        // The menus' own art.
        {
            materials.setActiveScheme(Ogre::MSN_SHADERGEN);
            std::vector<Ogre::MaterialPtr> art;
            auto all = materials.getResourceIterator();
            while (all.hasMoreElements()) {
                auto material = std::static_pointer_cast<Ogre::Material>(all.getNext());
                if (material->getName().compare(0, 7, "tl/inv/") == 0 || material->getName().compare(0, 6, "Fonts/") == 0)
                    art.push_back(material);
            }
            for (const Ogre::MaterialPtr& material : art) warm(material, nullptr);
            TL_LOG_INFO("shader warm-up: %u materials of the menus",
                        static_cast<unsigned>(art.size()));
            materials.setActiveScheme(old_scheme);
        }
#endif
        const unsigned long long t1 = ogre_tl_hitch_now();
        const_cast<Renderer::Impl*>(this)->save_shader_cache();
"""))

edit("src/render/renderer_world.cpp",
     ("""            m.automap.show();
        }
    }

    // Root's own timer""", """            m.automap.show();
        }
#if defined(TL_PLATFORM_VITA)
        // The character's picture, drawn once before the first frame: its texture, its copies of the hero
        // and their shaders. Not with the level's warm-up: his gear goes on after it, which makes his
        // materials anew.
        m.update_character_preview(0.0f);
#endif
    }

    // Root's own timer"""))

# 6. What a long frame was spent on, in the log (stderr goes nowhere on the Vita).
edit("src/core/world_diagnostics.cpp",
     ("#define TL_STUTTER(fmt, ...) std::fprintf(stderr, \"stutter:\" fmt \"\\n\", __VA_ARGS__)\n",
      "#if defined(TL_PLATFORM_VITA)\n#define TL_STUTTER(fmt, ...) TL_LOG_INFO(\"stutter:\" fmt, __VA_ARGS__)\n#else\n"
      "#define TL_STUTTER(fmt, ...) std::fprintf(stderr, \"stutter:\" fmt \"\\n\", __VA_ARGS__)\n#endif\n"))
# 7. The bag and its kin: every widget shown or hidden searched 1,273 nodes by name, then climbed from each of them to the
# root to see whom it touched; hundreds of times at each refresh (0.1 s or more). Names and children looked up instead.
edit("src/render/inventory_menu.h",
     ("    std::vector<Node> nodes_;\n", """    std::vector<Node> nodes_;

    /// PORT: the nodes by widget name, and each one's children, both in `nodes_`' order; made again
    /// when nodes have been added.
    struct NodeIndex {
        size_t size = 0;
        std::unordered_map<std::string, std::vector<int>> by_widget;
        std::vector<std::vector<int>> children;
    };
    mutable NodeIndex index_;
    const NodeIndex& node_index() const;
"""), ("#include <string>\n#include <vector>\n", "#include <string>\n#include <unordered_map>\n#include <vector>\n"))
edit("src/render/inventory_menu.cpp",
     ("    nodes_.clear();\n", "    nodes_.clear();\n    index_ = NodeIndex{};\n"),
     ("""    if (widget_name.empty()) return nullptr;
    for (Node& node : nodes_) {
        if (node.widget == widget_name) return &node;
    }
    return nullptr;
}
""", """    const int found = find_node_index_by_widget(widget_name);
    return found < 0 ? nullptr : &nodes_[static_cast<size_t>(found)];
}

const InventoryMenu::NodeIndex& InventoryMenu::node_index() const {
    if (index_.size == nodes_.size()) return index_;
    index_ = NodeIndex{};
    index_.size = nodes_.size();
    index_.children.resize(nodes_.size());
    for (size_t i = 0; i < nodes_.size(); ++i) {
        if (!nodes_[i].widget.empty()) index_.by_widget[nodes_[i].widget].push_back(static_cast<int>(i));
        const int parent = nodes_[i].parent;
        if (parent >= 0 && parent < static_cast<int>(nodes_.size()))
            index_.children[static_cast<size_t>(parent)].push_back(static_cast<int>(i));
    }
    return index_;
}
"""),
     ("""    for (size_t i = 0; i < nodes_.size(); ++i) {
        if (nodes_[i].widget == widget_name) return static_cast<int>(i);
    }
    return -1;
""", """    const auto& names = node_index().by_widget;
    const auto found = names.find(widget_name);
    return found == names.end() ? -1 : found->second.front();
"""),
     ("""    std::vector<int> children;
    for (size_t i = 0; i < nodes_.size(); ++i) {
        if (nodes_[i].parent != parent) continue;
        nodes_[i].runtime_hidden = visible ? nodes_[i].hidden : true;
        children.push_back(static_cast<int>(i));
    }
""", """    const std::vector<int>& children = node_index().children[static_cast<size_t>(parent)];
    for (const int child : children) {
        Node& n = nodes_[static_cast<size_t>(child)];
        n.runtime_hidden = visible ? n.hidden : true;
    }
"""),
     ("""    std::vector<int> target_indices;
    for (size_t i = 0; i < nodes_.size(); ++i) {
        if (nodes_[i].widget == widget_name) {
            target_indices.push_back(static_cast<int>(i));
            nodes_[i].runtime_hidden = !visible;
        }
    }
    refresh_node_visibility(target_indices);
""", """    const auto& names = node_index().by_widget;
    const auto found = names.find(widget_name);
    if (found == names.end()) return;
    for (const int index : found->second)
        nodes_[static_cast<size_t>(index)].runtime_hidden = !visible;
    refresh_node_visibility(found->second);
"""),
     ("""    for (size_t i = 0; i < nodes_.size(); ++i) {
        bool is_affected = false;
        int p = static_cast<int>(i);
        while (p >= 0 && p < static_cast<int>(nodes_.size())) {
            for (int t : target_indices) {
                if (p == t) {
                    is_affected = true;
                    break;
                }
            }
            if (is_affected) break;
            p = nodes_[p].parent;
        }
        if (!is_affected) continue;

        Node& n = nodes_[i];
""", """    // The targets and everything under them.
    const std::vector<std::vector<int>>& children = node_index().children;
    std::vector<int> affected(target_indices);
    for (size_t at = 0; at < affected.size(); ++at) {
        const size_t i = static_cast<size_t>(affected[at]);
        affected.insert(affected.end(), children[i].begin(), children[i].end());

        Node& n = nodes_[i];
"""))

# 8. Putting on armour took 0.43 s: the skin's images were decoded anew each time and converted a pixel at a time, and
# the textures of all seven pieces of a worn set loaded for the one that shows.
edit("src/render/renderer.cpp",
     ("""    if (path.empty() || !load_archive_image(path, image)) return {};
    if (Ogre::PixelUtil::isCompressed""", """    // The last few stay: a change of clothes changes one of them.
    struct Kept { std::string path; uint32_t width, height; std::vector<uint8_t> rgba; };
    static std::vector<Kept> kept;
    for (size_t i = 0; i < kept.size(); ++i) {
        if (kept[i].path != path) continue;
        std::rotate(kept.begin() + static_cast<std::ptrdiff_t>(i),
                    kept.begin() + static_cast<std::ptrdiff_t>(i) + 1, kept.end());
        width = kept.back().width;
        height = kept.back().height;
        return kept.back().rgba;
    }
    if (path.empty() || !load_archive_image(path, image)) return {};
    if (Ogre::PixelUtil::isCompressed"""),
     ("""    const Ogre::PixelBox into(width, height, 1, Ogre::PF_BYTE_RGBA, rgba.data());
    Ogre::PixelUtil::bulkPixelConversion(image.getPixelBox(), into);
    return rgba;
""", """    if (image.getFormat() == Ogre::PF_BYTE_RGB || image.getFormat() == Ogre::PF_BYTE_BGR) {
        const int red = image.getFormat() == Ogre::PF_BYTE_RGB ? 0 : 2;
        const uint8_t* from = image.getData();
        for (size_t i = 0; i < rgba.size(); i += 4, from += 3) {
            rgba[i] = from[red];
            rgba[i + 1] = from[1];
            rgba[i + 2] = from[2 - red];
            rgba[i + 3] = 0xff;
        }
    } else {
        const Ogre::PixelBox into(width, height, 1, Ogre::PF_BYTE_RGBA, rgba.data());
        Ogre::PixelUtil::bulkPixelConversion(image.getPixelBox(), into);
    }
    if (kept.size() >= 6) kept.erase(kept.begin());
    kept.push_back({path, width, height, rgba});
    return rgba;
"""),
     ("""    Ogre::PixelUtil::bulkPixelConversion(
        Ogre::PixelBox(width, height, 1, Ogre::PF_BYTE_RGBA, skin.data()), composite.getPixelBox());
""", """    uint8_t* into = composite.getData();
    for (size_t i = 0; i < skin.size(); i += 4, into += 3) {
        into[0] = skin[i];
        into[1] = skin[i + 1];
        into[2] = skin[i + 2];
    }
"""),
     ("""        Ogre::Entity* entity = path.empty() ? nullptr : attach_worn_mesh(path);
""", """        Ogre::SubEntity::tlLoadLater = true;  // cover() loads what shows
        Ogre::Entity* entity = path.empty() ? nullptr : attach_worn_mesh(path);
        Ogre::SubEntity::tlLoadLater = false;
"""),
     ("""    worn_signature = signature;

    auto resolve""", """    worn_signature = signature;
    Ogre::Timer* const clock = root->getTimer();
    const auto started = clock->getMicroseconds();

    auto resolve"""),
     ("""    // The pieces: the meshes of the last outfit go,""", """    const auto skinned = clock->getMicroseconds();

    // The pieces: the meshes of the last outfit go,"""),
     ("""    const auto drawn_list = [&](Ogre::Entity* entity) {
        std::string out;
""", """    TL_LOG_INFO("wardrobe: skin %.1f ms, pieces %.1f ms",
                static_cast<double>(skinned - started) * 0.001,
                static_cast<double>(clock->getMicroseconds() - skinned) * 0.001);
    const auto drawn_list = [&](Ogre::Entity* entity) {
        std::string out;
"""))

# 9. The first frames of a level: the animations of everyone who casts are read before it, and what its first two frames
# still make (shaders of what has just appeared, the first themes) is made under the loading picture.
edit("src/render/menu.h",
     ("    bool visible() const { return visible_; }\n", "    bool visible() const { return visible_; }\n"
      "    /// Over the HUD and everything else but the touch buttons, for the first frames of a level.\n"
      "    void on_top(bool on) { set_z_order(on ? 646 : kZOrder); }\n"))
edit("src/render/renderer_world.cpp",
     ("""    if (m.config.headless) return;
    m.loading.hide();
""", """    if (m.config.headless) return;
#if defined(TL_PLATFORM_VITA)
    // The first frames of a level are drawn under its loading picture.
    int covered = m.player_control && m.loading.visible() ? 3 : 0;
    if (covered > 0) {
        m.loading.on_top(true);
        const auto began = m.root->getTimer()->getMilliseconds();
        for (const Impl::MachineView& view : m.machines()) {
            for (const int64_t node : view.script->casting_units()) {
                if (auto* drawn = m.scene_unit_of(view.script, node)) (void)m.unit_catalog(drawn->mesh);
            }
        }
        for (const auto& unit : m.scene_units) {
            if (m.units_with_skills.count(unit.first) != 0) (void)m.unit_catalog(unit.second.mesh);
        }
        TL_LOG_INFO("under the loading picture: the casters' animations in %u ms, then two frames",
                    static_cast<unsigned>(m.root->getTimer()->getMilliseconds() - began));
    } else {
        m.loading.hide();
    }
#else
    m.loading.hide();
#endif
"""),
     ("""    while (!m.window->isClosed() && tl::core::should_keep_running() && !m.quit_requested) {
        tl::core::pump_events();
""", """    while (!m.window->isClosed() && tl::core::should_keep_running() && !m.quit_requested) {
        tl::core::pump_events();
#if defined(TL_PLATFORM_VITA)
        if (covered > 0 && --covered == 0) {
            m.loading.hide();
            m.loading.on_top(false);
        }
#endif
"""))
# 10. The animations of units with skills were read when the first tip was closed: by the units' names, not the level's
# list, which has them only once it runs.
edit("src/core/world_state.h",
     ("    std::multimap<std::string, SceneUnit> scene_units;\n", "    std::multimap<std::string, SceneUnit> scene_units;\n"
      "    /// PS Vita: the units found to hold skills (World::unit_skill_list()).\n    std::set<std::string> units_with_skills;\n"))
edit("src/core/world_unit_skills.cpp",
     ("    if (!out.empty()) {\n        std::string names;\n", "    if (!out.empty()) {\n        units_with_skills.insert(unit);\n        std::string names;\n"))
# 11. A monster that only a spawner releases (the lever's ambush in the mines: 0.56 s) was read as it came: its model,
# shaders, animations and sounds with the level's own, behind the loading picture.
edit("src/render/renderer_diagnostics.cpp",
     ("#include <OgreSubEntity.h>\n", "#include <OgreSkeletonManager.h>\n#include <OgreSubEntity.h>\n"),
     ("        const bool settle = std::getenv(\"TL_WQC_SETTLE_OFF\") == nullptr;\n", """        const bool settle = std::getenv("TL_WQC_SETTLE_OFF") == nullptr;
        // PS Vita: one of each monster that only the level's spawners release, out of sight.
        std::map<std::string, Ogre::Entity*> awaited;
        const unsigned long long awaited0 = ogre_tl_hitch_now();
        try {
            warm_self->ensure_monster_index();
            for (const Impl::MachineView& view : warm_self->machines()) {
                const auto spawners = view.script->unit_spawner_list();
                for (const auto& entry : *spawners) {
                    const std::string unit = lowered(entry.second->spec().resource);
                    if (awaited.size() >= 6 || lowered(entry.second->spec().group) != "monsters" ||
                        warm_self->monster_files.count(unit) == 0 || awaited.count(unit) != 0)
                        continue;
                    bool here = false;
                    for (const auto& placed : warm_self->scene_units) here = here || lowered(placed.first) == unit;
                    if (here) continue;
                    const std::string mesh = warm_self->unit_mesh_path(unit);
                    if (mesh.empty()) continue;
                    awaited[unit] = warm_self->view_spawn_unit_model(
                        unit, mesh, -4000000 - static_cast<int64_t>(awaited.size()),
                        tl::core::ogre::Vector3(0.0f, -5000.0f, 0.0f), tl::core::ogre::Quaternion::IDENTITY, 1.0f, false);
                    (void)warm_self->unit_catalog(mesh);
                    // The list its entrance is looked for in, and the entrances, which the model's own list leaves out.
                    (void)warm_self->animation_set_for(mesh);
                    const tl::core::UnitStats& stats = warm_self->stats_for_unit(unit);
                    (void)warm_self->manifest_for(stats.mesh);
                    if (stats.spawn_anim.empty()) continue;
                    const std::string dir = dir_of_asset(mesh);
                    for (const std::string& stem : archive_animation_stems_matching(dir, stats.spawn_anim)) {
                        const std::string path = archive_path_in_dir(stem + ".SKELETON", dir);
                        if (!path.empty()) Ogre::SkeletonManager::getSingleton().load(path, kGameGroup);
                    }
                }
            }
        } catch (const std::exception& e) {
            TL_LOG_WARN("level warm-up: a spawner's monster (%s)", e.what());
        }
        if (!awaited.empty())
            TL_LOG_INFO("level warm-up: %u monster(s) that spawners release, '%s' first, in %.0f ms",
                        static_cast<unsigned>(awaited.size()), awaited.begin()->first.c_str(),
                        static_cast<double>(ogre_tl_hitch_now() - awaited0) * 1e-6);
"""),
     ("                if (unit.entity != nullptr) monsters.insert(unit.entity);\n",
      "                if (unit.entity != nullptr) monsters.insert(unit.entity);\n"
      "        for (const auto& unit : awaited)\n            if (unit.second != nullptr) monsters.insert(unit.second);\n"),
     ("""                    seen.size() - made0);
""", """                    seen.size() - made0);
        {
            int64_t id = -4000000;
            for (const auto& unit : awaited)
                if (unit.second != nullptr) warm_self->destroy_spawned_unit(unit.second, 0);
            for (size_t i = 0; i < awaited.size(); ++i) warm_self->scripted_nodes.erase(id - static_cast<int64_t>(i));
        }
"""),
     ("                for (const auto& unit : owned.second) units.insert(unit.unit);\n",
      "                for (const auto& unit : owned.second) units.insert(unit.unit);\n"
      "            for (const auto& unit : awaited) units.insert(unit.first);\n"))
print("freezes: long sounds, music and the hero's animations out of the frame")
