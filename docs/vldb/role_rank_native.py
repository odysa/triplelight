"""Verify direct masks, minimum-only registration and ordered overlap separately."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_fold_native as prior, role_guard_native as guard, role_leaders as leaders
from . import role_overlap as overlap, role_threshold as threshold, role_trail as trail
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("eec45222a686a01d05a115c5eaa3a888908fd7d0",
                       "f007f1232785ef98790362dee1df4ed6b63080b40ea3a5cbf3f6e48c559ad602",
                       16_939_600)
DRIVERS = prior.DRIVERS | {"roles.py": "ecd56d79e60f2906ef50b5847c8ab0600c2f54fe8ac8b093598f4040821a44cd"}
ARMS = ("mask", "leaders", "combined-oldest", "combined-newest",
        "leaders-oldest", "leaders-newest")
TRAIL_BYTES = 32
FORECAST = "7b9bdfe0ca5f67a28beaa4a76cca62bc4387b1bb"
REGISTER = "95f4610834f81b49f489eb0250aff9459f6d56e6"
RANKS = "9468164ec23b9405d7f8e52a0a12b27c323a8a41f19b8518bc59146740b53299"
APPENDS = "36f6b39ef5f4fd5e8b36bbccb9fb76508b53742d38de7deda82449bc13052f50"
ALIGNED = "cbb8241bfcdf3ec168b2a0f945b1ca094039238ece5280950273bc68ee295279"


def cases(archive):
    grid = prior.cases(archive)
    require(digest(threshold.PACKET.read_bytes()) == APPENDS and
            digest(overlap.PACKET.read_bytes()) == RANKS, "changed history forecast")
    packed = guard.read(leaders.mask.PACKET)
    folded = guard.read(leaders.fold.PACKET)
    splits = guard.read(leaders.PACKET)
    trial = guard.read(threshold.PACKET)
    ranks = guard.read(overlap.PACKET)
    require(digest(trail.PACKET.read_bytes()) == ALIGNED, "changed joint replay")
    aligned = guard.read(trail.PACKET)
    trail.verify(aligned)
    threshold.verify(trial)
    for name, item in grid.items():
        label, family = name.split("/")[1], item["family"]
        versions = leaders.variants(splits[family][label], packed[family][label],
                                    folded[family][label])
        item["versions"] = {key: (prices, plain, short) for key, prices, plain, short in versions}
        item["overlap"] = overlap.decode(ranks[family][label])
        item["trail"] = trail.decode(aligned[family][label])
        item["pushes"] = {key: x["pushes"] for key, x in threshold.decode(trial[family][label]).items()}
    return grid


def plan(arm, name, item):
    method, _, order = arm.partition("-")
    spec = guard.plan(f"{method}/{name}", item["packet"], item["image"], SOURCE)
    if order:
        spec["flags"]["reuse"] = order
        spec["jobs"] = [pair for pair in guard.JOBS if pair[0] == "Meeting"]
    return spec


def source(root, manifest, partial, schedule, *, worker=SOURCE, drivers=DRIVERS,
           register=REGISTER, forecast=FORECAST):
    if (root / "index.json").is_file():
        require(manifest and not partial, "require complete receipt checksum")
        return guard.role_panels.load(root, manifest, schedule)
    require(not manifest and (root / "source").read_text().strip() == worker.source and
            guard.identity((root / "launch").read_bytes()) == worker.binary() and
            (root / "register").read_text().strip() == register and
            (root / "forecast").read_text().strip() == forecast, "worker or forecast pin")
    for name, pin in drivers.items():
        require(digest((root / name).read_bytes()) == pin, "driver pin")
    labels = {p.parent.relative_to(root).as_posix() for p in root.rglob("plan.json")}
    require(labels <= schedule and (partial or labels == schedule), "different launch schedule")
    return root


def fields(data, expected):
    """Demand JSON type and value equality, including flags and integer zero."""
    observed = {k: data[k] for k in expected}
    require(guard.canonical(observed) == guard.canonical(expected),
            ("different controls", expected, observed))


def history(row, ranks, pushes, order):
    """Charge entire vector payload and all successful and unsuccessful restarts."""
    tables = row["tables"]
    probes = tables["meeting_probes"]
    if order is None:
        require("history" not in row and "reuse" not in row, "unrequested history")
        low = high = 0
        if row["policy"] == "Meeting":
            low, high = (ranks["fresh"] + ranks[k] for k in ("low", "high"))
        require(low <= probes <= high, ("hash probes", low, probes, high))
        return 0
    require(order in ("oldest", "newest") and row["policy"] == "Meeting" and
            row["reuse"] == order, "incorrect chronology")
    resumed = ranks["insertion" if order == "oldest" else "newest"]
    require(probes == ranks["fresh"] + resumed, "fresh and restart probes")
    log = row["history"]
    expected = dict(pushes=pushes, grows=ranks["grows"], copy_bound_words=ranks["copied"],
                    peak_bytes=8*ranks["occupied"], peak_capacity_bytes=8*ranks["steady"],
                    transient_bytes=8*ranks["transient"], peak_header_bytes=TRAIL_BYTES*ranks["headers"],
                    restarts=ranks["scans"], probes=resumed, hits=ranks["successful"])
    fields(log, expected)
    require(log.keys() == expected.keys() | {"table_transient_bytes"} and
            all(type(n) is int and n >= 0 for n in log.values()), "unknown history fields")
    require(log["peak_bytes"] <= tables["peak_bytes"] and
            log["peak_capacity_bytes"] <= tables["peak_capacity_bytes"] and
            max(tables["peak_capacity_bytes"], log["transient_bytes"])
            <= log["table_transient_bytes"], "inconsistent history payloads")
    return ranks["occupied"]


def aligned_peak(row, prices, wide, ordered):
    """Check every high-water mark on the same advancing and retired clocks."""
    expected, (occupied, capacity, transient) = trail.price(prices, row["projection"], wide, ordered)
    fields(row["search"], dict(peak_records=expected))
    fields(row["tables"], dict(peak_bytes=occupied, peak_capacity_bytes=capacity))
    live = prices["live"]
    cursor = 16 if wide else 48
    fields(row["selection"], dict(occupied=prices["occupied"], capacity=prices["capacity"],
                                  cursor_extra=cursor if live else 0,
                                  extra_peak=max(prices["growth"], prices["capacity"] + live*cursor)))
    if ordered:
        fields(row["history"], dict(table_transient_bytes=transient))


def verify_row(row, request, partition, item):
    mode, policy, mask = (request[k] for k in ("projection", "policy", "guard"))
    order = request.get("reuse")
    star = int(request["star"])
    key = mode, policy, star
    packed, plain, short = item["versions"][key]
    if mask == "combined":
        counts, charges, skips = item["fold"][key]["combined"]
        wide = True
        require("rank_mask" not in row, "unexpected masks")
    else:
        require(mask in ("mask", "leaders"), "bad policy")
        counts, charges, skips = packed
        expected, rejection = short if mask == "leaders" else plain
        wide = expected["wide"]
        require(guard.canonical(row["rank_mask"]) == guard.canonical(expected), "alias count")
        charges = dict(charges, rejected=rejection)
    raw, immediate, _, _ = item["prices"][key]
    mass, wanted, tests = guard.expected(mask, (raw, immediate, counts, counts))
    fields(row, dict(schema="fiber-reach-v2", arm=partition+"-fibers", mass=mass,
                     policy=policy, projection=mode, guard=mask, defer=False, retire=True,
                     positions=True))
    require(not row.keys() & {"support", "residual", "failure"} and
            row["size"]["total"] == item["image"]["bytes"], "incorrect image or policy")
    require(guard.canonical(row["fold"]) == guard.canonical(dict(charges, overflow_fallback=False)),
            "fold accounting")
    selection, tables, search = row["selection"], row["tables"], row["search"]
    fields(search, wanted)
    fields(selection, tests)
    require(all(type(n) is int and n >= 0 for n in tables.values())
            and tables["peak_bytes"] <= tables["peak_capacity_bytes"], "discovery charges")
    require(type(selection["comparisons"]) is int and selection["comparisons"] >= 0 and
            (sum(wanted["starts"]) or selection["comparisons"] == 0), "terminal charges")
    ranks = item["overlap"][mode, star]
    maximum = history(row, ranks, item["pushes"][key], order)
    base = counts["peak_records"]
    peak = search["peak_records"]
    require(type(peak) is int and base <= peak <= min(base + maximum, request["records"]),
            ("record peak", base, peak, maximum))
    aligned_peak(row, item["trail"][key], wide, bool(order))
    return Counter(n=1, wide=int(wide and mask != "combined"), events=sum(search["events"]),
                   probes=tables["meeting_probes"], aliases=row.get("rank_mask", {}).get("aliases", 0),
                   pushes=row.get("history", {}).get("pushes", 0), pairs=counts["pairs"],
                   identities=skips["identities"], **charges)


def isolate(first, second, effect):
    """Only the named non-clock fields may change on a paired comparison."""
    removed = {
        "direction": set(),
        "minimum": set(),
        "history": {"history", "reuse"},
        "packing": {"rank_mask", "fold"},
    }[effect]
    a, b = ({k: v for k, v in row.items() if k not in removed} for row in (first, second))
    diff = guard.differences(a, b)
    if effect == "direction":
        require(diff.keys() <= {"reuse", "history.probes", "tables.meeting_probes"},
                ("direction changed other counters", diff))
        delta = b["history"]["probes"] - a["history"]["probes"]
        require(delta == b["tables"]["meeting_probes"] - a["tables"]["meeting_probes"],
                "different fresh probes")
        return Counter(oldest_lower=int(delta > 0), newest_lower=int(delta < 0), tied=int(not delta))
    if effect == "minimum":
        require(diff.keys() <= {"guard", "fold.rejected", "rank_mask.aliases", "tables.meeting_probes"},
                ("shortcut changed other counters", diff))
        return Counter(changed=int("rank_mask.aliases" in diff))
    if effect == "history":
        require(diff.keys() <= {"search.peak_records", "tables.meeting_probes",
                                "tables.peak_bytes", "tables.peak_capacity_bytes"},
                ("trail changed traversal", diff))
        for key in ("peak_bytes", "peak_capacity_bytes"):
            delta = b["tables"][key] - a["tables"][key]
            require(0 <= delta <= second["history"][key], "unaligned table peaks")
        return Counter(records=int("search.peak_records" in diff))
    allowed = {"guard", "selection.cells", "selection.cursor_extra", "selection.extra_peak",
               "search.pairs", "search.reuse", "tables.peak_bytes", "tables.peak_capacity_bytes",
               "history.table_transient_bytes"}
    require(diff.keys() <= allowed, ("packing changed other counters", diff))
    for k in ("peak_bytes", "peak_capacity_bytes"):
        require(b["tables"][k] <= a["tables"][k], "charged a new table")
    require(b["history"]["table_transient_bytes"] <= a["history"]["table_transient_bytes"],
            "new table growth")
    saved = a["search"]["pairs"] - b["search"]["pairs"]
    extra = b["selection"]["extra_peak"] - a["selection"]["extra_peak"]
    smaller = "tables.peak_bytes" in diff
    return Counter(fewer_visits=int(saved > 0), more_visits=int(saved < 0), saved_pairs=saved,
                   smaller=int(smaller), larger_selection=int(extra > 0),
                   smaller_selection=int(extra < 0), tradeoff=int(smaller and extra > 0))


def compare(collected):
    totals = {}
    for effect, left, right in (
            ("minimum", "mask", "leaders"),
            ("direction", "combined-oldest", "combined-newest"),
            ("direction", "leaders-oldest", "leaders-newest"),
            ("history", "leaders", "leaders-oldest"),
            ("packing", "combined-oldest", "leaders-oldest")):
        a, b = collected[left], collected[right]
        common = a.keys() & b.keys()
        prices = Counter(n=len(common))
        for slot in common:
            prices.update(isolate(a[slot], b[slot], effect))
        totals[left + "/" + right] = prices
    return totals


def capture(path, item, spec, job):
    """Read the exact requested job and its successful response before interpreting counters."""
    query = {k: item["query"][k] for k in ("left", "right", "predicate")}
    request = dict(query, **spec["flags"], policy=job[0], projection=job[1])
    require(guard.canonical(request) == guard.canonical(guard.read(path / "request.json")),
            "different request")
    meta = guard.read(path / "resources.json")
    require(meta["status"] == "ok" and meta["exit_code"] == 0 and
            not (path / "stderr").read_bytes() and guard.read(path / "verdict.json") == "ok",
            "unsuccessful worker")
    return guard.read(path / "stdout"), request, spec["arm"].removeprefix("G-")


def read_trial(path, item, spec, job, label):
    row, request, partition = capture(path, item, spec, job)
    try:
        return row, verify_row(row, request, partition, item)
    except (ValueError, KeyError, TypeError) as exc:
        raise ValueError(f"{label} {' '.join(job)}: {exc}") from exc


def audit(root, *, builds_file=prior.builds.PINS, manifest=None, partial=False):
    grid = cases(builds_file)
    schedule = {arm + "/" + path for arm in ARMS for path in grid}
    root = source(root, manifest, partial, schedule)
    groups = {}
    contrasts = {}
    for name, item in grid.items():
        snapshots = {arm: {} for arm in ARMS}
        family = item["family"]
        for arm in ARMS:
            label = f"{arm}/{name}"
            directory = root / label
            if partial and not (directory / "plan.json").is_file():
                continue
            spec = plan(arm, name, item)
            require(guard.canonical(spec) == guard.canonical(guard.read(directory / "plan.json")),
                    (label, "panel contract"))
            for slot, job in enumerate(spec["jobs"]):
                path = directory / str(slot)
                if partial and not (path / "verdict.json").is_file():
                    continue
                row, counts = read_trial(path, item, spec, job, label)
                snapshots[arm][tuple(job)] = row
                groups.setdefault(family, {}).setdefault(arm, Counter()).update(counts)
        for pair, values in compare(snapshots).items():
            contrasts.setdefault(family, {}).setdefault(pair, Counter()).update(values)
    n = sum(c["n"] for family in groups.values() for c in family.values())
    require(partial or n == 6624, "incomplete experiment")
    return dict(attempts=n, groups=groups, contrasts=contrasts, complete=not partial,
                source=SOURCE.source, forecast=FORECAST, register=REGISTER)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--builds-file", type=Path, default=prior.builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
