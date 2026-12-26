#!/usr/bin/env python3
"""Retrospective binary64 sensitivity on the frozen aggregate challenge, without an engine."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from itertools import permutations
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fixture
from fixture import require
from folds import XSD, bindings, numeric


def sums(xs):
    """One left fold, two compensated variants and one final rounding of the exact sum."""
    ordinary = kahan = lost = correction = 0.0
    for x in xs:
        previous = ordinary
        ordinary += x
        if abs(previous) >= abs(x):
            correction += (previous - ordinary) + x
        else:
            correction += (x - ordinary) + previous
        adjusted = x - lost
        next_sum = kahan + adjusted
        lost = (next_sum - kahan) - adjusted
        kahan = next_sum
    return dict(left=ordinary, kahan=kahan, neumaier=ordinary + correction,
                rational=float(sum(map(Fraction, xs))))


def operands(terms, distinct):
    # All inputs are xsd:double. Keep lexical identity until after DISTINCT.
    return tuple(map(float, dict.fromkeys(terms) if distinct else terms))


@lru_cache(maxsize=512)
def trees(seq):
    """Enumerate every association of this fixed sequence, including repeated answers."""
    if len(seq) == 1:
        return seq
    return tuple(a + b for cut in range(1, len(seq))
                 for a in trees(seq[:cut]) for b in trees(seq[cut:]))


def envelope(terms, distinct):
    require(0 < len(terms) <= 6, "outside bounded fixture")
    values = operands(terms, distinct)
    total = sum(map(Fraction, values))
    orders = Counter(operands(seq, distinct) for seq in set(permutations(terms)))
    paths = {}
    disagreements = Counter()
    associations = Counter()
    for seq, weight in orders.items():
        for output in trees(seq):
            associations[repr(output)] += weight
        results = sums(seq)
        for model, answer in results.items():
            paths.setdefault(model, Counter())[repr(answer)] += weight
            disagreements[model] += weight * (answer.hex() != results["left"].hex())
    return dict(rows=len(terms), arguments=len(values), raw_orders=sum(orders.values()),
                numeric_orders=len(orders), orders_per_sequence=sorted(set(orders.values())),
                exact_sum=str(total), exact_avg=str(total / len(values)), sums=paths,
                binary_trees=associations, changed_from_left=disagreements,
                descending_left=repr(sums(sorted(values, reverse=True))["left"]))


def source():
    graph = (fixture.HERE / "source.nt").read_text().splitlines()
    pattern = re.compile(r'<urn:s> <urn:d> "([^"]+)"\^\^<' + re.escape(XSD) + r'double> \.$')
    terms = tuple(m[1] for line in graph if (m := pattern.fullmatch(line)))
    copies = sum(line.startswith("<urn:s> <urn:copy> ") for line in graph)
    require(len(terms) == 3 and len(set(map(float, terms))) == 3 and copies == 2
            and all(math.isfinite(float(t)) and float(t) and Fraction(Decimal(t)) == Fraction(float(t))
                    for t in terms), "unexpected double inputs or conversion loss")
    return terms, copies


def tie_control(terms):
    # Model only. This extra spelling does not occur in the frozen graph.
    text = min(terms, key=lambda t: abs(float(t)))
    alias = format(float(text), ".17e")
    values = (text, alias, text)
    unique = operands(values, True)
    require(len(unique) == 2 and unique[0] == unique[1], "invalid lexical tie control")
    return dict(lexical=values, rows=len(values), rdf_distinct=len(unique),
                rdf_sum=sums(unique)["rational"], numeric_sum=sums(set(unique))["rational"])


def read_answer(raw, columns):
    result = bindings(raw)
    require(result["names"] == sorted(columns) and len(result["rows"]) == 1
            and result["rows"][0].keys() == set(columns), "expected one fully bound row")
    row = result["rows"][0]
    require(all(cell.get("datatype") == XSD + "double" and numeric(cell) is not None
                for cell in row.values()), "expected finite typed doubles")
    return {k: row[k]["value"] for k in columns}


def numbers(row):
    # Unlike float equality, hexadecimal strings distinguish the two zero signs.
    return {k: float(v).hex() for k, v in row.items()}


def classify(row, reference):
    require(row.keys() == reference.keys(), "different projections")
    if row == reference:
        return "strict"
    if numbers(row) != numbers(reference):
        return "numeric"
    return "lexical_zero" if all(float(v) == 0 for k, v in row.items()
                                 if v != reference[k]) else "other_lexical"


def inspect_row(row, reference, model):
    verdict = classify(row, reference)
    exact = {k: float(Fraction(model["exact_sum" if k == "s" else "exact_avg"])).hex()
             for k in row}
    value = numbers(row)
    target = numbers(reference)
    signed_match = value == target
    exact_match = exact == target
    mean_ok = ("a" not in row
               or value["a"] == (float(row["s"]) / model["arguments"]).hex())
    return dict(terms=row, versus_jena=verdict, signed_match=signed_match,
                left_possible=mean_ok and repr(float(row["s"])) in model["sums"]["left"],
                avg_inconsistent=not mean_ok, rounded_exact=value == exact,
                exact_signed_gain=exact_match and not signed_match,
                exact_signed_loss=signed_match and not exact_match)


def report():
    require(sys.float_info.mant_dig == 53 and sys.float_info.max_exp == 1024,
            "binary64 required")
    _, queries, responses = fixture.registered()
    terms, copies = source()
    models = {"single": envelope(terms, False), "expanded": envelope(terms * copies, False),
              "expanded_distinct": envelope(terms * copies, True)}
    cases = {}
    counts = {arm: Counter() for arm in responses}
    for key in queries:
        if not key.startswith("d-"):
            continue
        wrapper, mode = key[2:].rsplit("-", 1)
        # Of these registered wrappers only the unfiltered copy join duplicates every value.
        model = "single"
        if wrapper == "multi":
            model = "expanded_distinct" if mode == "distinct" else "expanded"
        columns = ("s", "a") if mode == "both" else ("s",)
        rows = {arm: read_answer(out[key], columns) for arm, out in responses.items()}
        observations = {}
        for arm, row in rows.items():
            info = inspect_row(row, rows["jena"], models[model])
            observations[arm] = info
            count = counts[arm]
            count["cases"] += 1
            count[info["versus_jena"]] += 1
            for name, value in info.items():
                if type(value) is bool:
                    count[name] += value
            if wrapper == "ordered":
                count["ordered_descending"] += repr(float(row["s"])) == models[model]["descending_left"]
            if mode == "distinct":
                count["distinct_" + info["versus_jena"]] += 1
            if mode == "both":
                count["avg_" + classify({"a": row["a"]}, {"a": rows["jena"]["a"]})] += 1
        cases[key] = dict(model=model, observations=observations)
    require(len(cases) == 60, "unexpected double inventory")
    return dict(schema="aggregate-double-order-v1", registration=fixture.PIN, inputs=terms,
                ulp_at_largest=math.ulp(max(map(abs, map(float, terms)))),
                models=models, lexical_control=tie_control(terms), counts=counts, cases=cases)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include every observation and model")
    args = parser.parse_args()
    result = report()
    if args.json:
        print(json.dumps(result, sort_keys=True, indent=2))
        return
    fields = ("cases", "strict", "lexical_zero", "other_lexical", "numeric", "left_possible",
              "avg_inconsistent", "rounded_exact", "exact_signed_gain", "exact_signed_loss")
    print("arm", *fields, sep="\t")
    for arm, counts in result["counts"].items():
        print(arm, *(counts[name] for name in fields), sep="\t")
    for key, model in result["models"].items():
        print(key, json.dumps(model["sums"], sort_keys=True), sep="\t")


if __name__ == "__main__":
    main()
