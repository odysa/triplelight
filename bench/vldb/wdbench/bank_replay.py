"""Regenerate fixed-action copy and phase evidence from the prior prefix certificate."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from audit_pack import require, same
from bank_study import FILE as CREDIT, POLICIES, collect, read


FILE = CREDIT.with_name("bank.json.gz")


def metrics(record):
    out = Counter(dict(schedules=1, active=int(record["active"] > 0), openings=record["active"],
                       double=record["double"], volume=record["volume"]))
    for name in ("complete", "keep", "safe", "greedy", "best", "robust"):
        row = record[name]
        out[name + "_unsafe"] += bool(row["deficits"])
        out[name + "_violations"] += len(row["deficits"])
        if row["deficits"]:
            continue
        amount, n, extra, desc, vectors, peak = row["bill"]
        out[name + "_fallback"] += bool(n)
        out[name + "_copies"] += n
        out[name + "_bytes"] += amount
        out[name + "_spent"] += extra
        out[name + "_descriptors"] += desc
        out[name + "_vectors"] += vectors
    for key, value in record["shared"].items():
        out["shared_" + key] += value
    out["gap_best"] += record["best"]["bill"][0] < record["safe"]["bill"][0]
    out["gap_robust"] += record["robust"]["bill"][0] < record["safe"]["bill"][0]
    return out


def phase(work):
    total = Counter(dict(cases=1, baseline=work["scratch"], separate=work["separate"],
                         groups=work["groups"], vectors=work["vectors"], descriptors=work["descriptors"]))
    for name in ("greedy", "best"):
        count, volume, peak, phases = work[name]
        total[name + "_allocations"] += count
        total[name + "_volume"] += volume
        total[name + "_peak"] += peak
        total[name + "_growth"] += volume > work["scratch"]
        total[name + "_reduced"] += peak < work["scratch"]
        total[name + f"_{count}"] += 1
    return total


def summary(data):
    out = defaultdict(Counter)
    positive = Counter(tuple(tag[1:]) for tag, (saved, copied, credit, _), u, e in data["rows"]
                       if tag[2] and credit and saved > copied)
    for tag, (saved, copied, credit, _), u, e in data["rows"]:
        order, h, gate, index = tag
        policy = POLICIES[index]
        groups = ["all", order, f"gate_{gate}", policy.calls, f"window_{h}", f"cap_{policy.ceiling}"]
        if gate and credit and saved > copied:
            groups += ["positive", "positive_" + order]
            if positive[tuple(tag[1:])] == 2:
                groups += ["paired", "paired_" + order]
        for endpoint, record in (("U", u), ("E", e)):
            work = metrics(record)
            for group in groups:
                out[group + "_" + endpoint].update(work)
    for case, cap, mode, work in data["native"]:
        values = phase(work)
        for label in (mode, f"{mode}_{cap}"):
            out[label].update(values)
    require(out["all_U"]["complete_unsafe"] == out["all_E"]["complete_unsafe"] == 550
            and out["positive_U"]["complete_unsafe"] == 4 and out["paired_U"]["schedules"] == 102,
            "changed original controls")
    return dict(out)


def replay(data):
    require(same(data, collect()), "changed receipts")
    return summary(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=FILE)
    print(json.dumps(replay(read(parser.parse_args().archive)), sort_keys=True, indent=2))
