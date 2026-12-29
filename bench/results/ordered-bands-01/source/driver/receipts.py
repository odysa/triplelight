"""Offline receipt checks and matched descriptive contrasts. No reruns or trimming."""

import csv
import json
import os
import sys
import traceback
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import panel as p
import scores


def rows(path):
    result = []
    for line in path.read_text().splitlines():
        r = json.loads(line)
        assert line == p.canonical(r)
        result.append(r)
    return result


def plan(run, pin, check_index=True):
    d = run / "plan"
    if check_index:
        p.verify(d, pin)
    b = p.load(d / "binding.json")
    source = p.load(d / "sources.json")
    assert p.fingerprint(source) == b["source"]
    assert b["source_before"] == b["source"]
    assert b["command"].strip() and (d / "build.log").stat().st_size
    with zipfile.ZipFile(d / "source.zip") as z:
        assert z.namelist() == sorted(source)
        for n, h in source.items():
            assert p.digest(z.read(n)) == h
    assert (d / "intent.json").read_bytes() == (p.KIT / "intent.json").read_bytes()
    p.equal(b["inputs"], p.snapshot(run))
    p.equal(b["binary"], p.inventory(d / "bin"))
    assert set(b["binary"]) == set(p.EXE)
    for phase in ("diagnostic", "timed"):
        p.equal(b[phase], list(p.jobs(phase == "diagnostic")))
    assert p.load(d / "arq.exit") == 0
    refs = p.cases(run)
    report = json.loads((d / "arq.stdout").read_text())
    p.equal(
        report,
        dict(
            ok=True,
            matched=12,
            cases=12,
            scale="weighted",
            protocol="jena-5.4",
            graph_sha256=p.sha(run / "data/graph.nt"),
            requests_sha256=p.sha(run / "data/requests.tsv"),
            verified={k: v["body_sha256"] for k, v in refs.items()},
            failures={},
            errors=[],
        ),
    )
    p.equal(b["roster"], [p.keys(refs, i) for i in (*p.GATES, *p.BLOCKS)])
    return b


def worker(d, job, refs, diag):
    a = job["arm"]
    order = p.keys(refs, job["block"])
    ids = job["api"] == "ids"
    assert {f.name for f in d.iterdir()} == {
        "meta.json",
        "wait.json",
        "samples.jsonl",
        "stdout",
        "stderr",
    }
    p.equal(p.load(d / "meta.json"), dict(job=job, order=order, env=p.settings(a, diag)))
    wait = p.load(d / "wait.json")
    assert set(wait) == {"exit", "pid", "started_ns", "user_s", "sys_s", "peak_bytes", "wall_ns"}
    assert type(wait["exit"]) is int and wait["exit"] == (0 if ids else -15)
    assert all(type(wait[k]) in (int, float) and wait[k] >= 0 for k in ("user_s", "sys_s"))
    for k in ("pid", "started_ns", "peak_bytes", "wall_ns"):
        assert type(wait[k]) is int and wait[k] > 0
    assert wait["wall_ns"] <= 90 * 10**9
    times = rows(d / "samples.jsonl")
    native = (d / "stdout").read_text().splitlines()
    assert len(native) == (len(order) * 2 if ids else 0)
    trace = p.read_trace(d / "stderr", order, refs, a, diag)
    return assemble(job, refs, wait, times, trace, native)


def assemble(job, refs, wait, times, trace, native=None):
    """Decode admitted timings, including public replays with no native stdout."""
    ids = job["api"] == "ids"
    order = p.keys(refs, job["block"])
    a = job["arm"]
    observations = []
    for i, (r, k) in enumerate(zip(times, order * 2, strict=True)):
        s, j = divmod(i, len(order))
        ref = refs[k]
        n = int(ref["rows"])
        assert type(r["ns"]) is int and r["ns"] > 0
        assert type(r["drop_ns"]) is int and r["drop_ns"] >= 0
        if ids and native is not None:
            assert native[i] == f"{j} {s} {n} {r['ns']} {r['drop_ns']}"
        if not ids:
            assert r["drop_ns"] == 0
        p.equal(
            r,
            dict(
                key=k,
                ordinal=i,
                ns=r["ns"],
                drop_ns=r["drop_ns"],
                rows=n if ids else None,
                code=None if ids else 200,
                media=None if ids else "application/sparql-results+json",
                size=int(ref["body_bytes"]),
                sha256=ref["body_sha256"],
                ok=True,
            ),
        )
        tags = trace[i] if trace else []
        observations.append(
            dict(
                **job,
                sweep=s,
                ordinal=i,
                key=k,
                profile=ref["profile"],
                category=ref["category"],
                expected_action=p.expected_action(a, ref["category"]),
                case_position=j,
                cohort=ref["cohort"],
                nonuniform=ref["nonuniform"],
                model_matches=ref["matches"],
                model_weighted=ref["weighted"],
                model_pushes=ref["pushes"],
                model_saved=ref["saved"],
                **{"model_band_" + k: v for k, v in ref["band"].items()},
                rows=n,
                body_bytes=r["size"],
                ns=r["ns"],
                drop_ns=r["drop_ns"],
                markers=p.canonical(tags),
            )
        )
    assert sum(r["ns"] + r["drop_ns"] for r in times) <= wait["wall_ns"]
    query_ns = sum(r["ns"] for r in times)
    return observations, dict(
        **job,
        **wait,
        calls=len(times),
        query_ns=query_ns,
        drop_ns=sum(t["drop_ns"] for t in times),
        serial_qps=round(len(times) * 1e9 / query_ns, 2),
        worker_qps=round(len(times) * 1e9 / wait["wall_ns"], 2),
    )


def phase(run, b, diag, check_index=True):
    name = "diagnostic" if diag else "timed"
    d = run / name
    if check_index:
        p.verify(d, os.environ["BAND_GATE" if diag else "BAND_TIMED"])
    meta = p.load(d / "phase.json")
    until = meta["until"]
    assert type(until) is int and until > 0
    p.equal(
        meta,
        dict(
            host=b["host"],
            plan=p.sha(run / "plan/index.json"),
            until=until,
            gate=None if diag else p.sha(run / "diagnostic/index.json"),
        ),
    )
    refs = p.cases(run)
    members = {"phase.json", "dispatch.jsonl"} | {j["tag"] for j in b[name]}
    if check_index:
        members.update(("index.json", "errors.json"))
    if diag:
        members.update(("graph.stdout", "graph.stderr", "graph.exit"))
        assert p.load(d / "graph.exit") == 0
        count = json.loads((run / "data/manifest.json").read_text())["triples"]
        p.validate_graph(run / "data/graph.nt", (d / "graph.stdout").read_bytes(), count)
    assert {q.name for q in d.iterdir()} == members
    history, workers = [], []
    end = 0
    for job, log in zip(b[name], rows(d / "dispatch.jsonl"), strict=True):
        assert set(log) == {"job", "utc", "mono", "free"}
        p.equal(log["job"], job)
        assert all(type(log[k]) is int for k in ("free", "utc", "mono"))
        assert log["free"] >= p.MIN_FREE and end < log["mono"] and 0 < log["utc"] < until * 10**9
        observations, process = worker(d / job["tag"], job, refs, diag)
        assert process["started_ns"] >= log["mono"]
        end = process["started_ns"] + process["wall_ns"]
        assert end - log["mono"] < until * 10**9 - log["utc"]
        history.extend(observations)
        workers.append(process)
    if diag:
        assert len(workers) == 10 and len(history) == 240
        check_routes(history)
    else:
        assert len(workers) == 600 and len(history) == 14400
    return history, workers


def check_routes(history):
    evidence, producers = {}, {}
    for r in history:
        key = r["key"]
        tags = json.loads(r["markers"])
        cell = r["api"], r["sweep"], key, r["arm"]
        assert cell not in evidence and r["block"] == -1
        evidence[cell] = tags
        assert tags[0].startswith("BRIDGE190 Bits Few ")
        assert producers.setdefault(key, tags[0]) == tags[0]
        assert "BRIDGE190 fallback" not in tags
        prefix, action, *numbers = tags[-1].split()
        assert prefix == "GROUP253" and action == r["expected_action"]
        counters = {k: int(v) for k, v in (field.split("=") for field in numbers)}
        packed = action == "weighted" or action.endswith("-packed")
        assert len(tags) == (3 if packed else 2)
        assert counters["rows"] == r["rows"] and counters["matches"] == r["model_matches"]
        if packed:
            assert tags[1].startswith("ORDERED223 packed ")
            assert counters["weighted"] == r["model_weighted"]
            assert counters["pushes"] == r["model_pushes"]
        if action in ("banded", "binned"):
            assert counters["runs"] == r["model_band_runs"]
            assert counters["mixed"] == r["model_band_mixed"]
        if action == "binned":
            assert counters["bins"] == r["model_band_bins"]
        r["observed_action"] = action
        for name in ("runs", "mixed", "weighted", "pushes", "bins"):
            r["trace_" + name] = counters.get(name)
    assert len(producers) == 12 and len(evidence) == 240
    for (api, sweep, key, arm), tags in evidence.items():
        weighted = evidence[api, sweep, key, "T"]
        if arm == "S":
            for u, v in zip(tags, weighted, strict=True):
                if u != v:
                    assert u.startswith("ORDERED223 packed ") and v.startswith("ORDERED223 packed ")
        action = tags[-1].split()[1]
        if action.endswith("-packed"):
            assert tags[-1] == weighted[-1].replace("GROUP253 weighted ", f"GROUP253 {action} ")
        if action == "binned":
            arm_b = evidence[api, sweep, key, "B"][-1]
            expected = arm_b.replace("GROUP253 banded ", "GROUP253 binned ")
            assert tags[-1].split(" bins=")[0] == expected


def routes(history):
    fields = ("cohort", "api", "sweep", "arm", "category", "observed_action", "trace_bins")
    # Blank means inapplicable. Only the binned route reports a numeric bin count.
    counts = Counter(tuple(r[k] for k in fields) for r in history)
    return [dict(zip(fields, group), calls=n) for group, n in sorted(counts.items())]


def stream_table(stream, data, template):
    writer = csv.DictWriter(stream, fieldnames=list(template), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(data)


def table(path, data, template):
    with path.open("x", newline="") as stream:
        stream_table(stream, data, template)


def grade(run, out):
    out.mkdir()
    errors = []
    try:
        b = plan(run, os.environ["BAND_PLAN"])
        diag, diagnostic_workers = phase(run, b, True)
        history, workers = phase(run, b, False)
        tables, report = scores.reduce(history, workers)
        tables.update(
            diagnostic=diag,
            routes=routes(diag),
            diagnostic_workers=diagnostic_workers,
            timed=history,
            workers=workers,
        )
        for stem, data in tables.items():
            schema = {"losses": "actions", "block_losses": "blocks"}.get(stem, stem)
            table(out / (stem + ".tsv"), data, tables[schema][0])
        controls = {(r["api"], r["sweep"], r["key"]): r["markers"] for r in diag if r["arm"] == "T"}
        report["sham_packed_counter_differences"] = sum(
            r["markers"] != controls[r["api"], r["sweep"], r["key"]] for r in diag if r["arm"] == "S"
        )
        report["diagnostic_responses"] = len(diag)
        report["diagnostic_scatter"] = sum(bool(r["trace_bins"]) for r in diag)
        report["diagnostic_comparison_order_D"] = sum(r["trace_bins"] == 0 for r in diag)
        report["diagnostic_capacity_D"] = sum(r["observed_action"] == "binned-packed" for r in diag)
        assert report["diagnostic_scatter"] == 16
        assert report["diagnostic_comparison_order_D"] == 28
        assert report["diagnostic_capacity_D"] == 4
        report["pins"] = {k: p.sha(run / k / "index.json") for k in ("plan", "diagnostic", "timed")}
        p.save(out / "summary.json", report)
    except BaseException:
        errors.append(traceback.format_exc())
    print(p.seal(out, errors))


def failures(run):
    for name in ("diagnostic", "timed"):
        d = run / name
        for job in p.jobs(name == "diagnostic"):
            out = d / job["tag"]
            planned = 24
            receipt = out / "samples.jsonl"
            ok = bad = partial = 0
            if receipt.is_file():
                for line in receipt.read_bytes().splitlines():
                    try:
                        if json.loads(line).get("ok") is True:
                            ok += 1
                        else:
                            bad += 1
                    except (ValueError, AttributeError):
                        partial += 1
            wt = out / "wait.json"
            cause = d / (job["tag"] + ".failure.json")
            print(
                p.canonical(
                    dict(
                        phase=name,
                        **job,
                        worker_directory=out.is_dir(),
                        planned=planned,
                        missing=max(0, planned - ok - bad - partial),
                        reported_ok=ok,
                        reported_bad=bad,
                        unreadable=partial,
                        cause=cause.read_text(errors="replace") if cause.is_file() else None,
                        wait=wt.read_text(errors="replace") if wt.is_file() else None,
                    )
                )
            )


if __name__ == "__main__":
    run = Path(sys.argv[2]).resolve(strict=True)
    if sys.argv[1] == "failures":
        failures(run)
    elif sys.argv[1] == "check":
        binding = plan(run, os.environ["BAND_PLAN"])
        data, _ = phase(run, binding, True)
        print("Admitted diagnostic calls", len(data))
    else:
        assert sys.argv[1] == "grade"
        grade(run, Path(sys.argv[3]))
