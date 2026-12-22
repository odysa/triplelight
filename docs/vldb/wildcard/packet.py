"""Prepare a deterministic, anonymous sequence of subject-local SELECTs."""

from collections import Counter
from dataclasses import dataclass

from . import model
from ..cardinality import acquire
from ..output_limits import report, subject_union
from factor_diagnostic import encoded
from factor_scope import MANIFEST, digest, parse, require


@dataclass(frozen=True)
class Lane:
    key: str
    masks: tuple
    tails: tuple

    def measure(self, counts):
        return model.interval([counts[i] for i in self.masks], [[counts[i] for i in group] for group in self.tails])


@dataclass(frozen=True)
class Packet:
    entries: list
    queries: list
    checks: dict

    def payload(self):
        require(all(b"\n" not in q and b"\r" not in q for q in self.queries))
        return b"".join(q + b"\n" for q in self.queries)

    def descriptor(self):
        schedule = [(j.key, j.masks, j.tails) for j in self.entries]
        profile = Counter((len(j.tails), max(map(len, j.tails))) for j in self.entries)
        return dict(manifest=MANIFEST, original=2658, family=498, admitted=len(self.entries),
                    widths=sorted([n, d + 1, count] for (n, d), count in profile.items()),
                    probes=len(self.queries), masks=sum(len(j.masks) for j in self.entries),
                    predicates=len({i for j in self.entries for t in j.tails for i in t}),
                    controls=len(self.checks), pattern=digest(encoded(schedule)),
                    expected=digest(encoded(sorted(self.checks.items()))), sequence=digest(self.payload()))

    def checked(self, rows):
        require(len(rows) == len(self.queries))
        model.counts(rows)
        require(all(rows[i] == n for i, n in self.checks.items()))
        return {e.key: e.measure(rows) for e in self.entries}


def assemble(eligible, controls, postings):
    rows, entries, checks, suffix = [], [], {}, {}
    for name, source in eligible:
        masks = []
        for query in source.probes():
            masks.append(len(rows))
            rows.append(query)
        tails = []
        for steps in source.totals():
            ids = []
            for query in steps:
                if query not in suffix:
                    suffix[query] = len(rows)
                    if query in postings:
                        checks[len(rows)] = postings[query]
                    rows.append(query)
                ids.append(suffix[query])
            tails.append(tuple(ids))
        entries.append(Lane(name, tuple(masks), tuple(tails)))
    for query, n in controls:
        checks[len(rows)] = n
        rows.append(query)
    return Packet(entries, rows, checks)


def inputs(checkout):
    family = list(model.cases(checkout))
    chosen = [(c.key, source) for c, source in family if source is not None]
    require(len(family) == 498 and len(chosen) == 73)
    cases, bags, *_ = report.inputs(checkout)
    by_key = {c.key: c for c in cases}
    direct = acquire.registration()
    historical = subject_union.register()
    controls = []
    for k in direct["controls"]:
        if direct["shapes"][k][0] == "stars":
            require(historical[k] == bags[k][1][0])
            controls.append((by_key[k].query, historical[k]))
    require(len(controls) == 6)
    postings = {}
    for case in cases:
        if case.category != "single_bgps":
            continue
        atoms, arms = parse(case.query)
        require(len(atoms) == 1 and not arms)
        ((s, p, o),) = atoms
        if all(map(model.variable, (s, o))) and s != o and not model.variable(p):
            query = model.select([(b"?x1", p, b"?x2")], [])
            require(query not in postings)
            postings[query] = historical[case.key]
    require(len(postings) == 64)
    packet = assemble(chosen, controls, postings)
    require(len(packet.queries) == 184)
    return packet
