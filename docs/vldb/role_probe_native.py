"""Check one ordered lookup release against byte paths, frozen raw ranks and G17."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path
from typing import NamedTuple

from . import role_guard_native as guard, role_lookup as lookup, role_rank_native as prior
from . import role_probe_book as books
from .role_costs import require
from .role_prices import digest


class Batch(NamedTuple):
    worker: guard.Release
    driver: str
    register: str
    forecast: str
    arms: tuple


SHARED = "04484e9196661df9bc458ef41b3a28651fa10e23"
RELEASES = {
    "g23": Batch(guard.Release("c064d93759eee6afca801d9645ad3b6d979e4704",
                               "d8b24d2db4f1c96e73fd106a9a696a8b89e630e0d805441d4a9491979835647c",
                               17_313_584),
                 "0964ec87e0da2bc7ded4aada815102c951dfed63d754d5be9834987ee0efbff5",
                 "f2912bf40f91b2344dc913673aee2fbff0529309", SHARED, ("clipped",)),
    "g24": Batch(guard.Release("31d31d2a0573a1177d93bbef678a735ddb9b03f7",
                               "c5157c8eec8bf7bb7dc4469508fe3fa182e19b8cba1d1c160d8cecf89aa307c0",
                               17_444_112),
                 "708b16abda0ec2cccff00c90082745c6224f832eb4aa7c6e3e2eb2236afa5ad6",
                 "c55aedea720411464a6c51e954f0c7842fc0dc1a", SHARED, ("safe",)),
    "g25": Batch(guard.Release("b0e00e267b2cacceeaea3b1fb4bf85e531f9326b",
                               "3e4e5dccb6b84b62250f353043e6dc1e61225cdc0ac12efb9ff0f021fa88cfb5",
                               17_559_152),
                 "7b0ce434bc9d0d0b4395aab502513850d0bc266b2c672d6b251509a268b0caed",
                 "0adaa0b9461f67ecc18014596510f2ee622645cd", "1227ec6ce4af63c7cc8ce34fb7f2c29a382b9cde", ("aligned", "dense")),
}
RANKS = "56af0952dcb14580acf7a306fb4ecd7b9be595868ec1ed7cc9e48368d3e2b0f0"


def profiles():
    calls = books.baseline.calls
    payload = calls.unpack()
    require(digest(payload) == RANKS, "changed observations")
    records = json.loads(payload)
    require(records["inputs"] == calls.inputs(), "changed rank cuts")
    prices = guard.read(calls.threshold.PACKET)
    index = {}
    for family in ("panels", "extras"):
        require(records[family].keys() == prices[family].keys(), "different cases")
        for name, rows in records[family].items():
            for row, line in zip(rows, prices[family][name], strict=True):
                arm, policy, star, *_ = line.split()
                for view in ("Marks", "Stream") if arm == "Marks" else (arm,):
                    key = family, name, (view, policy, int(star))
                    require(key not in index, "duplicate profile")
                    index[key] = row
    require(len(index) == 2208, "missing observations")
    return index


def check(row, request, partition, item, sample, book):
    """Only verified comparison charges may be replaced by the old Finger ledger."""
    require(row["guard"] == request["guard"] == book.arm, "different guard")
    key = request["projection"], request["policy"], int(request["star"])
    finger, _, _ = lookup.prediction(item, key, "finger")
    change, bill, addresses, costs = book.measure(sample)
    dynamic = item["traffic"][key]
    require(costs["calls"] == dynamic["leaders"] and
            costs["finger"] == finger["comparisons"]+finger["probes"] and
            costs["dynamic"] == dynamic["dynamic_comparisons"]+dynamic["dynamic_probes"],
            "different comparison population")
    expected = finger | change
    require(guard.canonical(row["lookup"]) == guard.canonical(expected),
            ("different lookup", expected, row["lookup"]))
    before = dict(row, guard="finger", lookup=finger)
    if book.arm == "clipped":
        require("decision_table" not in row and not bill["logical_bytes"], "unexpected table")
    else:
        actual = before.pop("decision_table")
        require(guard.canonical(bill) == guard.canonical(actual), ("different table", bill, actual))
    original, _ = lookup.verify_row(before, dict(request, guard="finger"), partition, item)
    costs["wide"] = int(row["rank_mask"]["wide"])
    costs["setup"] = finger["setup_comparisons"]
    costs["search"] = change["comparisons"] + change["probes"]
    for kind in ("dynamic", "finger"):
        v = costs["search"] - costs[kind]
        costs[kind + ("_less" if v < 0 else "_more" if v > 0 else "_equal")] = 1
    return original, expected, costs, addresses


def panel(root, name, item, release, book, by_rank, partial):
    label = f"{book.arm}/{name}"
    here = root / label
    if partial and not (here / "plan.json").is_file():
        return
    spec = guard.plan(label, item["packet"], item["image"], release.worker)
    require(guard.canonical(guard.read(here / "plan.json")) == guard.canonical(spec),
            ("changed panel", label))
    for slot, job in enumerate(spec["jobs"]):
        path = here / str(slot)
        if partial and not (path / "verdict.json").is_file():
            continue
        row, request, partition = prior.capture(path, item, spec, job)
        key = job[1], job[0], int(request["star"])
        sample = by_rank[item["family"], name.split("/")[1], key]
        try:
            yield slot, check(row, request, partition, item, sample, book)
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"{label} {' '.join(job)}: {exc}") from exc


def open_books(release, tables, executable):
    readers = {}
    for arm in release.arms:
        if arm == "clipped" or tables is None:
            payload = books.generate(arm)
        else:
            payload = (tables / (arm+".bin")).read_bytes()
        readers[arm] = books.Book(arm, payload)
        if payload and executable is not None:
            require(payload in executable, "table differs from the named worker")
    return readers


def audit(version, root, reference, *, builds_file=lookup.builds.PINS,
          manifest=None, reference_manifest=None, tables=None, partial=False):
    batch = RELEASES[version]
    grid = lookup.forecasts(builds_file)
    samples = profiles()
    original = {f"{arm}/{n}" for arm in lookup.ARMS for n in grid}
    first = prior.source(reference, reference_manifest, False, original, worker=lookup.SOURCE,
                         drivers=lookup.DRIVERS, register=lookup.REGISTER, forecast=lookup.FORECAST)
    wanted = {f"{arm}/{n}" for arm in batch.arms for n in grid}
    second = prior.source(root, manifest, partial, wanted, worker=batch.worker,
                          drivers=prior.DRIVERS | {"roles.py": batch.driver},
                          register=batch.register, forecast=batch.forecast)
    readers = open_books(batch, tables, None if manifest else (root / "launch").read_bytes())
    stats, addresses, changed, match = {}, {}, {}, Counter()
    for name, item in grid.items():
        family = item["family"]
        position = {}
        control = None
        for arm, book in readers.items():
            for slot, (row, body, costs, touched) in panel(
                    second, name, item, batch, book, samples, partial):
                if control is None:
                    tag = "finger/"+name
                    plan = guard.plan(tag, item["packet"], item["image"], lookup.SOURCE)
                    control = lookup.panel(first, tag, plan, item)
                old = control[slot][0]
                work = lookup.compare(old, row)
                if work["probe_changes"]:
                    changed[f"{arm}/{name}/{slot}"] = [r["tables"]["meeting_probes"]
                                                       for r in (old, row)]
                if slot in position:
                    previous, budget = position[slot]
                    require(body == budget, "encoding changed comparison charges")
                    match.update(lookup.compare(previous, row))
                position[slot] = row, body
                for label in (family, family+"/"+row["policy"]):
                    work_by_arm = stats.setdefault(label, {}).setdefault(arm, Counter())
                    work_by_arm.update(costs)
                    work_by_arm.update(work)
                    addresses.setdefault((label, arm), set()).update(touched)
    for (name, arm), locations in addresses.items():
        stats[name][arm]["distinct_bytes"] = sum(size for _, size in locations)
    count = sum(s["n"] for family in ("panels", "extras") for s in stats.get(family, {}).values())
    require(partial or count == 2208*len(batch.arms), "incomplete campaign")
    require(partial or match["n"] == 2208*(len(batch.arms)-1), "incomplete paired arms")
    return dict(attempts=count, complete=not partial, source=batch.worker.source,
                control=lookup.SOURCE.source, register=batch.register, forecast=batch.forecast,
                groups=stats, paired=match, probe_changes=changed,
                books={a: guard.identity(b.payload) for a, b in readers.items() if b.payload})


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("version", choices=RELEASES)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--reference-manifest")
    p.add_argument("--tables", type=Path, help="optional folder with pinned immutable .bin files")
    p.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
