"""Replay full-prefix credits, admitted ranks and all measured POS work independently."""
from collections import Counter
from pathlib import Path

from clip_plan import ARMS
from overlap_release import accounting
from role_checks import one, records, require
from role_ledger import ORDERS, gross
from role_payload_plan import DIRECTORY, capacity
from role_release import read


PRIOR = Path(__file__).resolve().parents[2] / "results/vldb-packed-overlap/observations.json.gz"


def phases(item, cache):
    parts = [[]]
    for line in item["events"]:
        if line.startswith("probe_begin "):
            require(line == "probe_begin repeat=" + str(len(parts)-1), "lost invocation")
            parts.append([])
        else:
            parts[-1].append(line)
    pools = [dict(bytes=gross(cache, k), directory=DIRECTORY, posting_header=168, slots=32)
             for k in ORDERS if gross(cache, k)]
    require(len(parts) == 5 and records(parts[0]) == {"packed_pool": pools}, "pool geometry")
    return [records(p) for p in parts[1:]]


def work(reply, events, cache, arm, resident):
    pair, multi, _, admission = ARMS[arm]
    role = accounting(events, cache, resident)
    paid = role["asked"] * role["packed"]
    kernel = one(events, "packed_filter") or one(events, "packed_multi")
    require(len(events["packed_filter"]) + len(events["packed_multi"]) == bool(paid), "kernel count")
    require(reply["packed"] == role["packed"] and bool(reply["seeks"]) != bool(role["packed"]),
            "execution contradicts grant")
    require(not events["packed_workspace"] and not events["packed_intersection"], "unexpected posting")
    stats = Counter(asked=role["asked"], packed=role["packed"], paid=paid,
                    excluded=int(role["trace"] == {"state": "empty"}))
    current = resident
    if paid:
        require(kernel.get("mode") == pair if events["packed_filter"] else kernel.get("policy") == multi,
                "unregistered kernel")
        stats.update(visits=kernel["visits"], changes=kernel.get("changes", 0))
    else:
        require(not events["packed_access"] and not events["packed_boundary"], "read without credit")
    if not paid or pair != "progressive":
        require(not events["packed_admission"] and not events["packed_progressive"], "unexpected coverage")
    for entry in events["packed_admission"]:
        state, size = entry["state"], entry["bytes"]
        require(entry["mode"] == admission and state in ("created", "hit", "deferred"),
                "invalid admission")
        require(0 < size <= capacity(cache, "pos")//2 if state == "created" else size == 0,
                "invalid retained charge")
        current += size
        stats[state] += 1
    stats.update(resident=current, high=current+paid)
    require(stats["high"] <= capacity(cache, "pos"), "capacity exceeded")
    if paid and pair == "progressive":
        shared = one(events, "packed_progressive")
        require(shared and stats["hit"] + stats["created"] == shared["targets"], "incomplete coverage")
        stats["reused"] = shared["reused"]
    if paid and pair == "carry":
        stats["reused"] = one(events, "packed_carry")["replays"]
    for event in events["packed_access"]:
        require(event["frame_rows"] == event["decoded_rows"] + event["mask_rows"]
                and event["matched_rows"] <= event["frame_rows"] <= event["frames"]*256
                and event["payload_bytes"] <= event["frames"]*6171
                and all(not event[k] for k in ("references", "lane_rows", "gap_frames", "shared_frames",
                                                "donor_retries", "donor_bytes", "donor_rows",
                                                "donor_decoded_rows")), "unexpected frame path")
        stats.update(direct=event["payload_bytes"], frames=event["frames"],
                     masked=event["mask_rows"], decoded=event["decoded_rows"])
    for event in events["packed_boundary"]:
        stats.update(boundary=event["frames"], boundary_bytes=event["payload_bytes"])
    require(reply["bytes"] >= stats["direct"] and reply["reads"] >= reply["misses"], "impossible reads")
    stats.update({k: reply[k] for k in ("seeks", "probes", "hits", "misses", "evictions", "reads", "bytes")})
    return stats


def evaluate(items, forecasts, check):
    previous = {tuple(item["assignment"]): records(item["samples"])["sample"]
                for item in read(PRIOR)["samples"]}
    totals, rows, diffs, old = {}, {}, [], []
    verified = 0
    for item, expected in zip(items, forecasts, strict=True):
        if item["status"] != "ok":
            continue
        _, cache, panel, arm, i = item["job"]
        replies = check(item)
        data = phases(item, cache)
        held = 0
        for j, (reply, events, pred) in enumerate(zip(replies, data, expected, strict=True)):
            key = (cache, panel, arm, i, j)
            stats = work(reply, events, cache, arm, held)
            held = stats["resident"]
            rows[key] = stats
            if panel == "same" and arm in ("cursor", "words") and j < 2:
                verified += 1
                if previous[i, cache, arm][j] != reply:
                    old.append([key, previous[i, cache, arm][j], reply])
            if stats != Counter(pred):
                delta = {k: [pred.get(k, 0), stats[k]] for k in stats.keys() | pred.keys()
                         if pred.get(k, 0) != stats[k]}
                diffs.append([key, delta])
            label = f"{cache}-{panel}-{arm}-{j}"
            group = totals.setdefault(label, Counter())
            group.update(stats)
            group.update(calls=1, ids=reply["count"])
    changes = []
    for (cache, panel, arm, i, j), stats in rows.items():
        if arm != "combined":
            continue
        for base in ("cursor", "words", "progressive"):
            other = rows.get((cache, panel, base, i, j))
            if other is not None:
                change = {k: stats[k]-other[k] for k in ("packed", "paid", "high", "resident",
                          "reads", "bytes", "direct", "visits", "reused", "seeks", "probes")
                          if stats[k] != other[k]}
                if change:
                    changes.append([cache, panel, i, j, base, change])
    summary = dict(samples=len(rows), totals=totals, paired_changes=changes, prediction_errors=diffs,
                   prior_checks=verified, prior_differences=old)
    return rows, summary
