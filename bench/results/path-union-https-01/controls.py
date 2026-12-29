"""Negative controls for assignment, response credit, forecast drift and rounding."""

from contextlib import contextmanager
from copy import deepcopy

from binding_io import check_source, require
from validate import predictions, strict_checks


@contextmanager
def reject(why):
    try:
        yield
    except ValueError:
        return
    raise ValueError("accepted mutation: " + why)


def check(b, meta, data):
    with reject("original registration reused"):
        check_source(b, meta | {"seal": b.plan["old_registration"]})
    bad = deepcopy(meta)
    bad["profiles"][b.plan["profile"]]["graph"] = b.plan["old_graph"]
    with reject("old namespace"):
        check_source(b, bad)
    bad = deepcopy(meta)
    bad["binaries"][b.pair[0].lower()]["ids"] = bad["binaries"][b.pair[1].lower()]["ids"]
    with reject("substituted executable"):
        check_source(b, bad)
    name = b.plan["profile"]
    worker = data["sessions"][name][0]
    first = worker["calls"][0]
    body = data["bodies"][first["body"]]
    require("https://example.org/arm/" in body, "translated control")
    letter = "u" if name == "fan" else "b"
    changed = body.replace("https://example.org/arm/" + letter + "/", "urn:" + letter + ":")
    with reject("legacy IRI accepted by strict comparison"):
        b.reference.compare(name, first["case"], changed.encode(), mapped=True)
    malformed = data | {"bodies": data["bodies"] | {first["body"]: body + " "}}
    with reject("changed body bytes"):
        strict_checks(b, malformed)
    clone = data["report"]["results"]["stress"]["failures"][:]
    with reject("erased refusal"):
        b.replay.agree(clone, clone[1:])
    if b.pair != "KG":
        report = deepcopy(data["report"])
        event = next(x for x in report["results"]["nested"]["diagnostic"] if x["case"] == "shortcut")
        event["interpretation"]["prediction"]["fill_seeks"] += 1
        with reject("revised forecast substituted"):
            predictions(b, report)
    before = [10**12] * 8
    after = before[:-1] + [10**12 + 1]
    require(b.measures["rates"](before, after)[2:] == (1, 1), "rounded loss")
    with reject("unpaired denominator"):
        b.measures["rates"](before, after[:-1])
