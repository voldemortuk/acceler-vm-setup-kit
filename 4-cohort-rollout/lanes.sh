#!/bin/bash
# VM_PREFIX (default unowinddec) is the user name without the number; debug port for VM NN is 93NN.
# usage: lanes.sh '<actions json>' montage_shot_name NN NN ...   runs the same actions on every listed VM lane in parallel, then builds runs/montage.png from the named shot
A="$1"; S="$2"; shift 2
cd "$(dirname "$0")"; export VM_PREFIX="${VM_PREFIX:-unowinddec}"
for n in "$@"; do ~/.acceler-vm-setup/venv/bin/python actl.py $VM_PREFIX$n 93$n "$A" 2>&1 | tail -1 | sed "s/^/$n: /" & done; wait
~/.acceler-vm-setup/venv/bin/python - "$S" "$@" <<'PY'
import os, sys
from PIL import Image
s, ns = sys.argv[1], sys.argv[2:]
m = Image.new("RGB", (1360, 400 * ((len(ns) + 1) // 2)))
for i, n in enumerate(ns):
    try: m.paste(Image.open(f"runs/{os.environ['VM_PREFIX']}{n}/{s}.png").resize((680, 400)), ((i % 2) * 680, (i // 2) * 400))
    except Exception as e: print(n, "no shot", e)
m.save("runs/montage.png")
PY
