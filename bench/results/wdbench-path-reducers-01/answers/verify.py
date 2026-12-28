"""Check published WDBench answer commitments. No query execution or private data."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent.parent
HISTORY = "b0a0eda5af4ac80bd55657a6d2b9495ca4a3cd3e62de55906afbfe1b74aea2aa"
FULL = "29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e"
ORDER = ("c2rpqs/234", "multiple_bgps/677", "c2rpqs/117", "c2rpqs/222")
TARGETS = ORDER[2:]
HISTORICAL = ("paths/216", "paths/213", "multiple_bgps/677", "paths/10")
PANEL = HISTORICAL + TARGETS
WIDTH = (2, 3, 2, 3)
TRIPLES = 1_253_567_798
PREFIX = "wdbench-hdt-tail/"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate field")
    return result


def invalid(_):
    raise ValueError("unsupported number")


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=invalid, parse_float=invalid)


def checked(file, pin):
    data = file.read_bytes()
    require(hashlib.sha256(data).hexdigest() == pin, "changed evidence in " + file.name)
    return data


def history(repo=REPO):
    """Trace the six single-view identities and the separate Jena check control."""
    report = decode(checked(HERE / "public.json", HISTORY))
    files = {name: checked(repo / "bench/results" / name, pin) for name, pin in report["files"].items()}
    tail = decode(files[PREFIX + "registration.json"])
    answers = decode(files[PREFIX + "answers.json"])
    verified = decode(files[PREFIX + "verified.json"])
    require(tail["expected_triples"] == TRIPLES and tail["graph_variant"] == "derived-55-v1", "graph")
    require(verified["answers"] == report["files"][PREFIX + "answers.json"], "answer pin")
    for name, pin in verified["source"].items():
        checked(repo / "bench/vldb/crj/reference/tail" / name, pin)
    checked(repo / "bench/vldb/wdbench/jena/HdtVariant.java", tail["sources"]["HdtVariant.java"])
    replay = json.loads(files[PREFIX + "development.jsonl"].splitlines()[-1], object_pairs_hook=unique)
    totals = {key: rows for key, _, rows, _ in replay["completed"]}
    require(replay["status"] == "complete" and replay["attempt"] == "replay"
            and replay["plan_sha256"] == verified["private_plan"], "no completed replay")
    require(len(replay["completed"]) == len(totals) == 158 and
            set(totals) == set(tail["query_sha256"]) == set(answers), "tail roster")
    require(set(tail["keys"] + tail["held_controls"] + tail["extra_targets"]) == set(answers)
            and len(tail["keys"]) == 138 and len(tail["extra_targets"]) == 2, "tail partition")
    require(set(PANEL).intersection(answers) == set(PANEL).intersection(tail["keys"]) == set(TARGETS),
            "supplement scope")
    require(all(totals[key] == answers[key][0] for key in TARGETS), "supplement lengths")

    mapped, original = [decode(files[f"vldb-wave75/{name}.json"]) for name in ("derived", "original")]
    for pack in (mapped, original):
        require(pack["manifest_sha256"] == FULL and pack["hdt_sha256"] == tail["hdt_sha256"]
                and pack["base_sha256"] == tail["index_sha256"], "query or HDT identity")
        require(len(pack["modes"]["jena"]["outcomes"]) == 2658 and pack["limits"]["timeout_s"] == 60,
                "historical scope")
    require(mapped["graph"] == tail["graph_variant"] and original["graph"] == "original-hdt"
            and mapped["mapping_sha256"] == tail["mapping_sha256"], "variant")
    direct, sensitivity = [pack["modes"]["jena"]["outcomes"] for pack in (mapped, original)]
    controls = tail["held_controls"]
    require(ORDER[0] in controls and len(controls) == report["control_matches"] == 18
            and all(direct[key] == answers[key] for key in controls), "tail controls")
    expected = {ORDER[0]: direct[ORDER[0]]}
    require(set(report["references"]) == set(PANEL), "historical panel")
    for key, row in report["references"].items():
        supplement = key in TARGETS
        if supplement:
            require(direct[key] == sensitivity[key] == "timeout", "lost Jena timeout")
        else:
            require(type(direct[key]) is list and direct[key] == sensitivity[key], "ARQ disagreement")
        expected[key] = answers[key] if supplement else direct[key]
        require(row == dict(typed=expected[key], both_jena="timeout" if supplement else "complete",
                            source="supplement" if supplement else "jena"), "answer provenance")
    require(sum(expected[key][0] for key in PANEL) == report["rows"] == 21035, "historical row count")

    # The older ten-case Jena study checks the external control only.
    studies = []
    for name in ("wd-arq-01/coverage.tsv", "wd-saturation-01/answers/indexed.tsv"):
        studies.append(list(csv.DictReader(files[name].decode().splitlines(), delimiter="\t")))
    first, second = [[row["case"] for row in study] for study in studies]
    require(first == second and len(set(first)) == len(first) == 10 and first[0] == ORDER[0]
            and sorted(set(first).intersection(PANEL)) == report["other_arq_overlap"] == [], "ARQ scope")
    control = studies[1][0]
    require(control["status"] == "complete" and control["query_sha256"] == tail["query_sha256"][ORDER[0]]
            and [int(control["rows"]), control["typed_sha256"]] == expected[ORDER[0]], "external control")
    lengths = decode(files["wd-cardinality-paths/registration.json"])
    require(set(PANEL).isdisjoint(lengths["roster"]) and set(PANEL).isdisjoint(lengths["controls"]),
            "cardinality scope")
    require(all(json.dumps(key).encode() not in files["wd-hdt-witness/supplement.json"] for key in PANEL),
            "unexpected later witness")
    return expected


def exact(row, fields):
    require(type(row) is dict and set(row) == set(fields.split()), "wrong record fields")


def natural(n):
    return type(n) is int and 0 <= n < 1 << 63


def proof(row, expected, width):
    exact(row, "case status typed counters structure")
    pair = row["typed"]
    require(type(pair) is list and pair == expected and natural(pair[0]), "typed answer mismatch")
    counters = row["counters"]
    require(type(counters) is list and len(counters) == 4 and all(map(natural, counters))
            and counters[0] + counters[1] > 0, "missing index activity or invalid counters")
    shape = row["structure"]
    exact(shape, "distinct maximum literal_occurrences")
    require(all(map(natural, shape.values())), "non-integer structure")
    distinct, maximum = shape["distinct"], shape["maximum"]
    # One key has the maximum multiplicity, all others occur at least once.
    require(distinct > 0 and maximum > 0 and distinct + maximum - 1 <= pair[0] <= distinct * maximum,
            "impossible multiplicities")
    if row["case"] == "c2rpqs/222":
        require((distinct, maximum) == (6553, 28), "power multiplicity pattern")
    require(shape["literal_occurrences"] <= width * pair[0], "too many literal occurrences")


def _round(doc, expected, deadline):
    """Grade a redacted receipt. A valid receipt may report zero newly covered cases."""
    exact(doc, "profile graph_triples timeout_s integrity controls_passed qualified records")
    require(doc["profile"] == "augmented" and doc["graph_triples"] == TRIPLES and doc["timeout_s"] == deadline
            and natural(doc["graph_triples"]) and natural(doc["timeout_s"]), "different protocol")
    require(doc["integrity"] is True, "incomplete custody")
    rows = doc["records"]
    require(type(rows) is list and len(rows) == 4, "expected four assignments")
    gate = True
    credited = []
    for i, (row, key) in enumerate(zip(rows, ORDER, strict=True)):
        require(type(row) is dict and row.get("case") == key, "wrong assignment order")
        status = row.get("status")
        require(type(status) is str and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,47}", status),
                "invalid status label")
        require((status == "unissued") == (not gate), "assignment after failure or skipped attempt")
        if status == "match":
            proof(row, expected[key], WIDTH[i])
            if i >= 2:
                credited.append(key)
        else:
            exact(row, "case status")
            require(status.lower() not in {"ok", "complete", "success", "match", "matched", "pass", "qualified"},
                    "ambiguous failure label")
            if i < 2:
                gate = False
    require(doc["controls_passed"] is gate, "incorrect control grade")
    require(doc["qualified"] == credited, "incorrect follow-up qualifications")
    return credited


def verify_followup(doc, expected):
    return _round(doc, expected, 1800)


def receipt(file):
    require(not file.is_symlink(), "symlinked receipt")
    if not file.exists():
        return None
    require(file.is_file() and file.stat().st_size <= 16384, "invalid receipt size")
    doc = decode(file.read_bytes())
    require(type(doc) is dict, "invalid receipt")
    return doc


def display(doc, credits):
    return dict(timeout_s=doc["timeout_s"], controls_passed=doc["controls_passed"],
                qualified=credits, outcomes={row["case"]: row["status"] for row in doc["records"]})


def reconcile(expected, followup=None, extension=None):
    """Keep each round's verdict. Count each supported identity at most once."""
    result = dict(historical_direct=list(HISTORICAL), historical_hdt=list(TARGETS),
                  panel_queries=len(PANEL), followup=None, extension=None)
    credited, conflicts = set(), []
    if followup is not None:
        first = verify_followup(followup, expected)
        result["followup"] = display(followup, first)
        credited.update(first)
    if extension is not None:
        require(followup is not None, "extension without parent")
        before = followup["records"]
        require(all(r["status"] == "match" for r in before[:3]) and
                before[3]["status"] in ("timeout", "exchange_deadline"), "ineligible parent")
        later = _round(extension, expected, 10800)
        result["extension"] = display(extension, later)
        credited.update(later)
        for old, new in zip(before, extension["records"], strict=True):
            if old["status"] != "match":
                continue
            if new["status"] == "match":
                # The typed pair has already matched the same historical reference.
                require(new["structure"] == old["structure"], "contradictory repeated structure")
            elif new["status"].lower() in ("mismatch", "reader_disagreement"):
                conflicts.append(new["case"])
                credited.discard(new["case"])
    direct = [k for k in PANEL if k in HISTORICAL or k in credited]
    result.update(conflicts=conflicts, covered=direct, direct_queries=len(direct),
                  direct_rows=sum(expected[k][0] for k in direct),
                  panel_rows=sum(expected[k][0] for k in PANEL))
    return result


def verify(repo=REPO, directory=HERE):
    return reconcile(history(repo), receipt(directory / "followup.json"),
                     receipt(directory / "extension.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=REPO, help="checkout with the published receipts")
    print(json.dumps(verify(parser.parse_args().repo), sort_keys=True))
