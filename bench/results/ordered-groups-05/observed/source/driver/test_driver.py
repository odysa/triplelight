"""Temporary synthetic clocks over real panel commitments. Never launch a process or contact a server."""

import contextlib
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
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import receipts as grade
import panel as p
import driver as trial
import scores

sys.path.insert(0, str(p.PANEL))
import fixtures


def refuse(fn, *args):
    try:
        fn(*args)
    except (AssertionError, ValueError, RuntimeError):
        return
    raise AssertionError("mutation accepted")


def simulated(refs):
    """Generate legal spellings for pinned marker expressions. No route measurement."""

    def spelling(pattern):
        candidate = re.sub(r"\(\?:([^|)]*)[^)]*\)", r"\1", pattern)
        sample = re.sub(r"\[0-9\]\{([0-9]+)\}", lambda m: "0" * int(m[1]), candidate)
        assert re.fullmatch(pattern, sample), (pattern, sample)
        return sample

    return {
        k: {arm: [spelling(v) for v in json.loads(r["markers_" + arm])] for arm in p.ARMS}
        for k, r in refs.items()
    }


def order_test(refs):
    assert "TL_GROUP_PROJECT" not in p.settings(None, False)
    assert p.settings("S", True) == p.settings("V", True)
    assert p.settings("S", False) == p.settings("V", False)
    for arm in p.ARMS:
        env = p.settings(arm, False)
        assert not any("TRACE" in k for k in env)
        assert env["TL_GROUP_PROJECT"] == p.INTENT["arms"][arm]
        assert set(env) == {
            "PATH",
            "LANG",
            "RAYON_NUM_THREADS",
            "BENCH_CACHE_MIB",
            "TL_BRIDGE",
            "TL_ORDERED_PROJECT",
            "TL_GROUP_PROJECT",
        }
    for flag in (True, False):
        jobs = list(p.jobs(flag))
        assert len({j["tag"] for j in jobs}) == len(jobs) == (16 if flag else 192)
        assert all(re.fullmatch(r"slot-[0-9]{3}", j["tag"]) for j in jobs)
    assert len(p.keys(refs, -2)) == 29 and len(p.keys(refs, -1)) == 7
    assert p.keys(refs, -2) + p.keys(refs, -1) == list(refs)
    for api in p.APIS:
        arm_pos, arm_edges = Counter(), Counter()
        key_pos, key_edges = Counter(), Counter()
        combinations = set()
        previous = None
        for b in p.BLOCKS:
            group = [j for j in jobs if j["block"] == b]
            lead = group[0]["api"]
            seq = tuple(j["arm"] for j in group if j["api"] == api)
            cases = tuple(p.keys(refs, b))
            assert all(j["lead"] == lead for j in group)
            assert [j["arm"] for j in group[4:]] == [j["arm"] for j in group[3::-1]]
            assert set(seq) == set(p.ARMS) and set(cases) == set(p.TIMED)
            if b % 2:
                assert previous == (seq[::-1], cases[::-1], lead)
            previous = seq, cases, lead
            combinations.add((seq, cases))
            arm_pos.update((lead, i, c) for i, c in enumerate(seq))
            key_pos.update((lead, i, c) for i, c in enumerate(cases))
            arm_edges.update((lead, a, c) for a, c in zip(seq, seq[1:]))
            key_edges.update((lead, a, c) for a, c in zip(cases, cases[1:]))
        assert len(combinations) == 24
        assert len({seq for seq, _ in combinations}) == 4
        assert len({keys for _, keys in combinations}) == 6
        for counts, n, size in (
            (arm_pos, 3, 32),
            (arm_edges, 3, 24),
            (key_pos, 2, 72),
            (key_edges, 2, 60),
        ):
            assert len(counts) == size and set(counts.values()) == {n}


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
    assert nt.name == "graph.nt" and encoded == b"synthetic" and count == 25047


def stub(d, run, job, refs, diag, traces):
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
        for i, k in enumerate(keys * 2):
            ref = refs[k]
            ns = {"F": 80, "X": 40 if ref["category"] == "admit" else 140}.get(m, 100)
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
                for marker in traces[k][m]:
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
        (True, -2, "http", "X"),
        (True, -1, "ids", "S"),
        (False, 0, "http", "V"),
        (False, 1, "ids", "F"),
    ):
        job = next(
            j for j in p.jobs(diag) if j["api"] == api and j["arm"] == arm and j["block"] == block
        )
        root = run / ("diagnostic" if diag else "timed")
        d = root / job["tag"]
        args = d, job, refs, diag
        stderr = d / "stderr"
        text = stderr.read_text()
        if block == -2:
            stderr.write_text(text.replace("GROUP253 observed", "GROUP253 visible", 1))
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
    for n in (1, 2, 12, 24):
        assert scores.gm([Fraction(2000001, 2000000)] * n) == 1.0
        assert scores.gm([Fraction(2000003, 2000000)] * n) == 1.000002
    assert scores.gm([Fraction(1, 4), Fraction(4)]) == 1
    assert scores.distribution(range(1, 25))["p99_ns"] == 24
    run = tmp / "run"
    shutil.copytree(p.PANEL / "data", run / "data")
    (run / "data/graph.nt").write_bytes(fixtures.graph_bytes())
    (run / "data/queries").mkdir()
    for q in fixtures.requests():
        (run / "data/queries" / (q.name + ".rq")).write_text(q.text() + "\n")
    (run / "store").mkdir()
    for name in ("MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"):
        (run / "store" / name).touch()
    (run / "jena").mkdir()
    refs = p.cases(run)
    order_test(refs)
    smoke_graph(tmp)
    traces = simulated(refs)
    native_test(tmp)
    http_test(tmp)
    src = tmp / "mock"
    for name in ["Cargo.lock", "Cargo.toml", "bench/vldb/passes.rs", "examples/embedded_bench.rs"]:
        (src / name).parent.mkdir(exist_ok=True, parents=True)
        (src / name).write_text("synthetic " + name)
    marker = src / "crates/triplelight-exec/src/sequence/ordered.rs"
    marker.parent.mkdir(parents=True)
    marker.write_text('"observed"')
    refuse(p.fingerprint, p.source(src))
    for name in p.EXE:
        (tmp / name).write_text("non-executable synthetic contents " + name)
        (tmp / name).chmod(0o500)

    def mark(d, name, *args):
        assert name == "arq"
        p.save(d / "arq.exit", 0)
        p.save(
            d / "arq.stdout",
            dict(
                ok=True,
                matched=36,
                cases=36,
                protocol="jena-5.4",
                errors=[],
                failures={},
                scale="observed",
                graph_sha256=p.sha(run / "data/graph.nt"),
                requests_sha256=p.sha(run / "data/requests.tsv"),
                verified={k: r["body_sha256"] for k, r in refs.items()},
            ),
        )

    tick = itertools.count(1_000_000, 1_000_000)
    with (
        patch.multiple(
            p,
            SOURCE_PIN=p.digest(p.canonical(p.source(src)).encode()),
            host=lambda: {"synthetic": True},
            validate_graph=fake_graph,
        ),
        patch.multiple(
            trial, run_gate=mark, snapshot_graph=graph, execute=lambda *args: stub(*args, traces)
        ),
        patch.object(trial.time, "monotonic_ns", side_effect=lambda: next(tick)),
        patch.dict(os.environ, {"OBS_UNTIL": "9999999999", "OBS_BUILD": "dry only"}),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        os.environ["OBS_SOURCE"] = p.digest(p.canonical(p.source(src)).encode())
        trial.register(run, src, tmp, tmp / "triplelight")
        os.environ["OBS_PLAN"] = p.verify(run / "plan")
        binding = grade.plan(run, os.environ["OBS_PLAN"])
        trial.acquire(run, True)
        os.environ["OBS_GATE"] = p.verify(run / "diagnostic")
        with patch.dict(os.environ, {"OBS_GATE": "0" * 64}):
            refuse(grade.phase, run, binding, True)
        trial.acquire(run, False)
        os.environ["OBS_TIMED"] = p.verify(run / "timed")
        with patch.dict(os.environ, {"OBS_TIMED": "0" * 64}):
            refuse(grade.phase, run, binding, False)
        out = tmp / "results"
        grade.grade(run, out)
        p.verify(out)
        report = p.load(out / "summary.json")
        assert report["responses"] == 2304 and report["diagnostic_responses"] == 576
        assert report["rows"] == 89856 * 384 and report["body_bytes"] == 11771472 * 384
        assert report["all_contrast_losses"] == 2016
        for name, ratio in (("primary", 0.4), ("against_sham", 0.4), ("practical", 0.5), ("sham", 1)):
            assert len(report[name]) == 4
            for r in report[name]:
                assert r["gm"] == r["gm_earlier"] == r["gm_later"] == ratio
                assert r["faster"] == 24 * int(ratio < 1)
        for table, n in (
            ("actions", 3456),
            ("blocks", 1728),
            ("latency", 48),
            ("key_latency", 96),
            ("ratios", 72),
            ("keys", 144),
            ("interaction", 96),
            ("worker_ratios", 12),
        ):
            assert len((out / (table + ".tsv")).read_text().splitlines()) == n + 1
        refuse(grade.plan, run, "0" * 64)
        reject_worker_mutations(run, refs)
        inventory = io.StringIO()
        with contextlib.redirect_stdout(inventory):
            grade.failures(tmp / "absent")
        missing = [json.loads(text) for text in inventory.getvalue().splitlines()]
        assert len(missing) == 208 and sum(r["missing"] for r in missing) == 2880
        measured = sum(x.stat().st_size for x in tmp.rglob("*") if x.is_file())
    return report, measured


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as root,
        patch.object(
            trial,
            "time",
            Mock(
                time=lambda: 1,
                time_ns=lambda: 1_000_000_000,
                monotonic=lambda: 1,
                monotonic_ns=Mock(side_effect=itertools.count(10, 10)),
            ),
        ),
        patch.object(trial.shutil, "disk_usage", return_value=Mock(free=2_000_000_000)),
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
        report["responses"],
        "timed slots.",
    )
    print("Balanced schedules and null controls verified. Rejected changed answers and routes.")
    print("Temporary files removed.", size, "bytes.")
