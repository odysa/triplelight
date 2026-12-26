"""Check the archived RDF answers or a fresh paired run. No JDK is required for replay."""
import argparse
from collections import Counter
import csv
import difflib
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
ASSETS = "1d0cb96c91e9f7512d1831197a29e601b3c7ee6dcd212a6ffc9e0905ea591a4f"
XSD = "http://www.w3.org/2001/XMLSchema#"
MODELS = ("value", "term")
SIX = ("q005", "q017", "q024", "q025", "q027", "q029")
FULL = tuple(f"q{i:03d}" for i in range(1, 58))
CHANGED = {f"q{i:03d}" for i in (*range(27, 42), 45, 47, 49, 51)}


def require(test, message):
    if not test:
        raise ValueError(str(message))


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def unique(items):
    result = dict(items)
    require(len(result) == len(items), "duplicate JSON field")
    return result


def parse(blob):
    return json.loads(blob, object_pairs_hook=unique, parse_constant=lambda s: require(False, s))


def read(path, pin=None):
    require(path.is_file() and not path.is_symlink(), path)
    blob = path.read_bytes()
    require(pin is None or digest(blob) == pin, "changed file " + str(path))
    return blob


def write(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("xb") as stream:
        stream.write(data)


def helpers():
    before = read(ROOT / "source/ArqAnswers.java")
    require(before.count(b"ModelFactory.createDefaultModel()") == 1, "ambiguous model")
    after = before.replace(b"ModelFactory.createDefaultModel()", b"ModelFactory.createModelSameTerm()")
    diff = difflib.unified_diff(before.decode().splitlines(True), after.decode().splitlines(True),
                                "a/ArqAnswers.java", "b/ArqAnswers.java")
    require("".join(diff).encode() == read(ROOT / "source/same-term.patch"), "unexpected source difference")
    return {"value": before, "term": after}


def term(obj):
    require(type(obj) is dict and type(obj.get("value")) is str, "invalid RDF term")
    text = obj["value"]
    if obj["type"] == "uri":
        require(len(obj) == 2 and ":" in text, "invalid IRI")
        return "iri", text
    require(obj["type"] == "literal", "unexpected term type")
    if "xml:lang" in obj:
        lang = obj["xml:lang"]
        require(len(obj) == 3 and type(lang) is str and re.fullmatch("[A-Za-z]+(-[A-Za-z0-9]+)*", lang),
                "invalid language metadata")
        return "lang", lang.lower(), text
    dtype = obj.get("datatype", XSD + "string")
    require(set(obj) <= {"type", "datatype", "value"} and type(dtype) is str and ":" in dtype,
            "invalid datatype")
    return "typed", dtype, text


def bindings(columns, rows):
    require(type(rows) is list, "expected bindings array")
    converted = []
    for row in rows:
        require(type(row) is dict and set(row) <= set(columns), "unexpected binding")
        converted.append(encode({k: term(v) for k, v in row.items()}).decode().strip())
    return converted


def bag(columns, rows):
    return digest(encode([columns, sorted(bindings(columns, rows))]))


def controls():
    # Construct these rows independently of the logged answers and case file.
    def number(n):
        return dict(type="literal", datatype=XSD + "integer", value=str(n))

    probe = {k: dict(type="literal", value=v)
             for k, v in (("lex", "03"), ("identity", "other"), ("numeric", "equal"))}
    probe["dt"] = dict(type="uri", value=XSD + "integer")
    exact = {"q005": probe, "q017": probe, "q024": {"n": number(2), "d": number(2)},
             "q025": {"n": number(1)}, "q027": {"n": number(0)}, "q029": {"n": number(1)}}
    value = {**exact, "q027": {"n": number(1)}, "q029": {"n": number(2)}}
    return {"value": value, "term": exact}


def assets():
    for name, pin in parse(read(ROOT / "assets.json", ASSETS)).items():
        read(ROOT / name, pin)
    spec = parse(read(ROOT / "protocol.json"))
    require(spec["version"] == "5.4.0", "wrong Jena version")
    require({k: digest(v) for k, v in helpers().items()} == spec["java"], "wrong Java helper")
    probes = parse(read(ROOT / "inputs/cases.json"))
    require(tuple(q["id"] for q in probes) == FULL, "unexpected probe roster")
    cases = {q["id"]: q for q in probes}
    short = parse(read(ROOT / "inputs/deciders.json"))
    require(set(short) == set(SIX), "different control set")
    expected = controls()
    for q in SIX:
        item = short[q]
        require(item["columns"] == cases[q]["columns"] and
                item["strict"] == cases[q]["bag"] == [expected["term"][q]] and
                item["value_probe_hypothesis"] == [expected["value"][q]], "control drift " + q)
    require(set(spec["panels"]) == {f"{g}-{s}" for g in ("raw", "escaped") for s in ("full", "six")},
            "unexpected panels")
    for p, group in spec["panels"].items():
        require(group["graph"] + "-" + group["subset"] == p, "wrong graph")
        require(tuple(group["tags"]) == (SIX if p.endswith("-six") else FULL), "panel drift")
    return spec, cases


def grade(q, blob):
    doc = parse(blob)
    head = doc["head"]["vars"]
    rows = doc["results"]["bindings"]
    require(doc == dict(head=dict(vars=head), results=dict(bindings=rows)), "bad result envelope")
    require(head == q["columns"], "changed projection")
    ordered = bindings(head, rows)
    key = bag(head, rows)
    if "bag" in q:
        status = "exact" if key == bag(head, q["bag"]) else "different-bag"
    elif any(key == bag(head, b) for b in q["joint_bags"]):
        status = "joint-tie"
    elif any(key == bag(head, b) for b in q["column_bags"]):
        status = "other-supported-tie"
    else:
        status = "outside-tie-set"
    return dict(status=status, typed_bag_sha256=key, sequence_sha256=digest(encode([head, ordered])),
                wire_sha256=digest(blob))


def inspect_group(group, tags, cases):
    rc = group["rc"]
    ok = group["status"] == "ok" and type(rc) is int and rc == 0
    lines = group["stdout"].splitlines()
    raw = group["answers"]
    valid = len(lines) == len(tags) + 1 and lines[0] == "ready 4" and set(raw) == set(tags)
    receipts = {}
    for tag, line in zip(tags, lines[1:]):
        m = re.fullmatch(r"(q[0-9]+) (ok|timeout|error) ([0-9]+) ([0-9]+)", line)
        body = raw.get(tag, "").encode()
        if not m or m[1] != tag or int(m[4]) != len(body):
            valid = False
        elif m[2] != "ok":
            receipts[tag] = dict(status=m[2])
        else:
            try:
                receipts[tag] = grade(cases[tag], body)
            except (TypeError, KeyError, IndexError, ValueError, OverflowError) as exc:
                receipts[tag] = dict(status="malformed", detail=str(exc)[:140])
    if not ok or not valid:
        status = "invalid-receipt" if group["status"] == "ok" else group["status"]
        return {q: dict(status=status, unqualified=receipts.get(q)) for q in tags}
    return receipts


def evaluate(record, spec, cases):
    scored = {}
    for model in MODELS:
        chunks = [parse(b) for b in read(record / (model + ".jsonl")).splitlines()]
        require([row["name"] for row in chunks] == [k for k, _ in spec["commands"]], "process order")
        compiler = chunks[0]
        compiled = compiler["status"] == "ok" and compiler["rc"] == 0
        for group in chunks[1:]:
            name = group["name"]
            tags = spec["panels"][name]["tags"]
            if not compiled:
                require(group["status"] == "blocked", "execution after failed compilation")
            rows = inspect_group(group, tags, cases)
            for q, result in rows.items():
                scored[model, name, q] = result
    require(len(scored) == 252, "incomplete assignment roster")
    return scored


def original():
    rows = csv.DictReader(read(ROOT / "record/grades.tsv").decode().splitlines(), delimiter="\t")
    result = {}
    for row in rows:
        key = row.pop("model"), row.pop("panel"), row.pop("id")
        require(key not in result, "duplicate grade")
        result[key] = row
    require(len(result) == 252, "missing archived grades")
    return result


def assessment(scored, cases):
    controls_by_model = controls()
    failures = []
    strict = []
    counts = {}
    for (model, group, tag), obs in sorted(scored.items()):
        slot = "/".join((model, group, tag))
        counts.setdefault(model + "/" + group, Counter())[obs["status"]] += 1
        key = obs.get("typed_bag_sha256")
        if key is None:
            failures.append([slot, obs["status"]])
            continue
        if obs["status"] in ("outside-tie-set", "different-bag"):
            strict.append(slot)
        if tag in SIX:
            expected = bag(cases[tag]["columns"], [controls_by_model[model][tag]])
            if key != expected:
                failures.append([slot, "independent control"])
        if group.endswith("-six"):
            full = group.replace("-six", "-full")
            if scored[model, full, tag].get("typed_bag_sha256") != key:
                failures.append([slot, "isolated control changed"])
        if group.startswith("escaped-"):
            raw = group.replace("escaped-", "raw-")
            if scored[model, raw, tag].get("typed_bag_sha256") != key:
                failures.append([slot, "encoding changed the bag"])
    changes = {}
    for group in ("raw-full", "escaped-full", "raw-six", "escaped-six"):
        tags = SIX if group.endswith("-six") else FULL
        changed = [q for q in tags if scored["value", group, q].get("typed_bag_sha256") !=
                   scored["term", group, q].get("typed_bag_sha256")]
        changes[group] = changed
        if set(changed) != CHANGED.intersection(tags):
            failures.append([group, "unexpected changed-answer set"])
    expected_flags = {"value/" + name + "/" + q for name in changes
                      for q in CHANGED.intersection(SIX if name.endswith("-six") else FULL)}
    if set(strict) != expected_flags:
        failures.append(["strict", "different strict discrepancy set"])
    return dict(groups=counts, changed=changes, strict_discrepancies=strict, failures=failures)


def verify_archive():
    spec, cases = assets()
    rows = evaluate(ROOT / "record", spec, cases)
    require(rows == original(), "status, sequence, typed bag or wire digest changed")
    return rows, assessment(rows, cases)


def runtime_contract(env, spec):
    require(env["jars"] == spec["jars"] and env["java"] == spec["java"], "source or dependency drift")
    require(env["commands"] == spec["commands"] and env["environment"] == spec["env"] and
            env["timeout"] == spec["timeout"], "command contract drift")
    version = env["jdk"]
    require(type(version) is str and re.fullmatch(r"[0-9]+(?:[.+_-].*)?", version) and
            int(re.match(r"[0-9]+", version)[0]) >= 17, "invalid JDK version")
    files = env["jdk_files"]
    common = {"release", "bin/java", "bin/javac", "lib/modules"}
    allowed = (common | {"lib/server/libjvm." + ext} for ext in ("dylib", "so"))
    require(type(files) is dict and set(files) in allowed and
            all(type(pin) is str and re.fullmatch("[a-f0-9]{64}", pin) for pin in files.values()),
            "invalid JDK file inventory")


def fresh(folder, pin):
    baseline, _ = verify_archive()
    spec, cases = assets()
    ledger = parse(read(folder / "ledger.json", pin))
    require(ledger["inputs"] == ASSETS, "different registered inputs")
    for name, expected in ledger["files"].items():
        require(name in ("environment.json", "term.jsonl", "value.jsonl"), "unexpected ledger item")
        read(folder / name, expected)
    require(len(ledger["files"]) == 3, "incomplete ledger")
    env = parse(read(folder / "environment.json"))
    runtime_contract(env, spec)
    observed = evaluate(folder, spec, cases)
    report = assessment(observed, cases)
    report["typed_changes"] = ["/".join(k) for k in baseline if
                               baseline[k]["typed_bag_sha256"] != observed[k].get("typed_bag_sha256")]
    report["wire_changes"] = ["/".join(k) for k in baseline if
                              baseline[k]["wire_sha256"] != observed[k].get("wire_sha256")]
    report["same_jdk_files"] = env["jdk_files"] == spec["jdk_files"]
    return report


def unpack(folder):
    _, cases = assets()
    folder.mkdir()
    for graph in ("raw", "escaped"):
        write(folder / (graph + ".nt"), read(ROOT / "inputs" / (graph + ".nt")))
    for tag, case in cases.items():
        write(folder / "queries" / (tag + ".rq"), case["query"].encode())
        if tag in SIX:
            strict = dict(head=dict(vars=case["columns"]), results=dict(bindings=case["bag"]))
            write(folder / "strict-six" / (tag + ".json"), encode(strict))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    for action in ("verify", "replay", "unpack"):
        p = sub.add_parser(action)
        if action != "verify":
            p.add_argument("folder", type=Path)
        if action == "replay":
            p.add_argument("pin")
        if action != "unpack":
            p.add_argument("--strict", action="store_true")
            p.add_argument("--json", action="store_true")
    args = cli.parse_args()
    if args.action == "unpack":
        return unpack(args.folder)
    result = verify_archive()[1] if args.action == "verify" else fresh(args.folder, args.pin)
    if args.json:
        print(encode(result).decode(), end="")
    else:
        for group, counts in result["groups"].items():
            print(group, dict(counts))
        for group, changes in result["changed"].items():
            print(group, "changed", len(changes), *changes)
        print("strict differences", len(result["strict_discrepancies"]), "replay failures", result["failures"])
        if args.action == "replay":
            print("changed typed bags", len(result["typed_changes"]), "changed wire", len(result["wire_changes"]),
                  "same JDK files", result["same_jdk_files"])
    if result["failures"] or result.get("typed_changes") or (args.strict and result["strict_discrepancies"]):
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print("Invalid evidence", str(exc), file=sys.stderr)
        raise SystemExit(2)
