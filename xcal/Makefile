PYTHON ?= python3
CC ?= cc
CMAKE ?= cmake
.NOTPARALLEL:
.PHONY: all build verify test package
all: build

build:
	$(CMAKE) -S . -B build/library-host -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=$(CC) -DXCAL_BUILD_TESTS=ON
	$(CMAKE) --build build/library-host --parallel 4

test: build
	ctest --test-dir build/library-host --output-on-failure
	$(PYTHON) tools/test_calculus.py

verify:
	$(PYTHON) tools/check_calculus.py

package: build
	$(CMAKE) --install build/library-host --prefix build/install

