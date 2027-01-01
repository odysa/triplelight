"""Independent fixed-grid arithmetic on the signed decimal projection."""
from collections import defaultdict
from decimal import Decimal, getcontext
from fractions import Fraction
from pathlib import Path
import hashlib
import json
import statistics
import sys

getcontext().prec = 80

BOUNDS = {200: (10, 15), 1128: (-15, 5), 5130: (125, 275),
          948: (121, 584), 90: (0, 1), 1138: (-1, 0)}


def require(valid, detail):
    if not valid:
        raise ValueError(detail)


def divide(total, n):
    """Nearest even at the highest scale fitting a 96-bit coefficient."""
    value = Fraction(total) / n
    for scale in range(28, -1, -1):
        m = round(value * 10**scale)
        if abs(m) < 2**96:
            return Decimal(f"{m}e-{scale}")
    raise ValueError(value)


def oracle(path):
    require(hashlib.sha256(path.read_bytes()).hexdigest() ==
            "9a017ac7f45d605289ed8e3ed894e7cb3a2d6a9fd01712e2ed7ac9546ce634dd", path)
    rows = defaultdict(list)
    with path.open() as source:
        for line in source:
            p, subject, _, lex = line.split()
            rows[int(p)].append((Decimal(lex), lex, int(subject)))
    answers = {}
    for p, (lo, hi) in BOUNDS.items():
        require(len(rows[p]) == 100000, p)
        for case in (0, 1):
            data = [(v, t, s) for v, t, s in rows[p] if not case or lo <= v < hi]
            values = [v for v, _, _ in data]
            exponent = min(x.as_tuple().exponent for x in values)
            scaled = sum(int(x.scaleb(-exponent)) for x in values)
            total = Decimal(f"{scaled}e{exponent}")
            answers[p, case, "SUM"] = total
            answers[p, case, "AVG"] = divide(total, len(data))
            for op, fn in (("MIN", min), ("MAX", max)):
                target = fn(values)
                subject = fn(s for x, _, s in data if x == target)
                spellings = {t for x, t, s in data if x == target and s == subject}
                require(len(spellings) == 1, (p, case, op, spellings))
                answers[p, case, op] = spellings
    return answers


def check(root, answers):
    outputs = {}
    times = defaultdict(list)
    routes = {}
    for mode in ("arena", "inline", "split"):
        with (root / f"{mode}.tsv").open() as f:
            for line in f:
                name, p, case, op, i, fast, build, ns, raw = line.rstrip().split("\t")
                key = int(p), int(case), op
                expected = answers[key]
                require(name == mode and int(ns) > 0 and int(build) > 0, line)
                require(fast in ("true", "false") and (mode == "split" or fast == "false"), line)
                bucket = mode, key
                require(routes.setdefault(bucket, fast) == fast, line)
                require(len(times[bucket]) == int(i), line)
                times[bucket].append(int(ns))
                binding, = json.loads(raw)["results"]["bindings"]
                term = binding["n"]
                require(term["datatype"] == "http://www.w3.org/2001/XMLSchema#decimal", line)
                text = term["value"]
                ok = text in expected if isinstance(expected, set) else Decimal(text) == expected
                require(ok, (key, text, expected))
                require(outputs.setdefault(key, term) == term, (key, term, outputs[key]))
    require(len(times) == 3 * len(answers) and all(len(v) == 4 for v in times.values()), root)
    for key in answers:
        us = [statistics.median(times[m, key]) / 1000 for m in ("arena", "inline", "split")]
        print(*key, routes["split", key], *us)


if __name__ == "__main__":
    refs = oracle(Path(sys.argv[1]))
    for folder in sys.argv[2:]:
        check(Path(folder), refs)
