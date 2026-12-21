"""Immutable residual census, numeric stream schema and independent JVM invocation."""
from collections import Counter
import os
from pathlib import Path

from . import acquire, comparison, followup, java, report
from .capture import canonical
from audit_pack import require
from prepare import digest

EVIDENCE = java.EVIDENCE.parent / "wd-cardinality-separators"
SOURCES = java.SOURCES.parent / "residual"
LIMITS = dict(heap_mib=768, active_processors=1, seconds=1300, cell_ms=2500,
              searches=20_000_000, visits=150_000_000, calls=200_000_000,
              plans=8192, variables=62, triples=62, entries=65536)
ARMS = ("single", "split")
MEASURES = ("plans", "product_nodes", "searches", "visits", "calls", "hits",
            "folded", "fallbacks", "products")
REFUSED = java.REASONS | {"blank_pattern"}
FAILED = {"work", "timeout", "plans"}


def cohort():
    """Membership uses only prior reference availability and the registered direct plan."""
    direct = acquire.registration()
    _, exact, lower, _ = report.anchors()
    focus = [k for k in acquire.plan.DIRECT if k not in direct["joined"]
             and direct["shapes"][k][0] != "stars" and k not in exact and k not in lower]
    historical = direct["joined"]
    mixed = set(focus + historical)
    keys = [k for k in acquire.plan.DIRECT if k in mixed]
    require(Counter(k.split("/")[0] for k in focus) == {"multiple_bgps": 36, "opts": 129}
            and len(historical) == 55 and len(keys) == 220, "changed preregistered cohorts")
    # Assignment is unchanged by observed work. A separate, post-calibrated
    # sensitivity check must re-establish all 11 lower-work typed controls.
    receipt = (java.EVIDENCE / "capture.json").read_bytes()
    require(digest(receipt) == followup.PARENT, "different calibration source")
    measured = comparison.collect(java.EVIDENCE, direct)[1]["join"]
    costs = {k: measured[k] for k in direct["controls"]}
    low = [k for k, v in costs.items() if v["status"] == "count" and v["activity"]["visits"] < 100_000]
    large = [k for k, v in costs.items() if v["activity"]["visits"] >= 100_000]
    unknown = [k for k, v in costs.items() if v["status"] == "algebra"]
    require(len(low) == 11 and large == ["multiple_bgps/17", "multiple_bgps/35"] and unknown == ["opts/439"],
            "different control strata")
    return dict(assignment=keys, focus=focus, comparison=historical, controls=direct["controls"],
                observed_work=dict(primary_receipt_sha256=followup.PARENT, records=costs,
                                   threshold=100_000, lower=low, higher=large, unsupported=unknown))


def program():
    return sorted(SOURCES.glob("*.java"))


def sources():
    compiled = java.source_hashes() | {str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in program()}
    modules = ("separator", "separator_fixture", "separator_plan", "separator_comparison")
    return dict(compiled=compiled, schedule={m: digest(Path(__file__).with_name(m + ".py").read_bytes())
                                            for m in modules})


def compile_worker(tool, folder):
    java_command = java.compile_java(tool, folder)
    classes = folder / "classes"
    classpath = str(classes) + os.pathsep + str(tool / "lib" / "*")
    java.execute(folder, "build", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                   "--release", "17", "-cp", classpath, "-d", classes, *program()])
    return [*java_command, "HdtSeparators"]


def parse_record(index, cells, arm, syntax):
    code, *fields = cells
    if syntax:
        require(len(fields) == 3 and code in REFUSED | {"parsed"}, "syntax protocol")
        if code == "parsed":
            required, groups, atoms = map(java.numeric, fields)
            require(required > 0 and groups <= atoms and required + atoms <= LIMITS["triples"], "syntax width")
            return [code, required, groups, atoms]
        require(fields == ["-", "-", "-"], "incorrect syntax refusal")
        return [code]
    require(len(fields) == len(MEASURES) + 1 and code in REFUSED | FAILED | {"count"}, "measurement protocol")
    amount, *measures = fields
    metrics = dict(zip(MEASURES, map(java.numeric, measures), strict=True))
    require((amount != "-") == (code == "count"), f"partial measurement at {index}")
    require(metrics["folded"] <= metrics["visits"] and metrics["hits"] <= metrics["calls"]
            and metrics["product_nodes"] <= metrics["plans"] <= LIMITS["plans"]
            and metrics["fallbacks"] + metrics["products"] + metrics["hits"] <= metrics["calls"],
            "impossible work")
    if arm == "single":
        require(metrics["product_nodes"] == metrics["products"] == 0, "undeclared product")
    if code == "count":
        require(all(metrics[k] <= LIMITS[k] for k in ("searches", "visits", "calls"))
                and metrics["plans"] > 0 and metrics["calls"] > 0, "budget")
    return dict(status=code, size=java.numeric(amount) if code == "count" else None, activity=metrics)


def unpack(raw, keys, syntax=False):
    require(raw.endswith(b"\n"), "truncated stream")
    lines = raw.decode("ascii").splitlines()
    require(len(lines) == 2 * len(keys) + 1 and lines.pop() == f"E {len(keys)}"
            and len(set(keys)) == len(keys), "incomplete or repeated assignment")
    records = {}
    for i, key in enumerate(keys):
        pair = {}
        for j in (0, 1):
            arm = ARMS[(i + j) % len(ARMS)]
            tag, rank, method, *fields = lines[2 * i + j].split()
            require(tag == "R" and rank == str(i) and method == arm, "unexpected crossover order")
            pair[arm] = parse_record(i, fields, method, syntax)
        if syntax:
            require(pair["single"] == pair["split"], "unstable parser")
            records[key] = pair["single"]
        else:
            records[key] = pair
    return records


def prepared(cases, folder, command):
    schedule = cohort()
    data = acquire.plan.payload(cases, schedule["assignment"])
    raw = java.execute(folder, "syntax", command, data)
    shapes = unpack(raw, schedule["assignment"], syntax=True)
    require(Counter(v[0] for v in shapes.values()) == dict(parsed=218, algebra=2), "syntax changed")
    require(sum(shapes[k][0] == "parsed" for k in schedule["focus"]) == 164, "unexpected focused syntax")
    return data, dict(syntax_sha256=digest(raw), shape_sha256=digest(canonical(shapes)), shapes=shapes, **schedule)
