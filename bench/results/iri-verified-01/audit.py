"""Check route choices and physical work independently of answer grading."""
from collections import Counter
import re

import frames
from packet import DATA, classify, explain, labels, require, sections, table
from receipts import PLAN_FIELDS
from suite import sha
from tests import names_of

FIELDS = ("accepted declined considered selected fence_hits pulls frames projected decoded "
          "decoded_rows gathered emitted read_calls read_bytes bytes").split()
OPTIONS = {"span": "DecodeSpan", "decode": "Decode", "gather": "Gather"}
METRICS = ("assigned exact unsupported_graph explain_ok id_filter pos_seed merge cursor "
           "steps batches jumps proved skipped fence_plans fence_declined access_plans").split()


def physical(raw):
    marker = None
    rest = []
    for line in raw.splitlines(keepends=True):
        if line.startswith(b"physical subject-access "):
            parts = [s.split("=") for s in line.decode("ascii").split()[2:]]
            require(marker is None and [k for k, _ in parts] == ["method", *FIELDS], line)
            marker = dict(parts)
        else:
            rest.append(line)
    return classify(b"".join(rest)), marker


def routing(case, flags, evidence, stats):
    query, expected, meta = case
    route, access, method, fence = labels(evidence)
    if route != "-":
        seed = flags["TL_IRI_IN"]
        require(route == "ids" or route == "iri-in-" + seed, route)
        if route == "ids":
            stats["id_filter"] += 1
            event = evidence["iri-in"]
            require(0 <= int(event["rows"]) <= int(event["input"]), event)
        else:
            stats["pos_seed"] += 1
            tags = names_of(query, "t")
            known = set(tags) - {"missing", "nowhere"}
            count = meta.get("join", {}).get("seed_rows", len(expected["results"]["bindings"]))
            require(len(tags) <= 8 and count <= (8193 if "join" in meta else 20), route)
            require(evidence["iri-in"] == dict(route=route, objects=str(len(known)), rows=str(count)), route)
    driver = meta.get("join")
    if not driver:
        require(access == method == fence == "-", evidence)
        return False
    n = driver["seed_rows"]
    stats[access] += 1
    require(access in {"merge", "cursor"}, access)
    require(evidence["P"] == {"access": access, "in": str(n), "out": str(driver["matches"])}, evidence)
    direct = access == "merge" and n == driver["distinct_keys"] and n >= 4096
    step = flags.get("TL_MERGE_STEP", "-").capitalize() if direct else "-"
    require(method == step, (method, step))
    if step != "-":
        stats["steps"] += 1
        entry = evidence["merge-step"]
        require(0 <= int(entry["proved"]) <= int(entry["jumps"]), entry)
        require(step == "Checked" or entry["proved"] == "0", entry)
        for key in ("batches", "jumps", "proved", "skipped"):
            stats[key] += int(entry[key])
    if "TL_MERGE_SIP" in flags and access == "merge":
        declined = (n + 8191) // 8192
        stats["fence_plans"] += 1
        stats["fence_declined"] += declined
        require(evidence["merge-sip"] == dict(request="fence", outcome="declined", accepted="0",
                                              declined=str(declined), considered="0", skipped="0",
                                              loaded="0", fence_hits="0"), evidence)
    else:
        require(fence == "-", evidence)
    return direct


def controls():
    """Older plan witnesses for per-case comparison, without timing fields."""
    traces = {}
    parts = sections(DATA / "plans.txt")
    for row in table(DATA / "explain.tsv", PLAN_FIELDS):
        key = row["mode"], row["case"]
        plan = explain(parts, row["tree"], row["trace"], row["us"])
        require(key not in traces and sha(plan) == row["sha256"], key)
        traces[key] = classify(plan)
    return traces


def previous(traces, name, flags, direct):
    # Anchor each seed separately. Prior jump and fence arms used the ID filter.
    expected = traces[flags.get("TL_IRI_IN", "unset"), name].copy()
    sip = flags.get("TL_MERGE_SIP", "absent")
    step = flags.get("TL_MERGE_STEP", "absent")
    if sip != "absent" or step != "absent":
        control = traces[f"{sip}-{step}", name]
        if direct and step != "absent":
            expected["merge-step"] = control["merge-step"]
        if "merge-sip" in control:
            expected["merge-sip"] = control["merge-sip"]
    return expected


def tsv(rows):
    return "".join("\t".join(map(str, row)) + "\n" for row in rows)


def check(cases, records, modes, graph, grades):
    layout = frames.layout(graph)
    coverage = [["mode", *METRICS, *FIELDS]]
    detail = [["mode", "case", "method", *FIELDS]]
    traces = controls()
    for mode, flags in modes.items():
        stats = Counter(assigned=grades[mode]["assigned"], exact=grades[mode]["exact"],
                        unsupported_graph=grades[mode]["failed"])
        for name, case in sorted(cases.items()):
            raw = records[mode, name]
            stats["explain_ok"] += bool(raw)
            evidence, marker = physical(raw)
            direct = routing(case, flags, evidence, stats)
            require(evidence == previous(traces, name, flags, direct), (mode, name, evidence))
            option = flags.get("TL_SUBJECT_ACCESS") if direct else None
            if not option:
                require(marker is None, (mode, name))
                continue
            method = OPTIONS[option]
            query, _, meta = case
            width = len(set(re.findall(r"\?\w+", query))) + query.count("COUNT(")
            work = frames.model(layout, meta["join"], method, width)
            require(marker == dict(method=method, **{f: str(work[f]) for f in FIELDS}),
                    (mode, name, marker, work))
            stats["access_plans"] += 1
            stats.update(work)
            detail.append([mode, name, method, *[work[f] for f in FIELDS]])
        coverage.append([mode, *[stats[k] for k in METRICS + FIELDS]])
    require(len(detail) == 46 and len(records) == 666, "activation count")
    return {"coverage.tsv": tsv(coverage), "access.tsv": tsv(detail)}
