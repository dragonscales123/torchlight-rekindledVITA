#!/usr/bin/env python3
"""Questions about the whole level that each of its scripts (some 170 on the mines' sixth floor) was asked for, once for every
script or every character, every frame: is it paused, may the player act, where does the camera look, who listens, who has
pets. Most often nobody: counted, or kept, instead. Run after patch_cores_vita.py; safe to re-run.
TL_FLOOR_CHECK=1 asks the old way as well and logs any difference.

usage: patch_scripts_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new, *count in pairs:
        if new in s: continue
        n = count[0] if count else 1
        if s.count(old) != n: sys.exit(f"{path}: expected {n} match(es), got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

# 1. A member that knows how many of all the scripts hold something else than its usual value.
edit("src/core/script.h",
     ("    bool modal_open_ = false;\n", "    TlHeld<bool, false, 0> modal_open_;\n"),
     ("    int64_t camera_holder_ = 0;\n", "    TlHeld<int64_t, 0, 1> camera_holder_;\n"),
     ("    bool player_enabled_ = true;\n", "    TlHeld<bool, true, 2> player_enabled_;\n"),
     ("    int64_t player_path_ = 0;\n", "    TlHeld<int64_t, 0, 3> player_path_;\n"),
     ("    bool showing_ = false;\n", "    TlHeld<bool, false, 4> showing_;\n"),
     ("    std::vector<int64_t> mastered_;\n", """    std::vector<int64_t> mastered_;
    /// PORT: goes up when a machine's listeners or its list of pets change.
    static unsigned& listeners_changed() {
        static unsigned count = 0;
        return count;
    }
    static unsigned& mastered_changed() {
        static unsigned count = 0;
        return count;
    }
    /// PORT: the level's machines that ever had a pet, in the level's order.
    std::vector<LevelScript*> machines_with_pets() const;
"""))
p = root / "src/core/script.h"; s = p.read_bytes().decode("utf-8")
if "struct TlHeld" not in s:
    nl = "\r\n" if "\r\n" in s else "\n"
    at = s.index("class LevelScript {"); at = s.rindex(nl + nl, 0, at) + 2 * len(nl)
    s = s[:at] + """/// PORT: a value, and how many of its kind hold another than `Usual`.
template <typename T, T Usual, int Kind>
struct TlHeld {
    TlHeld() = default;
    TlHeld(const TlHeld& other) { *this = other.value_; }
    TlHeld& operator=(const TlHeld& other) { return *this = other.value_; }
    TlHeld& operator=(T value) {
        held() += static_cast<int>(value != Usual) - static_cast<int>(value_ != Usual);
        value_ = value;
        return *this;
    }
    ~TlHeld() { *this = Usual; }
    operator T() const { return value_; }
    static int& held() {
        static int count = 0;
        return count;
    }

private:
    T value_ = Usual;
};

""".replace("\n", nl) + s[at:]
    p.write_bytes(s.encode("utf-8"))

edit("src/core/script.cpp",
     ("bool LevelScript::level_paused() const {\n", "bool LevelScript::level_paused() const {\n    if (decltype(modal_open_)::held() == 0 && decltype(showing_)::held() == 0) return false;\n"),
     ("bool LevelScript::level_player_enabled() const {\n", "bool LevelScript::level_player_enabled() const {\n    if (decltype(player_enabled_)::held() == 0) return true;\n"),
     ("    for (const LevelScript* machine : level_machines()) {\n        if (machine->player_path_ != 0 && player_moving_) return true;\n",
      "    if (decltype(player_path_)::held() == 0) return false;\n    for (const LevelScript* machine : level_machines()) {\n        if (machine->player_path_ != 0 && player_moving_) return true;\n"),
     ("bool LevelScript::level_camera_taken() const {\n", "bool LevelScript::level_camera_taken() const {\n    if (decltype(camera_holder_)::held() == 0) return false;\n"),
     ("Vec3 LevelScript::level_camera_look_at() const {\n", "Vec3 LevelScript::level_camera_look_at() const {\n    if (decltype(camera_holder_)::held() == 0) return camera_look_at_;\n"),
     # 2. The listeners of the whole level: gathered again when one comes or goes.
     ("        *queued = waiting.back();\n        waiting.pop_back();\n    }\n    if (std::find(character_listeners_",
      "        *queued = waiting.back();\n        waiting.pop_back();\n        ++listeners_changed();\n    }\n    if (std::find(character_listeners_"),
     ("    character_listeners_.insert(character_listeners_.begin(), id);\n", "    ++listeners_changed();\n    character_listeners_.insert(character_listeners_.begin(), id);\n"),
     ("    if (std::find(waiting.begin(), waiting.end(), id) != waiting.end()) return;\n    waiting.push_back(id);\n",
      "    if (std::find(waiting.begin(), waiting.end(), id) != waiting.end()) return;\n    waiting.push_back(id);\n    ++listeners_changed();\n"),
     ("void LevelScript::flush_character_update_listeners() {\n", "void LevelScript::flush_character_update_listeners() {\n    if (character_listener_removals_.empty()) return;\n    ++listeners_changed();\n"),
     ("    character_listeners_.clear();\n", "    character_listeners_.clear();\n    ++listeners_changed();\n"),
     ("    std::vector<std::tuple<uint64_t, LevelScript*, int64_t>> all;\n", """    struct Kept {
        unsigned changed = 0;
        const void* level = nullptr;
        size_t machines = 0;
        std::vector<std::pair<LevelScript*, int64_t>> list;
    };
    static Kept kept;
    static const bool check = std::getenv("TL_FLOOR_CHECK") != nullptr;
    const bool same = level_ != nullptr && !level_->empty() && kept.level == level_ && kept.machines == level_->size() &&
                      kept.changed == listeners_changed();
    if (same && !check) return kept.list;
    std::vector<std::tuple<uint64_t, LevelScript*, int64_t>> all;
"""),
     ("    for (const auto& entry : all) out.emplace_back(std::get<1>(entry), std::get<2>(entry));\n    return out;\n",
      """    for (const auto& entry : all) out.emplace_back(std::get<1>(entry), std::get<2>(entry));
    if (same && out != kept.list) TL_LOG_ERROR("floor check: the level's listeners differ");
    kept.level = level_;
    kept.machines = level_ != nullptr ? level_->size() : 0;
    kept.changed = listeners_changed();
    kept.list = out;
    return out;
"""))
# 3. Pets put on and taken off the avoidance map with their master: looked for in the scripts that have any.
edit("src/core/script_units.cpp",
     ("    if (std::find(mastered_.begin(), mastered_.end(), id) == mastered_.end())\n        mastered_.push_back(id);\n",
      "    if (std::find(mastered_.begin(), mastered_.end(), id) == mastered_.end()) {\n        mastered_.push_back(id);\n        ++mastered_changed();\n    }\n"),
     ("        // The console's list (`+0x5ac`) with its dead dropped.\n        for (LevelScript* machine : level_machines()) {\n",
      "        // The console's list (`+0x5ac`) with its dead dropped.\n        for (LevelScript* machine : machines_with_pets()) {\n"),
     ("    if (c.on_grid) {\n        for (LevelScript* machine : level_machines()) {\n            for (int64_t id : machine->pets_of(this, c.node)) {\n",
      "    if (c.on_grid) {\n        for (LevelScript* machine : machines_with_pets()) {\n            for (int64_t id : machine->pets_of(this, c.node)) {\n"),
     ("// `CCharacter::addToAvoidanceMap`: a character neither\n", """std::vector<LevelScript*> LevelScript::machines_with_pets() const {
    struct Kept {
        unsigned pets = 0, characters = 0;
        const void* level = nullptr;
        size_t machines = 0;
        std::vector<LevelScript*> list;
    };
    static Kept kept;
    static const bool check = std::getenv("TL_FLOOR_CHECK") != nullptr;
    const bool same = level_ != nullptr && !level_->empty() && kept.level == level_ && kept.machines == level_->size() &&
                      kept.pets == mastered_changed() && kept.characters == characters_changed();
    if (same && !check) return kept.list;
    std::vector<LevelScript*> out;
    for (LevelScript* machine : level_machines())
        if (!machine->mastered_.empty()) out.push_back(machine);
    if (same && out != kept.list) TL_LOG_ERROR("floor check: the machines with pets differ");
    kept.level = level_;
    kept.machines = level_ != nullptr ? level_->size() : 0;
    kept.pets = mastered_changed();
    kept.characters = characters_changed();
    kept.list = out;
    return out;
}

// `CCharacter::addToAvoidanceMap`: a character neither
"""))
for f in ("src/core/script.cpp", "src/core/script_units.cpp"):
    p = root / f; s = p.read_bytes().decode("utf-8")
    if "#include <cstdlib>" not in s:
        at = s.index("#include <"); s = s[:at] + "#include <cstdlib>" + ("\r\n" if "\r\n" in s else "\n") + s[at:]; p.write_bytes(s.encode("utf-8"))
print("scripts: ok")
