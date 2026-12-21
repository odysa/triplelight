"""Check COUNT eligibility and charged work. WDBench outputs contain only aggregates and hashes."""

import argparse
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path

from audit_pack import STORE, sha, uint
from factor_fixtures import fixtures, graph
from factor_panel import (LIMITS, LOADER, MEMORY, MODES, SCRATCH, SOURCE, WORK, build,
                          expected_document, release, run)
from factor_scope import (MANIFEST, RECEIPTS, STRATA, digest, labels, mirror, parse, pinned,
                          relevant, require, screen)
from run import TRIPLES
from worker import PIPE_STATUSES

EMPTY = b"<urn:mass:a> <urn:mass:b> <urn:mass:c> .\n"


def assignment(panel, root, receipts):
    if panel == "fixtures":
        for item in fixtures():
            yield item.name, item.query(), item.count
    elif panel == "shapes":
        for case in relevant(pinned(root)):
            left, arms = parse(case.query)
            require(any(not tok.startswith(b"?") for atom in left for tok in atom))
            require(b"urn:mass:" not in case.query)
            key = "eligible" if "eligible" in labels(left, arms) else "other"
            yield key, mirror(case.query), 0
    else:
        require(panel == "mirrors")
        for kind, case, size in screen(pinned(root), receipts):
            yield kind, mirror(case.query), size


def arms(panel):
    return ("direct",) if panel == "shapes" else MODES


@contextmanager
def inputs(panel, target):
    if panel == "mirrors":
        manifest = target / "MANIFEST"
        require(digest(manifest.read_bytes()) == STORE)
        yield target, dict(triples=TRIPLES, manifest=STORE)
        require(digest(manifest.read_bytes()) == STORE)
    else:
        with build(target, EMPTY if panel == "shapes" else b"".join(graph())) as prepared:
            yield prepared


def encoded(obj):
    return (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode()


def write(path, obj):
    with path.open("xb") as stream:
        stream.write(encoded(obj))


def capture(panel, jobs, target, folder, worker, revision):
    candidate = release(worker, "wdbench-ids", revision)
    folder.mkdir(mode=0o700)
    with inputs(panel, target) as (store, source):
        for arm in arms(panel):
            require(release(worker, "wdbench-ids", revision) == candidate)
            rows = run(worker / "wdbench-ids", store, source["triples"], arm,
                       [(query, n) for _, query, n in jobs])
            write(folder / f"{arm}.json", rows)
    require(release(worker, "wdbench-ids", revision) == candidate)
    write(folder / "complete.json", dict(panel=panel, worker=candidate, source=source))


def checked_rows(arm, jobs, rows):
    start = request = 0
    statuses = PIPE_STATUSES | {"mismatch", "client_timeout", "transport_error", "scratch_limit",
                                "startup_failure", "startup_timeout"}
    for (_, query, n), row in zip(jobs, rows, strict=True):
        require(row["query"] == digest(query))
        require(uint(row["start"]) and row["start"] in (start, start + 1))
        require(set(row) <= {"query", "status", "plan", "start", "request", "aborted", "body", "typed", "memory"})
        if row["start"] != start:
            start, request = row["start"], 0
        request += 1
        require(start > 0 and row["request"] == request)
        require(row["status"] in statuses and type(row["aborted"]) is bool)
        require(("typed" in row) == (row["status"] == "ok"))
        if "typed" in row:
            require(row["typed"] == digest(json.dumps(expected_document(n), sort_keys=True).encode()))
        require(("body" in row) == (row["status"] in ("ok", "mismatch")))
        if "body" in row:
            require(sha(row["body"]) and not row["aborted"])
        if "memory" in row:
            m = row["memory"]
            require(set(m) == set(MEMORY) and all(uint(v) for v in m.values()))
            require(m["peak_reserved_bytes"] <= LIMITS["memory_mb"] << 20)
        else:
            require(row["aborted"])
        if row["plan"] is not None:
            plan = row["plan"]
            require(arm != "off" and set(plan) == set(WORK) and all(uint(v) for v in plan.values()))
            require(plan["exceptions"] <= plan["components"] <= 16)
            require(plan["corrections"] <= plan["repeated"] <= plan["seeks"])
            require(arm != "direct" or plan["exceptions"] == 0)
            if row["status"] == "ok":
                require(plan["descriptor_bytes"] <= row["memory"]["peak_reserved_bytes"])
    return rows


def summary(rows):
    plans = [r["plan"] for r in rows if r["plan"] is not None]
    measured = [r["memory"] for r in rows if "memory" in r]
    return dict(assigned=len(rows), outcomes=Counter(r["status"] for r in rows), traced=len(plans),
                with_exceptions=sum(p["exceptions"] > 0 for p in plans),
                work={key: sum(p[key] for p in plans) for key in WORK},
                recorded=len(measured), largest_peak=max((m["peak_reserved_bytes"] for m in measured), default=None),
                ledger_sums={k: sum(m[k] for m in measured) for k in MEMORY})


def pairs(control, candidate):
    return Counter(f"{x['status']} to {y['status']}" for x, y in zip(control, candidate, strict=True))


def mirror_group(jobs, modes, name=None):
    indices = [i for i, (kind, _, _) in enumerate(jobs) if name is None or name == kind]
    return dict(assigned=len(indices), expected_rows=sum(jobs[i][2] for i in indices),
                checked_rows={arm: sum(jobs[i][2] for i in indices if rows[i]["status"] == "ok")
                              for arm, rows in modes.items()},
                modes={arm: summary([rows[i] for i in indices]) for arm, rows in modes.items()},
                transitions={arm: pairs([modes["off"][i] for i in indices], [rows[i] for i in indices])
                             for arm, rows in modes.items() if arm != "off"})


def reduce(panel, jobs, folder, revision):
    meta = json.loads((folder / "complete.json").read_bytes())
    require(set(meta) == {"panel", "worker", "source"} and set(meta["worker"]) == {"revision", "sha256"})
    require(meta["panel"] == panel and meta["worker"]["revision"] == revision and sha(meta["worker"]["sha256"]))
    src = meta["source"]
    if panel == "mirrors":
        require(src == dict(triples=TRIPLES, manifest=STORE))
    else:
        text = EMPTY if panel == "shapes" else b"".join(graph())
        require(src["graph"] == digest(text) and src["triples"] == text.count(b"\n"))
        require(set(src) == {"loader", "graph", "triples", "files"})
        require(src["loader"]["revision"] == LOADER and sha(src["loader"]["sha256"]))
        require(set(src["files"]) == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"})
        for stamp in src["files"].values():
            require(set(stamp) == {"bytes", "sha256"} and uint(stamp["bytes"], 1) and sha(stamp["sha256"]))
    modes = {}
    for arm in arms(panel):
        path = folder / f"{arm}.json"
        modes[arm] = checked_rows(arm, jobs, json.loads(path.read_bytes()))
    cohort = digest(b"".join(sorted(bytes.fromhex(digest(q)) for _, q, _ in jobs)))
    report = dict(**meta, limits=LIMITS, scratch_limit=SCRATCH, rayon=1, cohort=cohort,
                  inputs={arm: digest(encoded(rows)) for arm, rows in modes.items()})
    if panel != "fixtures":
        report["manifest"] = MANIFEST
    if panel == "shapes":
        rows = modes["direct"]
        report["direct"] = summary(rows)
        def observed(row):
            if row["status"] != "ok":
                return row["status"]
            return "accepted" if row["plan"] else "ordinary"

        report["confusion"] = Counter(f"{kind} to {observed(row)}"
                                      for (kind, _, _), row in zip(jobs, rows, strict=True))
    elif panel == "mirrors":
        report.update(prior=RECEIPTS, all=mirror_group(jobs, modes),
                      by_shape={k: mirror_group(jobs, modes, k) for k in STRATA})
    else:
        report["cases"] = {kind: dict(count=n, modes={arm: rows[i] for arm, rows in modes.items()})
                           for i, (kind, _, n) in enumerate(jobs)}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=("shapes", "fixtures", "mirrors"))
    parser.add_argument("folder", type=Path, help="new private folder or existing data for reduction")
    parser.add_argument("output", type=Path)
    parser.add_argument("--pinned", type=Path, help="private checkout containing Queries/")
    parser.add_argument("--receipts", type=Path, default=Path(__file__).resolve().parents[2] / "results/vldb-wave75")
    parser.add_argument("--revision", default=SOURCE)
    parser.add_argument("--run", type=Path, nargs=2, metavar=("WORKER", "LOADER_OR_STORE"))
    args = parser.parse_args()
    require(args.panel == "fixtures" or args.pinned is not None)
    jobs = list(assignment(args.panel, args.pinned, args.receipts))
    if args.run:
        worker, target = args.run
        capture(args.panel, jobs, target, args.folder, worker, args.revision)
    write(args.output, reduce(args.panel, jobs, args.folder, args.revision))


if __name__ == "__main__":
    main()
