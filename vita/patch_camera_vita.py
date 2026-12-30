#!/usr/bin/env python3
"""The engine's free camera (its FreeCamera mod) as a setting of the Pause Menu, on the slot of the debug menu's row:
fixed, free, or free with the turn the other way. Run after patch_draw_vita.py; safe to re-run.

usage: patch_camera_vita.py <checkout>
"""
import pathlib, sys
root = pathlib.Path(sys.argv[1])

def edit(path, *pairs):
    p = root / path
    b = p.read_bytes(); crlf = b"\r\n" in b; s = o = b.decode("utf-8").replace("\r\n", "\n")
    for old, new in pairs:
        if new in s: continue
        if s.count(old) != 1: sys.exit(f"{path}: expected one match, got {s.count(old)}: {old[:70]!r}")
        s = s.replace(old, new)
    if s != o: p.write_bytes((s.replace("\n", "\r\n") if crlf else s).encode("utf-8"))

edit("src/core/settings_menu.h",
     ("    bool show_blood = true;  ", "    int free_camera = 0;  ///< PS Vita: the Pause Menu's camera: 0 fixed, 1 free, 2 free, turning the other way\n    bool show_blood = true;  "),
     ("inline constexpr int kPortFunctionEffects = -3;\n", "inline constexpr int kPortFunctionEffects = -3;\n"
      "/// PS Vita: the camera's setting, on the Achievements slot.\ninline constexpr int kPortFunctionCamera = -4;\n"),
     ("    bool toggle_effects = false;  ///< `kPortFunctionEffects`; the menu stays\n",
      "    bool toggle_effects = false;  ///< `kPortFunctionEffects`; the menu stays\n"
      "    bool next_camera = false;     ///< `kPortFunctionCamera`; the menu stays\n"))
edit("src/core/settings_menu.cpp",
     ("    return text;\n}\n\n// PORT: the options read", "    return std::string(text) + \"FREE_CAMERA:\" + std::to_string(std::clamp(s.free_camera, 0, 2)) + \"\\n\";\n}\n\n// PORT: the options read"),
     ("        if (key == \"SOUNDVOLUME\")", "        if (key == \"FREE_CAMERA\") s.free_camera = std::clamp(static_cast<int>(number), 0, 2);\n        else if (key == \"SOUNDVOLUME\")"),
     ("    {\"Achievements\", 3, kPortFunctionDebugMenu, true},\n",
      "#if defined(TL_PLATFORM_VITA)\n    {\"Achievements\", 3, kPortFunctionCamera, true},\n#else\n    {\"Achievements\", 3, kPortFunctionDebugMenu, true},\n#endif\n"),
     ("    } else if (function == kPortFunctionEffects) {\n", "    } else if (function == kPortFunctionCamera) {\n        click.handled = true;\n"
      "        click.next_camera = true;\n    } else if (function == kPortFunctionEffects) {\n"))
edit("src/render/renderer_options.cpp",
     ("    for (int i = 0; i < tl::core::kOptionsRowCount; ++i) {\n        pause_screen.set_hover(", """#if defined(TL_PLATFORM_VITA)
    static constexpr const char* kCameras[] = {"Camera: Fixed", "Camera: Free", "Camera: Inverted"};
    pause_screen.set_caption(kAchievementsCaption, kCameras[std::clamp(game_settings().free_camera, 0, 2)]);
#endif
    for (int i = 0; i < tl::core::kOptionsRowCount; ++i) {
        pause_screen.set_hover("""),
     ("    if (click.toggle_effects) {\n", """    if (click.next_camera) {
        tl::core::GameSettings& settings = game_settings();
        settings.free_camera = (settings.free_camera + 1) % 3;
        if (!config.settings_path.empty()) {
            std::ofstream file(config.settings_path, std::ios::binary | std::ios::trunc);
            file << tl::core::write_game_settings(settings);
        }
        TL_LOG_INFO("pause menu: camera %d", settings.free_camera);
        play_ui(tl::core::InterfaceSound::Navigate);
        refresh_pause_menu();
        return;
    }
    if (click.toggle_effects) {
"""),
     ("#include <cmath>\n#include <fstream>\n", "#include <algorithm>\n#include <cmath>\n#include <fstream>\n"))
edit("src/render/touch_camera.h",
     ("    static bool enabled();\n", "    int choice = 0;  ///< `GameSettings::free_camera`\n    bool enabled() const;\n"))
edit("src/render/touch_camera.cpp",
     ("bool TouchCamera::enabled() { return tl::core::free_camera_mod_on(); }", "bool TouchCamera::enabled() const { return choice != 0 || tl::core::free_camera_mod_on(); }"),
     ("    orbit_input = on ? in.look_x : 0.0f;\n", "    orbit_input = on ? (choice == 2 ? -in.look_x : in.look_x) : 0.0f;\n"),
     ("    took_r3 = r3 && on && (orbit != 0.0f || pitch_adjust != 0.0f || zoomed);\n", """#if defined(TL_PLATFORM_VITA)
    // The corner of the screen is the map's as well: a zoom alone leaves it that.
    took_r3 = r3 && on && orbit != 0.0f;
#else
    took_r3 = r3 && on && (orbit != 0.0f || pitch_adjust != 0.0f || zoomed);
#endif
"""))
edit("src/render/renderer_player.cpp",
     ("    game_camera.touch.take(in, camera_blocked);\n", """    game_camera.touch.choice = game_settings().free_camera;
    game_camera.touch.take(in, camera_blocked);
    // A turn or a zoom, whichever the stick leans to.
    if (game_camera.touch.choice != 0) {
        if (std::fabs(in.look_x) >= std::fabs(in.zoom)) camera_zoom_input = 0.0f;
        else game_camera.touch.orbit_input = 0.0f;
    }
"""))
print("camera: a setting of the Pause Menu")
