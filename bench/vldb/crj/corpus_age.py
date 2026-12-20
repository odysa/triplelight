#!/usr/bin/env python3
"""Separate worker generation, different-query priming and exact repetition on c2rpqs/124."""
import argparse
from collections import Counter
import gzip
from pathlib import Path
import sys

import corpus
import corpus_cohort_pack as panel
from corpus_mirror_design import design
from corpus_pack import LINKS, LINKS_HASH, digest, encoded, parse, pinned, require

TARGET = "c2rpqs/124"
PRIME = "c2rpqs/234"
ORIGINAL = "timing"
FRESH = "first124"
AGED = "after234"
ANCHORS = {f"timing-crjmain-crj1-{mode}": (ORIGINAL, mode) for mode in ("ids", "http")}


def launch(rows, keys, runs, mode, reference, original):
    """Track generation-local request slots even across repeated query IDs."""
    expected = [(k, i) for k in keys for i in range(runs)]
    require([(r["id"], r["repeat"]) for r in rows] == expected, "incorrect repetition order")
    require(not original or keys[keys.index(TARGET) - 1] == "c2rpqs/143", "wrong predecessor")
    age, generation, clean, targets = 0, 1, True, []
    previous = None
    for row in rows:
        require(row["start"] == generation, "wrong process generation")
        age += 1
        ok = row["status"] == "ok"
        if ok:
            require(row["typed"] == reference[row["id"]], "HDT mismatch")
        if row["id"] == TARGET:
            meter = row[mode + "_ns"] if ok else None
            # Positive controls require the prescribed uninterrupted successful prefix.
            # The original ten-query job deliberately includes the /143 failure.
            targets.append(dict(start=generation, slot=age, previous=previous,
                                status=row["status"], meter_ns=meter, usable=ok and (original or clean)))
        clean = clean and ok and not row.get("aborted")
        previous = row["status"]
        if row.get("aborted"):
            age = 0
            generation += 1
    return targets


def study(meta, groups, workers, reference, original):
    mode, runs = meta["mode"], meta["runs"]
    keys = list(meta["query_sha256"])
    positions = design(meta["schedule"])
    results = {}
    for arm, expected in positions.items():
        rows = groups[arm]
        launches = [i for pair in expected["workers"] for i in pair]
        width = len(keys) * runs
        require(len(rows) == width * 4, "missing launch")
        target = []
        for j, i in enumerate(launches):
            chunk = rows[j * width:(j + 1) * width]
            require(all((r["worker"], r["arm"], r["block"]) == (i, arm, j // 2) for r in chunk),
                    "wrong launch")
            target.append(launch(chunk, keys, runs, mode, reference, original))
        segments = workers[arm]
        dr = [r["cgroup"]["read_bytes_delta"] for r in rows]
        results[arm] = dict(attempts=len(rows), statuses=Counter(r["status"] for r in rows),
                            hdt_matches=sum(r["status"] == "ok" for r in rows),
                            wall_ns=sum(r["wall_ns"] for r in rows),
                            starts=len(segments), peak_cgroup_bytes=max(s["peak_bytes"] for s in segments),
                            oom_kills=sum(s["oom_kill"] for s in segments),
                            read_bytes=sum(dr) if None not in dr else None,
                            target=target,
                            by_repeat=[corpus.distribution(p[i]["meter_ns"] for p in target if p[i]["usable"])
                                       for i in range(runs)])
    return results


def series(arm, repeat=0):
    return [p[repeat]["meter_ns"] if p[repeat]["usable"] else None for p in arm["target"]]


def difference(lhs, rhs):
    return [a - b if None not in (a, b) else None for a, b in zip(lhs, rhs, strict=True)]


def summarize(values):
    paired = [v for v in values if v is not None]
    return dict(passes_ns=values, wins=sum(v < 0 for v in paired), losses=sum(v > 0 for v in paired),
                ties=paired.count(0), paired=len(paired), paired_sum_ns=sum(paired) if paired else None)


def controls(phase, arm):
    """Use the original fresh/aged indicator to select first exposures in the two new designs."""
    old = phase[ORIGINAL][arm]
    fresh = series(phase[FRESH][arm])
    aged = series(phase[AGED][arm])
    mapped = [f if p[0]["slot"] == 1 else a for p, f, a in zip(old["target"], fresh, aged, strict=True)]
    return dict(original=series(old), fresh=fresh, aged=aged, generation_matched=mapped)


def compare(phase):
    data = {a: controls(phase, a) for a in phase[ORIGINAL]}
    out = {}
    for arm, tests in data.items():
        contrasts = {}
        for baseline in ("main", "disabled"):
            if baseline == arm:
                continue
            ref = data[baseline]
            delta = {k: difference(tests[k], ref[k]) for k in tests}
            delta["interaction"] = difference(delta["fresh"], delta["aged"])
            delta["residual"] = difference(delta["original"], delta["generation_matched"])
            contrasts[baseline] = {k: summarize(v) for k, v in delta.items()}
        repetitions = {}
        for kind in (FRESH, AGED):
            rows = phase[kind][arm]
            repetitions[kind] = [summarize(difference(series(rows, i), series(rows))) for i in (1, 2)]
        out[arm] = dict(fresh_minus_aged=summarize(difference(tests["fresh"], tests["aged"])),
                        repeated_minus_first=repetitions, versus=contrasts)
    return out


def report(folder):
    runs, receipts = corpus.load(folder)
    corpus.schedule(runs)
    observer = runs[corpus.OBSERVER]
    reference = pinned(LINKS, LINKS_HASH)["answers"]
    require(reference[TARGET][0] == 0 and reference[PRIME][0] == 9, "control cardinalities")
    directory = folder / "worker-age"
    present = {p.name.removesuffix(".json.gz") for p in directory.glob("*.json.gz")}
    require(present <= panel.AGE_TAGS.keys(), "unexpected age trial")
    hashes, boots, campaigns = {}, set(), {}
    windows = [r["utc_seconds"] for r in runs.values()]
    checked = {"ids": {}, "http": {}}
    for path in sorted((folder / "cohorts").glob("*.json.gz")):
        tag = path.name.removesuffix(".json.gz")
        if tag not in ANCHORS:
            run = parse(gzip.decompress(path.read_bytes()))
            panel.validate(run, tag, observer)
            windows.append(run["utc_seconds"])
    for tag, (phase, mode) in (ANCHORS | panel.AGE_TAGS).items():
        if phase != ORIGINAL and tag not in present:
            continue
        parent = folder / "cohorts" if phase == ORIGINAL else directory
        raw = gzip.decompress((parent / f"{tag}.json.gz").read_bytes())
        run = parse(raw)
        require(raw == encoded(run), "noncanonical age pack")
        meta, groups, segments = panel.validate(run, tag, observer)
        arms = study(meta, groups, segments, reference, phase == ORIGINAL)
        checked[mode][phase] = arms
        hashes[tag] = digest(raw)
        boots.add(run["trial_boot_sha256"])
        times = run["utc_seconds"]
        windows.append(times)
        elapsed = times["complete"] - times["started"]
        require(elapsed > 0, "missing elapsed seconds")
        n = sum(a["attempts"] for a in arms.values())
        ok = sum(a["hdt_matches"] for a in arms.values())
        first = corpus.distribution(p[0]["meter_ns"] for a in arms.values() for p in a["target"]
                                    if p[0]["usable"])
        residual = elapsed * 10**9 - sum(a["wall_ns"] for a in arms.values())
        campaigns[tag] = dict(utc_seconds=times, elapsed_s=elapsed, attempts=n, hdt_matches=ok,
                              submitted_per_s=round(n / elapsed, 6), typed_per_s=round(ok / elapsed, 6),
                              unclocked_ns=residual, unclocked_ceiling_ns=residual + 10**9,
                              first_target_clock=first, arms=arms)
    require(len(boots) == 1 and len(set(hashes.values())) == len(hashes), "boot drift or reused packs")
    windows.sort(key=lambda t: t["started"])
    require(all(a["complete"] <= b["started"] for a, b in zip(windows, windows[1:])), "overlapping jobs")
    require(list(campaigns) == sorted(campaigns, key=lambda k: campaigns[k]["utc_seconds"]["started"]),
            "changed age phase order")
    comparisons = {mode: compare(t) for mode, t in checked.items() if len(t) == 3}
    return dict(format="crj-worker-age-v1", observer_sha256=receipts[corpus.OBSERVER],
                reference_sha256=LINKS_HASH, packs_sha256=hashes, campaigns=campaigns, comparisons=comparisons,
                pending=[tag for tag in panel.AGE_TAGS if tag not in present])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--complete", action="store_true")
    args = parser.parse_args()
    result = report(args.folder)
    if args.verify:
        require(args.verify.read_bytes() == encoded(result), "worker-age report drift")
    else:
        sys.stdout.buffer.write(encoded(result))
    if args.complete and result["pending"]:
        raise SystemExit("missing worker-age receipts")


if __name__ == "__main__":
    main()
