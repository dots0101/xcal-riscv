"""Extra paired T4 tests. See study/README.md for inputs and execution."""

from pathlib import Path
import sys, hashlib, re, subprocess, json, zipfile, concurrent.futures, tarfile
from area import root as src, out as models

data = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(src / "tools"))
from matrix_reference import exact, solution, bound_checks
from prepare_sparse import convert

digest = lambda x: hashlib.sha256(x).hexdigest()
paths = {m: m + "/core.exe" for m in ["xacc", "exact", "scan", "software"]}
elf = {
    m: "build/final/hardware/sparse-"
    + ("software" if m == "software" else "custom1")
    + ".elf"
    for m in paths
}
run = src / "build/candidate/sparse"
run.mkdir(exist_ok=True)
cases = [("bcsstk01", 0), ("bcsstk01", 2), ("bcsstk04", 0), ("bcsstk04", 2)]
pins = {
    "bcsstk01": "e2a34f2243bac0d2a130e1447658cdd63a0ed79c18ab4a3bd41055b232ea16a4",
    "bcsstk04": "7b5b633b9c4a15b13c270cba08601f9c18a0d76efe7c3a61ab22416d58d3fba9",
}
for n in pins:
    with tarfile.open(data / (n + ".tar.gz")) as t:
        a = t.extractfile(n + "/" + n + ".mtx").read()
        assert digest(a) == pins[n]
        (run / (n + ".xcsr")).write_bytes(convert(a)[0])
modes = list(elf)
with zipfile.ZipFile(src / "results/release/hardware.zip") as z:
    for mode in modes:
        (run / (mode + ".elf")).write_bytes(z.read(elf[mode]))


def test(spec):
    n, wait, mode = spec
    name = n + "-" + str(wait) + "-" + mode
    d = run / name
    d.mkdir(exist_ok=True)
    model = models / paths[mode]
    program = run / (mode + ".elf")
    cmd = [
        str(model),
        str(program),
        "+output=result.txt",
        "+max_cycles=5000000000",
        "+memory_wait=" + str(wait),
        "solve",
        "../" + n + ".xcsr",
        "answer.mtx",
        "jacobi",
        "1e-8",
    ]
    proc = subprocess.run(cmd, cwd=d, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (d / "console.txt").write_bytes(proc.stdout)
    assert proc.returncode == 0 and b"CORE_RESULT exit=0 " in proc.stdout, (
        name,
        proc.stdout,
    )
    raw = (run / (n + ".xcsr")).read_bytes()
    vector = (d / "answer.mtx").read_bytes()
    rep = json.loads((d / "result.txt").read_bytes())
    _, inf, back = exact(raw, solution(vector))
    bound_checks(rep, inf, back)
    assert rep["certificate_passed"] and rep["threshold"] == 1e-8 and back <= 1e-8
    record = dict(
        case=n,
        wait=wait,
        mode=mode,
        model=digest(model.read_bytes()),
        elf=digest(program.read_bytes()),
        input=digest(raw),
        answer=digest(vector),
        actual_max_error=str(back),
        target=rep,
        counters={
            k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", proc.stdout.decode())
        },
    )
    (d / "evidence.json").write_text(json.dumps(record, indent=2))
    print(
        name,
        record["counters"]["cycles"],
        rep["iterations"],
        record["answer"][:10],
        flush=True,
    )


with concurrent.futures.ThreadPoolExecutor(5) as pool:
    list(pool.map(test, [(n, w, m) for n, w in cases for m in modes]))
