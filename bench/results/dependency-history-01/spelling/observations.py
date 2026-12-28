"""Read numeric observations and independently reconstruct the assignment."""

from collections import defaultdict
import csv
import gzip
import json
from hashlib import sha256
from itertools import pairwise, product
from math import isfinite
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APIS = ("ids", "http")
ARMS = "NFRHBPMS"
FORMS = "vwtiuz"
# Candidate panels, active panels, assigned slots, positive slots, indirect positives.
FAMILIES = {"review": (58, 37, 1388, 739, 494), "monitor": (29, 28, 1271, 782, 594),
            "alternate": (58, 14, 26, 20, 20)}
PAIRINGS = ("ti", "uz", "vw")
BLOCKS = range(8)
COUNTERS = "rows sources targets pairs events seeks edges rounds peak_bytes".split()
PINS = json.loads((ROOT / "binding.json").read_bytes())
HEADERS = {
    "calls.tsv": "api block arm pass case ns",
    "panels.tsv": "case family transition action state slots sources targets distinct hits indirect",
    "sessions.tsv": "session block api position arm exit assigned wall_ns peak_bytes user_s system_s",
    "checks.tsv": "session pass ordinal status rows drop_ns",
    "diagnostics.tsv": "arm query " + " ".join(COUNTERS),
    "launcher.tsv": ("session real_s user_s system_s rss_bytes avg_shared avg_data avg_stack "
                     "page_reclaims page_faults swaps block_input block_output messages_sent "
                     "messages_received signals voluntary_switches involuntary_switches "
                     "instructions cycles peak_footprint_bytes"),
}


def digest(data):
    return sha256(data).hexdigest()


def lines(values):
    return digest("".join(f"{x}\n" for x in values).encode("ascii"))


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(name, text=(), floats=(), root=ROOT):
    path = root / name
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="ascii") as f:
        rows = csv.reader(f, delimiter="\t")
        header = next(rows)
        check(header == HEADERS[name.removesuffix(".gz")].split(), f"wrong header {name}")
        for row in rows:
            yield {k: v if k in text else float(v) if k in floats else int(v)
                   for k, v in zip(header, row, strict=True)}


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
    square = ["".join(ARMS[(k + d) % 8] for d in (0, 1, -1, 2, -2, 3, -3, 4))
              for k in (0, 1, 2, 3, 7, 6, 5, 4)]
    check(len({edge for row in square for edge in pairwise(row)}) == 56, "Williams balance")
    check([row[::-1] for row in square[:4]] == square[4:][::-1], "opposed rows")
    for block, row in enumerate(square):
        for api in APIS if block % 2 == 0 else APIS[::-1]:
            for i, arm in enumerate(row if api == "ids" else row[::-1]):
                yield block, api, i, arm


def orders(cases):
    names = [f"{f}-{k}" for f in FORMS for k, p in cases.items() if p["slots"]]
    pins = PINS["workload"]
    check(len(names) == pins["queries"] == 474, "query count")
    check(lines(f"{b}-{api}-{arm}" for b, api, _, arm in sessions()) == pins["sessions_sha256"],
          "session identity")
    result = []
    for b in BLOCKS:
        prefix = f"order-twin-184|{min(b, 7 - b)}|"
        row = sorted(names, key=lambda k: sha256((prefix + k).encode("ascii")).digest(),
                     reverse=b >= 4)
        check(lines(row) == pins["order_sha256"][b], "query assignment")
        check(sum(cases[k[2:]]["hits"] for k in row) == pins["rows"] == 9246, "expected rows")
        result.append(row)
    return result


def diagnostics(cases, names, rows):
    found = {}
    for r in rows:
        name, arm = r["query"], r["arm"]
        key = arm + "-" + name
        check(arm in tuple(ARMS[1:]) and key not in found, "diagnostic key")
        p = cases[name[2:]]
        x, y = p["sources"], p["targets"]
        if name[0] in "wiz":
            x, y = y, x
        check((r["rows"], r["sources"], r["targets"], r["pairs"]) ==
              (p["slots"], x, y, p["distinct"]), "diagnostic demand")
        check(0 < r["edges"] <= r["events"] and 0 < r["seeks"] <= r["events"]
              and r["peak_bytes"] > 0 and r["rounds"] <= r["events"] <= 2 * r["rounds"],
              "work counters")
        if arm != "S":
            check(r["events"] == r["seeks"] == (1 if arm in "FRH" else 2) * r["rounds"],
                  "work accounting")
        found[key] = {k: r[k] for k in COUNTERS}
    check(set(found) == {f"{a}-{k}" for a, k in product(ARMS[1:], names)}, "counter coverage")
    encoded = json.dumps(found, separators=(",", ":"), sort_keys=True).encode("ascii")
    check(digest(encoded) == PINS["diagnostics"], "counter identity")
    return found


def siblings(folder, cases, counters):
    for child in ("generator", "first"):
        for name, pin in PINS[child].items():
            check(digest((folder / child / name).read_bytes()) == pin, f"{child}/{name}")
    check((ROOT / "panels.tsv").read_bytes() == (folder / "first/panels.tsv").read_bytes(),
          "panel identity")
    identity = json.loads((folder / "methods/identity.json").read_bytes())
    check(identity["spelling"] == PINS["workload"] and
          identity["diagnostics"]["spelling"] == PINS["diagnostics"], "acquisition identity")
    overlap = list(read("diagnostics.tsv", {"arm", "query"}, root=folder / "first"))
    check(len(overlap) == 711, "overlap count")
    for r in overlap:
        check({k: r[k] for k in COUNTERS} == counters[r["arm"] + "-" + r["query"]],
              "diagnostic overlap")
    with (folder / "generator/arq.tsv").open(encoding="ascii") as f:
        reference = []
        for r in csv.DictReader(f, delimiter="\t"):
            n = 0 if r["positions"] == "-" else len(r["positions"].split(","))
            check(n == cases[r["case"]]["hits"], "reference support")
            check(r["t_sha256"] == r["i_sha256"], "ticket reference")
            for form in FORMS:
                key = form + "-" + r["case"]
                expected = r["v_sha256"] if form in "vw" else r["t_sha256"]
                reference.append(f"{key}\t{n}\t{expected}")
    check(lines(sorted(reference)) == PINS["workload"]["typed_sha256"], "typed identity")


def observed_sessions(rows):
    check(len(rows) == 128, "session count")
    data = []
    for j, ((b, api, i, arm), r) in enumerate(zip(sessions(), rows, strict=True)):
        check((r["session"], r["block"], r["api"], r["position"], r["arm"]) ==
              (j, b, api, i, arm), "session assignment")
        check(r["exit"] == 0 and r["assigned"] == 948, "session failure")
        check(r["wall_ns"] > 0 and r["peak_bytes"] > 0 and
              all(isfinite(r[k]) and r[k] >= 0 for k in ("user_s", "system_s")), "resources")
        data.append(dict(block=b, api=api, arm=arm, position=i, session=r["wall_ns"],
                         user=r["user_s"], system=r["system_s"], peak=r["peak_bytes"]))
    return data


def calls(cases, order, session, samples, checks):
    clocks = defaultdict(lambda: [None] * 8)
    for j, s in enumerate(session):
        api, b, arm = s["api"], s["block"], s["arm"]
        total = 0
        for repeat, ordinal in product(range(2), range(474)):
            r = next(samples, None)
            check(r is not None, "missing sample")
            name = order[b][ordinal]
            check((r["api"], r["block"], r["arm"], r["pass"], r["case"]) ==
                  (api, b, arm, repeat, name), "sample order")
            ns = r["ns"]
            check(ns > 0, "query clock")
            total += ns
            if checks is not None:
                entry = next(checks, None)
                check(entry is not None and (entry["session"], entry["pass"], entry["ordinal"]) ==
                      (j, repeat, ordinal), "verification order")
                check(entry["status"] == "ok" and entry["rows"] == cases[name[2:]]["hits"],
                      "answer status or row count")
                drop = entry["drop_ns"]
                check(drop >= 0 and (api == "ids" or drop == 0), "drop clock")
                total += drop
            panel = clocks[api, arm, repeat, name]
            check(panel[b] is None, "duplicate clock")
            panel[b] = ns
        check(total <= s["session"], "session clock")
    check(next(samples, None) is None and (checks is None or next(checks, None) is None),
          "trailing sample")
    check(len(clocks) == 15168 and all(None not in r for r in clocks.values()), "coverage")
    return dict(clocks)


def load(rerun=None):
    folder = rerun or ROOT
    cases = panels()
    order = orders(cases)
    counters = diagnostics(cases, order[0],
                           read("diagnostics.tsv", {"arm", "query"}, root=folder))
    session = observed_sessions(list(read("sessions.tsv", {"api", "arm"},
                                          {"user_s", "system_s"}, folder)))
    portable = False
    if rerun:
        profile = json.loads((folder / "profile.json").read_bytes())
        portable = profile["portable"]
        check(type(portable) is bool and profile["platform"] in ("darwin", "linux"),
              "acquisition profile")
        check(portable or profile["platform"] == "darwin", "Darwin profile")
    if not portable:
        outer = list(read("launcher.tsv", floats={"real_s", "user_s", "system_s"}, root=folder))
        check([r["session"] for r in outer] == list(range(128)), "launcher assignment")
        check(all(r["rss_bytes"] > 0 and r["real_s"] > 0 for r in outer), "launcher resources")
    samples = read("calls.tsv" if rerun else "calls.tsv.gz", {"api", "arm", "case"}, root=folder)
    checks = None if rerun else read("checks.tsv.gz", {"status"})
    clocks = calls(cases, order, session, samples, checks)
    return cases, counters, session, clocks, portable
