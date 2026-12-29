"""Reconstruct every assignment and score each distinct typed answer against both strict runs."""

from collections import Counter
from math import isclose
import json

from pack import HERE, JUDGE, digest, manifest, require, wire


def bodies(b):
    root = b.root / "path-union-probes-01/EM"
    record = json.loads((root / "record.json").read_bytes())
    data = b.c.ref.archive(root / "readings.json.xz", record["readings"])
    table = {h: s.encode() for h, s in data["bodies"].items()}
    require(all(digest(raw) == k for k, raw in table.items()), "body catalog")
    return table


def plans(b, cases):
    p = b.p
    calibration = b.pins["calibration"]
    kit = p.manifest()
    require(calibration["abi"] == p.VERSION and digest(wire(kit)) == calibration["kit"], "calibration")
    prepared = {}
    for profile, (arms, memory, blocks, assigned) in p.PROFILE.items():
        plan = calibration["profiles"][profile]
        fixture = b.c.profiles[profile]["mapped" if profile == "nested" else "direct"]
        require(all(plan[k] == fixture[k] for k in ("graph", "cases", "triples", "bytes"))
                and (plan["graph"], plan["cases"]) == p.PINS[profile], "graph or cases")
        require(digest(wire(cases[profile])) == plan["cases"] and fixture["queries"] ==
                {q: digest(x["query"].encode()) for q, x in cases[profile].items()}, "strict queries")
        jobs = p.schedule(cases[profile], arms, blocks)
        require(digest(wire(jobs)) == plan["schedule"] and
                sum(1 for job in jobs for _ in p.calls(job)) == assigned == plan["assigned"], "schedule")
        config = dict(memory_mib=memory, blocks=blocks, cache_mib=32, threads=1, timeout=10)
        programs = {api: dict(path=prog, sha=b.pins["binaries"][api]) for api, prog in p.APIS.items()}
        prepared[profile] = dict(arms=arms, profile=profile, schedule=jobs, config=config, assigned=assigned,
                                 binaries=programs, kit=kit, version=p.VERSION, rows=p.ROWS, bytes=p.BYTES,
                                 graph=plan["graph"], cases=plan["cases"], triples=plan["triples"])
        require(digest(wire(prepared[profile])) == b.pins["portable"][profile], "portable plan")
    return prepared


def agree(saved, replayed):
    """Only libm-derived estimates may differ by a few units of floating precision."""
    if type(saved) is float:
        require(type(replayed) is float and isclose(saved, replayed, rel_tol=8e-15, abs_tol=2e-16),
                "floating estimate")
    elif type(saved) is dict:
        require(saved.keys() == replayed.keys(), "report fields")
        for k, value in saved.items():
            agree(value, replayed[k])
    elif type(saved) is list:
        for a, x in zip(saved, replayed, strict=True):
            agree(a, x)
    else:
        require(type(saved) is type(replayed) and saved == replayed, "report value")


def answer(b, profile, case, raw):
    entry = b.c.book[profile][case]
    ref = b.c.ref
    actual = ref.terms(profile, raw, mapped=True)
    result = ref.verdict(entry, actual)
    require(result["semantic"] and result["registered"], "native mismatch")
    if profile == "stress":
        require(b.long[case] == actual and (entry["jena"] is None or entry["jena"] == actual),
                "pressure mismatch")
    else:
        require(result["jena_status"] == "ok", "external evidence missing")
    if entry["mode"] == "ordered":
        require(result["same_jena_order"] or entry["jena"] is None, "ordered result")
        tag = "sequence"
    elif result["same_jena_bag"]:
        tag = "same_bag"
    else:
        require(entry["mode"] == "slice", "illegal bag change")
        tag = "legal_other_subset"
    variant = "extra" if entry["jena"] is None else "initial"
    return tag, len(actual), variant


def responses(b, sessions, raw):
    cards, extra, cache = {}, Counter(), {}
    for profile, jobs in sessions.items():
        count = Counter()
        by_name = {}
        for job in jobs:
            api = job["api"]
            for call in job["calls"]:
                name, record, h = call["case"], call["record"], call["body"]
                if record["status"] != "ok":
                    require(profile == "stress" and record["status"] == "memory_limit"
                            and call["phase"] == "diagnostic" and h is None, "unreported failure")
                    count["memory_limit"] += 1
                    continue
                key = profile, name, h
                if key not in cache:
                    cache[key] = answer(b, profile, name, raw[h])
                label, n, kind = cache[key]
                if api == "ids":
                    require(type(record["id_rows"]) is int and record["id_rows"] == n, "ID row count")
                require(by_name.setdefault(name, label) == label, "classification drift")
                count[("rust" if api == "ids" else "http") + "_" + label] += 1
                extra[kind] += 1
        require(set(by_name) == b.c.book[profile].keys(), "case population")
        cards[profile] = dict(calls=count, planned=len(by_name), reference=Counter(by_name.values()))
    payload = wire(cards)
    require(payload == (HERE / "arq.json").read_bytes() and
            digest(manifest({"factorial415-" + v + ".json": payload for v in ("3.12", "3.14")})) == JUDGE,
            "ARQ receipts")
    return extra


def recover(b, cases, schedule, raw, label, window):
    pins = b.pins["windows"][label]
    receipt, report = window["acquisition"], window["report"]
    require(digest(wire(receipt)) == pins["receipt"] and digest(wire(report)) == pins["report"]
            and receipt["seal"] == pins["seal"] and receipt["status"] == {k: 0 for k in b.p.PROFILE},
            "archived result")
    sessions = window["sessions"]
    require(set(sessions) == receipt["captures"].keys() == b.p.PROFILE.keys(), "profiles")
    results, used, end = {}, set(), -1
    for name in b.p.PROFILE:
        results[name], end = b.replay.profile(schedule[name], cases[name], sessions[name], raw, used,
                                               end, b.pins["plans"][name])
    require(used == raw.keys(), "response inventory")
    totals = sum((Counter(r["coverage"]) for r in results.values()), Counter())
    coverage = {k: totals[k] for k in ("assigned", "attempted", "correct", "failed", "unverified", "blocked")}
    require(list(coverage.values()) == [7572, 7572, 7562, 10, 0, 0], "complete custody")
    agree(report, dict(results=results, valid=True, receipt=pins["receipt"], seal=pins["seal"],
                       coverage=coverage))
    return responses(b, sessions, raw)
