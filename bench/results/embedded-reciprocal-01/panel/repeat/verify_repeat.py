from paired import schedule
from collections import Counter
from statistics import median
from pathlib import Path
import re
import csv


def require(test, k):
    if not test:
        raise ValueError(k)


def main():
    with open("../audit.tsv") as f:
        audit = {r["key"]: r for r in csv.DictReader(f, delimiter="\t")}
    with open("paired.tsv") as f:
        data = list(csv.DictReader(f, delimiter="\t"))
    require(len(data) == 112, "size")
    for r, (k, m) in zip(data, schedule(), strict=True):
        require((r["key"], r["mode"], r["path"]) == (k, m, "star"), k)
        require(0 < int(r["peak"]) <= 16 << 20 and int(r["ns"]) > 0, k)
        if r["state"] == "ok":
            require(
                int(r["ns"]) <= 2_000_000_000
                and all(r[v] == audit[k][v] for v in ("rows", "sha256", "bag")),
                k,
            )
        else:
            print(k, m, r["state"], r["rows"])
    for m in ("project", "packed"):
        arm = [r for r in data if r["mode"] == m]
        log = Path(m + ".err").read_text()
        require(re.findall(r"^request (\S+)$", log, re.M) == [r["key"] for r in arm], m)
        require(
            log.startswith(
                "degree-open\tsha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557\tedges=1253567798\t"
            ),
            m,
        )
        (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
        print(
            m,
            dict(sorted(Counter(r["state"] for r in arm).items())),
            round(sum(int(r["ns"]) for r in arm) / 1e9, 5),
            max(int(r["peak"]) for r in arm),
            rss,
        )
        print(
            "block seconds",
            *[
                round(sum(int(r["ns"]) for r in arm[i : i + 14]) / 1e9, 4)
                for i in range(0, 56, 14)
            ],
        )
        for key in audit:
            sample = [r for r in arm if r["key"] == key]
            ok = [int(r["ns"]) for r in sample if r["state"] == "ok"]
            print(
                key,
                len(ok),
                round(median(ok) / 1e6, 3) if ok else None,
                max(int(r["peak"]) for r in sample),
            )


if __name__ == "__main__":
    main()
