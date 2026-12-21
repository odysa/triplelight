"""Reconstruct campaign intent, replay typed bags and account for missed calls."""
from collections import Counter
from hashlib import sha256 as digest
import json
from pathlib import Path
import re
import tempfile

import fixtures
from observation import require, signature, unique
from storage import sha256
from system_plan import BUILD, POLICIES, PANEL, PRIMARY, campaign, requests


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def check_setup(root):
    complete = load(root / "complete.json")
    files = {str(p.relative_to(root)): sha256(p) for p in root.rglob("*")
             if p.is_file() and p != root / "complete.json"}
    require(files == complete["files"], "incomplete or changed files")
    plan = load(root / "schedule.json")
    contract = load(root / "contract.json")
    spec = contract["spec"]
    fingerprint = digest(json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(contract["format"] == "system-run-v1" and fingerprint == plan["fingerprint"]
            == contract["fingerprint"], "registration mismatch")
    require(spec["policies"] == POLICIES and spec["builds"] == BUILD
            and spec["panel"] == json.loads(json.dumps(PANEL)), "unrecognized switches")
    for release in ("main", "candidate"):
        require(re.fullmatch("[0-9a-f]{40}", spec[release]["revision"]) and
                all(re.fullmatch("[0-9a-f]{64}", sha) for sha in spec[release]["files"].values()), "binary pin")
    require(complete["boot"] == plan["boot"] and plan["boot"], "boot mismatch")
    folder = root / "input"
    manifest = load(folder / "manifest.json")
    require(plan["manifest_sha256"] == sha256(folder / "manifest.json")
            and manifest["graph_sha256"] == sha256(folder / "graph.nt"), "input mismatch")
    for case in manifest["cases"]:
        require(case["query_sha256"] == sha256(folder / "queries" / (case["id"] + ".rq")), "query mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        oracle = fixtures.generate(Path(tmp) / "independent", manifest["family"], manifest["size"],
                                   manifest["split"], plan["salt"])
        require(oracle == manifest, "fixture disagrees with the graph oracle")
    settings = spec["settings"]
    cases = {case["id"]: case for case in manifest["cases"]}
    expected = list(campaign(settings["panels"], settings["modes"], settings["runs"], cases,
                             settings["clients"], settings["iterations"], settings["diagnostics"]))
    require(len(expected) == complete["launches"] and expected == plan["launches"], "schedule mismatch")
    require(manifest["size"] == settings["size"], "wrong scale")
    return contract, plan, manifest


def grouped(path, launches):
    """Records are sequential. Failed workers may leave a suffix unexecuted."""
    with path.open() as stream:
        rows = (json.loads(line, object_pairs_hook=unique) for line in stream)
        previous = 0
        for index, launch in enumerate(launches):
            start = next(rows, None)
            require(start and start["index"] == index and start["event"] == "start"
                    and previous <= start["t_ns"], "missing or reordered launch")
            calls = []
            for row in rows:
                require(row["index"] == index, "crossed worker records")
                if row["event"] == "end":
                    break
                require(row["event"] == "request" and row["slot"] == len(calls), "request order")
                calls.append(row)
            else:
                raise ValueError("unfinished worker")
            require(row["t_ns"] >= start["t_ns"], "negative worker duration")
            previous = row["t_ns"]
            yield index, launch, row, calls
        require(next(rows, None) is None, "extra records")


class Replay:
    def __init__(self, root, manifest, settings):
        self.root = root
        self.cases = {case["id"]: case for case in manifest["cases"]}
        self.settings = settings
        self.seen = {}

    def answer(self, case, result):
        status = result["status"]
        if status not in ("ok", "mismatch", "invalid_answer"):
            require("typed" not in result and "body_sha256" not in result, "partial result")
            return
        key = result["body_sha256"]
        require(re.fullmatch("[0-9a-f]{64}", key), "invalid result identifier")
        if key not in self.seen:
            body = (self.root / "answers" / key).read_bytes()
            require(digest(body).hexdigest() == key, "answer digest")
            try:
                typed = signature(body)
            except (ValueError, KeyError, TypeError, IndexError):
                typed = None
            self.seen[key] = (typed, len(body))
        typed, size = self.seen[key]
        require(result["typed"] == typed and result["bytes"] == size <= self.settings["max_bytes"],
                "altered answer receipt")
        equal = typed == self.cases[case]["typed"] and all(
            result.get(k, typed[0]) == typed[0] for k in ("id_rows", "owned_rows"))
        expected = "invalid_answer" if typed is None else ("ok" if equal else "mismatch")
        require(status == expected, "wrong answer classification")

    def calls(self, launch, end, actual):
        expected = list(requests(launch))
        require(len(actual) <= len(expected), "unplanned calls")
        if end["status"] == "complete":
            require(len(actual) == len(expected) and end["startup_ns"] > 0, "missing calls")
            if launch["kind"] == "throughput":
                require(end["makespan_ns"] > 0 and len(end["priming"]) == len(expected), "incomplete burst")
            if not self.settings["smoke"]:
                require(end["ready"] and end["final"], "missing Linux counters")
                if launch["kind"] == "latency":
                    require(end["before_open"]["resident"] == 0 and end["after_open"]["pages"] > 0,
                            "cold-open precondition")
                if launch["kind"] != "probe":
                    require(end["warm"]["resident"] == end["warm"]["pages"] > 0, "warm precondition")
        for prime in end.get("priming", []):
            self.answer(PRIMARY, prime)
        for i, slot in enumerate(expected):
            if i >= len(actual):
                yield dict(**slot, status="missed", reason=end["status"])
                continue
            result = actual[i]
            require(all(result[k] == v for k, v in slot.items()), "query/mode order")
            self.answer(slot["query"], result)
            if result["status"] == "ok":
                require(result[launch["mode"] + "_ns"] > 0, "missing clock")
            if (not self.settings["smoke"] and slot["cache"] == "warm"
                    and launch["kind"] == "latency"):
                pages = result["residency"]
                require(pages["resident"] == pages["pages"] > 0, "warm request without resident pages")
            yield result


def validate_build(build, layout, triples):
    files = build["files"]
    require(set(files) == {"MANIFEST", "dictionary.unified", "spo", "pso", "osp", "pos"}
            and build["store_bytes"] == sum(x["bytes"] for x in files.values()), "store inventory")
    require(build["label"] == layout and build["wall_s"] > 0 and build["verify"]["wall_s"] > 0
            and build["bytes_per_triple"] == build["store_bytes"] / triples
            and build["triples_per_s"] == triples / build["wall_s"] and build["samples"] > 0
            and build["peak_allocated_bytes"] >= build["peak_temporary_bytes"] >= 0, "build metrics")
    flags = BUILD[layout]
    adaptive = int("TL_ADAPTIVE" in flags)
    ordinary = f"RDFIDX0{5+adaptive}"
    for name in ("pos", "spo", "pso", "osp"):
        shared = name == "pos" and "TL_SHARED_POS" in flags
        choices = {f"RDFPOS0{1+adaptive}" if shared else ordinary}
        if "TL_PACK_FENCES" in flags:
            choices.add("RDFPOS14" if shared else "RDFIDX08")
        require(build["formats"][name] in choices, f"wrong {name} format")


def verify_components(builds):
    """Require byte parity across repetitions and all unaffected components."""
    components = {}
    for (_, layout), build in builds.items():
        flags = BUILD[layout]
        # Run encoding is temporary. Shared lanes affect POS only. The
        # dictionary codec preserves IDs and all four permutation sequences.
        dictionary = flags.get("TL_TERM_PACK")
        ordinary = flags.get("TL_ADAPTIVE"), flags.get("TL_PACK_FENCES")
        pos = ordinary, flags.get("TL_SHARED_POS"), flags.get("TL_POS_CALL_BYTES")
        keys = dict(spo=ordinary, pso=ordinary, osp=ordinary, pos=pos,
                    MANIFEST=(pos, dictionary))
        keys["dictionary.unified"] = dictionary
        for name, file in build["files"].items():
            key = (name, keys[name])
            require(components.setdefault(key, file) == file, f"{layout} altered {name}")


def read_segment(directory, row, name):
    start, end = row["start_bytes"][name], row["end_bytes"][name]
    path = directory / name
    require(0 <= start <= end <= path.stat().st_size, "log truncation")
    with path.open("rb") as f:
        f.seek(start)
        return f.read(end - start).decode("utf-8").splitlines()


def memory_by_request(path, actual):
    # The response pipe and resource log are different file descriptors.
    # Request identity comes from the worker, not a concurrent stat() sample.
    lines = path.read_bytes().splitlines(keepends=True)
    require(len(lines) <= len(actual), "extra memory records")
    reports = {}
    for ordinal, raw in enumerate(lines, 1):
        require(raw.endswith(b"\n"), "short memory record")
        item = json.loads(raw, object_pairs_hook=unique)
        require(item["v"] == 1 and item["request"] == ordinal, "memory sequence")
        reports[ordinal] = item
    require(all(row["status"] != "ok" or row["slot"] + 1 in reports for row in actual),
            "missing memory record")
    return reports


def diagnostic(root, row, case, memory):
    folder = root / "logs" / str(row["index"])

    def records(name):
        return [json.loads(line, object_pairs_hook=unique) for line in read_segment(folder, row, name)]

    require(memory["request"] == row["slot"] + 1 and not memory["saturated"]
            and memory["reserved_bytes"] == memory["live_spill_bytes"] == memory["cleanup_failures"] == 0
            and memory["peak_reserved_bytes"] <= memory["limit_bytes"], "resource leak or wrong request")
    decisions = records("planner")
    paths = records("paths")
    factors = records("factors")
    for factor in factors:
        require(factor["count"] == case["expected_count"] and
                sorted((factor["sources"], factor["targets"])) == sorted((case["sources"], case["targets"])),
                "incorrect factor receipt")
    access = Counter()
    for line in read_segment(folder, row, "stderr"):
        if line.startswith("packed_access "):
            for key, value in (s.split("=", 1) for s in line.split()[1:]):
                access[key] += int(value)
    plan = Counter((x["shape"], x["operator"], x["outcome"]) for x in decisions)
    # One query can contain multiple accepted plans, misses and fallbacks.
    return dict(memory=memory, paths=paths, factors=factors, packed=dict(access),
                decisions=decisions, packed_inputs=plan["intersection", "Packed", "Accepted"],
                rectangle=any(x["shape"] == "rectangle" and x["outcome"] == "Accepted" for x in decisions),
                strategy=[x["strategy"] for x in paths if x["eligible"] and not x["fallback"]])


def audit(root):
    root = Path(root)
    contract, schedule, manifest = check_setup(root)
    replay = Replay(root, manifest, contract["spec"]["settings"])
    audited, builds = [], {}
    for i, launch, end, calls in grouped(root / "records.jsonl", schedule["launches"]):
        name = launch["layout"]
        key = launch["half"], name
        if launch["kind"] == "build":
            require(not calls and key not in builds, "duplicate build")
            if end["status"] == "complete":
                validate_build(end["build"], name, manifest["triples"])
                builds[key] = end["build"]
        else:
            require((key in builds) == (end["status"] != "no_store"), "unknown store")
            calls = list(replay.calls(launch, end, calls))
            if launch["kind"] == "probe" and any(r["status"] == "ok" for r in calls):
                reports = memory_by_request(root / "logs" / str(i) / "memory",
                                            [r for r in calls if "slot" in r])
                for row in calls:
                    if row["status"] == "ok":
                        row["evidence"] = diagnostic(root, row, replay.cases[row["query"]],
                                                     reports[row["slot"] + 1])
        audited.append(dict(index=i, launch=launch, receipt=end, requests=calls))
    verify_components(builds)
    return dict(contract=contract, boot=schedule["boot"], workload=manifest, results=audited)
