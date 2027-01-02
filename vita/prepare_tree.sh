#!/bin/bash
# The libraries under external/, from their pinned submodules to what is built: ParticleUniverse with
# Rekindled's patches; OGRE with the RG353V port's (Rekindled's own are in them), then the Vita's.
# usage: prepare_tree.sh <checkout> <Torchlight-RG353V-Port checkout>
set -e
P=$(cd "$(dirname "$0")" && pwd); T=$(cd "$1" && pwd); R=$(cd "$2" && pwd); cd "$T"
python3 scripts/apply_patches.py > /dev/null
(cd external/ogre && git checkout -q . && git clean -fdq)
python3 - "$R/source/changes-vs-rekindled-fc706d6.patch" <<'PY' | patch -p1 -s
import re, sys
parts = re.split(rb"(?m)^(?=diff )", open(sys.argv[1], "rb").read())
sys.stdout.buffer.write(b"".join(p for p in parts if b" b/external/" in p.split(b"\n")[0]))
PY
bad=$(find external -name '*.rej'); [ -z "$bad" ] || { echo "did not apply: $bad"; exit 1; }
find external -name '*.orig' -delete
python3 "$P/patch_ogre_vita.py" external/ogre; python3 "$P/patch_engine_vita.py" .; python3 "$P/patch_speed_vita.py" .; python3 "$P/patch_threads_vita.py" .; python3 "$P/patch_batches_vita.py" .; python3 "$P/patch_freezes_vita.py" .; python3 "$P/patch_load_vita.py" .; python3 "$P/patch_text_vita.py" .; python3 "$P/patch_update_vita.py" .; python3 "$P/patch_draw_vita.py" .; python3 "$P/patch_sounds_vita.py" .; python3 "$P/patch_camera_vita.py" .; python3 "$P/patch_bundle_vita.py" .; python3 "$P/patch_buttons_vita.py" .; python3 "$P/patch_map_vita.py" .; python3 "$P/patch_memory_vita.py" .; python3 "$P/patch_walks_vita.py" .; python3 "$P/patch_gold_vita.py" .; python3 "$P/patch_floors_vita.py" .; python3 "$P/patch_cores_vita.py" .; python3 "$P/patch_scripts_vita.py" .; python3 "$P/patch_skin_vita.py" .; python3 "$P/patch_build_vita.py" .
