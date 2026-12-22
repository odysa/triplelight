"""Process the recorded requests in order and keep every failed attempt charged."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import bounds, factor_forms, factor_products, product_ledger, product_probes, product_space
from . import projection_comparison, projection_report
from ..cardinality import volume_checked, volume_comparison, volume_io
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest


class Ledger:
    """Consult shapes and previously disclosed lengths before opening a response."""

    def __init__(self, forms, prior, roster, controls):
        self.controls = set(controls)
        self.active = {}
        self.history = {}
        self.group = {}
        self.weight = {}
        products = {}
        for key in sorted(set(prior) | set(roster)):
            form = forms.get(key)
            if not form or len(form) != 1:
                continue
            (term, weight), = form.items()
            if term:
                products[key] = term
                self.weight[key] = weight
        for group in product_space.groups(products):
            if roster.isdisjoint(group):
                continue
            player = product_probes.State(group)
            self.history[player] = {}
            for key in group:
                self.group[key] = player
                if key in prior:
                    self.record(key, prior[key])
            player.choices(order=True)
        self.products = products

    def record(self, key, value):
        quotient, remainder = divmod(value, self.weight[key])
        require(remainder == 0, "invalid multiplicity")
        player = self.group[key]
        player.observe(key, quotient)
        self.history[player][key] = quotient
        self.active[key] = value

    def decide(self, key):
        if key in self.controls:
            return "control", None
        if key not in self.group:
            return "outside", None
        if key in self.active:
            return "known", self.active[key]
        player = self.group[key]
        if key in player.pending:
            return "probe", None
        history = self.history[player]
        relevant = {k: self.products[k] for k in history.keys() | {key}}
        answer = product_probes.recover(relevant, history)
        return "derived", answer[key] * self.weight[key]

    def accept(self, key, value):
        if key in self.active:
            require(self.active[key] == value, "earlier length changed")
        if key in self.group and key in self.group[key].pending:
            self.record(key, value)
            self.group[key].choices(order=True)


def debit(attempt):
    stats = attempt["metrics"]
    return 1 + stats["visits"] + stats["searches"]


def replay(forms, prior, roster, controls, attempts, external):
    book = Ledger(forms, prior, roster, controls)
    statuses, charges, phases = Counter(), Counter(), Counter()
    paid = skipped = 0
    answers, pending = {}, {}
    transcript = []
    for attempt in attempts:
        key = attempt["key"]
        decision, prediction = book.decide(key)
        transcript.append((key, decision, prediction))
        success = attempt["status"] == "count"
        disposition = decision + ("/count" if success else "/failure")
        statuses[disposition] += 1
        charges[disposition] += debit(attempt)
        phases[attempt["phase"] + "/" + disposition] += 1
        if success:
            value = attempt["rows"]
            require(prediction is None or prediction == value, "wrong prediction")
            require(key not in answers, "duplicate answer")
            answers[key] = value
            if prediction is None:
                book.accept(key, value)
        elif prediction is not None:
            require(pending.setdefault(key, prediction) == prediction, "repeated estimate changed")
        if success and prediction is not None:
            skipped += debit(attempt)
        else:
            paid += debit(attempt)
    require(paid + skipped == sum(map(debit, attempts)), "lost attempt")
    checked = Counter()
    for key, guess in pending.items():
        references = {"later_count": answers} | external
        present = [tag for tag, data in references.items() if key in data]
        require(all(references[tag][key] == guess for tag in present), "disputed estimate")
        checked[present[0] if present else "unconfirmed"] += 1
    return dict(paid=paid, spared=skipped, answers=len(answers), labels=statuses, debit=charges,
                failures_by_key=checked, guesses_sha256=digest(canonical(pending)),
                by_phase=phases, decision_sha256=digest(canonical(transcript)))


def attribution(forms, prior, controls, attempts):
    """Recompute the initial conditional score with all non-count attempts fixed."""
    measured = {e["key"]: e["rows"] for e in attempts if e["status"] == "count"}
    success = {e["key"]: debit(e) for e in attempts if e["status"] == "count"}
    failed = [e for e in attempts if e["status"] != "count"]
    lost = sum(map(debit, failed))
    prior_failed = [e for e in failed if e["key"] in prior and e["key"] not in measured]
    rows = product_ledger.conditional(forms, prior, controls, measured, success)
    fixed = rows["mandatory_debit"] + lost
    return dict(failed_attempts=len(failed), failed_debit=lost, earlier_failed_keys=len(
                {e["key"] for e in prior_failed}), earlier_failed_debit=sum(map(debit, prior_failed)),
                successful_debit=sum(success.values()), fixed_successes=rows["preserved"],
                earlier_successes=rows["reused_prior"], fixed_debit=fixed,
                revised={k: v["total_debit"] + lost for k, v in rows["stages"].items()})


def panel(source):
    cases, syntax = bounds.corpus(source)
    prior = projection_report.evidence()[0]["diagnostic"]
    record, _, _ = volume_checked.verify(volume_io.EVIDENCE)
    _, attempts = volume_comparison.collect(volume_io.EVIDENCE, record)
    controls = record["controls"]
    roster = set(record["roster"])
    checks = dict(earlier=prior, projections=projection_comparison.counts(source),
                  products=factor_products.counts(source))
    result = {}
    for tag, simplify in [("raw", False), ("simplified", True)]:
        forms, _ = factor_forms.compile_all(cases, simplify=simplify)
        result[tag] = dict(
            from_scratch=replay(forms, {}, roster, controls, attempts, checks),
            with_prior=replay(forms, prior, roster, controls, attempts, checks),
            conditioned=attribution(forms, prior, controls, attempts))
    return dict(syntax_sha256=syntax, capture=volume_checked.RECEIPT, stages=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    print(json.dumps(panel(parser.parse_args().source), indent=2, sort_keys=True))
