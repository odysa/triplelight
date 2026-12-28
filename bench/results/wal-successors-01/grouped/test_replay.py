"""Deterministic positive checks and single-fault controls on in-memory copies."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence as e
import replay as r


def require(condition):
    if not condition:
        raise AssertionError("failed control")


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("an adverse control passed")


def check_inputs():
    plan = e.strict_json((e.ROOT / "plan.json").read_bytes())
    queries = {q: (e.ROOT / (q + ".rq")).read_bytes() for q in e.QUERIES}
    e.check_plan(plan, queries)
    reject(e.check_plan, plan, {**queries, "set": queries["bag"]})
    reject(e.check_plan, {**plan, "primary": "lower-1024"}, queries)
    reject(e.strict_json, '{"a":1,"a":2}')
    reject(e.strict_json, '{"a":NaN}')
    rows = list(e.rows("references.tsv", e.REF))
    texts = e.strict_json(gzip.decompress((e.ROOT / "jena.json.gz").read_bytes()))
    refs = e.references(rows, texts)
    reject(e.references, rows[:-1], texts)
    reject(e.references, rows + [rows[0]], texts)
    key = rows[0][4]
    reject(e.references, rows, {**texts, key: texts[key] + " "})
    changed = deepcopy(rows)
    changed[0][5] = changed[1][5]
    reject(e.references, changed, texts)
    # Supply a matching new byte digest to exercise the logical oracle itself.
    for kind in ("lexical", "type", "uri", "head", "order", "cardinality"):
        body = json.loads(texts[key])
        first = body["results"]["bindings"][0]
        if kind == "lexical":
            first["n"]["value"] = "+1"
        elif kind == "type":
            first["n"]["datatype"] = first["n"]["datatype"].replace("integer", "decimal")
        elif kind == "uri":
            first["y"]["value"] = "urn:bench:y:00000063"
        elif kind == "head":
            body["head"]["vars"].reverse()
        elif kind == "order":
            body["results"]["bindings"].reverse()
        else:
            body["results"]["bindings"].pop()
        raw = json.dumps(body)
        swap = e.digest(raw.encode())
        modified = {k: v for k, v in texts.items() if k != key}
        modified[swap] = raw
        altered = [[swap if v == key else v for v in row] for row in rows]
        reject(e.references, altered, modified)
    return refs


def check_study(refs):
    sessions = list(e.rows("sessions.tsv", e.SESSION))
    calls = list(e.rows("calls.tsv.gz", e.CALL))
    runs, pairs, audit = e.study(sessions, calls, refs)
    require(audit["reference_rows"] == 26700 and audit["classes"] == 24)
    require(audit["bindings"] == {"qualification": 160200, "measured": 1922400})
    require(sum(map(len, pairs.values())) == 8640 and len(runs) == 24)
    require(runs[0, "A"].open_ns == sum(int(row[6]) for row in calls[720:1080:12]))
    reject(e.study, sessions[::-1], calls, refs)
    reject(e.study, sessions[:-1], calls, refs)
    reject(e.study, sessions, calls[:-1], refs)
    reject(e.study, sessions, calls + [calls[0]], refs)
    bad = [row.copy() for row in sessions]
    bad[2][4] = "0"
    reject(e.study, bad, calls, refs)
    bad[2] = sessions[2][:-1] + ["-2"]
    reject(e.study, bad, calls, refs)
    for index, column, value in ((1, 0, "measured"), (719, 14, "0"*64), (720, 1, "9"),
                                 (720, 2, "1"), (720, 3, "D"), (720, 4, "lower-64"),
                                 (720, 5, "1"), (721, 6, "1"), (721, 7, "2"),
                                 (721, 8, "0"), (721, 9, "bag"), (720, 10, "0"),
                                 (720, 11, "1.0"), (720, 12, "1"),
                                 (720, 13, calls[721][13]), (720, 14, calls[721][14])):
        row = calls[index]
        old = row[column]
        require(old != value)
        row[column] = value
        reject(e.study, sessions, calls, refs)
        row[column] = old
    # A valid change to a qualification duration must leave all measured data untouched.
    calls[0][10] = "999999999"
    require(e.study(sessions, calls, refs) == (runs, pairs, audit))


def check_arithmetic():
    require([r.rank([1, 2, 3, 4, 5, 6], p) for p in (50, 95, 99)] == [3, 6, 6])
    require(r.rank(list(range(1, 241)), 99) == 238)
    a, d = [1]*6 + [100]*6, [2]*6 + [101]*6
    v = r.ratio_summary(a, d)
    require(v["median"] == 1.505 and v["median"] != v["D_median"]/v["A_median"])
    test = {("pool", label): [([20], [21])]*12 for label in ("rest", "controls")}
    test["pool", "main"] = [([2], [1])]*11 + [([1], [1])]
    require(all(r.screening(test).values()))
    test["pool", "main"][0] = ([2], [2])
    test["pool", "rest"][1] = ([20], [22])
    require(r.screening(test) == dict(primary_median=True, primary_wins=False,
                                      other_cases=False, controls=True))
    test["pool", "main"] = [([3], [2])]*12
    require(not r.screening(test)["primary_median"] and r.screening(test)["primary_wins"])
    test["pool", "controls"][0] = ([20], [22])
    require(not r.screening(test)["controls"])


if __name__ == "__main__":
    check_study(check_inputs())
    check_arithmetic()
    print("Reference, schedule, qualification isolation, rank and gate controls passed.")
