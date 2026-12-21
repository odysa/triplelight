"""Serial native diagnostic. Preserve each attempt and bind instrumented responses to each request."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
from types import SimpleNamespace

from yago_cases import SUB, TYPE, R, template
from yago_family import read, save
from yago_reference import DeadlineExceeded, canonical, digest, session
from yago_source import require
from worker import Worker

NATIVE = {"ids": "wdbench-ids", "owned": "wdbench-owned", "http": "triplelight", "probe": "wdbench-probe"}
ORDINARY = ("ids", "owned", "http")
STRATEGIES = ("forward", "reverse", "heuristic", "independent", "paired", "meeting", "auto")
POLICIES = {
    "default": {},
    **{key: dict(TL_CRJ=key, TL_CRJ_FRAME="carry", TL_RELATION_WINDOW="adaptive") for key in STRATEGIES},
}
for key in ("retire", "matching", "two_matched"):
    POLICIES[key] = dict(POLICIES["paired"], TL_CRJ_FACTOR=key)
POLICIES["bound"] = dict(POLICIES["retire"], TL_CRJ_SELECT="bound")
for key in ("bits", "scalar"):
    POLICIES[key] = dict(POLICIES["paired"], TL_CRJ_SUPPORT=key)


def panel(labels):
    for control in ("paired", "retire"):
        for mode in ORDINARY:
            yield control, mode, 128, labels
    for control in ("default", *STRATEGIES, "retire", "matching", "two_matched"):
        yield control, "probe", 128, labels


def sensitivity():
    a, b, c = ("typed-targets", "typed-forward", "typed-reverse")
    yield "paired", "probe", 128, [a, b, c, "inverse-forward", "inverse-reverse"]
    yield "retire", "probe", 128, [a, b, c]
    for key in ("bits", "scalar", "bound"):
        yield key, "probe", 128, [a]
    yield "default", "probe", 128, [a, b, c]
    for control in ("paired", "retire"):
        for mode in ORDINARY:
            yield control, mode, 128, [a, b, c]
    for key in ("bits", "scalar"):
        yield key, "probe", 128, [a]
    for mib in (193, 194, 208, 256, 240):
        yield "retire", "probe", mib, [a]
    for mib in (8, 9, 10):
        yield "paired", "probe", mib, [b]
    yield "retire", "probe", 288, [a]


def extra_queries():
    start = f"?e <{TYPE}> ?c"
    end = f"?t <{TYPE}> <{R}Class>"
    middle = f"?t ^<{SUB}>+ ?c"

    def ordered(a, b):
        return f"SELECT (COUNT(*) AS ?n) WHERE {{ {a} . {middle} . {b} }}"

    return {"inverse-forward": ordered(start, end), "inverse-reverse": ordered(end, start)}


class Subject(Worker):
    def start(self):
        super().start(environment=self.args.environment, stderr=self.args.error)


def environment(control, mode, folder):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_", "RAYON_"))}
    env.update(POLICIES[control], RAYON_NUM_THREADS="1")
    if mode == "probe":
        env["TRIPLELIGHT_TRACE_PLAN"] = "1"
        for var, name in [("TL_MEMORY_LOG", "memory"), ("TL_CRJ_LOG", "paths"),
                          ("TL_CRJ_FACTOR_LOG", "factor"), ("TL_CRJ_SUPPORT_LOG", "support")]:
            file = folder / (name + ".jsonl")
            file.touch(exist_ok=False)
            env[var] = str(file)
    return env


def ask(worker, label, text, target):
    row = template(label, text)
    try:
        result, body = worker.ask(text.encode())
        row.update(result)
        if row["status"] == "ok":
            row["typed"] = canonical(body, False)
            if row["typed"] != target:
                row["status"] = "mismatch"
    except (ValueError, TypeError, KeyError, AttributeError, DeadlineExceeded, OSError,
            TimeoutError, RuntimeError) as exc:
        worker.stop("failure")
        row.update(status="failure", reason=type(exc).__name__)
    return row


def run(inputs, native, base, output, extra):
    manifest = read(inputs / "manifest.json")
    probes = read(inputs / "queries.json")
    db = base / "db"
    require(digest(base / "graph.nt") == manifest["nt"], "different RDF graph")
    require(manifest["queries_sha256"] == digest(inputs / "queries.json"), "different probes")
    require(all(case["status"] == "ok" and not case["ordered"] for case in manifest["cases"]),
            "missing reference")
    targets = {case["label"]: case["typed"] for case in manifest["cases"]}
    require(len(targets) == len(probes) == len(manifest["cases"]), "duplicate queries")
    if extra:
        for label, text in extra_queries().items():
            probes[label] = text
            targets[label] = targets["typed-targets"]
    plan = list(sensitivity() if extra else panel(list(targets)))
    expected = {file: pin for pin, file in [line.split() for line in (native / "checksums").read_text().splitlines()]}
    hashes = {file: digest(native / file) for file in ("revision", *NATIVE.values())}
    require(hashes.items() <= expected.items(), "changed native binaries")
    settings = dict(cache_mb=128, timeout=10, grace=4, startup_timeout=60, max_rows=250000, max_bytes=16 << 20)
    output.mkdir(mode=0o700)
    save(output / "plan.json", dict(revision=(native / "revision").read_text().strip(), binaries=hashes,
                                   nt=manifest["nt"], reference=digest(inputs / "manifest.json"),
                                   db_manifest=digest(db / "MANIFEST"), dictionary=digest(db / "dictionary.unified"),
                                   config=settings, policies=POLICIES, plan=plan))
    statuses = Counter()
    for k, (policy, mode, memory, names) in enumerate(plan):
        folder = output / str(k)
        folder.mkdir()
        counts = Counter()
        with (folder / "requests.jsonl").open("x") as stream, (folder / "child.log").open("xb") as err:
            config = SimpleNamespace(**settings, memory_mb=memory, store=db, error=err,
                                     expected_triples=manifest["triples"],
                                     environment=environment(policy, mode, folder))
            with session("ids" if mode == "probe" else mode, native / NATIVE[mode], config, Subject) as worker:
                for name in names:
                    row = ask(worker, name, probes[name], targets[name])
                    if mode == "probe":
                        row["end"] = {key: (folder / (key + ".jsonl")).stat().st_size
                                      for key in ("memory", "paths", "factor", "support")}
                    print(json.dumps(row, sort_keys=True), file=stream, flush=True)
                    counts[row["status"]] += 1
        statuses.update(counts)
        print(k, policy, mode, memory, dict(counts), flush=True)
    save(output / "complete.json", dict(statuses))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("inputs", "native", "base", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--sensitivity", action="store_true")
    args = parser.parse_args()
    run(args.inputs, args.native, args.base, args.output, args.sensitivity)
