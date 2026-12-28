"""Read numeric observations and independently reconstruct the assignment."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
from itertools import pairwise, product
from math import isfinite
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APIS = ("ids", "http")
ARMS = "NPMS"
FORMS = "vti"
# Candidate panels, active panels, assigned slots, positive slots, indirect positives.
FAMILIES = {"review": (58, 37, 1388, 739, 494), "monitor": (29, 28, 1271, 782, 594),
            "alternate": (58, 14, 26, 20, 20)}
WORKLOAD = {
    "REGENERATED.sha256": "d5a85bd62a01193dd994bc6535a974305c59f749614e2754bdfc458f27ff7de3",
    "arq.tsv": "d91a14d63111ad82e80712b0c52a08373633e46aa6061abda9a82c9e81369b9c",
    "denominator.tsv": "6ccfdcca39e214969babe4b3f7fee31f675bcfe2c5bd2017a5b793a241561d38",
}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(name, text=(), floats=(), root=ROOT):
    path = root / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="ascii") as f:
        rows = csv.reader(f, delimiter="\t")
        header = next(rows)
        check(len(header) == len(set(header)), "duplicate field")
        for row in rows:
            yield {k: v if k in text else float(v) if k in floats else int(v)
                   for k, v in zip(header, row, strict=True)}


def workload(folder, cases):
    for name, digest in WORKLOAD.items():
        check(sha256((folder / name).read_bytes()).hexdigest() == digest, f"workload {name}")
    with (folder / "arq.tsv").open(encoding="ascii") as f:
        counts = {r["case"]: 0 if r["positions"] == "-" else len(r["positions"].split(","))
                  for r in csv.DictReader(f, delimiter="\t")}
    check(counts == {k: r["hits"] for k, r in cases.items() if r["slots"]}, "ARQ support")


def panels():
    rows = list(read("panels.tsv", {"case", "family", "action"}))
    cases = {r["case"]: r for r in rows}
    check(len(cases) == len(rows) == 145, "panel count")
    for family, (n, active, slots, hits, indirect) in FAMILIES.items():
        group = [r for r in rows if r["family"] == family]
        check((len(group), sum(r["slots"] > 0 for r in group)) == (n, active), "family")
        check(tuple(sum(r[k] for r in group) for k in ("slots", "hits", "indirect"))
              == (slots, hits, indirect), "slot counts")
        for r in group:
            i, a = r["transition"], r["action"]
            check(1 <= i <= 29 and r["case"] == f"{family}-{i:02d}-{a}", "case key")
            check(a in (("post",) if family == "monitor" else ("add", "drop")), "action")
            prior = (family, a) in (("review", "drop"), ("alternate", "add"))
            check(r["state"] == i - prior, "graph state")
            check(0 <= r["indirect"] <= r["hits"] <= r["slots"], "answer counts")
            check(0 <= r["distinct"] <= min(r["slots"], r["sources"] * r["targets"]),
                  "distinct pairs")
    return cases


def sessions():
    square = ["".join(ARMS[(k + d) % 4] for d in (0, 1, 3, 2)) for k in range(4)]
    check(len({e for row in square for e in pairwise(row)}) == 12, "Williams balance")
    for block in range(8):
        row = square[min(block, 7 - block)]
        for api in APIS[::1 if block % 2 == 0 else -1]:
            reverse = (block >= 4) != (api == "http")
            for i, arm in enumerate(row[::-1] if reverse else row):
                yield block, api, i, arm


def queries(cases, block):
    prefix = f"order-183|{min(block, 7 - block)}|"
    labels = (f"{f}-{case}" for f in FORMS for case, p in cases.items() if p["slots"])
    return sorted(labels, key=lambda k: sha256((prefix + k).encode("ascii")).digest(),
                  reverse=block >= 4)


def diagnostics(cases, rows):
    found = {}
    for r in rows:
        name, arm = r["query"], r["arm"]
        key = arm, name
        check(arm in ("P", "M", "S") and key not in found, "diagnostic identity")
        p = cases[name[2:]]
        x, y = p["sources"], p["targets"]
        if name[0] == "i":
            x, y = y, x
        check((r["rows"], r["sources"], r["targets"], r["pairs"]) ==
              (p["slots"], x, y, p["distinct"]), "diagnostic demand")
        check(0 < r["edges"] <= r["events"] and 0 < r["seeks"] <= r["events"]
              and r["peak_bytes"] > 0 and r["rounds"] <= r["events"] <= 2 * r["rounds"],
              "diagnostic counters")
        if arm != "S":
            check(r["events"] == r["seeks"] == 2 * r["rounds"], "paired work")
        found[key] = r
    check(set(found) == set(product("PMS", queries(cases, 0))), "diagnostic coverage")
    return found


def observed_sessions(rows):
    check(len(rows) == 64, "session count")
    data = []
    for j, ((b, api, i, arm), r) in enumerate(zip(sessions(), rows, strict=True)):
        check((r["session"], r["block"], r["api"], r["position"], r["arm"]) ==
              (j, b, api, i, arm), "session assignment")
        check(r["exit"] == 0 and r["assigned"] == 474, "session failure")
        check(r["wall_ns"] > 0 and r["peak_bytes"] > 0 and
              all(isfinite(r[k]) and r[k] >= 0 for k in ("user_s", "system_s")), "resources")
        data.append(dict(block=b, api=api, arm=arm, position=i, session=r["wall_ns"],
                         user=r["user_s"], system=r["system_s"], peak=r["peak_bytes"]))
    return data


def calls(cases, sessions, rows):
    clocks, drops = {}, {}
    all_queries = [queries(cases, b) for b in range(8)]
    counts = Counter()
    for j, session in enumerate(sessions):
        api, b, arm = session["api"], session["block"], session["arm"]
        total = 0
        for repeat, ordinal in product(range(2), range(237)):
            r = next(rows, None)
            check(r is not None, "missing request")
            label = all_queries[b][ordinal]
            check((r["session"], r["pass"], r["ordinal"], r["query"]) ==
                  (j, repeat, ordinal, label), "request order")
            check(r["status"] == "ok" and r["rows"] == cases[label[2:]]["hits"], "result")
            ns, drop = r["query_ns"], r["drop_ns"]
            check(ns > 0 and drop >= 0 and (api == "ids" or drop == 0), "clock")
            key = api, b, arm, repeat, label
            clocks[key], drops[key] = ns, drop
            counts[api, arm] += 1
            total += ns + drop
        check(total <= session["session"], "clock outside session")
    check(next(rows, None) is None and len(clocks) == 30336 and set(counts.values()) == {3792},
          "request denominator")
    return clocks, drops


def load(rerun=None):
    folder = rerun or ROOT
    cases = panels()
    audited = {}
    if not rerun or (folder / "diagnostics.tsv").is_file():
        audited = diagnostics(cases, read("diagnostics.tsv", {"arm", "query"}, root=folder))
    session = observed_sessions(list(read("sessions.tsv", {"api", "arm"},
                                          {"user_s", "system_s"}, folder)))
    if not rerun or (folder / "launcher.tsv").is_file():
        outer = list(read("launcher.tsv", floats={"real_s", "user_s", "system_s"}, root=folder))
        check([r["session"] for r in outer] == list(range(64)), "launcher assignment")
        check(all(r["rss_bytes"] > 0 and r["real_s"] > 0 for r in outer), "launcher resources")
    name = "calls.tsv" if rerun and (folder / "calls.tsv").is_file() else "calls.tsv.gz"
    check(not (name == "calls.tsv" and (folder / "calls.tsv.gz").exists()), "ambiguous calls")
    clocks, drops = calls(cases, session, read(name, {"query", "status"}, root=folder))
    return cases, audited, session, clocks, drops
