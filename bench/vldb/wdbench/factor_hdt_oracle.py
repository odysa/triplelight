"""Bounded local HDT witnesses and typed scalar replies. No expected answer reaches the interpreter."""

from contextlib import contextmanager
from dataclasses import dataclass
import json
import os
from pathlib import Path
import subprocess

import hdt
from factor_diagnostic import encoded
from factor_scope import digest, require
from reference import mapping
from run import ISOLATED_BNODES, check_body, unique_object
from worker import deadline

ROOT = Path(__file__).resolve().parent
JAVA = ROOT / "factor_hdt"
HISTORY = ROOT.parents[1] / "results/wdbench-hdt-tail/registration.json"
ROW_LIMIT = 100_000
BYTE_LIMIT = 32 << 20
LIMITS = dict(rows=ROW_LIMIT, bytes=BYTE_LIMIT, heap_mb=768, startup=90, timeout=60, grace=5)
COUNTERS = ("components", "searches", "visits", "leaves", "mapped_hits", "raw_constants", "alias_constants")
STATES = ("unsupported", "timeout", "overflow", "error")


def provenance():
    """Use the graph identity and pinned jar list, never historic answer rows."""
    identity = json.loads(HISTORY.read_bytes(), object_pairs_hook=unique_object)
    files = {key: value for key, value in identity["artifacts_sha256"].items() if key.startswith("lib/")}
    require(len(files) == 32)
    graph = {key: identity[key] for key in ("dataset", "expected_subjects", "expected_triples",
                                           "hdt_sha256", "hdt_md5", "index_sha256")}
    # The mapping helper independently checks the identity, uniqueness and arity.
    mapping(ROOT / "variant.json", graph)
    return graph, files


def sources():
    own = sorted(JAVA.glob("*.java"))
    shared = [ROOT / "jena" / f"{name}.java" for name in ("HdtVariant", "HdtIndex", "HdtReference", "TinyHdt")]
    require([path.stem for path in own] == ["HdtBag", "MappingFixture", "OptionalReference", "QueryShape"])
    return {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in own + shared}


def compile_worker(tool, folder):
    """The local build and JVM never write files beside the source graph."""
    _, expected = provenance()
    jars = {str(p.relative_to(tool)): digest(p.read_bytes()) for p in sorted((tool / "lib").glob("*.jar"))}
    require(expected == jars)
    library = str(tool / "lib" / "*")
    classes = folder / "classes"
    classes.mkdir()
    files = [ROOT / name for name in sources()]
    subprocess.run(["javac", "--release", "17", "-cp", library, "-d", classes, *files],
                   timeout=60, check=True, capture_output=True)
    return str(classes) + os.pathsep + library


def jvm(classpath, folder):
    return ["java", "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC", "-XX:+ExitOnOutOfMemoryError",
            f"-Xmx{LIMITS['heap_mb']}m", f"-Djava.io.tmpdir={folder}", f"-XX:ErrorFile={folder}/jvm-%p.log",
            "-cp", classpath]


@dataclass(frozen=True)
class Dataset:
    file: Path
    index: Path
    triples: int
    subjects: int
    replacements: tuple = ()

    def command(self, classpath, directory, rows=ROW_LIMIT, cap=BYTE_LIMIT):
        return [*jvm(classpath, directory), "OptionalReference", self.file, str(1000 * LIMITS["timeout"]),
                str(rows), str(cap), str(self.subjects), self.index, *self.replacements]


def graph(store, index):
    identity, _ = provenance()
    require(hdt.identify(store, False) == {key: identity[key] for key in ("hdt_sha256", "hdt_md5")})
    require(hdt.verify_index(index, identity["hdt_sha256"]) == identity["index_sha256"])
    replacements = mapping(ROOT / "variant.json", identity)
    require(len(replacements) == 58)
    return Dataset(store, index / "reverse.foq", identity["expected_triples"],
                   identity["expected_subjects"], tuple(replacements))


@contextmanager
def interpreter(dataset, classpath, directory, rows=ROW_LIMIT, cap=BYTE_LIMIT):
    cmd = dataset.command(classpath, directory, rows, cap)
    with (directory / "child.log").open("xb") as log, subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as worker:
        try:
            with deadline(LIMITS["startup"]):
                require(worker.stdout.readline(128) == f"ready {dataset.triples}\n".encode())
            yield worker
            if worker.poll() is None:
                worker.stdin.close()
                require(worker.wait(timeout=5) == 0)
        finally:
            if worker.poll() is None:
                worker.kill()


def ask(worker, query, rows=ROW_LIMIT, cap=BYTE_LIMIT):
    require(query and b"\n" not in query and b"\r" not in query)
    with deadline(LIMITS["timeout"] + LIMITS["grace"]):
        worker.stdin.write(query + b"\n")
        worker.stdin.flush()
        fields = worker.stdout.readline(1024).decode("ascii").split()
        if len(fields) == 1 and fields[0] in STATES:
            return dict(status=fields[0]), None, None
        status, count, size, kind, length, *values = fields
        require(status == "ok" and count.isdigit() and count == str(int(count)))
        size, length = int(size), int(length)
        require(kind in ("ok", "oversized_rows", "oversized_bytes"))
        require((kind == "oversized_rows") == (int(count) > rows))
        require(0 < size <= 4096 and 0 <= length <= cap and bool(length) == (kind == "ok"))
        counters = dict(zip(COUNTERS, map(int, values), strict=True))
        require(all(number >= 0 for number in counters.values()) and counters["components"] > 0)
        scalar, bag = worker.stdout.read(size), worker.stdout.read(length)
        require(len(scalar) == size and len(bag) == length)
        reply = dict(status="ok", count=int(count), counters=counters, bag_status=kind)
        return reply, scalar, bag if length else None


def verify(reply, scalar, bag, variables, rows=ROW_LIMIT, cap=BYTE_LIMIT):
    """Check a typed scalar independently of the optional complete bag."""
    if reply["status"] != "ok":
        require(scalar is None and bag is None)
        return dict(status=reply["status"])
    count = reply["count"]
    entry = dict(type="literal", value=str(count), datatype="http://www.w3.org/2001/XMLSchema#integer")
    document = json.loads(scalar, object_pairs_hook=unique_object)
    require(document == dict(head=dict(vars=["n"]), results=dict(bindings=[dict(n=entry)])))
    counter = reply["counters"]
    require(set(counter) == set(COUNTERS) and all(type(v) is int and v >= 0 for v in counter.values()))
    require(type(count) is int and count >= 0 and counter["components"] > 0)
    if counter["components"] == 1:
        require(counter["leaves"] == count)
    require(counter["mapped_hits"] <= counter["visits"])
    status = reply["bag_status"]
    require(status in ("ok", "oversized_rows", "oversized_bytes"))
    require((count > rows) == (status == "oversized_rows") and (bag is not None) == (status == "ok"))
    result = dict(reply, scalar=digest(encoded(document)))
    if bag is not None:
        require(len(bag) <= cap)
        checked = check_body(bag, variables, rows, count, ISOLATED_BNODES)
        require(checked["status"] in ("ok", "unsupported_bnode"))
        result.update(bag=checked)
    return result

def verdict(reply, scalar, bag, variables):
    """Keep malformed answers visible without losing later assignments."""
    try:
        return verify(reply, scalar, bag, variables)
    except (KeyError, ValueError, TypeError, RecursionError):
        return dict(status="invalid_answer")
