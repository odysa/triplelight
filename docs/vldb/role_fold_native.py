"""Audit the selected-product factorial against the preregistered literal suffix replay."""

from argparse import ArgumentParser
from collections import Counter
import gzip
import json
from pathlib import Path

from . import role_fold as forecast, role_guard_builds as builds, role_guard_native as guard
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("19ea09492d0bc2d21b74e728a04e0c09177d0d57",
                       "0cab90bee1bfbeca2bfe914ec526bbcabff0cb6f7640c97e6e49aa78cd9b2899",
                       16_812_144)
DRIVERS = {"roles.py": "99b2bda740c600d0d86bfce90e202b08c228e9b4c5af533aa499b63bb9bb51f9",
           "resources.py": "6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6"}
REVISION = "b9d2f05bf247f6e7f0f9724b6732d2b3828281b6"
SHA256 = "652a49fa6acb0cbf4166196ac1ab72ba617734b8bdc60ac6efcb739324c19f09"


def cases(archive):
    raw = archive.read_bytes()
    require(digest(raw) == builds.COMPRESSED, "different build archive")
    images = {k: v["image"] for k, v in json.loads(gzip.decompress(raw))["builds"].items()}
    require(digest(guard.canonical(images)) == guard.SUPPLEMENTS, "different small images")
    require(digest(forecast.PACKET.read_bytes()) == SHA256, "different price ledger")
    packet = guard.read(forecast.PACKET)
    forecast.verify(packet)
    out = {}
    for name, item in guard.grid().items():
        if not name.startswith("selected/"):
            continue
        _, path, label = name.split("/")
        prices = dict(forecast.variants(packet[item["family"]][label]))
        out[path + "/" + label] = dict(item, image=item["image"] or images[label], fold=prices)
    require(len(out) == 92, "wrong workload")
    return out


def source(root, checksum, partial, schedule):
    if (root / "index.json").is_file():
        require(checksum and not partial, "supply the complete archive checksum")
        return guard.role_panels.load(root, checksum, schedule)
    require(not checksum and (root / "source").read_text().strip() == SOURCE.source and
            guard.identity((root / "launch").read_bytes()) == SOURCE.binary() and
            (root / "forecast").read_text().strip() == REVISION, "different binary or forecast")
    for name, pin in DRIVERS.items():
        require(digest((root / name).read_bytes()) == pin, "different launch script")
    names = {p.parent.relative_to(root).as_posix() for p in root.rglob("plan.json")}
    require(names <= schedule and (partial or names == schedule), "different live schedule")
    return root


def verify_row(row, request, partition, variants, prices, verdict, size):
    counts, charges, skipped = prices
    kind = request["guard"]
    raw, immediate, _, _ = variants
    expected = raw, immediate, counts, counts
    guard.verify_row(row, request, partition, expected, verdict, size, SOURCE)
    require(verdict == "ok" and "failure" not in row and
            type(row["search"]["peak_records"]) is int and
            row["search"]["peak_records"] == counts["peak_records"], "logical high-water mark")
    if kind == "selected":
        require("fold" not in row, "unexpected suffix charges")
    else:
        require(guard.canonical(row["fold"]) ==
                guard.canonical(dict(charges, overflow_fallback=False)),
                ("different fold", row.get("fold"), charges))
    probes = row["tables"]["meeting_probes"]
    ceiling = counts["pairs"]*(counts["peak_records"]//2) + forecast.guard.events(counts)
    require(counts["meetings"] <= probes <= ceiling and
            (row["policy"] == "Meeting" or not probes), "impossible meeting probes")
    return Counter(n=1, events=forecast.guard.events(counts), pairs=counts["pairs"],
                   cells=counts["cells"], reuse=counts["reuse"],
                   identities=skipped["identities"], folded=int(charges["rows"] > 0),
                   **charges)


def compare(a, b):
    """Audit non-timing fields against the allowed effects of each switch."""
    # No physical duration is synchronized. Include every other reported leaf.
    fields = {k: v for k, v in a.items() if k != "fold"}
    test = {k: v for k, v in b.items() if k != "fold"}
    diff = guard.differences(fields, test)
    delta = 0
    if "tables.meeting_probes" in diff:
        before, after = diff.pop("tables.meeting_probes")
        # Only successful scans of an already shared literal can vary.
        # A smaller-side scan touches at most half the combined live keys.
        half = min(row["search"]["peak_records"] for row in (a, b))//2
        delta = after-before
        require(a["policy"] == "Meeting" and 0 < abs(delta)
                <= a["search"]["meetings"]*(half-1), "impossible overlap probe change")
    allow = {"guard"}
    narrow = b["guard"] in ("narrow", "combined")
    fold = b["guard"] in ("fold", "combined")
    if narrow:
        allow |= {"search.peak_records", "tables.peak_bytes", "tables.peak_capacity_bytes"}
    if fold:
        allow |= {"search.pairs", "search.reuse", "selection.cells"}
    require(diff.keys() <= allow, ("unexpected physical change", diff))
    require(all(y < x for k, (x, y) in diff.items() if k != "guard"),
            ("unexpected regression", diff))
    return Counter(fewer_probes=int(delta < 0), more_probes=int(delta > 0),
                   lower=int("search.peak_records" in diff),
                   occupied=int("tables.peak_bytes" in diff),
                   usable=int("tables.peak_capacity_bytes" in diff),
                   comparisons=a["selection"]["comparisons"])


def read_case(trial, spec, item, policy, mode, semantics):
    query = {k: item["query"][k] for k in ("left", "right", "predicate")}
    request = dict(query, **spec["flags"], policy=policy, projection=mode)
    require(guard.canonical(guard.read(trial / "request.json")) == guard.canonical(request),
            "changed request")
    meta = guard.read(trial / "resources.json")
    require(meta["status"] == "ok" and meta["exit_code"] == 0 and
            not (trial / "stderr").read_bytes(), "worker failed")
    row = guard.read(trial / "stdout")
    key = mode, policy, int(semantics == "star")
    counters = verify_row(row, request, spec["arm"].split("-", 1)[1], item["prices"][key],
                          item["fold"][key][request["guard"]], guard.read(trial / "verdict.json"),
                          item["image"]["bytes"])
    return row, counters


def audit(root, *, builds_file=builds.PINS, manifest=None, partial=False):
    grid = cases(builds_file)
    schedule = {kind + "/" + name for name in grid for kind in forecast.ARMS}
    root = source(root, manifest, partial, schedule)
    stats = {}
    probe_changes = {}
    for name, item in grid.items():
        controls = {}
        semantics = name.split("/", 1)[0]
        for kind in forecast.ARMS:
            label = kind + "/" + name
            panel = root / label
            if partial and not (panel / "plan.json").is_file():
                continue
            spec = guard.plan(label, item["packet"], item["image"], SOURCE)
            require(guard.canonical(guard.read(panel / "plan.json")) == guard.canonical(spec),
                    (label, "different campaign"))
            for slot, (policy, mode) in enumerate(guard.JOBS):
                trial = panel / str(slot)
                if partial and not (trial / "verdict.json").is_file():
                    continue
                try:
                    row, counts = read_case(trial, spec, item, policy, mode, semantics)
                    if kind == "selected":
                        controls[slot] = row
                    counts.update(compare(controls[slot], row))
                    if counts["more_probes"] or counts["fewer_probes"]:
                        probe_changes[f"{label}/{slot}"] = [
                            t["tables"]["meeting_probes"] for t in (controls[slot], row)]
                    groups = stats.setdefault(item["family"], {})
                    groups.setdefault(kind, Counter()).update(counts)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    raise ValueError(f"{label}/{slot} {policy} {mode}: {error}") from error
    attempts = sum(r["n"] for groups in stats.values() for r in groups.values())
    require(partial or attempts == 8_832, "incomplete campaign")
    return dict(source=SOURCE.source, forecast=REVISION, attempts=attempts,
                complete=not partial, groups=stats, probe_changes=probe_changes)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--builds-file", type=Path, default=builds.PINS)
    parser.add_argument("--manifest")
    parser.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))
