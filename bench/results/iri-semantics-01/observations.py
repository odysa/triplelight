"""Check the finite discrepancies, route witnesses and reported denominators."""
from collections import Counter
import json
import re

import suite
from packet import CONFIG, DATA, DATASET, JENA, PLANNED, labels, require, table
from receipts import target
from tests import iri, lit, names_of, read_graph

DUPLICATES = {"in_eight", "in_nine", "in_project_bag", "merge_8193",
              "merge_nine", "merge_edges", "merge_slice"}
UNDEF = {"in_bound_values"}
OBSERVED = {"strict": DUPLICATES | UNDEF, "none": DUPLICATES | UNDEF,
            "noexpand": UNDEF, "noplace": DUPLICATES, "both": set()}


def compare_models(name, query, graph, alternative):
    """Two finite models for the eight outputs, no access to any engine plan."""
    kind, payload, small = graph
    tags = names_of(query, "t")
    if name in UNDEF:
        # Compare a joined filter with the erroneous loss of an unbound input before joining.
        raw = re.search(r"VALUES \(\?s \?t\) \{ (.*?) \}", query)[1]
        values = re.findall(r"\(x:(\w+) (?:x:(\w+)|UNDEF)\)", raw)
        require(len(values) == 5, "VALUES width")
        pairs = [(s, t) for subject, bound in values for s, t in small
                 if (not alternative or bound in tags) and s == subject
                 and bound in ("", t) and t in tags]
        return [dict(s=iri(s), t=iri(t)) for s, t in sorted(pairs)]

    require(len(set(tags)) < len(tags), "duplicated choice")
    # Real IN is a predicate. Compare it with emitting a copy for every equal list element.
    multiplicity = Counter(tags if alternative else set(tags))
    if name.startswith("in_"):
        rows = []
        for s, t in sorted(small):
            row = dict(s=iri(s)) if name == "in_project_bag" else dict(s=iri(s), t=iri(t))
            rows.extend([row] * multiplicity[t])
        return rows
    pairs = sorted((s, v) for tag, subjects in kind.items() if tag in multiplicity
                   for s in subjects for v in payload.get(s, []) for _ in range(multiplicity[tag]))
    if "COUNT(" in query:
        return [dict(matches=lit(len(pairs), "integer"), subjects=lit(len({s for s, _ in pairs}), "integer"),
                     objects=lit(len({v for _, v in pairs}), "integer"))]
    if "LIMIT" in query:
        limit, offset = map(int, re.search(r"LIMIT (\d+) OFFSET (\d+)", query).groups())
        pairs = pairs[offset:offset + limit]
    else:
        wanted = set(names_of(query, "v"))
        pairs = [(s, v) for s, v in pairs if v in wanted]
    return [dict(s=iri(s), v=iri(v)) for s, v in pairs]


def verify_answers(out, cases, answers):
    graph = read_graph()
    alternatives = {}
    for name in sorted(DUPLICATES | UNDEF):
        query, expected, _ = cases[name]
        logical = compare_models(name, query, graph, False)
        other = compare_models(name, query, graph, True)
        require(logical == expected["results"]["bindings"] and logical != other, name)
        alternatives[name] = other
    for (panel, mode, name), record in answers.items():
        expected = "exact"
        if panel == "cli" and mode != "ox" and name == "in_graph":
            expected = "unsupported_graph"
        if panel in ("initial", "variants") and name in OBSERVED[mode]:
            expected = "wrong_bag"
            actual = json.loads(target(out, panel, mode, name).read_bytes())
            fields, rows = suite.validate(actual)
            require(fields == set(cases[name][1]["head"]["vars"]) and rows == alternatives[name], name)
        require(record["status"] == expected, record)


def verify_plans(cases, plans):
    for (mode, case), (_, evidence) in plans.items():
        query, expected, meta = cases[case]
        route, access, method, fence = labels(evidence)
        flags = CONFIG[mode]
        if route != "-":
            seed = flags["TL_IRI_IN"]
            require(route == "ids" or route == "iri-in-" + seed, case)
        if route.startswith("iri-in-"):
            tags = names_of(query, "t")
            known = set(tags) - {"missing", "nowhere"}
            small_count = len(expected["results"]["bindings"])
            count = meta.get("join", {}).get("seed_rows", small_count)
            cap = 8193 if "join" in meta else 20
            require(len(tags) <= 8 and count <= cap, case)
            require(evidence["iri-in"] == {"route": route, "objects": str(len(known)),
                                           "rows": str(count)}, (mode, case, evidence))
        if "join" not in meta:
            require(access == method == fence == "-", case)
            continue
        driver = meta["join"]
        rows = driver["seed_rows"]
        require(access in ("merge", "cursor"), (mode, case, access))
        require(int(evidence["P"]["in"]) == rows and
                int(evidence["P"]["out"]) == driver["matches"], (mode, case))
        direct = access == "merge" and rows == driver["distinct_keys"] and rows >= 4096
        option = flags.get("TL_MERGE_STEP", "-").capitalize() if direct else "-"
        require(method == option, (mode, case, method, option))
        if method != "-":
            step = evidence["merge-step"]
            require(0 <= int(step["proved"]) <= int(step["jumps"]), (mode, case))
            require(method == "Checked" or step["proved"] == "0", (mode, case))
        if "TL_MERGE_SIP" in flags and access == "merge":
            sip = evidence["merge-sip"]
            require(fence == "declined" and sip["accepted"] == "0" and
                    int(sip["declined"]) == (rows + 8191) // 8192, (mode, case))
        else:
            require(fence == "-", (mode, case))


def summarize(answers, plans):
    header = ("panel mode assigned exact unsupported_graph wrong_bag explain_ok explain_unsupported "
              "id_filter pos_seed p_merge p_cursor jump_plans batches jumps proved skipped "
              "fence_plans morsels_accepted morsels_declined")
    rows = [header.split()]
    for panel, modes in (("cli", CONFIG), ("default", DATASET), ("populated", DATASET),
                         ("initial", ("strict",)), ("variants", JENA)):
        for mode in modes:
            outcomes = Counter(item["status"] for (p, m, _), item in answers.items()
                               if p == panel and m == mode)
            cells = [panel, mode, outcomes.total(), outcomes["exact"],
                     outcomes["unsupported_graph"], outcomes["wrong_bag"]]
            stats = Counter()
            if panel != "cli" or mode not in PLANNED:
                rows.append(cells + ["-"] * (len(rows[0]) - len(cells)))
                continue
            for (m, _), (raw, witness) in plans.items():
                if m != mode:
                    continue
                route, access, method, fence = labels(witness)
                stats["explain_ok" if raw["status"] == "ok" else "explain_unsupported"] += 1
                stats["id_filter"] += route == "ids"
                stats["pos_seed"] += route.startswith("iri-in-")
                stats["p_merge"] += access == "merge"
                stats["p_cursor"] += access == "cursor"
                if method != "-":
                    stats["jump_plans"] += 1
                    for field in ("batches", "jumps", "proved", "skipped"):
                        stats[field] += int(witness["merge-step"][field])
                if fence != "-":
                    stats["fence_plans"] += 1
                    for state in ("accepted", "declined"):
                        stats["morsels_" + state] += int(witness["merge-sip"][state])
            rows.append(cells + [stats[key] for key in rows[0][len(cells):]])
    return "".join("\t".join(map(str, row)) + "\n" for row in rows)


def verify_manifest(cases):
    entries = table(DATA / "cases.tsv", "case query_sha256 oracle_sha256 rows purpose")
    for item, (name, (query, expected, info)) in zip(entries, cases.items(), strict=True):
        require(item == dict(case=name, query_sha256=suite.sha(query.encode("ascii")),
                             oracle_sha256=suite.sha(suite.encoded(expected)),
                             rows=str(len(expected["results"]["bindings"])), purpose=info["purpose"]),
                name)


def verify(out, cases, answers, plans):
    verify_manifest(cases)
    verify_answers(out, cases, answers)
    verify_plans(cases, plans)
    summary = summarize(answers, plans)
    require(summary.encode("ascii") == (DATA / "coverage.tsv").read_bytes(), "coverage")
