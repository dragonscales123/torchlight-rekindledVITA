# Torchlight Rekindled on the PS Vita

Work in progress. It runs from the menus into the town; dungeons have had little testing. It needs a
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

Logs are `ux0:data/torchlight/torchlight.log` and `vitagl.log`; saves are in `ux0:data/torchlight/save/`.

## Building

On Linux (or WSL) with [VitaSDK](https://vitasdk.org) in `~/vitasdk`. The scripts work in `~/torchlight-vita`:

```
mkdir ~/torchlight-vita && cd ~/torchlight-vita
git clone --recurse-submodules -b vita https://github.com/dragonscales123/torchlight-rekindledVITA src
git clone https://github.com/Rinnegatamante/vitaGL && git -C vitaGL checkout 0346b5f
# FreeType 2.13.3, static, installed to ~/torchlight-vita/prefix
cd src && python3 scripts/apply_patches.py && python3 scripts/fetch_stb.py
python3 vita/patch_ogre_vita.py external/ogre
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

Built on [vitaGL](https://github.com/Rinnegatamante/vitaGL) by Rinnegatamante.
