#!/usr/bin/env python3
"""Derive the public comparison table from complete measured records."""
import csv
import io
import json
from pathlib import Path
from statistics import geometric_mean

ROOT = Path(__file__).resolve().parents[1]


def statistics(values):
    return dict(
        cases=len(values),
        xcal_wins=sum(x > 1 for x in values),
        geometric_mean=geometric_mean(values),
        minimum=min(values),
        maximum=max(values),
    )


def csv_table(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def tables(read):
    reports = {
        name: read(f"build/final/{name}/results.json")
        for name in ("public-iss", "analytic-iss", "public-t4", "analytic-t4")
    }
    for name, count in (
        ("public-iss", 504),
        ("analytic-iss", 232),
        ("public-t4", 189),
        ("analytic-t4", 58),
    ):
        assert reports[name]["complete"] and len(reports[name]["records"]) == count
        assert all(r["valid"] for r in reports[name]["records"])
    general = {
        (r["index"], r["bits"], r["method"], r["repeats"]): r
        for r in reports["public-iss"]["records"]
    }
    analytic = {
        (r["index"], r["bits"], r["repeats"]): r for r in reports["analytic-iss"]["records"]
    }
    t4 = {(r["index"], r["layer"]): r for r in reports["public-t4"]["records"]}
    analytic_t4 = {r["index"]: r for r in reports["analytic-t4"]["records"]}
    rows = []
    for bits in (128, 512):
        for index in range(63):
            x = general[index, bits, "xcal", 1]
            f = general[index, bits, "flint", 1]
            a = analytic.get((index, bits, 1))
            cold = {"general": f["instructions"]}
            warm = {
                "general": (general[index, bits, "flint", 3]["instructions"] - f["instructions"])
                / 2
            }
            xwarm = (general[index, bits, "xcal", 3]["instructions"] - x["instructions"]) / 2
            if a:
                cold["analytic"] = a["instructions"]
                warm["analytic"] = (
                    analytic[index, bits, 3]["instructions"] - a["instructions"]
                ) / 2
            assert min(warm.values()) > 0 and xwarm > 0
            selected = min(cold, key=cold.get)
            row = dict(
                index=index,
                case=x["case"],
                bits=bits,
                xcal_cold_instructions=x["instructions"],
                xcal_warm_instructions=xwarm,
                flint_general_cold_instructions=cold["general"],
                flint_general_warm_instructions=warm["general"],
                flint_analytic_cold_instructions=cold.get("analytic", ""),
                flint_analytic_warm_instructions=warm.get("analytic", ""),
                flint_best_cold_method=selected,
                flint_best_warm_method=min(warm, key=warm.get),
                flint_best_cold_instructions=min(cold.values()),
                flint_best_warm_instructions=min(warm.values()),
                general_cold_flint_over_xcal=cold["general"] / x["instructions"],
                general_warm_flint_over_xcal=warm["general"] / xwarm,
                best_cold_flint_over_xcal=min(cold.values()) / x["instructions"],
                best_warm_flint_over_xcal=min(warm.values()) / xwarm,
                xcal_cold_peak_heap=x["result"]["heap_high_water_bytes"],
                flint_best_cold_peak_heap=(a if selected == "analytic" else f)["result"][
                    "heap_high_water_bytes"
                ],
            )
            t4columns = (
                "t4_flint_general_cycles",
                "t4_flint_analytic_cycles",
                "t4_flint_best_cycles",
                "t4_xcal_software_cycles",
                "t4_xcal_xacc_cycles",
                "t4_software_over_xacc",
                "t4_best_flint_over_software",
                "t4_best_flint_over_xacc",
            )
            row.update(dict.fromkeys(t4columns, ""))
            if bits == 128:
                fcycles = t4[index, "flint"]["cycles"]
                acycles = analytic_t4[index]["cycles"] if index in analytic_t4 else None
                best = min(fcycles, acycles) if acycles is not None else fcycles
                software, xacc = (t4[index, layer]["cycles"] for layer in ("software", "xacc"))
                row.update(
                    zip(
                        t4columns,
                        (
                            fcycles,
                            acycles or "",
                            best,
                            software,
                            xacc,
                            software / xacc,
                            best / software,
                            best / xacc,
                        ),
                    )
                )
            rows.append(row)
    summary = dict(
        ratio_definition="Competitor / Xcal; values above one favor Xcal. T4 software / XACC isolates the extension.",
        iss={},
        t4={},
        linked_bytes={},
    )
    for bits in (128, 512):
        summary["iss"][str(bits)] = {
            key: statistics([r[key] for r in rows if r["bits"] == bits])
            for key in (
                "general_cold_flint_over_xcal",
                "general_warm_flint_over_xcal",
                "best_cold_flint_over_xcal",
                "best_warm_flint_over_xcal",
            )
        }
    for key in ("t4_software_over_xacc", "t4_best_flint_over_software", "t4_best_flint_over_xacc"):
        summary["t4"][key] = statistics([r[key] for r in rows if r["bits"] == 128])
    # Genz family 3 does not depend on w. Keep the complete parameter grid
    # above, and also report each distinct target problem once.
    corpus = json.loads((ROOT / "data/public_calculus.json").read_text())
    distinct = {}
    for index, case in enumerate(corpus["cases"]):
        distinct.setdefault(json.dumps(case["pieces"], sort_keys=True), index)
    unique = set(distinct.values())
    summary["unique_problem_indices"] = sorted(unique)
    summary["iss_unique"] = {
        bits: {
            key: statistics(
                [r[key] for r in rows if r["bits"] == int(bits) and r["index"] in unique]
            )
            for key in summary["iss"][bits]
        }
        for bits in summary["iss"]
    }
    summary["t4_unique"] = {
        key: statistics([r[key] for r in rows if r["bits"] == 128 and r["index"] in unique])
        for key in summary["t4"]
    }
    for name in (
        "public-iss",
        "analytic-iss",
        "public-t4/software",
        "public-t4/xacc",
        "analytic-t4",
    ):
        build = read(f"build/final/{name}/build.json")
        for row in build["builds"]:
            summary["linked_bytes"][name + "/" + row["method"]] = row["size"]
    core = read("build/final/hardware/core.json")
    summary["applications"] = []
    for i in range(0, len(core), 2):
        software, hardware = core[i : i + 2]
        assert software["arguments"] == hardware["arguments"]
        assert software["output_sha256"] == hardware["output_sha256"]
        before, after = software["counters"]["cycles"], hardware["counters"]["cycles"]
        summary["applications"].append(
            dict(
                application=software["name"].removesuffix("-software"),
                arguments=" ".join(software["arguments"]),
                software_cycles=before,
                xacc_cycles=after,
                cycles_saved_percent=100 * (before - after) / before,
                imac_instructions=hardware["counters"]["xacc7"],
            )
        )
    return csv_table(rows), summary


def main():
    table, summary = tables(lambda name: json.loads((ROOT / name).read_text()))
    docs = ROOT.parent / "docs"
    (docs / "PUBLIC_RESULTS.csv").write_text(table, encoding="utf-8", newline="")
    (docs / "PUBLIC_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n")
    (docs / "CORE_RESULTS.csv").write_text(
        csv_table(summary["applications"]), encoding="utf-8", newline=""
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
