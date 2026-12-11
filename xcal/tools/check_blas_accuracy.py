#!/usr/bin/env python3
"""Recompute the complete published-input matrix experiment without executables."""
from fractions import Fraction
import hashlib
import struct

PREFIX = 'build/review/blas/'
BACKENDS = ('host', 'software', 'mmio', 'plain_host')
SCALE = 1 << 2148


def dyadic(bits):
    exponent = (bits >> 52) & 2047
    assert exponent != 2047, 'Nonfinite matrix entry'
    mantissa = bits & ((1 << 52)-1)
    if exponent:
        mantissa |= 1 << 52
    return (-mantissa if bits >> 63 else mantissa,
            exponent-1075 if exponent else -1074)


def inputs(raw):
    assert raw[:8] == b'XGEMM1\0\0'
    count, = struct.unpack_from('<I',raw,8)
    assert count == 168
    at = 12
    cases = []
    for _ in range(count):
        meta = struct.unpack_from('<4I',raw,at)
        at += 16
        n = meta[1]
        assert n in (32,64)
        a = struct.unpack_from('<'+'Q'*(n*n),raw,at)
        at += n*n*8
        b = struct.unpack_from('<'+'Q'*(n*n),raw,at)
        at += n*n*8
        cases.append((meta,tuple(map(dyadic,a)),tuple(map(dyadic,b))))
    assert at == len(raw)
    wanted = [(f,n,s,p) for f in range(1,5) for n in (32,64)
              for s in range(0,501,100) for p in range(11 if f==4 else 1)]
    assert [row[0] for row in cases] == wanted
    return cases


def outputs(raw, cases):
    assert raw[:8] == b'XGRES1\0\0'
    count, = struct.unpack_from('<I',raw,8)
    assert count == len(cases)
    at, matrices = 12, []
    for meta, _, _ in cases:
        assert struct.unpack_from('<4I',raw,at) == meta
        assert struct.unpack_from('<I',raw,at+16)[0] == 0
        at += 20
        size = meta[1]**2*8
        matrices.append(raw[at:at+size])
        at += size
    assert at == len(raw)
    return matrices


def audit_data(input_bytes, output_bytes):
    """Products are exact dyadic integers; Fraction supplies final binary64 RNE."""
    cases = inputs(input_bytes)
    output = {name:outputs(raw,cases) for name,raw in output_bytes.items()}
    assert set(output) == set(BACKENDS)
    rows, base_exact, base_plain = [], {}, {}
    values = differences = changed_permutations = 0
    largest_exact_ratio = Fraction(0)
    largest_plain_ratio = Fraction(0)
    for case_id, (meta,a,b) in enumerate(cases):
        family,n,scale,permutation = meta
        rounded = bytearray()
        plain = struct.unpack('<'+'Q'*(n*n),output['plain_host'][case_id])
        different = 0
        for i in range(n):
            for j in range(n):
                total = absolute = 0
                for k in range(n):
                    ma,ea = a[i*n+k]
                    mb,eb = b[k*n+j]
                    product = (ma*mb) << (ea+eb+2148)
                    total += product
                    absolute += abs(product)
                expected = struct.pack('<d',float(Fraction(total,SCALE)))
                rounded.extend(expected)
                q, = struct.unpack('<Q',expected)
                different += plain[i*n+j] != q
                if absolute:
                    for bits, exact in ((q,True),(plain[i*n+j],False)):
                        m,e = dyadic(bits)
                        error = abs((m << (e+2148))-total)
                        ratio = Fraction(error*(1<<53),absolute)
                        if exact:
                            largest_exact_ratio = max(largest_exact_ratio,ratio)
                        else:
                            largest_plain_ratio = max(largest_plain_ratio,ratio)
        for backend in ('host','software','mmio'):
            assert output[backend][case_id] == rounded, (backend,meta,'Incorrect matrix entry')
        if family == 4:
            key = n,scale
            if permutation == 0:
                base_exact[key] = rounded
                base_plain[key] = output['plain_host'][case_id]
            else:
                assert rounded == base_exact[key], ('Permutation changed exact result',meta)
                changed_permutations += output['plain_host'][case_id] != base_plain[key]
        rows.append({'family':family,'dimension':n,'scale':scale,'permutation':permutation,
                     'values':n*n,'plain_different_values':different,
                     'exact_output_sha256':hashlib.sha256(rounded).hexdigest()})
        values += n*n
        differences += different
    assert values == 430080 and differences > 0 and changed_permutations > 0
    # This is the componentwise error coefficient, not a vendor-wide BLAS grade.
    assert largest_exact_ratio <= 1
    return {'cases':len(cases),'values_per_backend':values,'runs':rows,
            'exact_backends': ['host','software','mmio'],
            'plain_different_values':differences,'plain_changed_permutations':changed_permutations,
            'exact_max_error_over_u_absab':str(largest_exact_ratio),
            'plain_max_error_over_u_absab':str(largest_plain_ratio)}


def audit_archive(report, archive):
    data = archive.read(PREFIX+'inputs.bin')
    raw = {name:archive.read(PREFIX+name+'.bin') for name in BACKENDS}
    result = audit_data(data,raw)
    assert result == report['accuracy']
    return result
