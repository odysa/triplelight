"""Replay rotations, workspace, graph identity and both full-answer audits."""

import csv
import re
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
PREV = ROOT.parent / "embedded-projected-leaves-01"
GRAPH = "9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557"
EXTRA = [126, 286, 354, 355, 356, 357, 438, 515]


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def reader(p):
    with p.open() as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def trace(name, directory=ROOT):
    log = (directory / (name + ".err")).read_text()
    require(
        "sha256=" + GRAPH + "\tedges=1253567798" in log and "panicked" not in log, name
    )
    (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
    return log, int(rss)


def verify_row(r, expected):
    require(r["state"] == "ok" and int(r["spill"]) == 0, r)
    require(0 < int(r["peak"]) <= 1 << 20, r)
    require(0 <= int(r["first_ns"]) <= int(r["ns"]) and int(r["ns"]) > 0, r)
    require((int(r["first_ns"]) > 0) == (int(r["rows"]) > 0), r)
    require((r["rows"], r["sha256"]) == expected, r)


def reference(directory, roster):
    trace("audit", directory)
    data = reader(directory / "audit.tsv")
    require(
        [r["key"] for r in data] == ["multiple_bgps/" + str(n) for n in roster],
        "audit order",
    )
    counts = dict(
        row.split() for row in (directory / "counts").read_text().splitlines()
    )
    result = {}
    for r, n in zip(data, roster):
        digest = (directory / f"{n}.ref.sha").read_text()
        require(
            re.fullmatch(r"[0-9a-f]{64}\n", digest)
            and digest == (directory / f"{n}.out.sha").read_text(),
            n,
        )
        expected = counts[str({435: 1, 151: 0}.get(n, n))]
        require(re.fullmatch(r"[0-9a-f]{64}", r["sha256"]), r)
        result[r["key"]] = (expected, r["sha256"])
        verify_row(r, result[r["key"]])
    return result


def compare(label, variant, size, answers):
    data = reader(ROOT / (label + ".tsv"))
    require(len(data) == 4 * len(answers), label)
    modes = [f"one-{size}", f"{variant}-{size}"]
    for i, r in enumerate(data):
        request, pos = divmod(i, 2)
        trial, j = divmod(request, len(answers))
        expected = (
            str(trial),
            str(pos),
            modes[(trial + j + pos) % 2],
            list(answers)[j],
        )
        require(tuple(r[k] for k in ("trial", "pos", "mode", "key")) == expected, r)
        verify_row(r, answers[r["key"]])
    for mode in modes:
        rows = [r for r in data if r["mode"] == mode]
        log, rss = trace(label + "-" + mode)
        tables = re.findall(
            r"^measure .* entries=(\d+) bytes=(\d+) ns=(\d+)$", log, re.M
        )
        if label == "zero":
            require(
                [(int(n), int(size)) for n, size, _ in tables]
                == [(4460243, 9057579), (92420, 236951)],
                tables,
            )
            print(
                mode,
                "build seconds",
                round(sum(int(ns) for _, _, ns in tables) / 1e9, 4),
            )
        else:
            require(not tables, mode)
        filters = re.findall(r"^weight filter centers=(\d+) rejected=(\d+)$", log, re.M)
        if label == "zero" and mode == modes[1]:
            require(len(filters) == len(rows), mode)
            require(
                filters[:2] == filters[2:]
                and all(0 <= int(b) <= int(a) for a, b in filters),
                filters,
            )
            require(filters[:2] == [("2789336", "32379"), ("6446811", "2917")], filters)
            print(label, "candidate and skipped centers", filters[:2])
        else:
            require(not filters, mode)
        if size == 4096:
            require(all(int(r["peak"]) >= 98304 for r in rows), mode)
        print(
            label,
            mode,
            "s",
            round(sum(int(r["ns"]) for r in rows) / 1e9, 4),
            "RSS",
            rss,
            "peak",
            max(int(r["peak"]) for r in rows),
        )
    for key in answers:
        times = [
            [
                round(int(r["ns"]) / 1e6, 3)
                for r in data
                if r["key"] == key and r["mode"] == m
            ]
            for m in modes
        ]
        print(
            label,
            key,
            *times,
            "median ratio",
            round(median(times[0]) / median(times[1]), 3),
        )


if __name__ == "__main__":
    prior = reference(PREV, [435, 151])
    for name in ["split", "zero", "point"]:
        compare(name, name, 4096 if name == "split" else 1024, prior)
    compare("transfer", "split", 4096, reference(ROOT, EXTRA))
