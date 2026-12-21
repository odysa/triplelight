"""Check the integrated paper examples independently of the physical reader."""

from collections import Counter
import gzip
import json
from pathlib import Path
import sys

from ..role_costs import require
from ..role_prices import BENCH
from .integrated import LAYOUTS, LOGS, REGISTRATION, as_json, checksum, registration, tasks
from .integrated_events import Demand
from .integrated_run import inputs
from . import threshold


STORE = BENCH / "results" / "vldb-integrated-example"


def load(folder):
    status = int((folder / "status").read_text())
    raw = (folder / "stdout").read_bytes()
    require(status == 0, f"failed process in {folder}")
    return dict(status=status, stdout=raw.decode())


def query(folder):
    evidence = load(folder)
    for key in LOGS:
        file = folder / (key + ".jsonl")
        evidence[key] = [json.loads(s) for s in file.read_text().splitlines()] if file.exists() else []
    return evidence


def collect(root, extra):
    result = dict(manifest=json.loads((root / "manifest.json").read_bytes()), builds={})
    for name, content, queries, policies in inputs(extra):
        require((root / (name+".nt")).read_bytes() == content, "changed source")
        for layout in LAYOUTS:
            label = name + "-" + layout
            folder = root / label
            rows = {case + "-" + mode: query(folder / (case + "-" + mode))
                    for case in queries for mode in policies}
            result["builds"][label] = dict(build=load(folder / "build"), verify=load(folder / "verify"),
                                           queries=rows)
    return result


def expected(blob):
    triples = set()
    for line in blob.decode().splitlines():
        a, b, c, stop = line.split()
        require(stop == ".", "bad line")
        triples.add(tuple(x[5:-1] for x in (a, b, c)))
    for shape, (_, answers) in tasks(triples).items():
        yield shape, (Demand(triples, shape, answers), len(answers))


def one(row, key):
    values = row[key]
    require(len(values) == 1, "expected one " + key)
    return values[0]


def verify_physical(row, shape, mode, model, count, threshold_n, stats):
    value = {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#integer",
             "value": str(count)}
    require(row["status"] == 0 and json.loads(row["stdout"]) ==
            {"head": {"vars": ["count"]}, "results": {"bindings": [{"count": value}]}},
            "wrong typed answer")
    stats["answers"] += 1
    if mode == "ordinary":
        require(all(not row[key] for key in LOGS), "unexpected control dispatch")
        return None
    path, trace = one(row, "paths"), one(row, "events")
    lower = model.events(path, trace)
    stats.update(path=1, events=path["events"], optimum=lower, decisions=len(trace["decisions"]))
    if shape == "coupled":
        require(not row["products"] and not row["factors"] and not row["decisions"]
                and path["rows"] == count, "factored a coupled witness")
        stats["coupled"] += 1
    else:
        contact = one(row, "products")
        factors = one(row, "factors")
        model.factors(factors, count)
        m, n = len(model.source), len(model.target)
        require((contact["sources"], contact["targets"], contact["count"]) == (m, n, count)
                and path["rows"] == sum(model.source.values())*sum(model.target.values())
                and path["contact_policy"] == "recover" and path["frontier"] == "ordered",
                "wrong product or control")
        left, right, rectangle = row["decisions"]
        require(rectangle["operator"] == "RowFirst" and rectangle["outcome"] == "Accepted"
                and rectangle["inputs"] == [m, n], "invalid activation")
        require([left["arms"], right["arms"]] == [1 if shape == "unary" else 3, 1],
                "different list counts")
        for decision in (left, right):
            if mode == "cursor":
                want = "Cursor", "Planned"
            else:
                floor = 32 if mode == "floor32" else 512
                accepts = decision["arms"] == 1 or threshold_n >= floor
                want = "Packed", "Accepted" if accepts else "Declined"
                stats[f"{mode}-{decision['arms']}-{want[1]}"] += 1
            require(decision["shape"] == "intersection" and decision["reason"] == "Forced"
                    and (decision["operator"], decision["outcome"]) == want,
                    "unanticipated access choice")
        stats["products"] += 1
    # This is a cross-arm equality check on one graph. It excludes clocks.
    return checksum(as_json({k: row[k] for k in ("products", "factors", "events")}).encode())


def audit(panel, extra):
    plan, facts = (threshold.PIN, threshold.registration()) if extra else (REGISTRATION, registration())
    require(json.loads(plan.read_bytes()) == facts and
            panel["manifest"]["plan"] == checksum(plan.read_bytes()), "wrong registration")
    stats = Counter()
    labels, signatures = set(), {}
    for name, data, queries, policies in inputs(extra):
        models = dict(expected(data))
        n = int(name.rsplit("-", 1)[1]) if extra else 0
        for layout in LAYOUTS:
            label = name + "-" + layout
            labels.add(label)
            build = panel["builds"][label]
            require(build["build"]["status"] == build["verify"]["status"] == 0 and
                    build["verify"]["stdout"].startswith("snapshot verified\n"), "invalid image")
            stats["builds"] += 1
            queries_by_arm = build["queries"]
            require(queries_by_arm.keys() == {f"{s}-{p}" for s in queries for p in policies},
                    "missing query attempt")
            for shape in queries:
                for mode in policies:
                    row = queries_by_arm[shape + "-" + mode]
                    digest = verify_physical(row, shape, mode, *models[shape], n, stats)
                    if digest:
                        key = name + "/" + shape
                        require(signatures.setdefault(key, digest) == digest, "trace changed")
    require(labels == panel["builds"].keys(), "unexpected image")
    return dict(totals=stats, matched=signatures)


def replay(document):
    expected = dict(document["threshold"]["manifest"], plan=checksum(REGISTRATION.read_bytes()))
    require(document["tiny"]["manifest"] == expected, "unmatched binary")
    return {key: audit(document[key], key == "threshold") for key in ("tiny", "threshold")}


if __name__ == "__main__":
    file = STORE / "commands.json.gz"
    if len(sys.argv) == 1:
        record = json.loads(gzip.decompress(file.read_bytes()))
    else:
        first, follow, save = map(Path, sys.argv[1:])
        record = dict(tiny=collect(first, False), threshold=collect(follow, True))
        data = gzip.compress(as_json(record).encode(), mtime=0)
        save.write_bytes(data)
    print(as_json(replay(record)))
