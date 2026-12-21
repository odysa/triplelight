"""Replay every admitted native phase. Never impute unfinished comparisons."""

import argparse
import json
from pathlib import Path
import math

import native_flow as n
from scale_policy import require, read
from resources import identity


def tail(values):
    xs = sorted(values)
    return {f"p{q}": xs[math.ceil(len(xs) * q / 100) - 1] for q in (50, 95, 99)}


def summarize(s, folder, store):
    usage = read(folder / "resources.json")
    summary = dict(
        wall_ns=usage["wall_ns"],
        temporary_peak_sampled_bytes=usage["temporary_peak_sampled_bytes"],
    )
    if not s.orders:
        lines = [
            json.loads(line) for line in (folder / "stdout").read_text().splitlines()
        ]
        total = sum(x["ns"] for x in lines)
        summary.update(
            requests=len(lines),
            request_ns=tail([x["ns"] for x in lines]),
            sum_ns=total,
            process_rss_bytes=usage["max_rss_bytes"],
            batch_per_s=1e9 * len(lines) / usage["wall_ns"],
            summed_query_per_s=1e9 * len(lines) / total if total else None,
        )
        if s.arm == "A":
            summary["open_ns"] = read(folder / "stderr")["open_ns"]
        else:
            summary["read_bytes"] = sum(x["bytes"] for x in lines)
            summary["seeks"] = sum(x["seeks"] for x in lines)
    else:
        summary.update(
            rss_sampled_bytes=usage["rss_sampled_bytes"],
            rss_largest_process=usage["rss_largest_process"],
            rss_sum_of_maxima=usage["rss_sum_of_maxima"],
            cpu_s=sum(x["user_s"] + x["system_s"] for x in usage["processes"].values()),
            native_input_rows_per_s=len(s.orders)
            * store["rows"]
            * 1e9
            / usage["wall_ns"],
        )
        if s.action == "build":
            index = read(folder / "image.json")["bytes"]
            total = index + store["dictionary"] + store["metadata"]
            summary.update(
                index_bpt=index / store["rows"],
                with_native_dictionary_bpt=total / store["rows"],
                fraction_original=total / store["total"],
                migration_rows_per_s=store["rows"] * 1e9 / usage["wall_ns"],
            )
    return summary


def images_in(root, manifest):
    result = {}
    for arm in ("E", "F"):
        if manifest is None:
            path = root / arm / "image"
            if path.exists():
                result[arm] = identity(path)
        else:
            key = f"{root.name}/{arm}/image"
            if key in manifest:
                result[arm] = {t: manifest[key][t] for t in ("bytes", "sha256")}
    return result


def replay(root, protocol, manifest):
    spec = read(protocol)
    binding = read(root / "binding.json")
    ending = read(root / "finished.json")
    require(
        spec["design"] == n.design() and binding["protocol"] == identity(protocol),
        "unregistered replay",
    )
    require(
        spec["tools"] == binding["tools"]
        and binding["boot"] == spec["boot"] == ending["boot"],
        "tools or boot",
    )
    store = binding["store"]
    require(n.store_info(store["files"]) == store, "store accounting")
    feeds = binding["initial"].copy()
    if binding["trace"]:
        sampled = read(root / "projection.json")
        require(
            identity(root / "trace") == binding["trace"] == sampled["trace"],
            "trace digest",
        )
        anchors = sampled["anchors"]
        require(
            len(anchors) == 4
            and all(r[2] ^ r[3] == 1 << 62 for r in anchors)
            and (root / "trace").read_bytes()
            == b"".join(n.field.PROBE.pack(*r) for r in anchors),
            "anchor encoding",
        )
    inventory = images_in(root, manifest)
    files = {k: v["bytes"] for k, v in store["files"].items()}
    statuses = read(root / "status.json")
    require(set(statuses) == {s.name for s in n.schedule()}, "incomplete denominator")
    images = {}
    gold = None
    out = {}
    for s in n.schedule():
        folder = root / s.name
        status = statuses[s.name]
        require(
            status == read(folder / "verdict.json")["status"], "phase classification"
        )
        if status != "ok":
            require(status.startswith("failed "), "unknown failure")
            out[s.name] = dict(failure=status)
            continue
        n.prerequisites(s, images, binding["trace"], gold)
        sizes = files.copy()
        sig = inventory.get(s.arm)
        if sig:
            sizes["image"] = sig["bytes"]
        gold = n.consistency(s, folder, store["rows"], sizes, feeds, gold, images, sig)
        out[s.name] = summarize(s, folder, store)
    require(read(root / "digests.json") == feeds, "stream digests")
    require(
        ending["status"] == int(any(x != "ok" for x in statuses.values())),
        "final status",
    )
    return dict(
        attempts=out, images=images, feeds=feeds, source_bpt=store["bytes_per_triple"]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("--inventory", type=Path)
    args = parser.parse_args()
    inventory = read(args.inventory) if args.inventory else None
    print(
        json.dumps(
            replay(args.root, args.protocol, inventory), sort_keys=True, indent=2
        )
    )
