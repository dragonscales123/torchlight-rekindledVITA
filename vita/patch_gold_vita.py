#!/usr/bin/env python3
"""A cheat in the Pause Menu: 10,000 gold a press. It has the old Exit to Title button; that one moves down to the unused
one below. Run after patch_camera_vita.py; safe to re-run.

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
     ("inline constexpr int kPortFunctionCamera = -4;\n",
      "inline constexpr int kPortFunctionCamera = -4;\n/// PS Vita: the gold cheat.\ninline constexpr int kPortFunctionGold = -5;\n"),
     ("    bool next_camera = false;     ///< `kPortFunctionCamera`; the menu stays\n",
      "    bool next_camera = false;     ///< `kPortFunctionCamera`; the menu stays\n"
      "    bool give_gold = false;       ///< `kPortFunctionGold`; the menu stays\n"))
edit("src/core/settings_menu.cpp",
     ("    {\"ExitToTitle\", 5, kLayoutFunctionExitGame, true},\n    {\"UnlockFullGame\", 6, -1, false},\n",
      "#if defined(TL_PLATFORM_VITA)\n    {\"ExitToTitle\", 5, kPortFunctionGold, true},\n    {\"unlockFullGame\", 6, kLayoutFunctionExitGame, true},\n"
      "#else\n    {\"ExitToTitle\", 5, kLayoutFunctionExitGame, true},\n    {\"UnlockFullGame\", 6, -1, false},\n#endif\n"),
     ("    } else if (function == kPortFunctionCamera) {\n",
      "    } else if (function == kPortFunctionGold) {\n        click.handled = true;\n        click.give_gold = true;\n"
      "    } else if (function == kPortFunctionCamera) {\n"))
edit("src/render/renderer_options.cpp",
     ('game_settings().fast_effects ? "Effects: Fast" : "Effects: Full");\n',
      'game_settings().fast_effects ? "Effects: Fast" : "Effects: Full");\n#if defined(TL_PLATFORM_VITA)\n    pause_screen.set_caption("Text1_clone309647", "Gold +10k (" + std::to_string(player_inventory.gold()) + ")");\n    pause_screen.set_caption("Text1_clone308481", "Exit to Title");\n#endif\n'),
     ("    if (click.next_camera) {\n", """    if (click.give_gold) {
        player_inventory.give_gold(10000);
        TL_LOG_INFO("pause menu: the gold cheat, %d now", player_inventory.gold());
        play_ui(tl::core::InterfaceSound::GoldPickup);
        refresh_pause_menu();
        return;
    }
    if (click.next_camera) {
"""))
print("gold: a cheat in the Pause Menu")
