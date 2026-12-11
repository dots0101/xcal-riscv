// SPDX-License-Identifier: MIT
// Call the pinned upstream generators unchanged; adapt only the file layout.
#include "init_matrices.hpp"
#include <array>
#include <cstdint>
#include <fstream>
#include <stdexcept>

static void word(std::ofstream &out, uint32_t value) {
    for (unsigned i = 0; i < 4; ++i) out.put(char(value >> (8*i)));
}

static void matrix(std::ofstream &out, const std::vector<double> &a, int n) {
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < n; ++j) {
            const double value = a[i+j*n]; // Upstream column-major -> API row-major.
            out.write(reinterpret_cast<const char *>(&value), sizeof(value));
        }
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    const uint16_t endian = 1;
    if (*reinterpret_cast<const unsigned char *>(&endian) != 1) return 2;
    std::ofstream out(argv[1], std::ios::binary);
    if (!out) return 2;
    out.write("XGEMM1\0\0", 8);
    word(out, 168);
    for (int family = 1; family <= 4; ++family)
        for (int n : {32, 64})
            for (int scale = 0; scale <= 500; scale += 100)
                for (int permutation = 0; permutation <= (family == 4 ? 10 : 0); ++permutation) {
                    std::vector<double> a(n*n), b(n*n), mask(n*n, NAN);
                    switch (family) {
                    case 1: init_test1c_matrices(0,n,a.data(),n,b.data(),n,scale,mask.data(),n); break;
                    case 2: init_test2c_matrices(0,n,a.data(),n,b.data(),n,scale); break;
                    case 3: init_test3_matrices(0,n,a.data(),n,b.data(),n,scale); break;
                    case 4:
                        init_test2b_matrices(0,n,a.data(),n,b.data(),n,scale);
                        if (permutation) {
                            permute_cols(permutation,n,n,a.data(),n);
                            permute_rows(permutation,n,n,b.data(),n);
                        }
                    }
                    word(out,family); word(out,n); word(out,scale); word(out,permutation);
                    matrix(out,a,n); matrix(out,b,n);
                }
    return out.good() ? 0 : 2;
}
