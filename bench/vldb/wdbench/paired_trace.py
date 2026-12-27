"""Read serialized worker diagnostics, retaining only allowlisted non-textual observations."""

from collections import Counter
from contextlib import contextmanager
import json
import os
from pathlib import Path
import tempfile

from dispatch import BID_SCHEDULES, PLATEAUS, RESERVES, batches
from paired_cases import require
from prepare import digest
from worker import PHYSICAL_AXES, Worker, session

TRACE_LIMIT = 8 << 20
STAR_LOOP = "star-loop-guards"
PLANS = {b"anchor-reuse", b"anchor-product", b"path-scan", b"path-probe", b"path-star", b"path-factor",
         b"path-factor-decline", b"closed-domain", b"closed-vertices", b"closed-count", b"closed-components",
         b"path-frontier", b"path-product", b"path-witnesses", b"anchored-chain",
         b"planner", b"greedy", b"ground", b"empty", b"leapfrog"}
CLOCK_FAULTS = {"clock_invariant", "clock_overflow", "clock_limit"}
REASONS = {"fixed", "same", "unbound", "unsupported", "eligible", "capacity", "policy", "staging",
           "producer", "observe_capacity", "strip_only", "empty", "invalid"}
BASIC = ("seeds", "pending", "slots", "scanned", "proof_steps", "staged", "out")
EARLY = ("pauses", "resumes", "discarded")
FRONTIER = ("frontier_nodes", "frontier_arcs", "frontier_visits")
COUNTS = ("rows", "sources", "targets", "pairs", "events", "edges", "seeks", "rounds", "counts", "peak_bytes")


def header(line):
    # Step descriptions after the header may include query text.
    pairs = [item.split("=", 1) for item in line.partition(b" | ")[0].decode("ascii").split()[1:]]
    fields = dict(pairs)
    require(len(fields) == len(pairs), "duplicate trace field")
    return fields


def handoff(line):
    fields = header(line)
    outcome, stopped = fields["outcome"], fields["stopped"]
    require(outcome in {"accepted", "nodes", "work", "budget", "output", "no-progress"}
            and stopped in {"edges", "nodes"}, "invalid handoff outcome")
    early, frontier = any(k in fields for k in EARLY), any(k.startswith("frontier_") for k in fields)
    require(not (early and frontier), "incompatible policy markers")
    extras = EARLY if early else FRONTIER if frontier else ()
    event = {key: int(fields[key]) for key in BASIC + extras}
    require(min(event.values()) >= 0 and 1 <= event["pending"] <= event["seeds"]
            and event["proof_steps"] <= 8 * event["slots"] and event["staged"] <= event["scanned"]
            and event["out"] == (event["staged"] if outcome == "accepted" else 0), "invalid handoff bounds")
    if early:
        require(event["pauses"] - event["resumes"] in (0, 1) and event["discarded"] <= event["slots"],
                "invalid parked stack")
        observed = "early"
    elif frontier:
        require(event["frontier_nodes"] <= event["slots"] and event["frontier_arcs"] <= 2 * event["slots"]
                and event["frontier_visits"] <= 256 * event["slots"], "invalid frontier")
        if outcome == "accepted":
            require(event["frontier_nodes"] >= event["seeds"] and event["proof_steps"] % 2 == 0,
                    "invalid accepted frontier")
        if "frontier_limit" in fields:
            require(fields["frontier_limit"] == "arcs" and outcome == "nodes"
                    and event["frontier_arcs"] == 2 * event["slots"], "invalid frontier cap")
            event["frontier_limit"] = "arcs"
        observed = "frontier"
    else:
        # Resume and frontier have identical common preflight refusals.
        observed = "preflight" if outcome in ("budget", "no-progress") else "resume"
    return dict(event, observed=observed, outcome=outcome, stopped=stopped)


def bid_fields(item):
    """Only a completed row schedule certifies its final credit ledger."""
    counters = ("items", "edge_items", "reused", "reused_edges", "scheduler_ns", "probe_ns")
    ledger = ("ties", "free_rounds", "bid_cells", "bid_bytes")
    clock = ("bid_activations", "bid_steps", "bid_ticks")
    saturation = ("bid_saturations", "bid_saturated_first", "bid_saturated_deliveries", "bid_untouched",
                  "bid_excess")
    if item["strategy"] in PLATEAUS:
        ledger += saturation
    else:
        require(not any(k in item for k in saturation), "unexpected saturation counters")
    if item["strategy"] in RESERVES:
        ledger += clock
    else:
        require(not any(k in item for k in clock), "unexpected concave clock")
    stages = ("filter_ns", "group_ns", "replay_ns")
    if item["reason"] == "eligible":
        counters += ledger
    else:
        require(not any(k in item for k in ledger), "ledger for incomplete batch")
    if any(k in item for k in stages):
        counters += stages
    require(all(type(item.get(k)) is int and item[k] >= 0 for k in counters + COUNTS), "bad bid counters")
    require(item["events"] == item["items"] + item["reused"]
            and item["edges"] == item["edge_items"] + item["reused_edges"]
            and item["edge_items"] <= item["items"] and item["reused_edges"] <= item["reused"],
            "bad posting counts")
    if item["reason"] == "eligible":
        require(item["eligible"] and not item["fallback"]
                and item["events"] == item["rounds"] + item["ties"]
                and max(item["free_rounds"], item["ties"]) <= item["rounds"]
                and item["items"] <= item["bid_cells"] <= item["items"] + item["sources"] + item["targets"]
                and item["bid_bytes"] <= item["peak_bytes"], "inconsistent bid ledger")
        if item["strategy"] in RESERVES:
            active, steps, ticks = (item[k] for k in clock)
            rounds, cells = item["rounds"], item["bid_cells"]
            positive = rounds - item["free_rounds"]
            require(active <= cells and rounds <= steps <= rounds + active + cells
                    and positive <= ticks <= positive * 65536, "inconsistent concave clock")
            if item["strategy"] in PLATEAUS:
                capped, first, delivered, untouched, excess = (item[k] for k in saturation)
                free = item["free_rounds"]
                n = max(item["sources"], item["targets"])
                width = min(n, {"plateau2": 2, "plateau4": 4}.get(item["strategy"].split("-")[0], n))
                # Even at saturation, each oriented root can deliver
                # each position only once. END is a real delivery.
                lower = max(0, item["events"] - width * item["items"],
                            delivered - (width - 1) * capped - first)
                upper = min(delivered - capped, (n - width) * capped)
                require(first <= capped <= active and capped <= item["items"]
                        and (capped or not delivered) and capped <= positive + min(positive, item["ties"])
                        and lower <= excess <= upper and untouched <= max(0, n - 2) * capped
                        and delivered - first <= item["reused"]
                        and untouched <= delivered - capped <= free + min(free, item["ties"]),
                        "inconsistent saturation counters")
    return counters


def dispatch(raw, strategy):
    require(not raw or strategy, "unexpected CRJ events")
    for item in batches(raw.splitlines(keepends=True), strategy):
        if item["reason"] in CLOCK_FAULTS:
            allowed = BID_SCHEDULES if item["reason"] == "clock_invariant" else RESERVES
            require(strategy in allowed and item["eligible"] is True and item["fallback"] is True,
                    "invalid clock refusal")
        else:
            require(item["reason"] in REASONS, "unknown CRJ event")
            if item["reason"] in ("capacity", "policy", "staging", "producer"):
                require(item["eligible"] and item["fallback"], "invalid CRJ refusal")
        require(all(type(item[k]) is int and item[k] >= 0 for k in COUNTS if k in item),
                "unknown CRJ event")
        extra = bid_fields(item) if strategy in BID_SCHEDULES else ()
        yield {k: item[k] for k in ("strategy", "eligible", "reason", "fallback", "inverse", "plus", *COUNTS, *extra)
               if k in item}


def counters(fields, names):
    require(all(fields[key].isdecimal() for key in names), "invalid physical counter")
    return {key: int(fields[key]) for key in names}


def chain(fields):
    # The older source-support optimization also emits anchored-chain,
    # but has only a width and does not run the metered chain policy.
    if "width" in fields and "mode" not in fields:
        return None
    mode, outcome = fields["mode"], fields["outcome"]
    require(mode in PHYSICAL_AXES["chain"] and mode != "off" and outcome in {
        "Complete", "WorkLimit", "RowLimit", "Workspace", "Overflow", "Aborted", "TerminalLimit"
    }, "unknown chain route")
    notes = ("seeks", "probes", "seeds", "arrivals", "transfers", "staged_rows")
    values = counters(fields, ("out", "work", *notes))
    require(sum(values[k] for k in notes) <= values["work"]
            and values["out"] == (values["staged_rows"] if outcome == "Complete" else 0),
            "invalid chain accounting")
    # Paid-terminal may select an ordinary paid pivot on an ineligible
    # shape. Record a guard only if the worker actually priced the prefix.
    guarded = {"terminal_rows", "prefix_work"}
    require(not guarded.intersection(fields) or (mode == "paid-terminal" and guarded <= fields.keys()),
            "incomplete terminal pricing or wrong policy")
    if guarded <= fields.keys():
        charge = counters(fields, ("terminal_rows", "prefix_work"))
        # At least one lookup was debited before the prefix ceiling was armed.
        require(charge["prefix_work"] < values["work"] and charge["prefix_work"] <= charge["terminal_rows"]
                and max(charge.values()) <= 2**64 - 1, "unpaid terminal prefix")
        values.update(charge)
    if outcome == "TerminalLimit":
        require("prefix_work" in values and values["prefix_work"] == values["terminal_rows"]
                and values["staged_rows"] == 0, "invalid terminal refusal")
    return dict(axis="chain", mode=mode, outcome=outcome, counters=values)


def budget_chain(line):
    """Validate the raw worker header before dropping root metadata and elapsed time."""
    fields = header(line)
    root = {"strategy", "patterns", "in", "out", "us"}
    require(fields["in"] == "1" and fields["us"].isdecimal() and fields["out"].isdecimal(),
            "invalid anchored-chain header")
    if "width" in fields:
        # path/source/support.rs admits two triple patterns and scalar/bit batches.
        require(fields.keys() == root | {"width"} and fields["patterns"] == "2"
                and fields["width"] in ("1", "64"), "invalid bridge header")
        return None
    require(fields["patterns"] == "0" and b" | " not in line and fields.keys() == root | {
        "mode", "outcome", "work", "seeks", "probes", "seeds", "arrivals", "transfers", "staged_rows"
    }, "invalid budget root")
    event = chain(fields)
    counts, outcome = event["counters"], event["outcome"]
    work, staged = counts["work"], counts["staged_rows"]
    # Every attempt charges an anchor lookup before any reported subcounter.
    visible = sum(n for k, n in counts.items() if k not in ("work", "out"))
    require(visible < work <= 1 << 26 and staged <= 100_000
            and (outcome != "WorkLimit" or work == 1 << 26)
            and (outcome != "RowLimit" or (staged == 100_000 and work < 1 << 26)),
            "invalid chain budget")
    return event


def product(fields):
    outcome, consumer = fields["outcome"], fields["consumer"]
    require(outcome in {"accepted", "budget", "frontier", "overflow"} and consumer in {"count", "select"},
            "unknown anchor product")
    values = counters(fields, ("out", "components", "leaves", "passes", "keys", "links",
                               "witnesses", "counts", "leaf_ids", "cells", "bits"))
    require(outcome == "accepted" or values["out"] == 0, "partial product output")
    return dict(axis="product", mode="anchors", outcome=outcome, consumer=consumer, counters=values)


def sip(fields):
    policy = fields["sip_policy"].lower()
    operator = fields.get("operator", "triangle_seed" if fields.get("strategy") == "triangle-seed-mask" else "group_mask")
    decision = fields.get("sip_decision")
    failure = fields.get("event")
    require(policy in PHYSICAL_AXES["sip"] and operator in ("triangle_seed", "group_mask")
            and decision in (None, "admitted", "fallback", "two_columns", "off")
            and failure in (None, "declined", "key_count_failed", "block_read_failed")
            and (decision or failure), "unknown SIP decision")
    names = ("sip_seed_rows", "sip_filter_rows", "sip_total_rows", "sip_min_rows", "sip_selected_rows",
             "sip_key_limit", "sip_key_rows", "out")
    values = counters(fields, tuple(k for k in names if k in fields))
    result = dict(axis="sip", mode=policy, operator=operator, outcome=decision or failure, counters=values)
    if failure:
        result["physical_event"] = failure
    if decision == "fallback":
        require(fields["sip_reason"] in {
            "domain_unavailable", "no_seed_filter", "blocks_unavailable", "key_orientation", "row_floor",
            "budget", "value_column", "no_dense_tile", "disabled", "counter_width", "value_not_direct",
            "empty_selection", "key_limit", "mask_size",
        }, "unknown SIP refusal")
        result["reason"] = fields["sip_reason"]
    if decision == "admitted" or "mask" in fields:
        require(fields["mask"] in ("Stream", "Bitmap"), "unknown SIP scan")
        result["mask"] = fields["mask"].lower()
        values.update(counters(fields, ("blocks_read", "blocks_skipped", "frame_bytes", "frame_bytes_skipped")))
    return result


def physical_event(line, route):
    if route == b"disjoint-star":
        require(header(line).get("out") == "0", "nonempty star proof")
        return dict(axis="disjoint", mode="1", outcome="empty_star", counters={"out": 0})
    if route in (b"disjoint-loop", b"disjoint-loop-guards"):
        fields = header(line)
        require(fields["loop_outcome"] in ("Exhausted", "NoSuccessor"), "uncertified self-loop result")
        names = ("counts", "rows", "loaded", "examined", "hits", "skipped", "seeks", "bytes")
        return dict(axis="disjoint", mode=route[len(b"disjoint-"):].decode("ascii"),
                    outcome=fields["loop_outcome"],
                    counters=counters(fields, ["loop_" + name for name in names]))
    if route == b"anchored-chain":
        return chain(header(line))
    if route == b"anchor-product":
        return product(header(line))
    if b" sip_policy=" in line.partition(b" | ")[0]:
        return sip(header(line))
    return None


def physical_summary(traces):
    summary = {}
    for trace in traces:
        for event in trace.get("physical", ()):
            group = summary.setdefault(event["axis"], dict(modes=Counter(), outcomes=Counter(), counters=Counter()))
            group["modes"][event["mode"]] += 1
            group["outcomes"][event["outcome"]] += 1
            for key, value in event["counters"].items():
                if key in ("bits", "sip_min_rows", "sip_key_limit"):
                    maxima = group.setdefault("maxima", {})
                    maxima[key] = max(value, maxima.get(key, 0))
                else:
                    group["counters"][key] += value
            for field in ("reason", "mask", "physical_event"):
                if field in event:
                    group.setdefault(field, Counter())[event[field]] += 1
    return summary


def matches_policy(event, physical):
    requested = physical.get(event["axis"], "off")
    if event["axis"] == "chain" and "memory_chain" in physical:
        return event["mode"] == requested == physical["memory_chain"]
    if event["axis"] == "disjoint" and requested == STAR_LOOP:
        # The combined selector emits the proof that actually settled each BGP.
        if event["mode"] == "loop-guards":
            c = event["counters"]
            require(1 <= c["loop_counts"] <= 16 and c["loop_seeks"] <= 4096
                    and c["loop_skipped"] <= c["loop_hits"] <= c["loop_examined"]
                    <= c["loop_loaded"] <= c["loop_rows"] <= 1 << 24, "invalid loop guard work")
            if event["outcome"] == "Exhausted":
                require(c["loop_examined"] == c["loop_rows"], "incomplete loop scan")
            else:
                require(c["loop_seeks"] and c["loop_hits"] > c["loop_skipped"], "missing successor probe")
        return event["mode"] in ("1", "loop-guards")
    return event["mode"] == requested


def project(plan, crj, anchor, strategy, physical=None):
    routes, markers, events = Counter(), [], []
    verify = physical and "memory_chain" in physical
    metered = False
    for line in plan.splitlines(keepends=True):
        require(not line.startswith(b"TL_CRJ_LOG write failed:"), "missing CRJ log")
        require(not line.startswith(b"TL_CRJ_TRACE rollback failed:"), "corrupted CRJ trace")
        route = None
        if line.startswith(b"plan_trace strategy="):
            require(line.endswith(b"\n"), "partial trace")
            route = line.split(None, 2)[1].split(b"=", 1)[1]
            named = route in PLANS or (physical and route in (
                b"triangle-seed-mask", b"disjoint-star", b"disjoint-loop", b"disjoint-loop-guards"))
            routes[route.decode("ascii") if named else "other"] += 1
            if route == b"anchor-reuse":
                markers.append(handoff(line))
        if verify and (route == b"anchored-chain" or b"mode=paid-pivots" in line.partition(b" | ")[0]):
            require(route == b"anchored-chain", "misplaced budget event")
            if event := budget_chain(line):
                require(not metered, "duplicate chain attempt")
                events.append(event)
                metered = True
            continue
        if physical and (route or line.startswith(b"physical_trace ")):
            require(line.endswith(b"\n"), "partial physical trace")
            if physical.get("disjoint") == STAR_LOOP and route and route.startswith(b"disjoint-"):
                require(route in (b"disjoint-star", b"disjoint-loop", b"disjoint-loop-guards")
                        and header(line).get("out") == "0", "unknown or nonempty disjoint proof")
            if event := physical_event(line, route):
                events.append(event)
    data = dict(plans=routes, handoffs=markers, batches=list(dispatch(crj, strategy)))
    compatible = all(m["observed"] == anchor or (m["observed"] == "preflight" and anchor in ("resume", "frontier"))
                     for m in markers)
    if physical:
        data["physical"] = events
        compatible = compatible and all(matches_policy(event, physical) for event in events)
    signed = data
    if strategy in BID_SCHEDULES:
        signed = dict(data, batches=[{k: v for k, v in batch.items() if not k.endswith("_ns")}
                                     for batch in data["batches"]])
    signature = digest(json.dumps(signed, separators=(",", ":"), sort_keys=True).encode())
    return dict(data, signature_sha256=signature, error=None if compatible else "policy_conflict")


class Capture:
    def __init__(self, plan, log):
        self.files = (plan, log)

    def begin(self):
        self.offsets = [os.fstat(f.fileno()).st_size for f in self.files]

    def finish(self, anchor, strategy, physical=None):
        # A single outstanding request per worker. pread never changes its
        # stderr file offset. No plan text is persisted in the run directory.
        chunks = []
        for stream, start in zip(self.files, self.offsets):
            length = os.fstat(stream.fileno()).st_size - start
            if not 0 <= length <= TRACE_LIMIT:
                return dict(error="trace_limit")
            raw = os.pread(stream.fileno(), length, start)
            if len(raw) != length:
                return dict(error="short_trace")
            chunks.append(raw)
        try:
            return project(*chunks, anchor, strategy, physical)
        except (ValueError, KeyError, TypeError, IndexError, RecursionError):
            return dict(error="malformed_trace")


@contextmanager
def traced(mode, binary, args):
    with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryFile() as plan:
        path = Path(scratch) / "dispatch"
        with path.open("x+b") as log:
            capture = Capture(plan, log)

            class TracedWorker(Worker):
                def start(self):
                    super().start(stderr=plan)
                    capture.begin()  # exclude HTTP readiness checks on each restart

            if args.crj:
                args.dispatch_path = path
            try:
                with session(mode, binary, args, worker_type=TracedWorker) as worker:
                    yield worker, capture
            finally:
                if args.crj:
                    del args.dispatch_path
