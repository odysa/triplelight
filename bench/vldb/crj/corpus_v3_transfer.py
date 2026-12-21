#!/usr/bin/env python3
"""Lock candidate choices using synthetic training only, then score disjoint cohorts without refitting."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import corpus_v3 as review
import corpus_v3_controls as v3
import corpus_v3_robust as risk
import priced_effects
import replay_campaign as replay
from corpus_pack import digest, encoded, pinned, require

CAMPAIGN = "d469b1b4dcdde9721a14ecb9f0a1f996977818823cc465d24979b528b370508c"
ARMS = [f"{name}-{side}" for side in ("paired", "meeting") for name in risk.SHARED if name != "memo"]
SPLITS = ("held", "tails", "tradeoff")
TAGS = [f"costs-crj467-price1-{mode}" for mode in ("ids", "http")]


def eligible(rows):
    keep, excluded = {}, {}
    for key, row in rows.items():
        if row is None:
            excluded[key] = "unmatched"
            continue
        require(all(a in row for a in ARMS), "missing transferred alternative")
        if any(min(row[a]) == 0 for a in ARMS):
            excluded[key] = "zero endpoint"
        else:
            keep[key] = {a: row[a] for a in ARMS}
    return dict(counts=keep, excluded=excluded)


def synthetic(folder, split):
    root = folder.parent / "crj-posting-prices"
    spec = pinned(root / "campaign.json", CAMPAIGN)
    group = spec["fixtures"][split]
    controls, checksums, panels = {}, {}, []
    with TemporaryDirectory() as tmp:
        reference = replay.fixture(Path(tmp) / split, group)
        for mode in ("ids", "http"):
            key = f"{split}-{mode}-diagnostic"
            location = Path(tmp) / key
            replay.unpack(root / key, location)
            meta, groups = replay.inspect(location)
            binaries = dict(main=v3.WORKERS["crj467"][mode], release=v3.WORKERS["price1"][mode])
            require(meta["mode"] == mode and meta["diagnostics"] and meta["boot_sha256"]
                    and meta["binaries"] == binaries == spec["binaries"][mode]
                    and list(groups) == group["arms"], "different training workers or controls")
            replay.check_controls(controls, split, "diagnostic", meta)
            replay.check_logs(location, groups)
            replay.check_fixture(meta, groups, reference, replay.checksum(Path(tmp) / split / "manifest.json"))
            require(all(list(meta["query_sha256"]) == [x["id"] for x in rows]
                        and all(x["status"] == "ok" for x in rows) for rows in groups.values()), "incomplete training")
            priced_effects.analyze(groups, {}, None)
            records = {a: priced_effects.samples(groups[a]) for a in ARMS}
            data = {}
            for k in meta["query_sha256"]:
                if all(records[a][k]["eligible"] for a in ARMS):
                    data[k] = {a: [records[a][k]["events"], records[a][k]["items"]] for a in ARMS}
                else:
                    data[k] = None
            panels.append(eligible(data))
            checksums[mode] = replay.checksum(location / "complete.json")
    require(panels[0] == panels[1], "different synthetic counts")
    return dict(digests=checksums, **panels[0])


def training(folder):
    panel = synthetic(folder, "train")
    fits = {k: risk.fit(panel["counts"], any_mix) for k, any_mix in (("pooled", False), ("any_mix", True))}
    require(all(fits.values()), "unavailable training objective")
    return dict(format="crj-v3-fixed-training", source_sha256=CAMPAIGN, candidates=ARMS,
                evaluation=dict(synthetic=SPLITS, wd2=TAGS, finite_prices=risk.PRICES),
                train=panel, choices=fits)


def test_panel(job):
    rows = dict.fromkeys(job["arms"]["main"]["normalized"])
    observed = job["pricing"]["totals"]
    for key in rows:
        if all(key in observed[a]["selected"] for a in ARMS):
            row = {}
            for a in ARMS:
                stream = job["arms"][a]["normalized"][key]["batches"]
                event, = [b for b in stream if b["eligible"]]
                row[a] = [event["events"], event["items"]]
            rows[key] = row
    return eligible(rows)


def score(panel, fits):
    q = panel["counts"]
    if not q:
        return dict(panel, unavailable="no common positive-work queries")
    scheduled, profiles = {}, {}
    for name, policies in fits.items():
        for kind in ("pure", "mixed"):
            weights = policies[kind]["weights"]
            label = next(iter(weights)) if len(weights) == 1 else name + "/" + kind
            profiles[label] = weights
            scheduled[name + "/" + kind] = label
        for tie in policies["pure_ties"]:
            profiles[tie] = {tie: 1}
    scored = {}
    for label, weights in profiles.items():
        expected = {k: risk.interpolate(row, weights) for k, row in q.items()}
        scored[label] = risk.assess(q, expected)
    return dict(panel, locked=scheduled, performance=scored)


def evaluate(folder, fitted):
    raw = encoded(risk.exact(fitted))
    require(raw == (folder / "v3/training.json").read_bytes(), "training decisions changed")
    result = review.report(folder)
    require(not result["issues"] and all(tag in result["campaigns"] for tag in TAGS), "invalid scoring input")
    panels = {k: synthetic(folder, k) for k in SPLITS}
    for tag in TAGS:
        panels[tag] = test_panel(result["campaigns"][tag])
    for panel in panels.values():
        require(not panel["counts"].keys() & fitted["train"]["counts"].keys(), "overlapping train and test")
    return dict(format="crj-v3-transfer", training_sha256=digest(raw),
                wd2_sha256={tag: result["packs_sha256"][tag] for tag in TAGS},
                cohorts={k: score(p, fitted["choices"]) for k, p in panels.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--train", action="store_true")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    trained = training(args.folder)
    result = trained if args.train else evaluate(args.folder, trained)
    raw = encoded(risk.exact(result))
    if args.verify:
        require(args.verify.read_bytes() == raw, "transfer result drift")
    else:
        sys.stdout.buffer.write(raw)
