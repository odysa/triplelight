"""Replay private optional-chain attempts and distinguish exact sizes from lower bounds."""

from dataclasses import dataclass

from . import charge, experiment, review
from ..output_limits import output_extension, subject_union
from audit_pack import uint
from factor_compressed_receipts import ABORTS, MAX_COUNT, observed, scalar
from factor_diagnostic import encoded
from factor_scope import digest, require
from packed_dispatch import events
from worker import PIPE_STATUSES

DISK_STOPS = {"space", "window"}
TERMINAL = {"accepted", "overflow"}


@dataclass(frozen=True)
class Bound:
    """Use only independent sources to certify a cardinality."""

    tier: str
    lower: int
    upper: int | None
    projection: dict | None

    def judge(self, value):
        if value < self.lower or (self.upper is not None and value > self.upper):
            return "contradiction"
        if self.lower == self.upper:
            return "exact"
        return "consistent" if self.lower or self.upper is not None else "unverified"

    def compare(self, job, counters):
        """A child edge and a missing parent each carry at least one copy."""
        projection = self.projection
        if projection is None:
            return "unavailable"
        no_parent, present = projection["cells"]
        baseline = no_parent + present
        if baseline * max(1, counters["tail"]) != projection["upper"]:
            return "different_tail"
        values = counters["missing"], counters["edges"]
        if any((x == 0) != (y == 0) or x > y for x, y in zip(values, (no_parent, present), strict=True)):
            return "different_support"
        if job.binary or job.private:
            return "weighted_support"
        return "unit_counts" if values == (no_parent, present) else "different_mass"


def bounds(prior, floor, projection=None, additional=None):
    """Reconcile all independent claims before inspecting worker responses."""
    low = max(floor, prior.floor() or 0)
    high = None
    source = "floor" if low else "unknown"
    if projection is not None:
        low, high = max(low, projection["lower"]), projection["upper"]
        require(0 <= low <= high)
        source = "projection" if projection["lower"] == high else "combined" if low == high else "interval"
    for name, n in (("later", additional), ("prior", prior.exact)):
        if n is not None:
            require(type(n) is int and low <= n and (high is None or n <= high))
            low, high, source = n, n, name
    return Bound(source, low, high, projection)


def references(checkout, jobs, hdt=None, extra=None):
    sources, lower = subject_union.promote(checkout)
    prior, _ = output_extension.known(sources)
    receipt, projections = (None, {}) if hdt is None else review.load(checkout, hdt)
    evidence = {}
    for job in jobs:
        key = job.key
        if hdt:
            require(key in projections)
        evidence[key] = bounds(prior[key], lower.get(key, 0), projections.get(key), (extra or {}).get(key))
    by_job = [(key, info.tier, info.lower, info.upper) for key, info in evidence.items()]
    signed = dict(history=review.HISTORY, projection=receipt, bounds=digest(encoded(by_job)))
    if extra is not None:
        signed["later"] = digest(encoded(sorted(extra.items())))
    return signed, evidence


def outcome(reply, shutdown, body, ref):
    """Never classify an unfinished worker or a wrong result type as a verified scalar."""
    require((body is not None) == (reply["status"] == "ok"))
    if body is None or shutdown != "complete":
        return "unavailable", None
    value = scalar(bytes.fromhex(body))
    if value is None or not uint(reply.get("id_rows")) or reply["id_rows"] != 1:
        return "wrong_scalar", None
    return ref.judge(value), value


def overflow(row, bound):
    if row["status"] != "storage_error":
        return "different_error"
    if bound.lower > MAX_COUNT:
        return "proved"
    if bound.upper is not None and bound.upper <= MAX_COUNT:
        return "contradiction"
    return "unverified"


def replay(folder, packet, mode, job, bound):
    require(packet["query"] == digest(job.query) and packet["mode"] == mode)
    reply = packet["reply"]
    status = reply["status"]
    row = dict(status=status, tier=bound.tier, answer="unavailable")
    if status in DISK_STOPS:
        require(not folder.exists() and set(packet) == {"query", "mode", "reply"})
        return row
    shutdown = packet["shutdown"]
    require(status in PIPE_STATUSES | ABORTS and shutdown in ("complete", "aborted", "failed"))
    require(reply.get("aborted", False) == (shutdown == "aborted"))
    answer, value = outcome(reply, shutdown, packet["body"], bound)
    row.update(answer=answer, number=value, shutdown=shutdown, process=observed(packet["samples"]))
    ledger = experiment.memory(folder, shutdown)
    row["memory"] = ledger
    raw = (folder / "trace").read_bytes()
    if mode == "packed":
        row["physical"] = events(raw)
    try:
        selection, work = charge.trace(raw, mode)
    except (ValueError, UnicodeError):
        row["selection"] = "invalid_trace"
        return row
    row["selection"] = selection
    if selection in TERMINAL:
        if ledger is not None:
            require(work["descriptor_bytes"] <= ledger["peak_reserved_bytes"])
        row.update(logical=work, support=bound.compare(job, work))
        if selection == "overflow":
            row["range"] = overflow(row, bound)
    if selection == "budget" and ledger is not None:
        require(ledger["refusals"] > 0)
    return row
