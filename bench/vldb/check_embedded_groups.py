"""Replay the embedded star-group report from the published request records."""
import csv
import hashlib
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1] / "results" / "embedded-star-groups-01"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def report(stage, rows, keys):
    full = [r for r in rows if r["panel"] == "full"]
    modes = ("base-1", "ids-1", "decode-1") if stage == "stream1640" else ("timed-0", "timed-1")
    expected = Counter((m, k) for m in modes for k in keys)
    require(Counter((r["mode"], r["key"]) for r in full) == expected, stage)
    successes = []
    for mode in modes:
        sample = [r for r in full if r["mode"] == mode]
        counts = Counter(r["state"] for r in sample)
        elapsed = sum(int(r["ns"]) for r in sample) / 1e9
        rss, = {int(r["rss"]) for r in sample}
        print(stage, mode, counts["ok"], counts["memory"], counts["timeout"],
              f"{counts['ok'] / elapsed:.3f}", f"{rss / 2**20:.2f}")
        successes.append({r["key"]: int(r["ns"]) for r in sample if r["state"] == "ok"})
    if stage == "capacity1639":
        for mode in ("large-0", "large-1"):
            case = [r for r in rows if r["panel"] == "small" and r["mode"] == mode
                    and r["key"] == "multiple_bgps/286" and r["state"] == "ok"]
            require(len(case) == 3, mode)
            print("286", mode, "median ms", median(int(r["ns"]) for r in case) / 1e6,
                  "peak bytes", max(int(r["peak"]) for r in case))
    if stage != "stream1640":
        return
    common = set.intersection(*(set(s) for s in successes))
    print("common", len(common), "total ms", *(round(sum(s[k] for k in common) / 1e6, 3)
                                               for s in successes))
    streamed = [r for r in rows if r["path"] == "stream" and r["state"] == "ok"]
    references = [r for r in streamed if r["panel"] in ("audit", "direct")]
    require(Counter(r["key"] for r in references) == Counter(keys), "audit coverage")
    signatures = {r["key"]: (r["groups"], r["total"], r["sha256"]) for r in references}
    for r in streamed:
        require(signatures[r["key"]] == (r["delivered"], r["total"], r["sha256"]), r["key"])
    print("verified stream groups", sum(int(r["groups"]) for r in references))
    print("large successes", Counter(r["mode"] for r in rows
                                     if r["panel"] == "large" and r["state"] == "ok"))


def main():
    for line in (ROOT / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        require(hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name)
    keys = [line.split()[0] for line in (ROOT / "roster.tsv").read_text().splitlines()]
    require(len(set(keys)) == len(keys) == 29, "roster")
    print("stage mode ok memory timeout successes/s RSS_MiB")
    for stage, size in (("groups1638", 129), ("capacity1639", 187), ("stream1640", 190)):
        with (ROOT / f"{stage}.tsv").open() as source:
            rows = list(csv.DictReader(source, delimiter="\t"))
        require(len(rows) == size, stage)
        for r in rows:
            require(r["state"] in {"ok", "memory", "timeout"} and r["key"] in keys, r)
            require((r["state"] == "ok") == (len(r["sha256"]) == 64), r)
        report(stage, rows, keys)


if __name__ == "__main__":
    main()
