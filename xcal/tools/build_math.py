#!/usr/bin/env python3
"""Build the included binary64 math bodies; never link a system libm.

Host: python3 tools/build_math.py --target host
RV32: python3 tools/build_math.py --target rv32 (cross tools must be in PATH)
"""
# SPDX-License-Identifier: MIT
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "vendor" / "musl-1.2.5"

def run(argv):
    completed = subprocess.run([str(x) for x in argv], check=False,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True)
    if completed.returncode:
        raise RuntimeError(" ".join(map(str, argv)) + "\n" + completed.stderr)
    return completed.stdout

def build(target):
    host = target == "host"
    cc = os.environ.get("CC", "cc") if host else os.environ.get("RISCV_CC", "riscv64-unknown-elf-gcc")
    ar = os.environ.get("AR", "ar") if host else os.environ.get("RISCV_AR", "riscv64-unknown-elf-ar")
    nm = os.environ.get("NM", "nm") if host else os.environ.get("RISCV_NM", "riscv64-unknown-elf-nm")
    for tool in (cc, ar, nm):
        if not shutil.which(tool): raise SystemExit(f"Required tool unavailable: {tool}")
    out = ROOT / "build" / f"math-{target}"
    out.mkdir(parents=True, exist_ok=True)
    flags = ["-std=c11", "-O3", "-ffreestanding", "-fno-builtin",
             "-ffp-contract=off", "-fexcess-precision=standard",
             "-fno-math-errno", "-fno-stack-protector",
             "-fvisibility=hidden", "-fno-common",
             "-I"+str(VENDOR / "adapter"), "-I"+str(VENDOR / "internal"),
             "-I"+str(VENDOR / "src"), "-I"+str(ROOT / "include"),
             "-include", str(VENDOR / "adapter" / "rename.h")]
    # Public definitions must be available to ctypes on the host. Internal
    # helpers retain their explicit hidden annotations from upstream.
    flags.remove("-fvisibility=hidden")
    if host: flags += ["-fPIC"]
    else: flags += ["-march=rv32im", "-mabi=ilp32", "-ffunction-sections", "-fdata-sections"]
    sources = sorted((VENDOR / "src").glob("*.c")) + [VENDOR / "adapter" / "compositions.c"]
    objects = [out / (p.stem + ".o") for p in sources]
    jobs = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(8, os.cpu_count() or 2)) as pool:
        for src,obj in zip(sources,objects): jobs.append(pool.submit(run,[cc,*flags,"-c",src,"-o",obj]))
        for future in jobs: future.result()
    archive = ROOT / "build" / ("libxc_math.a" if host else "libxc_math_rv32.a")
    if archive.exists(): archive.unlink()
    run([ar,"rcs",archive,*objects])
    outputs = [str(archive.relative_to(ROOT))]
    if host:
        so = ROOT / "build" / "libxc_math.so"
        run([cc,"-shared","-Wl,--no-undefined",*objects,"-o",so])
        outputs.append(str(so.relative_to(ROOT)))
        undefined = run([nm,"-u",so])
        # Toolchain startup weak symbols are permitted; system libm references
        # are not. --no-undefined also protects the link itself.
        public = run([nm,*([] if os.name=="nt" else ["-D"]),"--defined-only",so])
    else:
        undefined = run([nm,"-u",archive])
        public = run([nm,"--defined-only",archive])
    meta={"target":target,"compiler":run([cc,"--version"]).splitlines()[0],
          "flags":flags,"source_count":len(sources),"outputs":outputs,
          "system_libm_linked":False,
          "public_api_count":len({line.split()[-1] for line in public.splitlines()
                                  if line.split() and line.split()[-1].startswith("xc_")
                                  and not line.split()[-1].startswith("xc_private_")})}
    (out / "build.json").write_text(json.dumps(meta,indent=2)+"\n")
    (out / "undefined_symbols.txt").write_text(undefined)
    print(json.dumps(meta,ensure_ascii=False))

def main():
    p=argparse.ArgumentParser();p.add_argument("--target",choices=["host","rv32","both"],default="both")
    args=p.parse_args()
    manifest=json.loads((VENDOR / "manifest.json").read_text())
    for item in manifest["files"]:
        if hashlib.sha256((ROOT/item["local_path"]).read_bytes()).hexdigest()!=item["sha256"]:
            raise SystemExit("Vendored upstream file changed: "+item["local_path"])
    for target in (["host","rv32"] if args.target=="both" else [args.target]): build(target)

if __name__=="__main__":main()
