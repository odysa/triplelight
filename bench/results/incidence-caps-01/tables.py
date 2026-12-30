"""Descriptive statistics on observed prefixes and signed same-position changes."""

from collections import Counter, defaultdict
from receipts import ARMS, N, check

FAILURES = (
    "timeout",
    "client_timeout",
    "transport_error",
    "memory_limit",
    "oversized_rows",
    "oversized_bytes",
    "unsupported_bnode",
)


def tsv(rows):
    fields = list(rows[0])
    lines = ["\t".join(fields)]
    for row in rows:
        check(list(row) == fields, "ragged table")
        lines.append("\t".join("-" if value is None else str(value) for value in row.values()))
    return ("\n".join(lines) + "\n").encode()


def dist(numbers):
    values = sorted(numbers)
    n = len(values)
    if not n:
        return [0, None, None, None, None]
    return [n, sum(values), *(values[(n * p + 99) // 100 - 1] for p in (50, 95, 99))]


def clocks(prefix, values, paired=False):
    n, *stats = dist(values)
    units = "" if paired else "_ns"
    labels = ("sum", "p50", "p95", "p99")
    row = {} if paired else {prefix + "_n": n}
    row.update(
        {prefix + "_" + name + units: value for name, value in zip(labels, stats, strict=True)}
    )
    return row


def delivered(r):
    return r["status"] == "ok"


def failures(rows):
    totals = Counter(r["status"] for r in rows)
    return {k: totals[k] for k in FAILURES}


def coverage(rec, rows):
    ok = [r for r in rows if delivered(r)]
    ns = rec["elapsed_ns"]
    return dict(
        outcome=rec["outcome"],
        assigned=N,
        attempted=len(rows),
        unissued=N - len(rows),
        incomplete_attempts=len(rows) - len(ok),
        delivered=len(ok),
        v3=sum(r["primary"] == "match" for r in ok),
        hdt=sum(r["secondary"] == "match" for r in ok),
        **failures(rows),
        elapsed_ns=ns,
        attempted_per_s=f"{len(rows) * 1e9 / ns:.6f}",
        delivered_per_s=f"{len(ok) * 1e9 / ns:.6f}",
    )


def latency(rows):
    groups = defaultdict(list, attempted=rows)
    for r in rows:
        groups[r["status"]].append(r)
    for status, group in sorted(groups.items()):
        yield dict(
            population=status,
            **clocks("wall", (r["wall_ns"] for r in group)),
            **clocks("api", (r["native_ns"] for r in group if r["native_ns"] is not None)),
            **clocks("call", (r["call_ns"] for r in group)),
        )


def resources(rec, layout, design, rows):
    workers = rec["segments"]
    mem = [w[k] for w in workers for k in ("ready_memory", "last_memory")]
    mem.extend(r["memory"] for r in rows)
    snapshots = [m for m in mem if m]
    keys = ("rss_bytes", "hwm_bytes", "as_bytes", "as_peak_bytes")
    peaks = {"max_" + k: max(m[k] for m in snapshots) for k in keys}
    child = rec["child"]
    counts = (
        "input_blocks",
        "output_blocks",
        "major_faults",
        "minor_faults",
        "user_us",
        "system_us",
    )
    return dict(
        starts=len(workers),
        startup_sum_ns=sum(w["startup_ns"] for w in workers),
        store_bytes=sum(design["images"][layout]["bytes"].values()),
        resident_end_pages=sum(p["resident"] for p in rec["after"][layout].values()),
        child_peak_rss_bytes=child["rss_peak"],
        address_limit_bytes=design["limits"]["address_bytes"],
        memory_snapshots=len(snapshots),
        **peaks,
        sampled_scratch_bytes=max(w["scratch_peak"] for w in workers),
        fd_observations=sum(w["observations"] for w in workers),
        **{k: child[k] for k in counts},
    )


def halt(proc, rows):
    last = rows[-1]
    probe = proc["monitor"]
    err = probe["errors"][0]
    prev = next(r for r in reversed(rows) if r["start"] == proc["start"] and r["memory"])
    vm = prev["memory"]["as_bytes"]
    return dict(
        position=last["position"],
        case=last["case"],
        status=last["status"],
        poll=last["worker_exit"],
        guard=last["guard"],
        exit=proc["exit"],
        failed_allocation_bytes=proc["allocation_failures"][0],
        worker=proc["start"],
        stage=err["stage"],
        errno=err["errno"],
        error_tick=err["tick"],
        ticks=probe["ticks"],
        gone=probe["gone"],
        kill_actions=probe["kills"],
        previous_position=prev["position"],
        previous_as_bytes=vm,
        previous_as_gap_bytes=proc["as_limit"] - vm,
        previous_rss_bytes=prev["memory"]["rss_bytes"],
    )


def campaigns(history, caps):
    for version, (meta, runs) in (("wd", history), ("caps", caps)):
        for name, rec, run in zip(ARMS, meta["sweeps"], runs, strict=True):
            key = dict(arm=f"{version}.{name}")
            rows = [r for r in run if r["issued"]]
            yield "coverage", key | coverage(rec, rows)
            yield "resources", key | resources(rec, name.split("-")[1], meta["design"], rows)
            for row in latency(rows):
                yield "latency", key | row
            if version == "wd":
                continue
            yield (
                "refusals",
                key
                | dict(
                    rows_lower_bound=sum("minimum_rows" in r for r in rows),
                    rows_exact=sum(
                        r["status"] == "oversized_rows" and r["reported_rows"] is not None
                        for r in rows
                    ),
                    bytes_lower_bound=sum("minimum_bytes" in r for r in rows),
                    http_503=sum(r.get("http_status") == 503 for r in rows),
                    aborted_reads=sum(r["aborted"] for r in rows),
                ),
            )
            if rec["outcome"] == "monitor_error":
                yield "halts", key | halt(rec["segments"][-1], rows)


def worker_starts(rows):
    starts = {}
    for r in rows:
        if r["issued"]:
            starts.setdefault(r["start"], r["position"])
    return starts


def transitions(pairs):
    cells = defaultdict(list)
    for x, y in pairs:
        cells[x["status"], y["status"]].append((x, y))
    for (first, last), cell in sorted(cells.items()):
        sums = {
            f"{side}_{field}": sum(p[j][field] for p in cell) if cell[0][j]["issued"] else None
            for field in ("wall_ns", "call_ns")
            for j, side in enumerate(("left", "right"))
        }
        yield dict(left_status=first, right_status=last, assignments=len(cell), **sums)


def paired(both):
    for population in ("all", "primary", "secondary"):
        group = [(x, y) for x, y in both if population == "all" or x[population] == "match"]
        for field in ("wall_ns", "native_ns"):
            diffs = [y[field] - x[field] for x, y in group]
            yield dict(
                matched=population,
                clock=field,
                n=len(group),
                right_lower=sum(d < 0 for d in diffs),
                tied=diffs.count(0),
                right_higher=sum(d > 0 for d in diffs),
                **clocks("left", (x[field] for x, _ in group), True),
                **clocks("right", (y[field] for _, y in group), True),
                **clocks("delta", diffs, True),
            )


def comparison(key, left, right, same_api):
    sa, sb = map(worker_starts, (left, right))
    pairs = list(zip(left, right, strict=True))
    joint = [(x, y) for x, y in pairs if x["issued"] and y["issued"]]
    both = [(x, y) for x, y in joint if delivered(x) and delivered(y)]
    discordant = [(x, y) for x, y in joint if delivered(x) != delivered(y)]
    other = [(x, y) for x, y in pairs if not (x["issued"] and y["issued"])]
    yield (
        "overlaps",
        key
        | dict(
            joint_attempts=len(joint),
            both_ok=len(both),
            both_v3=sum(x["primary"] == "match" for x, _ in both),
            both_hdt=sum(x["secondary"] == "match" for x, _ in both),
            left_only_ok_joint=sum(delivered(x) for x, _ in discordant),
            right_only_ok_joint=sum(delivered(y) for _, y in discordant),
            neither_ok_joint=len(joint) - len(both) - len(discordant),
            left_ok_right_unissued=sum(delivered(x) for x, _ in other),
            right_ok_left_unissued=sum(delivered(y) for _, y in other),
            both_ok_same_worker_start=sum(sa[x["start"]] == sb[y["start"]] for x, y in both),
        ),
    )
    for row in transitions(pairs):
        yield "transitions", key | row
    for x, y in discordant:
        yield (
            "discordant",
            key
            | dict(
                position=x["position"],
                case=x["case"],
                left_status=x["status"],
                right_status=y["status"],
                delivered_rows=x["rows"] if delivered(x) else y["rows"],
                left_wall_ns=x["wall_ns"],
                right_wall_ns=y["wall_ns"],
            ),
        )
    if same_api:
        for row in paired(both):
            yield "paired", key | row


def common(labels, old, new):
    for name, group in (("wd", old), ("caps", new), ("both", old + new)):
        joint = [pool for pool in zip(*group, strict=True) if all(r["issued"] for r in pool)]
        both = [pool for pool in joint if all(map(delivered, pool))]
        yield (
            "common",
            dict(
                campaign=name,
                arms=len(group),
                all_attempted=len(joint),
                all_ok=len(both),
                all_v3=sum(b[0]["primary"] == "match" for b in both),
                all_hdt=sum(b[0]["secondary"] == "match" for b in both),
                any_ok_within_joint=sum(any(map(delivered, p)) for p in joint),
            ),
        )
        if name == "both":
            for label, rows in zip(labels, zip(*joint, strict=True), strict=True):
                yield (
                    "joint_window",
                    dict(
                        arm=label,
                        attempted=len(rows),
                        delivered=sum(map(delivered, rows)),
                        **failures(rows),
                        starts=len({r["start"] for r in rows}),
                        **clocks("wall", (r["wall_ns"] for r in rows)),
                        call_sum_ns=sum(r["call_ns"] for r in rows),
                    ),
                )


def reports(before, old, after, new):
    out = defaultdict(list)
    for name, row in campaigns((before, old), (after, new)):
        out[name].append(row)
    labels = [v + "." + name for v in ("wd", "caps") for name in ARMS]
    for name, row in common(labels, old, new):
        out[name].append(row)
    slots = old + new
    modes = [job["mode"] for meta in (before, after) for job in meta["design"]["jobs"]]
    for i, j in [(k, k + 4) for k in range(4)] + [(4, 5), (7, 6), (4, 7), (5, 6)]:
        key = dict(left=labels[i], right=labels[j])
        for name, row in comparison(key, slots[i], slots[j], modes[i] == modes[j]):
            out[name].append(row)
    return {name: tsv(rows) for name, rows in out.items()}
