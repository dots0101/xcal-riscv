"""Rebuild from the xcal directory of this revision and run selected pairs."""

from pathlib import Path
import json
import os
import re
import subprocess as sp
from concurrent.futures import ThreadPoolExecutor

d = Path("build/candidate/layers").resolve()
d.mkdir(exist_ok=True, parents=True)
if not __debug__:
    raise SystemExit("Assertions required")
settings = {"gauss": 1, "quad": 1, "root": 2, "diff": 3}
commands = {
    "gauss": "integrate exp(-x*x) 0 1",
    "quad": "integrate 3/(2*x*x+3*x+7) -2 1",
    "root": "root x^3-2 1 2",
    "diff": "differentiate exp(sin(x)) 0.125",
}


def variants():
    for stem in ("xc_tail", "xc_enclosure", "xc_interval"):
        src = Path("src/calculus", stem + ".c").read_text()
        if stem == "xc_tail":
            key = "xc_expression *primitive = xc_expression_primitive(expression);"
            assert src.count(key) == 1
            src = src.replace(
                key,
                "xc_expression *primitive = xc_variant == 1 ? NULL : xc_expression_primitive(expression);",
            )
        if stem == "xc_enclosure":
            start = src.index("int xc_root_enclosed(")
            key = "int derivative_status = f(context, whole, &domain, 1, p.bits, arg);"
            assert src[start:].count(key) == 2
            # Keep the initial uniqueness proof for both methods.
            a = src.index(key, src.index(key, start) + len(key))
            b = src.index("int middle_sign = interval_sign(&value);", a)
            src = src[:a] + "if (xc_variant != 2) {\n" + src[a:b] + "}\n" + src[b:]
        if stem == "xc_interval":
            a = src.index("int ap = !a->lower.sign", src.index("int xi_mul("))
            b = src.index("int status = 0;", a)
            # Four exhaustive endpoints and the existing zero-crossing square rule.
            src = src[:a] + "if (xc_variant != 3) {\n" + src[a:b] + "}\n" + src[b:]
        (d / (stem + ".c")).write_text("extern volatile unsigned xc_variant;\n" + src)


def build():
    variants()
    cc = os.environ["RISCV_CC"]
    base = [
        cc,
        "-O3",
        "-std=c11",
        "-march=rv32im_zicsr",
        "-mabi=ilp32",
        "-ffunction-sections",
        "-fdata-sections",
        "-fno-fast-math",
        "-ffp-contract=off",
        "-Iinclude",
        "-Isrc/internal",
        "-Iexamples",
        "-Ivendor/libbf-2025-06-03",
    ]
    internal = base + [
        "-mcmodel=medany",
        "-ffreestanding",
        "-fno-builtin",
        "-fexcess-precision=standard",
        "-DNDEBUG",
        "-include",
        "include/xc_mp.h",
    ]
    objects = []
    for stem in ["xc_tail", "xc_enclosure", "xc_interval"]:
        o = d / (stem + ".o")
        sp.run(internal + ["-c", d / (stem + ".c"), "-o", o], check=True)
        objects.append(o)
    for backend, model in [("S", "software"), ("H", "xacc")]:
        path = d / (backend + ".exe")
        path.write_bytes((d.parents[1] / "controls" / model / "core.exe").read_bytes())
        archive = d.parent / ("software" if backend == "S" else "custom1") / "libxcal.a"
        variant_file = d / "variant.c"
        for choice in range(1, 5):
            variant_file.write_text(
                "volatile unsigned xc_variant = " + str(choice) + ";\n"
            )
            sp.run(
                base
                + [
                    "examples/xcal_tool.c",
                    "examples/calculus_command.c",
                    "integrations/mycpu/start.S",
                    "integrations/rv32emu/syscalls.c",
                    variant_file,
                    *objects,
                    archive,
                    "-nostartfiles",
                    "-Wl,--gc-sections",
                    "-Tintegrations/mycpu/linker.ld",
                    "-lm",
                    "-o",
                    d / f"{backend}{choice}.elf",
                ],
                check=True,
            )
    # Only the selector may differ in the program images on a given CPU.
    import struct

    def segments(file):
        v = file.read_bytes()
        start = struct.unpack_from("<I", v, 28)[0]
        step, count = struct.unpack_from("<HH", v, 42)
        chunks = []
        for i in range(count):
            typ, off, va, pa, size, mem, flags, align = struct.unpack_from(
                "<8I", v, start + i * step
            )
            if typ == 1:
                chunks.append(struct.pack("<III", va, mem, size) + v[off : off + size])
        return b"".join(chunks)

    proof = {}
    for u in ("S", "H"):
        fast = segments(d / f"{u}4.elf")
        for k in range(1, 4):
            slow = segments(d / f"{u}{k}.elf")
            assert len(slow) == len(fast)
            delta = [(i, a, b) for i, (a, b) in enumerate(zip(slow, fast)) if a != b]
            assert len(delta) == 1 and delta[0][1:] == (k, 4), delta[:5]
            proof[u + str(k)] = delta[0]
    (d / "selector.json").write_text(json.dumps(proof, indent=2))


def run(t):
    n, b, u, fast = t
    key = f"{n}-{b}-{u}{fast}"
    args = commands[n].split() + [str(b)] + (["4"] if n == "diff" else []) + ["--both"]
    k = 4 if fast else settings[n]
    cmd = [
        d / (u + ".exe"),
        f"{u}{k}.elf",
        "+output=" + key + ".out",
        "+memory_wait=0",
        *args,
    ]
    r = sp.run(cmd, cwd=d, capture_output=True, timeout=1500)
    raw = (r.stdout + r.stderr).decode()
    (d / (key + ".log")).write_text(raw)
    if r.returncode != 0 or "CORE_RESULT exit=0 " not in raw:
        print(key, raw[:180], flush=True)
        raise RuntimeError(key)
    c = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", raw)}
    v = json.loads((d / (key + ".out")).read_bytes())
    print(
        key, c["cycles"], v["panels"], v["function_evaluations"], c["xacc2"], flush=True
    )


if __name__ == "__main__":
    build()
    cases = [
        (n, b)
        for n in settings
        for b in (128, 256, 512, 1024, 1536, 2048)
        if b <= 512 or n == "diff" or (n in ("gauss", "quad") and b == 1024)
    ]
    todo = [(n, b, u, fast) for n, b in cases for fast in (0, 1) for u in ("S", "H")]
    with ThreadPoolExecutor(6) as ex:
        list(ex.map(run, todo))
