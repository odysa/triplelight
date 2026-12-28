"""Reproduce a closed six-arm WDBench panel from public durations and labels."""

import argparse
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from estimates import contrasts, pairs, sensitivity, summary
from receipt import check_records, provenance, read, require, same


@dataclass
class Stage:
    phase: str
    sessions: list
    calls: list
    traces: list

    @classmethod
    def load(cls, phase):
        traces = read("diagnostic/activation.jsonl") if phase == "diagnostic" else []
        return cls(phase, read(f"{phase}/sessions.jsonl"), read(f"{phase}/calls.jsonl"), traces)

    def validate(self):
        check_records(self.phase, self.sessions, self.calls, self.traces)


def verify_manifest():
    seen = set()
    for row in (ROOT / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        expected, name = row.split("  ", 1)
        path = ROOT / name
        require(name not in seen and path.is_relative_to(ROOT) and ".." not in path.parts
                and not path.is_symlink() and path.is_file(), "manifest entry")
        require(sha256(path.read_bytes()).hexdigest() == expected, f"checksum for {name}")
        seen.add(name)
    require({"experiment.json", "schedule.json", "timing/calls.jsonl",
             "diagnostic/calls.jsonl", "earlier/receipt.json"} <= seen, "missing receipt")


def derive():
    provenance()
    expected = {}
    timing = Stage.load("timing")
    for stage in (Stage.load("diagnostic"), timing):
        stage.validate()
        expected[f"{stage.phase}/summary.json"] = summary(stage.sessions, stage.calls, stage.phase)
    matched = list(pairs(timing.sessions, timing.calls))
    effects = list(contrasts(matched))
    primary = [v for v in effects if v["primary"]]
    carry = list(sensitivity(timing.sessions, effects))
    require((len(matched), len(effects), len(primary), len(carry)) == (1728, 576, 4, 48),
            "contrast count")
    expected["timing/pairs.jsonl.gz"] = matched
    expected["timing/contrasts.jsonl.gz"] = effects
    expected["timing/primary.json"] = {"main_over_all": primary, "supported": True}
    expected["timing/carry.jsonl.gz"] = carry
    for name, data in expected.items():
        same(data, read(name), name)
    return expected


def tsv(keys, rows):
    fields = keys.split()

    def show(v):
        if v is None:
            return "-"
        if isinstance(v, float):
            return f"{v:.9g}"
        return str(v)

    lines = ["\t".join(fields)]
    lines.extend("\t".join(show(row[key]) for key in fields) for row in rows)
    return ("\n".join(lines) + "\n").encode("ascii")


def tables(derived):
    tests = derived["timing/contrasts.jsonl.gz"]
    matched = derived["timing/pairs.jsonl.gz"]
    rates = derived["timing/summary.json"]
    effects = [dict(row, omit_min=min(row["omit"]), omit_max=max(row["omit"])) for row in tests]
    losses = [row for row in matched if row["candidate_minus_control_ns"] > 0]
    return {
        "comparisons.tsv": tsv(
            "mode cache control candidate scope primary assigned_pairs complete_pairs geomean "
            "median minimum maximum omit_min omit_max wins ties losses faster slower "
            "control_earlier candidate_earlier", effects),
        "regressions.tsv": tsv(
            "mode cache block control candidate case query_position control_slot candidate_slot "
            "control_ns candidate_ns candidate_minus_control_ns slower_1_5", losses),
        "latency.tsv": tsv(
            "mode cache arm assigned issued complete_bodies observed_matches clock_support "
            "p50_ns p95_ns p99_ns successful_native_ns successful_cpu_us", rates["pass_rates"]),
        "throughput.tsv": tsv(
            "mode arm sessions assigned issued observed_matches inner_ns outer_ns "
            "inner_verified_qps outer_verified_qps peak_bytes", rates["windows"]),
    }


def negative_tests():
    def reject(phase, change):
        stage = Stage.load(phase)
        change(stage)
        try:
            stage.validate()
        except ValueError:
            return
        raise ValueError("corrupt input accepted")

    reject("timing", lambda s: s.calls.pop())
    reject("timing", lambda s: s.calls.reverse())
    reject("timing", lambda s: s.calls[0].update(native_ns=0))
    reject("timing", lambda s: s.calls[0].update(verified=False))
    reject("timing", lambda s: s.calls[0].update(reference="mismatch"))
    reject("timing", lambda s: s.sessions[1].update(resident_before=1))
    reject("timing", lambda s: s.sessions[1].update(workers=2))
    reject("diagnostic", lambda s: s.calls[0].update(wall_ns=1))
    reject("diagnostic", lambda s: s.traces[0].update(events=[{}]))
    reject("diagnostic", lambda s: s.traces[12].update(admitted=[]))


def export(out, derived, reports):
    out.mkdir()
    for name, body in reports.items():
        (out / name).write_bytes(body)
    for name, data in derived.items():
        target = out / name.removesuffix(".gz")
        target.parent.mkdir(exist_ok=True)
        rows = data if target.suffix == ".jsonl" else [data]
        with target.open("x", encoding="ascii", newline="") as file:
            for row in rows:
                file.write(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False))
                file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true", help="also check ten corruption cases")
    parser.add_argument("--output", type=Path, help="expand all results into a new directory")
    args = parser.parse_args()
    verify_manifest()
    derived = derive()
    reports = tables(derived)
    for name, body in reports.items():
        require(body == (ROOT / "tables" / name).read_bytes(), f"table {name}")
    if args.self_test:
        negative_tests()
        print("Ten corruption checks passed")
    if args.output:
        export(args.output, derived, reports)
    print("Earlier diagnostic blocked at 8/12. Separate study admitted 12/12.")
    print("Verified 72 diagnostic calls and 864 timed calls, 1,728 pairs and 576 contrasts")
    for row in derived["timing/primary.json"]["main_over_all"]:
        lo, hi = min(row["omit"]), max(row["omit"])
        print(f"{row['mode']} {row['cache']} main/all {row['geomean']:.5f} "
              f"(leave-one-block-out {lo:.5f} to {hi:.5f})")


if __name__ == "__main__":
    main()
