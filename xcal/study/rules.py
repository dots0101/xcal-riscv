"""FLINT control with the same opportunity to put Gauss rules in ROM."""

from flint import arb, ctx


def tables(d):
    orders = [1, 2, 4, 6, 8, 12, 16, 22, 32, 46, 64, 90, 128, 182, 256, 362, 512]
    start = []
    ctx.prec = 800
    rows = []
    for n in orders:
        start.append(len(rows))
        for k in range((n + 1) // 2):
            for q in arb.legendre_p_root(n, k, weight=True):
                a = q * (1 << 640)
                m = int((a.mid() + arb(1) / 2).floor().unique_fmpz())
                assert (
                    a.lower().fmpq() >= m - 1
                    and a.upper().fmpq() <= m + 1
                    and 0 <= m < 1 << 672
                ), (n, k, q, m)
                if not m:
                    assert q.is_zero()
                rows.append(
                    "{"
                    + ",".join(str(m >> (32 * j) & 0xFFFFFFFF) + "u" for j in range(21))
                    + "}"
                )

    def array(name, data):
        return (
            "static const unsigned " + name + "[]={" + ",".join(map(str, data)) + "};\n"
        )

    (d / "rules.h").write_text(
        array("order", orders)
        + array("start", start)
        + "static const ulong rules[][21]={\n"
        + ",\n".join(rows)
        + "};\n"
    )
