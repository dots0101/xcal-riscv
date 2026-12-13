# How much does interval Newton save on T4?

Solving $x^3-2=0$ on $[1,2]$ at 2,048 bits took 2,060 evaluations
with bisection and 24 with interval Newton. The corresponding speedup
on standard T4 was **10.49×**. A Newton update costs more than a midpoint
test because it also bounds the derivative over the current interval.

[Per-case cycles and counters](ROOTS.csv) ·
[Root solver](../xcal/src/calculus/xc_enclosure.c) ·
[Accuracy requirements](NUMERICS.md) · [Main report](REPORT.md)

## Four runs per input

Both methods check the original bracket, endpoints and derivative bound.
When the derivative interval excludes zero, the optimized solver can
intersect the current interval with its Newton image,

$$
X_{k+1}=X_k\cap\left(m_k-\frac{f(m_k)}{f'(X_k)}\right),
\qquad m_k=\operatorname{mid}(X_k).
$$

If the derivative test fails or the intersection makes no progress,
the solver tries bisection. The `unique` column records whether the
initial derivative test proves uniqueness. A zero means the test was
inconclusive.

Each cycle count includes target startup, expression parsing, solving
and decimal output, with zero added memory waits. The experiment uses
the [selector clients](../xcal/study/layers.py) from
[52bbb4f](https://github.com/dots0101/xcal-riscv/tree/52bbb4f38e7433e391be33310f35bda02d09c0c2).
Within each CPU pair, only the selector byte changes in the loadable
image. The production CLI in [ISA.csv](ISA.csv) has a different layout.

| Processor | Bisection | Interval Newton with fallback |
|---|---:|---:|
| Standard T4 | S2 | S4 |
| T4 with XACC | H2 | H4 |

The CSV column names match the ELF stems. The algorithm ratio is S2/S4,
the ISA ratio is S4/H4 and the combined ratio is S2/H4. `eval2` and
`eval4` count calls including initial checks and derivative bounds.
`H4_PRODUCT` and `H4_IMAC` are instruction counts on the optimized path.

## Cube root of two

| Bits | S2 cycles | S4 cycles | H4 cycles | Algorithm | ISA | Combined |
|---:|---:|---:|---:|---:|---:|---:|
| 128 | 1,548,006 | 872,756 | 872,003 | 1.774× | 1.001× | 1.775× |
| 256 | 3,290,253 | 1,177,223 | 1,164,801 | 2.795× | 1.011× | 2.825× |
| 512 | 8,620,023 | 1,959,471 | 1,903,874 | 4.399× | 1.029× | 4.528× |
| 1,024 | 30,033,869 | 4,170,500 | 3,625,421 | 7.202× | 1.150× | 8.284× |
| 2,048 | 144,662,309 | 13,789,885 | 9,321,705 | 10.490× | 1.479× | 15.519× |

The first three rows reproduce [the original experiment](LAYERS.csv).
The final two rows extend the precision sweep. For every returned
interval $[l,h]$, rational arithmetic checked $l^3\le 2\le h^3$ as well as both width criteria.

## Fifteen families at 128 bits

The [case generator](../xcal/tools/test_roots.py) uses the problems from
[Boost's Algorithm 748 tests](https://github.com/boostorg/math/blob/boost-1.93.0/test/test_toms748_solve.cpp).
Both timed solvers belong to Xcal. Boost supplies the test problems.
The results give each parameter instance equal weight in the geometric mean.

| Inputs | Cases | S2/S4 | S4/H4 | S2/H4 |
|---|---:|---:|---:|---:|
| Direct expressions, families 1–12 | 82 | 2.052× | 1.011× | 2.075× |
| Sign-preserving rewrites, families 13–15 | 72 | 2.098× | 1.017× | 2.133× |
| All instances | 154 | **2.074×** | **1.014×** | **2.102×** |

The rewrites preserve roots and signs on the supplied brackets. Their
timings apply to the rewritten expressions. The four outputs for each
case passed the requested width and contained the reference interval.
For each method the software and XACC results matched. The initial
derivative test proved uniqueness in 78 cases.

Interval Newton reduced cycles on 153 inputs. In case 42,
$x^2-(1-x)^2=0$ on $[0,1]$, both solvers find the root at the first
midpoint. XACC reduced cycles on 142 of the 154 optimized runs.
At 128 bits the average cycle saving is small enough that the
[clock estimates](REPORT.md#6-fpga-resources-and-sparse-systems) matter.

## Check the ratios

From `xcal/`, run this with Python 3.11 or later. The first five rows
have family zero and are excluded from the 154-case aggregate.

```python
import csv
from statistics import geometric_mean

with open("../docs/ROOTS.csv", encoding="utf-8", newline="") as stream:
    cases = [r for r in csv.DictReader(stream) if r["family"] != "0"]
assert [int(r["case"]) for r in cases] == list(range(154))
for a, b in [("S2", "S4"), ("S4", "H4"), ("S2", "H4")]:
    ratios = [int(r[a]) / int(r[b]) for r in cases]
    print(a, b, round(geometric_mean(ratios), 3), sum(x > 1 for x in ratios))
```

## Replay on T4

Follow the [study build](../xcal/study/README.md#prepare-a-fresh-run)
through `study/layers.py`. The reference setup produces `S.exe` and
`H.exe` under `build/candidate/layers`. From `xcal/` run the following
Python code. It checks numerical containment and prints any cycle
differences from the table. The simulator passes the ELF name to the
target as `argv[0]`. Use the short names below, as in `study/layers.py`.
An absolute path can change the cycle count even for the same binary.
A different toolchain can also change the counts.

```python
import csv
import json
import re
import shutil
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path
from zipfile import ZipFile

clients = Path("build/candidate/layers").resolve()
with ZipFile("study/measurements.zip") as archive:
    inputs = json.loads(archive.read("roots.json"))["cases"]
with open("../docs/ROOTS.csv", encoding="utf-8", newline="") as stream:
    rows = list(csv.DictReader(stream))

with tempfile.TemporaryDirectory() as tmp:
    for key in ("S2", "H2", "S4", "H4"):
        shutil.copyfile(clients / (key + ".elf"), Path(tmp) / (key + ".elf"))
    for row in rows:
        bits = int(row["bits"])
        cube = row["family"] == "0"
        if cube:
            args = ["x^3-2", "1", "2"]
        else:
            case = inputs[int(row["case"])]
            args = [case["expression"], case["a"], case["b"]]
        for key in ("S2", "H2", "S4", "H4"):
            cmd = [clients / (key[0] + ".exe"), key + ".elf",
                   "+output=answer.out", "+memory_wait=0", "+max_cycles=1500000000",
                   "root", *args, str(bits), "--" + row["goal"]]
            p = subprocess.run(cmd, cwd=tmp, capture_output=True, check=True)
            log = (p.stdout + p.stderr).decode()
            assert "CORE_RESULT exit=0 " in log
            cycles = int(re.search(r"\bcycles=(\d+)", log)[1])
            if cycles != int(row[key]):
                print(row["case"], key, cycles, "expected", row[key])
            result = json.loads((Path(tmp) / "answer.out").read_bytes())
            assert result["guarantee"] == "enclosure"
            assert result["accuracy_goal"] == row["goal"]
            assert result["precision_bits"] == bits
            l, h = Fraction(result["lower"]), Fraction(result["upper"])
            scale = 1 if row["goal"] == "absolute" else min(1, abs(l), abs(h))
            assert 0 <= (h - l) * 2**bits <= scale
            if cube:
                assert l**3 <= 2 <= h**3
            else:
                a, b = map(Fraction, case["reference"])
                assert l <= a <= b <= h
```

All 636 runs reproduced the cycle counts in the CSV with the original
clients and the short names above.

The main archive contains the original client ELFs and `roots.json`,
including reference bounds and normalization notes. The additional
cycle measurements are published separately in [ROOTS.csv](ROOTS.csv).
The main archive checker covers the seven original tables.
