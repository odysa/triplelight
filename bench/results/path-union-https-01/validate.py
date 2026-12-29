"""Reconstruct the registered reports, then independently score all successful native bodies."""

from collections import Counter
import itertools
import json
import runpy

from binding_io import digest, portable, require


def restore_report(b, meta, data):
    p = b.p
    receipt = data["acquisition"]
    require(receipt["seal"] == meta["seal"] and receipt["status"] == {k: 0 for k in p.PROFILE},
            "acquisition verdict")
    require(set(data["sessions"]) == meta["profiles"].keys() == receipt["captures"].keys()
            == p.PROFILE.keys() and meta["version"] == p.VERSION, "campaign profiles")
    bins = portable(p, meta["binaries"])
    bodies = {h: content.encode() for h, content in data["bodies"].items()}
    require(all(digest(value) == h for h, value in bodies.items()), "response digest")
    used, results = set(), {}
    previous = -1
    for label in p.PROFILE:
        plan, graph, cases = p.experiment(label, bins)
        spec = meta["profiles"][label]
        mode = "mapped" if label == b.plan["profile"] else "direct"
        reference = b.arq[label][mode]
        require(len(graph) == reference["bytes"] and plan["assigned"] == b.plan["assigned"][label]
                and digest(p.wire(plan["schedule"])) == b.plan["schedule"][label]
                and digest(p.wire(plan)) == spec["portable"], "assignment drift")
        require(all(spec[k] == plan[k] for k in ("graph", "cases", "triples"))
                and reference["queries"] == {k: digest(v["query"].encode()) for k, v in cases.items()},
                "graph or strict query bytes")
        del graph
        results[label], previous = b.replay.profile(
            plan, cases, data["sessions"][label], bodies, used, previous, spec["plan"])
    require(used == bodies.keys(), "unused response")
    computed = dict(seal=meta["seal"], receipt=meta["receipt"], valid=True, results=results)
    b.replay.agree(data["report"], computed)
    return computed


def jena_bodies(b, lookup):
    """Recover exact strict SRJ hashes, including incomplete bytes on timeout."""
    folder = b.packets["strict-01"]
    saved = b.reference.archive(folder / "receipts.json.xz",
                                "7ed28bd949216826d350f4671ff577bfd49eb668c7a164bf37e80077c43ee675")
    ledger = {}
    for profile, name, h in lookup:
        translated = profile == b.plan["profile"]
        run = profile + ("02" if translated else "01")
        packet = saved[run]
        status = lookup[profile, name, h]["jena_status"]
        body = packet["payload"]["bodies/" + name + ".srj"].encode()
        query = b.arq[profile]["mapped" if translated else "direct"]["queries"][name]
        fields = next(row.split("\t") for row in packet["payload"]["ledger.tsv"].splitlines()
                      if row.startswith("query\t" + name + "\t"))
        require(fields[2:6] == [query, status, digest(body), str(len(body))], "strict ledger mismatch")
        if status == "ok":
            result = b.reference.compare(profile, name, body, mapped=True)
            require(result["semantic"] and result["same_jena_order"], "reference SRJ changed")
        ledger[profile, name] = run, status, digest(body)
    return ledger


def strict_checks(b, data):
    """Check each distinct body per query once. Recheck every call's embedded row count."""
    ledger, lookup, stats = {}, {}, {}
    for profile, sessions in data["sessions"].items():
        for job in sessions:
            api = job["api"]
            counts = stats.setdefault(profile, {}).setdefault(api, Counter())
            for call in job["calls"]:
                case, rec, h = call["case"], call["record"], call["body"]
                counts["assigned"] += 1
                if rec["status"] != "ok":
                    require(profile == "stress" and rec["status"] == "memory_limit" and h is None,
                            "unexpected refusal")
                    counts["memory_limit"] += 1
                    continue
                key = profile, case, h
                if key not in lookup:
                    raw = data["bodies"][h].encode()
                    require(digest(raw) == h, "body drift")
                    result = b.reference.compare(profile, case, raw, mapped=True)
                    require(result["semantic"] and result["registered"], "wrong answer or registered order")
                    if result["evidence"] == "model_only":
                        require(result["jena_status"] == "timeout" and result["same_jena_bag"] is None,
                                "unexpected missing Jena result")
                    else:
                        require(result["evidence"] == "direct" and result["jena_status"] == "ok",
                                "unmatched strict run")
                        require(result["same_jena_bag"] or result["mode"] == "slice", "different RDF bag")
                        require(result["mode"] != "ordered" or result["same_jena_order"], "ORDER BY")
                    lookup[key] = result
                    ledger[key] = Counter()
                result = lookup[key]
                ledger[key][api] += 1
                if api == "ids":
                    require(type(rec["id_rows"]) is int and rec["id_rows"] == result["rows"], "row count")
                counts[result["evidence"]] += 1
                counts["rows"] += result["rows"]
                counts["different_slice"] += int(result["mode"] == "slice" and not result["same_jena_bag"])
                counts["different_order"] += int(result["same_jena_bag"] is True
                                                 and result["same_jena_order"] is False)
    rows = []
    jena = jena_bodies(b, lookup)
    for (profile, case, h), calls in sorted(ledger.items()):
        result = lookup[profile, case, h]
        rows.append([profile, case, h, calls["ids"], calls["http"], result["rows"],
                     ",".join(map(str, result["blank"])) or "-", result["mode"], result["evidence"],
                     *jena[profile, case], result["same_jena_bag"], result["same_jena_order"]])
    total = sum((t for profiles in stats.values() for t in profiles.values()), Counter())
    expected = (2208, 2180, 10, 18) if b.pair == "KG" else (2984, 2956, 12, 16)
    require(tuple(total[k] for k in ("assigned", "direct", "model_only", "memory_limit")) == expected
            and total["different_slice"] == 16, "unaccounted responses")
    return {
        "references.tsv": b.measures["tsv"](
            "profile case native_sha256 ids_calls http_calls rows blank_counts policy evidence "
            "run jena_status jena_sha256 same_jena_bag same_jena_order", rows),
        "coverage.json": b.p.wire(stats),
    }


def predictions(b, report):
    if b.pair == "KG":
        hypotheses = report["results"]["fan"]["hypotheses"]
        supported = sum(r["supported"] for r in hypotheses)
        require(len(hypotheses) == supported == 32, "fan forecast")
        return {}, dict(cells=len(hypotheses), supported=supported)
    # Evaluate the sibling's explicit-exhaustion cursor on the corrected driver's relation.
    trial = b.packets["age-trial-01"]
    endpoint = runpy.run_path(str(trial / "endpoint/audit.py"))
    registered = (trial / "common/predictions.json").read_bytes()
    require(registered == (b.kit / "predictions.json").read_bytes(), "original forecast changed")
    corrected, detail = {}, {}
    for label, arcs, _, _ in b.p.nested.relations():
        columns = {k: set() for k in itertools.product("so", range(2))}
        for (x, arm), targets in arcs.items():
            columns["s", arm].add(x)
            columns["o", arm].update(targets)
        ranks = {x: i for i, x in enumerate(sorted(set.union(*columns.values())), start=2)}
        order = {key: {ranks[x] for x in terms} for key, terms in columns.items()}
        for swapped in (False, True):
            name = label + ("_swapped" if swapped else "")
            probes, _ = endpoint["trial"](order, swapped)
            corrected[name] = len(probes)
            if label == "shortcut":
                detail[name] = probes
    summary = endpoint["check"](report, b.pair[1], json.loads(registered), corrected)
    misses = summary["preregistered_misses"]
    expected = [[api, arm, case, {"fill_seeks": 1}] for api in sorted(b.p.APIS)
                for arm in sorted(b.pair) for case in sorted(detail)]
    require(len(misses) == 8 and misses == expected and not summary["posthoc_misses"],
            "unexpected endpoint prediction residuals")
    return corrected, dict(posthoc_probes=detail, **summary)
