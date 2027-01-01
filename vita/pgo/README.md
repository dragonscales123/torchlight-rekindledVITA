# The build from a recording (gcc's -fprofile-use)

The recording is made on a PC, not on the Vita: gcc 15.2 for x86-64 (conda-forge, `gxx_linux-64=15.2`), the same version as VitaSDK's, sees functions of the same shape for some 94 %.

1. `pgo1.sh`: the PC (GLES2) tree's objects with `-fprofile-generate -ftest-coverage` (`tools/pgo_objects.py`); `pgolink.sh` links them.
2. `train.sh`: runs (town; the mines' floors 5 and 6 and the tunnels, with monsters and the attack held), each ending in `__gcov_dump()`.
3. `pgo2.sh`: the Vita's objects the same way, only for their `.gcno`.
4. `pgo3.sh`: `tools/pgo_transfer.py` renumbers the recordings for the Vita's functions; OGRE and the game are built with them in folders of their own (`build-ogre-pgo`, `build-game-pgo`).

A function changed since the recording is built as without it. Make it anew now and then. vitaGL is not in it.
