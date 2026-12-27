"""Recompute the guarded WDBench tables and figure from one pinned public projection."""
import argparse
from collections import Counter
import csv
from io import StringIO
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import diagram
from records import CASES, MODES, SWITCHES, policies, read, require


def tsv(rows):
    rows = list(rows)
    stream = StringIO()
    writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def session(s):
    rows, workers = s["samples"], s["workers"]
    statuses = Counter(r["status"] for r in rows)
    matched = [r["typed_rows"] for r in rows if r["reference"] == "match"]
    final = [worker["final"] for worker in workers]
    return dict(
        mode=s["mode"], arm=s["arm"], attempts=len(rows), matches=len(matched),
        empty=matched.count(0), nonempty=sum(n > 0 for n in matched), matched_rows=sum(matched),
        memory_limit=statuses["memory_limit"], oversized_rows=statuses["oversized_rows"],
        oversized_bytes=statuses["oversized_bytes"], starts=len(workers), restarts=len(workers) - 1,
        worker_peak_bytes=max(w["peak_bytes"] for w in final),
        max_events=sum(w["max_events"] for w in final), oom=sum(w["oom"] for w in final),
        oom_kills=sum(w["oom_kill"] for w in final),
    )


def markers(s):
    rows = s["samples"]
    plans = Counter()
    for r in rows:
        plans.update(r["trace"]["plans"])
    empty = [r for r in rows if not r["trace"]["plans"]]
    batches = [b for r in rows for b in r["trace"]["batches"]]
    events = [p for r in rows for p in r["trace"]["physical"]]
    return dict(
        mode=s["mode"], arm=s["arm"], traces=len(rows), no_plan=len(empty),
        matches_no_plan=sum(r["reference"] == "match" for r in empty),
        greedy=plans["greedy"], anchored_chain=plans["anchored-chain"],
        closed_components=plans["closed-components"], path_factor=plans["path-factor"],
        disjoint_star=plans["disjoint-star"], disjoint_loop_guards=plans["disjoint-loop-guards"],
        handoffs=sum(len(r["trace"]["handoffs"]) for r in rows),
        batches=len(batches), fixed=sum(b["reason"] == "fixed" for b in batches),
        unbound=sum(b["reason"] == "unbound" for b in batches),
        eligible=sum(b["eligible"] for b in batches), fallback=sum(b["fallback"] for b in batches),
        positive_work=sum(b["events"] > 0 for b in batches),
        **{"batch_" + k: sum(b[k] for b in batches) for k in ("rows", "events", "edges", "seeks")},
        **{k: sum(p["counters"].get(k, 0) for p in events) for k in
           ("loop_counts", "loop_examined", "loop_hits", "loop_skipped", "loop_seeks", "loop_bytes")},
    )


def matched(s):
    return {r["case"] for r in s["samples"] if r["reference"] == "match"}


def pairs():
    yield "P", "X"
    yield "X", "X-combined"
    for key in SWITCHES:
        yield "P", "P+" + key
        yield "X-" + key, "X"


def transitions(mode, sets):
    for before, after in pairs():
        left, right = sets[before], sets[after]
        groups = dict(both=left & right, gain=right - left, loss=left - right,
                      neither=set(CASES) - (left | right))
        yield dict(mode=mode, before=before, after=after,
                   **{k: len(v) for k, v in groups.items()},
                   **{k + "_cases": ",".join(q for q in CASES if q in v) for k, v in groups.items()})


def interactions(mode, sets):
    """Compare the same addition in two observed backgrounds, with one row per case."""
    for key in SWITCHES:
        for case in CASES:
            p, alone, rest, x = (int(case in sets[arm]) for arm in
                                 ("P", "P+" + key, "X-" + key, "X"))
            yield dict(mode=mode, switch=key, case=case, P=p, P_plus=alone, X_minus=rest, X=x,
                       alone=alone-p, with_others=x-rest, difference=(x-rest)-(alone-p))


def sample_markers(trace):
    if trace is None:
        return {}
    plans = trace["plans"]
    require(len(trace["batches"]) <= 1 and len(trace["physical"]) <= 1, "ambiguous marker view")
    batch = next(iter(trace["batches"]), {})
    event = next(iter(trace["physical"]), {})
    return dict(plans=",".join(f"{k}={v}" for k, v in plans.items()) or "none",
                batch_reason=batch.get("reason"), batch_rows=batch.get("rows"),
                batch_events=batch.get("events"), proof=event.get("outcome"))


def samples(cells):
    for (mode, arm), s in cells.items():
        for pos, r in enumerate(s["samples"], 1):
            markers = sample_markers(r.get("trace"))
            yield dict(mode=mode, arm=arm, position=pos, case=r["case"], start=r["start"],
                       status=r["status"], reference=r["reference"], typed_rows=r.get("typed_rows"),
                       pair=s["typed_comparison"][pos-1] if mode == "http" else None,
                       id_rows=r.get("id_rows"), observed_rows=r.get("observed_rows"),
                       answer_bytes=r.get("bytes"), http_status=r.get("http_status"),
                       aborted=int(r["aborted"]), group_peak_bytes=r["cgroup"]["peak_bytes"],
                       **{k: markers.get(k) for k in ("plans", "batch_reason", "batch_rows", "batch_events", "proof")})


def tables(cells):
    sessions = {k: session(s) for k, s in cells.items()}
    activation = [markers(s) for (_, arm), s in cells.items() if arm != "gate"]
    contrasts, effects = [], []
    for mode in MODES:
        sets = {a: matched(cells[mode, a]) for a in policies()}
        contrasts.extend(transitions(mode, sets))
        effects.extend(interactions(mode, sets))
    return sessions, activation, contrasts, effects


def render(cells):
    sessions, activation, contrasts, effects = tables(cells)
    return {
        "sessions.tsv": tsv(sessions.values()),
        "markers.tsv": tsv(activation),
        "contrasts.tsv": tsv(contrasts),
        "interactions.tsv": tsv(effects),
        "flow.svg": diagram.draw(sessions, contrasts, effects),
    }


def update(files, write=False, root=ROOT):
    for name, text in files.items():
        path = root / name
        if write:
            path.write_bytes(text.encode())
        require(path.read_bytes() == text.encode(), f"stale file {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--write", action="store_true", help="replace the four tables and figure")
    flags.add_argument("--samples", action="store_true", help="print all attempts as TSV")
    args = parser.parse_args()
    cells = read((ROOT / "observations.json.gz").read_bytes())
    if args.samples:
        sys.stdout.write(tsv(samples(cells)))
        return
    update(render(cells), args.write)
    for phase, gate in (("Preflight", True), ("Diagnostic", False)):
        pairs = Counter(p for (m, a), s in cells.items() if m == "http" and (a == "gate") == gate
                        for p in s["typed_comparison"])
        print(f"{phase} pairs   {pairs['agree']} agree, {pairs['incomplete']} incomplete")
        for mode in MODES:
            rows = [r for (m, a), s in cells.items() if m == mode and (a == "gate") == gate
                    for r in s["samples"]]
            statuses = Counter(r["status"] for r in rows)
            print(f"  {mode:4}  {statuses['ok']}/{len(rows)} matches, "
                  f"{statuses['memory_limit']} memory refusals, "
                  f"{statuses['oversized_rows']} row caps, {statuses['oversized_bytes']} byte caps")
    print("Projection, tables and diagram verified.")


if __name__ == "__main__":
    main()
