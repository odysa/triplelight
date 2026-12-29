"""Offline schedule, parser and collector tests. No subprocess, live clock or connection."""

import argparse
from collections import Counter
from dataclasses import replace
import io
import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checks
import design
import pages
import patch as source_patch
import summarize
import worker
import verify
from pages import require


def reject(fn, *args):
    try:
        fn(*args)
    except (ValueError, AssertionError):
        return
    raise ValueError(f"mutation accepted by {fn.__name__}")


def balance(panels):
    rows = list(design.schedule(False))
    require(len(rows) == 100, "schedule count")
    coverage = Counter()
    edges = Counter()
    for i in range(0, 100, 5):
        group = rows[i : i + 5]
        lead = rows[i // 10 * 10].api
        coverage.update((r.api, lead, r.position, r.mode) for r in group)
        edges.update((a.api, a.mode, b.mode) for a, b in zip(group, group[1:]))
    require(len(coverage) == 100 and set(coverage.values()) == {1}, "position balance")
    require(len(edges) == 40 and set(edges.values()) == {2}, "adjacency balance")
    for panel, requests in panels.items():
        count = Counter()
        for b in range(0, 10, 2):
            seq = design.roster(panel, b)
            require(seq == design.roster(panel, b + 1), "mirrored requests")
            count.update((v, i % 160 // 32) for i, v in enumerate(seq))
        require(
            len(count) == 5 * len(requests) and set(count.values()) == {1},
            "band balance",
        )


def artificial(request):
    rows = [
        (
            "urn:tl:action:00",
            f"urn:tl:event:{i:05d}",
            "urn:tl:node:0000",
            "urn:tl:node:0001",
        )
        for i in range(32)
    ]
    typed = "".join("\t".join(r) + "\n" for r in rows).encode()
    bindings = [
        {k: {"type": "uri", "value": v} for k, v in zip(pages.HEAD, r, strict=True)}
        for r in rows
    ]
    doc = {"head": {"vars": pages.HEAD}, "results": {"bindings": bindings}}
    raw = json.dumps(doc, separators=(",", ":")).encode()
    return replace(
        request, body_sha256=pages.digest(raw), typed_sha256=pages.digest(typed)
    ), raw


def parser(folder, q, raw):
    pages.check_body(raw, q)
    reject(pages.check_body, raw + b" ", q)
    reject(pages.check_body, raw, replace(q, typed_sha256="0" * 64))
    frame = b"BODY 6373\n" + raw + b"0 1 32 9 4 81\n"
    require(
        worker.native_frame(io.BytesIO(frame), folder, 1, 0) == (raw, 32, 9, 4, 81),
        "native frame",
    )
    reject(worker.native_frame, io.BytesIO(frame[:-2]), folder, 1, 0)
    reject(worker.result, "http", q, 0, 1, 0, 0, raw)
    reject(worker.result, "ids", q, 0, 1, 1, 0, raw)
    require(
        source_patch.apply_hunks(b"a\n", b"@@ -1 +1 @@\n-a\n+b\n") == b"b\n", "hunk"
    )
    reject(source_patch.apply_hunks, b"a\n", b"@@ -1 +1 @@\n-c\n+b\n")


def simulate(folder, where, slot, q, raw):
    # Mock the OS boundary. Both production handlers still parse two complete replies.
    ids = slot.api == "ids"
    data = b"".join(
        b"BODY 6373\n" + raw + f"0 {s} 32 15 2 {s * 100}\n".encode() for s in range(2)
    )
    ready = "open and statistics in 1ms" if ids else "statistics ready after 1ms"
    markers = design.expected(q, slot.mode) * 2 if slot.block == -1 else []
    proc = Mock(pid=123, stdout=io.BytesIO(data), returncode=None)
    proc.poll.side_effect = lambda: proc.returncode

    def spawn(cmd, **opts):
        require(opts["env"] == design.settings(slot), "collector environment")
        require(
            cmd[0].name == ("embedded_bench" if ids else "triplelight"),
            "wrong executable",
        )
        log = opts["stderr" if ids else "stdout"]
        log.write(("\n".join([ready, *markers]) + "\n").encode())
        log.flush()
        return proc

    def response():
        r = Mock(status=200)
        r.read.side_effect = [raw, b""]
        r.isclosed.return_value = True
        mime = "application/sparql-results+json"
        r.headers.get_all.return_value = [mime]
        r.getheader.side_effect = {
            "Content-Type": mime,
            "Content-Length": str(len(raw)),
        }.get
        return r

    web = Mock()
    web.client.HTTPConnection.return_value.getresponse.side_effect = response
    socket = MagicMock()
    socket.socket.return_value.__enter__.return_value.getsockname.return_value = (
        "127.0.0.1",
        1000,
    )
    clock = Mock()
    clock.perf_counter_ns.side_effect = (
        [0, 10000] if ids else [0, 50, 100, 115, 200, 215, 10000]
    )
    clock.monotonic.side_effect = [0, 1]
    usage = Mock(
        ru_utime=0.1,
        ru_stime=0.2,
        ru_maxrss=1200,
        ru_majflt=0,
        ru_minflt=0,
        ru_inblock=0,
        ru_oublock=0,
        ru_nvcsw=1,
        ru_nivcsw=1,
    )
    os = Mock()
    os.wait4.return_value = (proc.pid, 0 if ids else -15, usage)
    os.waitstatus_to_exitcode.side_effect = int
    with (
        patch.object(worker, "subprocess", Mock(Popen=spawn)),
        patch.object(worker, "os", os),
        patch.object(worker, "socket", socket),
        patch.object(worker, "http", web),
        patch.object(worker, "time", clock),
        patch.object(worker, "signal", Mock(SIGTERM=15)),
    ):
        worker.acquire(where, slot, [q], folder, folder, (folder / "store", {}))
    require(proc.terminate.call_count == int(not ids), "termination")
    if not ids:
        requests = web.client.HTTPConnection.return_value.request.call_args_list
        wanted = worker.urllib.parse.urlencode({"query": q.query.decode()}).encode()
        require(
            len(requests) == 2
            and all(
                r.args == ("POST", "/sparql") and r.kwargs["body"] == wanted
                for r in requests
            ),
            "HTTP POST",
        )


def reference(folder, requests):
    arq = folder / "arq"
    arq.mkdir()
    status = pages.status(requests)
    (arq / "status.tsv").write_bytes(status)
    (arq / "complete").write_text(
        f"ARQ 5.4.0\t{len(requests)}\t{pages.digest(status)}\n"
    )
    verify.reference(arq, requests)
    (arq / "complete").write_text("partial\n")
    reject(verify.reference, arq, requests)
    (arq / "status.tsv").write_bytes(status.replace(b"ok", b"cancelled", 1))
    reject(verify.reference, arq, requests)


def collection(folder, q, raw):
    (folder / "store").mkdir()
    worker.dump(folder / "plan.json", {})
    where = folder / "diagnostic"
    where.mkdir()
    worker.dump(
        where / "phase.json",
        dict(plan=pages.file_hash(folder / "plan.json"), gate=None),
    )
    worker.dump(where / "errors.json", [])
    log = []
    for i, slot in enumerate(design.schedule(True)):
        (where / f"wrapper-{i:03d}.err").touch()
        simulate(folder, where / f"{i:03d}", slot, q, raw)
        log.append(
            worker.record(
                dict(begin=i * 10000, end=(i + 1) * 10000, slot=slot._asdict(), exit=0)
            )
        )
    (where / "dispatch.jsonl").write_bytes(b"".join(log))
    worker.dump(where / "index.json", checks.inventory(where))
    with patch.object(design, "roster", return_value=[0]):
        rows, workers, missing = checks.phase(folder, [q], True)
        require(
            len(rows) == 20 and len(workers) == 10 and missing == 0, "diagnostic replay"
        )
        (where / "errors.json").write_bytes(b"[1]\n")
        reject(checks.phase, folder, [q], True)
        (where / "index.json").write_bytes(worker.record(checks.inventory(where)))
        reject(checks.phase, folder, [q], True)
    for i, slot in enumerate(list(design.schedule(False))[:10]):
        path = folder / f"timed-{i}"
        simulate(folder, path, slot, q, raw)
        rows, _, missing = checks.session(path, slot, [q], set())
        require(len(rows) == 2 and not missing, "fake receipt count")
        (path / "bodies.bin").write_bytes(raw + raw[:-1])
        reject(checks.session, path, slot, [q], set())


def traces(requests):
    ordinary = design.Slot(-1, "ids", "D", 0)
    q = requests[0]
    other = requests[25 * 4]
    lines = design.expected(q, "D")
    transposed = design.expected(other, "D")
    require(
        len(lines) == 4 and len(transposed) == 3 and other.mapped == 0,
        "deferred orientation",
    )
    ready = ["open and statistics in 1ms"]
    require(
        design.audit(ordinary, [q], "\n".join(ready + lines + lines[:1])) == [1],
        "refusal",
    )
    reject(design.audit, ordinary, [q], "\n".join(ready + lines + lines[:-1]))
    reject(design.audit, ordinary._replace(block=0), [q], "\n".join(ready + lines * 2))
    reject(design.audit, ordinary, [q], "\n".join(ready + transposed * 2))
    require(
        design.settings(ordinary._replace(mode="C"))
        == design.settings(ordinary._replace(mode="S")),
        "sham",
    )


def reduction():
    calls, resources = [], []
    for slot in design.schedule(False):
        resources.append(dict(**slot._asdict(), peak_bytes=1200))
        for sweep in (0, 1):
            for i in design.roster("deep", slot.block):
                ns = {"W": 8, "D": 4, "S": 10, "A": 20, "C": 10}[slot.mode]
                calls.append(
                    dict(**slot._asdict(), ordinal=i, sweep=sweep, ns=ns, drop_ns=1)
                )
    tables = summarize.reduce(calls, resources)
    require(
        len(tables["comparisons"]) == 40 and len(tables["actions"]) == 1600,
        "contrast dimensions",
    )
    for row in tables["comparisons"]:
        if row["pair"] == "SC":
            require(row["tied"] == 1600, "sham ties")
        if row["pair"] == "DW":
            require(abs(row["equal_action_gm"] - 0.5) < 1e-12, "action-weighted ratio")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, default=pages.RESULTS)
    args = p.parse_args()
    panels = pages.build(args.results)
    balance(panels)
    traces(panels["random"])
    q, body = artificial(panels["random"][0])
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / (q.label + ".rq")).write_bytes(q.query)
        parser(folder, q, body)
        reference(folder, panels["random"])
        collection(folder, q, body)
    reduction()
    print(
        "Verified permutation balance, framed reads, trace refusals, 20 simulated sessions and 40 contrasts."
    )


if __name__ == "__main__":
    main()
