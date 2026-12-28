Checks for the work on the other cores (`patch_threads_vita.py`), on a Linux PC. Run both after any change to it.

1. `t.cpp`, `b.sh`, `hoststub.h`: ParticleUniverse and the skinning alone, under ThreadSanitizer.
2. The whole game: Rekindled's desktop build of the patched tree, `(defined(TL_PLATFORM_ARKOS) || defined(TL_PLATFORM_VITA))`
   turned to 1 in `src/` (0 where the line picks the render system), OGRE with `-DOGRE_EGL_ARKOS`, `OgreTlJobs.cpp` with
   `hoststub.h` for its Vita half, `-fsanitize=address`, and again `-fsanitize=thread`. Then
   `torchlight --auto-new-game --class Vanquisher --pet Dog --no-intro --pad-script "..."` for the town and
   `--dungeon Main,2 --invulnerable --play --pad-script "..."` for the mines, some minutes each.
   (`--fight` with a screenshot reads a freed viewport of its own; that is the desktop's.)
