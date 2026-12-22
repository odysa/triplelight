"""A90. Reconcile additional interval admissions under an explicit query allowance."""

import argparse
import json
from pathlib import Path

from evidence import DUMPS, RESULTS, require
from remaining_check import OUT as BASE, PIN as PREVIOUS
from report_check import SHAPES, audit as reference, record
from role_check import images

PIN = "fa9fc39c9ddad0aeaf8c57e2fb0845c7501d405f"
OUT = RESULTS / "fit-a90"
POLICIES = ("remaining", "fit")


def verify(key, new, old, ample, cap):
    """Only a correctly paid partial replacing a refusal may differ."""
    require(new["trace"][7] <= cap and old["trace"][7] <= cap, (key, cap))
    if new == old:
        return False
    require(key[0] != "moved" and key[1] == "pso", key)
    require(new["buy"] in ("match", "quarter"), key)
    x, y = old["offer"], new["offer"]
    require(x[9] == 1 and x[7] == 0 and y[9] == 0 and y[7] > 0, (key, x, y))
    require(x[0] == y[0] and x[4:7] == y[4:7], (key, x, y))
    require(new["range"][0] == 1 and not any(old["range"]), key)
    upper, floor, peak = new["range"][5:8]
    eager = ample["eager"]["offer"]
    require(eager[7] and eager[0] == y[0] and y[1] <= upper <= floor <= eager[1], key)
    require(0 < peak <= new["trace"][7] <= cap, key)
    require(y[2] <= x[2] and new["reads"] <= old["reads"] + y[1], key)
    return True


def tiers(graph):
    return (128, 256, 512) if graph in DUMPS else (256,)


def audit(graph, folder, data=None):
    prior = BASE / "priced"
    settings = dict(role="table", packet="priced")
    high = reference(graph, prior, data, pin=PREVIOUS, checkpoint="remaining", **settings)
    expected = images(prior, graph)
    driver = None
    for kib in tiers(graph):
        cap = kib << 10
        batches = []
        for policy in POLICIES:
            path = folder / str(kib) / policy
            require(images(path, graph) == expected, (kib, graph, policy))
            with (path / f"{graph}.jsonl").open() as fp:
                actual = json.loads(next(fp))["driver"]
                driver = driver or actual
                require(driver == actual, "different executable")
            batch = reference(graph, path, data, pin=PIN, checkpoint=policy,
                              allowance=cap, **settings)
            require(batch.keys() == high.keys(), (kib, graph, policy))
            batches.append(batch)
        old, new = batches
        for key, group in new.items():
            for arm, row in group.items():
                verify(key, row, old[key][arm], high[key], cap)
        yield kib, old, new


def summarize(graph, trials):
    for kib, old, new in trials:
        print(graph, kib, 8 * len(old), "visits")
        for arm in ("match", "quarter"):
            counts = [0, 0, 0]
            extremes = []
            for key in old:
                a, b = old[key][arm], new[key][arm]
                if a != b:
                    x, y = a["reads"], b["reads"]
                    counts[1 + (y > x) - (y < x)] += 1
                    extremes.append((y/x, str(key), x, y))
            print(graph, kib, arm, counts, min(extremes, default=None), max(extremes, default=None))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", choices=SHAPES)
    for k in ("data", "output", "unsigned", "moved", "driver"):
        parser.add_argument("--" + k, type=Path)
    args = parser.parse_args()
    if args.output and not all((args.data, args.unsigned, args.moved, args.driver)):
        parser.error("missing workers")
    for graph in (args.graph,) if args.graph else SHAPES:
        if args.output:
            for kib in tiers(graph):
                for policy in POLICIES:
                    job = argparse.Namespace(**vars(args))
                    job.output = args.output / str(kib) / policy
                    job.output.mkdir(parents=True, exist_ok=True)
                    record(graph, job, pin=PIN, role="table", packet="priced",
                           checkpoint=policy, allowance=kib << 10)
        summarize(graph, audit(graph, args.output or OUT, args.data))


if __name__ == "__main__":
    main()
