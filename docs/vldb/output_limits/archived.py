"""Audit older independent references and redacted snapshot lower bounds, keeping their provenances separate."""

from dataclasses import dataclass
import gzip

from ..rescore import RESULTS
from . import bridge, costs, reference, report
from audit_pack import encoded, parse, require
import corpus_memory as memory
from prepare import digest

PACKS = RESULTS / "crj-corpus"
MEMORY = "a67d737407528d43c6cebd5d597bd09796bee21684acd4b7f2b2ec6a6ad701dc"


@dataclass(frozen=True)
class Witness:
    lower: int
    exact: bool
    method: str

    def consistent(self, count):
        return count == self.lower if self.exact else count >= self.lower


def read_probes():
    folder = PACKS / "memory"
    raw = gzip.decompress((folder / "proofs.json.gz").read_bytes())
    ledger = parse(raw)
    require(raw == encoded(ledger), "changed prefix proof")
    table = memory.analyze(PACKS, ledger)
    require(encoded(table) == (folder / "summary.json").read_bytes() and digest(encoded(table)) == MEMORY,
            "memory assessment changed")
    domain, independent = memory.references()
    motif = table["motif_ablation"]["256"]["lower"]
    probes = {}
    for key, record in ledger["proofs"].items():
        factor = record["bounded"]
        bound = memory.bounds.lower(factor)
        if record["shape"]["identity"]:
            bound = max(bound, domain)
        if key == memory.MOTIF:
            bound = max(bound, motif)
        probes[key] = Witness(bound, factor["exact"], "refusal")
    excess = {key for key, witness in probes.items() if witness.lower > costs.ROWS}
    supplements = {k for k, ref in table["references"].items() if ref["rows"] > costs.ROWS}
    require(excess | supplements == {k for k, v in table["labels"].items() if v in memory.OVER},
            "refusal annotations disagree")
    for key, factor in ledger["controls"].items():
        require(key not in probes, "overlapping controls")
        probes[key] = Witness(memory.bounds.lower(factor), factor["exact"], "control")
    return independent, probes, dict(summary=MEMORY, source=digest(raw), controls=len(ledger["controls"]),
                                     refusals=len(ledger["proofs"]), prior_over=len(excess | supplements))


@dataclass(frozen=True)
class Sources:
    keys: list
    batches: dict
    thresholds: set
    blanks: set
    baseline: dict
    probes: dict
    evidence: dict


def inputs(checkout):
    cases, _, batches, lower, _ = report.inputs(checkout)
    keys = [c.key for c in cases]
    prior, _ = reference.reconcile(keys, batches, lower)
    merged, overlap = bridge.transfer(checkout, cases, prior, lower)
    baseline, _ = reference.reconcile(keys, batches, merged)
    independent, probes, evidence = read_probes()
    evidence["threshold_transfer"] = overlap
    blanks = set(batches["jena_blank"]) | set(batches["blank_526"])
    blanks.update(k for k, v in independent.items() if v["kind"] == "blank_nodes")
    batches["earlier_path"] = {k: row["rows"] for k, row in independent.items()}
    return Sources(keys, batches, merged, blanks, baseline, probes, evidence)
