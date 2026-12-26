"""Secondary diagnostics. Never substitute numeric or model agreement for typed RDF equality."""

from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
from itertools import permutations
from collections import Counter
import math
import re
import struct

from fixture import canonical, parse, require

XSD = "http://www.w3.org/2001/XMLSchema#"
MAX = (1 << 63) - 1
DECIMAL = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"


def numeric(cell):
    """Finite value as an exact rational plus a separate floating negative-zero bit."""
    if cell.get("type") != "literal" or set(cell) != {"value", "type", "datatype"}:
        return None
    raw = cell["value"]
    kind = cell["datatype"]
    if len(raw) > 1024:
        return None
    if kind == XSD + "integer" and re.fullmatch(r"[+-]?[0-9]+", raw):
        return Fraction(int(raw)), False
    if kind == XSD + "decimal" and re.fullmatch(DECIMAL, raw):
        return Fraction(Decimal(raw)), False
    if kind in (XSD + "double", XSD + "float") and re.fullmatch(DECIMAL + r"(?:[eE][+-]?[0-9]+)?", raw):
        value = float(raw)
        if kind == XSD + "float":
            try:
                value = struct.unpack("!f", struct.pack("!f", value))[0]
            except OverflowError:
                return None
        if math.isfinite(value):
            return Fraction(value), value == 0 and math.copysign(1, value) < 0
    return None


def fold(sequence, integer):
    acc = 0 if integer else 0.0
    for value in sequence:
        acc += value
        if integer and not -MAX - 1 <= acc <= MAX:
            return "overflow"
    return str(Fraction(acc))


@lru_cache(maxsize=4)
def envelope(family, copies):
    """Count distinct input permutations. They are possibilities, not measured frequencies."""
    integer = family == "i"
    values = ((1, -1, MAX) if integer else (-1e18, 1e18, 5.0)) * copies
    total = sum(map(Fraction, values))
    paths = Counter(fold(seq, integer) for seq in set(permutations(values)))
    return dict(operation="checked-i64" if integer else "binary64", values=len(values),
                exact_sum=str(total), exact_avg=str(total / len(values)),
                final_outside_i64=integer and not -MAX - 1 <= total <= MAX,
                possible_sums=dict(sorted(paths.items())), descending_sum=fold(sorted(values, reverse=True), integer))


def shape(key):
    family, tail = key.split("-", 1)
    wrapper, mode = tail.rsplit("-", 1)
    copies = 2 if wrapper == "multi" and mode != "distinct" else 1
    return family, wrapper, mode, envelope(family, copies)


def bindings(raw):
    doc = parse(raw)
    names, rows = doc["head"]["vars"], doc["results"]["bindings"]
    require(isinstance(names, list) and all(isinstance(s, str) for s in names) and len(names) == len(set(names))
            and isinstance(rows, list), "invalid SELECT result")
    for row in rows:
        require(isinstance(row, dict) and row.keys() <= set(names), "invalid binding")
        for term in row.values():
            require(isinstance(term, dict) and set(term) >= {"type", "value"}
                    and all(isinstance(x, str) for x in term.values()), "invalid RDF term")
    return dict(typed=canonical(raw, False), sequence=canonical(raw, True), names=sorted(names), rows=rows)


def describe(result, model):
    if len(result["rows"]) != 1:
        return dict(shape="unexpected_row_count")
    row = result["rows"][0]
    record = dict(unbound=sorted(set(result["names"]) - row.keys()))
    for column, target in (("s", "exact_sum"), ("a", "exact_avg")):
        cell = row.get(column)
        number = numeric(cell) if cell else None
        if number is not None:
            value, negative_zero = number
            detail = dict(rational=str(value), negative_zero=negative_zero,
                          residual=str(value - Fraction(model[target])))
            if cell["datatype"] == XSD + "decimal":
                detail["scale"] = len(cell["value"].partition(".")[2])
            record[column] = detail
    state = "overflow" if "s" in record["unbound"] else record.get("s", {}).get("rational")
    record["sum_consistent_with_fold"] = state in model["possible_sums"]
    record["sum_consistent_with_descending"] = state == model["descending_sum"]
    return record


def decimal_prefix(left, right, target):
    """Check both spellings against a truncated exact rational, with no tolerance."""
    if not all(cell.get("datatype") == XSD + "decimal" and numeric(cell) is not None
               for cell in (left, right)):
        return False
    scales = [10 ** len(cell["value"].partition(".")[2]) for cell in (left, right)]
    return scales[0] != scales[1] and all(
        numeric(cell)[0] == Fraction(int(target * scale), scale) for cell, scale in zip((left, right), scales))


def compare(left, right, model):
    if left is None or right is None:
        return dict(strict="incomplete", signed_exact=None)
    match = left["typed"] == right["typed"]
    flags = dict(strict="match" if match else "different",
                 result_order_only=match and left["sequence"] != right["sequence"])
    if left["names"] != right["names"] or len(left["rows"]) != 1 or len(right["rows"]) != 1:
        return dict(flags, projection_or_rows=True, signed_exact=None)
    a, b = left["rows"][0], right["rows"][0]
    shared = a.keys() & b.keys()
    flags["unbound_changed"] = a.keys() != b.keys()
    flags["datatype_changed"] = any(a[k].get("datatype") != b[k].get("datatype") for k in shared)
    flags["lexical_changed"] = any(a[k]["value"] != b[k]["value"] for k in shared)
    values = [(numeric(a[k]), numeric(b[k])) for k in shared]
    known = all(x is not None and y is not None for x, y in values)
    flags["signed_exact"] = False if flags["unbound_changed"] else (all(x == y for x, y in values) if known else None)
    flags["decimal_precision"] = ("a" in shared and numeric(a["a"]) != numeric(b["a"])
                                  and decimal_prefix(a["a"], b["a"], Fraction(model["exact_avg"])))
    states = [describe(answer, model) for answer in (left, right)]
    sums = [r.get("s", {}).get("rational") for r in states]
    flags["different_possible_folds"] = (sums[0] != sums[1]
                                         and all(r["sum_consistent_with_fold"] for r in states))
    flags["checked_overflow_possible"] = ("overflow" in model["possible_sums"]
                                          and any("s" in r["unbound"] for r in states))
    return flags
