"""Check normalized arm headers using the prior full-roster verifier."""

from collections import Counter
from hashlib import sha256
import csv
import importlib
from pathlib import Path
import sys
import re

root = Path(__file__).resolve().parent
results = root.parent
sys.path.insert(0, str(results / "embedded-integrated-01"))
schedule = importlib.import_module("verify_order")
require = schedule.require
for line in (root / "SHA256SUMS").read_text().splitlines():
    digest, name = line.split("  ")
    require(sha256((root / name).read_bytes()).hexdigest() == digest, name)
schedule.ROOT = root
schedule.MODES = ["short", "cap"]
arms = schedule.read()
counts, audited = importlib.import_module("analyze").reference(results)
prior = {}
with (results / "embedded-band-full-01/full.tsv").open() as f:
    for r in csv.DictReader(f, delimiter="\t"):
        if r["state"] == "ok":
            prior[r["key"]] = r
totals = Counter()
for mode, data in arms.items():
    print(mode)
    schedule.summary(data)
    for kind in ("general", "star"):
        print(kind)
        schedule.summary([r for r in data if r["path"] == kind])
    log = (root / ("full-" + mode + ".err")).read_text()
    charge = int(re.search(r"charge=(\d+)", log)[1])
    require("pair-stats heap=266240" in log, mode)
    failed = [r for r in data if r["state"] == "memory"]
    limits = {
        k: int(n)
        for k, n in re.findall(
            r"^limit (\S+) query needs more memory than its budget: (\d+)", log, re.M
        )
    }
    require(set(limits) == {r["key"] for r in failed}, mode)
    require(all(r["path"] == "general" for r in failed), mode)
    records = {
        k: (int(rows), int(size), int(flat))
        for k, rows, size, flat in re.findall(
            r"^account (\S+) refused=\d+ refused_bytes=\d+ rows=(\d+) bytes=(\d+) flat=(\d+)",
            log,
            re.M,
        )
    }
    require(set(records) == {r["key"] for r in data}, mode)
    empty = [r for r in failed if records[r["key"]] == (0, 0, 0)]
    print(
        "no recorded materialization",
        len(empty),
        "also zero peak",
        sum(int(r["peak"]) == 0 for r in empty),
    )
    print("refusals", sorted(Counter(r["key"].split("/")[0] for r in failed).items()))
    print(
        "zero peak",
        sum(int(r["peak"]) == 0 for r in failed),
        "GiB",
        sum(n >= 1 << 30 for n in limits.values()),
        "TiB",
        sum(n >= 1 << 40 for n in limits.values()),
    )
    print(
        "directory",
        sum(map(int, re.findall(r"^replay admit=\d+ blocks=(\d+)", log, re.M))),
    )
    if mode == "cap":
        heap, used = map(
            int, re.search(r"replay heap=(\d+) values=(\d+)", log).groups()
        )
        require(0 <= used * 4 <= heap <= 16 << 20, mode)
        charge += heap
        print("values", used)
    require(charge <= 128 << 20, mode)
    print("charge", charge)
    key = None
    for line in log.splitlines():
        if line.startswith("request "):
            key = line.split()[1]
        if line.startswith("replay admit="):
            print(key, line)
    for r in data:
        key = r["key"]
        if r["state"] != "ok":
            continue
        if key in counts:
            require(counts[key] == r["rows"], key)
            totals[mode + " count"] += 1
        if key in audited:
            require(audited[key][0] == r["rows"], key)
            totals[mode + " audit"] += 1
            if audited[key][1] != r["sha256"]:
                print("audit order", key, mode)
        if key in prior:
            require(all(prior[key][k] == r[k] for k in ("rows", "bag")), key)
            totals[mode + " previous"] += 1
            if r["sha256"] != prior[key]["sha256"]:
                print("prior order", key, mode)
for a, b in zip(*arms.values(), strict=True):
    if a["state"] == b["state"] == "ok":
        require(all(a[k] == b[k] for k in ("rows", "sha256", "bag")), a["key"])
        totals["paired"] += 1
    if a["state"] != b["state"]:
        print("changed", a["key"], a["state"], b["state"], a["rows"], b["rows"])
print(sorted(totals.items()))
changed = [
    a["key"] for a, b in zip(*arms.values(), strict=True) if a["state"] != b["state"]
]
require(len(changed) == 8, "changes")
answers = {
    r["key"]: (r["rows"], r["sha256"], r["bag"])
    for part in arms.values()
    for r in part
    if r["state"] == "ok"
}
with (root / "boundary.tsv").open() as f:
    trials = list(csv.DictReader(f, delimiter="\t"))
require(len(trials) == 12 * len(changed), "boundary length")
for j, r in enumerate(trials):
    i, pos = divmod(j, 2)
    t, k = divmod(i, len(changed))
    m = schedule.MODES[(t + k + pos) % 2]
    key = changed[k]
    require((int(r["index"]), int(r["pos"]), r["arm"], r["key"]) == (i, pos, m, key), r)
    require(
        r["state"] in schedule.STATES
        and 0 <= int(r["peak"]) <= 16 << 20
        and int(r["ns"]) > 0,
        r,
    )
    if r["state"] == "ok":
        require(int(r["ns"]) <= 2_000_000_000, r)
        digest = (r["rows"], r["sha256"], r["bag"])
        require(answers.setdefault(key, digest) == digest, key)
for mode in schedule.MODES:
    log = (root / f"boundary-{mode}.err").read_text()
    require(re.findall(r"^request (.*)$", log, re.M) == changed * 6, mode)
    require(schedule.GRAPH in log and "panicked" not in log, mode)
    for key in changed:
        rows = [r for r in trials if r["arm"] == mode and r["key"] == key]
        print(mode, key, sorted(Counter(r["state"] for r in rows).items()))
