"""Offline replay of 819 assignments. Write a new directory, never start a worker."""

from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ledger
from ledger import ARMS, APIS, TOTAL, need
import tables

GROUPS = ("all", "155", "158", "head", "interior", "tail", "beyond", "non_tail")


def group(case):
    gap = TOTAL[case["id"]] - case["offset"]
    if case["offset"] == 0:
        return "head"
    if gap <= 0:
        return "beyond"
    return "tail" if gap <= 4096 else "interior"


def pairings(records):
    """One registered seven-way block, 21 unordered pairs. Keep unsuccessful blocks."""
    cells = defaultdict(list)
    for w in records:
        j = w["job"]
        if j["phase"] == "timed":
            cells[tuple(j[k] for k in (*tables.KEYS, "block"))].append(w)
    need(len(cells) == 78, "missing API blocks")
    for runs in cells.values():
        need(sorted(x["job"]["arm"] for x in runs) == sorted(ARMS), "incomplete block")
        for index, current in enumerate(runs):
            for earlier in runs[:index]:
                control, trial = sorted((current, earlier), key=lambda x: ARMS.index(x["job"]["arm"]))
                match = dict(trial=trial["slot"], control=control["slot"], credited=False)
                if trial["ok"] and control["ok"]:
                    left, right = trial["details"][0], control["details"][0]
                    for k in ("columns", "order", "bag"):
                        match["same_" + k] = left[k] == right[k]
                    if all(match["same_" + k] for k in ("columns", "order", "bag")):
                        match["credited"] = True
                        for clock in ("api", "wall"):

                            def duration(w):
                                return sum(c[clock + "_ns"] for c in w["details"])

                            match[clock + "_ratio"] = duration(trial) / duration(control)
                yield match


def historical(out, cases, records, pairs):
    status = Counter(c["status"] for w in records for c in w["details"])
    qa = dict(
        trusted=True,
        complete=all(w["ok"] for w in records),
        assigned=len(records),
        blocked=sum("blocked" in w for w in records),
        passed=sum(w["ok"] for w in records),
        calls=sum(status.values()),
        statuses=dict(status),
        valid=status["ok"],
        timed=sum(w["ok"] and w["job"]["phase"] == "timed" for w in records),
        paired=sum(t["credited"] for t in pairs),
    )
    out.mkdir()
    tables.render(out, cases, records, qa, pairs)


def case_index(cases, requests, records):
    for i, x in enumerate(cases):
        q = next(
            w
            for w in records
            if w["job"]["case"] == i and w["job"]["arm"] == "suffix" and w["job"]["phase"] == "diag"
        )
        call = q["details"][0]
        total = TOTAL[x["id"]]
        yield dict(
            case=i,
            id=x["id"],
            group=group(x),
            total=total,
            offset=x["offset"],
            limit=x["limit"],
            residual=total - x["offset"],
            rows=call["rows"],
            orientation=call["trace"]["page_first"],
            suffix_used=call["trace"]["page_suffix_used"],
            request_sha256=requests[i],
            order_sha256=call["order"],
            bag_sha256=call["bag"],
        )


def resources(records, hooks):
    byslot = {int(h["slot"]): int(h["hook_ns"]) for h in hooks}
    for phase in ("diag", "timed"):
        for api in APIS:
            for arm in ARMS:
                roster = [
                    w
                    for w in records
                    if (w["job"]["phase"], w["job"]["api"], w["job"]["arm"]) == (phase, api, arm)
                ]
                issued = [w for w in roster if "blocked" not in w]
                info = dict(
                    phase=phase,
                    api=api,
                    arm=arm,
                    assigned=len(roster),
                    executed=len(issued),
                    ok=sum(w["ok"] for w in issued),
                    memory_limit=sum(w["reason"] == "memory_limit" for w in issued),
                    status_503=sum(w["details"][0].get("http_status") == 503 for w in issued),
                    hook_ns=sum(byslot[w["slot"]] for w in issued) if issued else None,
                )
                for key in (
                    "elapsed_ns",
                    "worker_ns",
                    "startup_ns",
                    "call_span_ns",
                    "user_us",
                    "system_us",
                    "input_blocks",
                    "output_blocks",
                    "major_faults",
                    "minor_faults",
                    "samples",
                ):
                    info[key] = sum(w[key] for w in issued) if issued else None
                for key in ("rss_bytes", "scratch_peak"):
                    info["max_" + key] = max((w[key] for w in issued), default=None)
                yield info


def matched(pack, period):
    """Compare identical pages and request positions. Keep clock definitions separate."""
    bycase = defaultdict(list)
    for a, b in pack:
        bycase[a["job"]["case"]].append((a, b))
    for both in bycase.values():
        need(len(both) == 2 and sum(a["slot"] < b["slot"] for a, b in both) == 1, "missing reversal")
    out = dict(
        cases=len(bycase),
        blocks=len(pack),
        calls_per_arm=sum(len(tables.chosen(a, period)) for a, b in pack),
    )
    for clock in ("api", "wall"):

        def duration(worker):
            return sum(c[clock + "_ns"] for c in tables.chosen(worker, period))

        stats = []
        for idx, both in bycase.items():
            a, b = zip(*both)
            x, y = sum(map(duration, a)), sum(map(duration, b))
            losses = sum(duration(u) > duration(v) for u, v in both)
            stats.append((x / y, idx, x, y, losses))
        worst = max(stats)
        t, c = sum(x[2] for x in stats), sum(x[3] for x in stats)
        out.update(
            {
                clock + "_" + k: v
                for k, v in dict(
                    trial_ns=t,
                    control_ns=c,
                    ratio_total=t / c,
                    median_case=median(x[0] for x in stats),
                    case_losses=sum(x[0] > 1 for x in stats),
                    block_losses=sum(x[4] for x in stats),
                    both_blocks_slower=sum(x[4] == 2 for x in stats),
                    worst_case=worst[1],
                    worst_ratio=worst[0],
                    best_ratio=min(stats)[0],
                ).items()
            }
        )
    return out


def aggregate(out, cases, records, pairs):
    arms = []
    comparisons = []
    work = []
    for name in GROUPS:
        ids = {
            i
            for i, x in enumerate(cases)
            if name in ("all", x["id"], group(x)) or (name == "non_tail" and group(x) != "tail")
        }
        for api in APIS:

            def include(w):
                return w["job"]["case"] in ids and w["job"]["api"] == api

            selected = [w for w in records if include(w)]
            for arm in ARMS:
                timed = [w for w in selected if w["job"]["arm"] == arm and w["job"]["phase"] == "timed"]
                for row in tables.selection(cases, timed, True):
                    info = {
                        k: v
                        for k, v in row.items()
                        if k not in ("case", "id", "offset", "limit", "cache", "warmup", "calls")
                    }
                    arms.append(dict(group=name, cases=len(ids), **info))
                if arm in ARMS[2:]:
                    traces = [
                        w["details"][0]["trace"]
                        for w in selected
                        if w["job"]["phase"] == "diag" and w["job"]["arm"] == arm
                    ]
                    summary = dict(
                        group=name,
                        api=api,
                        arm=arm,
                        diagnostics=len(traces),
                        ranked=sum(t["page_rank_reads"] > 0 for t in traces),
                        merged=sum(t.get("page_merge_runs", 0) > 0 for t in traces),
                    )
                    for k in ledger.WORK[1:]:
                        group_values = [t[k] for t in traces if k in t]
                        summary[k] = sum(group_values) if group_values else None
                    work.append(summary)
            groups = defaultdict(list)
            for p in pairs:
                a, b = records[p["trial"]], records[p["control"]]
                if p["credited"] and include(a):
                    groups[a["job"]["arm"], b["job"]["arm"]].append((a, b))
            need(len(groups) == 10, "wrong comparator count")
            for (trial, control), pack in sorted(groups.items()):
                need(len(pack) == 2 * len(ids) and control in ARMS[2:], "ineligible control")
                for period in tables.PERIODS:
                    comparisons.append(
                        dict(
                            group=name,
                            api=api,
                            trial=trial,
                            control=control,
                            period=period,
                            **matched(pack, period),
                        )
                    )
    tables.save(out, "arms", arms)
    tables.save(out, "comparisons", comparisons)
    tables.save(out, "work_totals", work)


def render(out):
    data = ledger.load()
    packet, origin, _, hooks = data
    records = ledger.checked(*data)
    pairs = list(pairings(records))
    out.mkdir()
    historical(out / "historical", packet["cases"], records, pairs)
    tables.save(out, "cases", list(case_index(packet["cases"], origin["requests"], records)))
    tables.save(out, "resources", list(resources(records, hooks)))
    aggregate(out, packet["cases"], records, pairs)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: replay.py NEW_DIRECTORY")
    render(Path(sys.argv[1]))
