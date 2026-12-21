#!/usr/bin/env python3
"""Check pooled schedules, physical byte identities and logical insertion and permutation volume."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path

from check_output import original, priced
from output_schedule import ENTRY, Trace
from output_trial import SETTINGS, cases
from pool_bound import certify
from pool_model import OVERHEAD, PAGE, PAGES, SLOTS, baseline, pooled
from pool_trial import REVISION, VERSION, MODES
from pos_oracle import greedy
from pos_stream import CONTROLS
from stream_certificate import require


def line(name, facts):
    return "pos_" + name + "".join(f" {key}={value}" for key, value in facts.items())


def observed_layout(events, layouts):
    event, = [s for s in events if s.startswith("pos_pool ")]
    values = {a: b for token in event.split()[1:] for a, b in [token.split("=")]}
    sizes = {name: int(values[name]) for name in ("interval", "controller", "metadata")}
    require(16 <= sizes["interval"] <= 32 and
            SLOTS*sizes["interval"] <= sizes["controller"] and
            sizes["controller"] + 8*PAGES <= sizes["metadata"] <= OVERHEAD,
            "invalid metadata accounting")
    layouts.add(tuple(sizes.items()))
    return sizes


def reference(graph, snapshot):
    frames, expected, opening, peak = original(graph, snapshot)
    for case, (control, price) in SETTINGS.items():
        common, old = priced(case, frames, opening, peak)
        if old["admitted"]:
            selected = greedy(frames, *(price or (0, 0))) if control == "share" else set()
            trace = Trace(tuple(f.physical for f in frames),
                          tuple(ENTRY + (22 if i in selected else f.local)
                                for i, f in enumerate(frames)))
            model = pooled(trace)
            body = sum(trace.sizes) - ENTRY * len(frames)
            require(expected[case]["bytes"] == sum(trace.sizes) + 56, "bad prior file size")
            summary = dict(body=body, directory=ENTRY * len(frames), header_footer=56)
            yield case, dict(pos=expected[case]), common, old, trace, model, summary
        else:
            yield case, {}, common, old, None, None, None


def predict(row, spec, layouts):
    mode = row["mode"]
    _, files, common, old, trace, model, emitted = spec
    if not files:
        require(row["events"] == common["off"], "incorrect veto")
        return None
    pool, copies = model
    if mode == "off":
        events = common["off"][:-1]
        policy = "off"
    else:
        events = common["auto"][:-2]
        policy = old["winner"]
    if mode in ("pool", "mixed"):
        if mode == "pool":
            events = events[:7]  # pricing, placement and original forecast
        memory = observed_layout(row["events"], layouts)
        facts = dict(scenario="configured", page=PAGE, pages=PAGES, intervals=SLOTS,
                     **memory, **pool)
        events.append(line("pool", facts))
        if mode == "pool" or pool["runs"] < old["runs"][policy]:
            policy = "pool"
    runs = pool["runs"] if policy == "pool" else old["runs"][policy]
    if mode != "off":
        events.append(line("choice", dict(scenario="configured",
                           slots=policy if policy != "off" else 0, runs=runs)))
    if policy == "pool":
        events.extend((line("copies", copies), line("emitted", emitted)))
    else:
        copies = baseline(trace, policy)
        events.append(line("baseline", copies))
    events.append(line("writes", dict(payload_directory=2*runs, header_footer=2)))
    if row["events"] != events:
        mismatches = [(a, b) for a, b in zip(row["events"], events) if a != b]
        raise ValueError(f"wrong events for {row['graph']} {row['case']} {mode}: {mismatches[:1]}")
    return dict(policy=policy, runs=runs, writes=2*runs+2, emitted=sum(emitted.values()),
                copies=copies, peak_rss=row["peak_rss_bytes"])


def check(path):
    data = iter(map(json.loads, gzip.decompress(path.read_bytes()).splitlines()))
    setup = next(data)
    require(setup["kind"] == "setup" and setup["version"] == VERSION
            and setup["revision"] == REVISION and set(setup["snapshots"]) == set(CONTROLS),
            "wrong pooled capture")
    reference_rows = {}
    for graph in CONTROLS:
        for spec in reference(graph, setup["snapshots"][graph]):
            reference_rows[graph + "/" + spec[0]] = spec
    totals = {mode: Counter() for mode in MODES}
    result, layouts = {}, set()
    vetoes = outputs = 0
    for tags in cases(MODES):
        row = next(data)
        require(row["kind"] == "output" and all(row[k] == v for k, v in tags.items())
                and row["returncode"] == 0 and "failure" not in row and row["wall_ns"] > 0
                and row["peak_rss_bytes"] > 0, "failed worker")
        key = row["graph"] + "/" + row["case"]
        spec = reference_rows[key]
        require(row["files"] == spec[1], "changed file bytes or unexpected output")
        observed = predict(row, spec, layouts)
        mode = row["mode"]
        result.setdefault(key, {})[mode] = observed
        if observed is None:
            vetoes += 1
            continue
        outputs += 1
        total = totals[mode]
        for k in ("runs", "writes", "emitted"):
            total[k] += observed[k]
        for k in ("inserted", "moved", "total"):
            total[k] += observed["copies"][k]
        total["peak_rss"] = max(total["peak_rss"], observed["peak_rss"])
        total["wins"] += int(observed["runs"] < spec[3]["runs"][spec[3]["winner"]])
        total["losses"] += int(observed["runs"] > spec[3]["runs"][spec[3]["winner"]])
    require(next(data) == dict(kind="complete", stable=True, failed=0)
            and next(data, None) is None, "incomplete pool trial")
    require(len(layouts) == 1, "changing pool metadata")
    bounds = {key: certify(reference_rows[key][4], outputs_for_case["mixed"]["runs"])
              for key, outputs_for_case in result.items() if outputs_for_case["mixed"]}
    aggregate = {name: sum(b[name] for b in bounds.values())
                 for name in ("capacity", "lower", "observed")}
    return dict(summary=dict(outputs=outputs, vetoes=vetoes, metadata=dict(layouts.pop()),
                             totals=totals, bounds=aggregate), cases=result, bounds=bounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--details", type=Path)
    args = parser.parse_args()
    report = check(args.path)
    if args.details:
        with args.details.open("x") as out:
            json.dump(report, out, indent=2)
    print(json.dumps(report["summary"], indent=2))
