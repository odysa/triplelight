"""Replay the frozen schedules, reference agreement and typed answer checks."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from equality import cases, expected, graph, requests
from prepare import ARCHIVE, CASES, CHECK, OX, check_queries, digest, require
from reference import ARQ
from runtime import options
from trial import FLAGS, PINS, POLICY, TIMEOUT, blocks


def event(stream, tag, **labels):
    item = next(stream, None)
    require(item and item["event"] == tag and all(item[k] == v for k, v in labels.items()),
            f"missing or displaced {tag}")
    return item


def finish(stream):
    event(stream, "complete")
    require(next(stream, None) is None, "extra rows")


def answer(record):
    ok = record["status"] == "ok"
    require(ok == ("answer" in record), "inconsistent status")
    if ok:
        require(record["bytes"] > 0 and len(record["body_sha256"]) == 64 and record["wall_ns"] > 0,
                "incomplete response")
        return record["answer"]
    return None


def check_page(page, full):
    keys = ("variables", "rows", "blank_nodes", "sha256")
    require(full["ordered"] and page["ordered"] and full["page"] == {k: page[k] for k in keys},
            "page differs from unsliced ordered answer")


def references(data):
    rows = iter(data["ref"])
    first = event(rows, "graph")
    source = first["graph"]
    require(source["upstream"]["sha256"] == ARCHIVE and source["triples"] > 0
            and set(source["upstream"]["queries"]) == {*CASES, CHECK}, "benchmark changed")
    check_queries(source["upstream"]["queries"])
    event(rows, "references", arq=ARQ, pyoxigraph=OX, timeout=8)
    expected_answers, witnesses, failures = {}, defaultdict(list), {}

    def accept(engine, q, result):
        require(result.get("ordered", True), f"unordered reference {q}")
        require(result == expected_answers.setdefault(q, result), f"reference disagreement {q}")
        witnesses[q].append(engine)

    for engine in ("arq", "ox"):
        actual = {}
        failures[engine] = {}
        for q in (*CASES, CHECK):
            record = event(rows, "attempt", phase="reference", engine=engine, query=q)
            result = answer(record)
            if result is None:
                failures[engine][q] = record["status"]
                continue
            actual[q] = result
            accept(engine, q, result)
        check_page(actual["q11"], actual[CHECK])
        event(rows, "worker", engine=engine)
    finish(rows)
    extra = data["relations"]
    require(extra["parser"] == OX and extra["ttl"] == source["ttl"]["sha256"]
            and set(extra["answers"]) == {"q4", "q5a", "q5b", "q6", "q7", "q12a"}, "wrong direct oracle")
    for q, result in extra["answers"].items():
        accept("relations", q, result)
    require(set(expected_answers) == {*CASES, CHECK}, "incomplete reference coverage")
    return expected_answers, dict(failures=failures, witnesses=witnesses,
                                  tie_excess=expected_answers["q2"]["tie_excess"],
                                  boundary_ties=expected_answers[CHECK]["boundary_ties"])


def verdict(record, expected_answer):
    result = answer(record)
    if result is None:
        return record["status"]
    if not result.get("ordered", True):
        return "wrong_order"
    return "verified" if result == expected_answer else "mismatch"


def policy():
    file = Path(__file__).with_name("policy.json")
    require(digest(file) == POLICY, "different preset")
    return json.loads(file.read_text())


def audit_panel(data, boolean, answers):
    stream = iter(data["ask" if boolean else "trial"])
    first = data["ref"][0]
    source = first["graph"]
    event(stream, "graph", graph=source, boot=first["boot"])
    limits = vars(options(source["triples"], TIMEOUT))
    if source["scale"] == 1_000_000:
        limits["scratch_limit"] = 64 << 20
    contract = event(stream, "contract", policy=policy(), policy_sha256=POLICY, limits=limits,
                     flags=FLAGS, rayon_threads=1, sample_ms=5)
    require({k: v["revision"] for k, v in contract["releases"].items()} == PINS, "revision changed")
    if boolean:
        require(contract == data["trial"][1], "ASK used different controls")
        probes = event(stream, "probes")["probes"]
        for name in PINS:
            require(probes[name]["revision"] == PINS[name] and
                    probes[name]["helper"] == digest(Path(__file__).with_name("ask.rs")), "ASK binary changed")
    attempts, builds, workers = [], [], []
    for block, name, modes, schedule in blocks(boolean):
        label = dict(block=block, engine=name)
        built = event(stream, "build", **label)
        require(set(built["files"]) == {"MANIFEST", "dictionary.unified", "spo", "pos", "pso", "osp"}
                and built["peak_sampled_allocated_bytes"] >= built["allocated_bytes"], "missing store evidence")
        builds.append(built)
        event(stream, "verify", **label)
        for mode in modes:
            for phase, q in schedule:
                row = event(stream, "attempt", mode=mode, phase=phase, query=q, **label)
                result = verdict(row, answers[q])
                if result == "verified":
                    require(row[mode + "_ns"] > 0, "missing latency")
                attempts.append(dict(row, verdict=result))
            worker = event(stream, "worker", mode=mode, **label)
            require(worker["starts"] == len(worker["segments"]), "missing worker segment")
            workers.append(worker)
        event(stream, "unchanged", **label)
    finish(stream)
    return attempts, builds, workers


def audit_fixture(rows, name, release=None, probe=None):
    stream = iter(rows)
    header = next(stream)
    ref = name == "ref"
    boolean = probe is not None
    if ref:
        require(header["subjects"]["arq"] == ARQ and header["subjects"]["pyoxigraph"] == OX, "wrong engine")
    else:
        require(header["subjects"] == release, "wrong executable")
        require(header["policy"] == (policy() if name == "system" else {"build": {}, "query": {}}),
                "wrong equality controls")
        require(header.get("ask") == probe, "wrong ASK helper")
    counts, discrepancies = Counter(), []
    for family, case in cases():
        lines = list(graph(case))
        source = ("\n".join(lines) + "\n").encode()
        require(next(stream) == dict(case=family, graph=sha256(source).hexdigest(), triples=len(lines)),
                "fixture differs")
        oracle = expected(family, case)
        subjects = [("arq", "ref"), ("ox", "ref")] if ref else (
            [(name, "ask")] if boolean else [(name, m) for m in ("ids", "owned", "http")])
        for engine, mode in subjects:
            for q, text in requests(family):
                if mode in ("ids", "owned") and q == "ask" or mode == "ask" and q != "ask":
                    continue
                row = next(stream)
                require((row["engine"], row["mode"], row["case"], row["query"], row["request"])
                        == (engine, mode, family, q, sha256(text.encode()).hexdigest()), "displaced fixture")
                result = verdict(row["result"], oracle[q])
                require((result == "verified") == row["matches"], "altered verification")
                counts[result] += 1
                if result != "verified":
                    discrepancies.append([engine, mode, family, q])
    require(next(stream, None) is None, "extra fixture")
    return dict(counts=dict(counts), discrepancies=discrepancies)


def audit_equality(data, panel):
    results = {}
    for label, rows in data.items():
        name = label.removesuffix("-ask")
        release = panel["trial"][1]["releases"].get(name)
        probe = panel["ask"][2]["probes"][name] if label.endswith("-ask") else None
        results[label] = audit_fixture(rows, name, release, probe)
    return results
