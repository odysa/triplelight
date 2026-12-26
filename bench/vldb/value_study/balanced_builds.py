"""Recompute the fixed synthetic BI build study from redacted receipts, offline."""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction
import gzip
from hashlib import sha256
import io
from itertools import combinations, permutations
import json
from pathlib import Path
import re
from statistics import median

HERE = Path(__file__).resolve().parent
OUT = HERE.parents[1] / "results" / "value-builds-local-01"
SCHEMA = "synthetic-bi-balanced-builds-v1"
RECORD = "6df67b9b9cf4586b3c4b386ce64f44e5fcbf656ac74526f852bde911bb6ac48f"
METADATA = "e22d25fe5e252970c19811d36ee4f57264206cfbe96144f34d0a8bc08f3ed740"
PLAN = "d259a2eaaea168fcb5197105284e5ca5390eb47966d30dfebb9695af31c0719d"
LEDGER = "477fcaab7d823c8b7a9f5dad0181cc70a2fd29ec9cb9a5be4ccb311c8e59730b"
SOURCE = "f3459878d3f887ceb86927ad48e75ab3cdffd3525f9196cc1c9ff91872a822f9"
N = 9_207_080
GRAPH = dict(source=SOURCE, source_bytes=1_256_488_391, lines=N, distinct=N, model="memory", scale=1)
DICTIONARY = ("main", "plain", "stratified", "lag")
WRITERS = DICTIONARY + ("source", "stratified-source", "lag-source", "lag-shared")
ALIASES = {"lag-scalar": "lag-source", "lag-spans": "lag-source", "stratified-spans": "stratified-source"}
PRIOR = DICTIONARY + WRITERS[5:] + tuple(ALIASES)
PAIRS = (
    ("main", "plain"), ("plain", "stratified"), ("plain", "lag"), ("stratified", "lag"),
    ("plain", "source"), ("stratified", "stratified-source"), ("lag", "lag-source"),
    ("stratified-source", "lag-source"), ("lag-source", "lag-shared"),
    ("main", "lag-source"), ("main", "lag-shared"),
)
COMPONENTS = ("MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo", "values")
BUILD_NOTICE = b"disk build strategy: external sort (budget is advisory, not an RSS limit)\n"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return sha256(raw).hexdigest()


def read(path, expected=None):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 1 << 20,
            "missing, linked or oversized metadata")
    raw = path.read_bytes()
    require(expected is None or sha(raw) == expected, "wrong digest for " + path.name)
    return raw


def encode(obj):
    return (json.dumps(obj, allow_nan=False, separators=(",", ":"), sort_keys=True) + "\n").encode()


def decode(raw):
    def unique(items):
        data = dict(items)
        require(len(data) == len(items), "duplicate JSON field")
        return data

    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)  # Reject non-finite numbers.
    return obj


def unpack(raw, expected):
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        data = stream.read((1 << 20) + 1)
    require(len(data) <= 1 << 20 and sha(data) == expected, "decoded receipt digest")
    return decode(data)


def settings(name):
    writer = ALIASES.get(name, name)
    require(writer in WRITERS, "unknown writer")
    codec = writer.split("-")[0] if writer.startswith(("lag", "stratified")) else ""
    inline = "source" if writer not in DICTIONARY else False
    return [[inline, codec], {"TL_SHARED_POS": "share"} if writer == "lag-shared" else {}]


def schedule(labels, shifts):
    require(sorted(labels) == sorted(WRITERS) and sorted(shifts) == list(range(8))
            and all(type(i) is int for i in shifts), "assignment")
    rows = [[labels[(p + i) % 8] for p in (0, 1, 7, 2, 6, 3, 5, 4)] for i in shifts]
    require(all(set(col) == set(WRITERS) for col in zip(*rows)), "position balance")
    neighbors = Counter(pair for row in rows for pair in zip(row, row[1:]))
    require(neighbors == Counter(permutations(WRITERS, 2)), "predecessor balance")
    return [["main"], *rows]


def mirrors(chart):
    pairs = [(i, j) for i, j in combinations(range(1, 9), 2) if chart[i] == chart[j][::-1]]
    require(sorted(k for pair in pairs for k in pair) == list(range(1, 9)), "mirror coverage")
    return pairs


def design(meta):
    draws = meta["design"]
    chart = schedule(draws["labels"], draws["blocks"])
    require(chart == draws["schedule"] and draws["settings"] == {a: settings(a) for a in WRITERS},
            "schedule or treatment changed")
    require(meta["fixture"] == GRAPH and meta["pins"]["plan"] == PLAN and meta["pins"]["ledger"] == LEDGER,
            "input or registration")
    require(sha(encode(meta)) == METADATA, "metadata pins")
    return chart


def successful(child):
    require(child["status"] == "ok" and type(child["rc"]) is int and child["rc"] == 0,
            "changed process outcome")
    require(all(type(child[k]) is int and child[k] > 0 for k in ("ns", "peak_rss"))
            and type(child["cpu_s"]) in (int, float) and child["cpu_s"] > 0, "process cost")


def image(row):
    b = row["build"]
    common = {"status", "rc", "ns", "peak_rss", "cpu_s"}
    details = {"samples", "scratch_bytes", "visible_bytes", "files", "bytes", "manifest",
               "index", "pos_magic", "snapshot"}
    require(set(row["verify"]) == common and set(b) == common | details, "unexpected process field")
    successful(b)
    successful(row["verify"])
    (ids, codec), env = settings(row["arm"])
    index = "RDFIDX" + {"": "05", "stratified": "17", "lag": "18"}[codec]
    require(b["snapshot"] == ("RDFSNAP8" if ids else "RDFSNAP6") and b["index"] == index
            and b["pos_magic"] == ("RDFPOS18" if env else index), "writer format")
    files = b["files"]
    require(set(files) == set(COMPONENTS if ids else COMPONENTS[:-1])
            and all(type(n) is int and n > 0 for n in files.values())
            and sum(files.values()) == b["bytes"] and re.fullmatch("[0-9a-f]{64}", b["manifest"]),
            "component inventory")
    require(all(type(b[k]) is int for k in ("samples", "scratch_bytes", "visible_bytes"))
            and b["samples"] > 0 and 0 < b["scratch_bytes"] <= b["visible_bytes"], "file samples")
    return b["manifest"], files


def sidecars(row):
    """Rebuild four log digests. The result hash commits to omitted boot and absolute clocks."""
    files = row["build"]["files"]
    inventory = "".join(f"{name} {size} bytes\n" for name, size in sorted(files.items()))
    return {"result.json": row["raw_sha256"], "build.err": sha(BUILD_NOTICE), "build.out": sha(b""),
            "verify.err": sha(b""), "verify.out": sha(b"snapshot verified\n" + inventory.encode())}


def checked(data):
    require(set(data) == {"schema", "slots", "metadata", "earlier"} and data["schema"] == SCHEMA, "schema")
    chart = design(data["metadata"])
    planned = [(i, j, arm) for i, group in enumerate(chart) for j, arm in enumerate(group)]
    slots = data["slots"]
    require(len(slots) == len(planned) == 65, "all 65 assignments required")
    groups = {a: [] for a in WRITERS}
    ledger = {}
    previous = 0
    identities = {}
    for row, assignment in zip(slots, planned, strict=True):
        block, slot, arm = assignment
        require(set(row) == {"block", "slot", "arm", "start_ns", "end_ns", "build", "verify", "raw_sha256"}
                and type(row["block"]) is type(row["slot"]) is int
                and (row["block"], row["slot"], row["arm"]) == assignment, "record order")
        current = image(row)
        require(identities.setdefault(arm, current) == current, "writer drift")
        start, end = row["start_ns"], row["end_ns"]
        require(type(start) is int and type(end) is int and previous <= start < end
                and (block or start == 0) and row["build"]["ns"] + row["verify"]["ns"] <= end - start,
                "overlap or inconsistent clock")
        previous = end
        ledger.update({f"{block}-{slot}/{name}": value for name, value in sidecars(row).items()})
        if block:
            groups[arm].append(row)
    require(len(ledger) == 325 and sha(encode(ledger)) == LEDGER, "original ledger")
    require(identities["main"] == identities["plain"], "default inventory drift")
    earlier = data["earlier"]
    require(len(earlier) == 20, "earlier build denominator")
    reference = {a: [] for a in PRIOR}
    for i, row in enumerate(earlier):
        trial, slot = divmod(i, 10)
        arm = PRIOR[slot if trial == 0 else -1 - slot]
        require(set(row) == {"trial", "slot", "arm", "build", "verify"}
                and type(row["trial"]) is type(row["slot"]) is int
                and (row["trial"], row["slot"], row["arm"]) == (trial, slot, arm), "earlier order")
        require(image(row) == identities[ALIASES.get(arm, arm)], "earlier image changed")
        reference[arm].append(row)
    return groups, reference


def ratio_series(groups, left, right):
    return [Fraction(b["build"]["ns"], a["build"]["ns"])
            for a, b in zip(groups[left], groups[right], strict=True)]


def decision(seq):
    require(len(seq) == 8, "need eight pairs")
    center = median(seq)
    if sum(x < 1 for x in seq) >= 7 and center < Fraction(95, 100):
        return "faster"
    if sum(x > 1 for x in seq) >= 7 and center > Fraction(105, 100):
        return "slower"
    return "inconclusive"


def fixed(value, digits=6):
    k = 10 ** digits
    n = round(Fraction(value) * k)
    return f"{n // k}.{n % k:0{digits}}"


def table(columns, rows):
    lines = ["\t".join(columns)]
    for values in rows:
        require(len(values) == len(columns), "table shape")
        lines.append("\t".join(map(str, values)))
    return ("\n".join(lines) + "\n").encode()


def builds(slots, *, earlier=False):
    unit = "trial" if earlier else "block"
    columns = (unit, "slot", "arm", "writer", "scored_here", "build_status", "verify_status", "build_ns",
               "triples_s", "build_rss_B", "scratch_B", "visible_B", "samples", "verify_ns",
               "verify_rss_B", "store_B")
    rows = []
    for row in slots:
        b, v = row["build"], row["verify"]
        rows.append((row[unit], row["slot"], row["arm"], ALIASES.get(row["arm"], row["arm"]),
                     int(not earlier and row[unit] != 0), b["status"],
                     v["status"], b["ns"], fixed(Fraction(N * 10**9, b["ns"]), 3), b["peak_rss"],
                     b["scratch_bytes"], b["visible_bytes"], b["samples"], v["ns"], v["peak_rss"],
                     b["bytes"]))
    return table(columns, rows)


def writers(groups):
    columns = ("arm", "verified", "store_B", "B_per_triple", "median_build_ns", "triples_s",
               "min_build_ns", "max_build_ns", "max_build_rss_B", "max_scratch_B", "max_visible_B",
               "median_verify_ns", "max_verify_rss_B", "manifest_sha256", *COMPONENTS)
    rows = []
    for arm, group in groups.items():
        b = [row["build"] for row in group]
        v = [row["verify"] for row in group]
        times = [item["ns"] for item in b]
        mid = median(list(map(Fraction, times)))
        rate = N * 10**9 / mid
        rows.append((arm, len(group), b[0]["bytes"], fixed(Fraction(b[0]["bytes"], N)), fixed(mid, 1),
                     fixed(rate, 3), min(times), max(times), max(x["peak_rss"] for x in b),
                     max(x["scratch_bytes"] for x in b), max(x["visible_bytes"] for x in b),
                     fixed(median([Fraction(x["ns"]) for x in v]), 1), max(x["peak_rss"] for x in v),
                     b[0]["manifest"], *(b[0]["files"].get(k, "-") for k in COMPONENTS)))
    return table(columns, rows)


def arm_ratio(groups, left, right):
    # The earlier campaign compared per-arm median times. Report this
    # separately from the build follow-up's median of within-block ratios.
    def mid(arm):
        return median([Fraction(r["build"]["ns"]) for r in groups[arm]])

    return mid(right) / mid(left)


def mirror_ratio(x, y):
    # A common slope in log time versus position cancels upon reversal.
    product = x * y
    with localcontext() as context:
        context.prec = 50
        context.rounding = ROUND_HALF_EVEN
        value = Decimal(product.numerator) / Decimal(product.denominator)
        return f"{value.sqrt():.6f}"


def effects(groups, reference, opposites):
    columns = ("left", "right", "scope", "faster", "ties", "slower", "median", "min", "max",
               "omit_one_min", "omit_one_max", "rule", "arm_ratio", "prior_1", "prior_2",
               "prior_median", "paired_reversed", "prior_arm_ratio", "arm_reversed",
               *(f"block_{i}" for i in range(1, 9)), *(f"mirror_{i}_{j}" for i, j in opposites))
    rows = []
    extra = [pair for pair in combinations(WRITERS, 2) if pair not in PAIRS]
    for left, right in (*PAIRS, *extra):
        ratios = ratio_series(groups, left, right)
        m = median(ratios)
        omitted = [median(ratios[:i] + ratios[i+1:]) for i in range(8)]
        scope = "planned" if (left, right) in PAIRS else "exploratory"
        rule = decision(ratios) if scope == "planned" else "-"
        marginal = arm_ratio(groups, left, right)
        prior = ("-",) * 6
        if left in reference and right in reference:
            old = ratio_series(reference, left, right)
            turn = (median(old) - 1) * (m - 1) < 0
            earlier = arm_ratio(reference, left, right)
            prior = (fixed(old[0]), fixed(old[1]), fixed(median(old)), int(turn), fixed(earlier),
                     int((earlier - 1) * (marginal - 1) < 0))
        matched = [mirror_ratio(ratios[i - 1], ratios[j - 1]) for i, j in opposites]
        rows.append((left, right, scope, sum(x < 1 for x in ratios), ratios.count(1), sum(x > 1 for x in ratios),
                     fixed(m), fixed(min(ratios)), fixed(max(ratios)), fixed(min(omitted)), fixed(max(omitted)),
                     rule, fixed(marginal), *prior, *map(fixed, ratios), *matched))
    require(len(rows) == 28, "comparison denominator")
    return table(columns, rows)


def tables(data):
    groups, reference = checked(data)
    opposites = mirrors(data["metadata"]["design"]["schedule"])
    return {"builds.tsv": builds(data["slots"]), "writers.tsv": writers(groups),
            "pairs.tsv": effects(groups, reference, opposites),
            "earlier.tsv": builds(data["earlier"], earlier=True)}


def verify(folder, archive_sha=None):
    data = unpack(read(folder / "records.json.gz", archive_sha), RECORD)
    for name, expected in tables(data).items():
        require(read(folder / name) == expected, "table drift in " + name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUT)
    parser.add_argument("--sha256", help="also verify the exact compressed file")
    args = parser.parse_args()
    verify(args.directory, args.sha256)
    print("Verified 65 builds, 65 structural checks, 64 scored starts, 11 planned contrasts.")
    print("Kept 20 earlier builds separate. No query measurements in the follow-up.")


if __name__ == "__main__":
    main()
