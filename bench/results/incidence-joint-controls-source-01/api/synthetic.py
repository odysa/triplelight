"""Deterministic, in-memory protocol fixtures. No sockets, subprocesses or real store."""
import base64
from contextlib import contextmanager
import io
from pathlib import Path
from types import SimpleNamespace

import audit
import driver
import wire
from spec import (MODES, STORE, TRIPLES, listener, need, pack, read, registration,
                  request, sha)


class Files(dict):
    def __truediv__(self, name):
        return File(self, name)

    def iterdir(self):
        return (self/name for name in self)

    def resolve(self, strict):
        return self


class File:
    def __init__(self, folder, name):
        self.parent, self.name = folder, name

    def is_file(self):
        return self.name in self.parent

    def is_symlink(self):
        return False

    def stat(self):
        return SimpleNamespace(st_size=len(self.read_bytes()))

    def read_bytes(self):
        return self.parent[self.name]

    @contextmanager
    def open(self, mode):
        need(mode == "xb" and not self.is_file(), "exclusive fixture")
        with io.BytesIO() as f:
            yield f
            self.parent[self.name] = f.getvalue()


def body(value, kind="integer"):
    term = dict(type="literal", value=str(value), datatype=wire.XSD+kind)
    return pack(dict(head={"vars":["answer"]}, results={"bindings":[{"answer":term}]}))


def response(data, chunked):
    top = b"HTTP/1.1 200 OK\r\nContent-Type: application/sparql-results+json; charset=utf-8\r\n"
    if chunked:
        return top+b"Transfer-Encoding: chunked\r\n\r\n"+f"{len(data):x}\r\n".encode()+data+b"\r\n0\r\n\r\n"
    return top+f"Content-Length: {len(data)}\r\n\r\n".encode()+data


def expect_error(fn):
    try:
        fn()
    except (ValueError, KeyError):
        return
    raise ValueError("false acceptance")


def wire_cases():
    for bad in (b"ok 0 1 8\nno", b"unknown 1 0 0\n", b"ok 0 1 1\nab", b"ok 0 1 0\n"):
        expect_error(lambda: wire.replay(bad, "ids", False))
    for bad in (b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nx",
                response(body(1), True)[:-1],
                response(body(1), True).replace(b"Transfer-", b"Content-Length: 1\r\nTransfer-")):
        expect_error(lambda: wire.replay(bad, "http", False))
    for error in ("unsupported", "syntax", "timeout", "memory_limit", "unexpected_result"):
        record, _ = wire.replay((error+" 1 0 0\n").encode(), "ids", False)
        need(record["status"] == error, "bridge error")
    a, payload = wire.replay(b"HTTP/1.1 503 Error\r\nContent-Length: 3\r\n\r\nbad", "http", False)
    need(a["status"] == "http_503" and payload == b"bad", "HTTP error")
    header = dict(status="ok", rows=1, ids_ns=1)
    for expected, buf, why in (
        (0, body("0.0", "decimal"), "decimal_same_digits"),
        (1, body("1e0", "double"), "floating_type"),
        (1, body("1.0"), "integer_lexical"),
        (0, b'{"head":{"vars":["answer"]},"results":{"bindings":[]}}', "zero_rows"),
        (0, b'{"head":{"vars":["answer"]},"results":{"bindings":[{}]}}', "unbound")):
        result = wire.grade(header, buf, expected)
        need(result["grade"] == "invalid_result" and result["reason"] == why, "typed refusal")
    need(wire.grade(header, body("+000"), 0)["grade"] == "match"
         and wire.grade(header, body("0"), 1)["grade"] == "mismatch"
         and wire.grade(dict(header, rows=0), body("0"), 0)["grade"] == "invalid_result",
         "exact scalar semantics")


def session(mode, plan, rows):
    entries, err = [], b""
    for slot, row in enumerate([None, *rows]):
        t = 1000 + 4*slot if mode == "ids" else 3000 + 4*slot
        expected = row["expected"] if row else TRIPLES
        base = body(expected)
        req = request(mode, plan["port"], row["text"] if row else None)
        before = len(err)
        if mode == "http":
            if not row:
                err += listener(plan["port"])
            raw = response(base, slot%2)
        else:
            raw = f"ok 1 1 {len(base)}\n".encode()+base if row else b"ready 191\n"
        b = len(err)
        err += b"plan_trace strategy=count-single patterns=1 in=1 out=1 us=3\n"
        observed = wire.grade(*wire.replay(raw, mode, not slot), expected)
        entries.append(dict(slot=slot, key=row["key"] if row else "ready", request=sha(req),
                            attempted=bool(req), sent=bool(req), start=t, end=t+3, before=before,
                            fence=b, after=len(err), error=None, observed=observed,
                            reply=base64.b64encode(raw).decode()))
    return entries, err


def bridge_case(row):
    import acquire
    buf = body(row["expected"])
    wire_data = b"ready 191\n"+f"ok 11 1 {len(buf)}\n".encode()+buf
    fake = SimpleNamespace(poll=lambda:None, stdout=io.BytesIO(wire_data), stdin=io.BytesIO())
    log = SimpleNamespace(stat=lambda:SimpleNamespace(st_size=0))
    for current in (None, row):
        event = acquire.call("ids", current, fake, acquire.now(), log, 49000)
        result, payload = audit.observation(event, "ids", current)
        if current is None:
            need(result["grade"] == "ready" and payload == b"", "synthetic readiness")
        else:
            need(result["grade"] == "match" and payload == buf
                 and fake.stdin.getvalue() == current["text"]+b"\n", "synthetic ID exchange")


def check(rows, source, kit):
    wire_cases()
    bridge_case(rows[0])
    folder = Files()
    programs = {m: dict(path="/imaginary/"+m, bytes=5, sha256=sha(m.encode())) for m in MODES}
    plan = registration(kit, rows, programs, None, Path("/imaginary"), 49000, sha(read(source/"tiny.nt")))
    folder["plan.json"] = pack(plan)
    snapshot = {name:dict(sha256=sha(name.encode()), bytes=1, inode=i+1, device=1, mtime=1, ctime=1)
                for i, name in enumerate(sorted(STORE))}
    steps = {}
    groups = {}
    for name, lo, hi in (("build",1,5), ("inspect",6,10), ("ids",11,2000), ("http",2100,4000)):
        server = name == "http"
        steps[name] = dict(start=lo, end=hi, exit=-15 if server else 0, error=None,
                           snapshot=snapshot, shutdown="term" if server else "natural")
        folder[name+".out"] = folder[name+".err"] = b""
        if name in MODES:
            entries, err = session(name, plan, rows)
            groups[name] = entries
            folder[name+".jsonl"] = b"".join(map(pack, entries))
            folder[name+".err"] = err
    folder["inspect.out"] = b"snapshot verified\n"+b"".join(f"{x} 1 bytes\n".encode() for x in sorted(STORE))
    folder["receipts.json"] = pack(dict(steps=steps,binary_stable=True,fixture_stable=True))
    args = SimpleNamespace(kit=kit, ids_sha=programs["ids"]["sha256"],
                           http_sha=programs["http"]["sha256"], build_pin=None)
    mark = driver.seal(folder, rows, source, kit)
    summary, returned = driver.replay(folder, rows, source, args, mark)
    need(summary["accepted"] and summary["agreement"] == {"both_match": 159}
         and all(len(returned[m]) == 159 for m in MODES), "synthetic release")
    changed = Files(folder)
    changed["positions.tsv"] += b"x"
    expect_error(lambda: driver.replay(changed, rows, source, args, mark))
    changed = Files(folder)
    changed["ids.jsonl"] = pack(groups["ids"][1])
    expect_error(lambda: audit.derive(changed, rows, source, kit))
    changed = Files(folder)
    changed["ids.jsonl"] = pack(dict(groups["ids"][0], request="0"*64))
    expect_error(lambda: audit.derive(changed, rows, source, kit))
    changed = Files(folder)
    changed["http.err"] = changed["http.err"].replace(b"127.0.0.1", b"127.0.0.2")
    expect_error(lambda: audit.derive(changed, rows, source, kit))
    partial = Files(folder)
    bad = dict(groups["ids"][1], reply="", error="transport_error", observed=None)
    partial["ids.jsonl"] = pack(groups["ids"][0])+pack(bad)
    steps["ids"].update(error="transport_error", shutdown="term", exit=-15)
    partial["receipts.json"] = pack(dict(steps=steps,binary_stable=True,fixture_stable=True))
    _, _, result, _ = audit.derive(partial, rows, source, kit)
    need(not result["accepted"] and result["api"]["ids"]["statuses"] ==
         {"transport_error": 1, "unissued": 158} and result["api"]["http"]["grades"]["match"] == 159,
         "failure preservation")
    print("Offline checks passed, 318 synthetic slots plus negative cases. No workers launched.")
