"""A93. Charge the OPS and fixed predicate POS frontier, including first-row visits."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from evidence import RESULTS, DUMPS, require
from pipe_check import HIGH, rows_for
from root_check import GRANT, emit, keys
from sparse_check import launch
from transport_panel import digest

PIN = "5ed580a119ee347df2f6eea3d0c85d6f1dfaad2d"
ARCHIVE = RESULTS / "monotone-a93"
GRAPHS = (*DUMPS, "distributed", "wide", "ladder", "tie", "grid")
CAPS = (0, 8192, 131072)
STOPS = (1, 16384)
ARMS = ("flat", "stream", "clip")
BASE = dict(TL_SUCCINCT_RANK="support", TL_SUCCINCT_PIVOT="multi")
OPTIONS = dict(
    TL_SUCCINCT_SWEEP="all", TL_SUCCINCT_SWEEP_MIB="32",
    TL_SUCCINCT_WIDE="pages", TL_SUCCINCT_SELECT="table",
    TL_SUCCINCT_FORK_SCAN="merge", TL_SUCCINCT_ROUTE="fan",
    TL_SUCCINCT_SPILL="pair", TL_SUCCINCT_POS="compact",
    TL_SUCCINCT_SOURCE="bounded", TL_SUCCINCT_PREFIX="window",
)
CONTROL = ("reads", "buffered", "sorted", "decoded")


def fixture(graph, data):
    if graph == "grid":
        # Every group forks at each high split. No empty child shortcuts.
        return [(s, HIGH if p else 0, o) for s in range(431) for p in range(2) for o in range(256)]
    if graph == "tie":
        return [(s, HIGH, 0) for s in range(300000)]
    if graph == "ladder":
        # Distinct objects plus many equal keys at power-of-two offsets.
        # Leading-zero descent leaves a sequence of live right siblings.
        n = 300000
        rows = []
        for i in range(n):
            s = i * 13007 % n
            p = HIGH if i < 60405 else i % 8603
            o = i if i < n // 2 else 1 << (i % 17)
            rows.append((s, p, o))
        rows.sort()
        return rows
    return rows_for(graph, data)


def queries(rows):
    by_key = Counter(p for _, p, _ in rows)
    top = min(by_key, key=lambda p: (-by_key[p], p))
    for key in (None, top):
        selected = [(o, p, s) for s, p, o in rows if key is None or key == p]
        selected.sort()
        tape = keys((s, p, o) for o, p, s in selected)
        n = len(selected)
        groups = len({(s, p) for _, p, s in selected})
        stops = [stop for stop in STOPS if stop < n] + [n]
        yield dict(key=key, edges=n, groups=groups, stops=stops, tape=sha256(tape).hexdigest()), tape


def builds(graph):
    return ARMS if graph in (*DUMPS, "ladder") else ARMS[:-1]


def record(graph, args, *, pin=PIN, options=OPTIONS, caps=CAPS):
    rows = fixture(graph, args.data)
    n = len(rows)
    require(all(a < b for a,b in zip(rows, rows[1:])), graph)
    subjects = len({s for s, _, _ in rows})
    predicates = len({p for _, p, _ in rows})
    objects = len({o for _, _, o in rows})
    with tempfile.TemporaryDirectory() as directory, (args.output / f"{graph}.jsonl").open("x") as fp:
        path, image = Path(directory) / "spo", Path(directory) / "image"
        path.write_bytes(keys(rows))
        pos = keys(sorted((p,o,s) for s,p,o in rows))
        emit(fp, dict(pin=pin, graph=graph, n=n, subjects=subjects, predicates=predicates,
                      objects=objects, spo=digest(path), pos=sha256(pos).hexdigest(),
                      env=options, driver=digest(args.driver)))
        references = list(queries(rows))
        for arm in builds(graph):
            builder = getattr(args, arm)
            env = BASE | (dict(TL_SUCCINCT_TERMINAL="singleton") if arm == "clip" else {})
            if arm == "flat":
                launch([builder, f"@{path}", str(n), "1", "build", image], b"", env, fp)
                receipt = None
            else:
                lines = launch([builder, "build", str(n), str(subjects), str(GRANT >> 20),
                                "-", path, image], pos, env, fp)
                receipt = json.loads(lines[0])
            emit(fp, dict(arm=arm, config=env, image=digest(image), bytes=image.stat().st_size,
                          builder=digest(builder), receipt=receipt))
            for desc, tape in references:
                emit(fp, desc)
                key = "all" if desc["key"] is None else str(desc["key"])
                cmd = [args.driver, image, str(n), str(GRANT), key, str(desc["edges"]),
                       ",".join(map(str, caps)), ",".join(map(str, desc["stops"])), "proof"]
                for raw in launch(cmd, tape, options, fp):
                    emit(fp, json.loads(raw))
                # Independently check that ordinary public dispatch takes
                # the switch on the same image and at the same stops.
                cmd[6] = str(caps[-1])
                switch = options | dict(TL_SUCCINCT_MONOTONE=str(caps[-1]))
                for raw in launch(cmd, tape, switch, fp):
                    emit(fp, json.loads(raw))
            image.unlink()


def charge(edges, groups, objects, predicates, subjects, cap, fixed, fitted=False):
    depth = (objects - 1).bit_length()
    bits = edges * (4 + depth.bit_length())
    limit = 8 * ((bits + 63)//64 + 2*(depth + 2))
    if fixed:
        # Public panel selects the table walk, with no resident masks.
        live = stage = 0 if groups == subjects else 4*groups
    else:
        pages = (groups + 63)//64
        live = 4*(groups + pages + 2*min(pages, predicates-1))
        stage = max(live, 4*(groups + groups//2))
    arena = min(cap, edges)
    if fitted:
        remaining = max(0, edges + edges//2 - (live + limit)//4)
        arena = min(arena, remaining - (remaining+1)//3)
    limit += 4*(arena + arena//2)
    return (64 << 10) + max(stage, live+limit), stage, live, limit


def verify(row, head, desc, stop, cap, fitted=False):
    require(row["mode"] == ("public" if cap is None else "compressed"), row)
    require(row["limit"] == row["decoded"] == stop and row["cpu_ns"] == row["wall_ns"] == 0, row)
    require(all(type(row[k]) is int and row[k] >= 0 for k in CONTROL), row)
    data = row["receipt"]
    require(len(data) == 12 and all(type(x) is int and 0 <= x <= HIGH for x in data), row)
    if cap is None:
        require(not any(data), row)
        return
    n, m, needed, stage, live, accepted, actual, queue, queued, dense, done, limit = data
    require((n, m, limit) == (desc["edges"], desc["groups"], cap), row)
    fixed = desc["key"] is not None
    a,b,c,d = charge(n, m, head["objects"], head["predicates"], head["subjects"], cap, fixed, fitted)
    require((needed, stage, live) == (a,b,c) and needed <= 32 << 20, row)
    require(accepted == 1 and done == int(stop == n), row)
    _,_,_,base = charge(n, m, head["objects"], head["predicates"], head["subjects"], 0, fixed)
    require(actual == queue + (d-base) and actual <= d, row)
    require(queue % 8 == 0 and queued + dense <= row["buffered"] and dense <= n, row)
    require((queue == 0) == (queued == 0), row)
    require(cap or dense == 0, row)
    owners = m if not fixed and head["predicates"] > 1 else 0
    require(m + owners <= row["sorted"] <= n + owners, row)
    require(not done or row["sorted"] == n + owners, row)


def audit(graph, folder=ARCHIVE, data=None, *, pin=PIN, options=OPTIONS, caps=CAPS, checker=verify):
    records = {}
    with (folder/f"{graph}.jsonl").open() as fp:
        source = map(json.loads, fp)
        head = next(source)
        require((head["pin"],head["graph"],head["env"]) == (pin,graph,options), head)
        if graph in DUMPS:
            require((head["n"], head["spo"]) == DUMPS[graph], head)
        expected = None
        if graph not in DUMPS or data is not None:
            rows = fixture(graph, data)
            require(sha256(keys(rows)).hexdigest() == head["spo"], head)
            pos = sorted((p,o,s) for s,p,o in rows)
            require(sha256(keys(pos)).hexdigest() == head["pos"], head)
            dims = [len({r[j] for r in rows}) for j in range(3)]
            require(dims == [head[k] for k in ("subjects","predicates","objects")], head)
            expected = [desc for desc, _ in queries(rows)]
        requests = []
        for arm in builds(graph):
            body = next(source)
            require(body["arm"] == arm and body["bytes"] > 0 and len(bytes.fromhex(body["image"])) == 32, body)
            config = BASE | (dict(TL_SUCCINCT_TERMINAL="singleton") if arm == "clip" else {})
            require(body["config"] == config, body)
            if arm != "flat":
                require(body["receipt"]["distinct"] == head["n"] and
                        body["receipt"]["total"] == body["bytes"], body)
            for i in range(2):
                desc = next(source)
                if expected is not None:
                    require(desc == expected[i], desc)
                if arm == "flat":
                    requests.append(desc)
                require(requests[i] == desc and (desc["key"] is not None) == bool(i), desc)
                require((i or desc["edges"] == head["n"]) and 0 < desc["groups"] <= desc["edges"], desc)
                require(len(bytes.fromhex(desc["tape"])) == 32, desc)
                stops = [n for n in STOPS if n < desc["edges"]] + [desc["edges"]]
                require(desc["stops"] == stops, desc)
                for stop in stops:
                    batch = records[arm,i,stop] = {}
                    for cap in (None,*caps):
                        row = next(source)
                        checker(row, head, desc, stop, cap)
                        batch[cap] = row
                for stop in stops:
                    ordinary, direct = next(source), next(source)
                    checker(ordinary, head, desc, stop, None)
                    require(direct == records[arm,i,stop][caps[-1]], direct)
                    require(all(ordinary[k] == direct[k] for k in CONTROL), ordinary)
        require(next(source,None) is None, "extra rows")
    return head, requests, records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("output","data","driver",*ARMS):
        parser.add_argument("--"+flag,type=Path)
    parser.add_argument("--graph",choices=GRAPHS)
    args = parser.parse_args()
    if args.output and not all(getattr(args,k) for k in ("data","driver",*ARMS)):
        parser.error("replay needs input data and all four workers")
    for graph in (args.graph,) if args.graph else GRAPHS:
        if args.output:
            args.output.mkdir(parents=True, exist_ok=True)
            record(graph,args)
        _,requests,records = audit(graph,args.output or ARCHIVE,args.data)
        for arm in builds(graph):
            for i,desc in enumerate(requests):
                row = records[arm,i,desc["edges"]]
                trial = row[CAPS[-1]]
                print(graph,arm,("OPS","POS")[i],desc["edges"],row[None]["reads"],
                      trial["reads"],trial["receipt"][2:9])


if __name__ == "__main__":
    main()
