"""Temporary synthetic clocks over real panel commitments. Never launch a process or contact a server."""

import contextlib
import csv
import io
import itertools
import json
import os
import re
from fractions import Fraction
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import arq
import grade
import panel as p
import trial
import scores
import reference


def refuse(fn, *args):
    try:
        fn(*args)
    except (AssertionError, ValueError, RuntimeError):
        return
    raise AssertionError("mutation accepted")


def order_test(refs):
    assert p.settings("A", False) == p.settings(None, False)
    for diag in (True, False):
        assert p.settings("S", diag) == p.settings("C", diag)
        assert p.settings("R", diag) | {"TL_GROUP_PROJECT": "page-recover"} == p.settings("C", diag)
        jobs = list(p.jobs(diag))
        assert len({j["tag"] for j in jobs}) == len(jobs) == (8 if diag else 96)
        assert all(re.fullmatch(r"slot-[0-9]{3}", j["tag"]) for j in jobs)
    for arm in p.ARMS:
        assert all("TRACE" not in k for k in p.settings(arm, False))
    assert len(p.keys(refs, -1)) == 68
    assert [
        sum(r["hidden_sensitive"] for r in refs.values() if r["section"] == section)
        for section in p.SECTIONS
    ] == [0, 5, 7, 5]
    assert Counter(r["route"] for r in refs.values()) == dict(rank=30, recover=34, fallback=1, inactive=3)
    assert all(refs[k]["route"] == "recover" for k in refs if k.startswith(("fresh-", "cross-")))
    assert all(p.route(refs[k], "R") == "fallback" for k in refs if k.startswith(("fresh-", "cross-")))
    assert all(
        refs[k]["start"] == n for k, n in (("random-tightwide", 14063), ("stress-tightwide", 16345))
    )
    assert refs["probe-ninth"]["markers"] == ["PAGE336 fallback"]
    assert refs["probe-pastwide"]["histograms"] == refs["probe-endwide"]["rows"] == 0
    assert refs["probe-tiewide"]["histograms"] == 4
    perms = Counter()
    for api in p.APIS:
        arm_pos, edges, earlier = Counter(), Counter(), Counter()
        lead_pos, lead_edges = Counter(), Counter()
        key_pos, quarters = Counter(), Counter()
        prev = None
        for b in p.BLOCKS:
            group = [j for j in jobs if j["block"] == b]
            lead = group[0]["api"]
            seq = tuple(j["arm"] for j in group if j["api"] == api)
            cases = p.keys(refs, b)
            assert all(j["lead"] == lead for j in group)
            assert all(j["api"] == lead for j in group[:4])
            assert all(j["api"] != lead for j in group[4:])
            assert set(seq) == set(p.ARMS) and set(cases) == set(p.keys(refs, 0))
            if b % 2:
                assert prev == (seq[::-1], cases[::-1], lead)
            prev = seq, cases, lead
            for column in zip(*(cases[i : i + 12] for i in range(0, 48, 12)), strict=True):
                assert len({refs[x]["base"] for x in column}) == 1
                assert {refs[x]["section"] for x in column} == set(p.SECTIONS)
            perms[seq] += 1
            arm_pos.update(enumerate(seq))
            lead_pos.update((lead, i, c) for i, c in enumerate(seq))
            key_pos.update((i % 12, c) for i, c in enumerate(cases))
            quarters.update((i // 12, c) for i, c in enumerate(cases))
            edges.update(itertools.pairwise(seq))
            lead_edges.update((lead, a, c) for a, c in itertools.pairwise(seq))
            earlier.update(pair for pair in p.PAIRS if seq.index(pair[0]) < seq.index(pair[1]))
        for counts, size, multiplicity in (
            (arm_pos, 16, 3),
            (edges, 12, 3),
            (key_pos, 576, 1),
            (quarters, 192, 3),
            (earlier, 6, 6),
        ):
            assert len(counts) == size and set(counts.values()) == {multiplicity}
        assert len(lead_pos) == 32 and set(lead_pos.values()) == {1, 2}
        assert len(lead_edges) == 24 and set(lead_edges.values()) == {1, 2}
    assert len(perms) == 24 and set(perms.values()) == {1}


def smoke_graph(root):
    path = root / "sample.nt"
    path.write_text("<s> <p> <o> .\n")
    triple = {v: dict(type="uri", value=v) for v in "spo"}
    graph = dict(head=dict(vars=list("spo")), results=dict(bindings=[triple]))
    p.validate_graph(path, json.dumps(graph).encode(), 1)
    triple["p"]["type"] = "literal"
    refuse(p.validate_graph, path, json.dumps(graph).encode(), 1)


def graph(d, run):
    (d / "graph.stdout").write_bytes(b"synthetic")
    (d / "graph.stderr").touch()
    p.save(d / "graph.exit", 0)


def fake_graph(nt, encoded, count):
    assert nt.name == "graph.nt" and encoded == b"synthetic" and count == 73976


def stub(d, run, job, refs, diag):
    d.mkdir()
    api, m = job["api"], job["arm"]
    ids = api == "ids"
    keys = p.keys(refs, job["block"])
    p.save(d / "meta.json", dict(job=job, env=p.settings(m, diag), order=keys))
    p.save(
        d / "wait.json",
        dict(
            exit=0 if ids else -15,
            pid=1 + int(job["tag"][-3:]),
            started_ns=trial.time.monotonic_ns(),
            wall_ns=100000,
            peak_bytes=2048,
            user_s=0.0,
            sys_s=0.0,
        ),
    )
    with (
        (d / "samples.jsonl").open("x") as history,
        (d / "stdout").open("x") as std,
        (d / "stderr").open("x") as err,
    ):
        print("open and statistics in 100µs" if ids else "statistics ready after 0.05s", file=err)
        for i, k in enumerate(keys * 2):
            ref = refs[k]
            ns = 100 if m == "A" else 80
            if m == "R" and p.route(ref, m) == "fallback":
                ns = 125
            if m in "CS" and k == "fresh-tightwide":
                ns = 130
            count = int(ref["rows"])
            data = dict(
                ordinal=i,
                key=k,
                ns=ns,
                drop_ns=int(ids),
                rows=count if ids else None,
                ok=True,
                code=None if ids else 200,
                media=None if ids else "application/sparql-results+json",
                size=int(ref["body_bytes"]),
                sha256=ref["body_sha256"],
            )
            print(p.canonical(data), file=history)
            if ids:
                print(i % len(keys), i // len(keys), count, ns, 1, file=std)
            if diag:
                for marker in p.markers(ref, m):
                    print(marker, file=err)


def native_test(d):
    root = d / "example"
    folder = root / "export"
    folder.mkdir(parents=True)
    stream = root / "stdout"
    stream.write_text("0 0 1 2 3\n0 1 1 4 5\n")
    for n in (0, 1):
        (folder / f"0-{n}.json").write_bytes(b"example")
    refs = {"one": dict(rows=1, body_bytes=7, body_sha256=p.digest(b"example"))}
    rows = []
    trial.native(root, ["one"], refs, rows)
    assert [r["ns"] for r in rows] == [2, 4] and all(r["ok"] for r in rows)
    (folder / "0-1.json").write_bytes(b"failure")
    rows = []
    trial.native(root, ["one"], refs, rows)
    assert rows[1]["ok"] is False and (root / "rejected-1.json").read_bytes() == b"failure"
    stream.write_text("0 0 1 2 3 4\n")
    refuse(trial.native, root, ["one"], refs, [])


def http_test(tmp):
    root = tmp / "fake-http"
    root.mkdir()
    (root / "stderr").write_text("statistics ready after 1s")
    body = b"sample"
    ref = dict(one=dict(body_sha256=p.digest(body), body_bytes=len(body)))
    with (
        patch.object(trial.socket, "create_connection"),
        patch.object(trial.http.client, "HTTPConnection") as ctor,
    ):
        conn = ctor.return_value
        response = conn.getresponse.return_value
        response.status = 200
        response.getheader.side_effect = lambda name, *_: (
            str(len(body)) if name == "Content-Length" else "application/sparql-results+json"
        )
        response.isclosed.return_value = True
        response.read.side_effect = [body, b"", body, b""]
        recorded = []
        trial.web(root, 0, ["one"], ref, {"one": b"unused"}, recorded)
        assert all(r["ok"] for r in recorded) and len(recorded) == 2
        assert ctor.call_count == conn.close.call_count == 2
        response.read.side_effect = [body, b"", body, b""]
        response.status = 500
        rejected = []
        trial.web(root, 0, ["one"], ref, {"one": b"unused"}, rejected)
        assert len(rejected) == 2 and all(not r["ok"] for r in rejected)
        assert (root / "rejected-1.json").read_bytes() == body


def reject_worker_mutations(run, refs):
    for diag, block, api, arm in (
        (True, -1, "http", "R"),
        (True, -1, "http", "C"),
        (True, -1, "ids", "S"),
        (True, -1, "ids", "A"),
        (False, 0, "http", "A"),
        (False, 1, "ids", "R"),
    ):
        job = next(j for j in p.jobs(diag) if j["api"] == api and j["arm"] == arm and j["block"] == block)
        root = run / ("diagnostic" if diag else "timed")
        d = root / job["tag"]
        args = d, job, refs, diag
        stderr = d / "stderr"
        text = stderr.read_text()
        if diag and arm in "RCS":
            mutations = ["PAGE336 rank", "PAGE336 fallback", "histograms=4", "BRIDGE190"]
            if arm != "R":
                mutations.extend(["PAGE339 recover", "inner=4096"])
            for mutation in mutations:
                assert mutation in text
                stderr.write_text(text.replace(mutation, "wrong", 1))
                refuse(grade.worker, *args)
        stderr.write_text(text + "BRIDGE190 fallback\n")
        refuse(grade.worker, *args)
        refuse(p.verify, root)
        stderr.write_text(text)
        for path, defect in (
            (d / "meta.json", {"env": {"TL_GROUP_PROJECT": "changed"}}),
            (d / "wait.json", {"wall_ns": 90 * 10**9 + 1}),
        ):
            previous = path.read_bytes()
            path.write_text(p.canonical(p.load(path) | defect) + "\n")
            refuse(grade.worker, *args)
            path.write_bytes(previous)
        log = d / "samples.jsonl"
        data = grade.rows(log)
        for defect in (
            {"ns": 0},
            {"ns": True},
            {"ok": False},
            {"media": "text/plain"},
            {"code": 500},
            {"sha256": "wrong"},
            {"ordinal": 2},
            {"key": "other"},
            {"size": 1},
            {"rows": 9},
        ):
            log.write_text(
                "".join(p.canonical(v if i else v | defect) + "\n" for i, v in enumerate(data))
            )
            refuse(grade.worker, *args)
        log.write_text("".join(p.canonical(v) + "\n" for v in data))
        grade.worker(*args)


def run_tests(tmp):
    for n in (1, 2, 12, 144):
        assert scores.gm([Fraction(2000001, 2000000)] * n) == 1.0
        assert scores.gm([Fraction(2000003, 2000000)] * n) == 1.000002
    assert scores.gm([Fraction(1, 4), Fraction(4)]) == 1
    assert scores.distribution(range(1, 145))["p99_ns"] == 143
    assert reference.bounds([(0, 0, 0, 0)] * 4, 1, 2) == (1, 3, 4, 0)
    assert reference.bounds([(i, 0, 0, 0) for i in range(5)], 1, 20) == (1, 5, 7, 2)
    assert reference.bounds([], 100, 10) == (0, 0, 0, 0)
    refuse(list, reference.jena_rows('{"head": {}, "head": {}}', ("x",)))
    run = tmp / "run"
    with contextlib.redirect_stdout(io.StringIO()):
        reference.prepare(run)
    refs = p.cases(run)
    p.snapshot(run)
    order_test(refs)
    assert arq.GRAPH in arq.launcher()
    text = "".join(f"{k}\t{v['query']}\n" for k, v in sorted(refs.items()))
    assert p.digest(text.encode()) == arq.REQUESTS
    empty = b'{"head":{"vars":["g","a","b"]},"results":{"bindings":[]}}'
    assert arq.assess(empty, refs["probe-pastwide"]) == 0
    refuse(arq.assess, empty, refs["probe-lastwide"])
    smoke_graph(tmp)
    native_test(tmp)
    http_test(tmp)
    src = tmp / "mock"
    src.mkdir()
    for name in ["Cargo.lock", "Cargo.toml"]:
        (src / name).touch()
    for name in ["bench/vldb/passes.rs", "examples/embedded_bench.rs"]:
        (src / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(p.SRC / name, src / name)
    marker = src / "crates/triplelight-exec/src/sequence/ordered.rs"
    marker.parent.mkdir(parents=True)
    marker.write_text('"page-rank" "page-recover" "PAGE336 fallback" "PAGE339 recover"')
    kernel = src / "crates/triplelight-exec/src/expr/sort/iri_rank/project/lanes/mask/page.rs"
    kernel.parent.mkdir(parents=True)
    kernel.write_text("placeholder")
    for name in p.EXE:
        (tmp / name).write_text("synthetic contents " + name)
        (tmp / name).chmod(0o500)

    tick = itertools.count(1_000_000, 1_000_000)
    with (
        patch.multiple(p, SRC=src, host=lambda: {"boot": "mock"}, validate_graph=fake_graph),
        patch.multiple(trial, snapshot_graph=graph, execute=stub),
        patch.object(trial.time, "monotonic_ns", side_effect=lambda: next(tick)),
        patch.dict(
            os.environ, {"PG339_UNTIL": str(int(trial.time.time()) + 550), "PG339_BUILD": "dry only"}
        ),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        os.environ["PG339_SOURCE"] = p.digest(p.canonical(p.source()).encode())
        trial.register(run, tmp, tmp / "triplelight")
        os.environ["PG339_PLAN"] = p.verify(run / "plan")
        binding = grade.plan(run, os.environ["PG339_PLAN"])
        trial.acquire(run, True)
        os.environ["PG339_GATE"] = p.verify(run / "diagnostic")
        with patch.dict(os.environ, {"PG339_GATE": "0" * 64}):
            refuse(grade.phase, run, binding, True)
        trial.acquire(run, False)
        os.environ["PG339_TIMED"] = p.verify(run / "timed")
        with patch.dict(os.environ, {"PG339_TIMED": "0" * 64}):
            refuse(grade.phase, run, binding, False)
        out = run / "report"
        grade.grade(run, out)
        p.verify(out)
        report = p.load(out / "summary.json")
        assert report["timed_calls"] == 9216 and report["diagnostic_responses"] == 1088
        assert report["diagnostic_routes"] == dict(
            ordinary=272, rank=360, recover=272, fallback=148, inactive=36
        )
        assert report["slower_calls"] == 1440 and report["slower_blocks"] == 96
        assert len(report["primary"]) == 4 and report["meets_directional_target"]
        assert not report["sham_flags"] and not report["unchanged_flags"]
        assert len(report["pooled_p99_flags"]) == 24
        for r in report["primary"]:
            assert r["block_total"] == 0.673333 and r["block_p99"] == 1.04
            assert r["pooled_p99"] == 1.04 and r["pooled_p50"] == 0.64
            assert r["gm"] == r["earlier"] == r["later"] == r["omit_mirror_max"]
            assert r["gm"] == round((0.64**11 * 1.04) ** (1 / 12), 6)
            assert r["call_losses"] == 12
        for table, n in (
            ("actions", 13824),
            ("blocks", 1152),
            ("latency", 64),
            ("ratios", 96),
            ("keys", 1152),
            ("worker_ratios", 144),
            ("losses", 1440),
            ("block_losses", 96),
            ("prior", 48),
            ("matched", 8),
        ):
            assert len((out / f"{table}.tsv").read_text().splitlines()) == n + 1, table
        with (out / "matched.tsv").open(newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                prior = row["scope"] == "prior_decline"
                assert int(row["n"]) == (12 if prior else 132)
                assert float(row["relative_CR"]) == (1.0 if prior else 0.64)
                assert float(row["relative_SC"]) == float(row["cross_over_stress_A"]) == 1.0
        with (out / "prior.tsv").open(newline="") as f:
            for row in csv.DictReader(f, delimiter="\t"):
                if row["pair"] == "CR":
                    assert float(row["gm"]) == (1 if row["scope"] == "narrow" else 0.64)
        refuse(grade.plan, run, "0" * 64)
        reject_worker_mutations(run, refs)
        broken = tmp / "broken"
        (broken / "plan").mkdir(parents=True)
        (broken / "plan/index.json").touch()
        p.save(broken / "plan/sources.json", p.source())

        def reject_one(*args):
            raise RuntimeError("synthetic failure")

        with (
            patch.object(grade, "plan", return_value=binding),
            patch.object(p, "cases", return_value=refs),
            patch.object(trial, "execute", reject_one),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            refuse(trial.acquire, broken, True)
        inadmissible = broken / "diagnostic"
        assert len(grade.rows(inadmissible / "dispatch.jsonl")) == 1
        assert "synthetic failure" in p.load(inadmissible / "slot-000.failure.json")["reason"]
        assert p.load(inadmissible / "errors.json")[0][0] == "slot-000"
        refuse(p.verify, inadmissible)
        inventory = io.StringIO()
        with contextlib.redirect_stdout(inventory):
            grade.failures(broken)
        missing = [json.loads(text) for text in inventory.getvalue().splitlines()]
        assert len(missing) == 104 and sum(r["missing"] for r in missing) == 10304
        assert "synthetic failure" in missing[0]["cause"]
        measured = p.allocated(tmp)
        assert measured < 23_500_000, measured
    return report, measured


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory(dir=p.KIT) as root,
        patch("subprocess.Popen", side_effect=AssertionError("synthetic checks only")),
        patch("socket.socket", side_effect=AssertionError("offline only")),
    ):
        try:
            report, size = run_tests(Path(root))
        except Exception:
            for path in Path(root).rglob("errors.json"):
                print(path.name, path.read_text()[:850])
            raise
    print("Offline synthetic checks only. No engine or Jena launched.")
    print(
        "Accepted",
        report["diagnostic_responses"],
        "diagnostics and",
        report["timed_calls"],
        "timed slots.",
    )
    print("Balanced schedules and null controls verified. Rejected changed answers and routes.")
    print("Temporary files removed.", size, "bytes.")
