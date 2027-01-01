"""Replay the rotating single-pattern experiment, including failures."""

from collections import Counter
import re
from crosscheck import counts, rows
from verify_order import ROOT, require, roster, summary, GRAPH


def compare(base, trial):
    changes = Counter()
    times = [0, 0]
    for a, b in zip(base, trial, strict=True):
        k = a["key"]
        require(k == b["key"], k)
        if a["state"] == b["state"] == "ok":
            require((a["rows"], a["bag"]) == (b["rows"], b["bag"]), k)
            changes["same" if a["sha256"] == b["sha256"] else "reordered"] += 1
            times[0] += int(a["ns"])
            times[1] += int(b["ns"])
        else:
            changes[(a["state"] + "->" + b["state"])] += 1
            if "ok" in (a["state"], b["state"]):
                print(k, a["state"], b["state"], b["rows"])
    print(
        "pairs",
        dict(sorted(changes.items())),
        "joint ms",
        *[round(n / 1e6, 3) for n in times],
    )


def replay(folder, modes):
    root = ROOT / folder
    keys = [k for k in roster() if k.startswith("single_bgps/")]
    data = rows(root / "singles.tsv")
    ref = counts()
    require(len(data) == len(keys) * 3, "count")
    for i, r in enumerate(data):
        n, j = divmod(i, 3)
        k = keys[n]
        require(
            (r["index"], r["pos"], r["key"], r["mode"])
            == (str(n), str(j), k, modes[(n + j) % 3]),
            k,
        )
        require(r["path"] in ("general", "star") and 0 <= int(r["peak"]) <= 16 << 20, k)
        require(int(r["ns"]) > 0 and 0 <= int(r["first_ns"]) <= int(r["ns"]), k)
        require(
            re.fullmatch("[0-9a-f]{64}", r["sha256"])
            and re.fullmatch("[0-9a-f]{32}", r["bag"]),
            k,
        )
        if r["state"] == "ok":
            require(int(r["rows"]) == ref[k] and int(r["ns"]) <= 2000000000, k)
    arms = {m: [r for r in data if r["mode"] == m] for m in modes}
    for m, arm in arms.items():
        log = (root / f"singles-{m}.err").read_text()
        require(
            log.startswith(f"degree-open\tsha256={GRAPH}\tedges=1253567798\t")
            and "panicked" not in log,
            m,
        )
        require(re.findall(r"^request (\S+)$", log, re.M) == keys, m)
        (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
        print(m, "RSS", rss)
        summary(arm)
        for kind in ("star", "general"):
            subset = [r for r in arm if r["path"] == kind]
            if subset:
                print(kind, end=" ")
                summary(subset)
        if m != "off":
            compare(arms["off"], arm)
    print(modes[1], "vs", modes[2])
    compare(arms[modes[1]], arms[modes[2]])


if __name__ == "__main__":
    replay("singles", ["off", "bound", "all"])
    replay("elastic", ["off", "rescue", "window"])
