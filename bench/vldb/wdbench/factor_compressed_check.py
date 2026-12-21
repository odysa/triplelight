"""Derive work from generated RDF and verify the planner, projection and consumer independently."""

from collections import Counter
from dataclasses import dataclass
from math import prod

from audit_pack import uint
from factor_compressed import DEFER_FIELDS, LIVE_FIELDS, ROOT_FIELDS, STORAGE
from factor_compressed_cases import ORDERS, POLICIES
from factor_follow_panel import coupled
from factor_race_report import probes
from factor_scope import parse, require, variables
from factor_union_panel import baseline, columns_for
from factor_verified import EXTRA_FIELDS, WORK


@dataclass(frozen=True)
class Roots:
    sizes: tuple
    unary: bool
    mandatory_work: int
    mandatory_seeks: int
    live: int
    sources: int
    aliases: int
    meetings: int
    repeated: int
    corrections: int
    counts: int
    aligned: int
    lower: int
    upper: int

    def eligible(self):
        return self.unary and self.sources > 0 and 2 <= len(self.sizes) <= 8


def reference(item, text):
    left, groups = parse(f"SELECT * WHERE {{ {item.body} }}".encode())
    optional = [atom for group, _ in groups for atom in group]
    data, path = columns_for(text, left + optional)
    required = [data[path(a)] for a in left]
    binary = [int(len(variables(a)) == 2) for a in left]
    live, cost, seeks = baseline(required, binary)
    right = [path(a) for a in optional if len(variables(a)) == 2]
    physical = [data[key] for key in set(right)]
    shared = [sum(k in support for k in live) for support in physical]
    size = len(live)
    lower = sum(max(1, n) for n in shared) if size else 0
    upper = sum(min(size, len(col) + 1) for col in physical)
    count = meetings = repeated = corrected = guarded = 0
    for key, copies in live.items():
        weights = [col[key] for col in physical]
        meetings += int(any(weights))
        repeated += sum(n > 1 for n in weights)
        guarded += (len(optional) - len(right)) * int(any(n > 1 for n in weights))
        multiplier = prod(max(1, prod(data[path(atom)][key] for atom in group)) for group, _ in groups)
        corrected += int(multiplier > 1)
        count += copies * multiplier
    require(count == item.count)
    return Roots(tuple(c.total() for c in required), not any(binary), cost, seeks, size,
                 len(physical), len(right) - len(physical), meetings, repeated, corrected,
                 sum(shared) + guarded, sum(shared), lower, upper)


def selection(log, record, policy, width, live):
    """A positive width denotes an eligible component with resolved prefixes."""
    requested = policy != "scalar" and width > 0
    if policy != "scalar":
        require(log["root_requests"] == int(requested))
        require(log["root_lists"] == (width if requested else 0))
        require(log["root_declines"] <= int(requested))
    require(len(record) == int(requested))
    if not requested:
        require(not log.get("root_keys"))
        return "scalar" if width else "ineligible"
    decision, = record
    require(decision["schema"] == "repr-1" and decision["shape"] == "intersection")
    lo, hi = decision["inputs"]
    require(uint(lo, 1) and uint(hi, lo) and live <= lo)
    require(decision["rows"] == lo and decision["exact_inputs"] is True)
    require(decision["arms"] == width and uint(decision["known"]) and decision["known"] <= width)
    cursor, packed = decision["scores"]
    require(uint(cursor) and uint(packed))
    if policy != "auto":
        pick, reason = policy.capitalize(), "Forced"
    elif decision["known"] < width:
        pick, reason = "Cursor", "MissingProfile"
    elif lo < 32 or hi < 512:
        pick, reason = "Cursor", "Cardinality"
    else:
        pick, reason = ("Packed" if packed < cursor else "Cursor"), "Cost"
    require((decision["operator"], decision["reason"]) == (pick, reason))
    accepted = not log["root_declines"]
    require(log["root_keys"] == (live if accepted else 0))
    if pick == "Cursor":
        require(not accepted and decision["outcome"] == "Planned")
        return "cursor"
    require(decision["outcome"] == ("Accepted" if accepted else "Declined"))
    return "accepted" if accepted else "declined"


def choice(log, record, policy, expected):
    width = len(expected.sizes) if expected.eligible() else 0
    status = selection(log, record, policy, width, expected.live)
    if record:
        require(record[0]["inputs"] == [min(expected.sizes), max(expected.sizes)])
    return status


# These names match the emitted V5 reader counters. Full posting mode
# leaves the separate streaming filter and multi-list policies disabled.
FIELDS = {
    "packed_pool": "bytes directory posting_header slots",
    "packed_workspace": "state retained scratch",
    "packed_tail": "action shape rows bytes direct_frames",
    "packed_intersection": "inputs rows",
    "packed_access": ("frames payload_bytes matched_rows frame_rows decoded_rows mask_rows lane_rows "
                      "gap_frames shared_frames references donor_retries donor_bytes donor_rows donor_decoded_rows"),
}


def projection(events, status=None, width=None, live=None, bounds=None):
    """Replay all paid work, including aborted attempts without a final decision."""
    stats = Counter()
    for event in events:
        require(STORAGE.fullmatch(event))
        name, *tokens = event.split()
        values = dict(t.split("=", 1) for t in tokens)
        require(name in FIELDS and len(values) == len(tokens) and list(values) == FIELDS[name].split())
        row = {k: int(v) if v.isdecimal() else v for k, v in values.items()}
        if name == "packed_pool":
            stats["pool_bytes"] += row["bytes"]
        elif name == "packed_access":
            require(row["frame_rows"] == row["decoded_rows"] + row["mask_rows"] + row["lane_rows"])
            require(row["matched_rows"] <= row["frame_rows"])
            stats.update(row)
        elif name == "packed_workspace":
            require(row["state"] in ("admitted", "declined"))
            stats[row["state"]] += 1
            stats["largest_request"] = max(stats["largest_request"], row["retained"] + row["scratch"])
        elif name == "packed_tail":
            require(row["action"] in ("build", "hit") and row["shape"] in ("sparse", "dense"))
            stats[row["action"]] += 1
            stats[row["shape"]] += 1
            stats["posting_rows"] += row["rows"]
            stats["direct_frames"] += row["direct_frames"]
            if row["action"] == "build":
                stats["built_rows"] += row["rows"]
                stats["built_bytes"] += row["bytes"]
            else:
                require(row["direct_frames"] == 0)
        else:
            if status is not None:
                require(row["inputs"] == width and row["rows"] == live)
            stats["intersections"] += 1
    if status is None:
        return stats
    require(stats["intersections"] == int(status == "accepted"))
    if status == "accepted":
        require(stats["build"] + stats["hit"] == width)
        require(bounds[0] <= stats["posting_rows"] <= bounds[1])
        require(stats["admitted"] == stats["build"] and not stats["declined"])
        require(stats["matched_rows"] == stats["built_rows"])
        require(stats["mask_rows"] == 256 * stats["direct_frames"])
    elif status != "declined":
        require(not any(value for key, value in stats.items() if key != "pool_bytes"))
    return stats


def storage(events, status, expected):
    count = sum(expected.sizes)
    return projection(events, status, len(expected.sizes), expected.live, (count, count))


def direct_width(item):
    """Count syntactic occurrences, including aliases and unary guards.

    Fixture terms all resolve. Never infer the number of resolved WDBench
    constants from syntax alone.
    """
    _, groups = parse(f"SELECT * WHERE {{ {item.body} }}".encode())
    return sum(len(group) for group, _ in groups)


def logical(mode, policy, record, expected, width=None):
    log = record["logical"]
    fields = set(WORK)
    if mode == "defer":
        fields.update(EXTRA_FIELDS["follow"], DEFER_FIELDS)
    else:
        fields.update(EXTRA_FIELDS[mode])
    if policy != "scalar":
        fields.update(ROOT_FIELDS)
        if mode == "direct":
            fields.update(LIVE_FIELDS)
    require(set(log) == fields and all(uint(n) for n in log.values()))
    status = choice(log, record["choices"], policy, expected)
    packed = status == "accepted"
    base = len(expected.sizes) if packed else expected.mandatory_work
    source_seeks = 0 if packed else expected.mandatory_seeks
    if mode != "direct" or policy != "scalar":
        require(log["joined"] == int(expected.sources > 0))
        require(log["live"] == (expected.live if expected.sources else 0))
        require(log["base_probes"] == (base if expected.sources else 0))
    if mode == "direct":
        require(log["components"] == 1 and uint(width, 1))
        require(log["exceptions"] == log["repeated"] == log["corrections"] == 0)
        require(log["seeks"] == source_seeks)
        require(log["counts"] == base - source_seeks + expected.live * width)
    else:
        require(log["heads_refused"] == log["races"] == log["abandoned"] == 0)
        require(log["joined"] == log["unions"] == log["intersections"] == int(expected.sources > 0))
        require((log["sources"], log["aliases"]) == (expected.sources, expected.aliases))
        require((log["meetings"], log["repeated"], log["corrections"])
                == (expected.meetings, expected.repeated, expected.corrections))
    if mode == "joined":
        require(log["counts"] == base - source_seeks + expected.counts)
        require(expected.lower <= log["seeks"] - source_seeks <= expected.upper)
    require(probes(log) >= base)
    # Compare the complete remaining schedule, keeping scalar source costs separate.
    residual = {k: n for k, n in log.items() if k not in ROOT_FIELDS and k != "base_probes"}
    if mode == "direct":
        for name in LIVE_FIELDS:
            residual.pop(name, None)
    residual["seeks"] -= source_seeks
    residual["counts"] -= base - source_seeks
    require(residual["seeks"] >= 0 and residual["counts"] >= 0)
    return status, residual


def check_delayed(ordered, late, expected, direct, plans):
    """Only the gap positioning policy changes among the ordered consumers."""
    q, d = expected.sources, expected.live
    starts = q // 2 if d else 0
    require(late["initial_reads"] == starts and late["credits"] == 0)
    require(late["deferred_misses"] == late["point_reads"] - late["point_hits"])
    require(late["point_hits"] <= expected.aligned)
    require(late["counts"] == ordered["counts"] + late["deferred_misses"])
    require(expected.aligned <= late["seeks"] + late["point_hits"] <= ordered["seeks"])
    require(late["point_reads"] <= starts + expected.aligned)
    require(2 * probes(late) <= 3 * probes(ordered))
    require(2 * probes(late) <= 3 * probes(direct) + int(q % 2 == d % 2 == 1))
    for policy in POLICIES:
        best = min(plans[f"{name}/{policy}"] for name in ("direct", "joined"))
        require(2 * plans[f"defer/{policy}"] <= 3 * best)


def compare(plans, expected, width=None, defer=False):
    """Changing the source must preserve every OPTIONAL counter."""
    work = {}
    residuals = {}
    statuses = {}
    orders = ORDERS if width is None else ("direct", *ORDERS)
    if defer:
        require(width is not None)
        orders += ("defer",)
    require(set(plans) == {f"{mode}/{policy}" for mode in orders for policy in POLICIES})
    for mode in orders:
        for policy in POLICIES:
            arm = f"{mode}/{policy}"
            status, residual = logical(mode, policy, plans[arm], expected, width)
            require(residuals.setdefault(mode, residual) == residual)
            require(statuses.setdefault(policy, status) == status)
            work[arm] = probes(plans[arm]["logical"])
    ordered, active = (residuals[mode] for mode in ORDERS)
    hits, misses = coupled(ordered, active)
    require(hits + misses <= expected.aligned and misses <= expected.sources * expected.live - expected.aligned)
    require(2 * probes(active) <= 3 * probes(ordered))
    report = dict(status=statuses, probes=work, suffix={mode: probes(r) for mode, r in residuals.items()})
    if defer:
        late = residuals["defer"]
        check_delayed(ordered, late, expected, residuals["direct"], work)
        report["delayed"] = {k: late[k] for k in ("seeks", "counts", "point_reads", "point_hits", *DEFER_FIELDS)}
    return report
