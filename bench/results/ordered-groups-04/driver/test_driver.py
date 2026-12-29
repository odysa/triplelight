"""Temporary synthetic clocks over real panel commitments. Never launch a process or contact a server."""

import contextlib
import io
import itertools
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import driver
import protocol as p
import receipts

sys.path.insert(0, str(p.KIT.parent))
import audit as archive

sys.path.insert(0, str(p.PANEL))
import generate


def check_files():
    names = (
        "README.md",
        "count.json",
        "counts.patch.gz",
        "driver.py",
        "protocol.py",
        "receipts.py",
        "test_driver.py",
        "visible.json",
        "visible.patch.gz",
    )
    expected = "".join(f"{p.sha(p.KIT / name)}  {name}\n" for name in names)
    assert (p.KIT / "SHA256SUMS").read_bytes() == expected.encode("ascii"), "driver file drift"


def refuse(fn, *args):
    try:
        fn(*args)
    except (AssertionError, ValueError, RuntimeError):
        return
    raise AssertionError("mutation accepted")


def synthetic_markers(refs):
    """Choose a legal marker spelling for the protocol smoke test. No execution claim."""

    def spelling(pattern):
        first = re.sub(r"\(\?:([^|)]*)[^)]*\)", r"\1", pattern)
        sample = re.sub(r"\[0-9\]\{([0-9]+)\}", lambda m: "0" * int(m[1]), first)
        assert re.fullmatch(pattern, sample)
        return sample

    return {
        k: {arm: [spelling(v) for v in json.loads(row["markers_" + arm])] for arm in p.GROUP}
        for k, row in refs.items()
    }


def graph(d, run, s):
    lines = (run / s / "data/graph.nt").read_text().splitlines()
    triples = [
        {k: dict(type="uri", value=v[1:-1]) for k, v in zip("spo", line.split()[:3])} for line in lines
    ]
    obj = dict(head=dict(vars=list("spo")), results=dict(bindings=triples))
    raw = json.dumps(obj).encode()
    p.validate_graph(run / s / "data/graph.nt", raw, len(lines))
    refuse(p.validate_graph, run / s / "data/graph.nt", raw, len(lines) + 1)
    (d / (s + "-graph.stdout")).write_bytes(raw)
    (d / (s + "-graph.stderr")).touch()
    p.save(d / (s + "-graph.exit"), 0)


def stub(d, run, job, refs, diag, traces):
    d.mkdir()
    api, m = job["api"], job["arm"]
    ids = api == "ids"
    keys = p.keys(refs, job["block"])
    p.save(d / "meta.json", dict(job=job, env=p.settings(m, diag), order=keys))
    p.save(
        d / "wait.json", dict(exit=0 if ids else -15, wall_ns=100000, peak_bytes=2048, user_s=0.0, sys_s=0.0)
    )
    with (
        (d / "samples.jsonl").open("x") as history,
        (d / "stdout").open("x") as std,
        (d / "stderr").open("x") as err,
    ):
        for i, k in enumerate(keys * 2):
            ref = refs[k]
            fast = (m, ref["category"]) in (("U", "mixed"), ("V", "blocked"))
            ns = 50 if fast else 100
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
                for marker in traces[job["scale"]][k][m]:
                    print(marker, file=err)


def order_test(refs, study):
    # The archived checker has an independent schedule and a literal request order.
    assert p.FINGERPRINT == archive.SOURCE and p.MANIFESTS == archive.MANIFEST
    contract = {k: v for k, v in p.INTENT[study].items() if k not in ("study", "source")}
    assert p.digest((p.canonical(contract) + "\n").encode()) == archive.PROTOCOL[study]
    observed = itertools.chain(p.jobs(True, study), p.jobs(False, study))
    for job, expected in zip(observed, archive.schedule(study), strict=True):
        assert {k: v for k, v in job.items() if k != "tag"} == expected
        diag = job["block"] == -1
        assert p.settings(job["arm"], diag) == dict(
            PATH="/bin:/usr/bin", **archive.settings(job["arm"], diag)
        )
    for block in range(-1, 8):
        assert p.keys(refs, block) == archive.roster(refs, block)
    jobs = list(p.jobs(False, study))
    assert len(set(j["tag"] for j in jobs)) == len(jobs) == 128
    for s, a in itertools.product(p.SCALES, p.APIS):
        previous = []
        positions, edges = Counter(), Counter()
        for b in range(8):
            part = [j for j in jobs if j["scale"] == s and j["block"] == b]
            lead = part[0]["api"]
            seq = [j["arm"] for j in part if j["api"] == a]
            if b % 2:
                assert seq == previous[::-1]
            previous = seq
            positions.update((lead, i, v) for i, v in enumerate(seq))
            edges.update((lead, u, v) for u, v in zip(seq, seq[1:]))
        assert len(positions) == 32 and set(positions.values()) == {1}
        assert len(edges) == 24 and set(edges.values()) == {1}
    for k, r in refs.items():
        source, markers = archive.visible_reference(refs, k)
        assert source == r["support_key"]
        assert json.loads(markers) == json.loads(r["markers_V"])
        if r["profile"] != "cargo":
            assert Counter(p.keys(refs, b).index(k) // 6 for b in range(8)) == {i: 2 for i in range(4)}
    for m in p.ARMS[study]:
        assert p.settings(m, False).get("TL_GROUP_PROJECT") == p.INTENT[study]["arms"][m]
        assert not any("TRACE" in k for k in p.settings(m, False))
        assert "TL_EXPORT_PIPE" not in p.settings(m, False)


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
    driver.native(root, ["one"], refs, rows)
    assert [r["ns"] for r in rows] == [2, 4] and all(r["ok"] for r in rows)
    (folder / "0-1.json").write_bytes(b"failure")
    rows = []
    driver.native(root, ["one"], refs, rows)
    assert rows[1]["ok"] is False and (root / "rejected-1.json").read_bytes() == b"failure"
    stream.write_text("0 0 1 2 3 4\n")
    refuse(driver.native, root, ["one"], refs, [])


def http_test(tmp):
    root = tmp / "fake-http"
    root.mkdir()
    (root / "stderr").write_text("statistics ready after 1s")
    body = b"sample"
    ref = dict(one=dict(body_sha256=p.digest(body), body_bytes=len(body)))
    with (
        patch.object(driver.socket, "create_connection"),
        patch.object(driver.http.client, "HTTPConnection") as ctor,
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
        driver.web(root, 0, ["one"], ref, {"one": b"unused"}, recorded)
        assert all(r["ok"] for r in recorded) and len(recorded) == 2
        assert ctor.call_count == conn.close.call_count == 2
        response.read.side_effect = [body, b"", body, b""]
        response.status = 500
        rejected = []
        driver.web(root, 0, ["one"], ref, {"one": b"unused"}, rejected)
        assert len(rejected) == 2 and all(not r["ok"] for r in rejected)
        assert (root / "rejected-1.json").read_bytes() == body
        response.read.side_effect = [body[:-1], b""]
        refuse(driver.web, root, 0, ["one"], ref, {"one": b"unused"}, [])
        assert (root / "partial-0.body").read_bytes() == body[:-1]


def boundary_test(tmp):
    timeout = driver.subprocess.TimeoutExpired("synthetic", 90)
    with (
        patch.object(driver.subprocess, "run", side_effect=timeout),
        patch.object(driver, "remaining", return_value=90),
    ):
        try:
            driver.run_gate(tmp, "admission", [])
        except driver.subprocess.TimeoutExpired:
            assert p.load(tmp / "admission.exit") == 124
        else:
            raise AssertionError("accepted an expired gate")
    with patch.dict(os.environ, {"CT302_UNTIL": "1"}):
        refuse(driver.remaining)
    with patch.dict(
        os.environ, {"TL_EXPORT_PIPE": "1", "TL_GROUP_PROJECT": "counts", "TL_ORDERED_PROJECT_TRACE": "1"}
    ):
        env = p.settings("W", False)
        assert set(env) == {
            "PATH",
            "LANG",
            "RAYON_NUM_THREADS",
            "BENCH_CACHE_MIB",
            "TL_BRIDGE",
            "TL_ORDERED_PROJECT",
        }
    for platform, unit in (("darwin", 1), ("linux", 1024)):
        folder = tmp / platform
        folder.mkdir()
        proc = SimpleNamespace(pid=99)
        usage = SimpleNamespace(ru_maxrss=100, ru_utime=0, ru_stime=0)
        with (
            patch.object(driver.os, "wait4", return_value=(99, 0, usage)),
            patch.object(driver.sys, "platform", platform),
            patch.object(driver.time, "monotonic_ns", return_value=101),
        ):
            driver.reap(proc, folder, 10)
            saved = p.load(folder / "wait.json")
            assert saved["peak_bytes"] == 100 * unit and saved["wall_ns"] == 91


def run_tests(tmp, campaign):
    study = p.CAMPAIGNS[campaign]
    run = tmp / "run"
    traces = {}
    for s in p.SCALES:
        (run / s).mkdir(parents=True)
        generate.write(generate.payload(s), run / s / "data")
        for name in ("store", "jena"):
            d = run / s / name
            d.mkdir()
            names = (
                ["MANIFEST", "dictionary.unified", "osp", "pos", "pso", "spo"]
                if name == "store"
                else ["synthetic"]
            )
            for part in names:
                (d / part).write_text("No engine or Jena process ran")
        refs = p.cases(run / s)
        query = run / s / "data/queries" / (next(iter(refs)) + ".rq")
        original = query.read_bytes()
        query.write_bytes(original + b"\n")
        refuse(p.cases, run / s)
        query.write_bytes(original)
        order_test(refs, study)
        traces[s] = synthetic_markers(refs)
    native_test(tmp)
    http_test(tmp)
    boundary_test(tmp)
    src = tmp / "mock"
    for name in ("Cargo.lock", "Cargo.toml", "bench/vldb/passes.rs"):
        (src / name).parent.mkdir(exist_ok=True, parents=True)
        (src / name).write_text("synthetic build")
    source = p.source(src)
    refuse(p.fingerprint, source, study)
    source_id = p.digest(p.canonical(source).encode())
    for relative in p.EXE.values():
        file = tmp / relative
        file.parent.mkdir(exist_ok=True)
        file.write_text("never executed " + relative)
        file.chmod(0o500)

    def mark(d, name, *args):
        p.save(d / (name + ".exit"), 0)
        scale = name.split("-")[0]
        refs = p.cases(run / scale)
        p.save(
            d / (name + ".stdout"),
            dict(
                ok=True,
                matched=len(refs),
                cases=len(refs),
                protocol="jena-5.4",
                errors=[],
                failures={},
                scale=scale,
                graph_sha256=p.sha(run / scale / "data/graph.nt"),
                requests_sha256=p.sha(run / scale / "data/requests.tsv"),
                verified={k: r["body_sha256"] for k, r in refs.items()},
            ),
        )

    def call(op, *args):
        argv = ["driver.py", campaign, op, *map(str, args)]
        with patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()) as output:
            driver.main()
        return output.getvalue().strip()

    tick = itertools.count(1_000_000, 1_000_000)
    with (
        patch.dict(p.FINGERPRINT, {study: source_id}),
        patch.object(p, "host", return_value={"synthetic": True}),
        patch.object(driver.signal, "signal"),
        patch.object(driver.fcntl, "flock"),
        patch.object(driver.shutil, "disk_usage", return_value=SimpleNamespace(free=p.MIN_FREE)),
        patch.object(receipts, "lock_matches", return_value=True),
        patch.multiple(
            driver, run_gate=mark, snapshot_graph=graph, execute=lambda *args: stub(*args, traces)
        ),
        patch.object(driver.time, "monotonic_ns", side_effect=lambda: next(tick)),
        patch.dict(
            os.environ, {"CT302_UNTIL": "9999999999", "CT302_BUILD": "dry only", "CT302_SOURCE": source_id}
        ),
    ):
        assert call("fingerprint", src) == source_id
        os.environ["CT302_PLAN"] = call("register", run, src, tmp, tmp / "triplelight")
        for other in p.CAMPAIGNS:
            if other != campaign:
                refuse(receipts.plan, run, os.environ["CT302_PLAN"], other)
        os.environ["CT302_GATE"] = call("diagnostic", run)
        assert call("check", run) == "Admitted diagnostic calls 864"
        os.environ["CT302_TIMED"] = call("timed", run)
        with patch.dict(os.environ, {"CT302_TIMED": "0" * 64}):
            refuse(receipts.phase, run, receipts.plan(run, os.environ["CT302_PLAN"], campaign), False)
        out = tmp / "results"
        assert call("grade", run, out) == p.verify(out)
        report = p.load(out / "summary.json")
        assert report["responses"] == 6912 and report["diagnostic_responses"] == 864
        assert report["rows"] == 32855040 and report["body_bytes"] == 4605598464
        assert all(r["gm"] == 0.5 and r["faster"] == 8 for r in report["primary"])
        pair = "UM" if study == "count" else "VU"
        assert {r["pair"] for r in report["primary"]} == {pair}
        refuse(receipts.plan, run, "0" * 64, campaign)
        interrupted = tmp / "interrupted"
        first = next(p.jobs(True, study))
        prefix = interrupted / "diagnostic" / first["tag"]
        prefix.mkdir(parents=True)
        (prefix / "samples.jsonl").write_bytes(b'{"ok":true}\n{"ok":false}\n{"ok":')
        missing = [json.loads(line) for line in call("failures", interrupted).splitlines()]
        assert len(missing) == 144 and all(row["missing"] == 54 for row in missing[1:])
        assert missing[0]["missing"] == 51
        assert missing[0]["reported_ok"] == missing[0]["reported_bad"] == missing[0]["unreadable"] == 1
        for diag in (True, False):
            job = next(j for j in p.jobs(diag, study) if j["api"] == "http" and j["arm"] == "U")
            root = run / ("diagnostic" if diag else "timed")
            w = root / job["tag"]
            args = w, job, p.cases(run / job["scale"]), diag
            wait = w / "wait.json"
            previous = wait.read_bytes()
            invalid = p.load(wait) | {"wall_ns": 90 * 10**9 + 1}
            wait.write_text(p.canonical(invalid) + "\n")
            refuse(receipts.worker, *args)
            wait.write_bytes(previous)
            text = (w / "stderr").read_text()
            (w / "stderr").write_text(text + "GROUP253 mask\n")
            refuse(receipts.worker, *args)
            refuse(p.verify, root)
            (w / "stderr").write_text(text)
            log = w / "samples.jsonl"
            data = receipts.rows(log)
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
                refuse(receipts.worker, *args)
    return report


if __name__ == "__main__":
    check_files()
    print("Offline only. Synthetic clocks and markers. No engine or Jena.")
    for campaign in p.CAMPAIGNS:
        with (
            tempfile.TemporaryDirectory() as root,
            patch("subprocess.Popen", side_effect=AssertionError("synthetic checks only")),
            patch("socket.socket", side_effect=AssertionError("offline only")),
        ):
            try:
                report = run_tests(Path(root), campaign)
            except Exception:
                for path in Path(root).rglob("errors.json"):
                    print(path.name, path.read_text()[:850])
                raise
        print(
            campaign,
            report["diagnostic_responses"],
            "diagnostic and",
            report["responses"],
            "timed slots accepted. Altered commitments and marker sequences rejected.",
        )
