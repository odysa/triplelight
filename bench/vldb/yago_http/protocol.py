"""One request schedule, loopback client and answer contract for all arm/graph pairs."""

from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlencode, urlsplit

from compile_panel import journals
from positive_packets import BASE, count, digest, require

sys.path.insert(1, str(BASE / "system"))
from peers_http import exchange
from run_queries import canonical
from verify_select import Rejected, verify
from worker import http_status


FROZEN = {
    "compact": "2e59b7f6e727b338aab294c8d6ae3124d4b5de49b4c85f8bd468b9eba2fd1090",
    "expanded": "8f8b467e1fb148455df99658d54fea1dc4c7889820b2f5b71333bdd411fa8677",
}
RELEASES = {"native": "6970eab1b94a4c56be38da709698a2d6f0930c3f",
            "candidate": "b936ea84ab187a3485b9511a9ea9c31664bff52d"}
POLICY = "d7af7fb2de6ab3381337c432971b3cba3ad65096e714102f44e7d303d9024f98"
SUBJECTS = {"native": ["native"], "fuseki": ["fuseki"], "candidate": ["default", "auto", "packed-product"],
            "qlever": ["qlever"]}
PUBLISHED = BASE.parent / "results/system-yago-v5"
PASSES = 4
COUNT_ALL = "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }"
XSD = "http://www.w3.org/2001/XMLSchema#"


def policy():
    path = Path(__file__).with_name("policy.json")
    require(digest(path) == POLICY, "changed benchmark options")
    return json.loads(path.read_bytes())


def names(scale, engine=None):
    values = SUBJECTS if engine is None else SUBJECTS[engine]
    return tuple(values) if scale == "compact" else tuple(reversed(values))


def registered(scale):
    directory = PUBLISHED / scale
    manifest = directory / "manifest.json"
    require(digest(manifest) == FROZEN[scale], "changed direct targets")
    data = json.loads(manifest.read_bytes())
    questions = directory / "queries.json"
    require(digest(questions) == data["queries_sha256"] and not journals(directory, data)["unconfirmed"],
            "missing or unconfirmed questions")
    texts = json.loads(questions.read_bytes())
    specs = {case["label"]: case for case in data["cases"]}
    require(len(specs) == len(texts) and all(sha256(texts[k].encode()).hexdigest() == s["sha256"]
                                            and s["ordered"] is False for k, s in specs.items()),
            "missing assignment")
    texts["graph"] = COUNT_ALL
    specs["graph"] = dict(label="graph", scalar=True, typed=count(data["triples"]), family="guard", op="count")
    return data, specs, texts


def schedule(specs):
    """First data request, cardinality guard, first pass and three subsequent passes."""
    yield "open", "id-000"
    yield "check", "graph"
    labels = [k for k in specs if k != "graph"]
    for i in range(PASSES):
        for key in labels if i % 2 == 0 else reversed(labels):
            yield f"warm-{i}" if i else "first", key


def typed(body, spec, qlever):
    """Strict comparison by two paths. Separately explain equal integer values."""
    try:
        proof = verify(io.BytesIO(body), max_rows=50_000, max_bytes=32 << 20, qlever=qlever)
    except (ValueError, Rejected, TypeError, KeyError, RecursionError):
        return dict(status="invalid_answer")
    actual = canonical(body, False)
    require(proof["typed"] == actual and proof["wire_sha256"] == sha256(body).hexdigest(), "canonicalizers differ")
    result = dict(status="ok" if actual == spec["typed"] else "mismatch", typed=actual)
    if result["status"] == "ok" or not (spec["scalar"] or spec["label"] == "predicates"):
        return result
    data = json.loads(body)
    for row in data["results"]["bindings"]:
        cell = row.get("n", {})
        if (cell.get("datatype") != XSD + "int" or not re.fullmatch("0|[1-9][0-9]{0,9}", cell["value"])
                or int(cell["value"]) >= 2**31):
            return result
        cell["datatype"] = XSD + "integer"
    if canonical(json.dumps(data), False) == spec["typed"]:
        result["status"] = "count_representation"
    return result


def request(url, engine, spec, text, root):
    """Retain all complete bodies by hash. Exclude parsing and file I/O from the service timer."""
    qlever = engine == "qlever"
    row, body = exchange(urlsplit(url), urlencode({"query": text}).encode("ascii"), qlever, send_close=False)
    if body is not None:
        path = root / row["wire_sha256"]
        if not path.exists():
            with path.open("xb") as target:
                target.write(body)
        if row["status"] == "complete":
            row.update(typed(body, spec, qlever))
        elif row["status"] == "http_error" and engine in RELEASES:
            row["reason"] = http_status(row["code"], body)
    return row
