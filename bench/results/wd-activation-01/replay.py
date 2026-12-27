"""Replay the subset and reproduce each released table from the recorded counters."""

import argparse
import csv
from decimal import Decimal, localcontext
from io import StringIO
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from activation import CLOCKS, COUNTERS, DEMAND, ROOT, WORK, check, load

ADD = (*DEMAND, *WORK, *CLOCKS)


def ratio(x, y):
    if not y:
        return None
    with localcontext() as ctx:
        ctx.prec = 36
        return format(Decimal(x) / Decimal(y), ".9f")


def counters(batches):
    sums = {k: sum(b[k] for b in batches) for k in ADD}
    active = [b for b in batches if b["eligible"] and not b["fallback"] and b["events"] > 0]
    eligible = [b for b in batches if b["eligible"]]
    scheduler = sums["scheduler_ns"]
    internal = scheduler + sums["probe_ns"]
    return dict(
        batches=len(batches),
        eligible=len(eligible),
        fixed=sum(b["reason"] == "fixed" for b in batches),
        activated=len(active),
        fallback=sum(b["fallback"] for b in batches),
        eligible_rows=sum(b["rows"] for b in eligible),
        **sums,
        max_batch_peak_bytes=max(b["peak_bytes"] for b in batches),
        internal_ns=internal,
        scheduler_share=ratio(scheduler, internal),
        scheduler_ns_per_round=ratio(scheduler, sums["rounds"]),
        scheduler_ns_per_event=ratio(scheduler, sums["events"]),
        probe_ns_per_call=ratio(sums["probe_ns"], sums["counts"] + sums["seeks"]),
    )


def tags(i, p):
    return dict(sweep=i, mode=p["mode"], policy=p["policy"])


def queries(passes):
    for i, p in enumerate(passes, 1):
        for n, r in enumerate(p["samples"], 1):
            t = r["trace"]
            yield dict(
                **tags(i, p),
                position=n,
                case=r["case"],
                segment=r["start"],
                status=r["status"],
                reference=r["reference"],
                result_rows=r.get("result_rows"),
                id_rows=r.get("id_rows"),
                body_bytes=r.get("bytes"),
                aborted=r.get("aborted"),
                http_status=r.get("http_status"),
                worker_exit=r.get("worker_exit"),
                greedy=t["plans"]["greedy"],
                handoffs=len(t["handoffs"]),
                trace_error=t["error"],
                **counters(t["batches"]),
                **{"cgroup_" + k: v for k, v in sorted(r["cgroup"].items())},
            )


def batches(passes):
    for i, p in enumerate(passes, 1):
        for r in p["samples"]:
            for j, b in enumerate(r["trace"]["batches"], 1):
                yield dict(
                    **tags(i, p),
                    case=r["case"],
                    batch=j,
                    status=r["status"],
                    **{
                        k: b[k]
                        for k in (
                            "strategy",
                            "eligible",
                            "reason",
                            "fallback",
                            "inverse",
                            "plus",
                            *COUNTERS,
                        )
                    },
                )


def totals(passes):
    for i, p in enumerate(passes, 1):
        for scope in ("all", "without_143", "only_143"):
            rows = [
                r
                for r in p["samples"]
                if scope == "all" or (r["case"] == "c2rpqs/143") == (scope == "only_143")
            ]
            bs = [b for r in rows for b in r["trace"]["batches"]]
            statuses = {
                k: sum(r["status"] == k for r in rows)
                for k in ("ok", "timeout", "oversized_rows", "oversized_bytes")
            }
            yield dict(
                **tags(i, p),
                scope=scope,
                attempts=len(rows),
                **statuses,
                match=sum(r["reference"] == "match" for r in rows),
                incomplete=sum(r["reference"] == "incomplete" for r in rows),
                trace_errors=sum(r["trace"]["error"] is not None for r in rows),
                greedy=sum(r["trace"]["plans"]["greedy"] for r in rows),
                handoffs=sum(len(r["trace"]["handoffs"]) for r in rows),
                **counters(bs),
            )


def workers(passes):
    for i, p in enumerate(passes, 1):
        for g in p["workers"]:
            yield dict(
                **tags(i, p),
                segment=g["start"],
                reason=g["reason"],
                exit=g["worker_exit"],
                assignments=sum(r["start"] == g["start"] for r in p["samples"]),
                **g["controls"],
                **{phase + "_" + k: g[phase][k] for phase in ("ready", "final") for k in sorted(g[phase])},
            )


def pages(passes):
    for i, p in enumerate(passes, 1):
        for phase, z in zip(("before", "after"), p["residency"], strict=True):
            for name, r in sorted(z["files"].items()):
                yield dict(
                    **tags(i, p),
                    phase=phase,
                    file=name,
                    file_bytes=r["bytes"],
                    page_bytes=z["page_size"],
                    pages=r["pages"],
                    resident_pages=r["resident"],
                    advise_requested=z["advise_requested"],
                )


VIEWS = {
    "totals": (totals, 42),
    "queries": (queries, 140),
    "batches": (batches, 154),
    "workers": (workers, 20),
    "pages": (pages, 168),
}


def table(passes, name):
    make, n = VIEWS[name]
    rows = list(make(passes))
    check(len(rows) == n, "wrong table denominator")
    sink = StringIO()
    # End each TSV row with a required identifier. Missing measurements can
    # then stay blank without a trailing tab that editors might strip.
    fields = [key for key in rows[0] if key != "sweep"] + ["sweep"]
    writer = csv.DictWriter(sink, fieldnames=fields, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for row in rows:
        check(row.keys() == rows[0].keys(), "column drift")
        writer.writerow(row)
    return sink.getvalue().encode("ascii")


def verify_tables(passes, folder):
    check(
        not folder.is_symlink() and {x.name for x in folder.iterdir()} == {s + ".tsv" for s in VIEWS},
        "table roster",
    )
    for name in VIEWS:
        file = folder / (name + ".tsv")
        check(not file.is_symlink() and file.read_bytes() == table(passes, name), "table mismatch " + name)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--export", type=Path, help="Write a fresh directory for independent comparison")
    cli.add_argument("--view", choices=VIEWS)
    args = cli.parse_args()
    passes = load()
    if args.export:
        args.export.mkdir()
        for name in VIEWS:
            with (args.export / (name + ".tsv")).open("xb") as f:
                f.write(table(passes, name))
        verify_tables(passes, args.export)
    else:
        verify_tables(passes, ROOT / "tables")
    if args.view:
        sys.stdout.buffer.write(table(passes, args.view))
    else:
        print("14 diagnostic sweeps, 140 assignments, 154 batches, 20 worker segments")
        for scope in ("all", "without_143", "only_143"):
            rows = [r for r in totals(passes) if r["scope"] == scope]
            print(
                scope,
                " ".join(
                    f"{k}={sum(r[k] for r in rows)}"
                    for k in (
                        "attempts",
                        "match",
                        "incomplete",
                        "eligible",
                        "fixed",
                        "activated",
                        "fallback",
                    )
                ),
            )


if __name__ == "__main__":
    main()
