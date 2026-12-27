"""Attribute opt-in CRJ diagnostics to serialized requests outside the timing window."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import tempfile

FRONTIERS = ("ordered", "bracket", "both", "limited", "rank", "adaptive")
FRAME_POLICIES = ("control", "advance", "range", "direct", "meeting", "packed", "carry")
CALIBRATED = tuple(f"{price}-{proof}" for price in ("calibrated0", "endpoint", "calibrated")
                   for proof in ("paired", "meeting"))
CONCAVE = ("concave-paired", "concave-meeting")
PLATEAUS = tuple(f"{price}-{proof}" for price in ("saturated", "plateau4", "plateau2")
                 for proof in ("paired", "meeting"))
RESERVES = CONCAVE + PLATEAUS
BID_SCHEDULES = CALIBRATED + RESERVES
STRATEGIES = ("observe", "forward", "reverse", "heuristic", "independent", "paired", "meeting",
              "cover", "cover-reverse", "matched",
              "defer-forward", "defer-reverse", "defer-reuse", "defer-degree", "defer-direct",
              "fence-free-forward", "fence-free-reverse", "fence-degree-forward", "fence-degree-reverse",
              "arena-paired", "arena-meeting", "arena-seal-paired", "arena-seal-meeting",
              "closure-paired", "closure-meeting", "relay-paired", "relay-meeting",
              "assist-paired", "assist-meeting", "assist-half", "assist-quarter",
              "frontier4", "frontier16", "guarded", "guarded4", "guarded16",
              "cited4", "cited16", "guarded-cited", "spokes1", "spokes4", "sink1", "sink4",
              "cycle-transfer1", "cycle-descent1", "cycle-both1", "cycle-priced1", "cycle-anchor1", "cycle-reserve1",
              "cycle-transfer4", "cycle-descent4", "cycle-both4", "cycle-priced4", "cycle-anchor4", "cycle-reserve4",
              "bid1-events", "bid1-items", "bid1-1", "bid1-4", "bid1-16",
              "bid4-events", "bid4-items", "bid4-1", "bid4-4", "bid4-16", "solo1", "solo4",
              "seed-axis1", "seed-axis4", "seed-cross1", "seed-cross4",
              *BID_SCHEDULES,
              "balanced-paired", "balanced-meeting",
              "weighted1-paired", "weighted1-meeting",
              "weighted4-paired", "weighted4-meeting",
              "weighted16-paired", "weighted16-meeting",
              "memo-paired", "memo-meeting", "union-paired", "union-meeting", "seal-paired", "seal-meeting", "auto")
# Keep the trailing auto sentinel used by the campaign selector.
STAGED = tuple(s for s in STRATEGIES if s.startswith(("sink", "bid", "cycle-"))
               or s in ("cover", "cover-reverse", "matched"))
REPLAY = ("plain", "suffix", "slot", "slotbits", "linked", "minority",
          "minority-exact", "minority-twice", "minority-guard",
          "minority-list", "minority-list-exact", "minority-bitmap", "minority-bitmap-exact",
          "linked-negative", "minority-stride", "minority-anchored", "minority-priced",
          "minority-certified", "minority-certified-retain",
          "minority-mask-price", "minority-mask-certified",
          "minority-mask-prefix", "minority-mask-budget", "minority-mask-interleave",
          "minority-mask-groups", "minority-mask-eager")
STRATEGIES = (*STRATEGIES[:-1], "observe-order",
              *(f"{layout}{width}" for layout in REPLAY for width in (1, 4)),
              *(f"{layout}-{s}" for layout in REPLAY for s in STAGED), "auto")
COUNTERS = ("rows", "sources", "targets", "pairs", "events", "edges", "seeks", "rounds", "scheduler_ns")


def unique_record(pairs):
    record = dict(pairs)
    if len(record) != len(pairs):
        raise ValueError("duplicate CRJ field")
    return record


def batches(stream, strategy, *, extra_modes=()):
    """One writer per worker, joined or stopped by Worker.ask before advancing the cursor."""
    if strategy == "auto":
        extra_modes = ("meeting", "paired", "hub", "two")
    for line in stream:
        if not line.endswith(b"\n"):
            raise ValueError("partial CRJ record, worker may have been killed during dispatch")
        record = json.loads(line, object_pairs_hook=unique_record)
        if (type(record["v"]) is not int or record["v"] != 1
                or record["strategy"] not in (strategy, *extra_modes) or not isinstance(record["reason"], str)
                or any(type(record[k]) is not bool for k in ("eligible", "fallback", "inverse", "plus"))
                or any(type(record[k]) is not int or record[k] < 0 for k in COUNTERS)):
            raise ValueError("invalid CRJ diagnostics")
        yield record


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def capture(args):
    """Bind diagnostics to both the configuration and the complete attempt ledger."""
    strategy = getattr(args, "crj", None)
    if not getattr(args, "dispatch_log", False):
        yield None
        return
    log = args.output / "crj.jsonl"
    with tempfile.TemporaryDirectory(prefix="wdbench-crj-") as tmp:
        args.dispatch_path = Path(tmp).resolve() / "worker.jsonl"
        with args.dispatch_path.open("x+b") as f, log.open("x") as out:
            def after(key):
                rows = list(batches(f, strategy))
                print(json.dumps(dict(id=key, batches=rows), separators=(",", ":")), file=out, flush=True)
            yield after
        del args.dispatch_path
    bound = {name: checksum(args.output / name) for name in ("receipt.json", "samples.jsonl", "crj.jsonl")}
    (args.output / "crj-checksums.json").write_text(json.dumps(bound, indent=2) + "\n")
