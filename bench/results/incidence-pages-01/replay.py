"""Recheck public CSV evidence and recalculate all paired and unpaired contrasts."""

from pathlib import Path
import argparse
from hashlib import sha256
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired
import rank
from evidence import (
    BASES,
    CASES,
    LABELS,
    RANK,
    DATA,
    HERE,
    json_read,
    json_write,
    read_csv,
    require,
    write_csv,
)

PAGE_FIELDS = {
    "page_middle_ns": "middle_page_ns",
    "pages_seven_ns": "seven_pages_ns",
    "view_and_seven_ns": "view_seven_ns",
    "pages_open_view_first_ns": "open_view_first_ns",
    "pages_open_view_seven_ns": "open_view_seven_ns",
    "pages_process_ns": "wall_ns",
    "pages_peak_rss": "max_rss_bytes",
}


def verify_tree():
    with (HERE / "SHA256SUMS").open(encoding="ascii") as f:
        for line in f:
            digest, name = line.rstrip("\n").split("  ", 1)
            relative = Path(name)
            require(not relative.is_absolute() and ".." not in relative.parts, "Bad path")
            require(sha256((HERE / relative).read_bytes()).hexdigest() == digest, f"Digest of {name}")


def checks(root):
    p, tables, files = paired.load(root / "extract")
    medians = paired.check_schedule(p, tables)
    phases = paired.groups(tables["processes"], "slot", "phase")
    calls = paired.groups(tables["calls"], "slot", "phase")
    pages = paired.groups(tables["pages"], "slot")
    fresh = 0
    for r, record in zip(tables["runs"], read_csv(root / "receipts.csv"), strict=True):
        paired.check_slot(r, p, phases, calls, pages)
        c = p["cases"][r["case"]]
        for k in ("slot", "proof_from", "image_sha256"):
            require(r[k] == record[k], "Proof identity")
        require(int(record["fresh"]) == int(r["proof_from"] == r["slot"]), "Invalid reuse")
        fresh += int(record["fresh"])
        require(record["certificate_sha256"] == c["certificate"]["sha256"], "Factor certificate")
        for i, page in enumerate(c["pages"]):
            require(record[f"page_{i}"] == page["sha256"], "Page digest")
        require(int(r["flat_answer_bytes"]) == c["count"] * 24, "Flat ID size")
        for phase in ("scan", "view", "jump", "probe"):
            if phase == "probe" and r["arm"] not in BASES:
                continue
            require(r[phase + "_cumulative_4_ns"] <= r[phase + "_process_ns"], "Phase clock")
        require(int(r["pages_open_view_seven_ns"]) <= r["pages_process_ns"], "Page clock")
    require(len({r["image_sha256"] for r in tables["runs"]}) == fresh, "Image or proof count")
    checks = dict(
        version=p["rect_version"],
        slots=len(tables["runs"]),
        calls=len(tables["calls"]),
        pages=len(tables["pages"]),
        fresh=fresh,
        summary_medians=medians,
        contrast_ratios=paired.check_existing(tables),
        public_plan=files["plan.json"],
    )
    return p, tables, checks


def marginal(label, runs):
    for (case, arm), sample in sorted(paired.groups(runs, "case", "arm").items()):
        fields = {m: median(float(r[m]) for r in sample) for m in paired.METRICS}
        yield dict(panel=label, case=case, arm=arm, n=len(sample), **fields)


def external(panels, entries):
    """Separate panels do not share rounds. This compares observed medians only."""
    by_reader = paired.groups(entries, "case", "arm", "strategy")
    for row in panels:
        if row["arm"] != "dual-stars-auto":
            continue
        case = row["case"]
        for ref in BASES:
            for treatment_key, control_key in PAGE_FIELDS.items():
                modes = {m: [int(x[control_key]) for x in by_reader[case, ref, m]] for m in RANK}
                medians = {m: median(values) for m, values in modes.items()}
                chosen = min(medians, key=medians.get)
                # Sensitivity only. Each per-round minimum uses a complete
                # method for the selected metric, never parts of two methods.
                per_round = median(min(z) for z in zip(*modes.values(), strict=True))
                cost = row[treatment_key]
                yield dict(
                    panel=row["panel"],
                    case=case,
                    metric=treatment_key,
                    native=ref,
                    best_fixed_mode=chosen,
                    treatment_median=cost,
                    native_median=medians[chosen],
                    marginal_ratio=cost / medians[chosen],
                    optimistic_native_median=per_round,
                    optimistic_ratio=cost / per_round,
                )


def analyze(data, output):
    scope = json_read(data / "scope.json")
    require(
        scope == {"same_boot_in_original_plans": True, "same_native_reader_in_panels": True},
        "Experiment scope changed",
    )
    claims, summary, contrasts = {}, [], []
    plans, audits = [], {}
    for label in LABELS:
        plan, t, audits[label] = checks(data / label)
        plans.append(plan)
        claims[label] = t["runs"]
        summary.extend(marginal(label, t["runs"]))
        contrasts.extend(dict(panel=label, **c) for c in paired.contrasts(plan, t))
    a, b = plans
    require(a["cases"] == b["cases"] and a["jobs"] == b["jobs"], "Case or schedule drift")
    require(a["binaries"]["native"] == b["binaries"]["native"], "Native binary mismatch")
    require(a["binaries"]["rect"] != b["binaries"]["rect"], "No change in rectangle binary")
    for u, v in zip(*claims.values(), strict=True):
        require(u["image_sha256"] == v["image_sha256"], "Layout drift across panels")
    entries, rounds = rank.check(data / "rank", a, claims["initial"])
    audits["rank"] = dict(
        slots=len(entries),
        rounds=len(rounds),
        pages=7 * len(entries),
        cases=len(CASES),
        methods=len(RANK),
    )
    output.mkdir()
    json_write(output / "qa.json", audits)
    write_csv(output / "arm-medians.csv", summary)
    write_csv(output / "paired.csv", contrasts)
    write_csv(output / "rank-medians.csv", rank.marginal(entries))
    write_csv(output / "rank-paired.csv", rank.compare(entries, rounds))
    write_csv(output / "unpaired.csv", external(summary, entries))
    return audits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    verify_tree()
    audits = analyze(DATA, args.destination)
    for label, audit in audits.items():
        print(label, audit["slots"], "slots,", audit["pages"], "page requests")


if __name__ == "__main__":
    main()
