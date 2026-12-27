"""Graph-free replay for the optional embedded Rust JSON extension."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as prior

BASE = "d50bf45f1680367ea69dd8df505353e9c80ba9868b7b32a32ebd50111915e10e"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def references():
    need(prior.EVIDENCE == BASE, "unexpected baseline")
    old = prior.load()
    prior.validate(old)
    return old["gate_reference"], old["count_reference"]


def grade(cells):
    return [sum(isinstance(c, list) for c in cells), cells.count("different"), cells.count(None)]


def validate_start(start, slot, complete, status, reference):
    need(set(start) == {"slot", "arm", "block", "order", "status", "exits", "ready", "terminal",
                        "gate", "first", "repeat"}, "start fields")
    reverse = slot >= 4
    schedule = (slot, prior.ARMS[slot], slot // 2, "reverse" if reverse else "forward")
    need(tuple(start[k] for k in ("slot", "arm", "block", "order")) == schedule, "assignment")
    need(start["status"] == status, "failure order")
    exits = start["exits"]
    need(type(exits) is list and len(exits) <= 2 and all(type(x) is int for x in exits)
         and (len(exits) < 2 or exits[0] == 0), "stage exits")
    ready, term = start["ready"], start["terminal"]
    need(type(ready) is bool and term in {"closed", "blocked", "different", "interrupted",
                                          "malformed", "oversize"}, "terminal")
    need(len(start["first"]) == len(start["repeat"]) == 15, "missing assignments")
    cells = [start["gate"]] + start["first"] + start["repeat"]
    gate, refs = reference
    expected = [gate] + 2 * (refs[::-1] if reverse else refs)
    stop = False
    for cell, count in zip(cells, expected, strict=True):
        if cell is None:
            stop = True
        else:
            need(ready and not stop and exits[:1] == [0], "reply after stop")
            if cell == "different":
                stop = True
            else:
                need(type(cell) is list and len(cell) == 2 and type(cell[1]) is int
                     and cell[1] == count, "count mismatch")
                if complete:
                    need(type(cell[0]) is int and cell[0] > 0, "missing time")
                else:
                    need(cell[0] is None, "failed panel disclosed time")
    matched, wrong, missing = grade(cells)
    need((wrong == 1) == (term == "different"), "wrong-answer status")
    need(term != "closed" or (matched == 31 and ready), "premature close")
    need(term != "oversize" or (missing == 31 and not ready), "capture limit")
    need(not ready or exits[:1] == [0], "ready before create")
    if status == "ok":
        need(term == "closed" and exits == [0, 0], "unfinished worker")
    elif status == "blocked":
        need(term == "blocked" and not ready and missing == 31 and not exits, "blocked worker ran")
    else:
        need(term != "blocked", "missing failure")


def validate(data):
    ref = references()
    need(set(data) == {"schema", "baseline", "attempts"} and data["schema"] == 1
         and data["baseline"] == BASE and data["attempts"], "extension header")
    for n, trial in enumerate(data["attempts"], 1):
        need(set(trial) == {"api", "attempt", "starts"} and trial["api"] == "rust-json"
             and trial["attempt"] == n, "attempt sequence")
        starts = trial["starts"]
        need(len(starts) == 8, "eight starts")
        failures = [i for i, s in enumerate(starts) if s["status"] == "failed"]
        need(len(failures) <= 1, "multiple failures")
        end = failures[0] if failures else 8
        for i, start in enumerate(starts):
            status = "ok" if i < end else "failed" if i == end else "blocked"
            validate_start(start, i, end == 8, status, ref)


def report(data):
    validate(data)
    lines = ["# Embedded Rust JSON", "",
             "Every recorded attempt is separate. TL denotes TripleLight and OX denotes Oxigraph.",
             "Only complete attempts qualify for timing. Each ledger count includes all assignments.", ""]
    for trial in data["attempts"]:
        starts = trial["starts"]
        ok, failed, blocked = [sum(s["status"] == q for s in starts) for q in ("ok","failed","blocked")]
        gates = [s["gate"] for s in starts]
        queries = [cell for s in starts for p in prior.PHASES for cell in s[p]]
        lines += [f"## Attempt {trial['attempt']}", "",
                  f"Starts finished {ok}, failed {failed}, blocked {blocked}.", "",
                  "| Population | Exact | Different | Ungraded |",
                  "|---|---|---|---|"]
        for name, cells in (("Graph gates", gates), ("SELECTs", queries)):
            lines.append(f"| {name} | " + " | ".join(map(str, grade(cells))) + " |")
        if failed:
            stop = next(s for s in starts if s["status"] == "failed")
            lines += ["", f"Slot {stop['slot']} ({stop['arm']}) failed. Its transcript status was "
                      f"{stop['terminal']}. Timing is withheld for this entire attempt.", ""]
            continue
        lines += ["", "| Sweep | Arm | Calls | p50 µs | p95 µs | p99 µs | Sum ms | Calls per service second |",
                  "|---|---|---|---|---|---|---|---|"]
        for phase in prior.PHASES:
            for arm in ("TL","OX"):
                times = prior.clocks(starts, arm, phase)
                quantiles = " | ".join(f"{x/1000:.3f}" for x in prior.dist(times))
                lines.append(f"| {phase} | {arm} | {len(times)} | {quantiles} | "
                             f"{sum(times)/1e6:.3f} | {1e9*len(times)/sum(times):,.2f} |")
        lines += ["", "| Sweep | Median geo | Median sum ratio | TL lower | OX lower | Ties | "
                  "0 TL first forward | 1 OX first forward | 2 OX first reverse | 3 TL first reverse |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for phase in prior.PHASES:
            blocks = prior.comparisons(starts, phase)
            geo = [b["geo"] for b in blocks]
            counts = [sum(row[k] for row in blocks) for k in ("tl","ox","ties")]
            fields = [phase, f"{median(geo):.3f}", f"{median(b['sums'] for b in blocks):.3f}",
                      *map(str, counts), *[f"{r:.3f}" for r in geo]]
            lines.append("| " + " | ".join(fields) + " |")
        lines += ["", "Ratios divide OX duration by TL duration. Each block contributes one geometric "
                  "mean of 15 matched ratios. The last four columns preserve chronological block order.",
                  "The empirical p99 is the largest of 60 durations. The rate excludes gaps and setup.", ""]
    return "\n".join(lines)


def replay(pin):
    raw = (HERE / "rust.json").read_bytes()
    need(hashlib.sha256(raw).hexdigest() == pin, "projection digest")
    return report(json.loads(raw))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pin", required=True)
    print(replay(parser.parse_args().pin), end="")
