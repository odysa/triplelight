"""Offline, fail-closed comparison with externally collected SPARQL Results JSON."""
from collections import Counter
import json
import re
from common import canonical, digest, lines, read, require
from fixtures import controls

XSD_INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def unique(items):
    result = {}
    for k, v in items:
        require(k not in result, "duplicate member")
        result[k] = v
    return result


def invalid_constant(_):
    raise ValueError("invalid JSON number")


def evaluate(data, expected):
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_constant)
        require(set(doc) == {"head", "results"} and doc["head"]["vars"] == ["answer"]
                and set(doc["head"]) <= {"vars", "link"} and set(doc["results"]) == {"bindings"},
                "result schema")
        links = doc["head"].get("link", [])
        require(type(links) is list and all(type(x) is str for x in links), "invalid head links")
        rows = doc["results"]["bindings"]
        require(isinstance(rows, list) and len(rows) == 1 and set(rows[0]) == {"answer"}, "row count")
        term = rows[0]["answer"]
        require(set(term) == {"type", "datatype", "value"} and term["type"] == "literal"
                and term["datatype"] == XSD_INTEGER, "expected integer")
        value = term["value"]
        require(isinstance(value, str) and re.fullmatch("[+-]?[0-9]{1,128}", value),
                "integer lexical form")
        n = int(value)
        return ("match" if n == expected else "mismatch"), n
    except (ValueError, KeyError, TypeError, IndexError, RecursionError):
        return "invalid_result", None


def compare(root):
    require(root.is_dir() and not root.is_symlink(), "expected a result directory")
    answers = {key+".srj": (key, digest(text.encode()), n) for key, _, text, n in controls()}
    rows = []
    statuses = Counter()
    extra = len({p.name for p in root.iterdir()} - set(answers))
    for name, (key, mark, expected) in answers.items():
        path = root/name
        commitment, observed = None, None
        if not path.is_symlink() and not path.exists():
            status = "missing"
        else:
            try:
                data = read(path, cap=65_536)
                commitment = digest(data)
                status, observed = evaluate(data, expected)
            except (ValueError, OSError):
                status = "unsafe_or_unreadable"
        statuses[status] += 1
        rows.append((key, mark, expected, observed, status, commitment))
    summary = dict(entries=len(answers), extras=extra, outcomes=statuses,
                   complete=extra == 0 and statuses["match"] == len(answers))
    fields = "key query_sha256 expected observed status result_sha256".split()
    return summary, {"verdicts.tsv": lines(fields, rows), "review.json": canonical(summary)}
