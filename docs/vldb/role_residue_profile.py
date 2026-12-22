"""Measure the scalar and metadata tradeoff on the frozen byte forecast."""

from collections import Counter
import json

from . import role_bytes_profile as prior, role_residue as model
from .role_costs import require


def meter(older, line):
    work = prior.row(older)
    for field in ("same_tests", "saved", "lower"):
        work["byte_" + field] = work.pop(field, 0)
    work["original"] = work["comparisons"] + work["probes"]
    work["prior_exact"] = work["exact"]
    for kind, different, resolved, remaining in model.parts(older, line):
        category = "edge" if kind.startswith("edge") else "middle"
        tests = "comparisons" if category == "edge" else "probes"
        for key, mult in zip(model.TAGS[1:], (different, resolved, remaining), strict=True):
            work[key] += mult
            work[category + "_" + key] += mult
            work["examined"] += mult
        work[tests] -= different + resolved
        if category == "middle":
            work["exact"] -= resolved
    work["tests"] = work["comparisons"] + work["probes"]
    work["saved"] = work["control"] - work["tests"]
    extra = work["examined"] * 4
    removed = (work["original"] - work["tests"]) * 8
    work["conditional_extra"] = extra
    work["conditional_wins"] = int(removed > extra)
    work["conditional_ties"] = int(removed == extra)
    work["conditional_losses"] = int(removed < extra)
    work["lower"] = int(work["saved"] > 0)
    work["lower_than_bytes"] = int(work["tests"] < work["original"])
    require(
        work["original"] - work["tests"] == work["resolved"] + work["different"]
        and work["examined"] == work["filtered"] - work["clear"] - work["multiple"]
        and min(work.values()) >= 0,
        "scalar balance",
    )
    return work


def quotes(past, data, family):
    controls = json.loads(model.masks.calls.threshold.PACKET.read_bytes())
    require(past[family].keys() == data[family].keys(), "request population changed")
    for name, rows in data[family].items():
        for old, line, reference in zip(past[family][name], rows, controls[family][name], strict=True):
            mode, policy, star, *_ = reference.split()
            cost = meter(old, line)
            for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                yield name, (view, policy, int(star)), cost


def report():
    original = model.previous.PACKET.with_name("byte-forecast.json").read_bytes()
    require(model.digest(original) == model.BASELINE, "different byte prices")
    previous = json.loads(original)
    past = model.previous.payload()
    model.previous.verify(past)
    data = model.payload()
    groups = {}
    for family in ("panels", "extras"):
        for _, (_, policy, _), work in quotes(past, data, family):
            for group in (family, family + "/" + policy):
                groups.setdefault(group, Counter()).update(work)
    for name, work in groups.items():
        control = previous["groups"][name]
        require(
            work["original"] == control["tests"] and work["prior_exact"] == control["exact"],
            "previous charges changed",
        )
        for field in ("calls", "n", "filtered", "multiple", "clear", "long_axis"):
            require(work[field] == control.get(field, 0), "different byte population")
        for field in ("descriptor_bytes", "setup_reads", "prepared"):
            work[field] = control.get(field, 0)
        work["scalar_bytes"] = 8 * work["tests"]
        work["metadata_after_filter"] = 8 * work["examined"]
        work["shift_word_extra"] = 4 * work["filtered"]
    return dict(inputs=model.RAW, control=model.BASELINE, groups=groups)


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
