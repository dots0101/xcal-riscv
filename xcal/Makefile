PYTHON ?= python3
CC ?= cc
CMAKE ?= cmake
.NOTPARALLEL:
.PHONY: all build verify test certified package legacy-build legacy-verify legacy-test legacy-certified rtl optimizations report legacy-package
all: build

build:
	$(CMAKE) -S . -B build/library-host -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$(CC)
	$(CMAKE) --build build/library-host --parallel 4

test:
	$(PYTHON) tools/reproduce_ecosystem.py

verify:
	$(PYTHON) tools/check_ecosystem.py
	$(PYTHON) tools/check_optimized.py

certified: test

package: build
	$(CMAKE) --install build/library-host --prefix build/install

# Original snapshot workflows remain available explicitly.
legacy-build:
	$(PYTHON) tools/build_math.py --target both
	$(PYTHON) tools/build_project.py --count 128
	$(PYTHON) tools/build_mp.py --target all
	$(CC) -std=c11 -O3 -Wall -Wextra -Werror -Iinclude tools/rv32fast.c src/xcal_ref.c -o build/rv32fast

legacy-verify: legacy-build
	$(PYTHON) tools/verify.py --full

legacy-test: legacy-build
	$(PYTHON) tools/verify.py

legacy-certified:
	$(PYTHON) -m unittest discover -s tests -p test_highprec.py -v

rtl:
	$(PYTHON) tools/test_rtl.py --formal --synth
	$(PYTHON) tools/test_core.py --selftest
	$(PYTHON) tools/test_core.py --benchmarks
	$(PYTHON) tools/test_core.py --synth

optimizations:
	$(PYTHON) tools/bench_mp_newton.py
	$(PYTHON) tools/bench_mp_cache.py --bits 512

report:
	$(PYTHON) tools/report.py

legacy-package: report
	$(PYTHON) tools/package.py

