"""Account for every timed request. Retain timeout deliveries separately."""

from collections import Counter
import csv
from pathlib import Path
import re
from statistics import median

PREVIOUS = Path("../embedded-open-axis-01")
GRAPH = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"


def require(condition, context):
    if not condition:
        raise ValueError(context)


def rows(path):
    with Path(path).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def reference():
    ref = {}
    counts = dict(
        line.split()
        for line in Path("../embedded-full-order-01/single/reference.txt")
        .read_text()
        .splitlines()[1:]
    )
    for label in ("extended", "long"):
        for r in rows(PREVIOUS / (label + ".tsv")):
            if r["mode"] == "physical":
                k = r["key"]
                require(
                    k not in ref and r["state"] == "ok" and counts[k] == r["rows"], k
                )
                ref[k] = r
    require(len(ref) == 49, "references")
    return ref


def validate(r, ref, seconds, mib):
    x = ref[r["key"]]
    require(r["path"] == "star" and 0 < int(r["first_ns"]) <= int(r["ns"]), r)
    require(0 < int(r["peak"]) <= mib << 20 and r["spill"] == "0", r)
    if r["state"] == "ok":
        require(
            int(r["ns"]) <= seconds * 10**9
            and all(x[k] == r[k] for k in ("rows", "bag", "sha256")),
            r,
        )
    else:
        require(r["state"] == "timeout" and 0 < int(r["rows"]) <= int(x["rows"]), r)


def ledger(file, keys):
    s = Path(file + ".err").read_text()
    require(
        s.startswith(f"degree-open\tsha256={GRAPH}\tedges=1253567798\t")
        and "panicked" not in s,
        file,
    )
    for name in ("request", "account", "delivery"):
        require(re.findall(rf"^{name} (\S+)", s, re.M) == keys, (file, name))
    (rss,) = re.findall(r"(\d+)  maximum resident set size", s)
    return s, rss


def diagnostic(ref):
    keys = [k for k in ref if k.split("/")[-1] in ("74", "122", "103")]
    for name in ("off", "direct", "map", "reuse"):
        data = rows(name + ".tsv")
        s, _ = ledger(name, keys)
        previous = [0] * 5
        for key, r, part in zip(keys, data, s.split("\nrequest ")[1:], strict=True):
            require(r["key"] == key and r["state"] == "ok", key)
            validate(r, ref, 12, 16)
            line = re.search(
                r"project .*?targets=(\d+) bands=(\d+) edges=(\d+) bytes=(\d+) ranks=(\d+) selects=(\d+) steps=(\d+) reads=(\d+) hits=(\d+)",
                part,
            )
            if line:
                n, k, m, charge, *work = map(int, line.groups())
                require(m == int(r["rows"]) and charge + 16384 == int(r["peak"]), r)
                require(charge == 1704 + (0 if name == "direct" else 4 * (n + k)), r)
            else:
                (ranks,) = re.findall(r"local ranks=0 global=(\d+)", part)
                ((reads, hits, selects, steps),) = re.findall(
                    r"cumulative reads=(\d+) hits=(\d+) selects=(\d+) steps=(\d+)", part
                )
                work = list(map(int, [ranks, selects, steps, reads, hits]))
            delta = [a - b for a, b in zip(work, previous, strict=True)]
            require(min(delta) >= 0, key)
            print(name, key, round(int(r["ns"]) / 1e6, 3), *delta)
            previous = work


def paired(ref, label):
    large = "hold" in label or label == "long"
    keys = list(ref)[39:] if large else list(ref)[:39]
    modes = ["off", "defer" if label.startswith("d") or label == "long" else "map"]
    data = rows(label + ".tsv")
    require(len(data) == 2 * len(keys), label)
    print(label)
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["mode"], r["key"])
            == (
                str(j),
                str(pos),
                modes[(j + pos + label.endswith("rev")) % 2],
                keys[j],
            ),
            r,
        )
        validate(r, ref, 12 if label == "long" else 2, 64 if large else 16)
    parts = []
    for m in modes:
        part = [r for r in data if r["mode"] == m]
        parts.append(part)
        _, rss = ledger(label + "-" + m, keys)
        ns = sum(int(r["ns"]) for r in part)
        first = [int(r["first_ns"]) for r in part]
        done = sum(r["state"] == "ok" for r in part)
        print(
            m,
            done,
            len(part),
            round(ns / 1e9, 4),
            round(done * 1e9 / ns, 4),
            round(median(first) / 1e6, 3),
            round(max(first) / 1e6, 3),
            max(int(r["peak"]) for r in part),
            rss,
        )
    print(
        sorted(
            Counter(
                (x["state"], y["state"]) for x, y in zip(*parts, strict=True)
            ).items()
        )
    )
    for x, y in zip(*parts, strict=True):
        if x["state"] != "ok" or y["state"] != "ok":
            print(
                x["key"],
                ref[x["key"]]["rows"],
                x["state"],
                x["rows"],
                y["state"],
                y["rows"],
            )


def lexical(ref):
    digests = {}
    for line in Path("lexical/bags.sha256").read_text().splitlines():
        digest, file = line.split()
        require(file not in digests and re.fullmatch("[a-f0-9]{64}", digest), line)
        digests[file] = digest
    require(len(digests) == 6, "lexical count")
    for n in (74, 122, 103):
        key = f"single_bgps/{n}"
        prefix = f"lexical/{n}"
        (r,) = rows(prefix + ".tsv")
        require(r["state"] == "ok" and r["key"] == key, r)
        validate(r, ref, 240, 16)
        ledger(prefix, [key])
        digest = digests[f"lexical-run/{n}.expected"]
        require(digest == digests[f"lexical-run/{n}.observed"], key)
        print("lexical", key, r["rows"], digest)
    (first,) = rows("lexical/first.tsv")
    require(first["state"] == "ok" and first["key"] == "single_bgps/122", first)
    validate(first, ref, 240, 16)
    ledger("lexical/first", [first["key"]])
    a, b = Path("lexical/first.sha256").read_text().splitlines()
    require(
        a.split()[0] != b.split()[0] == digests["lexical-run/122.observed"],
        "first failure",
    )
    print("first reference mismatch", a.split()[0])


if __name__ == "__main__":
    refs = reference()
    diagnostic(refs)
    for run in (
        "ab",
        "rev",
        "holdab",
        "holdrev",
        "dab",
        "drev",
        "dholdab",
        "dholdrev",
        "long",
    ):
        paired(refs, run)
    lexical(refs)
