"""Three-arm matched replay. Reads the shared grouped-query evidence, without executing queries."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from math import prod
from pathlib import Path
from statistics import geometric_mean
import argparse
import gzip
import json
import sys

ROOT = Path(__file__).resolve().parent
SHARED = ROOT.parent / "grouped"
ORDER = "ABO OBA BOA AOB BAO OAB AOB BOA OAB BAO OBA ABO".split()
JOBS = tuple((stage, b, pos, arm)
             for stage, seq in (("qualification", ["AOB"]), ("measured", ORDER))
             for b, arms in enumerate(seq) for pos, arm in enumerate(arms))
RATIOS = ("B/O", "B/A", "O/A")
FILES = ("ordered.rq", "set.rq", "bag.rq", "full.rq", "evidence.py", "replay.py",
         "references.tsv", "jena.json.gz")


def verify_files():
    expected = {"README.md", "plan.json", "calls.tsv.gz", "sessions.tsv", "confirm.py",
                "test_confirm.py", "report.json", "breakdown.tsv.gz"}
    for line in (ROOT / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        sig, name = line.split("  ")
        if name not in expected or (ROOT / name).is_symlink():
            raise ValueError("invalid manifest entry")
        expected.remove(name)
        if sha256((ROOT / name).read_bytes()).hexdigest() != sig:
            raise ValueError("manifest digest")
    if expected:
        raise ValueError("incomplete manifest")


def shared_digests():
    return {n: sha256((SHARED / n).read_bytes()).hexdigest() for n in FILES}


if __name__ == "__main__" and len(sys.argv) == 1:
    verify_files()
PLAN = (ROOT / "plan.json").read_bytes()
if shared_digests() != json.loads(PLAN)["shared_digests"]:
    raise ValueError("shared references differ")
sys.path.insert(0, str(SHARED))
import evidence as e
import replay as grouped


def check_plan(plan):
    gates = dict(e.SCREEN, enabled_ratios=list(RATIOS[:2]), additional_shape_ratio=RATIOS[2],
                 pristine_geomean_max="21/20", unrelated_geomean_max="21/20")
    expected = dict(arms={"A": "original", "O": "candidate unset", "B": "candidate TL_WAL_SEEK=bounded"},
                    qualification=["AOB"], measured=ORDER, queries=list(e.QUERIES),
                    passes=["first", "warm", "warm"], primary="upper-1024", control="full",
                    screening=gates, timeout_seconds=180, workers=1, shared_digests=shared_digests())
    e.check(json.dumps(plan, sort_keys=True) == json.dumps(expected, sort_keys=True), "plan")
    e.check(len(set(ORDER)) == 6 and set(Counter(ORDER).values()) == {2}, "balance")


def rows(name, header):
    data = (ROOT / name).read_bytes()
    if name.endswith(".gz"):
        data = gzip.decompress(data)
    lines = data.decode("ascii").splitlines()
    e.check(lines and lines[0] == header.replace(" ", "\t"), "schema")
    for line in lines[1:]:
        fields = line.split("\t")
        e.check(len(fields) == len(header.split()), "column count")
        yield fields


def references():
    texts = e.strict_json(gzip.decompress((SHARED / "jena.json.gz").read_bytes()))
    return e.references(e.rows("references.tsv", e.REF), texts)


def collect(sessions, calls, refs):
    runs, records, audit = {}, {}, {}
    iterator = iter(calls)
    for session, (stage, b, pos, arm) in zip(sessions, JOBS, strict=True):
        prefix = [stage, str(b), str(pos), arm]
        e.check(session[:4] == prefix, "session")
        elapsed, peak = map(e.positive, session[4:])
        counts = audit.setdefault(stage, {}).setdefault(arm, Counter())
        counts["workers"] += 1
        admissions, selected = [], []
        for step in range(30):
            case = e.CASES[((step if b % 2 == 0 else 29-step) + 7*b) % 30]
            for rep in range(3):
                for slot in range(4):
                    q = e.QUERIES[(slot + rep + b + step) % 4]
                    row = next(iterator, None)
                    e.check(row and row[:6] == prefix + [case, str(step)] and
                            row[7:10] == [str(rep), str(slot), q], "call order")
                    opened = e.positive(row[6])
                    if (rep, slot) == (0, 0):
                        admissions.append(opened)
                    e.check(opened == admissions[-1], "snapshot duration")
                    ref = refs[case, q]
                    e.check(row[12:] == [str(ref.size), ref.native, ref.bindings], "answer")
                    counts["bindings"] += ref.rows
                    counts["warm" if rep else "first"] += 1
                    selected.append(e.Call(case, q, rep, slot, e.positive(row[10]), e.positive(row[11])))
        counts["openings"] += len(admissions)
        if stage == "measured":
            runs[b, arm] = e.Run(elapsed, peak, sum(admissions))
            records[b, arm] = selected
    e.check(next(iterator, None) is None, "surplus observation")
    for b in range(12):
        for triple in zip(*(records[b, a] for a in "AOB"), strict=True):
            e.check(len({x[:4] for x in triple}) == 1, "matched calls")
    return runs, records, audit


def paired_order(stats, a, d, ratio):
    # The shared two-arm code uses its own order. Replace both order summaries.
    stats = dict(stats)
    del stats["AD_gm"], stats["DA_gm"]
    first = [s.index(ratio[0]) < s.index(ratio[2]) for s in ORDER]
    for flag, label in ((True, "num_first_gm"), (False, "den_first_gm")):
        stats[label] = geometric_mean(y/x for x, y, z in zip(a, d, first, strict=True) if z == flag)
    return {k.replace("A_median", "den_median").replace("D_median", "num_median"): v
            for k, v in stats.items()}


def screen(buckets, ratio):
    result = grouped.screening(buckets) if ratio in RATIOS[:2] else {}
    for shape in ("pristine", "unrelated"):
        xs = grouped.exact(buckets["shape", shape])
        result[shape] = prod(xs) <= Fraction(21, 20) ** len(xs)
    return result


def extremes(pairs, warm):
    rows = []
    for b in range(12):
        for index, (x, y) in enumerate(zip(pairs[b, "A"], pairs[b, "D"], strict=True)):
            if bool(x.repetition) == warm:
                rows.append(dict(block=b, order=ORDER[b], index=index, case=x.case, query=x.query,
                                 repetition=x.repetition, den_ns=x.ns, num_ns=y.ns,
                                 ratio=y.ns/x.ns, delta_ns=y.ns-x.ns))
    return {k: max(rows, key=lambda item: item[k]) for k in ("ratio", "delta_ns")}


def analyze(runs, records, audit):
    report, table = dict(verified=audit), []
    for ratio in RATIOS:
        num, _, den = ratio
        # Map this contrast to the denominator and numerator slots of the shared summarizer.
        pairs = {(b, slot): records[b, arm] for b in range(12) for slot, arm in (("A", den), ("D", num))}
        process = {}
        for field in e.Run._fields:
            a, d = ([getattr(runs[b, arm], field) for b in range(12)] for arm in (den, num))
            process[field] = paired_order(grouped.ratio_summary(a, d), a, d, ratio)
        result = report[ratio] = dict(process=process)
        for warm in (False, True):
            period = "warm" if warm else "first"
            result[period + "_largest_call_losses"] = extremes(pairs, warm)
            for encoded in (False, True):
                endpoint = "query_json" if encoded else "query"
                buckets = grouped.times(pairs, warm, encoded)
                pooled = {}
                for (kind, name), values in sorted(buckets.items()):
                    a, d = grouped.series(values)
                    stats = paired_order(grouped.score(values), a, d, ratio)
                    table.append(dict(ratio=ratio, period=period, endpoint=endpoint,
                                      scope=kind, name=name, **stats))
                    if ((kind == "pool" and name in ("all", "main", "rest", "controls", "other_shapes"))
                            or (kind == "shape" and name in ("pristine", "unrelated"))
                            or (kind in ("case", "objects") and name == "pristine-128")):
                        key = "objects_pristine-128" if kind == "objects" else name
                        pooled[key] = {k: stats[k] for k in
                                       ("n", "median", "gm", "losses", "call_losses", "call_ties",
                                        "p50_median", "p95_median", "p99_median")}
                result[period + "_" + endpoint] = pooled
                if warm and not encoded:
                    result["screen"] = screen(buckets, ratio)
                    result["weighting"] = grouped.sensitivity(buckets)
    return grouped.rounded(report), grouped.rounded(table)


def render():
    check_plan(e.strict_json(PLAN))
    trial = collect(rows("sessions.tsv", e.SESSION), rows("calls.tsv.gz", e.CALL), references())
    summary, table = analyze(*trial)
    lines = ["\t".join(table[0])] + ["\t".join(map(str, row.values())) for row in table]
    return json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n", "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", choices=["report", "breakdown"])
    choice = parser.parse_args().show
    report, table = render()
    if choice:
        sys.stdout.write(report if choice == "report" else table)
        return
    e.check(report.encode() == (ROOT / "report.json").read_bytes(), "report differs")
    e.check(table.encode() == gzip.decompress((ROOT / "breakdown.tsv.gz").read_bytes()), "table differs")
    result = json.loads(report)
    print(json.dumps({ratio: result[ratio]["screen"] for ratio in RATIOS}, sort_keys=True))


if __name__ == "__main__":
    main()
