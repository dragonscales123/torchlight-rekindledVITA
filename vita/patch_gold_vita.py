#!/usr/bin/env python3
"""Two rows of the Pause Menu: a cheat, 10,000 gold a press, and a save where one stands (floor and place come back on
Continue). They have the Exit to Title button and the unused one below; Exit to Title is on the last one. Run after
patch_camera_vita.py; safe to re-run.

usage: patch_gold_vita.py <checkout>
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
     ('inline constexpr int kPortFunctionCamera = -4;\n',
      'inline constexpr int kPortFunctionCamera = -4;\n/// PS Vita: the gold cheat, and a save where one stands.\ninline constexpr int kPortFunctionGold = -5;\ninline constexpr int kPortFunctionSave = -6;\n'),
     ('    bool next_camera = false;     ///< `kPortFunctionCamera`; the menu stays\n',
      '    bool next_camera = false;     ///< `kPortFunctionCamera`; the menu stays\n    bool give_gold = false;       ///< `kPortFunctionGold`; the menu stays\n    bool save_game = false;       ///< `kPortFunctionSave`; the menu stays\n'))
edit("src/core/settings_menu.cpp",
     ('    {"ExitToTitle", 5, kLayoutFunctionExitGame, true},\n    {"UnlockFullGame", 6, -1, false},\n    {"invitefriend", 7, -1, false},\n',
      '#if defined(TL_PLATFORM_VITA)\n    {"ExitToTitle", 5, kPortFunctionGold, true},\n    {"UnlockFullGame", 6, kPortFunctionSave, true},\n    {"invitefriend", 7, kLayoutFunctionExitGame, true},\n#else\n    {"ExitToTitle", 5, kLayoutFunctionExitGame, true},\n    {"UnlockFullGame", 6, -1, false},\n    {"invitefriend", 7, -1, false},\n#endif\n'),
     ('    } else if (function == kPortFunctionCamera) {\n',
      '    } else if (function == kPortFunctionGold) {\n        click.handled = true;\n        click.give_gold = true;\n    } else if (function == kPortFunctionSave) {\n        click.handled = true;\n        click.save_game = true;\n    } else if (function == kPortFunctionCamera) {\n'))
edit("src/render/layout_screen.h",
     ('    void set_caption(const std::string& widget, const std::string& text);\n',
      '    void set_caption(const std::string& widget, const std::string& text);\n    /// PORT: of the text inside a window, where two texts have one name.\n    void set_caption_in(const std::string& window, const std::string& text);\n'))
edit("src/render/layout_screen.cpp",
     ('void LayoutScreen::set_text_colour(const std::string& widget, const Ogre::ColourValue& colour) {\n',
      'void LayoutScreen::set_caption_in(const std::string& window, const std::string& text) {\n    const int i = find_widget(window);\n    if (i < 0) return;\n    for (Node& node : nodes_) {\n        if (node.parent == i && !node.caption.empty()) node.caption = text;\n    }\n}\n\nvoid LayoutScreen::set_text_colour(const std::string& widget, const Ogre::ColourValue& colour) {\n'))
edit("src/render/renderer_impl.h",
     ('    bool quit_requested = false;\n',
      "    bool quit_requested = false;\n    std::string pause_save_caption;  ///< PS Vita: the Pause Menu's save, or how the last one went\n"))
edit("src/render/renderer_options.cpp",
     ('game_settings().fast_effects ? "Effects: Fast" : "Effects: Full");\n',
      'game_settings().fast_effects ? "Effects: Fast" : "Effects: Full");\n#if defined(TL_PLATFORM_VITA)\n    pause_screen.set_caption("Text1_clone309647", "Gold +10k (" + std::to_string(player_inventory.gold()) + ")");\n    pause_screen.set_caption("Text1_clone308481", pause_save_caption);\n    pause_screen.set_caption_in("invitefriend", "Exit to Title");\n#endif\n'),
     ('    pause_menu.open = true;\n    pause_stick_held = true;\n',
      '    pause_menu.open = true;\n    pause_save_caption = "Save Game";\n    pause_stick_held = true;\n'),
     ('    if (click.next_camera) {\n', """    if (click.save_game) {
        // As on the way to the background: not in a scene, whose script would not go on after a load.
        const bool scene = hud.letterboxed() || quest_dialog.visible() || script_dialog_open() || cinematic_open;
        const bool saved = !scene && config.save_path != nullptr && save_character(*config.save_path, false);
        pause_save_caption = saved ? "Game Saved" : "Can't Save Now";
        TL_LOG_INFO("pause menu: save, %s", saved ? "done" : scene ? "not in a scene" : "not done");
        play_ui(tl::core::InterfaceSound::Navigate);
        refresh_pause_menu();
        return;
    }
    if (click.give_gold) {
        player_inventory.give_gold(10000);
        TL_LOG_INFO("pause menu: the gold cheat, %d now", player_inventory.gold());
        play_ui(tl::core::InterfaceSound::GoldPickup);
        refresh_pause_menu();
        return;
    }
    if (click.next_camera) {
"""))
print("gold, save: rows of the Pause Menu")
