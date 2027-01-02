"""Reconcile paired wall time, delivery, permutations, and independent counts."""

import csv
from collections import Counter
from pathlib import Path
import re


def require(condition, key):
    if not condition:
        raise ValueError(key)


def rows(file):
    with Path(file).open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def roster():
    base = rows("../embedded-integrated-01/full.tsv")
    selected = []
    for x, y in zip(base[::2], base[1::2], strict=True):
        require(x["key"] == y["key"], x)
        if x["key"].startswith("single_bgps/") and x["path"] != y["path"]:
            selected.append(x["key"])
    held = Path("hold.keys").read_text().splitlines()
    require(len(selected) == len(set(selected)) == 39, "selection")
    require(
        len(set(held)) == len(held) == 10 and set(held).isdisjoint(selected), "hold"
    )
    require([r["key"] for r in base[::2] if r["key"] in held] == held, "held order")
    return selected, held


def ledger(label, mode, keys):
    log = Path(f"{label}-{mode}.err").read_text()
    require(
        log.startswith(
            "degree-open\tsha256=9e803a36bd11539cbe44a1b18d6bf6961e6e56e95728a57a1caeb94b1b151557\tedges=1253567798\t"
        ),
        label,
    )
    require("panicked" not in log and "guard " not in log, label)
    for tag in ("request", "account", "delivery"):
        require(re.findall(rf"^{tag} (\S+)", log, re.M) == keys, (label, tag))
    (rss,) = re.findall(r"(\d+)  maximum resident set size", log)
    times = dict(re.findall(r"^delivery (\S+) (\d+)$", log, re.M))
    return rss, times


def replay(label, keys, counts, canonical):
    arms = ["subject", "object" if label == "probe" else "physical"]
    reverse = label in ("repeat", "extended", "long")
    seconds = 12 if label in ("extended", "long") else 2
    mib = 64 if label in ("hold", "long") else 16
    data = rows(f"{label}.tsv")
    require(len(data) == 2 * len(keys), label)
    print(label, mib, seconds)
    for i, r in enumerate(data):
        j, pos = divmod(i, 2)
        require(
            (r["index"], r["pos"], r["key"], r["mode"], r["path"])
            == (str(j), str(pos), keys[j], arms[(j + pos + reverse) % 2], "star"),
            r,
        )
        ns, n = int(r["ns"]), int(r["rows"])
        require(
            0 < int(r["first_ns"]) <= ns
            and 0 < int(r["peak"]) <= mib << 20
            and int(r["spill"]) == 0,
            r,
        )
        require(
            re.fullmatch("[a-f0-9]{64}", r["sha256"])
            and re.fullmatch("[a-f0-9]{32}", r["bag"]),
            r,
        )
        key = r["key"]
        if r["state"] == "ok":
            require(ns <= seconds * 10**9 and n == counts[key], r)
            require(canonical.setdefault(key, r["bag"]) == r["bag"], r)
            pair = key, r["mode"]
            require(canonical.setdefault(pair, r["sha256"]) == r["sha256"], pair)
        else:
            require(r["state"] == "timeout" and 0 < n <= counts[key], r)
    for mode in arms:
        rss, delivery = ledger(label, mode, keys)
        part = [r for r in data if r["mode"] == mode]
        ns = sum(int(r["ns"]) for r in part)
        ok = sum(r["state"] == "ok" for r in part)
        require(all(0 < int(delivery[r["key"]]) <= int(r["ns"]) for r in part), mode)
        print(
            mode,
            ok,
            len(part),
            round(ns / 1e9, 4),
            round(sum(map(int, delivery.values())) / 1e9, 4),
            round(ok * 1e9 / ns, 4),
            max(int(r["peak"]) for r in part),
            rss,
        )
    pairs = [
        sorted(pair, key=lambda r: r["mode"], reverse=True)
        for pair in zip(data[::2], data[1::2], strict=True)
    ]
    print(sorted(Counter((a["state"], b["state"]) for a, b in pairs).items()))
    for a, b in pairs:
        if a["state"] != "ok" or b["state"] != "ok":
            print(
                a["key"], counts[a["key"]], a["state"], a["rows"], b["state"], b["rows"]
            )


def main():
    counts = {
        k: int(n)
        for k, n in (
            line.split()
            for line in Path("../embedded-full-order-01/single/reference.txt")
            .read_text()
            .splitlines()[1:]
        )
    }
    keys, held = roster()
    require(all(2**21 < counts[k] <= 2**23 for k in held), "volume")
    canonical = {}
    for label in ("probe", "adaptive", "extended", "repeat", "hold", "long"):
        replay(label, held if label in ("hold", "long") else keys, counts, canonical)
    (dump,) = rows("lexical/one.tsv")
    key = "single_bgps/104"
    require((dump["key"], dump["state"], dump["rows"]) == (key, "ok", "2682328"), dump)
    require(
        dump["sha256"] == canonical[key, "physical"] and dump["bag"] == canonical[key],
        key,
    )
    receipts = Path("lexical/bags.sha256").read_text().splitlines()
    digest = "05934ac44920a4c3557eb1ccfa3ddea1043d49683ffb49575823449752c9bea2"
    require(
        receipts
        == [digest + "  " + file + ".sorted" for file in ("expected", "observed")],
        key,
    )
    print("lexical receipt", key, dump["rows"], digest)
    for cohort in (keys, held):
        both = [
            k
            for k in cohort
            if all((k, m) in canonical for m in ("subject", "physical"))
        ]
        print(
            "paired complete across runs",
            len(both),
            "different ordered digest",
            sum(canonical[k, "subject"] != canonical[k, "physical"] for k in both),
        )


if __name__ == "__main__":
    main()
