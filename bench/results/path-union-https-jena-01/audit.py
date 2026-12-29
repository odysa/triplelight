"""Re-score every HTTPS call against the two independent Jena budgets and the graph model."""

from collections import Counter
from controls import checked, digest, require

RECORDS = {
    "KG": "6ff1f0c20b62c64dbf59e563ad5ae175b77387ed863dab5b0e7a86af41f56938",
    "GH": "7ac00c9cb76a7580328af35fbd4cc5659b5931b7a72e881b6cc7b1f7beb70392",
    "GE": "315cf05bb762f5c7a02ffeafd4fac583969cc2e53c66c29b27aedd71ba76d41f",
    "EJ": "8dd93d15e7f13c7c03e7937c0ed78ed234a3cd337c41333da504de2e4fa7deb5",
    "EM": "c5cb08a636c795e019f0b47004302fedb88730e7802b179f52a0aecfcaeec0e8",
}
HTTP_FAILURE = "966cd29293c2baf2eed0195eadca8678e49d28100da3bd3d0c437289f7d105b2"
APIS = ("ids", "http")


def score(ref, entry, actual, extra):
    original = ref.verdict(entry, actual)
    require(original["semantic"] and original["registered"], "native answer disagrees with graph model")
    if entry["jena_status"] == "ok":
        if entry["mode"] == "ordered":
            require(original["same_jena_order"], "sequence mismatch")
        if not original["same_jena_bag"]:
            require(entry["mode"] == "slice", "bag mismatch")
            return "legal_slice"
        if extra is not None:
            require(extra == actual, "mismatched repeat witness")
            return "reconfirmed"
        return "same_order" if original["same_jena_order"] else "bag_only"
    require(entry["jena"] is None and entry["jena_status"] == "timeout", "unexpected prior evidence")
    if extra is None:
        return "model_only"
    require(entry["mode"] == "ordered" and extra == actual, "new witness order or value changed")
    return "additional"


def refusal(call, job, pair, bodies):
    rec = call["record"]
    case = call["case"]
    arm = job["arm"]
    require(call["phase"] == "diagnostic" and rec["status"] == "memory_limit" and call["body"] is None,
            "unexpected missing native answer")
    require((arm in ("U", "W") and case != "star64")
            or (pair == "KG" and arm == "K" and case == "cap65536"), "unexpected refusal")
    if job["api"] == "http":
        require(rec["http_status"] == 503 and rec["failure_body"] == HTTP_FAILURE in bodies,
                "memory failure evidence")


def session(c, pair, extra):
    suite = "probes" if pair.startswith("E") else "https"
    folder = c.results / ("path-union-" + suite + "-01") / pair
    ref = c.ref
    record = ref.parse(checked(folder / "record.json", RECORDS[pair]))
    source = ref.archive(folder / "readings.json.xz", record["readings"])
    challenge = "fan" if pair == "KG" else "nested"
    require(record["profiles"].keys() == source["sessions"].keys() == {"stress", "ordinary", challenge},
            "acquisition panels")
    require(digest(ref.wire(source["report"])) == record["report"] and
            digest(ref.wire(source["acquisition"])) == record["receipt"], "original capture binding")
    bodies = {h: text.encode() for h, text in source["bodies"].items()}
    require(all(digest(raw) == h for h, raw in bodies.items()), "native response changed")
    parsed, verdicts, seen, original = {}, {}, set(), {}
    scores = {api: Counter() for api in APIS}
    stress = {k: Counter() for k in extra}
    for profile, jobs in source["sessions"].items():
        entries = c.book[profile]
        plan = c.profiles[profile]["mapped" if profile == challenge else "direct"]
        require(all(plan[k] == record["profiles"][profile][k] for k in ("graph", "triples", "cases")),
                "registered HTTPS graph and query bundle")
        table = original[profile] = {api: Counter() for api in APIS}
        for job in jobs:
            api = job["api"]
            row = table[api]
            for call in job["calls"]:
                key, rec, h = call["case"], call["record"], call["body"]
                entry = entries[key]
                require(entry["jena_query"] == plan["queries"][key], "strict query identity")
                pressure = profile == "stress"
                row["assigned"] += 1
                if rec["status"] != "ok":
                    require(pressure, "failure outside stress")
                    refusal(call, job, pair, bodies)
                    row["memory_limit"] += 1
                    status = "memory_limit"
                else:
                    seen.add(h)
                    if (profile, h) not in parsed:
                        parsed[profile, h] = ref.terms(profile, bodies[h], mapped=True)
                    values = parsed[profile, h]
                    if api == "ids":
                        require(type(rec["id_rows"]) is int and rec["id_rows"] == len(values), "Rust count")
                    binding = profile, key, h
                    if binding not in verdicts:
                        verdicts[binding] = score(ref, entry, values, extra[key] if pressure else None)
                    status = verdicts[binding]
                    row["rows"] += len(values)
                    row["different_order"] += int(status == "bag_only")
                    row["different_slice"] += int(status == "legal_slice")
                    row["model_only" if entry["jena"] is None else "direct"] += 1
                scores[api][status] += 1
                if pressure:
                    stress[key][status] += 1
    require(ref.wire(original) == (folder / "coverage.json").read_bytes(), "historical denominators")
    require(seen | {HTTP_FAILURE} == bodies.keys(), "unattributed response")
    for api in APIS:
        totals = scores[api]
        require(sum(totals.values()) == (1104 if pair == "KG" else 1492)
                and totals["memory_limit"] == (9 if pair == "KG" else 8)
                and totals["model_only"] + totals["additional"] == (5 if pair == "KG" else 6)
                and totals["legal_slice"] == 8 and totals["bag_only"] == 648, "per-API coverage")
    require(all(sum(row.values()) == 8 for row in stress.values()), "stress population")
    return scores, stress


def tsv(header, rows):
    fields = header.split()
    lines = ["\t".join(fields)]
    for row in rows:
        require(len(row) == len(fields), "ledger width")
        lines.append("\t".join(map(str, row)))
    return ("\n".join(lines) + "\n").encode()


def evaluate(c, supplement):
    old = c.book["stress"]
    require(supplement.keys() == old.keys(), "entire stress result set")
    additions = {name: [] for name in old}
    rows, summary = [], []
    for pair in RECORDS:
        scores, stress = session(c, pair, supplement)
        for name, result in stress.items():
            additions[name].append(result["additional"])
        for api, counts in scores.items():
            attempted = sum(counts.values())
            success = attempted - counts["memory_limit"]
            direct = counts["same_order"] + counts["reconfirmed"] + counts["bag_only"] + counts["legal_slice"]
            extra = counts["additional"]
            require(direct + extra + counts["model_only"] == success, "cross-study credit")
            summary.append([pair, api, attempted, counts["memory_limit"], success, direct, extra,
                            direct + extra, counts["model_only"], counts["legal_slice"], counts["bag_only"],
                            counts["reconfirmed"]])
    for k, values in sorted(supplement.items()):
        state = "timeout" if values is None else "ok"
        rows.append([k, old[k]["jena_status"], state, "-" if values is None else len(values),
                     *additions[k], sum(additions[k])])
    return {
        "coverage.tsv": tsv("session api assigned memory_limit success prior_direct new_direct "
                            "combined_direct model_only legal_slice other_order reconfirmed", summary),
        "cases.tsv": tsv("case prior_status later_status later_rows " + " ".join(RECORDS) + " total_new",
                         rows),
    }
