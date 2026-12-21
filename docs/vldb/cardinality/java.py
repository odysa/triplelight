"""Pin dependencies, isolate the Java counts and validate all numeric records."""
import os
import subprocess

from ..rescore import BENCH, RESULTS
from audit_pack import parse, require, same
from prepare import digest
import hdt
from reference import mapping

SOURCES = BENCH / "vldb/crj/reference/sizes"
HARNESS = BENCH / "vldb/wdbench"
EVIDENCE = RESULTS / "wd-cardinality-hdt"
UPSTREAM = RESULTS / "wdbench-hdt-tail/registration.json"
PIN = "b532ec34fb944fe8141f526c3517a3237729bd7fc813aa2f2dd957c14ebe75fb"
JAVA_NAMES = ("HdtIndex", "HdtVariant", "HdtReference", "TinyHdt")
REASONS = {"projection", "pattern", "unanchored", "parse", "path", "constant", "empty_arm", "algebra",
           "arm_join", "leaf_join", "predicate_join", "width"}
STATS = ("searches", "visits", "cache_hits", "folded", "cache_writes")


def dependencies():
    data = UPSTREAM.read_bytes()
    require(digest(data) == PIN, "changed HDT dependency list")
    recipe = parse(data)
    graph = {k: recipe[k] for k in ("dataset", "expected_subjects", "expected_triples", "hdt_sha256",
                                    "hdt_md5", "index_sha256")}
    mapping(HARNESS / "variant.json", graph)
    require(graph["mapping_sha256"] == recipe["mapping_sha256"]
            and graph["graph_variant"] == "derived-55-v1", "different mapped graph")
    jars = {k: v for k, v in recipe["artifacts_sha256"].items() if k.startswith("lib/")}
    require(len(jars) == 32, "changed library set")
    return graph, jars


def graph_args(store, index):
    """For acquisition only. Check both raw inputs before opening either in Java."""
    graph, _ = dependencies()
    require(same(hdt.identify(store, False), {k: graph[k] for k in ("hdt_sha256", "hdt_md5")}),
            "wrong primary HDT")
    require(hdt.verify_index(index, graph["hdt_sha256"]) == graph["index_sha256"], "wrong reverse index")
    return [store, str(graph["expected_triples"])], [
        "-", str(graph["expected_subjects"]), index / "reverse.foq", *mapping(HARNESS / "variant.json", graph)]


def source_files():
    return [*(HARNESS / f"jena/{name}.java" for name in JAVA_NAMES), *sorted(SOURCES.glob("*.java"))]


def source_hashes():
    return {str(p.relative_to(BENCH)): digest(p.read_bytes()) for p in source_files()}


def environment():
    return {k: v for k, v in os.environ.items()
            if k not in {"JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "CLASSPATH"}}


def execute(directory, label, command, payload=b"", timeout=90):
    with (directory / f"{label}.out").open("xb") as out, (directory / f"{label}.err").open("xb") as err:
        task = subprocess.run(command, input=payload, timeout=timeout, stdout=out, stderr=err, env=environment())
    require(task.returncode == 0, f"{label} failed with code {task.returncode}, retain private diagnostics")
    return (directory / f"{label}.out").read_bytes()


def compile_java(tool, directory):
    _, jars = dependencies()
    actual = {str(p.relative_to(tool)): digest(p.read_bytes()) for p in sorted((tool / "lib").glob("*.jar"))}
    require(same(actual, jars), "different Java dependencies")
    classes = directory / "classes"
    classes.mkdir()
    library = str(tool / "lib" / "*")
    execute(directory, "compile", ["javac", "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC", "--release", "17",
                                   "-cp", library, "-d", classes, *source_files()])
    return ["java", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-Xmx768m",
            "-XX:+ExitOnOutOfMemoryError", f"-Djava.io.tmpdir={directory}", f"-XX:ErrorFile={directory}/jvm-%p.log",
            "-cp", str(classes) + os.pathsep + library]


def numeric(token):
    require(token.isascii() and token.isdigit() and (token == "0" or not token.startswith("0")),
            "noncanonical integer")
    return int(token)


def unpack(raw, n, mode):
    require(raw.endswith(b"\n") and mode in ("syntax", "scan", "join"), "incomplete capture")
    lines = raw.decode("ascii").splitlines()
    require(lines.pop() == f"E {n}", "incomplete case series")
    graph = None
    if mode == "scan":
        header = lines.pop(0).split()
        require(header[0] == "H" and len(header) == 8, "missing SPO cardinalities")
        keys = ("triples", "subjects", "predicates", "objects", "shared", "filters", "legs")
        graph = dict(zip(keys, map(numeric, header[1:]), strict=True))
    require(len(lines) == n, "unexpected output count")
    entries = []
    for i, line in enumerate(lines):
        kind, index, code, *cells = line.split()
        require(index == str(i), "reordered output")
        if mode == "join":
            require(kind == "J" and code in REASONS | {"count", "work", "timeout", "overflow"}
                    and len(cells) == 1 + len(STATS), "unknown join result")
            number, *metrics = cells
            require((number != "-") == (code == "count"), "partial join answer")
            entries.append(dict(status=code, rows=numeric(number) if code == "count" else None,
                                activity=dict(zip(STATS, map(numeric, metrics), strict=True))))
        else:
            require(kind == "R" and code in REASONS | {"stars"} and len(cells) == 3, "unknown plan")
            centers, arms, number = cells
            require((numeric(centers) > 0) == (code == "stars") and (code == "stars" or numeric(arms) == 0)
                    and (number != "-") == (mode == "scan" and code == "stars"), "inconsistent plan")
            entries.append(dict(status=code, centers=int(centers), arms=numeric(arms),
                                rows=numeric(number) if number != "-" else None))
    return graph, entries
