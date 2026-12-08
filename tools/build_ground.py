"""Decode a ground scan (tools/export_ground.luau) into data/world_layers.npz and data/world_gates.json. The app
builds its routing graph from them (and data/world_access.json) on first use: lt2nav/worldnav.py.

  python tools/build_ground.py <folder with ground_*.json and meta.json>

Studio sends big buffers zstd-compressed ("zbase64"); they're unpacked with the `zstd` command-line tool.
"""
import base64
import glob
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def _bytes(obj):
    if "base64" in obj:
        return base64.b64decode(obj["base64"])
    raw = base64.b64decode(obj["zbase64"])
    return subprocess.run(["zstd", "-d", "-c"], input=raw, capture_output=True, check=True).stdout


def decode(src):
    meta = json.load(open(src / "meta.json"))
    nx, nz = meta["nx"], meta["nz"]
    count = np.zeros((nz, nx), np.uint8)
    water = np.full((nz, nx), -32768, np.int16)
    gate = np.zeros((nz, nx), np.uint8)
    layers = []                                     # per cell, top down: (floor, head, ny, mat, flags)
    files = sorted(glob.glob(str(src / "ground_*.json")))
    for f in files:
        d = json.load(open(f))
        b = _bytes(d["data"])
        at = 0
        for r in range(d["row0"], d["row0"] + d["rows"]):
            for i in range(nx):
                n = b[at]
                count[r, i] = n
                water[r, i] = int.from_bytes(b[at + 1:at + 3], "little", signed=True)
                gate[r, i] = b[at + 3]
                at += 4
                for _ in range(n):
                    layers.append(b[at:at + 6])
                    at += 6
        assert at == len(b), f"{f}: {len(b) - at} bytes left over"
    L = np.frombuffer(b"".join(layers), np.uint8).reshape(-1, 6)
    floor = L[:, 0:2].copy().view("<i2")[:, 0]
    return meta, count, water, gate, floor, L[:, 2], L[:, 3], L[:, 4], L[:, 5]


def main():
    src = Path(sys.argv[1])
    meta, count, water, gate, floor, head, ny, mat, flags = decode(src)
    np.savez_compressed(ROOT / "data" / "world_layers.npz", x0=meta["x0"], z0=meta["z0"], step=meta["step"],
                        count=count, water=water, gate=gate, floor=floor, head=head, ny=ny, mat=mat, flags=flags,
                        materials=np.array(meta["materials"]))
    (ROOT / "data" / "world_gates.json").write_text(json.dumps({"gates": meta["gates"], "ferry": meta["ferry"]},
                                                               indent=1))
    print(f"{count.shape[1]} x {count.shape[0]} cells, {len(floor)} floors; "
          f"{int((flags & 1).astype(bool).sum())} road floors; gates {[g['name'].rsplit('.', 2)[1] for g in meta['gates']]}")
    sys.path.insert(0, str(ROOT))
    from lt2nav import worldnav
    print("routing graph:", worldnav.cached_graph())


if __name__ == "__main__":
    main()
