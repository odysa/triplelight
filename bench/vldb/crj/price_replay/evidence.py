"""Authenticate the fixed capture, rebuild its inputs and validate every request."""

from collections import Counter
import gzip
from io import BytesIO
from pathlib import Path
import re

if __package__:
    from . import oracle as o, workload as w
else:
    import oracle as o
    import workload as w


HERE = Path(__file__).resolve().parent
INDEX = "e1248e35281c814dc294ca7708b93311253824749cadbdb9fbb68b804952f995"
GUARDS = {"memory_limit", "timeout"}


class Capture:
    """All blobs are ASCII. No archive key is used as a filesystem path."""

    def __init__(self):
        pins = (HERE / "pins.json").read_bytes()
        o.same(o.digest(pins), INDEX, "pin manifest")
        self.index = o.load(pins)
        o.same(self.index["schema"], "common-goal-captures-1", "schema")
        archive = (HERE / "captures.json.gz").read_bytes()
        o.same(o.digest(archive), self.index["sha256"], "compressed capture")
        raw = gzip.decompress(archive)
        o.same(len(raw), self.index["raw_bytes"], "uncompressed size")
        self.blobs = {k: text.encode("ascii") for k, text in o.load(raw).items()}
        o.same(len(self.blobs), self.index["files"], "blob count")
        for k, blob in self.blobs.items():
            o.same(o.digest(blob), k, "content address")
        self.used = set()

    def blob(self, sha):
        self.used.add(sha)
        return self.blobs[sha]

    def record(self, sha):
        data = self.blob(sha)
        obj = o.load(data)
        o.same(data == o.encode(obj) + b"\n", True, "noncanonical record")
        return obj

    def finish(self):
        o.same(sorted(self.used), sorted(self.blobs), "unreferenced evidence")


def lines(raw):
    o.expect(not raw or raw.endswith(b"\n"), "truncated JSON lines")
    return [o.load(line) for line in raw.splitlines()]


def receipts(cap, ref):
    plan = cap.record(ref["plan"])
    end = cap.record(ref["seal"])
    panel, ver = ref["panel"], ref["version"]
    o.expect(type(ver) is int and ver in o.VERSIONS[panel], "unknown operator")
    o.subset(
        plan,
        dict(
            version=ver,
            schema=panel,
            engine=cap.index["engine"],
            limits=w.LIMITS,
            build=w.BUILD,
            budget_s=300,
        ),
        "registration",
    )
    o.subset(end, dict(stable=True, stamp_present=True, plan=ref["plan"]), "seal")
    manifest = end["build"]["manifest"]
    o.expect(bool(re.fullmatch("[0-9a-f]{64}", manifest)), "missing manifest")
    o.subset(end["build"], dict(code=0, after=manifest), "build")
    graph = cap.blob(plan["graph"]["sha256"])
    o.expect(w.graph_bytes(panel) == graph, "generated graph differs")
    o.same(plan["graph"]["triples"], len(graph.splitlines()), "triple count")
    workers = lines(cap.blob(end["workers_sha256"]))
    jobs = plan["jobs"]
    slots = sum(len(j["queries"]) for j in jobs)
    o.same([len(graph.splitlines()), len(jobs), slots], o.SIZE[panel], "denominator")
    for job, expected, worker in zip(jobs, w.schedule(panel, ver), workers, strict=True):
        o.subset(job, expected, "job")
        o.subset(
            worker,
            dict(
                code=0, name=job["name"], query_sha256=job["query_sha256"], strategy=job["strategy"]
            ),
            "worker",
        )
    keys = ("phase", "side", "queries", "wave", "memory", "timeout", "query_sha256")
    layout = o.digest(o.encode([{k: j[k] for k in keys} for j in jobs]))
    if panel != "price-panel-1":
        o.same(layout, plan["layout_sha256"], "layout")
    answers = {
        (case, side): w.answer(case, side)
        for case in (*w.CASES[panel], "mixed")
        for side in ("forward", "reverse")
    }
    o.same(
        {f"{c}/{s}": w.signature(bag) for (c, s), bag in answers.items()},
        plan["tickets"],
        "reference bags",
    )
    meta = dict(
        source_schema=panel,
        version=ver,
        engine=plan["engine"],
        graph=plan["graph"],
        plan_sha256=ref["plan"],
        seal=ref["seal"],
        stamp_present=end["stamp_present"],
        manifest_sha256=manifest,
        inputs_sha256=o.digest(o.encode(plan["inputs"])),
        tickets_sha256=o.digest(o.encode(plan["tickets"])),
        layout_sha256=layout,
        controls_sha256=o.digest(o.encode({k: plan[k] for k in ("limits", "build", "budget_s")})),
        scheduled=len(jobs),
        slots=slots,
    )
    return meta, o.parse_graph(graph), answers, list(zip(jobs, workers, strict=True))


def frame(stream, expected, answer):
    head = stream.readline(129)
    match = re.fullmatch(rb"(ok|memory_limit|timeout) [0-9]+ ([0-9]+) ([0-9]+)\n", head)
    o.expect(match and len(head) <= 128, "malformed reply")
    status = match[1].decode("ascii")
    count, size = int(match[2]), int(match[3])
    o.same(status, expected, "status")
    o.expect(
        count <= w.LIMITS["max_rows"] and size <= w.LIMITS["max_bytes"], "frame exceeds limits"
    )
    if status != "ok":
        o.same([size, count], [0, 0], "guard response")
        return dict(status=status, rows=0, typed=None)
    body = stream.read(size)
    o.same(len(body), size, "reply truncation")
    data = o.load(body)
    keys = ("s", "t", "w")
    o.same(sorted(data["head"]["vars"]), keys, "projection")
    rows = Counter()
    for binding in data["results"]["bindings"]:
        o.same(sorted(binding), keys, "bound columns")
        for term in binding.values():
            o.expect(
                set(term) == {"type", "value"}
                and term["type"] == "uri"
                and isinstance(term["value"], str),
                "non-IRI answer",
            )
        rows[tuple(binding[k]["value"] for k in keys)] += 1
    o.same(sum(rows.values()), count, "row count")
    o.same(sorted(rows.items()), sorted(answer.items()), "typed answer or multiplicity")
    return dict(status=status, **w.signature(rows))


def memory(mem, job, request):
    o.subset(
        mem,
        dict(
            v=1,
            request=request,
            limit_bytes=job["memory"] << 20,
            force_rows=None,
            reserved_bytes=0,
            saturated=False,
            cleanup_failures=0,
            unwound_bytes=0,
            spill_bytes=0,
            live_spill_bytes=0,
            aborted_spill_bytes=0,
            peak_spill_bytes=0,
            refusals=int(job["phase"] == "memory_limit"),
        ),
        "memory",
    )
    peak = mem["peak_reserved_bytes"]
    o.expect(type(peak) is int and 0 <= peak <= mem["limit_bytes"], "query peak")
    o.same(mem["refused_bytes"] > 0, job["phase"] == "memory_limit", "refused bytes")
    return dict(query_peak=peak, refused=mem["refused_bytes"], admitted=mem["admitted_bytes"])


def proof(graph, version, job, case, tape, steps):
    wanted = w.orient(w.tickets(case), job["side"])
    ids = {name[1:-1].decode("ascii"): i for i, name in graph[2].items()}
    ordered = list(dict.fromkeys((ids[x], ids[y]) for x, y, _ in wanted))
    o.same(tape["pairs"], ordered, "first occurrence order")
    result = o.replay(*graph[:2], tape, version, job["policy"], job["side"], steps=steps)
    # The independently derived prices are compared to the original forecast last.
    o.check_meter(job["meter"], result["meter"], "predicted counters")
    o.subset(result["work"], job["work"], "predicted work")
    o.same(result["optimum"], job["optimum"], "predicted prices")
    o.same(o.digest(o.encode(tape)), job["proof_sha256"], "predicted tape")
    return dict(
        result,
        side=job["side"],
        case=case,
        ok=True,
        meeting=job["policy"].endswith("-meeting"),
        query_sha256=job["query_sha256"],
        **o.fingerprints(graph, tape),
    )


def dispatch(job, case, log, budget, expected):
    o.subset(
        log,
        dict(
            v=1,
            strategy=job["strategy"],
            plus=True,
            inverse=job["side"] == "reverse",
            rows=len(w.tickets(case)),
            predicate_known=True,
            trace_omitted=False,
            fallback=False,
        ),
        "operator",
    )
    if case == "mixed":
        o.subset(
            log,
            dict(
                eligible=False,
                reason="mixed_goal",
                events=0,
                edges=0,
                seeks=0,
                counts=0,
                rounds=0,
                skipped_vertices=0,
                certificate_roots=0,
            ),
            "mixed",
        )
        return {}
    m = expected["work"]["declared_roots"]
    sources, targets = (m, 1) if job["side"] == "forward" else (1, m)
    o.subset(
        log,
        dict(eligible=True, reason="eligible", pairs=m, sources=sources, targets=targets),
        "activation",
    )
    o.check_meter(log, expected["meter"], "measured counters")
    peak, scratch = log["peak_bytes"], log["scratch_bytes"]
    wm, union = log.get("watermark_bytes", 0), log["union_bytes"]
    o.expect(
        0 < log["input_bytes"] <= peak <= budget["query_peak"]
        and log["input_bytes"] + scratch == peak,
        "search reservation",
    )
    o.expect(
        0 <= wm <= scratch
        and 0 <= union <= scratch - wm
        and (union > 0) == (log["union_vertices"] > 0),
        "table reservation",
    )
    return dict(
        search_peak=peak, input=log["input_bytes"], scratch=scratch, union=union, watermark=wm
    )


def audit_block(cap, ref, with_steps=False):
    meta, graph, answers, jobs = receipts(cap, ref)
    traces, calls = {}, []
    for job, worker in jobs:
        phase, side, name = job["phase"], job["side"], job["name"]
        original, guard = job["strategy"] is None, phase in GUARDS
        files = {k: cap.blob(v) for k, v in worker["files"].items()}
        names = {"dispatch", "memory", "reply", "stderr"}
        if phase == "tiny":
            names.add("tape")
        o.same(sorted(files), sorted(names), "file set")
        o.expect(not files["stderr"], "nonempty stderr")
        reply = BytesIO(files["reply"])
        o.expect(reply.readline(80) == f"ready {meta['graph']['triples']}\n".encode(), "store size")
        logs, mem = lines(files["dispatch"]), lines(files["memory"])
        o.same(len(logs), 0 if guard or original else len(job["queries"]), "dispatch count")
        o.same(len(mem), len(job["queries"]), "memory count")
        for n, case in enumerate(job["queries"]):
            kind = (
                phase
                if guard or phase == "tiny"
                else "off"
                if original
                else "mixed"
                if case == "mixed"
                else "meter"
            )
            observation = frame(reply, phase if guard else "ok", answers[case, side])
            budget = memory(mem[n], job, n + 1)
            key = job["strategy"], case
            if kind == "tiny":
                (tape,) = lines(files["tape"])
                steps = [] if with_steps else None
                measured = proof(graph, ref["version"], job, case, tape, steps)
                measured["tape_sha256"] = worker["files"]["tape"]
                if with_steps:
                    measured["steps"] = steps
                o.expect(key not in traces, "duplicate trace")
                traces[key] = measured
            if logs:
                details = dispatch(job, case, logs[n], budget, traces.get(key))
                budget.update(details)
                if kind in ("tiny", "meter"):
                    field = "trace_memory" if kind == "tiny" else "memory"
                    traces[key][field] = budget
            calls.append(
                dict(
                    worker=name,
                    request=n + 1,
                    kind=kind,
                    side=side,
                    case=case,
                    strategy=job["strategy"],
                    **observation,
                    **budget,
                )
            )
        o.expect(reply.read(1) == b"", "unclaimed reply bytes")
    o.same(len(calls), meta["slots"], "unclaimed requests")
    for r in traces.values():
        o.expect("memory" in r and "trace_memory" in r, "unpaired evidence")
    return dict(meta, tiny=len(traces), tiny_failed=0, results=list(traces.values()), calls=calls)
