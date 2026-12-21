"""Compile the additional path-count sources and strictly parse anonymous records."""
from pathlib import Path
import subprocess

from . import java
from audit_pack import require
from prepare import digest

SOURCES = java.SOURCES.parent / "volume"
EVIDENCE = java.RESULTS / "wd-cardinality-paths"
DECLINED = frozenset(("constant", "predicate", "nested", "width", "operator", "predicate_join",
                     "projection", "algebra", "empty", "parse", "cycle", "no_seed"))
REVISIT = frozenset(("timeout", "searches", "visits", "discoveries"))
STATUS = DECLINED | REVISIT | {"count", "window", "overflow", "terms", "frontier"}
METRICS = ("searches", "visits", "traversals", "discoveries", "peak_live", "lookups", "hits", "writes")
PHASES = dict(primary=330, secondary=151)
LIMITS = dict(primary_seconds=4, repeat_seconds=20, secondary_seconds=4, deadlines=[1360, 1450, 1550],
              process_seconds=1650, searches=20_000_000, visits=150_000_000, discoveries=150_000_000,
              live=1 << 26, cache=1 << 21, heap_mib=768, processors=1)


def sources():
    return sorted(SOURCES.glob("*.java"))


def commitments():
    return {str(p.relative_to(java.BENCH)): digest(p.read_bytes()) for p in sources()}


def version():
    return subprocess.check_output(["java", "-version"], env=java.environment(),
                                   text=True, stderr=subprocess.STDOUT).splitlines()[0]


def compile_volume(tool: Path, directory: Path):
    runtime = java.compile_java(tool, directory)
    java.execute(directory, "volume", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                                      "--release", "17", "-cp", runtime[-1], "-d", directory / "classes",
                                      *sources()])
    return runtime


def complete(raw):
    require(raw.endswith(b"\n"), "no terminal newline")
    lines = raw.decode("ascii").splitlines()
    require(lines and lines[-1].startswith("E "), "no completion record")
    return lines[:-1], java.numeric(lines[-1].removeprefix("E "))


def shapes(raw, keys):
    lines, n = complete(raw)
    require(n == len(lines) == len(keys), "wrong syntax count")
    result = {}
    for i, (line, key) in enumerate(zip(lines, keys, strict=True)):
        tag, ordinal, state, *sizes = line.split()
        require(tag == "S" and ordinal == str(i) and state in DECLINED | {"ready"}, "bad syntax result")
        branches, atoms, closures, seeds, modes = map(java.numeric, sizes)
        if state == "ready":
            require(1 <= branches <= 64 and branches <= seeds <= atoms <= branches * 32
                    and closures <= atoms and 1 <= modes <= 31, "impossible plan")
        else:
            require(not any(map(java.numeric, sizes)), "unexpected partial syntax")
        result[key] = [state, branches, atoms, closures, seeds, modes]
    return result


def performance(fields, status):
    metrics = dict(zip(METRICS, map(java.numeric, fields), strict=True))
    require(metrics["hits"] + metrics["writes"] <= metrics["lookups"]
            and metrics["peak_live"] <= min(metrics["discoveries"], LIMITS["live"]), "invalid activity")
    if status in DECLINED | {"window"}:
        require(not any(metrics.values()), "activity for excluded case")
    for field in ("searches", "visits", "discoveries"):
        if field == status:
            require(metrics[field] == LIMITS[field] + 1, "unexplained work exhaustion")
        else:
            require(metrics[field] <= LIMITS[field], "unreported work exhaustion")
    return metrics


def decode(raw, keys, syntax, *, fixture=False):
    lines, n = complete(raw)
    require(lines and n + 1 == len(lines), "missing result")
    kind, *numbers = lines.pop(0).split()
    require(kind == "H", "missing HDT metadata")
    g = dict(zip(("triples", "subjects", "predicates", "objects", "shared"), map(java.numeric, numbers), strict=True))
    require(g["shared"] <= min(g["subjects"], g["objects"])
            and 0 < g["subjects"] <= g["triples"] and 0 < g["objects"] <= g["triples"]
            and 0 < g["predicates"] <= g["triples"], "invalid active counts")
    if not fixture:
        require(len(keys) == sum(PHASES.values()), "changed panel")
    records = []
    schedule = []
    retry = []
    for i, text in enumerate(lines):
        tag, ordinal, phase, index, status, size, *fields = text.split()
        rank = java.numeric(index)
        require(tag == "V" and ordinal == str(i) and rank < len(keys) and status in STATUS, "unknown attempt")
        schedule.append((phase, rank))
        if phase == "primary" and status in REVISIT:
            retry.append(rank)
        key = keys[rank]
        plan = syntax[key][0]
        require(status == "window" or (status == plan if plan != "ready" else status not in DECLINED),
                "unexpected interpretation status")
        require((size != "-") == (status == "count"), "partial answer")
        count = java.numeric(size) if size != "-" else None
        require(count is None or count < 1 << 63, "out-of-range answer")
        metrics = performance(fields, status)
        records.append(dict(key=key, phase=phase, status=status, rows=count, metrics=metrics))
    if fixture:
        expected = [("fixture", i) for i in range(len(keys))]
    else:
        expected = ([("primary", i) for i in range(PHASES["primary"])] + [("repeat", i) for i in retry]
                    + [("secondary", i) for i in range(PHASES["primary"], len(keys))])
    require(schedule == expected, "missing, duplicate or reordered attempts")
    return g, records
