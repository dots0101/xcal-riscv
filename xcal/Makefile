PYTHON ?= python3
CC ?= cc
.NOTPARALLEL:
.PHONY: all build verify test certified rtl optimizations report package
all: build

build:
	$(PYTHON) tools/build_math.py --target both
	$(PYTHON) tools/build_project.py --count 128
	$(PYTHON) tools/build_mp.py --target all
	$(CC) -std=c11 -O3 -Wall -Wextra -Werror -Iinclude tools/rv32fast.c src/xcal_ref.c -o build/rv32fast

verify: build
	$(PYTHON) tools/verify.py --full

test: build
	$(PYTHON) tools/verify.py

certified:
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

package: report
	$(PYTHON) tools/package.py

