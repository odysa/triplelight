"""Check the frozen design, reference classes, output commitments and call order."""
from collections import Counter, namedtuple
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re

ROOT = Path(__file__).resolve().parent
QUERIES = ("ordered", "set", "bag", "full")
SHAPES = ("upper", "lower", "zip", "tie", "pristine", "unrelated", "sparse", "skew")
CASES = tuple(f"{s}-{n}" for s in SHAPES for n in
              ((64, 128, 256, 257, 512, 1024) if s in ("upper", "lower") else (128, 257, 1024)))
ORDER = "AD DA DA AD DA AD AD DA AD DA DA AD".split()
JOBS = tuple((stage, b, i, arm)
             for stage, order in (("qualification", ["AD"]), ("measured", ORDER))
             for b, pair in enumerate(order) for i, arm in enumerate(pair))
SCREEN = dict(primary_median_max="1/2", primary_wins_min=11,
              other_cases_geomean_max="21/20", control_geomean_max="21/20")
REF = "case input query rows jena_sha256 bindings_sha256"
SESSION = "stage block position arm elapsed_cs peak_bytes"
CALL = ("stage block position arm case rank open_ns pass slot query query_ns encode_ns "
        "bytes native_sha256 bindings_sha256")
Run = namedtuple("Run", "wall_cs peak_bytes open_ns")
Call = namedtuple("Call", "case query repetition slot ns encode")
Answer = namedtuple("Answer", "native bindings size rows logical")


def check(condition, why):
    if not condition:
        raise ValueError(why)


def digest(body):
    return sha256(body).hexdigest()


def verify_manifest():
    expected = {q + ".rq" for q in QUERIES} | {
        "plan.json", "references.tsv", "sessions.tsv", "calls.tsv.gz", "jena.json.gz",
        "evidence.py", "replay.py", "test_replay.py", "README.md", "report.json", "breakdown.tsv"
    }
    for line in (ROOT / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        sig, name = line.split("  ")
        check(name in expected, "manifest file set")
        expected.remove(name)
        file = ROOT / name
        check(file.is_file() and not file.is_symlink() and digest(file.read_bytes()) == sig,
              "manifest content differs")
    check(not expected, "incomplete manifest")


def strict_json(data):
    def distinct(items):
        obj = dict(items)
        check(len(obj) == len(items), "duplicate JSON key")
        return obj

    def invalid(value):
        raise ValueError("nonfinite token")

    return json.loads(data, object_pairs_hook=distinct, parse_constant=invalid)


def rows(name, header):
    data = (ROOT / name).read_bytes()
    if name.endswith(".gz"):
        data = gzip.decompress(data)
    table = data.decode("ascii").splitlines()
    check(table and table[0] == header.replace(" ", "\t"), "column schema")
    for line in table[1:]:
        fields = line.split("\t")
        check(len(fields) == len(header.split()), "column count")
        yield fields


def check_plan(plan, texts):
    expected = dict(arms={"A": "original successor",
                          "D": "bound by next addition and test deletions"},
                    cases=list(CASES), queries=list(QUERIES), control="full",
                    primary="upper-1024", screening=SCREEN,
                    qualification=["AD"], measured=ORDER, passes=["first", "warm", "warm"],
                    timeout_seconds=180, workers=1, query_digests={q: digest(texts[q]) for q in QUERIES})
    check(json.dumps(plan, sort_keys=True) == json.dumps(expected, sort_keys=True), "design")


def logical(case):
    shape, size = case.split("-")
    return ("skew" if shape == "skew" else "flat") + "-" + size


def integer(n):
    return {"type": "literal", "value": str(n),
            "datatype": "http://www.w3.org/2001/XMLSchema#integer"}


@lru_cache(None)
def model(group, q):
    """Independent answer shape from logical width and the skew multiplicities."""
    shape, size = group.split("-")
    n = int(size)
    counts = [({0: 257, 9: 16}.get(i % 64, 1) if shape == "skew" else 1) for i in range(n)]
    if q == "set":
        values = [{"n": integer(n)}]
    else:
        key = "x" if q == "full" else "y"
        if key == "x":
            hist = Counter(counts)
            pairs = ((j, sum(m for deg, m in hist.items() if deg > j)) for j in range(max(hist)))
        else:
            pairs = ((n + 2*i, c) for i, c in enumerate(counts))
        values = [{key: {"type": "uri", "value": f"urn:bench:{key}:{i:08d}"},
                   "n": integer(c)} for i, c in pairs]
    return {"head": {"vars": list(values[0])}, "results": {"bindings": values}}


def references(table, texts):
    refs, seen, classes = {}, {}, {}
    index = ((c, q) for c in CASES for q in QUERIES)
    for row, (case, q) in zip(table, index, strict=True):
        name, group, family, count, key, binding = row
        check((name, group, family) == (case, logical(case), q), "reference roster")
        check(re.fullmatch("[0-9a-f]{64}", binding), "binding label")
        expected = model(group, q)
        n = len(expected["results"]["bindings"])
        check(str(n) == count, "reference cardinality")
        if key not in seen:
            raw = texts[key].encode("utf-8")
            check(digest(raw) == key, "Jena bytes")
            seen[key] = strict_json(raw)
        check(seen[key] == expected, "Jena ordered typed rows")
        native = json.dumps(expected, separators=(",", ":")).encode("ascii")
        sig = digest(native)
        check(classes.setdefault(sig, (key, binding)) == (key, binding), "inconsistent class")
        refs[case, q] = Answer(sig, binding, len(native), n, group)
    check(len(classes) == len(seen) == len(texts) == len({x.bindings for x in refs.values()}) == 24,
          "reference class count")
    check(len({x.logical for x in refs.values()}) == 9, "input classes")
    return refs


def positive(text):
    check(re.fullmatch("[1-9][0-9]*", text), "expected a positive integer")
    return int(text)


def study(sessions, calls, refs):
    runs, records, count, bindings = {}, {}, Counter(), Counter()
    iterator = iter(calls)
    for run, (stage, b, pos, arm) in zip(sessions, JOBS, strict=True):
        prefix = [stage, str(b), str(pos), arm]
        check(run[:4] == prefix, "session order")
        elapsed, peak = map(positive, run[4:])
        admissions, selected = [], []
        for step in range(30):
            case = CASES[((step if b % 2 == 0 else 29-step) + 7*b) % 30]
            for rep in range(3):
                for slot in range(4):
                    row = next(iterator, None)
                    check(row is not None, "missing observation")
                    query = QUERIES[(slot + rep + b + step) % 4]
                    check(row[:6] == prefix + [case, str(step)] and
                          row[7:10] == [str(rep), str(slot), query], "call order")
                    opened = positive(row[6])
                    if (rep, slot) == (0, 0):
                        admissions.append(opened)
                    check(opened == admissions[-1], "snapshot open duration")
                    ref = refs[case, query]
                    check(row[12:] == [str(ref.size), ref.native, ref.bindings], "native answer")
                    selected.append(Call(case, query, rep, slot, positive(row[10]), positive(row[11])))
                    count[stage] += 1
                    bindings[stage] += ref.rows
        if stage == "measured":
            runs[b, arm] = Run(elapsed, peak, sum(admissions))
            records[b, arm] = selected
    check(next(iterator, None) is None, "surplus observation")
    check(count == {"qualification": 720, "measured": 8640}, "stage counts")
    for b in range(12):
        check(all(x[:4] == y[:4] for x, y in zip(records[b, "A"], records[b, "D"], strict=True)),
              "paired inputs")
    audit = dict(calls=dict(count), bindings=dict(bindings), references=len(refs),
                 reference_rows=sum(r.rows for r in refs.values()),
                 classes=len({r.native for r in refs.values()}),
                 classes_by_query={q: len({refs[c, q].native for c in CASES}) for q in QUERIES},
                 rows_by_query={q: sum(refs[c, q].rows for c in CASES) for q in QUERIES},
                 logical_classes=dict(sorted(Counter(logical(c) for c in CASES).items())))
    return runs, records, audit


def load():
    check_plan(strict_json((ROOT / "plan.json").read_bytes()),
               {q: (ROOT / (q + ".rq")).read_bytes() for q in QUERIES})
    texts = strict_json(gzip.decompress((ROOT / "jena.json.gz").read_bytes()))
    refs = references(rows("references.tsv", REF), texts)
    return study(rows("sessions.tsv", SESSION), rows("calls.tsv.gz", CALL), refs)
