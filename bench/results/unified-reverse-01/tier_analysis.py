"""Analyze the pinned tier registration after full_packet.py audit. Standard library only."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import io
import json
from pathlib import Path

FILES = ("starts.tsv", "processes.tsv", "events.tsv", "regressions.tsv", "summary.json")
TABLES = "8568da8d21480eba7fa770cc0576faa2ec22f5710dec3bb6a4e217ccfd021849"
ARMS = ("A", "D-fixed", "D-lists", "D-tier", "D-tier-meet")
PAIRS = [("A", arm) for arm in ARMS[1:]] + list(zip(ARMS[1:-1], ARMS[2:], strict=True))
HOT = {430, 478, 540, 612}
SIZES = {"target": 697, "scans": 58}
WINDOWS = ("proof", "first", "warm")
VERDICTS = ("completed", "wrong", "timeout", "blocked", "oom", "error")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read(directory):
    bodies = [(directory / name).read_bytes().replace(b"\r\n", b"\n") for name in FILES]
    digest = sha256(b"".join(sha256(data).digest() for data in bodies)).hexdigest()
    check(digest == TABLES, "wrong registration or changed official tables")
    return [list(csv.DictReader(io.StringIO(data.decode()), dialect="excel-tab"))
            for data in bodies[:-1]] + [json.loads(bodies[-1])]


def index(rows, fields):
    keys = fields.split()
    result = {tuple(r[k] for k in keys): r for r in rows}
    check(len(result) == len(rows), "duplicate table key")
    return result


def validate_images(starts):
    schedule = [(str(t), str(i), arm) for t in range(2)
                for i, arm in enumerate(ARMS[::-1] if t else ARMS)]
    check([(r["trial"], r["position"], r["arm"]) for r in starts] == schedule, "arm order")
    images = {}
    for r in starts:
        arm, size = r["arm"], int(r["image_bytes"])
        check(r["build_status"] == "ok" and r["input_rows"] == "100000000", "build")
        check(size == sum(int(r[k]) for k in ("payload", "navigation", "replicas", "framing")),
              "storage accounting")
        identity = size, r["image_sha256"]
        check(images.setdefault(arm, identity) == identity, "image drift")
    check(images["D-tier"] == images["D-tier-meet"], "different intersection images")
    base = images["D-fixed"][0]
    for r in starts:
        if r["arm"] != "A":
            delta = int(r["image_bytes"]) - base
            check(delta == int(r["auxiliary_bytes"]) and
                  0 <= delta <= int(r["budget_bytes"]) == base // 25, "directory price")


def validate_window(rows, trial, packet, window):
    n = SIZES[packet]
    check(len(rows) == n, "partial window")
    for i, r in enumerate(rows):
        label = n - 1 - i if packet == "scans" and trial == "1" else i
        check(int(r["label"]) == label and int(r["slot"]) == i + n * (window == "warm"),
              "slot order")
        check(r["verdict"] in VERDICTS and (r["clock_unresolved"] == "True") == (r["ns"] == "0"),
              "verdict or clock")
        if r["verdict"] == "completed":
            fields = ["rows", "fold", "scalar"] + (["sha256"] if window == "proof" else [])
            check(all(r[k] == r["expected_" + k] for k in fields) and int(r["ns"]) >= 0,
                  "answer mismatch")
        if r["verdict"] in {"blocked", "timeout"}:
            check(not r["ns"], "imputed observation")


def coverage(events, processes, summary):
    proc = index(processes, "trial arm packet phase")
    check(len(proc) == 50 and len(events) == 60, "process or window count")
    counts, zeros = defaultdict(Counter), Counter()
    for (trial, arm, packet, window), rows in events.items():
        validate_window(rows, trial, packet, window)
        phase = "proof" if window == "proof" else "time"
        p = proc[trial, arm, packet, phase]
        tally = Counter(r["verdict"] for r in rows)
        key = packet + "/" + window
        counts[key].update(tally)
        unresolved = sum(r["clock_unresolved"] == "True" for r in rows)
        zeros[key] += unresolved
        yield dict(trial=trial, position=p["position"], arm=arm, packet=packet, window=window,
                   status=rows[0]["status"], process=p["process_status"], limit_s=p["limit_s"],
                   planned=len(rows), **{v: tally[v] for v in VERDICTS}, zero_clocks=unresolved,
                   timeout_labels=",".join(r["label"] for r in rows if r["verdict"] == "timeout"),
                   process_wall_ns=p["wall_ns"], process_open_ns=p["open_ns"],
                   process_rss_bytes=p["max_rss_bytes"])
    observed = {k: dict(planned=sum(v.values()), verdicts=v, clock_unresolved=zeros[k])
                for k, v in counts.items()}
    check(observed == summary["coverage"], "inconsistent denominators")


def classify(control, arm):
    if any(r["status"] != "ok" or r["verdict"] != "completed" for r in (control, arm)):
        return "unavailable"
    a, b = int(control["ns"]), int(arm["ns"])
    if not a or not b:
        return "unresolved"
    if 2 * b > 3 * a:
        return "large" if b - a > 100_000 else "over"
    return "within"


def aggregate(pairs, states):
    n = len(pairs)
    counts = Counter(states)
    resolved = n - counts["unavailable"] - counts["unresolved"]
    fields = dict(planned=n, resolved=resolved, unavailable=counts["unavailable"],
                  unresolved=counts["unresolved"], resolved_over_1_5=counts["large"] + counts["over"],
                  resolved_over_1_5_and_100us=counts["large"])
    for i, name in enumerate(("control", "arm")):
        times = sorted(int(pair[i]["ns"]) for pair in pairs) if n == resolved else []
        fields[name + "_sum_ns"] = sum(times) if times else None
        fields[name + "_p99_ns"] = times[(99 * n + 99) // 100 - 1] if times else None
    fields["speedup"] = fields["control_sum_ns"] / fields["arm_sum_ns"] if n and n == resolved else None
    return fields


def comparisons(events, regressions, frequencies):
    official = index(regressions, "trial packet window control arm group")
    for trial in ("0", "1"):
        for packet in SIZES:
            for window in WINDOWS[1:]:
                for control, arm in PAIRS:
                    left, right = (events[trial, a, packet, window] for a in (control, arm))
                    buckets = defaultdict(list)
                    for a, b in zip(left, right, strict=True):
                        check(a["label"] == b["label"], "unpaired request")
                        if control == "A":
                            frequencies[arm, packet, int(a["label"])][classify(a, b)] += 1
                        buckets["all"].append((a, b))
                        if packet == "target" and control == "A":
                            group = "four" if int(a["label"]) in HOT else "without_four"
                            buckets[group].append((a, b))
                            if a["first_occurrence"] == "True":
                                buckets["unique"].append((a, b))
                    for group, pairs in buckets.items():
                        states = [classify(a, b) for a, b in pairs]
                        stats = aggregate(pairs, states)
                        ref = official[trial, packet, window, control, arm, group]
                        for key in ("planned", "resolved", "unavailable", "unresolved",
                                    "resolved_over_1_5", "resolved_over_1_5_and_100us"):
                            check(stats[key] == int(ref[key]), "official regression mismatch")
                        yield dict(trial=trial, packet=packet, window=window, control=control,
                                   arm=arm, group=group, **stats, worst_extra_slot=ref["worst_extra_slot"],
                                   worst_extra_ns=ref["worst_extra_ns"],
                                   max_slowdown_slot=ref["max_slowdown_slot"],
                                   max_slowdown=ref["max_slowdown"])


def frequency(freq):
    for arm in ARMS[1:]:
        for packet, n in SIZES.items():
            cells = [freq[arm, packet, i] for i in range(n)]
            check(all(sum(c.values()) == 4 for c in cells), "missing repeated observation")
            total = sum(cells, Counter())
            full = [c for c in cells if not c["unavailable"] and not c["unresolved"]]
            hist = Counter(c["large"] + c["over"] for c in full)
            yield dict(arm=arm, packet=packet, planned=4*n,
                       resolved=sum(total[k] for k in ("within", "over", "large")),
                       over=total["over"] + total["large"], over_and_100us=total["large"],
                       unavailable=total["unavailable"], unresolved=total["unresolved"],
                       incomplete_labels=n-len(full), **{f"labels_over_{i}": hist[i] for i in range(5)})


def probes(events):
    for trial in ("0", "1"):
        coarse = {r["label"] for r in events[trial, "D-lists", "target", "proof"]
                  if r["reverse_prefix"] == "True" and r["hits"] == "1"}
        for arm in ARMS[2:]:
            proof = events[trial, arm, "target", "proof"]
            direct = [r for r in proof if r["reverse_prefix"] == "True"]
            joins = [r for r in proof if r["op"] in ("intersect", "intersect_count")]
            check(all(r["verdict"] == "completed" for r in proof), "incomplete target proof")
            hits = {r["label"] for r in direct if r["hits"] == "1"}
            yield dict(trial=trial, arm=arm, direct=len(direct), direct_hits=len(hits),
                       added_hits=len(hits - coarse), lost_hits=len(coarse - hits),
                       intersection_nominal_bytes=sum(int(r["read_bytes"]) for r in joins),
                       intersections=len(joins), probed=sum(int(r["lookups"]) > 0 for r in joins),
                       join_lookups=sum(int(r["lookups"]) for r in joins),
                       one_hit=sum(r["hits"] == "1" for r in joins),
                       two_hits=sum(r["hits"] == "2" for r in joins))


def draws(events):
    """The four archived operation families use fixed strides of six and nine."""
    for trial in ("0", "1"):
        for arm in ARMS:
            proof, first, warm = (events[trial, arm, "target", w] for w in WINDOWS)
            for draw in range(17):
                scan, rev = 412 + 6*draw, 513 + 9*draw
                check(proof[scan]["expected_rows"] == proof[rev]["expected_rows"], "degree")
                for label, op in ((scan, "scan"), (rev, "reverse"), (rev+1, "intersect"),
                                  (rev+2, "intersect_count")):
                    p = proof[label]
                    check(p["op"] == op, "changed draw layout")
                    yield dict(trial=trial, arm=arm, draw=draw, label=label, op=op,
                               rows=p["expected_rows"], first_occurrence=p["first_occurrence"],
                               lookups=p["lookups"], hits=p["hits"], nominal_bytes=p["read_bytes"],
                               first_ns=first[label]["ns"], warm_ns=warm[label]["ns"])


def misses(events):
    """Select by proof degree and directory miss, before looking at timings."""
    threshold = max(256, (100_000_000 + 65_535) // 65_536)
    tier = events["0", "D-tier", "target", "proof"]
    for i in range(17):
        scan, rev = 412 + 6*i, 513 + 9*i
        p = tier[scan]
        if p["hits"] != "0" or int(p["expected_rows"]) < threshold:
            continue
        for arm in ARMS[1:]:
            proof = [events[t, arm, "target", "proof"][j] for t in ("0", "1") for j in (scan, rev)]
            logical = {r["read_bytes"] for r in proof}
            check(len(logical) == 1 and all(r["hits"] == "0" or arm == "D-fixed" for r in proof),
                  "inconsistent missed run")
            pairs = [(events[t, "A", "target", w][j], events[t, arm, "target", w][j])
                     for t in ("0", "1") for w in WINDOWS[1:] for j in (scan, rev)]
            states = Counter(classify(a, b) for a, b in pairs)
            delta = ([int(b["ns"]) - int(a["ns"]) for a, b in pairs]
                     if not states["unresolved"] and not states["unavailable"] else [])
            yield dict(arm=arm, draw=i, scan=scan, reverse=rev, degree=p["expected_rows"],
                       nominal_bytes=logical.pop(), planned=len(pairs),
                       over=states["large"] + states["over"], over_and_100us=states["large"],
                       min_extra_ns=min(delta, default=None), max_extra_ns=max(delta, default=None))


def analyze(directory):
    starts, processes, raw, regression, summary = read(directory)
    validate_images(starts)
    events = defaultdict(list)
    for r in raw:
        events[r["trial"], r["arm"], r["packet"], r["window"]].append(r)
    freq = defaultdict(Counter)
    build_fields = ("trial position arm image_sha256 image_bytes payload navigation replicas framing "
                    "auxiliary_bytes budget_bytes list_count load_ns build_ns persist_ns wall_ns "
                    "max_rss_bytes temporary_peak_sampled_bytes temporary_samples").split()
    return dict(builds=[{k: r[k] for k in build_fields} for r in starts],
                coverage=list(coverage(events, processes, summary)),
                comparisons=list(comparisons(events, regression, freq)),
                frequency=list(frequency(freq)), probes=list(probes(events)), draws=list(draws(events)),
                misses=list(misses(events)))


def render(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), dialect="excel-tab", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tables", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = analyze(args.tables)
    args.output.mkdir()
    for name, rows in result.items():
        data = render(rows)
        with (args.output / (name + ".tsv")).open("xb") as output:
            output.write(data)
        print(name, len(rows), sha256(data).hexdigest())
