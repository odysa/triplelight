"""Answer-only replay of all three earlier native crossover sessions."""

from collections import Counter

from fixtures import checked
from reference import archive, digest, parse, require, terms, verdict

ROOTS = {
    "KG": "169ca05ad920325d5ed63eb2d737ac8701bf4f1fa6df86c9d18e788e415d326a",
    "GH": "00a041f4a708039adcb8ba4b140ef38eea2e2ca719e091dc1654798a8e54023e",
    "GE": "260fe3f87657c91c6f071adb515f94712779f30a26320744f861063a82216a0a",
}


def compare(pair, folder, planned, references, profiles):
    record = parse(checked(folder / "record.json", ROOTS[pair]))
    require(record["seal"] == planned["old_registration"] and record["kit"] == planned["old_kit"],
            "baseline registration")
    source = archive(folder / "readings.json.xz", record["readings"])
    require(source["sessions"].keys() == planned["assigned"].keys() == record["profiles"].keys(),
            "native profiles")
    bodies = {h: body.encode() for h, body in source["bodies"].items()}
    require(all(digest(raw) == h for h, raw in bodies.items()), "native body digest")
    scores, used = {}, set()
    result = {}
    for profile, sessions in source["sessions"].items():
        requested = profiles[profile]["direct"]
        recorded = record["profiles"][profile]
        require(all(recorded[k] == requested[k] for k in ("graph", "cases", "triples")), "native fixture")
        seen = set()
        stats = {}
        for job in sessions:
            api = job["api"]
            row = stats.setdefault(api, Counter())
            for call in job["calls"]:
                key, h, rec = call["case"], call["body"], call["record"]
                entry = references[profile][key]
                require(requested["queries"][key] == entry["query"], "native query drift")
                seen.add(key)
                row["assigned"] += 1
                if rec["status"] != "ok":
                    require(profile == "stress" and rec["status"] == "memory_limit" and h is None,
                            "unexpected failure")
                    if api == "http":
                        require(rec["http_status"] == 503 and rec["failure_body"] in bodies, "HTTP failure")
                        used.add(rec["failure_body"])
                    row["memory_limit"] += 1
                    continue
                used.add(h)
                identity = profile, key, h
                if identity not in scores:
                    scores[identity] = verdict(entry, terms(profile, bodies[h]))
                score = scores[identity]
                require(score["semantic"] and score["registered"], "native disagreement: " + key)
                if api == "ids":
                    require(type(rec["id_rows"]) is int and rec["id_rows"] == score["rows"], "ID row count")
                row["verified"] += 1
                row["rows"] += score["rows"]
                if score["jena_status"] == "timeout":
                    row["model_only"] += 1
                else:
                    require(score["jena_status"] == "ok", "missing reference status")
                    kind = "translated" if profile in ("fan", "nested") else "direct"
                    row[kind] += 1
                    if entry["mode"] == "ordered":
                        require(score["same_jena_order"], "ORDER BY disagreement")
                    if entry["mode"] == "slice":
                        row["different_slice_bag"] += int(not score["same_jena_bag"])
                    else:
                        require(score["same_jena_bag"], "RDF bag disagreement")
                        row["other_legal_order"] += int(not score["same_jena_order"])
        require(seen == references[profile].keys() and set(stats) == {"ids", "http"}, "native coverage")
        require(sum(v["assigned"] for v in stats.values()) == planned["assigned"][profile], "attempt count")
        result[profile] = {api: dict(x) for api, x in stats.items()}
    require(used == bodies.keys(), "orphaned native body")
    return result
