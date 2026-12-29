"""Rebuild the registered forecasts and every score from three small input tables."""

from itertools import product

PHASES = ("before", "after")
CAPS = ("162", "163", "164")
PANELS = ("active", "bypass", "heldout")
CALLS = ("prior", "target", "repeat")
SUMS = {"prior_target": CALLS[:2], "all": CALLS}
ROLES = (*CALLS, *SUMS)
ARMS = ("OO", "FO")
COUNTERS = ("pso_hits", "pso_misses", "pso_reads", "pso_bytes", "pso_evictions")
PREDICTED = tuple(k for k in COUNTERS if k != "pso_bytes")
KEYS = ("phase", "cache_mb", "panel", "role", "metric")
VALUES = (*ARMS, "FO_minus_OO")
SCORES = (
    *KEYS,
    *(name + "_" + arm for arm in VALUES for name in ("observed", "predicted", "error")),
    "both_exact",
    "delta_exact",
    "sign_exact",
)
TOTALS = (
    "phase",
    "panel",
    "contrasts",
    "individual_counts",
    "individual_exact",
    "both_exact",
    "delta_exact",
    "sign_exact",
    "max_abs_error",
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def table(header, rows):
    return "".join("\t".join(map(str, row)) + "\n" for row in (header, *rows)).encode("ascii")


def parse(raw, header, keys, expected):
    """Require the exact roster once each and canonical decimal cells."""
    lines = raw.decode("ascii").split("\n")
    require(lines.pop() == "" and lines and lines.pop(0) == "\t".join(header), "header or final LF")
    result = {}
    for line in lines:
        fields = line.split("\t")
        key = tuple(fields[:keys])
        require(len(fields) == len(header) and key not in result, "column count or duplicate")
        numbers = tuple(map(int, fields[keys:]))
        require(list(map(str, numbers)) == fields[keys:], "noncanonical integer")
        result[key] = numbers
    require(result.keys() == set(expected), "incomplete or unexpected roster")
    return result


def pair(oo, fo):
    return oo, fo, fo - oo


def validate(rows):
    for key, (oo, fo, change) in rows.items():
        phase, cap, panel, role, metric = key
        require(oo >= 0 and fo >= 0 and fo - oo == change, "count or contrast")
        if role in SUMS:
            parts = (rows[phase, cap, panel, k, metric] for k in SUMS[role])
            require(tuple(map(sum, zip(*parts, strict=True))) == rows[key], "inconsistent sum")


def predictions(original, transfer):
    """Expand the 36 original request rows and the 120 Feature3 rows in plan order."""
    prior = parse(
        original, ("mib", "panel", "arm", "role", *PREDICTED), 4, product(CAPS, PANELS[:2], ARMS, CALLS)
    )
    held = parse(transfer, KEYS + VALUES, 5, product(PHASES, CAPS, ("heldout",), ROLES, PREDICTED))
    result = {}
    for key in product(PHASES, CAPS, PANELS, ROLES, PREDICTED):
        phase, cap, panel, role, metric = key
        if panel == "heldout":
            result[key] = held[key]
        else:
            parts = SUMS.get(role, (role,))
            i = PREDICTED.index(metric)
            result[key] = pair(*(sum(prior[cap, panel, arm, k][i] for k in parts) for arm in ARMS))
        require(result[key] == result["before", cap, panel, role, metric], "forecast changed by sweep")
    validate(result)
    return result


def observations(raw):
    values = parse(raw, KEYS + VALUES, 5, product(PHASES, CAPS, PANELS, ROLES, COUNTERS))
    validate(values)
    return values


def sign(value):
    return (value > 0) - (value < 0)


def score(predicted, observed):
    """Keep errors, including sign errors. Exclude bytes from every denominator."""
    groups = {k: [] for k in product(PHASES, PANELS)}
    scores = []
    for key in product(PHASES, CAPS, PANELS, ROLES, COUNTERS):
        phase, _, panel, role, metric = key
        actual = observed[key]
        if metric == "pso_bytes":
            unscored = (x for n in actual for x in (n, "", ""))
            scores.append((*key, *unscored, "", "", ""))
            continue
        expected = predicted[key]
        errors = tuple(a - b for a, b in zip(actual, expected, strict=True))
        fields = (x for group in zip(actual, expected, errors, strict=True) for x in group)
        flags = (
            int(errors[:2] == (0, 0)),
            int(errors[2] == 0),
            int(sign(actual[2]) == sign(expected[2])),
        )
        scores.append((*key, *fields, *flags))
        if role in CALLS:
            groups[phase, panel].append((errors[:2], flags))
    totals = []
    for key, group in groups.items():
        errors = [abs(value) for values, _ in group for value in values]
        flags = tuple(map(sum, zip(*(f for _, f in group), strict=True)))
        totals.append((*key, len(group), len(errors), errors.count(0), *flags, max(errors)))
    return {
        "predictions.tsv": table(KEYS + VALUES, ((*k, *v) for k, v in predicted.items())),
        "scores.tsv": table(SCORES, scores),
        "totals.tsv": table(TOTALS, totals),
    }


def agreement(predicted, observed):
    """Count the 432 original arm values separately from the 648 derived values."""
    groups = {"raw": [], "request differences": [], "sums": [], "sum differences": []}
    for key, (po, pf, _) in predicted.items():
        oo, fo, _ = observed[key]
        single = key[3] in CALLS
        groups["raw" if single else "sums"].extend((oo == po, fo == pf))
        groups["request differences" if single else "sum differences"].append(fo - oo == pf - po)
    return {name: (sum(values), len(values)) for name, values in groups.items()}
