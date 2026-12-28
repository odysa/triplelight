"""Reconcile selected reference commitments with every timed Sat8 assignment."""

import csv
from collections import Counter
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parent
EARLIER = "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da"
HISTORY = "f111cfae142f75e46a9f5334ccf4a716bb591add97986ca1263ddc569c525965"
SESSIONS = "6d21172287d3ad2b6545954b70b94da4626c172ae5eff2f9cd6e0164021a86b5"
V3 = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
COLUMNS = (
    "case", "query_sha256", "status", "rows", "typed_sha256",
    "wire_bytes", "wire_sha256", "forward", "reverse", "fallback", "index_emitted",
)
MODES = ("ids", "http")
STARTS = ("cold", "repeat")


def require(test, reason):
    if not test:
        raise ValueError(reason)


def pinned(file, expected):
    data = file.read_bytes()
    require(sha256(data).hexdigest() == expected, f"changed evidence in {file.name}")
    return data.decode("utf-8")


def table(raw, columns=None):
    data = csv.DictReader(StringIO(raw), delimiter="\t")
    if columns is not None:
        require(tuple(data.fieldnames) == columns, "column change")
    rows = list(data)
    require(all(None not in r and None not in r.values() for r in rows), "short or wide row")
    return rows


def number(text, maximum=(1 << 63) - 1):
    require(re.fullmatch("0|[1-9][0-9]*", text) and int(text) <= maximum, "number outside limit")
    return int(text)


def matching(row, reference):
    key = row["case"]
    require(row["query_sha256"] == reference["query_sha256"][key], "different input")
    if row["status"] != "complete":
        require(re.fullmatch("[a-z][_a-z0-9]*", row["status"]), "invalid failure")
        require(all(row[name] == "-" for name in COLUMNS[3:]), "incomplete evidence")
        return False
    require(number(row["wire_bytes"], 512 << 20) > 0, "missing frame")
    require(number(row["forward"]) + number(row["reverse"]) > 0, "index bypass")
    for key_count in ("fallback", "index_emitted"):
        number(row[key_count])
    for field in ("typed_sha256", "wire_sha256"):
        require(re.fullmatch("[0-9a-f]{64}", row[field]), "digest")
    return [number(row["rows"], 1_000_000), row["typed_sha256"]] == reference["answers"][key]


def qualify(indexed, prior, reference, order):
    cases = order["cases"]
    require(order["reference_sha256"] == V3 and order["timing_slots"] == 2560, "study mismatch")
    require(len(cases) == len(set(cases)) == 10 and cases[0] == "c2rpqs/234", "roster")
    require(set(reference["answers"]) == set(cases), "reference scope")
    require(reference["graph_variant"] == "derived-55-v1" and
            reference["expected_triples"] == 1_253_567_798, "other graph")
    for data in (prior, indexed):
        require([r["case"] for r in data] == cases, "order or cardinality")
    old, new = set(), set()
    for i, (before, now) in enumerate(zip(prior, indexed)):
        key = before["case"]
        require(number(before["reference_rows"]) == reference["answers"][key][0], "old count")
        expected = "pass" if i == 0 else "match"
        require(before["projected"] == expected, "projection")
        require(before["mapped"] in (expected, "incomplete/timeout"), "older full graph")
        if before["mapped"] == expected:
            old.add(key)
        if matching(now, reference):
            new.add(key)
    require(len(old) == 5 and cases[0] in old and cases[0] in new, "control")
    return old, new


def support(sessions, cases, valid, reference):
    counts = Counter()
    for s in sessions:
        require(len(s["samples"]) == 10, "session length")
        mode, start = s["mode"], s["cache"]
        require(mode in MODES and start in STARTS, "API or start")
        for r in s["samples"]:
            key = r["case"]
            require(r["status"] == "ok" and r["reference"] == "match", "registration grade")
            require(type(r["typed_rows"]) is int and
                    r["typed_rows"] == reference["answers"][key][0], "recorded count")
            counts[mode, start, key] += 1
    require(counts == {(m, s, k): 64 for m in MODES for s in STARTS for k in cases}, "coverage")
    return tuple(sum(counts[m, s, k] for k in valid) for m in MODES for s in STARTS)


def derive(receipt):
    base = ROOT.parent.parent
    reference = json.loads(pinned(base / "crj-reference/independent-v1.json", EARLIER))
    prior = table(pinned(base / "wd-arq-01/coverage.tsv", HISTORY))
    order = json.loads((ROOT.parent / "replay/order.json").read_bytes())
    raw = pinned(ROOT.parent / "replay/data/sessions.jsonl", SESSIONS)
    sessions = [json.loads(line) for line in raw.splitlines()]
    require(len(sessions) == 256, "session count")
    cases = order["cases"]
    old, new = qualify(table(receipt, COLUMNS), prior, reference, order)
    output = ["check\tkeys\trows\tids_cold\tids_repeat\thttp_cold\thttp_repeat"]
    for group, keys in (("earlier", old), ("indexed", new), ("additional", new - old),
                        ("either", old | new), ("uncovered", set(cases) - (old | new))):
        cells = support(sessions, cases, keys, reference)
        rows = sum(reference["answers"][k][0] for k in keys)
        output.append("\t".join(map(str, (group, len(keys), rows, *cells))))
    return "\n".join(output) + "\n"


if __name__ == "__main__":
    receipt = pinned(ROOT / "indexed.tsv", "93d9f76f02ed89e5734e2f10cc0eba9b69e18aad75250f3867dd6f5ff0f4f352")
    derived = derive(receipt)
    require(derived.encode() == (ROOT / "counts.tsv").read_bytes(), "coverage changes")
    print(derived, end="")
