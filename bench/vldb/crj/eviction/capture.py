"""Private bounded WDBench certificates from the pinned prefix reader and traces.

Only aggregate receipts go to stdout. The two endpoint IDs never leave the
private archive. Each staircase is exact for allocations of total size at
most the header cap, with larger axis values deliberately censored.
"""
import argparse
from contextlib import ExitStack
import gzip
import hashlib
import json
import os
from pathlib import Path
import re

from ..oracle.cut import Certificate, FREE
from ..oracle.graph import Cursor, identifier, meetings
from ..prefixes.capture import LARGE, MANIFEST, POLICIES, cohort, reference
from ..prefixes.disk import open_relation
from ..prefixes.measure import demand_identity


CAP = 512
PREFIXES = Path(__file__).resolve().parents[3] / "results/crj-prefixes"


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode() + b"\n"


class _Audit:
    def __init__(self, root, edges):
        self.root = root
        self.cursor = Cursor(root, edges)
        self.arrivals = {}

    def step(self):
        vertex = self.cursor.step()
        if vertex is not None:
            self.arrivals.setdefault(vertex, self.cursor.length)
        return vertex

    def finish(self, cap):
        while self.cursor.length < cap and not self.cursor.done:
            self.step()
        self.done = self.cursor.done
        self.length = self.cursor.length
        del self.cursor
        return self.length

    def axis(self, vertex, truth, cap):
        if vertex in self.arrivals:
            if not truth:
                raise ValueError("unexpected discovery")
            return self.arrivals[vertex]
        if self.done:
            if truth:
                raise ValueError("unexpected exhaustion")
            return self.length
        return cap + 1


def _inspect(graph, trace, cap):
    """Reproduce every captured event in scope, then complete the bounded axes."""
    views = dict(zip("fr", graph.orient(trace["inverse"])))
    profiles = {}

    def ensure(side, root):
        key = side, root
        if key not in profiles:
            profiles[key] = _Audit(root, views[side])
        return profiles[key]

    checked = 0
    for _, _, _, side, root, index, item, done in trace.pop("events"):
        if index > cap:
            continue
        profile = ensure(side, root)
        event = profile.step()
        if (event, profile.cursor.length, profile.cursor.done) != (item, index, done):
            raise ValueError("independent bounded event replay failed")
        checked += 1

    decisions = trace.pop("decisions")
    answers = {(s, t): value for _, s, t, _, value in decisions}
    if len(answers) != len(decisions) or not all(type(v) is bool for v in answers.values()):
        raise ValueError("duplicate or ambiguous decisions")
    del decisions
    rows = [tuple(p) for p in trace.pop("pairs")]
    if set(answers) != set(rows) or len(rows) != len(set(rows)):
        raise ValueError("ordered verdicts differ from demand keys")
    free = {(s, t): value for s, t, value in trace["zero"]}
    if not free.keys() <= answers.keys():
        raise ValueError("zero-cost verdict outside demand")
    for s, t in rows:
        if (s, t) in free:
            if graph.free(s, t, trace["plus"]) != free[s, t] or answers[s, t] != free[s, t]:
                raise ValueError("zero-cost verdict differs")
            continue
        ensure("f", s)
        ensure("r", t)
    loaded = sum(profile.finish(cap) for profile in profiles.values())

    def records():
        for s, t in rows:
            truth = answers[s, t]
            if (s, t) in free:
                yield s, t, truth, FREE, FREE
                continue
            f, r = profiles["f", s], profiles["r", t]
            a = f.axis(t, truth, cap)
            b = r.axis(s, truth, cap)
            direct = Certificate.witnesses(a, b)
            if not truth:
                if not f.arrivals.keys().isdisjoint(r.arrivals):
                    raise ValueError("intersection contradicts a recorded negative")
                joined = direct
            else:
                if len(f.arrivals) <= len(r.arrivals):
                    points = meetings(f, r)
                else:
                    points = ((x, y) for y, x in meetings(r, f))
                joined = Certificate.witnesses(a, b, ((x, y) for x, y in points if x + y <= cap))
            yield s, t, truth, direct, joined

    return records(), {"events_replayed": checked, "events_inspected": loaded}


def _file(root, header):
    return root / f"{header['strategy']}-{header['id'].split('/')[1]}.jsonl.gz"


def _write(root, headers, records):
    results = []
    with ExitStack() as stack:
        outputs, digests = [], []
        for row in headers:
            raw = stack.enter_context(_file(root, row).open("xb"))
            out = stack.enter_context(gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                                                    mtime=0, compresslevel=3))
            out.write(_json(row))
            outputs.append(out)
            digests.append(hashlib.sha256())
        count = 0
        for s, t, truth, *certs in records:
            for out, digest, cert in zip(outputs, digests, certs, strict=True):
                data = _json([s, t, truth, cert.points])
                digest.update(data)
                out.write(data)
            count += 1
        for header, digest in zip(headers, digests):
            if count != header["pairs"]:
                raise ValueError("truncated capture")
            results.append(dict(header, profile_sha256=digest.hexdigest()))
    return results


def read(path):
    """Decode a local private archive, including the reproducible body digest."""
    rows, certs, truth = [], {}, []
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as stream:
        header = json.loads(stream.readline())
        cap = header["capacity"]
        for line in stream:
            digest.update(line)
            s, t, value, points = json.loads(line)
            pair = identifier(s), identifier(t)
            if type(value) is not bool or pair in certs:
                raise ValueError("invalid private case")
            cert = Certificate(tuple(map(tuple, points)))
            if cert.points[-1][0] > cap + 1 or cert.points[0][1] > cap + 1:
                raise ValueError("unclipped certificate")
            certs[pair] = cert
            rows.append(pair)
            truth.append(value)
    if len(rows) != header["pairs"]:
        raise ValueError("wrong private case size")
    return dict(header, profile_sha256=digest.hexdigest()), rows, certs, truth


def receipts(build):
    meta, *samples = map(json.loads, (PREFIXES / f"{build}.jsonl").read_text().splitlines())
    index = {(r["id"], r["strategy"]): r for r in samples if r.get("trace_sha256")}
    return meta, index


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def capture(build, args):
    meta, index = receipts(build)
    if _digest(args.reader) != meta["reader_sha256"] or meta["manifest"] != MANIFEST:
        raise ValueError("wrong reader or source manifest")
    ref = reference()
    cases = cohort(args.source, args.store, build)
    trace_root = getattr(args, build)
    with ExitStack() as stack:
        handles = [stack.enter_context((trace_root / f"{p}.trace").open("rb")) for p in POLICIES]
        for case in cases:
            if build == "original" and case.key == LARGE:
                continue
            headers = []
            # Decode the meeting trace first so only one full stream is live.
            paired = []
            for arm, handle in reversed(list(zip(POLICIES, handles, strict=True))):
                receipt = index[case.key, arm]
                raw = handle.readline(128 * 1024**2)
                if hashlib.sha256(raw).hexdigest() != receipt["trace_sha256"]:
                    raise ValueError("trace differs from archived digest")
                trace = json.loads(raw)
                del raw
                if trace["strategy"] != arm or receipt["demand_sha256"] != demand_identity(trace):
                    raise ValueError("strategy or demand order changed")
                if receipt["typed"] != ref["answers"][case.key]:
                    raise ValueError("independent answer changed")
                answers = {(s, t): value for _, s, t, _, value in trace["decisions"]}
                if len(answers) != len(trace["decisions"]) or len(answers) != receipt["pairs"]:
                    raise ValueError("decision count mismatch")
                values = bytes(answers[s, t] for s, t in trace["pairs"])
                paired.append((receipt["demand_sha256"], values))
                if arm == "meeting":
                    del trace
                del answers
                headers.append({k: receipt[k] for k in
                                ("id", "strategy", "trace_sha256", "demand_sha256", "pairs")})
            if paired[0] != paired[1]:
                raise ValueError("the two paths disagree on ordered demand or verdicts")
            headers.reverse()

            ((iri, op),) = set(re.findall(rb"<([^<>]+/(?:P279|P361))>\)([+*])", case.query))
            if trace["plus"] != (op == b"+") or trace["inverse"] or not trace["predicate_known"]:
                raise ValueError("wrong path orientation")
            with open_relation(args.reader, args.store, ref["expected_triples"], iri.decode()) as graph:
                records, detail = _inspect(graph, trace, CAP)
                for row in headers:
                    row.update(detail, capacity=CAP, build=build, pages=graph.pages)
                result = _write(args.private, headers, records)
            for receipt in result:
                print(json.dumps(receipt, sort_keys=True), flush=True)
        if any(file.read(1) for file in handles):
            raise ValueError("extra private trace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("source", "store", "reader", "original", "expanded", "private"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.private.mkdir(mode=0o700)
    for build in ("original", "expanded"):
        capture(build, args)


if __name__ == "__main__":
    main()
