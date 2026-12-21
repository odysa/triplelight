"""Reconcile transient stream charges separately from retained projection work."""

from functools import partial

from factor_compressed import STORAGE
from factor_compressed_check import FIELDS, projection
from factor_compressed_receipts import replay
from factor_filter_trials import READERS, ROUTE
from factor_scope import require

SCRATCH = 1 << 20
TRAFFIC = {
    "packed_filter": "mode input_rows target_blocks visits direct_frames",
    "packed_multi": "policy input_rows rounds changes resident target_blocks visits direct_frames",
    "packed_directory": "method words comparisons",
    "packed_scratch": "source requested",
    "packed_split": "requested charged parts owner borrowed rollback",
}
LABELS = {"mode", "policy", "method", "source"}


def cold(events):
    capacities = []
    for line in events:
        if line.startswith("packed_pool "):
            values = dict(token.split("=") for token in line.split()[1:])
            capacities.append(int(values["bytes"]) - int(values["directory"]))
    require(len(capacities) == 4 and min(capacities) > 0)
    return max(capacities) < SCRATCH <= sum(sorted(capacities)[:2])


def partition(events):
    standard, streaming = [], {}
    for event in events:
        require(STORAGE.fullmatch(event))
        name, *tokens = event.split()
        if name in FIELDS:
            standard.append(event)
            continue
        require(name in TRAFFIC and name not in streaming)
        row = dict(token.split("=", 1) for token in tokens)
        require(list(row) == TRAFFIC[name].split() and len(tokens) == len(row))
        require(all(k in LABELS or v.isdecimal() for k, v in row.items()))
        streaming[name] = {k: v if k in LABELS else int(v) for k, v in row.items()}
    return standard, streaming


def charge(reader, stream, stats, completed):
    scratch = stream.get("packed_scratch")
    split = stream.get("packed_split")
    if split:
        require(reader.split and split["requested"] == SCRATCH)
        charged = split["charged"]
        require(charged == split["owner"] + split["borrowed"] <= SCRATCH)
        require(0 <= split["parts"] <= 4)
        if charged == SCRATCH:
            # Serial, fresh process. No other client can return a whole
            # workspace between the single and partial reservation passes.
            require(split["rollback"] == 0 and split["parts"] >= 2 and split["borrowed"] > 0)
            stats[f"parts_{split['parts']}"] = 1
        else:
            require(split["rollback"] == charged)
        stats.update({f"split_{k}": v for k, v in split.items()})
        stats["split_attempts"] = 1
    if scratch is None:
        require(not completed or not split)
        return False
    source = scratch["source"]
    require(scratch["requested"] == SCRATCH and reader.policy != "full")
    require(source in ({"local", "borrowed", "split", "declined"} if reader.split else {"local", "declined"}))
    require((source == "split") == bool(split and split["charged"] == SCRATCH))
    if split:
        require(source in {"split", "declined"})
    stats["scratch_requested"] = SCRATCH
    stats[f"scratch_{source}"] = 1
    if source != "declined":
        stats["scratch_admitted"] = SCRATCH
        return True
    return False


def method(reader, stream, stats, width, live, bounds, held):
    pair, many = stream.get("packed_filter"), stream.get("packed_multi")
    require(width in (2, 3) and bool(pair) == (width == 2) and bool(many) == (width == 3))
    row = pair or many
    low = row["input_rows"]
    high = bounds[0] - (width - 1) * low
    require(low >= 32 and high >= max(512, low) and (low < 512 or high > 16 * low))
    require(bounds[1] == low + (width - 1) * high and live <= low)
    require(stats["intersections"] == 0 and stats["matched_rows"] >= low)
    require(reader.policy in ("hybrid", "fence"))
    if pair:
        route = pair["mode"]
        require(route == "fence" or route == "target" and reader.policy == "hybrid")
    else:
        route = many["policy"]
        require(route == ("window" if reader.policy == "fence" else "adaptive"))
        require(many["resident"] == 0 and 0 <= many["changes"] < many["rounds"])
        stats.update(rounds=many["rounds"], changes=many["changes"])
    trace = stream.get("packed_directory")
    if route == "target":
        require(not trace and not held)
        # The posting reservation excludes this subsequent source fold.
        stats["separate_target_source_folds"] = 1
        require(stats["dense"] == stats["build"] == 1 and not stats["hit"])
        require(stats["built_rows"] == high and stats["matched_rows"] == low + high)
    else:
        require(held and trace and trace["method"] == "restart")
        require(not stats["build"] and not stats["hit"])
        stats.update(directory_words=trace["words"], directory_comparisons=trace["comparisons"])
    stats.update(input_rows=low, target_blocks=row["target_blocks"], visits=row["visits"],
                 filter_direct_frames=row["direct_frames"])
    require(stats["mask_rows"] == 256 * (stats["direct_frames"] + row["direct_frames"]))
    return route


def project(reader, events, status=None, width=None, live=None, bounds=None):
    standard, stream = partition(events)
    stats = projection(standard)
    held = charge(reader, stream, stats, status is not None)
    if status is not None and reader.cache == 64 and any(e.startswith("packed_pool ") for e in events):
        stats["cold_capacity_changed"] = int(not cold(events))
    if status is None:
        for label in ("packed_filter", "packed_multi", "packed_directory"):
            if label in stream:
                stats[f"unconfirmed_{label}"] = 1
        return stats
    if "packed_filter" in stream or "packed_multi" in stream:
        require(status == "accepted")
        route = method(reader, stream, stats, width, live, bounds, held)
    else:
        require(not held and "packed_directory" not in stream)
        projection(standard, status, width, live, bounds)
        route = "posting"
    if status == "accepted":
        stats[f"via_{route}"] = 1
        stats["empty"] = int(live == 0)
        stats["emitted"] = live
    else:
        require(not stream or status == "declined")
    return stats


def receipt(folder, packet, mode, job):
    row = replay(folder, packet, mode, job, route=ROUTE, project=partial(project, READERS[mode]))
    if "logical" in row and "input_rows" in row["physical"]:
        require(row["minimum"] == row["physical"]["input_rows"])
    return row
