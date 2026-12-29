"""Join precommitted PSO counts to a verified 468 run. Prediction errors never fail a trial."""

import argparse
import csv
from io import StringIO
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit
import pins
import protocol as p

KEYS = ("phase", "cache_mb", "panel", "role", "metric")
VALUES = ("OO", "FO", "FO_minus_OO")
METRICS = ("pso_hits", "pso_misses", "pso_reads", "pso_evictions")
ROLES = ("prior", "target", "repeat")


def read_table(name, fields):
    meta = pins.PREDICTIONS[name]
    raw = (p.HERE/"forecasts"/meta["source"]).read_bytes()
    p.check(p.sha(raw) == meta["table"], "changed prediction table")
    lines = csv.reader(StringIO(raw.decode("ascii")), delimiter="\t", strict=True)
    p.check(tuple(next(lines)) == fields, "prediction header")
    for row in lines:
        yield dict(zip(fields, row, strict=True))


def integer(cell):
    p.check(re.fullmatch("0|-?[1-9][0-9]*", cell), "invalid numeric prediction")
    return int(cell)


def unique(store, key, value):
    p.check(key not in store, "duplicate prediction key")
    store[key] = value


def predictions():
    roster = {}
    for r in read_table("cliff472", ("mib", "panel", "arm", "role", *METRICS)):
        key = integer(r["mib"]), r["panel"], r["arm"], r["role"]
        p.check(key[0] in p.CAPACITIES and key[1] in ("active", "bypass") and
                key[2] in p.ARMS and key[3] in ROLES, "unexpected original prediction")
        converted = {k: integer(r[k]) for k in METRICS}
        p.check(min(converted.values()) >= 0, "negative count")
        unique(roster, key, converted)
    p.check(len(roster) == 36, "missing original cell")
    held = {}
    for r in read_table("featureforecast471", KEYS+VALUES):
        p.check(r["panel"] == "heldout", "unexpected transfer panel")
        key = r["phase"], integer(r["cache_mb"]), r["role"], r["metric"]
        oo, fo, d = [integer(r[k]) for k in VALUES]
        p.check(fo-oo == d and min(oo, fo) >= 0, "invalid held-out arithmetic")
        unique(held, key, (oo, fo))
    p.check(len(held) == 120, "missing held-out prediction")
    for phase in ("before", "after"):
        for cap in p.CAPACITIES:
            for panel in p.PANELS:
                for role, roles in p.MEASURES.items():
                    for metric in METRICS:
                        if panel == "heldout":
                            oo, fo = held[phase, cap, role, metric]
                            for j, v in enumerate((oo, fo)):
                                p.check(v == sum(held[phase, cap, part, metric][j] for part in roles),
                                        "invalid held-out sum")
                        else:
                            oo, fo = [sum(roster[cap, panel, a, part][metric] for part in roles) for a in p.ARMS]
                        yield dict(phase=phase, cache_mb=cap, panel=panel, role=role, metric=metric,
                                   OO=oo, FO=fo, FO_minus_OO=fo-oo)


def sign(value):
    return int(value > 0)-int(value < 0)


def compare(observed, expected):
    def identify(row):
        return tuple(row[k] for k in KEYS)
    forecasts = {}
    for row in expected:
        unique(forecasts, identify(row), row)
    p.check(len(forecasts) == 360 and len(observed) == 450, "forecast coverage")
    rows = []
    seen = set()
    for actual in observed:
        key = identify(actual)
        p.check(key not in seen, "duplicate observation")
        seen.add(key)
        pred = forecasts.pop(key, None)
        p.check((pred is None) == (actual["metric"] == "pso_bytes"), "forecast scope")
        data = {k: actual[k] for k in KEYS}
        for k in VALUES:
            data["observed_"+k] = actual[k]
            data["predicted_"+k] = pred[k] if pred else ""
            data["error_"+k] = actual[k]-pred[k] if pred else ""
        d = "FO_minus_OO"
        data["both_exact"] = int(all(pred[k] == actual[k] for k in p.ARMS)) if pred else ""
        data["delta_exact"] = int(pred[d] == actual[d]) if pred else ""
        data["sign_exact"] = int(sign(pred[d]) == sign(actual[d])) if pred else ""
        rows.append(data)
    p.check(not forecasts, "unobserved prediction")
    return rows


def totals(rows):
    """Count primitive metrics separately. Every sum and repeat remains in scores.tsv."""
    results = []
    for phase in ("before", "after"):
        for panel in p.PANELS:
            subset = [r for r in rows if r["phase"] == phase and r["panel"] == panel
                      and r["role"] in ROLES and r["metric"] in METRICS]
            p.check(len(subset) == 36, "score denominator")
            results.append(dict(phase=phase, panel=panel, contrasts=len(subset),
                                individual_counts=2*len(subset),
                                individual_exact=sum(r["error_"+a] == 0 for r in subset for a in p.ARMS),
                                both_exact=sum(r["both_exact"] for r in subset),
                                delta_exact=sum(r["delta_exact"] for r in subset),
                                sign_exact=sum(r["sign_exact"] for r in subset),
                                max_abs_error=max(abs(r["error_"+a]) for r in subset for a in p.ARMS)))
    return results


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("root", type=Path)
    ap.add_argument("--pin", required=True)
    ap.add_argument("--close", required=True)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    report, _, _ = audit.analyze(args.root, args.pin, args.close)
    p.check(report["valid"], "score only a complete sealed experiment")
    expected = list(predictions())
    scores = compare(report["diagnostics"], expected)
    stats = totals(scores)
    args.out.mkdir(mode=0o700)
    audit.export(args.out/"predictions.tsv", expected)
    audit.export(args.out/"scores.tsv", scores)
    audit.export(args.out/"totals.tsv", stats)
    outputs = {name: p.file_hash(args.out/name) for name in ("predictions.tsv", "scores.tsv", "totals.tsv")}
    p.check(outputs["predictions.tsv"] == report["forecast_table"], "translation does not match registration")
    print("score SHA-256", p.save(args.out/"score.json", dict(plan=args.pin, close=args.close,
                                                            predictions=pins.PREDICTIONS, files=outputs)))


if __name__ == "__main__":
    main()
