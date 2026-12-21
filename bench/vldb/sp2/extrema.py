"""Paired Q6 diagnostic on a single worker revision. No graph, terms or query text in the public record."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from answers import XSD, bag
from prepare import SIZES, digest, require
from relations import Graph, TERMS
from runtime import Guarded, Receipt, controls, storage
from trial import TIMEOUT, build, release
from worker import worker_env

LOADER = "6970eab1b94a4c56be38da709698a2d6f0930c3f"
ORACLE = Path(__file__).resolve().parents[2] / "results/system-sp2-v1/observations.json.gz"
ORACLE_SHA = "16566f2f235353d3d17de4b0a1a7d1765c20c4396f612f0cfef53360b5b7a6f0"
COUNT = "2afb78a7cdf2ad9b29fe6ad194263a00f1188af6b91f413e8ba68d924c66047d"
SWITCH = "TL_OPTIONAL_EXTREMA"
LIMITS = dict(timeout=TIMEOUT, grace=2, max_bytes=64 << 20, max_rows=500_000,
              cache_mb=64, memory_mb=128, scratch_limit=64 << 20)
ARMS = ("off", "on", "trace")
QUERIES = ("q6", "count")


def reference():
    require(digest(ORACLE) == ORACLE_SHA, "changed direct reference")
    with gzip.open(ORACLE) as f:
        return json.load(f)


def mirror(query):
    body, n = re.subn(rb"\bSELECT\s+(?:\?\w+\s+){3}WHERE\b",
                      b"SELECT (COUNT(*) AS ?total) WHERE", query)
    require(n == 1, "unexpected pinned projection")
    require(sha256(body).hexdigest() == COUNT, "wrong mirror")
    return body


def target(data, query):
    answer = data["relations"]["answers"]["q6"]
    if query == "q6":
        return answer
    return bag(["total"], [{"total": {"type": "literal", "datatype": XSD + "integer",
                                       "value": str(answer["rows"])}}])


def witnesses(graph):
    """Count compatible pairs and strict dominance without executing a SPARQL join."""
    by_key = defaultdict(Counter)
    for doc, classes in graph.docs.items():
        for year in graph.fields[TERMS + "issued"][doc]:
            require(year.datatype.value == XSD + "integer", "unexpected year type")
            for key in graph.people[doc]:
                by_key[key][int(year.value)] += len(classes)
    left = right = matching = earlier = groups = tied = survivors = 0
    for key, years in by_key.items():
        right_rows = sum(years.values())
        right += right_rows
        names = len(graph.names[key])
        if not names:
            continue
        groups += 1
        left += right_rows * names
        matching += right_rows ** 2 * names
        minimum = years[min(years)] * names
        tied += int(minimum > 1)
        survivors += minimum
        prefix = 0
        for n in map(years.get, sorted(years)):
            earlier += n * names * prefix
            prefix += n
    return dict(left=left, right=right, product=left * right, matching=matching, earlier=earlier,
                groups=groups, tied=tied, survivors=survivors)


def order(scale):
    return ("on", "off", "trace") if scale == 100_000 else ARMS


class Observed(Guarded):
    def start(self):
        with self.args.stderr.open("ab") as handle:
            super().start(stderr=handle)


def run_arm(ledger, binary, store, private, arm):
    directory = private / arm
    directory.mkdir()
    stderr, memory = directory / "stderr", directory / "memory"
    memory.touch()
    trace = arm == "trace"
    flags = {} if arm == "off" else {SWITCH: "1"}
    with controls(flags):
        args = ledger.args(TIMEOUT, store=store, stderr=stderr, memory_log=memory if trace else None,
                           trace_plan=trace, scratch_limit=LIMITS["scratch_limit"])
        actual = {k: v for k, v in worker_env(args).items() if k.startswith(("TL_", "TRIPLELIGHT_"))}
        if trace:
            flags.update(TRIPLELIGHT_TRACE_PLAN="1", TL_MEMORY_LOG=str(memory))
        require(actual == flags and all(getattr(args, k) == n for k, n in LIMITS.items()),
                "wrong worker controls")
        ledger.run("ids", binary, args, Observed, [(arm, q) for q in QUERIES], arm=arm)
    if trace:
        plans = []
        for line in stderr.read_bytes().splitlines():
            if not line.startswith(b"plan_trace strategy=optional-extrema "):
                continue
            row = re.fullmatch(rb"plan_trace strategy=optional-extrema patterns=([0-9]+) "
                               rb"in=([0-9]+) out=([0-9]+) us=[0-9]+ required=([0-9]+) "
                               rb"inspected=([0-9]+) groups=([0-9]+) outcome=accepted", line)
            require(row, "unexpected extrema trace")
            names = ("patterns", "input", "output", "required", "inspected", "groups")
            plans.append(dict(zip(names, map(int, row.groups()), strict=True)))
        charges = [json.loads(line) for line in memory.read_bytes().splitlines()]
        ledger.save("diagnostic", plans=plans, charges=charges)


def release_worker(folder):
    stamp = (folder / "revision").read_text().strip()
    require(re.fullmatch("[0-9a-f]{40}", stamp), "invalid worker revision")
    files = [line.split() for line in (folder / "checksums").read_text().splitlines()]
    for name in ("revision", "wdbench-ids"):
        require([h for h, f in files if f == name] == [digest(folder / name)], "worker changed")
    return dict(revision=stamp, sha256=digest(folder / "wdbench-ids"))


def collect(graphs, loader, worker, directory):
    source = reference()
    directory.mkdir(mode=0o700)
    boot = storage.boot_id()
    tool = release("loader", loader, pin=LOADER, http_only=True)
    candidate = release_worker(worker)
    for n in SIZES:
        private = directory / str(n)
        private.mkdir()
        ledger = Receipt(graphs / str(n), private / "log.jsonl")
        ledger.wire["count"] = mirror(ledger.wire["q6"])
        data = source[str(n)]
        original = data["trial"][0]["graph"]
        require(all(ledger.graph[k] == original[k] for k in ("nt", "ttl", "triples", "scale")), "wrong graph")
        profile = witnesses(Graph(ledger.scale / "graph.ttl"))
        require(profile["survivors"] == target(data, "q6")["rows"], "wrong derived cardinality")
        ledger.save("witnesses", counts=profile)
        ledger.save("protocol", loader=tool, worker=candidate, limits=LIMITS,
                    queries={q: sha256(ledger.wire[q]).hexdigest() for q in QUERIES})
        with TemporaryDirectory(dir=directory) as work:
            store = Path(work) / "db"
            initial = build(ledger, loader, store, {}, engine="common")
            for arm in order(n):
                run_arm(ledger, worker / "wdbench-ids", store, private, arm)
            final = {k: v["sha256"] for k, v in storage.store_files(store, 4).items()}
            require(final == initial, "changed store")
            require(release_worker(worker) == candidate and
                    release("loader", loader, pin=LOADER, http_only=True) == tool, "changed release")
            require(storage.boot_id() == boot, "changed boot")
            ledger.save("unchanged", index=initial)
    return reduce(directory)


def reduce(directory):
    data = reference()
    panels = {}
    protocol = None
    for scale in SIZES:
        path = directory / str(scale) / "log.jsonl"
        panel = [json.loads(line) for line in path.read_bytes().splitlines()]
        def events(name):
            return [r for r in panel if r["event"] == name]

        protocol_event, = events("protocol")
        if protocol is None:
            protocol = protocol_event
        require(protocol == protocol_event, "protocol changed")
        graph = data[str(scale)]["trial"][0]["graph"]
        seal, = events("unchanged")
        attempts = []
        for row in events("attempt"):
            keys = ("phase", "query", "status", "body_sha256", "bytes", "answer", "peak_sampled_scratch_bytes")
            attempts.append({k: row[k] for k in keys if k in row})
        extra, = events("diagnostic")
        counts, = events("witnesses")
        panels[str(scale)] = dict(nt=graph["nt"]["sha256"], triples=graph["triples"],
                                  store=seal["index"], witnesses=counts["counts"], attempts=attempts,
                                  plans=extra["plans"], charges=extra["charges"])
    output = dict(protocol=protocol, oracle=ORACLE_SHA, panels=panels)
    verify(output)
    return output


def verify(output):
    data = reference()
    meta = output["protocol"]
    require(meta["loader"]["revision"] == LOADER and meta["limits"] == LIMITS
            and output["oracle"] == ORACLE_SHA, "changed loader, limits or reference")
    require(re.fullmatch("[0-9a-f]{40}", meta["worker"]["revision"])
            and re.fullmatch("[0-9a-f]{64}", meta["worker"]["sha256"]), "invalid worker")
    require(set(output["panels"]) == set(map(str, SIZES)), "missing panel")
    for scale in SIZES:
        source = data[str(scale)]
        graph = source["trial"][0]["graph"]
        p = output["panels"][str(scale)]
        require(p["nt"] == graph["nt"]["sha256"] and p["triples"] == graph["triples"], "wrong input")
        require(meta["queries"]["q6"] == graph["upstream"]["queries"]["q6"]["request"], "wrong query")
        require(meta["queries"]["count"] == COUNT, "wrong mirror")
        w = p["witnesses"]
        require(w["left"] * w["right"] == w["product"] >= w["matching"] >= w["earlier"] >= 0
                and w["left"] >= w["survivors"] == target(source, "q6")["rows"]
                and 0 <= w["tied"] <= w["groups"] and w["tied"] + w["groups"] <= w["survivors"],
                "inconsistent witness counts")
        assigned = [(arm, query) for arm in order(scale) for query in QUERIES]
        require([(a["phase"], a["query"]) for a in p["attempts"]] == assigned, "changed assignment")
        for a in p["attempts"]:
            require(isinstance(a["status"], str) and a["status"], "missing status")
            if a["status"] == "ok":
                require(0 < a["bytes"] <= LIMITS["max_bytes"]
                        and re.fullmatch("[0-9a-f]{64}", a["body_sha256"]), "invalid body")
                require(a["answer"] == target(source, a["query"]), "wrong typed bag")
            else:
                require("answer" not in a, "answer on failure")
        for i, (plan, ledger) in enumerate(zip(p["plans"], p["charges"], strict=True), 1):
            require(plan["patterns"] == 4 and plan["groups"] == w["groups"] and plan["output"] == w["survivors"]
                    and plan["input"] == plan["inspected"] == w["left"], "wrong trace")
            require(ledger["request"] == i and ledger["v"] == 1 and ledger["force_rows"] is None
                    and ledger["limit_bytes"] == LIMITS["memory_mb"] << 20
                    and plan["required"] <= ledger["peak_reserved_bytes"] <= ledger["limit_bytes"]
                    and ledger["reserved_bytes"] == ledger["live_spill_bytes"] == 0
                    and not ledger["saturated"], "bad reservation ledger")
        require(len(p["plans"]) == len(QUERIES), "missing trace")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--run", nargs=4, type=Path, metavar=("GRAPHS", "LOADER", "WORKER", "PRIVATE"))
    parser.add_argument("--reduce", type=Path)
    args = parser.parse_args()
    if args.run or args.reduce:
        output = collect(*args.run) if args.run else reduce(args.reduce)
        with args.report.open("x") as f:
            json.dump(output, f, sort_keys=True, indent=2)
            f.write("\n")
    verify(json.loads(args.report.read_bytes()))
