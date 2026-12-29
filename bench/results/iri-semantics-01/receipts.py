"""Restore response and EXPLAIN bytes, then rebuild the source receipt commitments."""
import json

import suite
from packet import (CONFIG, DATA, DATASET, DRIVERS, JENA, PLANNED, ROOT, SEALS,
                    classify, dataset_target, explain, labels, require, response, sections, table)

SELECT_FIELDS = "panel mode case rc status bytes sha256 answer stderr_sha256"
PLAN_FIELDS = "mode case rc status iri p_access jump fence bytes sha256 stderr_sha256 tree trace us"
JAVA_WARNINGS = ("SLF4J(W): No SLF4J providers were found.\n"
                 "SLF4J(W): Defaulting to no-operation (NOP) logger implementation\n"
                 "SLF4J(W): See https://www.slf4j.org/codes.html#noProviders for further details.\n")
JAVA_CLASSES = {
    "UnionJena$Warnings.class": "6d5cd1d09ed3a5a1409b285c1c6f77021a67234e55b06082d9e26cf726d5a500",
    "UnionJena.class": "90ce0d8d328773688a5a2f24db73bd929290778a500c05b9f3333dc863d9dd72",
}


def line(obj):
    return (json.dumps(obj, sort_keys=True) + "\n").encode("ascii")


def check_seal(panel, hashes, ordering=None):
    names = sorted(hashes) if ordering is None else ordering
    require(set(names) == set(hashes) and len(names) == len(hashes), panel)
    rows = "".join(f"{hashes[name]}  {name}\n" for name in names)
    require(suite.sha(rows.encode("ascii")) == SEALS[panel], f"{panel} receipt commitment")


def assign(cases):
    for arm in CONFIG:
        for case in sorted(cases):
            yield "cli", arm, case
    for panel, modes in (("initial", ("strict",)), ("variants", JENA)):
        for arm in modes:
            for case in sorted(cases):
                yield panel, arm, case
    for graph in ("default", "populated"):
        for arm in DATASET:
            yield graph, arm, "in_graph"


def check_payload(record, raw):
    require(suite.sha(raw) == record["sha256"] and len(raw) == int(record["bytes"]), record)


def write(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)


def target(out, panel, mode, case):
    if panel == "cli":
        return out / panel / mode / "answer" / (case + ".json")
    if panel in {"initial", "variants"}:
        return out / panel / mode / (case + ".json")
    return out / "dataset" / f"{panel}-{mode}.json"


def restore_answers(out, cases):
    answers = json.loads((DATA / "answers.json").read_text(), object_pairs_hook=suite.unique)
    records, used = {}, set()
    rows = table(DATA / "select.tsv", SELECT_FIELDS)
    for expected_key, item in zip(assign(cases), rows, strict=True):
        panel, mode, case = expected_key
        require((item["panel"], item["mode"], item["case"]) == expected_key, item)
        doc = None
        if item["answer"] != "-":
            used.add(item["answer"])
            doc = answers[item["answer"]]
        raw = response(panel, mode, doc)
        check_payload(item, raw)
        if not raw:
            require(panel == "cli" and mode != "ox" and case == "in_graph"
                    and item["rc"] == "1" and item["status"] == "unsupported_graph", item)
        else:
            observed = json.loads(raw, object_pairs_hook=suite.unique)
            expected = (dataset_target(cases, panel) if panel in {"default", "populated"}
                        else cases[case][1])
            grade = suite.compare(expected, observed)
            require(item["rc"] == "0" and item["status"] == grade["status"], item)
        if panel in ("initial", "variants"):
            require(item["stderr_sha256"] == "-", item)
        write(target(out, *expected_key), raw)
        records[expected_key] = item
    require(set(answers) == used, "unused answer")
    return records


def restore_plans(out, cases, answers):
    parts = sections(DATA / "plans.txt")
    rows = table(DATA / "explain.tsv", PLAN_FIELDS)
    expected = ((m, c) for m in PLANNED for c in sorted(cases))
    records, used = {}, set()
    for (mode, case), item in zip(expected, rows, strict=True):
        require((item["mode"], item["case"]) == (mode, case), item)
        raw = explain(parts, item["tree"], item["trace"], item["us"])
        check_payload(item, raw)
        if raw:
            require(item["status"] == "ok" and item["rc"] == "0", item)
            used.update([item["tree"], item["trace"]])
        else:
            require(item["status"] == "unsupported_graph" and item["rc"] == "1"
                    and case == "in_graph", item)
        require(answers["cli", mode, case]["rc"] == item["rc"], item)
        witnesses = classify(raw)
        require(labels(witnesses) == tuple(item[k] for k in ("iri", "p_access", "jump", "fence")), item)
        write(out / "cli" / mode / (case + ".plan"), raw)
        records[mode, case] = item, witnesses
    require(used == set(parts), "unreferenced plan section")
    return records


def grade_hashes(folder, prefix, cases, summary):
    grade = suite.grade(cases, folder)
    require(not grade["unassigned_json"], folder)
    result, rc = line(dict(grade, fixture=summary)), int(grade["failed"] != 0)
    return {prefix + version + suffix: suite.sha(data)
            for version in ("3.12", "3.14")
            for suffix, data in ((".err", b""), (".grade", result), (".rc", f"{rc}\n".encode()))}


def cli(out, cases, summary, answers, plans):
    # The captured Python drivers each ended with an additional empty line.
    hashes = {"run.py": suite.sha((DRIVERS / "cli.py").read_bytes() + b"\n")}
    for mode, options in CONFIG.items():
        prefix = mode + "/"
        reports = []
        for case in sorted(cases):
            ans = answers["cli", mode, case]
            hashes[prefix + f"answer/{case}.json"] = ans["sha256"]
            hashes[prefix + case + ".query.err"] = ans["stderr_sha256"]
            entry = {"case": case, "options": options, "binary": "oxigraph" if mode == "ox" else "triplelight",
                     "query": [int(ans["rc"]), ans["sha256"], int(ans["bytes"])]}
            if mode in PLANNED:
                plan, _ = plans[mode, case]
                hashes[prefix + case + ".plan"] = plan["sha256"]
                hashes[prefix + case + ".explain.err"] = plan["stderr_sha256"]
                entry["plan"] = [int(plan["rc"]), plan["sha256"], int(plan["bytes"])]
            reports.append(line(entry))
        hashes[prefix + "results.jsonl"] = suite.sha(b"".join(reports))
        hashes.update(grade_hashes(out / "cli" / mode / "answer", prefix, cases, summary))
    require(len(hashes) == 1868, "CLI file count")
    check_seal("cli", hashes)


def java_sources():
    full = (DRIVERS / "UnionJena.java").read_bytes()
    start = full.index(b"        String treatment =")
    end = full.index(b"        var engine =", start)
    return full[:start] + full[end:], full


def arq(out, cases, summary, answers, panel):
    initial, variants = java_sources()
    if panel == "initial":
        modes = ("strict",)
        hashes = {
            "runtime.sha256": suite.file_sha(DRIVERS / "runtime.sha256"),
            "suite.py": suite.file_sha(ROOT / "suite.py"),
            "UnionJena.java": suite.sha(initial),
            "fixture.check": suite.sha(line(summary)),
        }
    else:
        modes = JENA
        hashes = dict(JAVA_CLASSES)
        hashes.update({"UnionJena.java": suite.sha(variants),
                       "compile.err": suite.sha(b""), "compile.out": suite.sha(b"")})
    graph = summary["graph"]
    for mode in modes:
        log = [] if panel == "initial" else ["treatment\t" + mode]
        log.extend(["engine\t5.4.0\t21\t1\ttrue", f"graph\t{graph['sha256']}\t{graph['triples']}\t0"])
        for case in sorted(cases):
            item = answers[panel, mode, case]
            hashes[mode + "/" + case + ".json"] = item["sha256"]
            qsha = suite.sha(cases[case][0].encode("ascii"))
            log.append(f"query\t{case}\t{qsha}\tok\t{item['sha256']}\t{item['bytes']}\t-")
        log.append("end\t0")
        hashes[mode + ".out"] = suite.sha(("\n".join(log) + "\n").encode("ascii"))
        hashes[mode + ".err"] = suite.sha(JAVA_WARNINGS.encode("ascii"))
        hashes[mode + ".rc"] = suite.sha(b"0\n")
        hashes.update(grade_hashes(out / panel / mode, mode + ".", cases, summary))
    if panel == "initial":
        lead = ["runtime.sha256", "suite.py", "UnionJena.java", "fixture.check"]
        ordering = lead + sorted(set(hashes) - set(lead))
    else:
        ordering = sorted(hashes, key=lambda k: ("/" in k, k))
    check_seal(panel, hashes, ordering)


def dataset(out, answers):
    graph = (out / "fixture" / "graph.nt").read_bytes()
    named = "".join("".join(f"<{suite.NS}{part}> " for part in ("answer", "small", obj, "A"))
                    + ".\n" for obj in "BAAQ").encode("ascii")
    hashes = {"dataset.py": suite.sha((DRIVERS / "dataset.py").read_bytes() + b"\n"),
              "default.nq": suite.sha(graph), "populated.nq": suite.sha(graph + named)}
    ledger = []
    for source in ("default", "populated"):
        for mode in DATASET:
            item = answers[source, mode, "in_graph"]
            name = source + "-" + mode
            hashes[name + ".json"] = item["sha256"]
            hashes[name + ".err"] = item["stderr_sha256"]
            ledger.append(f"{name} {item['rc']} {item['status'] == 'exact'}\n")
    hashes["dataset.out"] = suite.sha("".join(ledger).encode("ascii"))
    check_seal("dataset", hashes)


def input_receipt():
    receipt = DATA / "input.sha256"
    require(suite.file_sha(receipt) == SEALS["input"], "input receipt")
    items = dict(line.split("  ", 1)[::-1] for line in receipt.read_text().splitlines())
    for name in ("oxide.version", "verify.out"):
        require(suite.file_sha(DATA / name) == items[name], name)
    count = {"type": "literal", "value": "99004", "datatype": suite.XSD + "integer"}
    counts = suite.answer("n", [(count,)])
    for tool, file in (("stock", "trange.json"), ("ox", "orange.json")):
        require(suite.sha(response("cli", tool, counts)) == items[file], file)


def restore(out, cases, summary):
    input_receipt()
    answers = restore_answers(out, cases)
    plans = restore_plans(out, cases, answers)
    cli(out, cases, summary, answers, plans)
    dataset(out, answers)
    for panel in ("initial", "variants"):
        arq(out, cases, summary, answers, panel)
    return answers, plans
