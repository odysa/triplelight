"""Pair each implicit register with the same Finger and Small control independently."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_implicit as price, role_lookup as lookup, role_small_native as compact
from . import role_rank_native as prior, role_guard_native as guard
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("973cb44a69d03efcf5f754e8e216c7eca057ed6d",
                       "1fb6774a409e128df36cf36ba620167e45c45586e15ac9ea1a8849cf072c878a",
                       17_069_056)
DRIVERS = prior.DRIVERS | {"roles.py": "8f464b34e5d1e416a44bdd167f55439e801cd7b020fcad8c5579e2538558b865"}
FORECAST = "e41353b916dab43a899fc87ddb4b8d7f88e639e9"
REGISTER = "b88e0e6ea761bfd8bb99bca6ab2f1139bd490c7a"
LEDGER = "b763badef193554761f9d135ce83c2f81abd7ed1941be5edb68a968976e5532c"


def forecasts(archive):
    require(digest(price.PACKET.read_bytes()) == LEDGER, "different implicit forecast")
    packet = guard.read(price.PACKET)
    require(packet["cuts"] == compact.CUTS and packet["fields"] == list(price.FIELDS), "changed format")
    grid = compact.forecasts(archive)
    for name, item in grid.items():
        rates = price.decode(packet[item["family"]][name.split("/")[1]])
        require(rates.keys() == item["cuts"].keys(), "missing mask prices")
        item["implicit"] = rates
    return grid


def reserved(row, item, key, arm="implicit", header=price.header):
    """Check the committed price directly as well as reconstructing it from the old live cuts."""
    fields = item[arm][key]
    require(fields["header"] == header(fields["largest_axis"]), "unregistered layout")
    prior.fields(row["rank_mask"], dict(largest_axis=fields["largest_axis"],
                                        aligned=[fields["occupied"], fields["capacity"]]))
    prior.fields(row["selection"], dict(cursor_extra=fields["cursor_extra"],
                                        extra_peak=fields["extra_peak"]))


def paired(a, b, c, previous, current):
    """Compare all non-clock fields after individual checks against the original price tapes."""
    work = Counter(n=1)
    vary = False
    for control, first in (("finger", a), ("small", b)):
        change = lookup.compare(first, c)["probe_changes"]
        work[control+"_probes"] = change
        vary |= bool(change)
        for field in ("selection", "occupied", "capacity"):
            name = field+"_saved"
            difference = current[name] - (previous[name] if control == "small" else 0)
            require(difference >= 0, "unexpected cost increase")
            work[control+"_"+name] = difference
            work[control+"_"+field+"_lower"] = int(difference > 0)
    counts = [trial["tables"]["meeting_probes"] for trial in (a, b, c)] if vary else None
    return work, counts


def panel(root, arm, name, item, source, partial=False, *, header=price.header):
    required = f"{arm}/{name}"
    here = root / required
    if partial and not (here / "plan.json").is_file():
        return {}
    spec = guard.plan(required, item["packet"], item["image"], source)
    require(guard.canonical(guard.read(here / "plan.json")) == guard.canonical(spec),
            ("different panel", required))
    size = price.small.cursor_bytes if arm == "small" else header
    jobs = {}
    for slot, job in enumerate(spec["jobs"]):
        path = here / str(slot)
        if partial and not (path / "verdict.json").is_file():
            continue
        try:
            row, request, group = prior.capture(path, item, spec, job)
            key = job[1], job[0], int(request["star"])
            if arm != "small":
                reserved(row, item, key, arm, size)
            jobs[slot] = compact.verify_row(row, request, group, item, arm, size)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{required} {' '.join(job)}: {exc}") from exc
    return jobs


def audit(root, reference, small, *, builds_file=lookup.builds.PINS, manifest=None,
          reference_manifest=None, small_manifest=None, partial=False):
    grid = forecasts(builds_file)
    control = {f"{arm}/{name}" for arm in lookup.ARMS for name in grid}
    reference = prior.source(reference, reference_manifest, False, control, worker=lookup.SOURCE,
                             drivers=lookup.DRIVERS, register=lookup.REGISTER, forecast=lookup.FORECAST)
    small = prior.source(small, small_manifest, False, {f"small/{name}" for name in grid},
                         worker=compact.SOURCE, drivers=compact.DRIVERS, register=compact.REGISTER,
                         forecast=compact.FORECAST)
    root = prior.source(root, manifest, partial, {f"implicit/{name}" for name in grid}, worker=SOURCE,
                        drivers=DRIVERS, register=REGISTER, forecast=FORECAST)
    stats = {}
    changed = {}
    for name, item in grid.items():
        observed = panel(root, "implicit", name, item, SOURCE, partial)
        if not observed:
            continue
        label = f"finger/{name}"
        plan = guard.plan(label, item["packet"], item["image"], lookup.SOURCE)
        standard = lookup.panel(reference, label, plan, item)
        native = panel(small, "small", name, item, compact.SOURCE)
        for slot, (c, packed) in observed.items():
            a, b = standard[slot][0], native[slot][0]
            work, counts = paired(a, b, c, native[slot][1], packed)
            if counts:
                changed[f"{name}/{slot}"] = counts
            family = item["family"]
            width = packed["width"]
            for group in (family, f"{family}/{width}", f"{family}/{c['policy']}"):
                stats.setdefault(group, Counter()).update(work)
    count = sum(stats.get(family, {}).get("n", 0) for family in ("panels", "extras"))
    require(partial or count == 2208, "incomplete implicit replay")
    return dict(attempts=count, complete=not partial, source=SOURCE.source, register=REGISTER,
                controls=[lookup.SOURCE.source, compact.SOURCE.source], forecast=FORECAST,
                groups=stats, probe_changes=changed)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("small", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--reference-manifest")
    p.add_argument("--small-manifest")
    p.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
