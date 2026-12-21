"""Audit guarded reader campaigns against the preregistered count and event forecast."""

from argparse import ArgumentParser
from collections import Counter
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path

from . import role_guard_prices as forecast, role_panels
from .role_costs import require
from .role_prices import digest
from .role_support import BASELINE


SEALED = "77aec3c33a7c16a4355c7d058d3fec0a7c22f053b9d2aa0a0a2e8b42e7863c37"
RETIREMENT = "76014fec0550d1b8b0eba6e46e696b5492afc50cefe49ce08af36633f4fd232f"
SUPPLEMENTS = "c27de0340fa7b0fabffa1bbd61d16ee44143763ea1845d59c5c81bb2d03cbb4f"
COLLISIONS = "dbaffca40d60c8b167d15b443d912465e3966d699a3e9fb65eb926c82c451a13"
JOBS = list(map(list, product(forecast.POLICIES, forecast.ORDER)))
SETTINGS = dict(TL_SUCCINCT_CUTS="span", TL_FIBER_GAP="bounded", TL_FIBER_WALK="both")


@dataclass(frozen=True)
class Release:
    source: str
    sha256: str
    size: int

    def binary(self):
        return dict(bytes=self.size, sha256=self.sha256)


FIRST = Release("c5a8938c84d216a16c3e8785f2c30893ba7293f2",
                "46db1b04cb8e19a42aa068440c13708154ef9842b2ca62f1431a684cafbf6509", 16_846_224)
ORDERED = Release("d32164f2a438c62cf9e4a745bd5277ed190d9dbe",
                  "7ce85ac42b1a5abf4dc7449dd86a2544ae344fc8bec5702d743bd79f302ded9e", 16_846_720)


def read(path):
    return json.loads(path.read_bytes())


def canonical(obj, pretty=False):
    opts = {"indent": 2} if pretty else {"separators": (",", ":")}
    return (json.dumps(obj, sort_keys=True, **opts) + "\n").encode()


def identity(raw):
    return dict(bytes=len(raw), sha256=digest(raw))


def active_identities(query):
    """A positive path touching an ID proves it belongs to the active graph."""
    left, right = query["left"], query["right"]
    overlap = {x for x, w in left if w} & {x for x, w in right if w}
    distances = query["distance"]
    sources = {x for (x, _), row in zip(left, distances, strict=True) if any(row)}
    targets = {x for (x, _), col in zip(right, zip(*distances, strict=True), strict=True)
               if any(col)}
    require(overlap <= sources | targets, "missing evidence for a star identity")


def grid():
    require(digest(forecast.PACKET.read_bytes()) == SEALED, "changed forecast")
    receipt = read(forecast.PACKET)
    forecast.verify(receipt)
    require(digest(BASELINE.read_bytes()) == RETIREMENT, "changed retirement pins")
    previous = read(BASELINE)["campaigns"]
    aliases = read(forecast.role_seed_alias.PIN)["cases"]
    result = {}
    for family, label, request, _ in forecast.requests(receipt):
        active_identities(request)
        name = label.split("-", 1)[1]
        if family == "panels":
            old = previous["retire/" + label]["pins"]
            packet, image = old["packet"], old["image"]
        else:
            packet = identity(canonical(request, pretty=name not in aliases))
            image = None
        prices = dict(forecast.variants(receipt[family][label]))
        item = dict(family=family, packet=packet, image=image, query=request, prices=prices)
        for path in ("plus", "star"):
            result["selected/" + path + "/" + label] = item
        if name == "collision":
            result["fallback/star/" + label] = item
    require(len(result) == 94 and len(JOBS) == 24, "wrong experiment dimensions")
    return result


def plan(name, packet, image, release):
    method, path, label = name.split("/")
    star = path == "star"
    flags = dict(guard=method, star=star, mask_words=2**19, owner_keys=2**20,
                 records=2**22, positions=True, retire=True)
    pins = dict(binary=release.binary(), image=image, packet=packet)
    spec = dict(schema="fiber-campaign-v1", jobs=JOBS, flags=flags, pins=pins,
                settings=SETTINGS, arm="G-" + label.split("-", 1)[0],
                timeout=420, os="Darwin", arch="arm64")
    if star:
        spec["active_identities"] = True
    return spec


def expected(method, variants):
    _, _, selected, fallback = variants
    use_raw = method == "fallback" and selected["collisions"] > 0
    price = fallback if use_raw else selected
    axes = [price["forward"], price["reverse"]]
    search = {k: price[k] for k in ("ends", "meetings", "reuse", "pairs")}
    search.update(diagonal=str(price["diagonal"]), events=axes, rounds=max(axes),
                  starts=[price["f_starts"], price["r_starts"]])
    tests = {k: price[k] for k in ("left", "right", "cells")}
    tests.update(collisions=selected["collisions"], fallback=use_raw)
    return str(price["mass"]), search, tests


def checked(selection, table, starts, fallback):
    """Only structural checks on the physical fields, which were not forecast."""
    counters = ("occupied", "capacity", "extra_peak", "cursor_extra", "comparisons")
    require(all(type(selection[k]) is int and selection[k] >= 0 for k in counters),
            "invalid selection counters")
    require(all(type(v) is int and v >= 0 for v in table.values())
            and table["peak_bytes"] <= table["peak_capacity_bytes"], "invalid tables")
    active = bool(sum(starts)) and not fallback
    cursor = 16 if active else 0
    require(selection["cursor_extra"] == cursor and
            selection["occupied"] <= selection["capacity"] <= selection["extra_peak"] - cursor,
            "selection accounting")
    require(active or selection["comparisons"] == 0, "comparison without a guard cursor")


def verify_row(row, request, arm, variants, verdict, size, release):
    require(row["schema"] == "fiber-reach-v2" and row["arm"] == arm + "-fibers"
            and row["defer"] is False and row["positions"] is True and row["retire"] is True
            and all(k not in row for k in ("residual", "support", "reuse"))
            and all(row[k] == request[k] for k in ("policy", "projection", "guard"))
            and row["size"]["total"] == size, "reader, image or policy")
    mass, wanted, tests = expected(request["guard"], variants)
    search = row["search"]
    peak = search["peak_records"]
    require(type(peak) is int and 0 <= peak <= request["records"], "record limit")
    if "failure" in row:
        require(verdict == row["failure"] == "query-Budget" and "mass" not in row,
                "invalid refusal")
        require(all(type(x) is int and 0 <= x <= y for x, y in
                    zip(search["events"], wanted["events"], strict=True)), "invalid prefix")
        return Counter(refused=1)
    require(verdict == "ok" and row["mass"] == mass, "weighted answer")
    selection = row["selection"]
    # A second selected target can change the subsequence seen by a shared
    # reverse cursor in the first release. Keep the forecast unchanged.
    _, immediate, selected, _ = variants
    promoted = selected["right"] > immediate["right"]
    affected = (request["guard"] == "selected" and request["policy"] == "Reverse"
                and promoted and release == FIRST)
    different_reuse = affected and arm == "role"
    if different_reuse:
        require(wanted["reuse"] == 12 and type(search["reuse"]) is int and search["reuse"] == 13,
                "different first-release discrepancy")
    for group, expected_fields in ((search, wanted), (selection, tests)):
        if different_reuse and group is search:
            expected_fields = {k: v for k, v in expected_fields.items() if k != "reuse"}
        actual = {k: group[k] for k in expected_fields}
        require(canonical(actual) == canonical(expected_fields),
                ("mismatched evidence", actual, expected_fields))
    checked(selection, row["tables"], wanted["starts"], tests["fallback"])
    raw = variants[0]
    events = sum(search["events"])
    return Counter(answers=1, full_matches=int(not different_reuse),
                   reuse_disagreements=int(different_reuse),
                   cells=tests["cells"], pairs=wanted["pairs"],
                   fallback=int(tests["fallback"]), collision=int(tests["collisions"] > 0),
                   events=events, raw=forecast.events(raw), immediate=forecast.events(immediate),
                   cheaper_raw=int(events < forecast.events(raw)),
                   cheaper_immediate=int(events < forecast.events(immediate)),
                   costlier_immediate=int(events > forecast.events(immediate)),
                   comparisons=selection["comparisons"])


def panel(source, name, item, image, stats, partial, release):
    method, path, label = name.split("/")
    arm = label.split("-", 1)[0]
    spec = plan(name, item["packet"], image, release)
    require(canonical(read(source / "plan.json")) == canonical(spec), (name, "unexpected plan"))
    base = {k: item["query"][k] for k in ("left", "right", "predicate")}
    for index, (policy, mode) in enumerate(JOBS):
        trial = source / str(index)
        if partial and not (trial / "verdict.json").is_file():
            continue
        try:
            request = dict(base, **spec["flags"], policy=policy, projection=mode)
            require(canonical(read(trial / "request.json")) == canonical(request), "request")
            meta = read(trial / "resources.json")
            require(meta["status"] == "ok" and meta["exit_code"] == 0, "worker failed")
            choices = item["prices"][mode, policy, int(path == "star")]
            counts = verify_row(read(trial / "stdout"), request, arm, choices,
                                read(trial / "verdict.json"), image["bytes"], release)
            key = "/".join((method, item["family"], path, policy))
            stats.setdefault(key, Counter()).update(counts)
        except (ValueError, KeyError, TypeError) as err:
            raise ValueError(f"{name}/{index} {policy} {mode}: {err}") from err


def open_panels(root, experiments, release, manifest, partial):
    if (root / "index.json").is_file():
        require(manifest and not partial, "supply a checksum for the complete archive")
        root = role_panels.load(root, manifest, experiments)
    else:
        require(not manifest and (root / "source").read_text().strip() == release.source
                and identity((root / "launch").read_bytes()) == release.binary(),
                "different release")
        names = {p.parent.relative_to(root).as_posix() for p in root.rglob("plan.json")}
        require(names <= experiments.keys() and (partial or names == experiments.keys()),
                "different campaign schedule")
    if manifest or release == ORDERED:
        images = {name.split("/")[-1]: read(root / name / "plan.json")["pins"]["image"]
                  for name, job in experiments.items() if job["image"] is None}
    else:
        images = {}
        for image in (root / "builds").glob("*/image"):
            pin = identity(image.read_bytes())
            require(pin == read(image.parent / "image.json"), "different supplemental build")
            images[image.parent.name] = pin
    expected_images = SUPPLEMENTS if release == FIRST else COLLISIONS
    require(digest(canonical(images)) == expected_images, "supplemental image pins")
    return root, images


def audit(root, release=FIRST, *, manifest=None, partial=False):
    require(not partial or release == FIRST, "check both ordered panels in full")
    experiments = grid()
    if release == ORDERED:
        experiments = {k: v for k, v in experiments.items()
                       if k.startswith("selected/star/") and k.endswith("-collision")}
        require(len(experiments) == 2, "wrong correction scope")
    root, images = open_panels(root, experiments, release, manifest, partial)
    stats = {}
    for name, item in experiments.items():
        if partial and not (root / name / "plan.json").is_file():
            continue
        image = item["image"] or images[name.split("/")[-1]]
        panel(root / name, name, item, image, stats, partial, release)
    checked = sum(stats.values(), Counter())
    attempts = checked["answers"] + checked["refused"]
    require(partial or attempts == len(experiments)*len(JOBS), "different attempt count")
    return root, dict(source=release.source, attempts=attempts, totals=checked, groups=stats)


def differences(old, new):
    """Compare every JSON leaf except the three measured durations."""
    out = {}

    def visit(a, b, prefix):
        require(a.keys() == b.keys(), "different field sets")
        for key in a:
            path = prefix + key
            if path in ("ns", "open_ns", "prepare.ns"):
                continue
            if type(a[key]) is dict:
                visit(a[key], b[key], path + ".")
            elif canonical(a[key]) != canonical(b[key]):
                out[path] = [a[key], b[key]]

    visit(old, new, "")
    return out


def compare(first, ordered):
    """Both independent replays must pass before physical fields are paired."""
    changed = []
    for arm in ("role", "joint"):
        name = f"selected/star/{arm}-collision"
        base, correction = first / name, ordered / name
        for index, (policy, mode) in enumerate(JOBS):
            a, b = base / str(index), correction / str(index)
            require((a / "request.json").read_bytes() == (b / "request.json").read_bytes(),
                    "different request bytes")
            diff = differences(read(a / "stdout"), read(b / "stdout"))
            if diff:
                changed.append(dict(arm=arm, policy=policy, mode=mode, slot=index, fields=diff))
    return dict(paired=2*len(JOBS), unchanged=2*len(JOBS)-len(changed), changes=changed)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--manifest", help="published SHA-256 for the archive index.json")
    parser.add_argument("--partial", action="store_true", help="inspect an unfinished live run")
    parser.add_argument("--ordered", action="store_true", help="verify the 48-job correction only")
    parser.add_argument("--compare", type=Path, help="also replay and compare the 48-job correction")
    parser.add_argument("--compare-manifest", help="published checksum of the second index")
    opts = parser.parse_args()
    require(opts.compare or not opts.compare_manifest, "missing correction root")
    require(not (opts.compare and (opts.ordered or opts.partial)), "compare complete releases")
    original, report = audit(opts.root, ORDERED if opts.ordered else FIRST,
                             manifest=opts.manifest, partial=opts.partial)
    if opts.compare:
        changed, report["correction"] = audit(opts.compare, ORDERED, manifest=opts.compare_manifest)
        report["comparison"] = compare(original, changed)
    print(json.dumps(report, sort_keys=True, indent=2))
