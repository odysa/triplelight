"""Verify the substituted predicate panel, preserving partial outputs."""

from collections import Counter
from pathlib import Path
import csv
import re


def require(ok, context):
    if not ok:
        raise ValueError(context)


def main(folder):
    keys = [f"derived/{n}" for n in (17, 22, 26, 131, 150, 279, 3373)]
    modes = {
        "first": ["off", "short", "dense", "ranked"],
        "second": ["dense", "ranked", "small", "project"],
        "third": ["ranked", "small", "project", "packed"],
    }[folder]
    expected = {}
    for line in Path("reference.txt").read_text().splitlines():
        k, edges, n, loops = line.split()
        require(
            k not in expected
            and 0 <= int(loops) <= int(n) <= int(edges)
            and (int(n) - int(loops)) % 2 == 0,
            k,
        )
        expected[k] = int(n)
    require(set(keys) == set(expected), "roster")
    allrows = []
    receipts = Path("bags.txt").read_text().splitlines()
    with open("audit.tsv") as f:
        audit = list(csv.DictReader(f, delimiter="\t"))
    require([r["key"] for r in audit] == keys, "audited order")
    digests = {}
    for r, line in zip(audit, receipts, strict=True):
        k, state, count, rows, ref, out = line.split()
        require(
            (k, state, count, rows) == (r["key"], "ok", str(expected[k]), r["rows"]),
            line,
        )
        require(
            r["state"] == "ok"
            and count == rows
            and ref == out
            and re.fullmatch("[a-f0-9]{64}", ref),
            line,
        )
        digests[k] = r["sha256"]
    for label in ("forward", "reverse"):
        with open(Path(folder) / (label + ".tsv")) as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        require(len(rows) == 28, label)
        sequence = keys if label == "forward" else keys[::-1]
        for i, r in enumerate(rows):
            j, pos = divmod(i, 4)
            k = sequence[j]
            off = keys.index(k) % 4
            order = modes[off:] + modes[:off]
            if label == "reverse":
                order.reverse()
            require(
                (r["index"], r["pos"], r["mode"], r["key"])
                == (str(j), str(pos), order[pos], k),
                r,
            )
            require(
                0 <= int(r["rows"]) <= expected[k]
                and int(r["ns"]) > 0
                and 0 <= int(r["peak"]) <= 16 << 20,
                r,
            )
            if r["state"] == "ok":
                require(int(r["ns"]) <= 2000000000 and int(r["rows"]) == expected[k], k)
                require(digests[k] == r["sha256"], k)
        allrows.extend(rows)
        for mode in modes:
            text = (Path(folder) / (label + "-" + mode + ".err")).read_text()
            require(
                text.startswith(
                    "degree-open\tsha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557\tedges=1253567798\t"
                ),
                mode,
            )
            require(re.findall(r"^request (\S+)$", text, re.M) == sequence, mode)
            (rss,) = re.findall(r"(\d+)  maximum resident set size", text)
            subset = [r for r in rows if r["mode"] == mode]
            print(
                label,
                mode,
                dict(sorted(Counter(r["state"] for r in subset).items())),
                round(sum(int(r["ns"]) for r in subset) / 1e9, 4),
                max(int(r["peak"]) for r in subset),
                rss,
            )
    for k in keys:
        print(
            k,
            expected[k],
            *[
                ",".join(
                    f"{r['state']}/{int(r['ns']) / 1e6:.2f}"
                    for r in allrows
                    if r["key"] == k and r["mode"] == mode
                )
                for mode in modes
            ],
        )


if __name__ == "__main__":
    import sys

    main(sys.argv[1])
