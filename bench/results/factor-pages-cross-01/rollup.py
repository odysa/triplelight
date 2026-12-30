"""Analysis by API and call position. Only complete reversed blocks enter the new contrasts."""

from collections import defaultdict
from statistics import median

import contract as p
import historical as old
import observed


def group(case):
    offset = case["offset"]
    residual = p.TOTAL[case["id"]] - offset
    if not offset:
        return "head"
    if residual <= 0:
        return "beyond"
    return "tail" if residual <= 4096 else "interior"


def subsets(cases):
    ids = range(len(cases))
    return {
        "all": set(ids),
        **{name: {i for i in ids if cases[i]["id"] == name} for name in p.TOTAL},
        **{
            name: {i for i in ids if group(cases[i]) == name}
            for name in ("head", "interior", "tail", "beyond")
        },
    }


def case_index(cases, records):
    for i, c in enumerate(cases):
        d = next(w for w in records if w["job"]["case"] == i and w["ok"])
        t = d["details"][0]
        yield dict(
            case=i,
            **c,
            group=group(c),
            total=p.TOTAL[c["id"]],
            rows=t["rows"],
            orientation=t["trace"]["page_first"],
            request_sha256=d["job"]["sent"],
            order_sha256=t["order"],
            bag_sha256=t["bag"],
            body_sha256=t["body"],
        )


def resources(run, records, hooks):
    durations = {int(h["slot"]): int(h["hook_ns"]) for h in hooks}
    groups = defaultdict(list)
    for worker in records:
        j = worker["job"]
        groups[j["phase"], j["api"], j["arm"]].append(worker)
    for (phase, api, arm), assigned in sorted(groups.items()):
        issued = [w for w in assigned if "blocked" not in w]
        info = dict(
            run=run,
            phase=phase,
            api=api,
            arm=arm,
            assigned=len(assigned),
            executed=len(issued),
            ok=sum(w["ok"] for w in issued),
            memory_limit=sum(w["reason"] == "memory_limit" for w in issued),
            status_503=sum(w["details"][0].get("http_status") == 503 for w in issued),
            hook_ns=sum(durations[w["slot"]] for w in issued) if issued else None,
        )
        for k in p.USAGE:
            values = [w[k] for w in issued]
            if k in ("rss_bytes", "scratch_peak"):
                info["max_" + k] = max(values, default=None)
            elif k.startswith(("ready_", "last_")):
                info["median_" + k] = median(values) if values else None
            else:
                info["sum_" + k] = sum(values) if values else None
        for metric in ("rss", "anon", "file", "io_read", "rchar"):
            delta = [w["last_" + metric + "_bytes"] - w["ready_" + metric + "_bytes"] for w in issued]
            info[f"median_{metric}_delta_bytes"] = median(delta) if delta else None
            if metric in ("io_read", "rchar"):
                info[f"sum_{metric}_delta_bytes"] = sum(delta) if delta else None
        yield info


def work(run, records):
    groups = defaultdict(list)
    for w in records:
        j = w["job"]
        if j["phase"] == "diag" and w["ok"]:
            groups[j["api"], j["arm"]].append(w)
    for (api, arm), items in sorted(groups.items()):
        t = [w["details"][0]["trace"] for w in items]
        row = dict(
            run=run,
            api=api,
            arm=arm,
            diagnostics=len(t),
            ranked=sum(x["page_rank_reads"] > 0 for x in t),
            merged=sum(x.get("page_merge_runs", 0) > 0 for x in t),
            provider_used=sum(x.get("page_weighted") == "used" for x in t),
            window_calls=sum(x.get("page_weighted_windows", 0) > 0 for x in t),
            frontier_calls=sum(x.get("page_frontier_rows", 0) > 0 for x in t),
            denied_calls=sum(x.get(observed.DENIAL) == "true" for x in t),
        )
        for key in observed.WORK:
            if key == "page_first":
                continue
            values = [x[key] for x in t if key in x]
            row[key] = sum(values) if values else None
        yield row


def arms(cases, records):
    groups = defaultdict(list)
    for w in records:
        j = w["job"]
        if j["phase"] == "timed":
            groups[j["api"], j["arm"]].append(w)
    for name, indices in subsets(cases).items():
        for (api, arm), items in sorted(groups.items()):
            chosen = [w for w in items if w["job"]["case"] in indices]
            p.require(len(chosen) == 2 * len(indices), "timed arm coverage")
            for row in old.selection(cases, chosen, True, records):
                yield dict(
                    group=name,
                    cases=len(indices),
                    **{
                        k: v
                        for k, v in row.items()
                        if k not in ("diagnostic_route", "case", "limit", "id", "offset")
                    },
                )


def complete(pack, records):
    """Retain either both block orders of a case or neither. Keep rejection counts."""
    eligible = 0
    fallback = 0
    trial_failed = 0
    control_failed = 0
    by_case = defaultdict(list)
    retained = []
    for a, b, pair in pack:
        trial_failed += int(not a["ok"])
        control_failed += int(not b["ok"])
        if pair["credited"]:
            eligible += 1
            if old.has_fallback((a, b), records):
                fallback += 1
                continue
            by_case[a["job"]["case"]].append((a, b))
    for idx, blocks in sorted(by_case.items()):
        if len(blocks) != 2:
            continue
        p.require(
            {a["job"]["block"] for a, b in blocks} == {1, 2}
            and sum(a["slot"] < b["slot"] for a, b in blocks) == 1,
            "unbalanced order",
        )
        retained.append((idx, blocks))
    return dict(
        planned_blocks=len(pack),
        trial_ineligible=trial_failed,
        control_ineligible=control_failed,
        checked_blocks=eligible,
        fallback_blocks=fallback,
        balanced_cases=len(retained),
        balanced_blocks=2 * len(retained),
    ), retained


def estimates(kept, key, period):
    def elapsed(w):
        return sum(c[key] for c in old.chosen(w, period))

    cases = []
    for idx, blocks in kept:
        pairs = [(elapsed(a), elapsed(b)) for a, b in blocks]
        trial, control = map(sum, zip(*pairs))
        cases.append((trial / control, idx, trial, control, sum(x > y for x, y in pairs)))
    worst = max(cases, default=None)
    best = min(cases, default=None)
    a = sum(x[2] for x in cases)
    b = sum(x[3] for x in cases)
    return dict(
        trial_ns=a or None,
        control_ns=b or None,
        ratio_total=a / b if b else None,
        median_case=median(x[0] for x in cases) if cases else None,
        cases_slower=sum(x[0] > 1 for x in cases),
        blocks_slower=sum(x[4] for x in cases),
        both_slower=sum(x[4] == 2 for x in cases),
        worst_case=worst[1] if cases else None,
        worst_ratio=worst[0] if cases else None,
        best_case=best[1] if cases else None,
        best_ratio=best[0] if cases else None,
    )


def process_costs(kept):
    pairs = [(a, b) for _, blocks in kept for a, b in blocks]
    result = {}
    for k in ("worker_ns", "startup_ns", "elapsed_ns"):
        a = sum(x[k] for x, y in pairs)
        b = sum(y[k] for x, y in pairs)
        result[k + "_ratio_total"] = a / b if b else None
    for side, label in enumerate(("trial", "control")):
        workers = [pair[side] for pair in pairs]
        result[label + "_max_rss_bytes"] = max((w["rss_bytes"] for w in workers), default=None)
        result[label + "_io_read_bytes"] = (
            sum(w["last_io_read_bytes"] - w["ready_io_read_bytes"] for w in workers) if workers else None
        )
    deltas = [a["rss_bytes"] - b["rss_bytes"] for a, b in pairs]
    result["median_paired_peak_delta_bytes"] = median(deltas) if pairs else None
    return result


def contrasts(cases, records, pairs):
    """Preserve all requested pairs. Combined comparisons cannot attribute effects."""
    groups = defaultdict(list)
    for pair in pairs:
        a, b = records[pair["trial"]], records[pair["control"]]
        ja, jb = a["job"], b["job"]
        p.require(all(ja[k] == jb[k] for k in (*old.KEYS, "block")), "unmatched block")
        groups[ja["api"], ja["arm"], jb["arm"]].append((a, b, pair))
    p.require(len(groups) == 45 * len(p.APIS), "contrast coverage")
    for name, indices in subsets(cases).items():
        for (api, trial, control), pack in sorted(groups.items()):
            part = [group for group in pack if group[0]["job"]["case"] in indices]
            a, b, pair = part[0]
            p.require(len(part) == 2 * len(indices), "pair coverage")
            if name not in ("all", "155", "158") and pair["kind"] == "combined":
                continue
            info, kept = complete(part, records)
            context = dict(group=name, api=api, cache="cold", **old.contrast(a["job"], b["job"]), **info)
            process = process_costs(kept)
            for period in old.PERIODS:
                row = dict(
                    context,
                    period=period,
                    calls_per_arm=sum(
                        len(old.chosen(a, period)) for idx, blocks in kept for a, b in blocks
                    ),
                )
                for clock in ("api", "wall"):
                    row.update(
                        {clock + "_" + k: v for k, v in estimates(kept, clock + "_ns", period).items()}
                    )
                row.update({k: v if period == "all" else None for k, v in process.items()})
                yield row


def decomposition(cases, records, pairs):
    """Three measured arms on one common support. Do not multiply unrelated medians."""
    assigned = {}
    available = defaultdict(set)
    for r in records:
        j = r["job"]
        if j["phase"] == "timed":
            assigned[j["arm"], j["api"], j["case"], j["block"]] = r
    for pair in pairs:
        a, b = records[pair["trial"]], records[pair["control"]]
        if not pair["credited"] or old.has_fallback((a, b), records):
            continue
        j = a["job"]
        available[j["arm"], b["job"]["arm"]].add((j["api"], j["case"], j["block"]))
    for api in p.APIS:
        for policy in ("rank", "profile", "suffix"):
            shared = "inc_" + policy
            for method in p.PROVIDERS:
                ok = available[shared, policy] & available[method, shared] & available[method, policy]
                for name, indices in subsets(cases).items():
                    if name not in ("all", "155", "158"):
                        continue
                    keys = [
                        (api, i, b)
                        for i in sorted(indices)
                        if all((api, i, z) in ok for z in (1, 2))
                        for b in (1, 2)
                    ]
                    groups = [[assigned[(a, *k)] for k in keys] for a in (policy, shared, method)]
                    for label in ("api_all", "api_first", "api_repeat", "worker", "elapsed"):

                        def duration(w):
                            if not label.startswith("api_"):
                                return w[label + "_ns"]
                            return sum(c["api_ns"] for c in old.chosen(w, label[4:]))

                        x, y, z = [sum(duration(w) for w in group) for group in groups]
                        yield dict(
                            group=name,
                            api=api,
                            clock=label,
                            cache="cold",
                            reader=policy,
                            provider=method,
                            assigned_blocks=2 * len(indices),
                            common_blocks=len(keys),
                            v5_ns=x or None,
                            seg_ns=y or None,
                            provider_ns=z or None,
                            layout_ratio=y / x if x else None,
                            reader_ratio=z / y if y else None,
                            combined_ratio=z / x if x else None,
                            layout_delta_ns=y - x if x else None,
                            reader_delta_ns=z - y if x else None,
                            combined_delta_ns=z - x if x else None,
                        )


def render(out, studies):
    out.mkdir()
    for name, fn in (("resources", resources), ("work_totals", work)):
        rows = []
        for run, (cases, records, hooks, pairs) in studies.items():
            rows.extend(fn(run, records, hooks) if fn is resources else fn(run, records))
        old.save(out, name, rows)
    if "full" in studies:
        cases, records, hooks, pairs = studies["full"]
        old.save(out, "cases", list(case_index(cases, records)))
        old.save(out, "arms", list(arms(cases, records)))
        old.save(out, "comparisons", list(contrasts(cases, records, pairs)))
        old.save(out, "decomposition", list(decomposition(cases, records, pairs)))
