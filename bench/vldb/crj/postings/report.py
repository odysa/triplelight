"""Check public arithmetic without requiring any private inputs."""
from fractions import Fraction
import json
from pathlib import Path
import sys

from ..prefixes.capture import LARGE, REFERENCE
from .dispatch import CORE, SHARED, validate
from .synthetic import manifest
from .wdbench import _evidence

RESULTS = REFERENCE.parents[1] / "crj-posting-oracle"


def lines(path):
    return list(map(json.loads, path.read_bytes().splitlines()))


def _natural(n):
    return type(n) is int and n >= 0


def check(row):
    bound = row["bound"]
    opt = bound["lower"]
    if (bound["exact"] is not True or bound["stopped"] != "exact"
            or not all(_natural(bound[k]) for k in ("lower", "upper", "negative_lower", "initial",
                                                       "closure_vertices", "probes", "extra_events"))
            or bound["upper"] != opt or bound["negative_lower"] > opt):
        raise ValueError("invalid bound")
    previous = spent = 0
    for value, extra, unresolved in bound["history"]:
        if (not all(map(_natural, (value, extra, unresolved))) or not previous <= value <= opt
                or not spent <= extra <= bound["extra_events"]):
            raise ValueError("nonmonotone cut history")
        previous, spent = value, extra
    if (bound["history"] and previous != opt) or not 0 <= row["positive"] <= row["pairs"] <= row["rows"]:
        raise ValueError("incorrect final cut or cardinalities")
    memo, union = row["memo"], row["union"]
    if memo["dual"] or memo["events"] != 2 * memo["rounds"]:
        raise ValueError("invalid paired transcript")
    for arm in (memo, union):
        ratio = str(Fraction(arm["paid"], opt)) if opt else None
        if (any(not _natural(arm[k]) for k in (*CORE, *SHARED, "dual", "paid"))
                or arm["items"] + arm["reused"] != arm["events"]
                or arm["edge_items"] + arm["reused_edges"] != arm["edges"]
                or arm["edge_items"] > arm["items"] or arm["reused_edges"] > arm["reused"]
                or arm["paid"] < opt or (not opt and arm["paid"]) or arm["ratio"] != ratio
                or arm["events"] > bound["initial"]):
            raise ValueError("invalid posting cost or ratio")
    if not union["dual"] <= opt <= union["paid"] <= 2 * union["dual"]:
        raise ValueError("invalid dual certificate")
    if "beta" in row:
        alpha = row["alpha"]
        if (not _natural(alpha) or alpha not in (1, 4, 16) or not _natural(row["beta"]) or row["beta"] != 1
                or not _natural(union["funded"]) or not union["items"] <= union["funded"] <= 2 * union["rounds"]
                or union["funded"] * alpha + union["events"] > 2 * union["dual"]
                or not union["rounds"] <= union["dual"] <= (alpha + 1) * union["rounds"]
                or not union["rounds"] <= union["events"] <= 2 * union["rounds"]
                or any(arm["paid"] != arm["items"] * alpha + arm["events"] for arm in (memo, union))):
            raise ValueError("invalid mixed purchase")
    elif (union["rounds"] != union["dual"] or union["paid"] != 2 * union["dual"]
          or any(arm["paid"] != arm["items"] for arm in (memo, union))):
        raise ValueError("invalid unit postings")


def compare_cases(rows, expected):
    if len(rows) != len(expected):
        raise ValueError("incomplete case coverage")
    for row, case in zip(rows, expected, strict=True):
        if any(row[k] != v for k, v in case.items()):
            raise ValueError("case order or frozen commitment changed")
        check(row)


def wd_cases():
    for group in ("original", "expanded"):
        for (key, model), ref in _evidence(group).items():
            if group == "original" and key == LARGE:
                continue
            yield dict(id=key, model=model, prefix_opt=ref["bound"]["lower"],
                       **{k: ref[k] for k in ("pairs", "sources", "targets", "rows", "trace_sha256", "demand_sha256")})


def summarize(rows):
    summary = {}
    for model in ("paired", "meeting"):
        selected = [r for r in rows if r["model"] == model and r.get("eligible", True)]
        out = dict(cases=len(selected), model_only=len(rows) // 2 - len(selected),
                   optimum=sum(r["bound"]["lower"] for r in selected),
                   negative_lower=sum(r["bound"]["negative_lower"] for r in selected),
                   extra_events=sum(r["bound"]["extra_events"] for r in selected),
                   memo_over_twice=sum(r["memo"]["paid"] > 2 * r["bound"]["lower"] for r in selected))
        for name in ("memo", "union"):
            out[name] = {k: sum(r[name][k] for r in selected) for k in (*CORE, *SHARED, "paid")}
        summary[model] = out
    return summary


def report(folder):
    data = {}
    for split in ("tiny", "train", "held"):
        cases = manifest(split)["cases"]
        rows = lines(folder / f"{split}.jsonl")
        required = ("id", "eligible", "pairs", "rows", "typed", "ordered")
        expected = [dict(split=split, model=model, **{k: case[k] for k in required})
                    for case in cases for model in ("paired", "meeting")]
        compare_cases(rows, expected)
        data[split] = summarize(rows)
    rows = lines(folder / "wdbench.jsonl")
    compare_cases(rows, list(wd_cases()))
    ledger = json.loads((folder / "dispatch.json").read_bytes())
    validate(ledger, rows)
    data["wdbench"] = summarize(rows)
    data["checked_runs"] = len(ledger["runs"])
    return data


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1]) if sys.argv[1:] else RESULTS), indent=2, sort_keys=True))
