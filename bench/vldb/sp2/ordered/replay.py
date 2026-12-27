"""Replay a pinned grouped Q4 index and its redacted request ledgers."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
import io
from hashlib import sha256
from itertools import groupby, permutations
import json
import math
from pathlib import Path
import re
from statistics import median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from answers import unique
from group_counts import GROUPS, GRAPHS, VARIANTS
from prepare import require

HERE = Path(__file__).resolve().parent

MODES = ("ids", "owned", "http")
TREATMENTS = {
    "paired": ("fixed", "off", "sparse", "mirror"),
    "scalar": ("main", "fixed", "off", "sparse"),
    "cost": ("direct", "sparse", "replay", "dense", "mirror"),
    "peer": ("fixed", "oxigraph", "sparse", "mirror"),
}
BASELINES = {"paired": ("fixed", "off", "sparse"), "scalar": ("fixed", "off"),
             "cost": ("direct", "sparse", "replay"), "peer": ("fixed", "oxigraph")}
STATUSES = {"ok", "timeout", "route", "wrong", "error", "http_error", "absent"}


def jobs(study, scale):
    """One process per treatment per block. Every process sees two sweeps."""
    arms = TREATMENTS[study]
    modes = ("http",) if study == "peer" else MODES
    cases = ("bag", "keys") if study == "scalar" else ("mixed", "partners")
    questions = [f"{g}-{v}" for g in GROUPS for v in cases]
    k = len(arms)
    pattern = [0] + [((i + 1) // 2) * (1 if i % 2 else -1) for i in range(1, k)]
    for j, mode in enumerate(modes):
        for block in range(k * (1 + k % 2)):
            direction = 1 if block < k else -1
            at = (j + block) % len(questions)
            order = (questions[at:] + questions[:at])[::direction]
            for position in pattern[::direction]:
                arm = arms[(block + position) % k]
                yield dict(scale=str(scale), mode=mode, block=block, treatment=arm, queries=order)


def balanced(roster):
    for _, panel in groupby(roster, key=lambda r: (r["scale"], r["mode"])):
        groups = [[row["treatment"] for row in block] for _, block in groupby(panel, key=lambda r: r["block"])]
        arms = set(groups[0])
        repeats = 1 + len(arms) % 2
        require(len(groups) == repeats * len(arms), "missing or extra block")
        require(all(len(block) == len(arms) and set(block) == arms for block in groups), "unbalanced block")
        positions = zip(*groups, strict=True)
        require(all(Counter(order) == dict.fromkeys(arms, repeats) for order in positions), "slot imbalance")
        transitions = Counter((a, b) for block in groups for a, b in zip(block, block[1:]))
        require(transitions == dict.fromkeys(permutations(arms, 2), repeats), "carryover imbalance")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def frames(path, pin):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == pin, "changed archive")
    with gzip.GzipFile(fileobj=io.BytesIO(raw), mode="rb") as stream:
        for line in stream:
            item = json.loads(line, object_pairs_hook=unique)
            require(canonical(item) + b"\n" == line, "noncanonical frame")
            yield item


def positive(v):
    return type(v) is int and v > 0


def fields(row, names):
    require(type(row) is dict and row.keys() == set(names.split()), "unexpected fields")


def fingerprint(value, length=64):
    return isinstance(value, str) and len(value) == length and re.fullmatch("[0-9a-f]+", value) is not None


def check_frame(record, job, answer, outputs):
    """Bind each successful call to a typed summary. Raw answers stay with the producer."""
    fields(record, "job label wall_ns rss_bytes calls")
    require(canonical(record["job"]) == canonical(job), "unexpected assignment")
    rss = record["rss_bytes"]
    require(positive(record["wall_ns"]) and (positive(rss) or rss is None), "process measurements")
    replies = record["calls"]
    require(type(replies) is list and len(replies) == 2 * len(job["queries"]), "missing response slot")
    elapsed, label = 0, "ok"
    http = job["mode"] == "http"
    for i, row in enumerate(replies):
        fields(row, "id sweep status correct ns bytes rows body code drop")
        sweep, slot = divmod(i, len(job["queries"]))
        name = job["queries"][slot]
        require(row["id"] == name and type(row["sweep"]) is int and row["sweep"] == sweep, "schedule")
        status, body, code = row["status"], row["body"], row["code"]
        require(isinstance(status, str) and status in STATUSES, "response status")
        require(row["correct"] is None or type(row["correct"]) is bool, "correctness flag")
        for field in ("ns", "drop", "bytes", "rows"):
            v = row[field]
            require(v is None or (type(v) is int and v >= 0), "invalid " + field)
        require(body is None or fingerprint(body), "body digest")
        require(code is None or (http and type(code) is int and 100 <= code <= 599), "HTTP status")
        require(not http or row["drop"] is None, "HTTP drop time")
        elapsed += (row["ns"] or 0) + (row["drop"] or 0)
        if status != "ok":
            label = status  # The producer retains the last non-success.
            if status == "absent":
                require(all(row[k] is None for k in ("ns", "bytes", "rows", "body", "code", "drop"))
                        and not row["correct"], "absent response has data")
            if status == "wrong":
                require(row["correct"] is False, "inconsistent wrong answer")
            continue
        require(positive(row["ns"]) and positive(row["bytes"]) and row["bytes"] <= 64 << 20, "response size or time")
        require(row["correct"] is True and row["rows"] == answer[name]["rows"], "unconfirmed response")
        expected = dict(bytes=row["bytes"], **answer[name])
        require(body in outputs and canonical(outputs[body]) == canonical(expected), "typed body link")
        require(code == 200 if http else row["drop"] is not None, "incomplete timer or HTTP status")
    require(record["label"] == label and (label != "ok" or positive(rss)), "inconsistent process status")
    require(elapsed <= record["wall_ns"], "serial calls exceed process window")


def quantile(times, percent):
    if not times:
        return None
    return sorted(times)[math.ceil(len(times) * percent / 100) - 1]


def service(rows):
    states = Counter(row["status"] for row in rows)
    times = [row["ns"] for row in rows if row["status"] == "ok"]
    return dict(issued=len(rows) - states["absent"], **{k: states[k] for k in sorted(STATUSES)},
                **{f"p{q}_ns": quantile(times, q) for q in (50, 95, 99, 100)},
                service_ns=sum(times), qps=round(len(times) * 1e9 / sum(times), 3) if times else None)


def paired(left, right):
    require(left.keys() == right.keys(), "mismatched slots")
    ok_x = {k for k, row in left.items() if row["status"] == "ok"}
    ok_y = {k for k, row in right.items() if row["status"] == "ok"}
    keys = sorted(ok_x & ok_y)
    cells = defaultdict(list)
    for k in keys:
        cells[k[0]].append((left[k]["ns"], right[k]["ns"]))
    out = dict(assigned=len(left), shared=len(keys), base_only=len(ok_x - ok_y), other_only=len(ok_y - ok_x),
               neither=len(left.keys() - ok_x - ok_y))
    if not keys:
        return out
    x = [left[k]["ns"] for k in keys]
    y = [right[k]["ns"] for k in keys]
    by_block = [sum(a for a, _ in vs) / sum(b for _, b in vs) for vs in cells.values()]
    out.update(base_ns=sum(x), other_ns=sum(y), ratio=round(sum(x) / sum(y), 6),
               median=round(median(by_block), 6), low=round(min(by_block), 6), high=round(max(by_block), 6),
               better_blocks=sum(v > 1 for v in by_block), worse_blocks=sum(v < 1 for v in by_block),
               ties=sum(v == 1 for v in by_block), slower=sum(a < b for a, b in zip(x, y)),
               max_loss_ns=max(b - a for a, b in zip(x, y)),
               max_other_over_base=round(max(b / a for a, b in zip(x, y)), 6))
    return out


def summarize(study, scale, records):
    """Retain per-process costs and the full denominator in each stratum."""
    for mode, batch in groupby(records, key=lambda r: r["job"]["mode"]):
        cells = defaultdict(dict)
        by_arm = defaultdict(list)
        for process in batch:
            job = process["job"]
            arm = job["treatment"]
            by_arm[arm].append(process)
            for call in process["calls"]:
                row = cells[call["sweep"], arm]
                key = (job["block"], call["id"])
                require(key not in row, "repeated response")
                row[key] = call
        fields = dict(study=study, scale=scale, mode=mode)
        for arm in TREATMENTS[study]:
            workers = by_arm[arm]
            memory = [p["rss_bytes"] for p in workers if p["rss_bytes"] is not None]
            wall = sum(p["wall_ns"] for p in workers)
            successes = sum(c["status"] == "ok" for p in workers for c in p["calls"])
            yield "process", dict(**fields, arm=arm, processes=len(workers), ok=sum(p["label"] == "ok" for p in workers),
                                  rss_samples=len(memory), maxrss_bytes=max(memory, default=None),
                                  medianrss_bytes=median(memory) if memory else None,
                                  process_ns=wall, completions_per_second=round(successes * 1e9 / wall, 3))
            for t, sweep in enumerate(("first", "repeat")):
                group = dict(**fields, sweep=sweep, arm=arm)
                right = cells[t, arm]
                row = service(list(right.values()))
                if row["ok"] < len(right):
                    # Producers can label all slots timeout after one process stalls.
                    row.update(issued=None, assigned=len(right))
                yield "service", dict(**group, **row)
                for ref in BASELINES[study]:
                    if ref == arm:
                        continue
                    left = cells[t, ref]
                    yield "paired", dict(**group, base=ref, **paired(left, right))
                    for q in sorted({k[1] for k in left}):
                        a = {k: v for k, v in left.items() if k[1] == q}
                        b = {k: v for k, v in right.items() if k[1] == q}
                        yield "tails", dict(**group, base=ref, query=q, **paired(a, b))


def check_panel(panel):
    require(type(panel) is dict and type(panel.get("study")) is str, "missing study")
    study, scale = panel["study"], panel.get("scale")
    require(type(scale) is int and scale in GRAPHS and study in TREATMENTS, "unknown panel")
    extra = {"scalar": " earlier", "peer": " peer"}.get(study, "")
    fields(panel, "study scale sha256 driver nt plan audit seal schedule candidate base reference bodies" + extra)
    require(panel["nt"] == GRAPHS[scale], "graph hash")
    for field in ("plan", "seal", "audit", "driver", "schedule", "sha256"):
        require(fingerprint(panel[field]), "invalid " + field)
    roles = ("base", "candidate", "earlier") if study == "scalar" else ("base", "candidate")
    for role in roles:
        reg = panel[role]
        fields(reg, "revision manifest tools")
        fields(reg["tools"], "triplelight examples/embedded_bench")
        require(fingerprint(reg["revision"], 40) and fingerprint(reg["manifest"])
                and all(map(fingerprint, reg["tools"].values())), "release identity")
    if study == "peer":
        require(type(panel["peer"]) is dict and panel["peer"], "missing peer identity")
    refs = panel["reference"]
    require(type(refs) is dict and refs.keys() == {f"{g}-{v}" for g in GROUPS for v in VARIANTS}, "reference set")
    for ref in refs.values():
        fields(ref, "rows digest")
        require(positive(ref["rows"]) and fingerprint(ref["digest"]), "reference shape")
    require(len({r["digest"] for r in refs.values()}) == len(refs), "reused projection digest")
    for g in GROUPS:
        require(len({refs[f"{g}-{v}"]["rows"] for v in VARIANTS}) == 1, "different group counts")
    require(type(panel["bodies"]) is dict, "body index")


def validate(panel, root):
    study, scale = panel["study"], panel["scale"]
    roster = list(jobs(study, scale))
    balanced(roster)
    require(sha256(canonical(roster)).hexdigest() == panel["schedule"], "changed schedule")
    source = frames(root / f"{study}-{scale}.jsonl.gz", panel["sha256"])
    outcomes = []
    for job, record in zip(roster, source, strict=True):
        check_frame(record, job, panel["reference"], panel["bodies"])
        outcomes.append(record)
    bodies = {c["body"] for p in outcomes for c in p["calls"] if c["status"] == "ok"}
    require(bodies == panel["bodies"].keys(), "orphan body record")
    return outcomes


def replay(root, index_sha256):
    raw = (root / "index.json").read_bytes()
    require(sha256(raw).hexdigest() == index_sha256, "index digest mismatch")
    index = json.loads(raw, object_pairs_hook=unique)
    fields(index, "host panels")
    require(canonical(index) + b"\n" == raw, "noncanonical index")
    require(fingerprint(index["host"]) and type(index["panels"]) is list, "index identity")
    seen, shared, receipts = set(), {}, defaultdict(list)
    for panel in index["panels"]:
        check_panel(panel)
        study, scale = panel["study"], panel["scale"]
        key = study, scale
        require(key not in seen, "duplicate panel")
        seen.add(key)
        for field in ("base", "candidate", "earlier", "peer", "reference", "driver"):
            if field in panel:
                scope = {"reference": scale, "driver": study}.get(field)
                value = canonical(panel[field])
                require(shared.setdefault((field, scope), value) == value, "incompatible " + field)
        records = validate(panel, root)
        for body, summary in panel["bodies"].items():
            require(shared.setdefault(("body", body), summary) == summary, "conflicting body summary")
        for table, row in summarize(study, scale, records):
            receipts[table].append(row)
    require(all(("paired", scale) in seen for scale in GRAPHS), "missing paired comparison")
    require({p.name for p in root.glob("*.jsonl.gz")} == {f"{s}-{n}.jsonl.gz" for s, n in seen}, "archive roster")
    return receipts


def render(rows):
    f = io.StringIO()
    cols = list(dict.fromkeys(field for row in rows for field in row))
    writer = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return f.getvalue().encode()


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    import authority
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sha256", required=True, help="external SHA-256 of index.json")
    parser.add_argument("--policy-sha256", required=True, help="external SHA-256 of controls.json")
    parser.add_argument("--release-sha256", required=True, help="external SHA-256 of release.json")
    args = parser.parse_args()
    directory = args.directory
    index = authority.pinned(directory / "index.json", args.sha256)
    policy = authority.pinned(HERE / "controls.json", args.policy_sha256)
    release = authority.pinned(directory / "release.json", args.release_sha256)
    authority.authorize(index, policy, release, jobs)
    tables = replay(directory, args.sha256)
    for name, content in tables.items():
        require((directory / (name + ".tsv")).read_bytes() == render(content), f"{name} mismatch")
    rows = tables["service"]
    total = sum(row[k] for row in rows for k in STATUSES)
    print(release["scope"], len(tables["process"]), "process strata", total, "assigned",
          sum(row["ok"] for row in rows), "typed summary links")
