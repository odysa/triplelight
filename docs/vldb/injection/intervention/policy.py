"""Use only authenticated prior answers and earlier commands. Never expose failures to the hint engine."""
from collections import Counter
from dataclasses import dataclass

from .. import bounds, factor_forms, projection_report
from ..hydration import account, anchors, binding, conservation
from ...cardinality import volume_checked, volume_comparison, volume_io
from ...cardinality.capture import canonical
from audit_pack import parse, require, same
from prepare import digest

EARLIER = volume_io.EVIDENCE.parent / "wd-product-probes/hydration"
TARGET = "cc90eb5b09eb736aa389ce253ccea517e0d023d3"


def commands(rows):
    return [dict(phase=r["phase"], key=r["key"]) for r in rows]


def replay(rows, hints):
    """The intervention reissues the exact failure check for each observed timeout."""
    result = []
    for row, hint in zip(rows, hints, strict=True):
        status = row["status"]
        stop = row["checks"] if status == "timeout" else -1 if status == "window" else 0
        require(not hint or status == "count" and row["rows"] > 0, "ineligible replacement")
        result.append(dict(key=row["key"], phase=row["phase"], stop=stop, hints=hint,
                           state=row["state"]))
    return result


def fresh(rows, hints):
    return [dict(key=row["key"], phase="live", hints=hint)
            for row, hint in zip(rows, hints, strict=True) if hint]


@dataclass
class Proposal:
    hints: list
    claims: dict
    assignment: str

    def summary(self):
        totals = Counter()
        for item in self.claims.values():
            totals.update(queries=1, lower=item["lower"], upper=item["upper"], exact=item["exact"])
        return dict(forecasts=self.assignment, digest=digest(canonical(self.claims)),
                    totals=dict(totals), kinds=Counter(r["kind"] for r in self.claims.values()))


@dataclass
class Model:
    registration: dict
    graph: dict
    forms: dict
    prior: dict
    historical: list
    plans: dict
    heads: dict

    def forecast(self, rows):
        require(commands(rows) == commands(self.historical), "different historical attempt order")
        seen, decisions, claims, chosen = set(), [], {}, []
        iterator = account.forecasts(self.forms, self.prior, self.registration, self.plans, rows)
        for i, (row, method, expected, hints) in enumerate(iterator):
            key = row["key"]
            decisions.append((method, expected, hints))
            heads = self.heads[key]
            first = anchors.first(heads, seen)
            if row["status"] == "count":
                require(expected is None or expected == row["rows"], "forecast disagreement")
            if row["status"] != "count" or method == "control" or not row["rows"] or not any(hints):
                chosen.append(())
                continue
            kind = "full" if all(hints) else "earlier_partial" if expected is not None else "new_partial"
            account.claim(self.plans[key], hints, row)
            proof = conservation.invert(row, self.plans[key], hints, heads, first)
            claims[str(i)] = dict(kind=kind, **proof)
            chosen.append(hints)
        return Proposal(chosen, claims, digest(canonical(decisions)))

    def earlier(self):
        """The live study is selected on the old trace and never on the control assessment."""
        selected = self.forecast(self.historical)
        prior = parse((EARLIER / "conservation.json").read_bytes())["scenarios"]["prior"]
        for key, value in selected.summary()["totals"].items():
            require(value == prior["totals"][key], "old intervals changed")
        calls = fresh(self.historical, selected.hints)
        require(len({c["key"] for c in calls}) == len(calls) == 58, "changed live roster")
        return calls, selected.summary()


def model(source, record, streams, metadata):
    earlier = parse((EARLIER / "first-use.json").read_bytes())
    require(same(metadata, earlier["binding"]), "changed Java seed outlines")
    layout, positions = streams
    require(digest(layout) == metadata["private_sha256"]
            and digest(positions) == metadata["layout_sha256"], "layout changed")
    cases, syntax = bounds.corpus(source)
    require(same(syntax, earlier["syntax"]), "changed source corpus")
    forms, shapes = factor_forms.compile_all(cases)
    plans, _ = binding.parse(layout, record, cases, forms, shapes)
    roots, _ = anchors.parse(positions, record, cases, plans)
    prior = projection_report.evidence()[0]["diagnostic"]
    require(len(plans) == 413 and len(prior) == 2003, "changed selection universe")
    receipt, old = volume_comparison.collect(volume_io.EVIDENCE, record)
    require(len(old) == 558 and len(record["roster"]) == 481, "changed historical schedule")
    return Model(record, receipt["graph"], forms, prior, old, plans, roots)


def checked():
    return volume_checked.verify(volume_io.EVIDENCE)[0]
