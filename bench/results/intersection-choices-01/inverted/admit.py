#!/usr/bin/env python3
"""Fresh-process local admission probe. Native timings are incidental and never compared."""
import argparse
import dataclasses
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oracle as O
from oracle import require

ROLES = ("base", "candidate")
CACHE = "--cache-mb=128"
INVENTORY = "SELECT ?s ?p ?o WHERE { ?s ?p ?o } ORDER BY ?p ?s ?o"
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"
FIXED = {"PATH":"/usr/bin:/bin", "RAYON_NUM_THREADS":"1", "TMPDIR":"$scratch"}


def canon(x):
    return json.dumps(x, allow_nan=False, sort_keys=True, separators=(",",":")) + "\n"


def parse(raw):
    def unique(pairs):
        require(len(dict(pairs)) == len(pairs), "duplicate JSON key")
        return dict(pairs)
    return json.loads(raw, object_pairs_hook=unique)


def answer(raw, c):
    j = parse(raw)
    require(set(j) == {"head","results"} and set(j["results"]) == {"bindings"}, "answer framing")
    variables = ["s","p","o"] if c is None else ["n" if c.output == "count" else "s"]
    require(j["head"] in [{"vars":variables},{"vars":variables,"version":"1.2"}],"head/variables")
    rows = j["results"]["bindings"]
    require(type(rows) is list, "expected bindings list")
    if c is None:
        require(len(rows) == O.ROWS, "inventory size")
        i = 0
        for p, ys in enumerate(O.LISTS):
            for s in ys:
                exp = {v:{"type":"uri","value":u} for v,u in
                       zip(variables, (f"urn:s:{s:05d}", f"urn:p:{p:02d}", "urn:o"))}
                require(rows[i] == exp, f"ordered RDF inventory row {i}")
                i += 1
    elif c.output == "count":
        require(rows == [{"n":{"type":"literal","value":str(len(c.keys)), "datatype":INTEGER}}],
                "COUNT integer lexical or value mismatch")
    else:
        expected = [{"s":{"type":"uri","value":f"urn:s:{s:05d}"}} for s in c.keys]
        require(sorted(map(canon, rows)) == sorted(map(canon,expected)), "typed subject bag")


def check_reader(lines, c, access):
    work, capacities = [], []
    for line in lines:
        if line.startswith("packed_pool "):
            m = re.fullmatch(r"packed_pool bytes=([0-9]+) directory=[0-9]+ posting_header=[0-9]+ slots=32",line)
            require(m is not None, "reader pool protocol")
            capacities.append(int(m[1]))
        elif line.startswith("packed_"):
            work.append(line)
    require(sorted(capacities) == sorted(O.pools(c)), f"pool sizes {capacities} expected {O.pools(c)}")
    require(len(work) == 3*len(access)+int(bool(access)), "reader event count")
    signature = []
    for i,(rows,direct,expected) in enumerate(access):
        workspace, frame, tail = work[3*i:3*i+3]
        m = re.fullmatch(r"packed_workspace state=admitted retained=([1-9][0-9]*) scratch=([0-9]+)", workspace)
        require(m is not None,"reader workspace admission")
        require(frame == expected, f"arm {i} decode/bytes vs POS directory: {frame} expected {expected}")
        require(tail == (f"packed_tail action=build shape=dense rows={rows} bytes={m[1]} "
                         f"direct_frames={direct}"), f"arm {i} direct support: {tail}")
        signature.extend((workspace,frame,tail))
    if access:
        require(work[-1] == f"packed_intersection inputs={len(c.arms)} rows={len(c.keys)}",
                "reader intersection count")
    return O.sha(canon(signature).encode())


def check_call(c, role, kind, layout, stdout, stderr, logfile):
    out, err = stdout.decode(), stderr.decode()
    require("TL_REPR_LOG" not in err and "private-control" not in out+err, "log error or raw selector")
    require("physical " not in err and not any(l.startswith("packed_") for l in out.splitlines()), "diagnostics on wrong channel")
    if kind != "explain":
        answer(out, c)
    if kind == "plain":
        require(logfile is None and "plan_trace " not in err and "packed_" not in err,
                "uninstrumented query emitted diagnostics")
        return None
    plan, physical, logged, access = O.expected(c, layout)
    require((logfile is not None) == (logged is not None), "repr-1 presence")
    if logged is not None:
        require(logfile.count(b"\n") == 1 and logfile.endswith(b"\n"), "one complete repr-1 line")
        require(canon(parse(logfile)) == canon(logged), f"repr-1 quote/outcome expected {logged}")
    wanted = physical if role=="candidate" and kind=="explain" else []
    if kind == "explain":
        marker = "Observed basic graph pattern plan\n"
        require(out.startswith("Observed operator tree\n") and out.count(marker)==1
                and "truncated" not in out and "plan_trace " not in err, "EXPLAIN structure")
        prefix, trace = out.split(marker)
        require("physical " not in prefix and "plan_trace " not in prefix, "unscoped trace")
        lines = trace.splitlines()
    else:
        lines = [l for l in err.splitlines() if l.startswith("plan_trace ")]
    require(lines[:-1] == wanted and lines, f"physical selection/admission {lines[:-1]} expected {wanted}")
    require(re.fullmatch(re.escape(plan).replace("@",r"[0-9]+"), lines[-1]) is not None,
            f"native strategy {lines[-1]} expected {plan}")
    return (O.sha(logfile) if logged is not None else None, check_reader(err.splitlines(), c, access))


def schedule():
    yield "build", "base", None, ["build-disk","graph.nt","image","--parallel-load=1",
          "--orders=4","--build-external","--build-memory-mb=128"], {}
    for role in ROLES:
        yield "verify", role, None, ["verify","image",CACHE], {}
    for storage in ("disk","memory"):
        disk = storage == "disk"
        place, flag = ("image","--disk") if disk else ("graph.nt","--parallel-load=1")
        for role in ROLES:
            yield "inventory-"+storage, role, None, ["query",place,INVENTORY,flag,CACHE], {}
        for c in O.CASES:
            if c.storage != storage:
                continue
            for role in ROLES:
                for kind in (("plain",) if c.name in O.PLAIN else ()) + ("query","explain"):
                    env = {}
                    if c.tail != "off":
                        env["TL_PACKED_TAIL"] = c.tail
                    if c.guard:
                        env["TL_PACKED_GUARD"] = c.guard
                    if c.selector:
                        env["TL_REPR_INTERSECT"] = c.selector
                    if kind != "plain":
                        env["TL_PACKED_TRACE"] = "1"
                        if kind == "query":
                            env["TRIPLELIGHT_TRACE_PLAN"] = "1"
                        if c.log:
                            env["TL_REPR_LOG"] = "$slot/repr"
                    cmd = "explain" if kind == "explain" else "query"
                    yield kind, role, c, [cmd,place,c.sparql,flag,f"--cache-mb={c.cache}"], env


def plan(pins):
    src = parse((HERE/"source.json").read_bytes())
    return dict(revision=src["revision"], overlay=src["overlay"], binaries=pins,
                kit={f:O.sha((HERE/f).read_bytes()) for f in ("admit.py","oracle.py","source.json")},
                fixture=O.sha(O.graph()), rows=O.ROWS, env=FIXED,
                calls=[dict(slot=i, kind=k, role=r, case=dataclasses.asdict(c) if c else None,
                            argv=a, env=e) for i,(k,r,c,a,e) in enumerate(schedule())])


def hashes(root):
    return {str(p.relative_to(root)):O.sha(p.read_bytes()) for p in sorted(root.rglob("*"))
            if p.is_file() and p != root/"INDEX"}


def identity(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def launch(root, bins, pins):
    fixed = {r:identity(bins[r]) for r in ROLES}
    require(all(O.sha(bins[r].read_bytes()) == pins[r] for r in ROLES), "binary pins")
    root.mkdir(mode=0o700)
    (root/"scratch").mkdir()
    (root/"graph.nt").write_bytes(O.graph())
    (root/"plan.json").write_text(canon(plan(pins)))
    built, ready = False, True
    for i,(kind,role,c,argv,env) in enumerate(schedule()):
        slot = root/f"{i:03d}"
        slot.mkdir()
        base = {"slot":i, "role":role, "binary":pins[role], "argv":argv, "env":env}
        (slot/"request").write_text(canon(base))
        rc, out, err = "blocked", b"", b""
        if (built if kind == "verify" else ready) or "graph.nt" in argv:
            clean = {**FIXED,**env,"TMPDIR":str(root/"scratch")}
            if "TL_REPR_LOG" in clean:
                clean["TL_REPR_LOG"] = str(slot/"repr")
            try:
                require(identity(bins[role]) == fixed[role], "binary changed before launch")
                res = subprocess.run([str(bins[role]),*argv], cwd=root, env=clean,
                                     stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
                rc, out, err = res.returncode, res.stdout, res.stderr
                if identity(bins[role]) != fixed[role]:
                    rc = "binary-changed"
            except subprocess.TimeoutExpired as exc:
                rc, out, err = "timeout", exc.stdout or b"", exc.stderr or b""
            except (OSError,ValueError) as exc:
                rc, err = "launch-error", str(exc).encode()
        (slot/"out").write_bytes(out)
        (slot/"err").write_bytes(err)
        (slot/"status").write_text(canon(rc))
        if kind == "build":
            built = ready = rc == 0
        if kind == "verify" and rc != 0:
            ready = False
    (root/"final.json").write_text(canon({r:O.sha(bins[r].read_bytes()) for r in ROLES}))
    (root/"INDEX").write_text(canon(hashes(root)))
    return O.sha((root/"INDEX").read_bytes())


def replay(root, pins, index):
    manifest = (root/"INDEX").read_bytes()
    require(O.sha(manifest) == index and manifest == canon(hashes(root)).encode(), "receipt seal")
    require((root/"plan.json").read_text() == canon(plan(pins)) and
            (root/"final.json").read_text() == canon(pins) and
            (root/"graph.nt").read_bytes() == O.graph(), "registered plan or fixture")
    require({p.name for p in root.iterdir() if p.name.isdigit()}
            == {f"{i:03d}" for i,_ in enumerate(schedule())}, "unexpected or missing slot")
    errors, passed, pairs, evidence = {}, 0, {}, {}
    layout = None
    try:
        orders = {p.name for p in (root/"image").iterdir()}
        require({"spo","pso","pos","osp"} <= orders and not {"sop","ops"} & orders,"four-order image")
        layout = O.decode((root/"image"/"pos").read_bytes())
    except Exception as exc:
        errors["POS"] = str(exc)
    for i,(kind,role,c,argv,env) in enumerate(schedule()):
        slot = root/f"{i:03d}"
        try:
            require(parse((slot/"request").read_bytes()) == dict(slot=i, role=role, binary=pins[role],
                    argv=argv, env=env), "command identity")
            status = parse((slot/"status").read_bytes())
            require(type(status) is int and status == 0, f"exit {status}")
            stdout, stderr = (slot/"out").read_bytes(), (slot/"err").read_bytes()
            log = (slot/"repr").read_bytes() if (slot/"repr").exists() else None
            expected_files = {"request","status","out","err"} | ({"repr"} if log is not None else set())
            require({p.name for p in slot.iterdir()} == expected_files, "unexpected slot files")
            if not c:
                require(log is None, "unexpected sidecar")
                if kind == "verify":
                    require(stdout.startswith(b"snapshot verified\n"), "snapshot verification")
                if kind.startswith("inventory"):
                    answer(stdout,None)
            else:
                require(layout is not None, "no verified directory")
                observed = check_call(c, role, kind, layout, stdout, stderr, log)
                if role=="candidate" and kind=="explain":
                    captured = stdout.decode().split("Observed basic graph pattern plan\n")[1].splitlines()
                    frames = [int(t.split("direct_frames=")[1]) for t in stderr.decode().splitlines()
                              if t.startswith("packed_tail ")]
                    evidence[c.name] = dict(matches=len(c.keys),strategy=captured[-1].split()[1],
                        physical=captured[:-1], logged=log is not None, direct_frames=frames)
                if observed is not None:
                    require(pairs.setdefault(c.name,observed) == observed,
                            "repr-1 bytes or reader trace differ across workers or modes")
            passed += 1
        except Exception as exc:
            errors[f"{i:03d}/{role}/{kind}/{c.name if c else '-'}"] = str(exc)
    return dict(passed=passed, expected=len(list(schedule())), errors=errors,
                cases=len(O.CASES), paired=len(pairs), rows=O.ROWS, index=index, verified=evidence if not errors else None)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=["run","replay","sources"])
    cli.add_argument("root",type=Path)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--candidate", type=Path)
    cli.add_argument("--candidate-tree", action="store_true")
    cli.add_argument("--base-sha")
    cli.add_argument("--candidate-sha")
    cli.add_argument("--index")
    a = cli.parse_args()
    root = a.root.resolve()
    if a.action == "sources":
        src = parse((HERE/"source.json").read_bytes())
        expected = src["base"].copy()
        if a.candidate_tree:
            expected.update(src["patched"])
        for path,digest in expected.items():
            require(O.sha((root/path).read_bytes()) == digest, "unexpected source: "+path)
        print("Verified",len(expected),"selected sources")
        return 0
    pins = {r:getattr(a,r+"_sha") for r in ROLES}
    require(all(re.fullmatch(r"[0-9a-f]{64}", p or "") for p in pins.values()) and
            len(set(pins.values()))==2, "need two distinct external binary fingerprints")
    index = a.index
    if a.action == "run":
        bins = {r:getattr(a,r).resolve() for r in ROLES}
        index = launch(root,bins,pins)
        print("INDEX", index, flush=True)
    report = replay(root,pins,index)
    print(json.dumps(report,indent=2))
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
