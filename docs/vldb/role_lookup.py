"""Check the two ordered rank searches against their setup tape and the original Leaders worker."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_lineup as lineup, role_rank_native as prior, role_threshold as threshold
from . import role_guard_native as guard, role_guard_builds as builds
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("3ad7a3c4e2afe9f5f319abc4fc7a40206a80608a",
                       "2ef833bda7a99963194a7ac892e449f5eaa3e3e2948e479adb107d552b25fcf8",
                       16_957_648)
DRIVERS = prior.DRIVERS | {"roles.py": "f9dc4574f87c77581fb6e92d7ea0b6db2c8f5a9fcf6fe421a8d8070f8e0a33fc"}
FORECAST = "76c2d88b249706d156a9225622665401fae421bb"
REGISTER = "6b3e79afa5ff2a4aff5b211f5fc545e9fcc75f1a"
LINEUP = "99e96444b4c02a51a7147cf0a1e69da7c642eabad99d10892ea937e0c1d1e3b8"
ARMS = ("dynamic", "finger")


def forecasts(archive):
    grid = prior.cases(archive)
    require(digest(lineup.PACKET.read_bytes()) == LINEUP, "different owner orders")
    orders = guard.read(lineup.PACKET)
    lineup.verify(orders)
    prices = guard.read(threshold.PACKET)
    for name, item in grid.items():
        label = name.split("/")[1]
        family = item["family"]
        item["axes"] = lineup.decode(orders[family][label])
        item["traffic"] = threshold.decode(prices[family][label])
    return grid


def prediction(item, key, arm):
    """Compute the new rejection rule without using the worker's counters."""
    mode = key[0]
    row = item["traffic"][key]
    wide, setup = lineup.setup(item["axes"], mode)
    _, _, (bits, rejected) = item["versions"][key]
    require(wide == bits["wide"] == bool(row["wide"]), "different wide fallback")
    work = lineup.prediction(row, arm, setup)
    kind = "Raw" if mode == "Raw" else "Group"
    slots = sum(item["axes"][kind, d][0] for d in (0, 1))
    work.update(slot_bytes=0 if wide else 16, owner_slots=0 if wide else slots,
                setup_moves=work.pop("moves"))
    if wide:
        require(not any(work.values()), "ordered traffic on wide fallback")
        return work, rejected, rejected
    require(row["leaders"] == row["accepted"] + rejected, "wrong minimum population")
    return work, row["leaders"] - row["issued"], rejected


def normalize(row, expected):
    """Validate every new field before translating a receipt to the earlier accounting."""
    work, changed, original = expected
    prior.fields(row["fold"], dict(rejected=changed))
    require(guard.canonical(row["lookup"]) == guard.canonical(work),
            ("different lookup", work, row["lookup"]))
    old = dict(row, guard="leaders", fold=dict(row["fold"], rejected=original))
    del old["lookup"]
    return old


def verify_row(row, request, partition, item):
    key = request["projection"], request["policy"], int(request["star"])
    arm = request["guard"]
    require(row["guard"] == arm, "unrequested lookup")
    expected = prediction(item, key, arm)
    old = normalize(row, expected)
    prior.verify_row(old, dict(request, guard="leaders"), partition, item)
    work, changed, original = expected
    work["slot_payload"] = work.pop("slot_bytes") * work["owner_slots"]
    return old, Counter(n=1, wide=int(row["rank_mask"]["wide"]), **work,
                        rejected=changed, repeat=changed-original)


def compare(before, after):
    """Ignore durations. Hash-set iteration can vary only for the unordered meeting probe."""
    diff = guard.differences(before, after)
    require(diff.keys() <= {"tables.meeting_probes"} and
            (not diff or after["policy"] == "Meeting"), ("different traversal", diff))
    return Counter(n=1, probe_changes=int(bool(diff)))


def panel(root, path, spec, item, partial=False):
    directory = root / path
    if partial and not (directory / "plan.json").is_file():
        return {}
    require(guard.canonical(guard.read(directory / "plan.json")) == guard.canonical(spec),
            (path, "different panel"))
    jobs = {}
    for slot, job in enumerate(spec["jobs"]):
        trial = directory / str(slot)
        if partial and not (trial / "verdict.json").is_file():
            continue
        if spec["flags"]["guard"] == "leaders":
            jobs[slot] = prior.read_trial(trial, item, spec, job, path)
            continue
        try:
            jobs[slot] = verify_row(*prior.capture(trial, item, spec, job), item)
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"{path} {' '.join(job)}: {exc}") from exc
    return jobs


def cost(work):
    return work["comparisons"] + work["probes"] + work["setup_comparisons"]


def compare_prices(left, right):
    require(left["wide"] == right["wide"], "fallback changed")
    if right["wide"]:
        return Counter(wide=1)
    delta = cost(right) - cost(left)
    return Counter(less=int(delta < 0), equal=int(not delta), more=int(delta > 0))


def breakdown(groups, name, family, policy):
    labels = [family, family + "/" + policy]
    if family == "panels" and not name.endswith("-skew"):
        labels.extend(("without_skew", "without_skew/" + policy))
    return [groups.setdefault(k, {}) for k in labels]


def audit(root, reference, *, builds_file=builds.PINS,
          manifest=None, reference_manifest=None, partial=False):
    grid = forecasts(builds_file)
    schedules = {f"{arm}/{name}" for arm in ARMS for name in grid}
    controls = {f"{arm}/{name}" for arm in prior.ARMS for name in grid}
    root = prior.source(root, manifest, partial, schedules, worker=SOURCE, drivers=DRIVERS,
                        register=REGISTER, forecast=FORECAST)
    reference = prior.source(reference, reference_manifest, False, controls)
    groups = {}
    contrasts = {}
    dispersion = {}
    for name, item in grid.items():
        family = item["family"]
        leaders = panel(reference, f"leaders/{name}", prior.plan("leaders", name, item), item)
        seen = {}
        for arm in ARMS:
            label = f"{arm}/{name}"
            spec = guard.plan(label, item["packet"], item["image"], SOURCE)
            jobs = panel(root, label, spec, item, partial)
            for slot, (row, work) in jobs.items():
                policy = row["policy"]
                for totals in breakdown(groups, name, family, policy):
                    totals.setdefault(arm, Counter()).update(work)
                changes = {"leaders/" + arm: compare(leaders[slot][0], row)}
                if slot in seen:
                    previous, baseline = seen[slot]
                    pair = changes["dynamic/finger"] = compare(previous, row)
                    pair.update(compare_prices(baseline, work))
                for pairs in breakdown(contrasts, name, family, policy):
                    for key, values in changes.items():
                        pairs.setdefault(key, Counter()).update(values)
                if changes["leaders/" + arm]["probe_changes"]:
                    dispersion[f"{label}/{slot}"] = [r["tables"]["meeting_probes"]
                                                     for r in (leaders[slot][0], row)]
                seen[slot] = row, work
    n = sum(c["n"] for name in ("panels", "extras") for c in groups.get(name, {}).values())
    require(partial or n == 4416, "incomplete experiment")
    return dict(attempts=n, groups=groups, contrasts=contrasts, complete=not partial,
                source=SOURCE.source, control=prior.SOURCE.source,
                forecast=FORECAST, register=REGISTER, probe_changes=dispersion)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--reference-manifest")
    p.add_argument("--builds-file", type=Path, default=builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), sort_keys=True, indent=2))
