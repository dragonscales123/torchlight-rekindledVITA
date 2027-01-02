# Torchlight Rekindled on the PS Vita

Work in progress. Menus, town and the first floors of the mines run: 19-48 fps on the mines' first floor, 19-40 in
the town and in big fights. It needs a
homebrew-enabled Vita and your own copy of the PC release. **No game data is in this repository or in the VPK.**

## Playing it

1. Have `libshacccg.suprx` on the Vita (`ur0:data/`): shaders are compiled there, and kept in
   `ux0:data/shader_cache/` afterwards, so the first visit to a place is the slow one.
2. Copy the PC release's `Pak.zip`, and its `music` folder, to `ux0:data/torchlight/`.
3. Install the VPK (title ID `TLVT00001`).

| Vita | game |
| --- | --- |
| left stick / right stick | move / look and zoom |
| Cross, Circle, Square, Triangle | A, B, X, Y of the console version |
| L, R | shoulder buttons |
| touch, top left / top right | skill triggers |
| touch, bottom right / bottom left | map / frame rate |
| Start, Select | pause, inventory |

`ux0:data/torchlight/config.txt`, if there, sets `particles` (0.6), `map_res` (256, the light and shadow maps)
and `aniso` (1), one `key=value` a line.

Text size is in the game's options.

Logs are `ux0:data/torchlight/torchlight.log` and `vitagl.log`; saves are in `ux0:data/torchlight/save/`.

## Building

On Linux (or WSL) with [VitaSDK](https://vitasdk.org) in `~/vitasdk`. The scripts work in `~/torchlight-vita`:

```
mkdir ~/torchlight-vita && cd ~/torchlight-vita
git clone --recurse-submodules -b vita https://github.com/dragonscales123/torchlight-rekindledVITA src
git clone https://github.com/Rinnegatamante/vitaGL && git -C vitaGL checkout 0346b5f
# FreeType 2.13.3, static, installed to ~/torchlight-vita/prefix
git clone https://github.com/retrogameworld/Torchlight-RG353V-Port rg353v
cd src && python3 scripts/fetch_stb.py
vita/prepare_tree.sh . ../rg353v    # the patches to OGRE and ParticleUniverse
vita/build_deps.sh     # vitaGL, patched, into the prefix; the SDK's own copy is left alone
vita/build_ogre.sh     # OGRE 14.5.2, static, GLES 2 on vitaGL
vita/build_game.sh     # the engine and dist/TorchlightVita.vpk
```

## What is where

- `src/platform/vita/`, `cmake/vita.cmake`: frame, input, sound, log and libc glue.
- `vita/ogre-vita/`: OGRE's window backend and the GL shim over vitaGL.
- `vita/patch_ogre_vita.py`, `patch_vitagl.py`, `build_deps.sh`: edits to the libraries, each with its reason.
- `vita/patch_engine_vita.py`: the edits to `src/`, already applied on this branch. Run by the build for the one
  thing left out of the commits: the Vita's printf has no `%z`.
- `vita/patch_speed_vita.py`: turns the RG353V port's CPU work on here, and the speed work of this port's own.
- `vita/patch_threads_vita.py`: skinning and particle systems on the two cores the game does not run on.
- `vita/patch_batches_vita.py`: fewer draw calls for the scenery.
- `vita/patch_freezes_vita.py`: long voices and ambient loops decoded, and music read, by a thread; the hero's attack
  animations loaded with the level. `vita/tools/sound-test/` checks the decoding.
- `vita/patch_load_vita.py`: loading: the walkable grid on three cores, the game's tables and the menus' files kept from
  level to level, and `fma()` written in place.
- `vita/patch_text_vita.py`: larger text where it is read, scrolled with the right stick where it does not fit.
- `vita/patch_update_vita.py`: the level's update: idle monsters left alone; small blocks of memory from a shelf
  (`src/platform/vita/platform_alloc.cpp`).
- `vita/patch_draw_vita.py`: less work per draw, and "Effects: Fast / Full" on the Pause Menu.
- `vita/patch_sounds_vita.py`: sounds not yet heard are read and unpacked by a thread; textures of hidden armour pieces left unloaded.
- `vita/patch_camera_vita.py`: the free camera as a setting of the Pause Menu.
- `vita/patch_bundle_vita.py`, `vita/tools/full_vpk.py`: a VPK with your own copy of the game in it, to install in one step. Do not publish one.
- `vita/patch_buttons_vita.py`: the interface shows the Vita's buttons.
- `vita/patch_map_vita.py`: the small map kept in its circle; a track's length read before the track.
- `src/platform/vita/platform_shaders.cpp`, `vita/shaders/shaders.bin`: every shader the game was seen to need, compiled in the background from the main menu on, once. When a shader changes, make the list anew on a PC: `vita/tools/shader_dump.patch` (with vitaGL's `xxhash_utils.h` beside `OgreGLSLESProgram.cpp`), `shader_harvest.sh`, `shader_list.py`.
- `vita/patch_walks_vita.py`: work that grew with the size of the level, done less often or only for what is shown; monsters out of another's loot read with the level.
- `vita/patch_gold_vita.py`: two rows of the Pause Menu: a cheat (10,000 gold a press) and a save where one stands.
- `vita/patch_floors_vita.py`: large floors: which script runs which character kept in a table, sight lines only to what is near, spare memory given back.
- `vita/patch_cores_vita.py`: particle vertices written by the workers, hidden windows left alone, first-attack and first-drop freezes read with the level.
- `vita/patch_scripts_vita.py`: questions put to every script of a floor, for every character, each frame: counted or kept instead.
- `vita/patch_skin_vita.py`, `vita/ogre-vita/OgreTlSkin.h`: the characters' vertices by NEON written for the Cortex-A9 (`vita/tools/skin_test.cpp` checks it on a PC).
- `vita/pgo/`: building from a recording made on a PC.
- `vita/tools/pc_profiler.cpp`, `pc_profile_report.py`: a sampling profiler for a Linux build of the engine.
- `vita/patch_memory_vita.py`: what a long floor left in memory let go (sounds, ended skills, effects on bodies), and the log lines that say where the memory is.
- `vita/patch_build_vita.py`: the build number of `vita/build_label.txt` on the main menu, the Pause Menu and in the log. Raise it with every build.
- `vita/hot_functions.ld`: what runs every frame is linked side by side; made by `vita/tools/hot_order.py` from a recording.
- `vita/build_profile.sh`: a build that records where its time goes when `ux0:data/torchlight/profile` exists;
  `vita/tools/profile_report.py` reads the `profile.bin` it leaves.

The CPU work in `src/` and OGRE marked `TL_PLATFORM_ARKOS` / `OGRE_EGL_ARKOS` is from
[Torchlight for the RG353V](https://github.com/retrogameworld/Torchlight-RG353V-Port) (GPL-3.0), commit 493b401.

Built on [vitaGL](https://github.com/Rinnegatamante/vitaGL) by Rinnegatamante.
