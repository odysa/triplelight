"""Offline checks. All invented receipts use tiny synthetic answer sizes."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import permutations, product
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture
import degrees
import facts
import panel
import traces
from facts import CASES, PIN, SHAPES, require


def rejects(action):
    try:
        action()
    except (ValueError, KeyError, struct.error):
        return
    raise AssertionError("accepted an invalid input")


def expand(k, sizes):
    role, *groups = SHAPES[k]
    term = dict(zip((106, 1449, 646) if role == 31 else (17, 3761, 3793, 1549),
                    sizes, strict=True))
    domains = {p: range(1, degree+1) for p, degree in term.items()}
    rows = [()] if role == 31 else [(a,) for a in domains[17]]
    for group in groups:
        extension = list(product(*(domains[p] for p in group))) or [(0,) * len(group)]
        rows = [r + e for r in rows for e in extension]
    return rows


def exhaustive():
    count = 0
    for k in CASES:
        domain = product(range(4), repeat=3) if k == "373" else product(
            range(1,4), range(4), range(4), range(4))
        for size in domain:
            rows = expand(k, size)
            mass, mask = degrees.mass(size, k)
            assert mass == len(rows) == len(set(rows))
            for r in rows:
                if k in ("186","373"):
                    assert mask == int(all(r))
                else:
                    assert mask == int(r[1] != 0) + 2 * int(r[-1] != 0)
            count += 1
    assert count == 640
    # Equal column multisets can conceal an incorrect grouping.
    truth = [(1,11,11,21,0),(2,12,0,0,0)]
    wrong = [(1,11,0,21,0),(2,12,11,0,0)]
    def columns(t):
        return list(map(Counter, zip(*t)))
    assert columns(truth) == columns(wrong) and Counter(truth) != Counter(wrong)
    # Every matching on five singleton roots has the same marginals.
    sample = [tuple(zip(range(5), perm)) for perm in permutations(range(5))]
    assert len(set(sample)) == 120 and all(columns(s) == columns(sample[0]) for s in sample)
    print(f"{count} exhaustive degree vectors, hidden grouped misses and 120 permutations")


def gaps():
    count = 0
    for drivers, other in product(range(1,64), range(64)):
        roots = [i for i in range(6) if drivers & (1 << i)]
        labels = [i for i in range(6) if other & (1 << i)]
        successor = -1
        seeks = 0
        returned = []
        for root in roots:
            if successor < root:
                successor = next((k for k in labels if k >= root), 6)
                seeks += 1
            if successor == root:
                returned.append(root)
        assert set(returned) == set(roots) & set(labels)
        assert max(1, len(returned)) <= seeks <= min(len(roots), len(labels) + 1)
        count += 1
    print(f"{count} ordered driver and non-driver pairs satisfy the seek bounds")


def fixture():
    f = facts.evidence()
    datasets = {17: [(1,0,0,0), (1,0,2,1), (2,3,0,2), (3,2,2,0)],
                31: [(i&1 and 3, i&2 and 2, i&4 and 1) for i in range(8)]}
    f["masks"] = {i: 1 for i in range(8)}
    f["roots"] = {p: len(d) for p,d in datasets.items()}
    doc = dict(reference=PIN)
    for p, shapes in datasets.items():
        stored = [v if p == 17 or all(v) else (0,0,0) for v in shapes]
        for i, label in enumerate((17,3761,3793,1549) if p == 17 else (106,1449,646)):
            f["sums"][label] = sum(v[i] for v in stored)
            f["edges"][label] = sum(v[i] for v in shapes)
        h = f["info"]["codes_sha256"]
        content = degrees.HEAD.pack(b"TLFOPT01", h.encode(), p, len(shapes))
        for root, v in enumerate(stored, 1):
            short = 3 if v == (1,0,0,0) else 0 if not any(v) else 0xffffffff
            content += degrees.ROOT.pack(root, short)
            if short == 0xffffffff:
                for n in v:
                    content += struct.pack("<"+"I"*(n+1), n, *range(1,n+1))
        def decode(data):
            return degrees.census(data, p, sha256(data).hexdigest(), h)
        doc[str(p)] = decode(content)
        assert doc[str(p)] == [[*s, n] for s,n in sorted(Counter(stored).items())]
        rejects(lambda: decode(content[:-1]))
        rejects(lambda: decode(content+b"xx"))
        rejects(lambda: decode(b"!"+content[1:]))
    for k in CASES:
        sets = [expand(k, v) for v in datasets[SHAPES[k][0]]]
        answers = [r for block in sets for r in block]
        cols = facts.columns(k)
        stats = dict(roots=len(sets), rows=len(answers), cells=len(answers)*cols, columns=cols,
                     rows_with_null=sum(0 in r for r in answers), max_block=max(map(len,sets)),
                     x1_null=0)
        for j, data in enumerate(zip(*answers), 2):
            stats[f"x{j}_null"] = data.count(0)
        f["truth"][k] = stats
        f["reports"][k] = f"fixture/{k}\tderived\tmode=stats\trows={len(answers)}"
    broken = deepcopy(doc)
    broken["17"][0][-1] += 1
    rejects(lambda: degrees.check(broken, f))
    bins = degrees.check(doc, f)
    assert bins["roots_with_3761"] == 2 and bins["a_at_3761"] == 5
    print("two synthetic posting families, eight human masks and seven corruption checks")
    return f, bins


def wire(f, bins, k, mode, diag, i=0, runs="unset"):
    n = f["truth"][k]["rows"]
    q = dict(status="ok", rows=n, cols=facts.columns(k))
    done = {"pass": i, "bytes": facts.bytes_in_frame(k,n)}
    ready = dict(mode=mode, case="opts/"+k, diagnostic=str(diag).lower(), runs=runs,
                 triples=1253567798)
    event = dict(ready=ready, query=q, done=done)
    if mode != "off" and diag:
        fields, interval = traces.predict(f,k,mode,bins)
        if interval:
            fields["seeks"] = interval[0]
            fields["gaps"] = fields["roots"]*fields["sources"] + 2 - interval[0]
        trace = dict(mode=mode, status="ok", **fields)
        traces.check_trace(trace, f,k,mode,bins)
        traces.check_trace(trace, f,k,mode)
        event["optional_bag"] = trace
    return event


def receipt(f, k, method):
    return f"fixture/{k}\tequal\tmode={method}\trows=" + str(f["truth"][k]["rows"])


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())


SOURCES = {"crates/triplelight-exec/src/join/star/" + name: "4"*64
           for name in ("project.rs", "project/visit.rs")}


def test_reader(root, f, bins, image):
    plan = dict(queries=f["query"], suite=capture.SUITE, image=image, mode="share",
                stage={"source": SOURCES}, binary_sha256="1"*64)
    save(root/"plan.json", plan)
    save(root/"profile.json", dict(reference=None))
    save(root/"oracle/inputs.json", dict(verifier=capture.VERIFIER, mode="ordered",
         refs={k:f["pins"][k] for k in ("P17.ref","P31.ref")}))
    jobs, answers = {}, {}
    for k in CASES:
        for mode in capture.ARGS:
            wire(f,bins,k,mode,True)
        jobs[k] = dict(status="captured", process=dict(exit=0,watchdog=None),
                       events=wire(f,bins,k,"share",True), sha256="3"*64)
        answers[k] = dict(reader="captured", equal=True, exit=0, receipt=receipt(f,k,"ordered"))
    save(root/"results.json", jobs)
    save(root/"oracle/results.json", answers)
    report = capture.reader(root, f)
    assert capture.validate(report, f, bins) == 4
    for key, value in [("stream_bytes",0),("receipt","equal"),("case","186"),("method","bag")]:
        changed = deepcopy(report)
        changed["records"][0][key] = value
        rejects(lambda: capture.validate(changed, f))
    for key in capture.TRACE:
        changed = deepcopy(report)
        changed["records"][0]["trace"][key] += 1
        rejects(lambda: capture.validate(changed, f, bins))
    answers["186"].update(reader="memory_limit",equal=False)
    jobs["186"] = dict(status="memory_limit")
    save(root/"results.json", jobs)
    save(root/"oracle/results.json", answers)
    assert capture.validate(capture.reader(root,f), f) == 3
    print("synthetic reader, retained refusal and rejected metadata or counter changes")


def test_panel(root,f,bins,image):
    jobs = panel.schedule()
    refs = {k:f["pins"][k] for k in ("P17.ref","P31.ref","codes.json","stats.tsv")}
    save(root/"plan.json",dict(input_sha256=f["query"], jobs=jobs, image=image, refs=refs,
         oracle_sha256=capture.VERIFIER, codes=f["info"]["codes_sha256"],
         worker_sha256="2"*64, stage={"sources":SOURCES}))
    out = root / "attempts"
    save(out/"stats.tsv", facts.small(facts.DATA / "stats.tsv"))
    rows = []
    for j in jobs:
        d = out / f"{j['job']:02d}"
        events, processes = {}, {"worker":{"exit":0}}
        k, mode = str(j["n"]), j["mode"]
        kind = "ordered" if mode != "off" else "bag"
        for i in range(j["passes"]):
            evt = wire(f, bins, k, mode, j["phase"]=="screen", i, j["runs"])
            for name, val in evt.items():
                if name != "ready" or i == 0:
                    events.setdefault(name, []).append(val)
            line = receipt(f,k,kind) + "\n"
            processes[f"oracle-{i}"] = {"exit":0}
            save(d/f"oracle-{i}.out", line.encode())
            save(d/f"oracle-{i}.err", b"")
            save(d/f"{i}.verified.json", dict(oracle={"exit":0}, mode=kind, receipt=line,
                 query=evt["query"], done=evt["done"]))
            rows.append(dict(j,case=j["n"],status="equal",position=("first","repeat")[i],
                             verified=True))
        save(d/"result.json",dict(job=j, events=events, processes=processes, status="equal",
             verified_passes=list(range(j["passes"])), observed=events["query"]))
    summary = dict(rows=rows, stop=None, scheduled=40, equal=40,
                   plan_sha256=sha256((root/"plan.json").read_bytes()).hexdigest())
    def seal():
        save(out/"summary.json",summary)
        save(out/"manifest.json",{str(p.relative_to(out)): sha256(p.read_bytes()).hexdigest()
                                 for p in out.rglob("*") if p.is_file() and p.name!="manifest.json"})
    seal()
    assert capture.validate(panel.panel(root,f),f,bins) == 40
    assert capture.validate(panel.panel(root,f),f) == 40
    # A second-pass refusal cannot retroactively negate a verified first pass.
    loc = out/"32"/"result.json"
    last = facts.load(loc)
    last.update(status="timeout", verified_passes=[0])
    last["processes"]["worker"]["exit"] = 2
    last["observed"][1] = {"status":"timeout"}
    save(loc,last)
    rows[-1].update(status="timeout", verified=False)
    summary["equal"] -= 1
    seal()
    report = panel.panel(root,f)
    assert capture.validate(report,f,bins) == 39
    report["records"].pop()
    rejects(lambda: capture.validate(report,f))
    save(out/"01"/"oracle-0.out", b"false\n")
    rejects(lambda: panel.panel(root,f))
    seal()
    rejects(lambda: panel.panel(root,f))
    print("synthetic panel, 32 jobs, 40 passes, refusal, missing case, manifest and transcript checks")


def main():
    assert __debug__
    real = facts.evidence()
    assert facts.summary(real) == facts.load(facts.DATA.parent / "summary.json")
    assert facts.identity((17, (17,), (3761,), (3793,))) != real["query"]["185"]
    assert facts.identity((31, (106,), (1449,), (646,))) != real["query"]["373"]
    exhaustive()
    gaps()
    f, bins = fixture()
    image = dict(sha256={"graph.seg":capture.GRAPH,
                         "dictionary.unified":f["info"]["dictionary_sha256"]})
    with TemporaryDirectory() as temp:
        test_reader(Path(temp)/"r",f,bins,image)
        test_panel(Path(temp)/"p",f,bins,image)
    print("no candidate output or real posting files read")


if __name__ == "__main__":
    main()
