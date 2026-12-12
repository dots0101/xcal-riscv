#!/usr/bin/env python3
"""Download the published Matrix Market inputs and verify pinned bytes."""
import hashlib
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
DATASETS = {
    "1138_bus": ("HB", "c746097ff48303b4eeb170cd010283c8eb3d8e8f212132cd91d22228c42c28c2"),
    "thermal1": ("Schmid", "4ebbb19456524192a32195108954a4442db45833088e1c016a5ebc05b7d0a444"),
    "bcsstk18": ("HB", "ebd14190b838f623f7a3ab9c73ff88badc9f9c084b8f12862891929a7bbb8fc8"),
    "G2_circuit": ("AMD", "60dea2824fa60e2354b49c6cf41b3e40416b699d6bee2664a5f03f9f2911bddd"),
}


def main():
    directory = ROOT / "build/datasets"
    directory.mkdir(parents=True, exist_ok=True)
    for name, (group, expected) in DATASETS.items():
        target = directory / (name + ".tar.gz")
        if target.exists():
            raw = target.read_bytes()
        else:
            url = f"https://suitesparse-collection-website.herokuapp.com/MM/{group}/{name}.tar.gz"
            request = urllib.request.Request(url, headers={"User-Agent": "Xcal-reproduction/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response:
                raw = response.read(32 * 1024 * 1024 + 1)
            if len(raw) > 32 * 1024 * 1024:
                raise ValueError("Unexpectedly large archive: " + name)
        actual = hashlib.sha256(raw).hexdigest()
        if actual != expected:
            raise ValueError(f"Pinned dataset mismatch: {name}, received {actual}")
        if not target.exists():
            partial = target.with_suffix(".part")
            partial.write_bytes(raw)
            partial.replace(target)
        print("DATASET_VERIFIED", name, actual)


if __name__ == "__main__":
    main()
