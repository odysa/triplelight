"""Pinned independent exact lengths and observed Jena lower bounds, with overlap checks."""

from collections import Counter

from .. import rescore_full
from ..rescore import RESULTS
from .costs import Proof, ROWS
from audit_pack import parse, require, same, uint
import counts
from factor_diagnostic import encoded
from factor_hdt_capture import choose
from factor_hdt_summary import summarize
from factor_hdt_verified import replies
from prepare import digest

WAVE = RESULTS / "vldb-wave75"
SUMMARY = RESULTS / "optional-hdt/summary.json"
JENA_COUNTS = "fbb698a6b6eaa30792e25b517d708a6743b99af1b128a0693acad65a9fe047e9"


def base(cases):
    keys = [c.key for c in cases]
    ordinary, identity = rescore_full.references(RESULTS / "wdbench-hdt-tail/answers.json")
    raw = (WAVE / "derived.json").read_bytes()
    series = (WAVE / "derived-counts.json").read_bytes()
    require(digest(raw) == identity["jena_sha256"] and digest(series) == JENA_COUNTS, "unexpected Jena source")
    table = parse(series)
    require(same(counts.build(raw, table), table), "Jena size source")
    outcomes = parse(raw)["modes"]["jena"]["outcomes"]
    lengths = table["modes"]["jena"]["series"]["row_counts"]
    require(list(outcomes) == keys, "reference order")
    exact = {key: n for key, (_, (n, _)) in ordinary.items()}
    blank, lower = {}, set()
    for (key, state), n in zip(outcomes.items(), lengths, strict=True):
        if state == "unsupported_bnode":
            require(uint(n, 1) and key not in exact, "missing or duplicate blank length")
            blank[key] = n
        elif state == "oversized_rows":
            require(n is None, "Jena row cap supplies only a threshold")
            lower.add(key)
    extra = {rescore_full.BLANK: identity["blank_526"]["rows"]}
    batches = {"typed": exact, "blank_526": extra, "jena_blank": blank}
    return ordinary, batches, lower, dict(identity, jena_counts_sha256=JENA_COUNTS)


def optional(cases, root, archive):
    """Rebuild the public independent certificate before using any private answer length."""
    summary = summarize(root, WAVE, archive)
    require(encoded(summary) == SUMMARY.read_bytes(), "different HDT scalar certificate")
    selection = list(choose(root, WAVE))
    ledger, _ = replies(archive, selection)
    keys = {c.query: c.key for c in cases if c.category == "opts"}
    require(len(keys) == 498 and ledger.keys() <= keys.keys(), "overlap in original queries")
    return {keys[q]: row["count"] for q, row in ledger.items() if row["status"] == "ok"}


def reconcile(keys, batches, lower, *, threshold_name="jena_threshold"):
    require(len(set(keys)) == len(keys) and lower <= set(keys), "duplicate case or threshold outside corpus")
    known = {key: {} for key in keys}
    for label, batch in batches.items():
        require(batch.keys() <= known.keys(), "length outside corpus")
        for key, n in batch.items():
            require(type(n) is int and n >= 0, "invalid row count")
            known[key][label] = n
    proofs, overlaps, disagreement = {}, Counter(), Counter()
    for key, votes in known.items():
        available = set(votes.values())
        threshold = key in lower
        if len(available) > 1 or (threshold and any(n <= ROWS for n in available)):
            source, count = "conflict", None
            disagreement["exact" if len(available) > 1 else "threshold"] += 1
        elif votes:
            source, count = next(iter(votes.items()))
            for name in list(votes)[1:]:
                overlaps[name] += 1
            if threshold:
                overlaps["also_above_threshold"] += 1
        else:
            source, count = (threshold_name if threshold else "unknown"), None
        proofs[key] = Proof(source, count, threshold)
    signature = [(key, list(row.items()), key in lower) for key, row in known.items()]
    return proofs, dict(cases=len(keys), exact_inputs={k: len(v) for k, v in batches.items()},
                        thresholds=len(lower), retained=Counter(q.source for q in proofs.values()),
                        overlap=overlaps, conflicts=disagreement, evidence=digest(encoded(signature)))
