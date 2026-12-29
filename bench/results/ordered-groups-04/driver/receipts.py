"""Offline receipt checks and matched descriptive contrasts. No reruns or trimming."""

import json
import os
import sys
import traceback
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protocol as p

sys.path.insert(0, str(p.KIT.parent))
import audit
import scores


def rows(path):
    result = []
    for line in path.read_text().splitlines():
        r = json.loads(line)
        assert line == p.canonical(r)
        result.append(r)
    return result


def lock_matches(source, run):
    return all(
        source["Cargo.lock"] == json.loads((run / s / "data/manifest.json").read_text())["cargo_lock_sha256"]
        for s in p.SCALES
    )


def plan(run, pin, campaign, check_index=True):
    study = p.CAMPAIGNS[campaign]
    d = run / "plan"
    if check_index:
        p.verify(d, pin)
    b = p.load(d / "binding.json")
    assert b["campaign"] == campaign, "campaign differs from registration"
    source = p.load(d / "sources.json")
    assert p.fingerprint(source, study) == b["source"] == b["source_before"]
    assert b["command"].strip() and (d / "build.log").stat().st_size
    assert lock_matches(source, run)
    with zipfile.ZipFile(d / "source.zip") as z:
        assert z.namelist() == sorted(source)
        for n, h in source.items():
            assert p.digest(z.read(n)) == h
    assert (d / "intent.json").read_bytes() == (p.KIT / f"{study}.json").read_bytes()
    p.equal(b["inputs"], p.snapshot(run))
    p.equal(b["binary"], p.inventory(d / "bin"))
    assert set(b["roster"]) == set(p.SCALES)
    assert set(b["binary"]) == set(p.EXE)
    for phase in ("diagnostic", "timed"):
        p.equal(b[phase], list(p.jobs(phase == "diagnostic", study)))
    for s in p.SCALES:
        assert p.load(d / (s + "-arq.exit")) == 0
        refs = p.cases(run / s)
        report = json.loads((d / (s + "-arq.stdout")).read_text())
        assert report["ok"] is True and report["matched"] == len(refs) == report["cases"]
        assert report["scale"] == s and report["protocol"] == "jena-5.4"
        assert not report["failures"] and not report["errors"]
        assert report["graph_sha256"] == p.sha(run / s / "data/graph.nt")
        assert report["requests_sha256"] == p.sha(run / s / "data/requests.tsv")
        p.equal(report["verified"], {k: v["body_sha256"] for k, v in refs.items()})
        p.equal(b["roster"][s], [p.keys(refs, i) for i in range(-1, 8)])
    return b


def worker(d, job, refs, diag):
    a = job["arm"]
    order = p.keys(refs, job["block"])
    ids = job["api"] == "ids"
    assert {f.name for f in d.iterdir()} == {"meta.json", "wait.json", "samples.jsonl", "stdout", "stderr"}
    p.equal(p.load(d / "meta.json"), dict(job=job, order=order, env=p.settings(a, diag)))
    wait = p.load(d / "wait.json")
    assert set(wait) == {"exit", "user_s", "sys_s", "peak_bytes", "wall_ns"}
    assert type(wait["exit"]) is int and wait["exit"] == (0 if ids else -15)
    assert all(type(wait[k]) in (int, float) and wait[k] >= 0 for k in ("user_s", "sys_s"))
    assert all(type(wait[k]) is int and wait[k] > 0 for k in ("peak_bytes", "wall_ns"))
    assert wait["wall_ns"] <= 90 * 10**9
    times = rows(d / "samples.jsonl")
    native = (d / "stdout").read_text().splitlines()
    assert len(native) == (len(order) * 2 if ids else 0)
    trace = p.read_trace(d / "stderr", order, refs, a, diag)
    observations = []
    for i, (r, k) in enumerate(zip(times, order * 2, strict=True)):
        s, j = divmod(i, len(order))
        ref = refs[k]
        n = int(ref["rows"])
        assert type(r["ns"]) is int and r["ns"] > 0
        assert type(r["drop_ns"]) is int and r["drop_ns"] >= 0
        if ids:
            assert native[i] == f"{j} {s} {n} {r['ns']} {r['drop_ns']}"
        else:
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
        tags = trace[i] if diag else []
        observations.append(
            dict(
                **job,
                sweep=s,
                ordinal=i,
                key=k,
                profile=ref["profile"],
                category=ref["category"],
                mask=ref["mask"],
                ordering=ref["ordering"],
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
        serial_qps=round(len(times) * 1e9 / query_ns, 2),
        worker_qps=round(len(times) * 1e9 / wait["wall_ns"], 2),
    )


def phase(run, b, diag, check_index=True):
    name = "diagnostic" if diag else "timed"
    d = run / name
    if check_index:
        p.verify(d, os.environ["CT302_GATE" if diag else "CT302_TIMED"])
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
    refs = {s: p.cases(run / s) for s in p.SCALES}
    if diag:
        for s in p.SCALES:
            assert p.load(d / (s + "-graph.exit")) == 0
            count = json.loads((run / s / "data/manifest.json").read_text())["triples"]
            p.validate_graph(run / s / "data/graph.nt", (d / (s + "-graph.stdout")).read_bytes(), count)
    history, workers = [], []
    end = 0
    members = {"phase.json", "dispatch.jsonl"} | {x["tag"] for x in b[name]}
    if check_index:
        members.update(("index.json", "errors.json"))
    if diag:
        members.update(f"{s}-graph.{suffix}" for s in p.SCALES for suffix in ("stdout", "stderr", "exit"))
    assert {q.name for q in d.iterdir()} == members
    for job, log in zip(b[name], rows(d / "dispatch.jsonl"), strict=True):
        assert set(log) == {"job", "free", "utc", "mono"}
        p.equal(log["job"], job)
        assert all(type(log[k]) is int for k in ("free", "utc", "mono"))
        assert log["free"] >= p.MIN_FREE and end < log["mono"] and 0 < log["utc"] < until * 10**9
        observations, process = worker(d / job["tag"], job, refs[job["scale"]], diag)
        assert process["wall_ns"] < until * 10**9 - log["utc"]
        end = log["mono"] + process["wall_ns"]
        history.extend(observations)
        workers.append(process)
    if diag:
        if any(job["arm"] == "V" for job in b[name]):
            audit.check_visible_support(history, refs)
        work = {}
        for r in history:
            tags = json.loads(r["markers"])
            bridge = tags[0]
            assert bridge.startswith("BRIDGE190 Bits Few ")
            assert work.setdefault((r["scale"], r["key"]), bridge) == bridge
            if r["arm"] == "V":
                assert len(tags) == 2 and tags[1].startswith("GROUP253 visible ")
            if r["arm"] == "U" and r["ordering"] == "blocked":
                assert "BRIDGE190 fallback" in tags
            if r["category"] == "mixed":
                if r["arm"] == "M":
                    assert "BRIDGE190 fallback" in tags
                if r["arm"] == "U":
                    assert tags[-1].startswith("GROUP253 counts ")
                    assert int(tags[-1].split(" mixed=")[1]) > 0
    return history, workers


def grade(run, out, campaign):
    out.mkdir()
    errors = []
    try:
        b = plan(run, os.environ["CT302_PLAN"], campaign)
        diag, _ = phase(run, b, True)
        history, workers = phase(run, b, False)
        tables, report = scores.reduce(history, workers, p.CAMPAIGNS[campaign])
        for name, data in dict(**tables, diagnostic=diag, timed=history, workers=workers).items():
            if data:
                with (out / (name + ".tsv")).open("xb") as stream:
                    stream.write(scores.tsv(data))
        report["diagnostic_responses"] = len(diag)
        report["pins"] = {k: p.sha(run / k / "index.json") for k in ("plan", "diagnostic", "timed")}
        p.save(out / "summary.json", report)
    except BaseException:
        errors.append(traceback.format_exc())
    print(p.seal(out, errors))


def failures(run, campaign):
    binding = run / "plan/binding.json"
    if binding.is_file():
        try:
            registered = p.load(binding)["campaign"]
        except (AssertionError, KeyError, TypeError, ValueError):
            print("Partial registration. Using the requested schedule.", file=sys.stderr)
        else:
            assert registered == campaign
    for name in ("diagnostic", "timed"):
        d = run / name
        for job in p.jobs(name == "diagnostic", p.CAMPAIGNS[campaign]):
            out = d / job["tag"]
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
            print(
                p.canonical(
                    dict(
                        phase=name,
                        **job,
                        worker_directory=out.is_dir(),
                        planned=54,
                        missing=max(0, 54 - ok - bad - partial),
                        reported_ok=ok,
                        reported_bad=bad,
                        unreadable=partial,
                        wait=wt.read_text(errors="replace") if wt.is_file() else None,
                    )
                )
            )
