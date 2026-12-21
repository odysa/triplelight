#!/usr/bin/env python3
"""Reconcile every typed result, progressive admission and pread delta."""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from check_comparison import digest, events, require
from check_donor import OSP, traffic
import target_trial as trial

FILES = "cf031b941c74673debda2e5dd8485d94c62f87a14de706620625937c38a41b5e"
ORDERED = "f81cad5836e969391ecaedb4004e95f12434fef32905c1fcf1cb10a19afa4c43"
DUPLICATES = {"28-repeated", "31-reorder", "32-late-empty", "34-eight"}
ADMISSION = re.compile(r"packed_admission mode=(immediate|second|rank) "
                       r"state=(created|hit|deferred|raced) bytes=(\d+)")
DEDUP = re.compile(r"packed_dedup inputs=(\d+) removed=(\d+)")
TAIL = re.compile(r"packed_tail action=(build|hit) .*? bytes=(\d+) .*")


def diagnostics(row):
    arm = row["arm"]
    strategy = arm.removesuffix("-dedup")
    stats = events("\n".join(row["events"]).encode())
    osp = []
    for line in row["events"]:
        if line.startswith("block_cache"):
            match = OSP.fullmatch(line)
            require(match, "bad OSP cache counter")
            osp.append(match)
        if line.startswith("packed_admission"):
            entry = ADMISSION.fullmatch(line)
            require(entry and entry[1] == strategy, "unexpected admission")
            state, size = entry[2], int(entry[3])
            require((state == "created") == (size > 0) and
                    (state != "deferred" or strategy != "immediate"), "invalid admission")
            stats["admission." + state] += 1
            stats["admission.bytes"] += size
        if line.startswith("packed_dedup"):
            entry = DEDUP.fullmatch(line)
            require(entry and arm != strategy, "unexpected duplicate policy")
            width, removed = map(int, entry.groups())
            require(3 <= width <= 8 and removed == int(row["query"] in DUPLICATES),
                    "wrong constraint removed")
            stats["dedup.calls"] += 1
            stats["dedup.removed"] += removed
        if match := TAIL.fullmatch(line):
            stats["tail." + match[1] + ".bytes"] += int(match[2])
    require(len(osp) == 1, "missing OSP slot")
    stats["osp.calls"], stats["osp.bytes"] = map(int, osp[0].groups()[2:4])
    stats.update(traffic(row["cache"], stats))
    if arm != strategy:
        require(stats["dedup.calls"] == stats["multi.adaptive"] + stats["multi.progressive"],
                "unaccounted constraint collapse")
    if arm == "cursor":
        require(not any(line.startswith("packed_") for line in row["events"]), "unexpected dispatch")
    return stats


def totals(cells):
    groups, cycles, queries = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    for (store, group, arm, cycle, query), stats in cells.items():
        groups[f"{store}/{group}/{arm}"].update(stats)
        cycles[f"{store}/{group}/{arm}/{cycle}"].update(stats)
        queries[f"{store}/{group}/{arm}/{cycle}/{query}"].update(stats)
    return dict(group=groups, cycle=cycles, query=queries)


def contrasts():
    for suffix in ("", "-dedup"):
        for a, b in (("adaptive", "progressive"), ("adaptive", "immediate"),
                     ("progressive", "immediate"), ("immediate", "second"), ("second", "rank")):
            yield a + suffix, b + suffix
    for a in trial.STRATEGIES:
        yield a, a + "-dedup"


def paired(groups):
    results = {}
    for path, cost in groups.items():
        store, group, arm, *extra = path.split("/")
        for before, after in contrasts():
            if arm != after:
                continue
            other = groups["/".join((store, group, before, *extra))]
            delta = {k: cost[k] - other[k] for k in cost.keys() | other.keys() if cost[k] != other[k]}
            results["/".join((store, group, before, after, *extra))] = delta
    return results


def verify(payload, details=None, *, fixture=None):
    data = iter(map(json.loads, payload.splitlines()))
    setup = next(data)
    require(setup["kind"] == "setup" and setup["version"] == trial.VERSION and setup["rayon"] == 1
            and setup["limits"] == trial.LIMITS and setup["revision"] == trial.REVISION
            and setup["arms"] == {k: trial.options(k) for k in trial.ARMS}, "changed campaign")
    inventory = sha256(json.dumps(setup["files"], sort_keys=True).encode()).hexdigest()
    require(inventory in (FILES, ORDERED)
            and digest(setup["boot_sha256"]) and set(setup["binaries"]) == set(trial.layout.EXECUTABLES)
            and all(map(digest, setup["binaries"].values())), "wrong release or files")
    texts, answers = fixture or trial.fixture()
    require({k: sha256(v).hexdigest() for k, v in texts.items()} == setup["queries"], "different queries")
    counts, cells = Counter(), {}
    for tag in trial.schedule():
        mode = tag["mode"]
        for i, (cycle, query) in enumerate(trial.sequence(tag["group"])):
            row = next(data)
            require(row["kind"] == "call" and all(row[k] == v for k, v in tag.items())
                    and (row["key"], row["cycle"], row["query"]) == (i, cycle, query), "wrong request")
            require(row["status"] == "ok" and row["typed"] == answers[query], "incorrect answer")
            counts[mode] += 1
            if mode == "diagnostic":
                key = tag["store"], tag["group"], tag["arm"], cycle, query
                require(key not in cells, "duplicate probe")
                cells[key] = diagnostics(row)
            else:
                require(row["start"] == 1 and 0 < row[mode + "_ns"] <= row["wall_ns"], "invalid worker")
                if mode == "ids":
                    require(row["id_rows"] == answers[query][0], "wrong ID cardinality")
    require(next(data) == dict(kind="complete") and next(data, None) is None, "bad completion")
    summaries = totals(cells)
    for store in trial.STORES[1:]:
        for policy in ("immediate", "second", "rank"):
            matched = summaries["group"][f"{store}/31-reorder/{policy}"]
            require(matched["admission.created"] and matched["admission.hit"], "admission missed")
            require(policy == "immediate" or matched["admission.deferred"], "no deferral")
        for arm in trial.STRATEGIES:
            require(summaries["group"][f"{store}/ascending/{arm}-dedup"]["dedup.removed"] > 0,
                    "no duplicate removed")
    rank_changes = sum(stats != cells[store, group, arm.replace("rank", "second"), cycle, query]
                       for (store, group, arm, cycle, query), stats in cells.items()
                       if arm.startswith("rank"))
    if details:
        details.mkdir()
        for key, result in summaries.items():
            for suffix, values in (("", result), ("-delta", paired(result))):
                (details / (key + suffix + ".json")).write_text(
                    json.dumps(values, indent=2, sort_keys=True) + "\n")
    return dict(completed=counts, workers=len(list(trial.schedule())), cells=len(cells),
                rank_changes=rank_changes, removed=sum(v["dedup.removed"] for v in cells.values()),
                placement="ordered" if inventory == ORDERED else "scatter",
                jsonl_sha256=sha256(payload).hexdigest())


if __name__ == "__main__":
    detail = Path(sys.argv[2]) if len(sys.argv) > 2 else None
    print(json.dumps(verify(gzip.decompress(Path(sys.argv[1]).read_bytes()), detail), indent=2))
