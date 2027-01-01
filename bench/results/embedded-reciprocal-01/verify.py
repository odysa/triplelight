"""Verify reciprocal ledgers and private full-binding audit receipts."""

import re
import csv
from pathlib import Path


def require(ok, what):
    if not ok:
        raise ValueError(what)


def read(folder, name, keys):
    with (folder / f"{name}.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    log = (folder / f"{name}.err").read_text()
    require(
        log.startswith(
            "degree-open\tsha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557\tedges=1253567798\t"
        ),
        name,
    )
    require(
        [r["key"] for r in rows] == keys == re.findall(r"^request (\S+)$", log, re.M),
        name,
    )
    require("binding " not in log and "panicked" not in log, name)
    (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
    for r in rows:
        require(
            0 <= int(r["peak"]) <= 16 << 20 and 0 <= int(r["first_ns"]) <= int(r["ns"]),
            name,
        )
        if r["state"] == "ok":
            require(int(r["ns"]) <= (45 if name == "audit" else 2) * 10**9, name)
    return rows, rss


def main():
    key = "multiple_bgps/656"
    reference = "18b7970fb35fa27284b0daadbf99debd35c32f8b65e325156b0f949f5e9d7eb3"
    prior = None
    for folder, names in [
        ("short", ["off0", "on0", "on1", "off1"]),
        ("dense", ["on0", "dense0", "dense1", "on1"]),
        ("ranked", ["dense0", "ranked0", "ranked1", "dense1"]),
    ]:
        root = Path(folder)
        receipt = (root / "answers.txt").read_text().splitlines()
        require(
            receipt == [f"{k} 130 {reference}" for k in ("reference", key, "reverse")],
            folder,
        )
        audit, _ = read(root, "audit", [key, "reverse", "partial", "limit", "filter"])
        for r in audit[:2]:
            require((r["path"], r["state"], r["rows"]) == ("star", "ok", "130"), r)
            if prior is None:
                prior = r["bag"]
            require(prior == r["bag"], r)
        for r in audit[2:]:
            require(r["path"] == "general", r)
        print(folder, "audit", [(r["key"], r["state"], r["rows"]) for r in audit])
        for name in names:
            (r,), rss = read(root, name, [key])
            require(
                r["path"] == ("general" if name.startswith("off") else "star"), name
            )
            if r["state"] == "ok":
                require(
                    (r["rows"], r["sha256"], r["bag"])
                    == ("130", audit[0]["sha256"], prior),
                    name,
                )
            print(
                folder,
                name,
                r["state"],
                r["rows"],
                r["ns"],
                r["first_ns"],
                r["peak"],
                r["spill"],
                rss,
            )


if __name__ == "__main__":
    main()
