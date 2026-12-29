"""Replay complete local answer archives. No acquisition, timing or partial credit."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import HERE, check_files, digest, require

INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def parse(raw):
    def unique(pairs):
        d = dict(pairs)
        require(len(d) == len(pairs), "duplicate JSON field")
        return d

    def reject(_):
        raise ValueError("invalid JSON number")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)


def compare(raw, ref):
    """Use the original canonical typed bag and the strict one-integer wire protocol."""
    require(0 < len(raw) <= 32 * 1024**2, "body size")
    doc = parse(raw)
    require(type(doc) is dict and set(doc) == {"head", "results"} and
            set(doc["head"]) == {"vars"} and set(doc["results"]) == {"bindings"}, "SELECT shape")
    names = doc["head"]["vars"]
    variables = ref["variables"]
    rows = doc["results"]["bindings"]
    require(type(names) is list and sorted(names) == variables and type(rows) is list, "projection")
    if ref["method"] == "hdt-subject-scan":
        term = dict(type="literal", datatype=INTEGER, value=ref["integer"])
        require(names == ["n"] and rows == [{"n": term}], "typed HDT count")
        return 1
    require(ref["method"] == "jena-mapped" and len(rows) == ref["typed"][0], "bag size")
    entries = []
    for row in rows:
        require(type(row) is dict and row.keys() <= set(variables), "binding")
        for term in row.values():
            require(type(term) is dict and type(term.get("value")) is str, "RDF term")
            extra = set(term) - {"type", "value"}
            if term.get("type") == "uri":
                require(not extra, "IRI fields")
            else:
                require(term.get("type") == "literal" and extra in (set(), {"datatype"}, {"xml:lang"}) and
                        all(type(term[k]) is str and term[k] for k in extra), "literal fields or blank node")
        entries.append(json.dumps([row.get(k) for k in variables], sort_keys=True, separators=(",", ":")).encode())
    h = sha256(json.dumps(variables).encode())
    for entry in sorted(entries):
        h.update(b"\n" + entry)
    require(h.hexdigest() == ref["typed"][1], "typed Jena bag")
    return len(rows)


def worker(folder, job, staged, oracle):
    plan = parse((folder / "plan.json").read_bytes())
    apis = ["embedded", "http"] if job["first_api"] == "embedded" else ["http", "embedded"]
    passes = ["fresh", "repeat"]
    require(plan["mode"] == job["mode"] and plan["api_order"] == apis and plan["passes"] == passes, "worker")
    for i, (q, request) in enumerate(zip(plan["queries"], staged, strict=True)):
        path = f"queries/{i:06}.rq"
        key = request["id"]
        text = request["query"].encode()
        require(q == dict(id=key, ordinal=i, path=path, sha256=oracle[key]["query_sha256"]) and
                (folder / path).read_bytes() == text and digest(text) == q["sha256"], "staged request")
    records = (folder / "index.jsonl").read_bytes().splitlines()
    rows = 0
    for (api, phase, i), raw in zip(product(apis, passes, range(len(staged))), records, strict=True):
        r = parse(raw)
        k = staged[i]["id"]
        path = f"{api}/{phase}/{i:06}.json"
        require(type(r["ordinal"]) is int and
                (r["api"], r["pass"], r["ordinal"], r["id"], r["mode"], r["body"], r["status"]) ==
                (api, phase, i, k, job["mode"], path, "ok") and
                r["query_sha256"] == oracle[k]["query_sha256"], "response identity")
        data = (folder / path).read_bytes()
        require(len(data) == r["bytes"] and digest(data) == r["sha256"], "raw answer bytes")
        n = compare(data, oracle[k])
        if api == "embedded":
            require(type(r["rows"]) is int and r["rows"] == n, "embedded count")
        else:
            require(r["http_status"] == 200 and r["media"] == "application/sparql-results+json", "HTTP")
        rows += n
    return len(records), rows


def controls(root, files, oracle):
    """Verify the nominal negative controls against independent diagnostic markers."""
    labels = parse(files["labels.json"])
    groups = {k: Counter() for k in labels}
    seen = set()
    for line in (root / "analysis/ledger.jsonl").read_bytes().splitlines():
        r = parse(line)
        suite, slot, api, phase = (r[k] for k in ("suite", "ordinal", "api", "phase"))
        item = labels[suite][slot]
        key = (suite, slot, api, phase)
        require(r["block"] == 0 and type(slot) is int and slot >= 0 and key not in seen and
                api in ("embedded", "http") and phase in ("fresh", "repeat") and
                r["query_sha256"] == oracle[item["id"]]["query_sha256"], "counter alignment")
        seen.add(key)
        if item["exposure"] == "none":
            groups[suite]["negative_slots"] += 1
            for arm in ("off", "on"):
                require(all(r[arm][k] == 0 for k in ("Pair", "Eligible", "Hit")), "control unexpectedly probed")
        elif item["exposure"] == "short":
            groups[suite]["short_slots"] += 1
            groups[suite]["short_eligible"] += int(r["on"]["Eligible"] > 0)
    require(len(seen) == 1264, "diagnostic coverage")
    return groups


def replay(root, files, kind):
    pins = parse((HERE / "panel.json").read_bytes())["sha256"]
    check_files(files, pins)
    oracle = parse(files["oracle.json"])
    timed = kind == "timing"
    phases = ["cold", "reopen"] if timed else ["cold"]
    modes = ["stock", "offsets", "reuse"] if timed else ["offsets", "reuse"]
    expected = set(product(("mini", "counts"), range(6 if timed else 1), modes))
    design = parse((root / "plan.json").read_bytes())["design"]
    summary = {"mini": Counter(), "counts": Counter()}
    for job in design["jobs"]:
        suite, block, mode = (job[k] for k in ("suite", "block", "mode"))
        expected.remove((suite, block, mode))
        name = f"{suite}-{block:02}"
        key = f"manifests/{name}.json"
        staged = parse(files[key])
        pos = job["position"]
        require(pos in (1, 2, 3) and job["id"] == f"{name}-{pos}-{mode}" and
                job["panel"] == name and job["sha256"] == pins[key] and
                job["n"] == len(staged) and job["phases"] == phases, "manifest binding")
        arm = root / "raw" / job["id"] / "service/arm"
        for phase in phases:
            n, rows = worker(arm / phase, job, staged, oracle)
            summary[suite].update(responses=n, answer_rows=rows)
    require(not expected and sum(x["responses"] for x in summary.values()) == design["slots"], "coverage")
    if not timed:
        summary["controls"] = controls(root, files, oracle)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", type=Path, help="private directory from verify.py --emit")
    parser.add_argument("kind", choices=("timing", "diagnostic"))
    parser.add_argument("capture", type=Path, help="campaign folder containing plan.json, raw and analysis")
    args = parser.parse_args()
    files = {name: (args.panel / name).read_bytes() for name in parse((HERE / "panel.json").read_bytes())["sha256"]}
    result = replay(args.capture, files, args.kind)
    require(result == parse((HERE / "checked.json").read_bytes())[args.kind], "aggregate mismatch")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
