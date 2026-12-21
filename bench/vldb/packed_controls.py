#!/usr/bin/env python3
"""Replay carry, directory and read-planning ledgers, including all failures."""
import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

import packed_carry
import packed_fetch
import packed_multi
import packed_search
import packed_tail
from packed_report import summarize
from packed_search import digest, encoded, parse, require
from packed_matrix import compare, read_trial


BASE = "b1f468c80c3f12e5b6933bc8ef91cdd8adf28df7352c51cd083ad8cb283cadd8"
FILTER = ("13-sparse", "14-skew", "20-scattered", "21-clustered", "22-half", "23-reverse", "24-misses")
ARMS = ("main", "off", "adaptive-decoded", "adaptive-stream", "adaptive-full")
MODES = ("http", "ids", "owned")
METHODS = packed_search.METHODS
POLICIES = packed_fetch.POLICIES


@lru_cache(maxsize=2)
def oracle(kind):
    n = 262144
    if kind == "filter":
        queries = packed_tail.queries(True)
        answers = packed_tail.answers(n, True)
        suite = [(k, queries[k]) for k in FILTER]
        answers = {k: answers[k] for k in FILTER}
    else:
        suite, answers = packed_multi.suite(n, packed_tail.NS, packed_tail.node, packed_tail.NEEDLE_STRIDE)
    return dict(items=n, triples=1402467, answers=answers, needles=True), {
        k: digest(q.encode()) for k, q in suite}


def check_suite(doc, kind):
    expected, queries = oracle(kind)
    require(doc["manifest_sha256"] == BASE and doc["reference"] == expected and doc["query_sha256"] == queries,
            "different graph, query or oracle")
    require(doc["rayon_threads"] == "2" and doc["cache_mib"] == 6144 and doc["stats"] is True
            and doc["packed_source"] == "plain" and not doc["borrow"] and doc["bgp_seed"] is None
            and doc["cache_scope"] == "fresh process per suite", "different synthetic controls")
    schedule = [(mode, turn, arm) for mode in MODES for turn in range(2) for arm in ARMS[::1 if not turn else -1]]
    attempts = doc["attempts"]
    require([(a["mode"], a["turn"], a["arm"]) for a in attempts] == schedule, "incomplete process schedule")
    require(list(doc["diagnostics"]) == list(ARMS[2:]), "missing separate trace")
    for attempt in attempts:
        require(attempt["success"] and list(attempt["queries"]) == list(queries), "missing query")
        require(all(len(x["timed_ms"]) == 2 for x in attempt["queries"].values()), "wrong repeat count")
    # Keep two-pass regression flags by interface. The raw ledgers retain
    # all observations, including ties and reversals. No significance test.
    regressions = {}
    for record in summarize(doc, "main")["summaries"]:
        if record["arm"] == "main":
            continue
        key = record["mode"] + "." + record["arm"]
        require(record["paired_turns"] == [0, 1], "unmatched synthetic timings")
        if all(ratio > 1 for ratio in record["paired_latency_ratios"]):
            regressions.setdefault(key, []).append(record["query"])
    return regressions


def no_carry(before, after, proof):
    """Compare real-query physical events, with no credit for capped results."""
    configs, arms = [], []
    for doc, pair, multi in ((before, "fence", "feedback"), (after, "carry", "carry")):
        settings, outcomes = packed_search.real(doc, proof)
        require(settings.pop("filter_mode") == pair and settings.pop("multi") == multi, "wrong carry controls")
        configs.append(settings)
        arms.append(outcomes)
    require(configs[0] == configs[1] and list(arms[0]) == list(arms[1]), "confounded carry comparison")
    result = {}
    for arm, first in arms[0].items():
        second = arms[1][arm]
        require(list(first) == list(second), "different query order")
        totals, incomplete, changed, checks = Counter(), {}, [], {}
        for key in first:
            (old_status, old), (new_status, new) = first[key], second[key]
            if old_status != "ok" or new_status != "ok":
                incomplete[key] = [old_status, new_status]
                continue
            totals["completed"] += 1
            rename = {"multi.feedback": "multi.carry", "filter.fence": "filter.carry"}
            a, b = {rename.get(k, k): v for k, v in old.items()}, new.copy()
            former, now = a.pop("frames.visits", 0), b.pop("frames.visits", 0)
            direct = a.pop("frames.direct", 0) - b.pop("frames.direct", 0)
            saved = b.pop("frames.replays", 0)
            if a != b:
                changed.append(key)
                continue
            calls = a.get("multi.carry", 0) + a.get("filter.carry", 0)
            if not calls:
                require(former == now == direct == saved == 0, "unattached carries")
                continue
            require(former == now + saved and 0 <= direct <= saved and now <= a.get("frames.target", 0),
                    "invalid read reduction")
            row = dict(calls=calls, requested=former, checked=now, replays=saved, direct_saved=direct)
            totals.update(row)
            checks[key] = row
        result[arm] = dict(totals=totals, by_query=checks, incomplete=incomplete, changed_dispatch=changed)
    return result


def replay(root, reference):
    raw = reference.read_bytes()
    require(digest(raw) == packed_search.PROOF, "wrong independent reference")
    verified = parse(raw)
    proof = verified["cases"]
    baseline = (reference.parent / "wd-main/public.json").read_bytes()
    require(digest(baseline) == verified["dispatch_sha256"], "incorrect primary dispatch")
    primary_answers, _ = read_trial("main", parse(baseline))
    paired = {}
    hashes, originals, regressions, synthetic, wdb = {}, {}, {}, {}, {}
    candidates, primary = {}, {}

    def load(stage, name, kind=None):
        key = f"{stage}/{name}.json"
        data = (root / key).read_bytes()
        hashes[key] = digest(data)
        doc = parse(data)
        if kind:
            require(candidates.setdefault(stage, doc["binaries"]["candidate"]) == doc["binaries"]["candidate"]
                    and primary.setdefault("main", doc["binaries"]["main"]) == doc["binaries"]["main"],
                    "inconsistent release")
            originals[key] = digest((json.dumps(doc, indent=2) + "\n").encode())
            regressions[key] = check_suite(doc, kind)
        else:
            require(doc["arms"] == ["off", "stream", "full"] and list(doc["binaries"]) == ["http", "ids"]
                    and doc["binaries"]["http"] == candidates[stage]["triplelight"] and not doc["borrow"]
                    and doc["order"] == "off", "different WDBench controls")
            for arm, rows in doc["attempts"].items():
                mode = arm.split(".")[0]
                before = {k: primary_answers[mode + ".off"][k] for k in doc["shapes"]}
                after = {k: row[0] for k, row in zip(doc["shapes"], rows, strict=True)}
                paired[key + "/" + arm] = compare(before, after)
        return doc

    for kind, base in (("multi", "feedback"), ("filter", "fence")):
        old = [load("carry", f"{kind}-{m}", kind) for m in (base, "carry")]
        scans = [load("search", f"{kind}-{m}", kind) for m in ("control", *METHODS)]
        plans = [load("fetch", f"{kind}-{m}", kind) for m in POLICIES]
        flag = "multi" if kind == "multi" else "filter_mode"
        other = "filter_mode" if kind == "multi" else "multi"
        require(all(row[other] is None for row in [*old, *scans, *plans])
                and old[0][flag] == scans[0][flag] == base
                and old[1][flag] == scans[1][flag] == plans[0][flag] == "carry"
                and old[0]["search"] == scans[0]["search"] == "restart"
                and old[0]["fetch"] == scans[0]["fetch"] == "off"
                and plans[0]["search"] == "gallop", "unmatched synthetic controls")
        synthetic[kind] = dict(carry=packed_carry.compare(*old), repeat=packed_carry.compare(*scans[:2]),
                               search=packed_search.replay(scans[1:]),
                               fetch=packed_search.replay(plans, factor="fetch", methods=POLICIES,
                                                          measure=packed_fetch.analyze))
    scans = [load("search", "wd-" + m) for m in ("control", *METHODS)]
    plans = [load("fetch", "wd-" + m) for m in POLICIES]
    require(scans[0]["search"] == "restart" and scans[0]["fetch"] == "off"
            and plans[0]["search"] == "gallop" and plans[0]["multi"] == plans[0]["filter_mode"] == "carry",
            "different WDBench scan policies")
    wdb["carry"] = no_carry(scans[0], scans[1], proof)
    wdb["search"] = packed_search.replay(scans[1:], proof)
    wdb["fetch"] = packed_search.replay(plans, proof, factor="fetch", methods=POLICIES, measure=packed_fetch.analyze)
    issues = [f"{kind}/{policy}/{issue}" for kind, data in [*synthetic.items(), ("wdb", wdb)]
              for policy in ("search", "fetch") for issue in data[policy]["issues"]]
    issues.extend(f"wdb/carry/{arm}" for arm, values in wdb["carry"].items()
                  if values["changed_dispatch"] or any(a != b for a, b in values["incomplete"].values()))
    issues.extend(key for key, diff in paired.items() if diff["lost"] or diff["mismatch"])
    issues.extend(kind + "/repeated-carry" for kind, rows in synthetic.items()
                  if rows["carry"] != rows["repeat"])
    return dict(format="packed-controls-v1", files=hashes, original_synthetic_sha256=originals,
                baseline_sha256=digest(baseline), against_primary=paired,
                reference_sha256=packed_search.PROOF, synthetic=synthetic, wdbench=wdb,
                both_passes_slower_than_main=regressions, issues=issues)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = replay(args.root, args.reference)
    with args.output.open("xb") as handle:
        handle.write(encoded(result))
    if result["issues"]:
        raise SystemExit("unmatched controls recorded")
