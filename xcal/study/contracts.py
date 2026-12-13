"""Offline checks of the host and RV32 numerical contracts."""

import json
from fractions import Fraction as F
from area import root, sha
from tools.generate_constants import atan_inverse


def check_bounds(v, ref, bits, goal):
    """Check the actual requested accuracy, including the zero exception."""
    assert v["guarantee"] == "enclosure" and v["precision_bits"] == bits
    assert v["accuracy_goal"] == goal and goal in ("mixed", "absolute", "relative", "both")
    lo, hi = F(v["lower"]), F(v["upper"])
    a, b = map(F, ref)
    assert lo <= a <= b <= hi or (lo == hi and a <= lo <= b)
    scale = F(1)
    if goal in ("relative", "both"):
        assert lo * hi > 0 or lo == hi == a == b == 0
        scale = min(abs(lo), abs(hi), abs(a), abs(b))
        if goal == "both":
            scale = min(scale, 1)
    elif goal == "mixed" and lo * hi > 0:
        scale = min(1, abs(lo), abs(hi))
    assert (hi - lo) * (1 << bits) <= scale


def check_heat(t):
    k = int(t["arguments"][0])
    v = t["result"]
    assert json.loads(t["stdout"]) == v
    center = F(v["center_temperature"])
    error = F(v["discrete_forward_error_upper"])
    assert v["unknowns"] == (1 << k) - 1 and 0 <= error < F(1, 10**8)
    assert center - error <= F(t["reference_lower"]) <= F(t["reference_upper"]) <= center + error


def check_cli(t, iss):
    args = t["arguments"]
    if t.get("rejected"):
        usage = args[1] in ("unknown(x)", "x+") or any(a.startswith("--") for a in args)
        expected = 2 if usage else 4
        assert t["returncode"] == expected and t["stderr"].strip() and "result" not in t
        if iss:
            assert f"XCAL_RV32 exit={expected} " in t["stderr"]
        return "rejected"
    v = t["result"]
    if "--estimate" in args:
        assert args == ["eval", "pi", "0", "128", "--estimate"]
        assert v["guarantee"] == "estimate" and v["precision_bits"] == 128
        a, b = atan_inverse(5)
        c, d = atan_inverse(239)
        assert max(abs(F(v["value"]) - z) for z in (16 * a - 4 * d, 16 * b - 4 * c)) < F(1, 2**125)
        return "estimate"
    if iss:
        assert "XCAL_RV32 exit=0 " in t["stderr"]
    goal = args[-1][2:] if args[-1].startswith("--") else "mixed"
    bits = args[-2 if goal != "mixed" else -1]
    if args[0] == "differentiate" and len(args) - (goal != "mixed") == 5:
        bits = args[3]
    check_bounds(v, (t["reference_lower"], t["reference_upper"]), int(bits), goal)
    return "enclosure"


def suites(d, standard):
    from collections import Counter

    host = json.loads((d / "calculus.json").read_bytes())
    for file, n, key in [
        ("calculus", 461, "results"),
        ("iss-test", 461, "results"),
        ("roots", 154, "cases"),
        ("public_modes", 86, "results"),
        ("integrals", 97, "cases"),
        ("heat_pipeline", 6, "records"),
    ]:
        data = json.loads((d / (file + ".json")).read_bytes())
        records = data[key]
        assert data["passed"] and len(records) == n, (file, n)
        for k, h in data.get("sources", {}).items():
            assert sha(root / k) == h, k
        if file == "heat_pipeline":
            for t in records:
                check_heat(t)
            continue
        if file == "public_modes":
            assert data["corpus_sha256"] == sha(root / "data/quadpack.json")
            assert data["executable_sha256"] == host["executable_sha256"]
            for t in records:
                assert json.loads(t["stdout"]) == t["result"]
                check_bounds(
                    t["result"], (t["reference_lower"], t["reference_upper"]), t["bits"], "both"
                )
            continue
        if file in ("roots", "integrals"):
            assert host["executable_sha256"] in data["programs"].values()
            for t in records:
                assert t["passed"] and t["exit_code"] == 0
                goal = t["command"][-1][2:] if file == "roots" else "both"
                check_bounds(t["result"], t["reference"], t["bits"], goal)
            if file == "integrals":
                controls = data["negative_controls"]
                assert len(controls) == 6
                for t in controls:
                    assert t["rejected"] and t["exit_code"] == t["host_exit_code"] == 4
                    assert t["stderr"].strip() and "result" not in t
            continue
        iss = file == "iss-test"
        if iss:
            assert data["runner_sha256"] == standard["runner_sha256"]
            assert data["executable_sha256"] == sha(d / "iss/xcal.elf")
            # Timing and simulator diagnostics are deliberately platform specific.
            for actual, native in zip(records, host[key]):
                for field in (
                    "arguments",
                    "result",
                    "reference_lower",
                    "reference_upper",
                    "returncode",
                ):
                    assert actual.get(field) == native.get(field), (field, actual["arguments"])
        assert len({tuple(t["arguments"]) for t in records}) == n
        assert Counter(check_cli(t, iss) for t in records) == {
            "enclosure": 434,
            "rejected": 26,
            "estimate": 1,
        }
    print(
        "CHECKED 2 x (434 enclosures + 26 rejections + 1 estimate), 154 roots, "
        "97 integrals + 6 rejections, 86 public modes and 6 heat pipelines"
    )
