"""Reproduce the residual two-column population without touching a graph."""

from collections import Counter
import csv
import io
import re

from . import blank_reference as primary
from docs.vldb import rescore_full
from docs.vldb.anchors import runner
from docs.vldb.cardinality import acquire, java, volume_io
from audit_pack import LIMITS, encoded, parse, require
from prepare import digest

SOURCE = java.SOURCES.parent / "pairs/HdtPairs.java"
SOURCES = [*primary.scope.SOURCES, *runner.files()[:-1], SOURCE]
CONTROLS = {"c2rpqs/416": "closure", "c2rpqs/492": "closure", "c2rpqs/239": "sequence"}
SHAPES = {
    b"SELECT * WHERE { ?x1 I ?x2 . ?x1 ^((I|I))+ I . ?x1 ^((I|I))+ I .  }": "intersection",
    b"SELECT * WHERE { ?x1 I ?x2 . ?x1 (I/(I)*) I .  }": "sequence",
}
PRIOR = java.RESULTS / "wdbench-hdt-tail/answers.json"


def direct_partition(ordinary, path_counts, blank, pins):
    """Check the disjoint exact-size split against the original public aggregate."""
    raw = (java.RESULTS / "wd-output-limits/wildcard.json").read_bytes()
    pins["aggregate"] = digest(raw)
    cumulative = parse(raw)["cumulative"]
    exact = cumulative["delivery"]["all"]["exact"]
    raw = (java.EVIDENCE / "scan.out").read_bytes()
    pins["subject_scan"] = digest(raw)
    zero = acquire.validate(raw, acquire.registration(), "scan")["multiple_bgps/139"]["rows"]
    require(zero == 0, "changed empty diagonal")
    parts = {
        "historical_ordinary": {k: v[1][0] for k, v in ordinary.items() if v[1][0] <= LIMITS["max_rows"]},
        "derived_empty": {"multiple_bgps/139": zero},
        "positive_bindings": {k: path_counts[k] for k in ("paths/128", "c2rpqs/176", "c2rpqs/462")},
        "primary_registered": {k: v["rows"] for k, v in blank.items()},
        "byte_refusal": {"c2rpqs/285": path_counts["c2rpqs/285"]},
    }
    merged = {k: n for part in parts.values() for k, n in part.items()}
    sizes = {k: len(group) for k, group in parts.items()}
    require(len(merged) == sum(sizes.values()) == exact["checked"] - exact["row_cap"] == 1266
            and all(n <= LIMITS["max_rows"] for n in merged.values()), "changed in-cap split")
    return dict(exact_in_cap=sizes, membership_sha256=digest(encoded(merged)))


def roster(pool, base, ordinary, rows):
    counts = {r["key"]: r["rows"] for r in rows if r["status"] == "count"}
    raw = (java.BENCH.parent / "docs/vldb/wd-funnel/intents.tsv").read_bytes()
    require(digest(raw) == base["inputs_sha256"]["docs/vldb/wd-funnel/intents.tsv"], "changed status census")
    table = csv.DictReader(io.StringIO(raw.decode()), delimiter="\t")
    arms = table.fieldnames[5:]
    history = {row["case"]: {row[a] for a in arms} for row in table}
    require(len(arms) == 10 and history["c2rpqs/285"] == {"unsupported/oversized_bytes"}, "changed byte refusal")
    classes = {}
    targets = {}
    for key, case in pool.items():
        if case.category != "c2rpqs":
            continue
        shape = SHAPES.get(re.sub(rb"<[^>]+>", b"I", case.query))
        if not shape:
            continue
        if key in ordinary:
            classes[key] = "historical"
        elif key in base["targets"]:
            classes[key] = "primary"
        elif counts.get(key, 0) > LIMITS["max_rows"]:
            classes[key] = "over_rows"
        else:
            require(key not in counts, "unexpected available size")
            if history[key] == {"unsupported/unsupported_bnode"}:
                classes[key] = "blank"
            else:
                require(history[key] == {"unsupported/memory_limit"}, "unexpected prior outcome")
                classes[key] = "memory"
            failed = [r["status"] for r in rows if r["key"] == key]
            require(failed and set(failed) <= volume_io.REVISIT, "missing independent work refusal")
            targets[key] = dict(shape=shape, stratum=classes[key], historical_count_attempts=failed)
    require(set(base["excluded_missing_count"]) == {k for k in targets if classes[k] == "blank"}
            and {k for k in targets if classes[k] == "memory"} == {"c2rpqs/469"}, "unregistered residual")
    order = sorted(targets, key=lambda k: (classes[k], k))
    return counts, classes, {k: targets[k] for k in order}


def register(source):
    base, _ = primary.registered(source)
    pool = {c.key: c for c in primary.pinned(source)}
    ordinary, identity = rescore_full.references(PRIOR)
    panel = parse((volume_io.EVIDENCE / "registration.json").read_bytes())
    _, rows = volume_io.decode((volume_io.EVIDENCE / "paths.out").read_bytes(), panel["roster"], panel["syntax"])
    counts, classes, targets = roster(pool, base, ordinary, rows)
    controls = {key: ordinary[key][1] for key in CONTROLS}
    order = [*controls, *targets]
    pins = {k: sha for k, sha in identity.items() if k.endswith("_sha256")}
    split = direct_partition(ordinary, counts, base["targets"], pins)
    require(len(set(order)) == len(order) and all(pool[k].variables == {"x1", "x2"} for k in order),
            "changed two-column scope")
    shapes = CONTROLS | {k: t["shape"] for k, t in targets.items()}
    plan = dict(format="wdbench-original-hdt-pairs-v1", graph=base["graph"], primary_plan=primary.REGISTRATION,
                prior_sha256=pins, source_sha256={str(f.relative_to(java.BENCH)): digest(f.read_bytes())
                                                  for f in SOURCES},
                limits=dict(**LIMITS, heap_mib=4096, processors=2, **{k: volume_io.LIMITS[k] for k in (
                    "searches", "visits", "discoveries", "live")}), scope=split,
                shapes=Counter(classes.values()), shape_ids_sha256=digest(encoded(classes)),
                order=order, controls=controls, targets=targets, syntax=shapes,
                query_sha256={k: digest(pool[k].query) for k in order})
    return plan, [pool[k] for k in order]
