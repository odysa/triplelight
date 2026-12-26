"""Verify the sanitized projection against independent bags and account for every slot."""
from collections import Counter, defaultdict

from .. import gap_attempts, gap_provenance
from audit_pack import encoded, ordered, require, same, sha, uint
from memory_ladder import lifetimes
from owned_audit import exit_code, lines
from paired_metrics import distribution, memory, outcome, rate
from paired_runs import Run, check_attempt
from prepare import digest
import run
from . import protocol as spec


def residency(slot, page_size, sizes, previous):
    starts = slot["windows_ns"]
    require(len(starts) == 6 and all(uint(x) for x in starts) and starts == sorted(starts)
            and previous <= starts[0] < spec.CUTOFF * 10**9 and starts[2] < starts[3], "slot chronology")
    pages = {k: (n + page_size - 1) // page_size for k, n in sizes.items()}
    counts = []
    for state in ("before", "after"):
        files = slot["resident_pages"][state]
        require(files.keys() == pages.keys() and all(uint(n) and n <= pages[k] for k, n in files.items()),
                "residency inventory")
        counts.append(sum(files.values()))
    after_advice = slot["bytes_after_advice"]
    require(slot["resident_pages"].keys() == {"before", "after"} and uint(after_advice)
            and after_advice % page_size == 0 and after_advice <= sum(pages.values()) * page_size,
            "invalid eviction observation")
    return dict(cold=counts[0] == 0, before_pages=counts[0], after_pages=counts[1],
                total_pages=sum(pages.values()), service_ns=starts[3] - starts[2])


def assignments(slot, keys, oracle, hashes):
    bags, counts, blanks = oracle
    cfg = spec.config(slot)
    rows = []
    for item in slot["samples"]:
        # W2 writes the interface and verdict last. Reconstruct both before
        # checking the original stream so a changed label cannot pass replay.
        require("mode" not in item and "reference" not in item and "cross_mode" not in item, "unbound label")
        key = item["case"]
        require(key in keys and key in bags, "unknown query or reference")
        row = dict(item, mode="ids", reference=run.compare(item, bags[key]))
        check_attempt(cfg, row)
        gap_attempts.check_sample(row, cfg, bags[key])
        rows.append(row)
    require([r["case"] for r in rows] == list(keys), "missing, duplicate or reordered assignment")
    workers = []
    for index, leaf in enumerate(slot["workers"], 1):
        require("mode" not in leaf and leaf["start"] == index and exit_code(leaf["worker_exit"])
                and same(leaf["controls"], cfg["cgroup_v2"]), "worker sequence or cgroup controls")
        workers.append(dict(mode="ids", **leaf))
    require(workers and all(row["start"] <= len(workers) for row in rows), "unbound worker start")
    require(digest(lines(rows)) == hashes["samples.jsonl"] and digest(lines(workers)) == hashes["cgroups.jsonl"],
            "different sample, reference label or lifetime commitment")
    stream = Run("ids", cfg, {}, {r["case"]: r for r in rows}, workers, None)
    lifetimes(stream, rows)
    selected = [c for c in ordered("full") if c.key in keys]
    require(digest(encoded(run.coverage(selected, {"ids": stream.samples}))) == hashes["coverage.json"],
            "coverage commitment")
    checks = gap_attempts.summary(stream.samples, selected, {k: bags[k] for k in keys}, counts, blanks)
    require(uint(slot["exit_code"]) and slot["exit_code"] == int(bool(checks["typed_wrong"])),
            "unexpected service exit")
    return stream, checks


def summarize(slot, window, stream, checks):
    rows = stream.samples
    mem = memory(stream)
    wall = sum(row["wall_ns"] for row in rows.values())
    require(wall <= window["service_ns"], "requests outside service interval")
    issues = [k for k in ("typed_wrong", "invalid_answer", "blank_conflicts", "count_disputes") if checks[k]]
    if not window["cold"]:
        issues.append("residual_pages")
    unavailable = [w for w in stream.segments if w["final"]["oom_kill"] and not spec.qualifies(w)]
    if unavailable:
        issues.append("kill_without_local_oom")
    return dict(**window, issues=issues, assigned=len(rows), verified=checks["typed_match"],
                outcomes=Counter(outcome(r) for r in rows.values()), count_only=checks["count_only"],
                worker_stops=mem["stops"], peak_bytes=mem["max_worker_peak_bytes"],
                lifetime=mem["lifetime"], local_kill_segments=sum(map(spec.qualifies, stream.segments)),
                service_verified_per_s=rate(checks["typed_match"], window["service_ns"]), request_wall_ns=wall)


def contrast(a, b, timing):
    require(list(a.samples) == list(b.samples), "mixed panels")
    transitions = defaultdict(list)
    matched = []
    for k, row in a.samples.items():
        left, right = outcome(row), outcome(b.samples[k])
        if left != right:
            transitions[f"{left} -> {right}"].append(k)
        if left == right == "verified_match":
            matched.append(k)
    result = dict(changed_cases=transitions, shared_verified=len(matched))
    if timing and matched:
        for field in ("ids_ns", "wall_ns"):
            differences = {k: b.samples[k][field] - a.samples[k][field] for k in matched}
            result[field] = dict(right_minus_left=differences, faster=sum(v < 0 for v in differences.values()),
                                 slower=sum(v > 0 for v in differences.values()), **distribution(differences.values()))
    return result


def pairs(cells):
    result = {}
    for cap in spec.CAPS:
        for phase in ("main", "fallback", "tail"):
            if (phase, cap, "A") not in cells:
                continue
            (a, ar), (b, br) = (cells[phase, cap, arm] for arm in "AP")
            result[f"{phase}-{cap}"] = contrast(a, b, not (ar["issues"] or br["issues"]))
        if ("fallback", cap, "A") in cells:
            for arm in "AP":
                (a, ar), (b, br) = (cells[phase, cap, arm] for phase in ("main", "fallback"))
                result[f"cache-{cap}-{arm}"] = contrast(a, b, not (ar["issues"] or br["issues"]))
    return result


def fixed_tail(comparisons):
    """Do not conflate a changing denominator with an effect of the memory cap."""
    tails = [comparisons[f"tail-{cap}"] for cap in spec.CAPS]
    if not all("ids_ns" in slot for slot in tails):
        return None
    shared = set.intersection(*(set(s["ids_ns"]["right_minus_left"]) for s in tails))
    if not shared:
        return None
    totals = {str(cap): sum(s["ids_ns"]["right_minus_left"][k] for k in shared)
              for cap, s in zip(spec.CAPS, tails, strict=True)}
    return dict(cases=sorted(shared), P_minus_A_ids_ns=totals)


def replay(data):
    roster, sizes, panels = spec.inputs()
    require(data.keys() == {"registration", "elapsed_ns", "page_size", "source_hashes", "slots"}
            and same(data["registration"], spec.registration(roster)) and all(map(sha, data["source_hashes"])),
            "different registration")
    files = dict(zip(spec.source_names(data["slots"]), data["source_hashes"], strict=True))
    inventory = "".join(f"{value} {name}\n" for name, value in files.items()).encode()
    require(digest(inventory) == spec.INVENTORY, "different source inventory")
    size = data["page_size"]
    require(uint(size, 1) and not size & (size - 1), "invalid page size")
    oracle = gap_provenance.reference_data(run.ISOLATED_BNODES, spec.REFERENCE)
    qualifying, cells, slots, totals = set(), {}, [], Counter()
    previous = 0
    for index, (pos, slot) in enumerate(zip(spec.positions(), data["slots"], strict=True), 1):
        require(same(pos, {k: slot[k] for k in pos}), "unregistered slot")
        cap = pos["cap_mib"]
        if pos["phase"] == "fallback" and cap not in qualifying:
            require(same(slot, dict(pos, skipped=spec.SKIP)), "unexpected conditional run")
            slots.append(slot)
            continue
        require(slot.keys() == pos.keys() | {
            "windows_ns", "bytes_after_advice", "resident_pages", "exit_code", "samples", "workers",
        }, "missing slot or unexpected field")
        window = residency(slot, size, sizes, previous)
        previous = slot["windows_ns"][-1]
        prefix = spec.label(index, pos) + "/subset/"
        hashes = {name[len(prefix):]: value for name, value in files.items() if name.startswith(prefix)}
        stream, checks = assignments(slot, panels[pos["panel"]], oracle, hashes)
        stats = summarize(slot, window, stream, checks)
        if pos["phase"] == "main" and stats["local_kill_segments"]:
            qualifying.add(cap)
        cells[pos["phase"], cap, pos["arm"]] = (stream, stats)
        totals.update(stats["outcomes"])
        slots.append(dict(pos, **stats))
    require(uint(data["elapsed_ns"], previous), "campaign end")
    require(sum(totals.values()) == 192 + 22 * len(qualifying), "wrong conditional denominator")
    comparisons = pairs(cells)
    return dict(format=spec.FORMAT, inputs_sha256=spec.INVENTORY, active_slots=len(cells),
                fallback_caps_mib=sorted(qualifying), assigned=sum(totals.values()), outcomes=totals,
                cold_slots=sum(stats["cold"] for stream, stats in cells.values()), slots=slots,
                pairs=comparisons, fixed_tail=fixed_tail(comparisons))
