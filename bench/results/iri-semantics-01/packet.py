"""Lossless representation of typed answers and EXPLAIN plans for this fixture."""
import csv
import json
from pathlib import Path
import re

import suite

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "evidence"
DRIVERS = ROOT / "drivers"
UNSUPPORTED = "error: GRAPH patterns (named graphs) are not supported (only the default graph)"
JENA = ("strict", "none", "noexpand", "noplace", "both")
DATASET = ("stock", "unset", "ids", "postings", "ordered")
CONFIG = {"ox": {}, "stock": {}, "unset": {}}
for seed in ("ids", "postings", "ordered"):
    CONFIG[seed] = {"TL_IRI_IN": seed}
for sip in ("absent", "fence"):
    for step in ("absent", "linear", "gallop", "checked"):
        if sip == step == "absent":
            continue
        options = {"TL_IRI_IN": "ids"}
        if step != "absent":
            options["TL_MERGE_STEP"] = step
        if sip != "absent":
            options["TL_MERGE_SIP"] = sip
        CONFIG[sip + "-" + step] = options
PLANNED = tuple(mode for mode in CONFIG if mode not in {"ox", "stock"})
SEALS = {
    "cli": "513b181499bfd39d461bfae241c46817ed99ea2eae5908562c63e32050ad81c1",
    "dataset": "fdef46114df9ad1ac30cec6ccfc033b1c2de1d6ced29c16ed2e8c1daefac0359",
    "initial": "03aa10e05d4416d0ad083668c59cdedb9bb9107a2272cca02f16343f6413e7a5",
    "variants": "450a3ed4464c737ea1820a0e7b72782ada98a12d4d0102aa5565775d5aef2f20",
    "input": "b58c219158f2c429a6e573bfb455425a49d566229d4071c59ae065067f184b48",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def json_bytes(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def arq_bytes(doc):
    """Reproduce the observed SPARQL Results JSON formatting, including whitespace."""
    def field(name, value):
        return json.dumps(name) + ": " + value

    def obj(fields):
        return "{ " + " , ".join(field(k, json.dumps(v)) for k, v in fields.items()) + " }"

    def binding(values):
        members = " ,\n        ".join(field(k, obj(v)) for k, v in values.items())
        return "{ \n        " + members + "\n      }"

    variables = " , ".join(map(json.dumps, doc["head"]["vars"]))
    rows = " ,\n      ".join(map(binding, doc["results"]["bindings"]))
    return ('{ "head": {\n    "vars": [ ' + variables + ' ]\n  } ,\n  "results": {\n'
            '    "bindings": [\n      ' + rows + '\n    ]\n  }\n}\n').encode("ascii")


def response(panel, mode, doc):
    if doc is None:
        return b""
    if panel in ("initial", "variants"):
        return arq_bytes(doc)
    return json_bytes(doc) + (b"" if mode == "ox" else b"\n")


def dataset_target(cases, graph):
    empty = cases["in_graph"][1]
    if graph == "default":
        return empty
    require(graph == "populated", graph)
    return suite.answer("s t", [("answer", "A"), ("answer", "B")])


def sections(path):
    content = path.read_text(encoding="ascii")
    parsed = {}
    for chunk in content.split("@@ ")[1:]:
        label, body = chunk.split("\n", 1)
        require(label not in parsed, label)
        parsed[label] = body
    require(content == "".join("@@ " + k + "\n" + v for k, v in parsed.items()), path)
    return parsed


def table(path, fields):
    with path.open(encoding="ascii", newline="") as stream:
        reader = csv.DictReader(stream, delimiter="\t")
        require(reader.fieldnames == fields.split(), path)
        for row in reader:
            require(None not in row and all(row.values()), f"incomplete record at {reader.line_num}")
            yield row


def explain(parts, head, tail, stamps):
    if head == "-":
        require(tail == stamps == "-", "partial failed plan")
        return b""
    chunks = (parts[head] + parts[tail]).split("us=~")
    numbers = stamps.split(",")
    require(len(numbers) + 1 == len(chunks) and all(n.isdigit() for n in numbers), "plan fields")
    return (chunks[0] + "".join("us=" + n + chunk for n, chunk in
                                zip(numbers, chunks[1:], strict=True))).encode("ascii")


def classify(plan):
    """Return physical witnesses from a single complete, separately executed plan."""
    text = plan.decode("ascii")
    require("truncat" not in text.lower(), "truncated plan")
    seen = {}
    for line in text.splitlines():
        if line.startswith("physical "):
            _, key, *tokens = line.split()
            require(key in {"iri-in", "merge-step", "merge-sip"} and key not in seen, line)
            seen[key] = dict(item.split("=", 1) for item in tokens)
        if "[?s P ?v]" in line:
            matches = re.findall(r"\[\?s P \?v\] access=(\S+) in=(\d+) out=(\d+)", line)
            require(len(matches) == 1 and "P" not in seen, line)
            access, before, after = matches[0]
            seen["P"] = {"access": access, "in": before, "out": after}
    return seen


def labels(observed):
    return (observed.get("iri-in", {}).get("route", "-"),
            observed.get("P", {}).get("access", "-"),
            observed.get("merge-step", {}).get("method", "-"),
            observed.get("merge-sip", {}).get("outcome", "-"))
