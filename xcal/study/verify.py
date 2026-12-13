"""Recompute all comparative counts from the raw RV32 records and bounds."""

from pathlib import Path
import hashlib, json, re, sys, zipfile, csv, statistics as st
from fractions import Fraction as F
from area import root, source, sha
from cases import arb_bounds
from mixed import expr

if not __debug__:
    raise SystemExit("Assertions required")
sys.path.insert(0, str(root / "tools"))
from matrix_reference import exact, solution, bound_checks
from generate_constants import generate, DESTINATION
from benchmark_public import loaded_image


def read(p):
    return json.loads(p.read_bytes())


def count(log):
    raw = log.read_text()
    v = {k: int(val) for k, val in re.findall(r"(\w+)=(\d+)", raw)}
    assert v["exit"] == 0 and (
        "CORE_RESULT exit=0 " in raw or "XCAL_RV32 exit=0 " in raw
    ), log
    return v


def good(v, b, ref):
    l, h = F(v["lower"]), F(v["upper"])
    a, c = map(F, ref)
    return (
        l <= a <= c <= h
        and (l * h > 0 or l == h == 0)
        and (h - l) * (1 << b) <= min(abs(l), abs(h))
    )


def record(folder, stem, b, ref, metric="instructions"):
    v = read(folder / (stem + ".out"))
    assert good(v, b, ref), stem
    return count(folder / (stem + ".log"))[metric], v


def report(file, rows, write):
    import io

    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    target = root.parent / "docs" / (file + ".csv")
    if write:
        target.write_bytes(buf.getvalue().encode())
    else:
        assert target.read_bytes() == buf.getvalue().encode(), file


def ratio(rows, y, x):
    a = [t[y] / t[x] for t in rows]
    return "%.4fx %s/%s" % (st.geometric_mean(a), sum(r > 1 for r in a), len(a))


def mixed(d, write):
    m = d / "mixed"
    ref = read(m / "references.json")
    assert read(m / "build.json")["expr"] == expr
    assert (m / "runner.sha256").read_text() == standard["runner_sha256"]
    rows = []
    for b in [128, 512]:
        section = []
        for i, e in enumerate(expr):
            t = dict(index=i, expression=e, bits=b)

            def run(mode, n):
                stem = f"{mode}-{i}-{b}-{n}"
                units = "cycles" if mode in "rh" else "instructions"
                num, v = record(m, stem, b, ref[str(i)], units)
                assert v["evaluations"] > 0 and v["repeats"] == n
                if mode == "t":
                    q = count(m / (stem + ".log"))
                    assert q["hits"] and q["misses"] == 0
                return num, v

            for mode, key in [("s", "xcal"), ("f", "flint"), ("t", "flint_rom")]:
                v, r = run(mode, 1)
                t[key] = v
                t[key + "_heap"] = r["heap_high_water_bytes"]
                t[key + "_repeat"] = (run(mode, 3)[0] - v) / 2
                assert t[key + "_repeat"] > 0
            for mode, key in [("f", "flint"), ("t", "flint_rom")]:
                special = i == 8 and b == 128
                choices = [(t[key], 32 if special else 16)]
                for g in [8, 16 if special else 32]:
                    stem = f"{mode}-{i}-{b}-guard{g}"
                    raw = m / (stem + ".out")
                    log = m / (stem + ".log")
                    assert raw.is_file() and log.is_file()
                    if (
                        raw.stat().st_size
                        and "exit=0 " in log.read_text()
                        and good(read(raw), b, ref[str(i)])
                    ):
                        choices.append((count(log)["instructions"], g))
                t[key + "_best"], t[key + "_guard"] = min(choices)
            t["previous"] = run("o", 1)[0]
            t["t4_soft"] = t["t4_xacc"] = t["small_cycles"] = ""
            if b == 128:
                t["t4_soft"], a = run("r", 1)
                t["t4_xacc"], h = run("h", 1)
                assert (a["lower"], a["upper"]) == (h["lower"], h["upper"])
                t["small_cycles"] = record(
                    d / "small", f"mixed-{i}", b, ref[str(i)], "cycles"
                )[0]
            section.append(t)
        rows += section
        for y, x in [
            ("flint_best", "xcal"),
            ("flint_rom_best", "xcal"),
            ("previous", "xcal"),
            ("flint", "xcal"),
            ("flint_rom", "xcal"),
            ("flint_repeat", "xcal_repeat"),
            ("flint_heap", "xcal_heap"),
            ("flint_rom_heap", "xcal_heap"),
        ] + ([("t4_soft", "t4_xacc")] if b == 128 else []):
            print("MIX", b, y, ratio(section, y, x))
    report("MIXED", rows, write)


def corpus(d, write):
    folder = d / "public"
    opts = read(root / "data/public_calculus.json")
    frozen = {
        (r["index"], r["bits"], r["method"], r["repeats"]): r
        for r in standard["records"]
    }
    rows = []
    for b in (128, 512):
        section = []
        for i in range(63):
            ref = standard["references"][f"{b}_{i}"]

            def baseline(method, n):
                r = frozen[i, b, method, n]
                assert r["valid"] and good(r["result"], b, ref)
                return r["instructions"]

            def x(n):
                return record(folder, f"x-{i}-{b}-{n}-16", b, ref)[0]

            val = x(1)
            quadrature = baseline("flint", 1)
            t = dict(
                index=i,
                case=opts["cases"][i]["id"],
                bits=b,
                xcal=val,
                previous=baseline("xcal", 1),
                flint=quadrature,
                analytic="",
                guard="",
                best=quadrature,
                xcal_repeat="",
                best_repeat="",
                small_cycles="",
            )
            if i not in (56, 62):
                choices = []
                for g in opts["flint_guards"]:
                    stem = f"a-{i}-{b}-1-{g}"
                    p = folder / (stem + ".out")
                    log = folder / (stem + ".log")
                    assert p.exists() and log.exists()
                    if (
                        p.stat().st_size
                        and "exit=0 " in log.read_text()
                        and good(read(p), b, ref)
                    ):
                        choices.append((count(log)["instructions"], g))
                a, g = min(choices)
                aw = record(folder, f"a-{i}-{b}-3-{g}", b, ref)[0]
                t.update(
                    analytic=a,
                    guard=g,
                    best=min(a, quadrature),
                    xcal_repeat=(x(3) - val) / 2,
                    best_repeat=min(aw - a, baseline("flint", 3) - quadrature) / 2,
                )
                assert t["xcal_repeat"] > 0 and t["best_repeat"] > 0
            if i < 54:
                t["small_cycles"] = record(d / "small", f"{b}_{i}", b, ref, "cycles")[0]
            section.append(t)
        for tag, s in [
            ("Genz", section[:54]),
            ("FLINT", section[54:]),
            ("all", section),
        ]:
            for key in ["previous", "flint", "best"]:
                print(b, tag, key, ratio(s, key, "xcal"))
            print(
                b,
                tag,
                "repeat",
                ratio([t for t in s if t["xcal_repeat"]], "best_repeat", "xcal_repeat"),
            )
        rows += section
    report("COMPARISON", rows, write)


with zipfile.ZipFile(root / "results/release/performance.zip") as z:
    standard = json.loads(z.read("build/final/public-iss/results.json"))


def paired(d, write):
    folder = d / "mpfr"
    rows = []
    for b in [128, 512]:
        for i in range(54):
            tag = f"{b}_{i}"
            ref = standard["references"][tag]
            x, v = record(folder, "xcal" + tag, b, ref, "cycles")
            a, u = record(folder, "genz" + tag, b, ref, "cycles")
            choices = [(a, 48)]
            for g in [4, 8, 12, 16, 24, 32, 64]:
                name = "g" + str(g) + tag
                if "CORE_RESULT exit=6 " in (folder / (name + ".log")).read_text():
                    continue
                choices.append((record(folder, name, b, ref, "cycles")[0], g))
            y, guard = min(choices)
            rows.append(
                dict(
                    bits=b,
                    index=i,
                    family=i // 9 + 1,
                    xcal=x,
                    mpfr=a,
                    best=y,
                    guard=guard,
                    xcal_heap=v["heap_high_water_bytes"],
                    mpfr_heap=u["heap_high_water_bytes"],
                )
            )
        sel = rows[-54:]
        seen = set()
        unique = []
        opts = read(root / "data/public_calculus.json")["cases"]
        for t in sel:
            c = opts[t["index"]]
            key = str(c["pieces"])
            if key not in seen:
                unique.append(t)
            seen.add(key)
        print(
            "MPFR",
            b,
            ratio(sel, "mpfr", "xcal"),
            ratio(sel, "best", "xcal"),
            "distinct",
            ratio(unique, "best", "xcal"),
        )
    report("GENZ_T4", rows, write)


def physical(d, write):
    area = read(d / "area.json")
    assert len(area) == 15
    seen = set()
    for t in area:
        name = t["variant"]
        seen.add((name, t["seed"]))
        assert hashlib.sha256(source(name).encode()).hexdigest() == t["rtl"]
        r = read(d / "routes" / name / ("seed%d.json" % t["seed"]))
        assert t["fmax"] == min(f["achieved"] for f in r["fmax"].values()) > 25
        for key in ["TRELLIS_COMB", "TRELLIS_FF", "MULT18X18D"]:
            assert t[key] == r["utilization"][key]["used"]
    assert seen == {
        (n, i) for n in ["software", "imac", "xacc", "scan", "exact"] for i in [1, 2, 3]
    }
    report("AREA", area, write)
    rows = []
    for case in ["bcsstk01", "bcsstk04"]:
        inp = d / "sparse" / (case + ".xcsr")
        for j in [0, 2]:
            t = dict(matrix=case, wait=j)
            answers = set()
            for mode in ["software", "scan", "exact", "xacc"]:
                folder = d / "sparse" / f"{case}-{j}-{mode}"
                a = folder / "answer.mtx"
                ev = read(folder / "evidence.json")
                assert ev["input"] == sha(inp) and ev["answer"] == sha(a)
                answers.add(sha(a))
                _, inf, back = exact(inp.read_bytes(), solution(a.read_bytes()))
                rep = read(folder / "result.txt")
                bound_checks(rep, inf, back)
                assert rep["certificate_passed"] and back <= rep["threshold"] == 1e-8
                t[mode] = count(folder / "console.txt")["cycles"]
            assert len(answers) == 1
            rows.append(t)
    report("SPARSE", rows, write)


def rtl(d, write):
    a = d / "rtl"
    assert count(a / "boundary.log")["xacc7"] > 0
    proofs = {
        (t["name"], t["bits"]): t["reference"]
        for t in read(a / "results.json")
        if t["mode"] == "soft"
    }
    assert len(proofs) == 24
    rows = []
    layer = []
    for (name, b), ref in proofs.items():
        t = dict(task=name, bits=b)
        values = []
        for m in ("soft", "imac", "auto"):
            key = f"{name}-{b}-{m}"
            t[m], v = record(a, key, b, ref, "cycles")
            c = count(a / (key + ".log"))
            if m != "auto":
                assert c["xacc2"] == 0
            if m == "soft":
                assert c["xacc7"] == 0
            values.append(v)
            t[m + "_imac"] = c["xacc7"]
            t[m + "_packed"] = c["xacc2"]
        assert values[0] == values[1] == values[2]
        t["speedup"] = t["soft"] / t["auto"]
        rows.append(t)
        if b <= 512 or name == "diff" or (b == 1024 and name in ("gauss", "quad")):
            t = dict(task=name, bits=b)
            for k in [0, 1]:
                s, v = record(d / "layers", f"{name}-{b}-S{k}", b, ref, "cycles")
                h, y = record(d / "layers", f"{name}-{b}-H{k}", b, ref, "cycles")
                assert v == y
                if k:
                    assert v == values[0]
                t["soft" + str(k)], t["xacc" + str(k)] = s, h
                t["evaluations" + str(k)] = v["function_evaluations"]
            t.update(
                algorithm=t["soft0"] / t["soft1"],
                extension=t["soft1"] / t["xacc1"],
                combined=t["soft0"] / t["xacc1"],
            )
            layer.append(t)
    assert len(layer) == 17
    report("ISA", rows, write)
    report("LAYERS", layer, write)
    for b in [128, 512, 1024, 1536, 2048]:
        print("RTL", b, ratio([r for r in rows if r["bits"] == b], "soft", "auto"))


def suites(d):
    for file, n, key in [
        ("calculus", 428, "results"),
        ("iss-test", 428, "results"),
        ("roots", 154, "cases"),
        ("public_modes", 86, "results"),
        ("integrals", 97, "cases"),
        ("heat_pipeline", 6, "records"),
    ]:
        data = read(d / (file + ".json"))
        assert data["passed"] and len(data[key]) == n, (file, n)
        if file not in ("calculus", "iss-test"):
            continue
        if file == "iss-test":
            assert data["runner_sha256"] == standard["runner_sha256"]
            assert data["executable_sha256"] == sha(d / "iss/xcal.elf")
        for k, h in data["sources"].items():
            assert sha(root / k) == h, k
        assert sum(bool(t.get("rejected")) for t in data[key]) == 22
        checked = 0
        for t in data[key]:
            if t.get("rejected"):
                continue
            v = t["result"]
            if v["guarantee"] == "estimate":
                assert "--estimate" in t["arguments"]
                continue
            assert v["guarantee"] == "enclosure"
            l, h = map(F, (v["lower"], v["upper"]))
            a, c = map(F, (t["reference_lower"], t["reference_upper"]))
            assert l <= a <= c <= h or (l == h and a <= l <= c)
            goal = v["accuracy_goal"]
            if goal in ("relative", "both"):
                assert l * h > 0 or l == h == a == c == 0
                scale = min(abs(a), abs(c))
                if goal == "both":
                    scale = min(1, scale)
            elif goal == "mixed" and l * h > 0:
                scale = min(1, abs(l), abs(h))
            else:
                scale = 1
            assert (h - l) * (1 << v["precision_bits"]) <= scale
            checked += 1
        assert checked == 405
    print(
        "CHECKED 2 x (405 enclosures + 22 rejections + 1 estimate), 154 roots, 97 integrals, 86 public modes and 6 heat pipelines"
    )


def audit(d, write=False):
    assert DESTINATION.read_bytes() == generate()
    suites(d)
    for item, meta in read(d / "manifest.json").items():
        assert sha(d / item) == meta, item
    for file, ref in zip(
        ["mpfr/xcal.elf", "mpfr/genz.elf"], read(d / "mpfr/sizes.json")
    ):
        seg = loaded_image((d / file).read_bytes())[2]
        assert [sum(len(r[-1]) for r in seg), sum(r[2] for r in seg)] == ref
    for folder in ["layers", "rtl"]:
        for file in (d / folder).glob("*.elf"):
            loaded_image(file.read_bytes())
    for m in "SH":
        fast = loaded_image((d / "layers" / (m + "4.elf")).read_bytes())
        for n in range(1, 4):
            slow = loaded_image((d / "layers" / (m + str(n) + ".elf")).read_bytes())
            assert fast[:2] == slow[:2]
            assert [a[:-1] for a in fast[2]] == [a[:-1] for a in slow[2]]
            x, y = [b"".join(a[-1] for a in f[2]) for f in [slow, fast]]
            assert len(x) == len(y) and [(i, j) for i, j in zip(x, y) if i != j] == [
                (n, 4)
            ]
    for f in [rtl, physical, paired, mixed, corpus]:
        f(d, write)
    print("XCAL_CANDIDATE_VERIFIED", flush=True)


if __name__ == "__main__":
    audit(root / "build/candidate", "--write" in sys.argv)
