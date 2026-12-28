"""Generate the locked dependency impact panel from a pinned public first-parent history."""
import argparse
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import tomllib

PIN = "dfed40a4b6f65d7f109c44a122fcd141de81d9ec"


def need(ok, why):
    if not ok:
        raise ValueError(why)


def read_git(repo, action, *args):
    need(action in ("log", "show"), "unrecognized object reader")
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    cmd = ["git", "--no-pager", "-C", repo, action, "--no-show-signature", "--no-ext-diff",
           "--no-textconv", *args]
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, env=env)
    need(p.returncode == 0, "cannot read pinned objects from local history")
    return p.stdout


@dataclass(frozen=True)
class Snapshot:
    nodes: frozenset
    roots: frozenset
    edges: frozenset
    lock_sha: str
    manifest_sha: str


def parse(lock, manifest):
    """A lock package is (name, version, source). Resolve shortened names in this lock only."""
    doc = tomllib.loads(lock.decode("utf-8"))
    need(doc.get("version") == 4, "unsupported lock format")
    refs = defaultdict(set)
    records = {}
    for pkg in doc["package"]:
        name, version, source = pkg["name"], pkg["version"], pkg.get("source", "")
        key = name, version, source
        need(key not in records, "duplicate package")
        records[key] = pkg.get("dependencies", [])
        refs[name].add(key)
        refs[f"{name} {version}"].add(key)
        if source:
            refs[f"{name} {version} ({source})"].add(key)
    edges = set()
    for consumer, deps in records.items():
        for ref in deps:
            need(len(refs[ref]) == 1, "missing or ambiguous dependency")
            edge = consumer, next(iter(refs[ref]))
            need(edge not in edges, "repeated dependency")
            edges.add(edge)

    # This history registers its member paths in workspace.dependencies. Reject unknown layouts.
    root = tomllib.loads(manifest.decode("utf-8"))
    ws = root.get("workspace", {})
    members = ws.get("members", ["."])
    need(members in (["."], [".", "crates/*"]), "unsupported workspace layout")
    names = {root["package"]["name"]}
    excluded = set(ws.get("exclude", []))
    for label, spec in ws.get("dependencies", {}).items():
        if isinstance(spec, dict) and "path" in spec:
            prefix, _, rest = spec["path"].partition("/")
            need("crates/*" in members and prefix == "crates" and rest and "/" not in rest
                 and spec["path"] not in excluded, "unsupported member path")
            names.add(spec.get("package", label))
    vendors = {v.get("package", k) for k, v in root.get("patch", {}).get("crates-io", {}).items()
               if isinstance(v, dict) and v.get("path") in excluded}
    local = {k for k in records if not k[2]}
    need(names.isdisjoint(vendors) and {k[0] for k in local} == names | vendors
         and len(local) == len(names) + len(vendors), "uncertain workspace membership")
    roots = {k for k in local if k[0] in names}
    return Snapshot(frozenset(records), frozenset(roots), frozenset(edges),
                    sha256(lock).hexdigest(), sha256(manifest).hexdigest())


def history(repo):
    revs = read_git(repo, "log", "--no-patch", "--first-parent", "--reverse", "--format=%H",
                    PIN, "--", "Cargo.lock").decode("ascii").splitlines()
    need(len(revs) == len(set(revs)) == 30, "incomplete lock history")
    for rev in revs:
        yield parse(read_git(repo, "show", rev + ":Cargo.lock"),
                    read_git(repo, "show", rev + ":Cargo.toml"))


def number(states):
    states = tuple(states)
    need(len(states) > 1, "at least two versions are required")
    universe = sorted(set().union(*(s.nodes for s in states)))
    ids = {k: i for i, k in enumerate(universe, 1)}
    for state in states:
        yield Snapshot(frozenset(map(ids.get, state.nodes)), frozenset(map(ids.get, state.roots)),
                       frozenset((ids[x], ids[y]) for x, y in state.edges),
                       state.lock_sha, state.manifest_sha)


def closure(nodes, edges):
    """Warshall with no diagonal seed. A self match requires a nonempty return path."""
    rows = {x: 0 for x in nodes}
    for x, y in edges:
        rows[x] |= 1 << y
    for k in nodes:
        bit = 1 << k
        for x in nodes:
            if rows[x] & bit:
                rows[x] |= rows[k]
    return {(x, y) for x in nodes for y in nodes if rows[x] >> y & 1}


def walk(nodes, edges):
    """Independent positive-length BFS. Charge one unit per row expansion and per arc."""
    graph = {x: [] for x in nodes}
    for x, y in edges:
        graph[x].append(y)
    distances, costs = {}, {}
    for anchor in nodes:
        queue = deque([(anchor, 0)])
        expanded = arcs = 0
        while queue:
            x, d = queue.popleft()
            expanded += 1
            arcs += len(graph[x])
            for y in graph[x]:
                if (anchor, y) not in distances:
                    distances[anchor, y] = d + 1
                    if y != anchor:
                        queue.append((y, d + 1))
        costs[anchor] = expanded, arcs
    return distances, costs


def oracle(state):
    direct, forward = walk(state.nodes, state.edges)
    mirror, reverse = walk(state.nodes, ((b, a) for a, b in state.edges))
    need(direct == {(y, x): d for (x, y), d in mirror.items()}, "BFS disagreement")
    need(set(direct) == closure(state.nodes, state.edges), "closure disagreement")
    return direct, forward, reverse


def cover(pairs, fcost, rcost):
    """Enumerate left choices. Every uncovered pair forces its right endpoint."""
    left = sorted({x for x, _ in pairs})
    need(len(left) <= 12, "too many left anchors for exact enumeration")
    unit = weighted = None
    for mask in range(1 << len(left)):
        f = tuple(x for i, x in enumerate(left) if mask >> i & 1)
        unseen = set(left).difference(f)
        r = tuple(sorted({y for x, y in pairs if x in unseen}))
        cost = sum(fcost[x] for x in f) + sum(rcost[y] for y in r)
        a = (len(f) + len(r), cost, f, r)
        b = (cost, len(f) + len(r), f, r)
        if unit is None or a < unit:
            unit = a
        if weighted is None or b < weighted:
            weighted = b
    return unit, weighted


def panels(states):
    """Generate tickets and groups without reading any answer or cost."""
    watch = {}
    next_id = 0
    for i, (before, after) in enumerate(zip(states, states[1:]), 1):
        events, groups, additions = [], [], []
        for sign, active, other, index, opposite in (
            ("drop", before, after, i-1, i), ("add", after, before, i, i-1)
        ):
            review, alt = [], []
            for u, v in sorted(active.edges - other.edges):
                ticket = next_id
                next_id += 1
                events.append((ticket, i, sign, u, v))
                review.extend((root, v, ticket) for root in sorted(active.roots))
                if u in other.nodes and v in other.nodes:
                    alt.append((u, v, ticket))
                if sign == "drop":
                    watch[u, v] = ticket
            if sign == "add":
                additions = review
            groups.append(("review", sign, index, review))
            groups.append(("alternate", sign, opposite, alt))
        watch = {(u,v): j for (u,v), j in watch.items()
                 if u in after.nodes and v in after.nodes and (u,v) not in after.edges}
        alarms = sorted(((u, v, j) for (u,v), j in watch.items()), key=lambda row: row[2])
        groups.append(("monitor", "post", i, additions + alarms))
        yield i, events, groups


def query(predicate, slots):
    values = " ".join(f"({i} <urn:tl:node:{x}> <urn:tl:node:{y}>)"
                      for i, (x, y, _) in enumerate(slots))
    return ("SELECT ?slot ?x ?y WHERE { VALUES (?slot ?x ?y) { " + values
            + " } ?x <urn:tl:predicate:" + str(predicate) + ">+ ?y . } ORDER BY ?slot")


def text_table(header):
    rows = [header.replace(" ", "\t")]
    def put(*fields):
        rows.append("\t".join(map(str, fields)))
    return rows, put


def anchors(items):
    return ",".join(map(str, items)) or "-"


def generate(states):
    versions = list(number(states))
    count = len(set().union(*(s.nodes for s in versions)))
    history_rows, history_put = text_table("predicate packages roots edges offset lock_sha256 manifest_sha256")
    nodes, node_put = text_table("predicate package workspace")
    actions, event_put = text_table("event transition action consumer supplier")
    jobs, job_put = text_table("case family transition action predicate slots")
    demands, demand_put = text_table("case predicate pos x y event")
    truths, truth_put = text_table("case pos value distance")
    queries, query_put = text_table("case predicate query")
    costs, cost_put = text_table("predicate anchor f_rows f_arcs r_rows r_arcs")
    plans, plan_put = text_table("case distinct hits indirect max_distance f_count r_count unit_count "
                                 "f_work r_work unit_work min_work unit_f unit_r min_f min_r")
    raw, nt, answers = bytearray(), [], []
    summary = dict(revision=PIN, packages=count, states=len(versions), transitions=len(versions)-1,
                   package_occurrences=0, workspace_occurrences=0, edges=0, self_paths=0, max_distance=0)
    for i, s in enumerate(versions):
        p = count + i + 1
        history_put(p, len(s.nodes), len(s.roots), len(s.edges), len(raw), s.lock_sha, s.manifest_sha)
        for x, y in sorted(s.edges):
            raw.extend(struct.pack("<QQ", x, y))
            nt.append(f"<urn:tl:node:{x}> <urn:tl:predicate:{p}> <urn:tl:node:{y}> .")
        d, f, r = oracle(s)
        for x in sorted(s.nodes):
            node_put(p, x, int(x in s.roots))
            cost_put(p, x, *f[x], *r[x])
        answers.append((d, {x: sum(c) for x, c in f.items()}, {y: sum(c) for y, c in r.items()}))
        summary["package_occurrences"] += len(s.nodes)
        summary["workspace_occurrences"] += len(s.roots)
        summary["edges"] += len(s.edges)
        summary["self_paths"] += sum((x,x) in d for x in s.nodes)
        summary["max_distance"] = max(summary["max_distance"], max(d.values(), default=0))

    results = defaultdict(Counter)
    changes = Counter()
    for transition, events, groups in panels(versions):
        for event in events:
            event_put(*event)
            changes[event[2]] += 1
        for family, action, index, slots in groups:
            key = f"{family}-{transition:02d}-{action}"
            p = count + index + 1
            job_put(key, family, transition, action, p, len(slots))
            stats = results[family]
            stats["candidate_panels"] += 1
            if not slots:
                stats["empty_panels"] += 1
                continue
            query_put(key, p, query(p, slots))
            stats["panels"] += 1
            d, f, r = answers[index]
            distances = []
            for pos, (x, y, event) in enumerate(slots):
                need(x in f and y in r, "absent endpoint")
                hops = d.get((x, y), 0)
                demand_put(key, p, pos, x, y, event)
                truth_put(key, pos, int(hops > 0), hops)
                distances.append(hops)
                stats["distance_" + str(hops)] += 1
                stats["self"] += x == y
            pairs = {(x,y) for x,y,_ in slots}
            xs, ys = {x for x,_ in pairs}, {y for _,y in pairs}
            unit, mixed = cover(pairs, f, r)
            fw, rw = sum(f[x] for x in xs), sum(r[y] for y in ys)
            hits = sum(h > 0 for h in distances)
            indirect = sum(h > 1 for h in distances)
            plan_put(key, len(pairs), hits, indirect, max(distances), len(xs), len(ys), unit[0],
                     fw, rw, unit[1], mixed[0], anchors(unit[2]), anchors(unit[3]),
                     anchors(mixed[2]), anchors(mixed[3]))
            stats.update(dict(slots=len(slots), distinct=len(pairs), repeats=len(slots)-len(pairs),
                              hits=hits, indirect=indirect, sparse=int(len(pairs) < len(xs)*len(ys)),
                              f_count=len(xs), r_count=len(ys), side_count=min(len(xs),len(ys)),
                              unit_count=unit[0], f_work=fw, r_work=rw, side_work=min(fw,rw),
                              unit_work=unit[1], min_work=mixed[0]))
            for metric, a, b in [("count", len(xs), len(ys)), ("work", fw, rw)]:
                for label, yes in [("forward", a < b), ("reverse", b < a), ("tie", a == b)]:
                    stats[metric + "_" + label] += int(yes)
    summary.update(events=changes, families=results)
    tables = {"history.tsv": history_rows, "packages.tsv": nodes, "events.tsv": actions,
              "panels.tsv": jobs, "roster.tsv": demands, "truth.tsv": truths, "queries.tsv": queries,
              "costs.tsv": costs, "plans.tsv": plans, "graph.nt": nt}
    files = {name: ("\n".join(rows) + "\n").encode("ascii") for name, rows in tables.items()}
    files["pairs.bin"] = bytes(raw)
    files["summary.json"] = (json.dumps(summary, sort_keys=True, indent=2) + "\n").encode("ascii")
    return files


def save(files, out, verify):
    if verify:
        need(out.is_dir() and not out.is_symlink(), "expected generated directory")
        need(set(files) == {f.name for f in out.iterdir()}, "inventory drift")
        for name, want in files.items():
            p = out / name
            need(not p.is_symlink() and p.is_file() and p.read_bytes() == want, "drift in " + name)
    else:
        out.mkdir()
        for name, data in files.items():
            with (out / name).open("xb") as f:
                f.write(data)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=["generate", "verify"])
    cli.add_argument("repository", type=Path)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    files = generate(history(args.repository))
    save(files, args.directory, args.mode == "verify")
    print(files["summary.json"].decode("ascii"), end="")


if __name__ == "__main__":
    main()
