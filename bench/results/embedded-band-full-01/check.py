"""Replay the original schedule using the integrated reader's accounting."""

from pathlib import Path
import sys
import importlib
import csv
import re

ROOT = Path(__file__).resolve().parent
RESULTS = ROOT.parent
sys.path.insert(0, str(RESULTS / "embedded-integrated-01"))
schedule = importlib.import_module("verify_order")
reference = importlib.import_module("analyze").reference

schedule.ROOT = ROOT
schedule.MODES = ["off", "defer"]
require = schedule.require


def run(live):
    arms = schedule.read(not live)
    schedule.report(arms, not live)
    counts, audited = reference(RESULTS)
    with (RESULTS / "embedded-open-axis-01/extended.tsv").open() as f:
        selected = {
            r["key"]: r
            for r in csv.DictReader(f, delimiter="\t")
            if r["mode"] == "physical"
        }
    require(len(selected) == 39, "window")
    for a, b in zip(*arms.values(), strict=True):
        key = a["key"]
        if a["state"] == b["state"] == "ok":
            require(all(a[k] == b[k] for k in ["rows", "bag", "sha256"]), key)
        if a["path"] != b["path"]:
            print("different path", key, a["path"], b["path"])
        if not live and a["state"] != b["state"]:
            print(
                "window" if key in selected else "other",
                key,
                a["state"],
                b["state"],
                a["rows"],
                b["rows"],
            )
    for mode, part in arms.items():
        singles = streams = window = 0
        for r in part:
            k = r["key"]
            if r["state"] != "ok":
                continue
            if k in counts:
                require(counts[k] == r["rows"], k)
                singles += 1
            if k in selected:
                require(
                    all(r[t] == selected[k][t] for t in ["rows", "bag", "sha256"]), k
                )
                window += 1
            if k in audited:
                require(audited[k] == (r["rows"], r["sha256"]), k)
                streams += 1
        print(
            mode,
            "independent counts",
            singles,
            "prior streams or constants",
            streams,
            "physical projections",
            window,
        )
        for flag in [True, False]:
            group = [r for r in part if (r["key"] in selected) == flag]
            if group:
                print(mode, "window" if flag else "other", end=" ")
                schedule.summary(group)
        if not live:
            text = (ROOT / f"full-{mode}.err").read_text()
            events = re.findall(
                r"^account (\S+) refused=(\d+) refused_bytes=\d+ rows=\d+ bytes=\d+ flat=\d+$",
                text,
                re.M,
            )
            for r, (key, refused) in zip(part, events, strict=True):
                require(
                    key == r["key"] and (r["state"] != "memory" or int(refused) > 0),
                    key,
                )


def boundary():
    from collections import Counter
    from statistics import median

    with (ROOT / "full.tsv").open() as f:
        full = list(csv.DictReader(f, delimiter="\t"))
    changed = [
        a["key"]
        for a, b in zip(full[::2], full[1::2], strict=True)
        if a["state"] != b["state"] and not a["key"].startswith("single_bgps/")
    ]
    require(len(changed) == 5, "changed")
    with (ROOT / "boundary.tsv").open() as f:
        data = list(csv.DictReader(f, delimiter="\t"))
    require(len(data) == 60, "attempts")
    expected = {}
    for r in full + data:
        if r["state"] == "ok":
            result = r["rows"], r["bag"], r["sha256"]
            require(expected.setdefault(r["key"], result) == result, r)
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["key"], r["mode"])
            == (str(j), str(pos), changed[j % 5], schedule.MODES[(j + pos) % 2]),
            r,
        )
        require(
            0 <= int(r["peak"]) <= 2**24 and 0 <= int(r["first_ns"]) <= int(r["ns"]), r
        )
        require(
            r["state"] in ("ok", "memory", "timeout")
            and (r["state"] != "ok" or int(r["ns"]) <= 2 * 10**9),
            r,
        )
    for mode in schedule.MODES:
        log = (ROOT / f"boundary-{mode}.err").read_text()
        require(
            log.startswith("degree-open\tsha256=" + schedule.GRAPH + "\t")
            and "panicked" not in log,
            mode,
        )
        require(re.findall(r"^request (\S+)", log, re.M) == changed * 6, mode)
    print("isolated schedule")
    for k in changed:
        for mode in schedule.MODES:
            part = [r for r in data if r["key"] == k and r["mode"] == mode]
            require(Counter(r["pos"] for r in part) == {"0": 3, "1": 3}, k)
            print(
                k,
                mode,
                sorted(Counter(r["state"] for r in part).items()),
                round(median(int(r["ns"]) for r in part) / 1e6, 3),
            )
    for name in ("74", "122", "103"):
        with (
            RESULTS / "embedded-band-projection-01/lexical" / (name + ".tsv")
        ).open() as f:
            (audit,) = csv.DictReader(f, delimiter="\t")
        require(
            expected["single_bgps/" + name]
            == (audit["rows"], audit["bag"], audit["sha256"]),
            name,
        )
    print("lexical linkage 3")


if __name__ == "__main__":
    run("--live" in sys.argv)
    if "--live" not in sys.argv:
        boundary()
