"""Offline replay of the frozen wd-guards-01 public projection. No worker or corpus access."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "results/wd-guards-01"
PUBLIC = "c9c008920395fe4954aa3f8495de228f4680f945979effd5c198e48cbc179276"
IDENTITY = "3b7f92705d2a4dd9a6e617812247094685fbac97dbaa1ea62a4132ba5a5519e9"
ANSWERS = "092a2777aad9697b845c858b00b4f44f08f2660e7f9c0d03ad55850b80d6b7c1"
GUARDS = ("off", "star", "loop", "both")
BUILDS = ("W5", "J71")
SCHEDULE = [mode + "/" + guard for mode in ("ids", "http") for guard in GUARDS]
CASES = ["multiple_bgps/171", "c2rpqs/273", "paths/201", "multiple_bgps/139", "c2rpqs/6", "c2rpqs/462",
         "c2rpqs/217", "paths/128", "c2rpqs/464", "c2rpqs/176", "c2rpqs/152"]
EMPTY_PROOFS = {"multiple_bgps/171": "star", "multiple_bgps/139": "loop"}
ADDITIONAL = {"c2rpqs/462": "chain", "paths/128": "chain", "c2rpqs/176": "product"}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def signature(value):
    raw = json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()
    return sha256(raw).hexdigest()


def load(path):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == PUBLIC, "public artifact digest")
    return json.loads(raw)


def identity(data):
    # This separate commitment binds the controls, build and input files while
    # leaving the slot verdicts and trace joins to be recomputed below.
    meta = {k: v for k, v in data.items() if k not in ("builds", "answers", "traces")}
    require(list(data["builds"]) == list(BUILDS), "build order")
    for name, build in data["builds"].items():
        require(list(build["runs"]) == SCHEDULE, "interface and guard order")
        meta[name] = {k: v for k, v in build.items() if k != "runs"}
        meta[name]["files"] = {k: row["files"] for k, row in build["runs"].items()}
    require(signature(meta) == IDENTITY, "source, archive or control drift")
    require(list(data["answers"]) == CASES and signature(data["answers"]) == ANSWERS, "V3 reference pins")


def physical(event, plan, rows):
    axis, mode, outcome = (event[k] for k in ("axis", "mode", "outcome"))
    fields = {"axis", "mode", "outcome", "counters"}
    require(event.keys() == (fields | {"consumer"} if axis == "product" else fields), "event fields")
    c = event["counters"]
    require(all(type(n) is int and 0 <= n < 2**64 for n in c.values()), "non-integral work")
    if axis == "disjoint":
        require(rows == 0, "empty proof on a nonempty answer")
        if mode == "1":
            require(plan == "disjoint-star" and outcome == "empty_star" and c == {"out": 0},
                    "star evidence")
            return "star"
        require(plan == "disjoint-loop-guards" and mode == "loop-guards" and outcome == "Exhausted",
                "loop evidence")
        names = {"loop_" + k for k in "counts rows loaded examined hits skipped seeks bytes".split()}
        require(c.keys() == names and c["loop_counts"] == 1 and 0 < c["loop_rows"] <= 1 << 24
                and c["loop_rows"] == c["loop_loaded"] == c["loop_examined"]
                and c["loop_hits"] == c["loop_skipped"] == c["loop_seeks"] == 0
                and c["loop_bytes"] >= 4096*24 + 8, "incomplete diagonal work")
        return "loop"
    require(c["out"] == rows and min(c.values()) > 0, "incorrect output or missing work")
    if axis == "chain":
        terms = ("seeks", "probes", "seeds", "arrivals", "transfers", "staged_rows")
        require(plan == "anchored-chain" and mode == "paid-pivots" and outcome == "Complete"
                and c.keys() == {"work", "out", *terms} and c["staged_rows"] == rows
                and sum(c[k] for k in terms) <= c["work"], "unpaid chain work")
    else:
        require(axis == "product" and plan == "anchor-product" and mode == "anchors"
                and event["consumer"] == "select" and outcome == "accepted"
                and c.keys() == set("bits cells components counts keys leaf_ids leaves links out passes witnesses".split())
                and c["components"] >= 2 and c["passes"] == 2 and c["cells"] >= rows, "product work")
    return axis


def observation(entry, expected, trace):
    status, answer, _ = entry
    if status == "ok":
        require(signature(answer) == signature(expected), "typed row, bag or blank disagreement")
    else:
        require(status == "memory_limit" and answer is None, "invalid refusal")
    require(trace.keys() == {"plans", "handoffs", "physical", "batches"} and trace["handoffs"] == []
            and all(type(n) is int and n == 1 for n in trace["plans"].values()),
            "unexpected diagnostic")
    if trace["physical"]:
        require(status == "ok" and len(trace["physical"]) == len(trace["plans"]) == 1
                and trace["batches"] == [], "ambiguous proof")
        plan = next(iter(trace["plans"]))
        return physical(trace["physical"][0], plan, expected[0])
    # The width-only anchored-chain plan has no paid-pivots counters.
    require(trace["plans"] in ({}, {"path-factor": 1}, {"closed-components": 1}, {"anchored-chain": 1}),
            "unpaired plan")
    if trace["batches"]:
        unbound = dict(strategy="meeting", reason="unbound", eligible=False, fallback=False, inverse=False, plus=False,
                       rows=1, sources=0, targets=0, pairs=0, events=0, edges=0, seeks=0, rounds=0, counts=0, peak_bytes=0)
        require(signature(trace["batches"]) == signature([unbound]) and status == "memory_limit"
                and not trace["plans"], "unexpected CRJ batch")
    return None


def change(a, b):
    return dict(gained=[k for k in CASES if a[k][0] != "ok" and b[k][0] == "ok"],
                lost=[k for k in CASES if a[k][0] == "ok" and b[k][0] != "ok"],
                changed_signatures=[k for k in CASES if a[k][2] != b[k][2]])


def replay(data):
    identity(data)
    traces = data["traces"]
    require(all(signature(v) == k for k, v in traces.items()), "trace digest")
    observed, uses, panels, counts = {}, set(), {}, Counter()
    for name, build in data["builds"].items():
        runs = {}
        for tag, run in build["runs"].items():
            mode, guard = tag.split("/")
            slots = run["observations"]
            require(run.keys() == {"files", "observations"} and list(slots) == CASES, "ordered panel")
            for key, entry in slots.items():
                pin = entry[2]
                require(pin in traces, "missing trace")
                uses.add(pin)
                found = observation(entry, data["answers"][key], traces[pin])
                counts[name, entry[0]] += 1
                target = EMPTY_PROOFS.get(key)
                if target:
                    enabled = guard in (target, "both")
                    require(found == (target if enabled else None) and (entry[0] == "ok") == enabled,
                            "individual, opposite, off or combined proof differs")
                elif key in ADDITIONAL:
                    require(found == (ADDITIONAL[key] if name == "J71" else None)
                            and (entry[0] == "ok") == (name == "J71"), "wrong cross-build observation")
                else:
                    require(found is None and entry[0] == "ok", "different non-target outcome")
                if found:
                    require(observed.setdefault(key, pin) == pin, "inconsistent physical markers")
            if mode == "ids":
                runs[guard] = slots
            else:
                require(signature(runs[guard]) == signature(slots), "interfaces differ")
        panels[name] = runs
    require(uses == traces.keys(), "unused diagnostic")
    report = {}
    for name, runs in panels.items():
        contrasts = {}
        for a, b in combinations(GUARDS, 2):
            pair = change(runs[a], runs[b])
            require(set(pair["changed_signatures"]) == set(pair["gained"] + pair["lost"]),
                    "additional within-build trace drift")
            contrasts[a+" to "+b] = pair
        report[name] = dict(matches=counts[name, "ok"], memory_limits=counts[name, "memory_limit"],
                            matched_per_interface={g: sum(v[0] == "ok" for v in rows.values())
                                                   for g, rows in runs.items()}, contrasts=contrasts)
    across = {g: change(panels["W5"][g], panels["J71"][g]) for g in GUARDS}
    require(all(row["changed_signatures"] == row["gained"] == list(ADDITIONAL) and not row["lost"]
                for row in across.values()), "cross-build drift")
    return dict(interfaces_equal=True, builds=report, W5_to_J71=across,
                observed={k: traces[observed[k]]["physical"][0] for k in CASES if k in observed})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", nargs="?", type=Path, default=ROOT / "evidence.json")
    args = cli.parse_args()
    try:
        result = replay(load(args.path))
    except (OSError, TypeError, KeyError, ValueError, IndexError) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
