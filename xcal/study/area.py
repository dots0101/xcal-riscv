"""Matched T4 area controls. Use the emitted T4 from the baseline hardware archive."""

from pathlib import Path
import os, sys, json, hashlib, zipfile, subprocess as sp, concurrent.futures as cf

here = Path(__file__).resolve().parent
root = here.parent
out = root / "build/controls"


def source(name):
    with zipfile.ZipFile(root / "results/release/hardware.zip") as z:
        variant = "software" if name == "software" else "xacc"
        src = (
            z.read("build/mycpu/final/" + variant + "/XcalCore.sv")
            .decode()
            .replace("\r", "")
        )
    if name == "software":
        return src
    st = src.index("module xc_acc_unit #")
    body = src[st:]
    assert (
        body.strip()
        == (
            "module xc_acc_unit #"
            + (root / "rtl/xc_acc_unit.sv")
            .read_text()
            .split("module xc_acc_unit #", 1)[1]
        ).strip()
    )
    if name == "imac":
        return (
            src[: src.index("    localparam WORDS=", st)]
            + (here / "mac_body.sv").read_text()
        )
    if name == "exact":
        a = body.index("            7:begin")
        b = body.index("            default:begin end", a)
        body = body[:a] + body[b:]
        body = body.replace("operation==7 ?", "1'b0 ?").replace(
            "wire legal=req_insn", "wire legal=operation!=7 && req_insn"
        )
        body = body.replace("req_a<WORDS+6", "req_a<WORDS+5")
        body = body.replace("WORDS+5:integer_carry<=req_b;", "").replace(
            "WORDS+5:resp_result<=integer_carry;", ""
        )
    elif name == "scan":
        # Internal 134-word segmented control. Same 32-bit add digit and
        # sign handling, full scan on each round, no trim or reuse.
        body = body.replace(
            "CACHE_NORMALIZATION=1, TRIM_PRODUCT=1",
            "CACHE_NORMALIZATION=0, TRIM_PRODUCT=0",
        )
        body = body.replace("index<=scan_low;", "index<=0;").replace(
            "state<=scan_low>scan_high?ROUND:SCAN;", "state<=SCAN;"
        )
        body = body.replace(
            "if(index==scan_high)state<=ROUND;", "if(index==133)state<=ROUND;"
        )
    elif name != "xacc":
        raise ValueError(name)
    return src[:st] + body


def sha(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def run(cmd, d, log):
    with (d / log).open("w") as f:
        result = sp.run(cmd, cwd=d, stdout=f, stderr=sp.STDOUT)
    if result.returncode:
        raise RuntimeError((d, log, (d / log).read_text(errors="replace")[-480:]))


def route(pair):
    name, i = pair
    d = out / name
    report = "seed%d.json" % i
    run(
        [
            "nextpnr-ecp5",
            "--85k",
            "--package",
            "CABGA756",
            "--speed",
            "6",
            "--json",
            "netlist.json",
            "--freq",
            "25",
            "--seed",
            str(i),
            "--lpf-allow-unconstrained",
            "--report",
            report,
            "--detailed-timing-report",
        ],
        d,
        "seed%d.log" % i,
    )
    data = json.loads((d / report).read_bytes())
    row = dict(
        variant=name,
        seed=i,
        fmax=min(v["achieved"] for v in data["fmax"].values()),
        rtl=sha(d / "core.sv"),
        **{
            k: data["utilization"][k]["used"]
            for k in ("TRELLIS_COMB", "TRELLIS_FF", "MULT18X18D")
        }
    )
    print(row, flush=True)
    return row


def synth(name):
    d = out / name
    d.mkdir(exist_ok=True, parents=True)
    (d / "core.sv").write_text(source(name), encoding="utf8", newline="\n")
    (d / "top.sv").write_bytes((root / "rtl/mycpu_physical_top.sv").read_bytes())
    run(
        [
            os.environ.get("YOSYS", "yosys"),
            "-Q",
            "-T",
            "-p",
            "read_slang --top mycpu_physical_top core.sv top.sv; synth_ecp5 -top mycpu_physical_top -json netlist.json; check; stat",
        ],
        d,
        "synth.log",
    )
    print("mapped", name, flush=True)


if __name__ == "__main__":
    names = ["imac", "exact", "scan", "xacc", "software"]
    with cf.ThreadPoolExecutor(4) as p:
        if "--route" not in sys.argv:
            list(p.map(synth, names))
        rows = list(p.map(route, [(name, i) for name in names for i in range(1, 4)]))
    (out / "area.json").write_text(json.dumps(rows, indent=2))
