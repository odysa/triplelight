"""Build the VALUES, ticket and inverse-ticket forms with their exact typed answers."""
import csv
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

XSD = "http://www.w3.org/2001/XMLSchema#integer"
FORMS = ("v", "t", "i")


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    with Path(path).open("rb") as f:
        return sha256(f.read()).hexdigest()


def val(value, kind="uri", datatype=None):
    result = {"type": kind, "value": str(value)}
    if datatype:
        result["datatype"] = datatype
    return result


def table(src, name):
    with (src / (name + ".tsv")).open(newline="", encoding="ascii") as f:
        yield from csv.DictReader(f, delimiter="\t")


def bindings(body):
    def unique(items):
        obj = dict(items)
        need(len(obj) == len(items), "duplicate JSON member")
        return obj
    obj = json.loads(body, object_pairs_hook=unique)
    need(obj["head"]["vars"] == ["slot", "x", "y"], "projection drift")
    rows = obj["results"]["bindings"]
    need(type(rows) is list, "expected binding array")
    return rows


def check(body, expected):
    rows = bindings(body)
    need(rows == expected, "wrong or reordered bindings")
    return len(rows)


def render(src):
    graph = (src / "graph.nt").read_text(encoding="ascii").splitlines()
    need(len(graph) == len(set(graph)) == 5108, "dependency graph drift")
    groups = defaultdict(list)
    for item, answer in zip(table(src, "roster"), table(src, "truth"), strict=True):
        case = item["case"]
        need(re.fullmatch("[a-z]+-[0-9]{2}-[a-z]+", case), "bad case")
        i = len(groups[case])
        need(item["pos"] == answer["pos"] == str(i) and answer["case"] == case, "slot drift")
        need(answer["value"] in ("0", "1"), "non-Boolean answer")
        x, y = ("urn:tl:node:" + item[k] for k in ("x", "y"))
        slot = f"urn:tl:slot:{case}:{i:04d}"
        graph += [f"<{slot}> <urn:tl:x:{case}> <{x}> .", f"<{slot}> <urn:tl:y:{case}> <{y}> ."]
        groups[case].append((i, slot, x, y, answer["value"] == "1", item["predicate"]))
    need(len(graph) == len(set(graph)) == 10478 and len(groups) == 79, "ticket graph drift")
    files = {"work.nt": ("\n".join(graph) + "\n").encode("ascii")}
    answers = {}
    for job in table(src, "queries"):
        case, path = job["case"], f'<urn:tl:predicate:{job["predicate"]}>+'
        need(all(row[-1] == job["predicate"] for row in groups[case]), "wrong predicate")
        prefix = (f"SELECT ?slot ?x ?y WHERE {{ ?slot <urn:tl:x:{case}> ?x . "
                  f"?slot <urn:tl:y:{case}> ?y . ")
        suffix = " . } ORDER BY ?slot"
        direct = prefix + f"?x {path} ?y" + suffix
        inverse = prefix + f"?y ^{path} ?x" + suffix
        for form, q in zip(FORMS, [job["query"], direct, inverse], strict=True):
            key = form + "-" + case
            need(key not in answers, "repeated job")
            files["q/" + key + ".rq"] = (q + "\n").encode("ascii")
            answers[key] = [
                dict(slot=val(i, "literal", XSD) if form == "v" else val(slot), x=val(x), y=val(y))
                for i, slot, x, y, hit, _ in groups[case] if hit
            ]
    need(len(answers) == 237 and sum(map(len, answers.values())) == 4623, "answer inventory")
    files["answers.json"] = json.dumps(answers, sort_keys=True).encode("ascii")
    return files


def build(src, dest):
    files = render(Path(src))
    dest = Path(dest)
    dest.mkdir()
    (dest / "q").mkdir()
    for name, data in files.items():
        with (dest / name).open("xb") as f:
            f.write(data)
