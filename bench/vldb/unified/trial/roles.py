"""Freeze and check a full role-policy product on one immutable image."""

import argparse
from itertools import product
import json
from pathlib import Path
import platform

if __package__:
    from .resources import identity, run
else:
    from resources import identity, run

ORDERS = ("Meeting", "Paired", "Early", "Forward", "Reverse")
MODES = ("Raw", "Group", "Coalesced", "Cells", "Marks", "Stream")
FLAGS = {"TL_SUCCINCT_CUTS": "span", "TL_FIBER_GAP": "bounded", "TL_FIBER_WALK": "both"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def validate(q, *, guard=None):
    require(
        q["schema"] in {"ordered-positive-17-v1", "ordered-positive-product-v1"}
        and q["outer"] == "left",
        "format",
    )
    left, right, d = q["left"], q["right"], q["distance"]
    ordered_product = guard is not None and q["schema"] == "ordered-positive-product-v1"
    for bag in (left, right):
        if q["schema"] == "ordered-positive-17-v1":
            require(len(bag) == 17, "wrong fixed width")
        # A guarded product chooses the first positive ID in its original order.
        require(bag and (ordered_product or bag == sorted(bag)), "bag order")
        for x, w in bag:
            require(
                type(x) is int
                and 0 <= x < 2**64
                and type(w) is int
                and 0 <= w < 2**64
                and (ordered_product or w > 0),
                "term",
            )
    require(
        len(d) == len(left) and all(len(row) == len(right) for row in d),
        "distance matrix",
    )
    require(all(type(x) is int and x >= 0 for row in d for x in row), "distance")
    mass = [
        left[i][1] * right[j][1]
        for i, j in product(range(len(left)), range(len(right)))
        if d[i][j]
    ]
    require(len(mass) == q["pairs"] and sum(mass) == q["positive"], "mass")
    return {k: q[k] for k in ("left", "right", "predicate")}


def expected_mass(q, *, star, active_identities):
    """Positive distances alone cannot distinguish a dead identity from an active one."""
    require(
        star == active_identities, "--star requires the --active-identities contract"
    )
    expected = q["positive"]
    diagonal = 0
    if star:
        for (x, u), line in zip(q["left"], q["distance"], strict=True):
            for (y, v), distance in zip(q["right"], line, strict=True):
                if x == y:
                    diagonal += u * v
                    if distance == 0:
                        expected += u * v
    return expected, diagonal


DECISIONS = {"safe", "aligned", "dense", "dense-hull"}
RANKED = {
    "dynamic",
    "finger",
    "clipped",
    "hull",
    "byte-hull",
    *DECISIONS,
    "small",
    "implicit",
    "borrowed",
    "sealed",
}
MASKS = {"mask", "leaders", *RANKED}


def check_projection(row, mode, nonempty, paid):
    """Forced nodes and paid clamps are disjoint. Original free steps remain separate."""
    projected = mode in ("hull", "dense-hull", "byte-hull")
    require(("hull" in row) == projected, "hull mode")
    if not projected:
        return
    info = row["hull"]
    require(
        isinstance(info, dict)
        and set(info)
        == {"skipped", "legacy", "clamped", "scheduled_skipped", "scheduled_clamped"}
        and all(type(v) is int and v >= 0 for v in info.values()),
        "hull counters",
    )
    skips, clamps = info["skipped"], info["clamped"]
    dag = info["scheduled_skipped"]
    moved = info["scheduled_clamped"]
    require(
        dag + info["legacy"] <= skips
        and moved <= clamps <= paid
        and skips + paid <= 9 * nonempty,
        "projection work",
    )
    if mode in ("hull", "byte-hull"):
        require(dag == moved == 0, "unexpected scheduled projection")


def check_schedule(info, data, nonempty, mode, projection):
    """A forced branch reads a scheduled record without testing its ID."""
    fields = {"bytes", "roots", "nodes", "logical_bytes"}
    if mode != "safe":
        fields |= {"directories", "codes"}
    require(
        isinstance(info, dict)
        and set(info) == fields
        and all(type(v) is int and v >= 0 for v in info.values()),
        "decision table counters",
    )
    roots, nodes = info["roots"], info["nodes"]
    fallback = nonempty - roots
    forced = projection.get("scheduled_skipped", 0)
    shifted = projection.get("scheduled_clamped", 0)
    require(forced <= nodes - roots and forced + shifted <= nodes, "projected nodes")
    direct = data["comparisons"] + data["probes"] - nodes + forced
    require(
        roots <= nodes <= 9 * roots
        and fallback <= direct <= 9 * fallback
        and fallback <= data["comparisons"] <= 2 * nonempty
        and data["probes"] <= nodes + 7 * fallback
        and data["exact"] <= data["interior"] <= data["probes"]
        and data["boundary"] <= data["issued"] <= data["boundary"] + data["exact"],
        "decision table work",
    )
    if mode == "safe":
        require(
            info["bytes"] == 88_977
            and info["logical_bytes"] == 2 * roots + 5 * nodes
            and direct <= 2 * fallback
            and data["probes"] <= nodes
            and data["interior"] <= roots,
            "unconditional plan",
        )
        return
    codes, directories = info["codes"], info["directories"]
    require(roots <= codes <= nonempty, "shape guard")
    if mode == "aligned":
        require(
            info["bytes"] == 63_700
            and roots <= directories <= nodes
            and info["logical_bytes"] == codes + 2 * directories + 4 * nodes,
            "aligned plan",
        )
    else:
        require(
            mode in ("dense", "dense-hull")
            and info["bytes"] == 49_751
            and directories == nodes
            and info["logical_bytes"] == codes + 6 * nodes,
            "dense plan",
        )


def filter_remainder(row, data, nonempty):
    """Remove direct decisions so projection counters pay only for Hull work."""
    f = row["bytes_filter"]
    fields = {
        "filtered",
        "clear",
        "zones",
        "edge_hit",
        "edge_miss",
        "middle_hit",
        "middle_miss",
        "multiple",
        "long_axis",
        "axes",
        "setup_id_reads",
        "descriptor_bytes",
    }
    require(
        isinstance(f, dict)
        and set(f) == fields
        and all(type(f[k]) is int and f[k] >= 0 for k in fields - {"zones"})
        and isinstance(f["zones"], list)
        and len(f["zones"]) == 5
        and all(type(v) is int and v >= 0 for v in f["zones"]),
        "byte charges",
    )
    axes, reads = f["axes"], f["setup_id_reads"]
    slots = data["owner_slots"]
    require(f["descriptor_bytes"] == 64, "byte descriptors")
    if slots:
        sel = row["selection"]
        left, right = sel["left"], sel["right"]

        # The absent class, if present, contributes a slot but no lane.
        def possible(a, b):
            short = [n for n in (a, b) if 1 <= n <= 16]
            return (
                axes == len(short)
                and reads == sum(short) + 2 * axes
                and (not f["long_axis"] or max(a, b) > 16)
            )

        require(
            slots == left + right
            and 1 <= min(left, right) <= max(left, right) <= 128
            and any(
                possible(a, b) for a in (left, left - 1) for b in (right, right - 1)
            ),
            "byte setup",
        )
    else:
        require(not (axes or reads or f["long_axis"]), "unused byte setup")
    edge = f["edge_hit"] + f["edge_miss"]
    middle = f["middle_hit"] + f["middle_miss"]
    filtered = f["filtered"]
    require(
        (axes or not filtered)
        and sum(f["zones"]) == filtered == nonempty - f["long_axis"]
        and f["clear"] + edge + middle + f["multiple"] == filtered
        and f["zones"][3] + f["zones"][4] <= f["clear"]
        and data["filtered_miss"] == f["clear"] + f["edge_miss"],
        "byte decisions",
    )
    remainder = dict(data)
    remainder["boundary"] -= f["edge_hit"]
    remainder["comparisons"] -= edge
    remainder["probes"] -= middle
    remainder["interior"] -= middle
    remainder["exact"] -= f["middle_hit"]
    remainder["issued"] -= f["edge_hit"] + f["middle_hit"]
    require(min(remainder.values()) >= 0, "unpaid byte singleton")
    return remainder, f["multiple"] + f["long_axis"]


def check_lookup(row, mode):
    require(("bytes_filter" in row) == (mode == "byte-hull"), "byte mode")
    require(("decision_table" in row) == (mode in DECISIONS), "decision table mode")
    if mode not in RANKED:
        require("lookup" not in row and "hull" not in row, "unexpected ordered lookup")
        return
    fields = {
        "setup_comparisons",
        "setup_moves",
        "slot_bytes",
        "owner_slots",
        "empty",
        "exterior",
        "boundary",
        "gap",
        "interior",
        "comparisons",
        "probes",
        "exact",
        "issued",
    }
    if mode == "byte-hull":
        fields.add("filtered_miss")
    data = row.get("lookup")
    require(
        isinstance(data, dict)
        and set(data) == fields
        and all(type(x) is int and x >= 0 for x in data.values()),
        "lookup fields",
    )
    nonempty = sum(data[k] for k in ("exterior", "boundary", "gap", "interior"))
    nonempty += data.get("filtered_miss", 0)
    if mode == "byte-hull":
        base, calls = filter_remainder(row, data, nonempty)
    else:
        base, calls = data, nonempty
    check_projection(row, mode, calls, base["comparisons"] + base["probes"])
    if mode in DECISIONS:
        check_schedule(row["decision_table"], data, nonempty, mode, row.get("hull", {}))
    slots = data["owner_slots"]
    if row["rank_mask"]["wide"] or not slots:
        require(not any(data.values()), "unexpected lookup setup")
        if not row["rank_mask"]["wide"]:
            require(not row["fold"]["tested"], "no owner map")
        return
    require(
        2 <= slots <= 256
        and data["slot_bytes"] == 16
        and data["setup_comparisons"] <= 7 * slots
        and data["setup_moves"] <= 2 * slots + slots * 127 // 2,
        "owner setup",
    )
    count = data["empty"] + nonempty
    require(
        count + row["rank_mask"]["aliases"] == row["fold"]["tested"]
        and count == data["issued"] + row["fold"]["rejected"],
        "unaccounted arrivals",
    )
    if mode in DECISIONS:
        return
    data, nonempty = base, calls
    require(
        nonempty + data["gap"] + data["interior"] <= data["comparisons"] <= 2 * nonempty
        and data["exact"] <= data["interior"] <= data["probes"] <= 7 * data["interior"]
        and data["boundary"] <= data["issued"] <= data["boundary"] + data["exact"],
        "lookup traffic",
    )


def check_fold(fold, mode, policy, search):
    """Account for whole selected slots, including any skipped star identity."""
    fields = {
        "rows",
        "slots",
        "credited",
        "hits",
        "capacity",
        "checks",
        "tested",
        "rejected",
    }
    require(
        isinstance(fold, dict) and set(fold) == fields | {"overflow_fallback"},
        "suffix ledger",
    )
    require(
        all(type(fold[k]) is int and fold[k] >= 0 for k in fields)
        and type(fold["overflow_fallback"]) is bool,
        "suffix charges",
    )
    filtered = mode in {"narrow", "combined", *MASKS}
    deliveries = sum(search["events"]) - search["ends"]
    require(
        fold["rejected"] <= fold["tested"] == (deliveries if filtered else 0),
        "direct registrations",
    )
    enabled = mode != "narrow" and policy != "Reverse"
    if not enabled or fold["overflow_fallback"]:
        require(
            not any(fold[k] for k in fields - {"tested", "rejected"}),
            "unexpected suffix charge",
        )
    require(enabled or not fold["overflow_fallback"], "unexpected overflow fallback")
    rows, slots = fold["rows"], fold["slots"]
    require(rows <= fold["checks"] and bool(rows) == bool(slots), "suffix count")
    require(
        fold["credited"] <= fold["hits"] <= fold["capacity"] <= slots - 2 * rows,
        "suffix scan bound",
    )
    return slots


def check_mask(row, mode):
    data = row.get("rank_mask")
    if mode not in MASKS:
        require("rank_mask" not in row, "unexpected mask")
        return
    fields = {"wide", "aliases"}
    if mode in {"small", "implicit", "borrowed", "sealed"}:
        fields.update(("largest_axis", "aligned"))
    require(isinstance(data, dict) and set(data) == fields, "mask charges")
    aliases = data["aliases"]
    wide = data["wide"]
    fold = row["fold"]
    require(type(aliases) is int and type(wide) is bool, "mask counters")
    require(0 <= aliases <= fold["tested"] - fold["rejected"], "mask decisions")
    require(
        not aliases or (mode in {"leaders", *RANKED} and not wide),
        "unregistered alias skip",
    )
    require(wide or fold["capacity"] == fold["hits"], "unoccupied mask slot")
    require(
        not wide or max(row["selection"]["left"], row["selection"]["right"]) > 128,
        "incorrect wide fallback",
    )
    if mode in {"small", "implicit", "borrowed", "sealed"}:
        n = data["largest_axis"]
        require(type(n) is int and n >= 0 and wide == (n > 128), "dispatch")
        sel = row["selection"]
        active = any(row["search"]["starts"])
        if n:
            # One promoted term per star collision, irrespective of shore.
            owners = sel["left"] + sel["right"] - sel["collisions"]
            require(
                n < owners <= 2 * n
                and n <= max(sel["left"], sel["right"])
                and row["lookup"]["owner_slots"] == (0 if wide else owners),
                "owner cardinality",
            )
        else:
            require(not active and not row["lookup"]["owner_slots"], "inactive factor")
        billed = 16
        if mode == "small" and 16 < n <= 128:
            billed = 48
        if mode == "implicit" and 32 < n <= 128:
            billed = 24 if n <= 64 else 40
        if mode in {"borrowed", "sealed"} and n <= 128:
            billed = 8 if n <= 32 else 16 if n <= 64 else 32
        require(sel["cursor_extra"] == (billed if active else 0), "mask width")
        peak = data["aligned"]
        require(
            isinstance(peak, list)
            and len(peak) == 2
            and all(type(x) is int for x in peak)
            and peak[0] <= peak[1],
            "aligned costs",
        )
        headers = sum(row["search"]["starts"]) * billed
        for i, key in enumerate(("peak_bytes", "peak_capacity_bytes")):
            base = sel["capacity" if i else "occupied"]
            setup = sel["extra_peak"] if i else base
            table = row["tables"][key]
            require(
                max(setup, base + sel["cursor_extra"] + table)
                <= peak[i]
                <= max(setup, base + headers + table),
                "simultaneous peak",
            )


def check_terminal(row, mode):
    if mode != "sealed":
        require("terminal" not in row, "unexpected closure")
        return
    h = row.get("terminal")
    fields = {
        "pair_bytes",
        "body_bytes",
        "ends",
        "records_returned",
        "bytes_returned",
        "capacity_returned",
        "present",
        "active",
        "closed",
        "boxed",
        "boxed_slots",
        "boxed_growth",
        "with_tables",
        "with_slots",
    }
    require(
        isinstance(h, dict)
        and set(h) == fields
        and all(type(n) is int and n >= 0 for n in h.values()),
        "terminal counters",
    )
    totals = row["search"]
    started = sum(totals["starts"])
    p, a, c = (h[k] for k in ("present", "active", "closed"))
    require(
        h["ends"] <= min(started, totals["ends"])
        and c <= h["ends"]
        and max(c, a) <= p <= min(started, c + a)
        and bool(a) == bool(started),
        "terminal populations",
    )
    sel = row["selection"]
    wide = row["rank_mask"]["wide"]
    pair, body = h["pair_bytes"], h["body_bytes"]
    width = 424 if wide else 24 + sel["cursor_extra"]
    require(
        pair == (width if started else 0)
        and body == (336 if started and not wide else 0),
        "terminal layout",
    )
    if wide:
        require(not c and not h["records_returned"], "wide closure")
    else:
        require(
            bool(c) == bool(h["ends"]) and h["records_returned"] >= h["ends"],
            "closing without refunds",
        )
    n = h["records_returned"]
    require(
        8 * n <= h["bytes_returned"] <= min(16 * n, h["capacity_returned"])
        and bool(n) == bool(h["capacity_returned"]),
        "terminal payload",
    )
    require(
        max(p * pair, a * (pair + body)) <= h["boxed"] <= p * pair + a * body
        and h["boxed"] <= h["boxed_slots"] <= h["boxed_growth"]
        and h["with_tables"] >= sel["occupied"] + h["boxed"]
        and h["with_slots"]
        >= max(h["with_tables"], sel["extra_peak"], sel["capacity"] + h["boxed_slots"]),
        "terminal peaks",
    )


def check_history(row, direction):
    history = row.get("history")
    if direction not in {"oldest", "newest"}:
        require(history is None, "unexpected scan history")
        return
    fields = {
        "pushes",
        "grows",
        "copy_bound_words",
        "peak_bytes",
        "peak_capacity_bytes",
        "transient_bytes",
        "peak_header_bytes",
        "restarts",
        "probes",
        "hits",
        "table_transient_bytes",
    }
    require(
        isinstance(history, dict)
        and set(history) == fields
        and all(type(v) is int and v >= 0 for v in history.values()),
        "scan history",
    )
    search, tables = row["search"], row["tables"]
    inserted = history["pushes"]
    require(
        history["grows"] <= inserted <= sum(search["events"]) - search["ends"]
        and bool(history["grows"]) == bool(inserted)
        and bool(history["peak_header_bytes"]) == bool(sum(search["starts"])),
        "history insertions",
    )
    require(
        history["hits"] <= min(search["meetings"], history["restarts"])
        and history["hits"] <= history["probes"] <= tables["meeting_probes"]
        and history["restarts"] <= search["pairs"],
        "restart probes",
    )
    require(
        history["peak_bytes"] <= min(inserted * 8, tables["peak_bytes"])
        and history["peak_bytes"]
        <= history["peak_capacity_bytes"]
        <= history["transient_bytes"]
        <= history["table_transient_bytes"]
        and history["peak_capacity_bytes"]
        <= tables["peak_capacity_bytes"]
        <= history["table_transient_bytes"],
        "history storage",
    )


def check_selection(selection, request, pairs, slots=0):
    fields = {
        "cells",
        "collisions",
        "left",
        "right",
        "occupied",
        "capacity",
        "cursor_extra",
        "extra_peak",
        "comparisons",
    }
    require(
        all(type(selection[k]) is int and selection[k] >= 0 for k in fields),
        "selection counters",
    )
    collision = selection["collisions"] > 0
    require(not collision or request["star"], "positive path collision")
    require(
        selection["fallback"] is (request["guard"] == "fallback" and collision),
        "fallback decision",
    )
    cells = selection["cells"]
    require(
        cells <= pairs <= 4 * (cells + slots)
        and pairs + slots <= selection["left"] * selection["right"],
        "selected tests",
    )


def check(row, request, expected, joint, *, diagonal=None):
    require(row["schema"] == "fiber-reach-v2", "reader version")
    require(row["positions"] == request["positions"], "navigation")
    require(row.get("reuse") == request.get("reuse"), "reuse")
    require(row.get("support") == request.get("support"), "support")
    require(row.get("guard") == request.get("guard"), "guard")
    for choice in ("retire", "defer"):
        require(row.get(choice, False) == request.get(choice, False), choice)
    require(row["arm"] == ("joint" if joint else "role") + "-fibers", "arm")
    require(all(row[k] == request[k] for k in ("policy", "projection")), "variant")
    if "failure" in row:
        require("mass" not in row, "partial answer")
        return row["failure"]
    require(row["mass"] == str(expected), "weighted answer mismatch")
    check_history(row, request.get("reuse"))
    check_terminal(row, request.get("guard"))
    counters = row["search"]
    if diagonal is not None:
        require(counters["diagonal"] == str(diagonal), "diagonal mass")
    if request.get("guard"):
        slots = 0
        if request["guard"] in {"narrow", "fold", "combined", *MASKS}:
            slots = check_fold(
                row.get("fold"), request["guard"], request["policy"], counters
            )
        check_mask(row, request["guard"])
        check_lookup(row, request["guard"])
        check_selection(row["selection"], request, counters["pairs"], slots)
    f, r = counters["events"]
    policy = request["policy"]
    if policy in {"Paired", "Meeting"}:
        require(f == r == counters["rounds"], "unbalanced round")
    if policy in {"Forward", "Reverse"}:
        require(f + r == counters["rounds"], "one-way rounds")
        require((r if policy == "Forward" else f) == 0, "orientation")
    require(counters["peak_records"] <= request["records"], "logical budget")
    require(
        counters["ends"] <= f + r and counters["reuse"] <= counters["pairs"], "charges"
    )
    return "ok"


def save(path, value):
    with path.open("x") as stream:
        print(json.dumps(value, separators=(",", ":"), sort_keys=True), file=stream)


def launch(args):
    q = json.loads(args.packet.read_bytes())
    bags = validate(q, guard=args.guard)
    expected, diagonal = expected_mass(
        q, star=args.star, active_identities=args.active_identities
    )
    flags = dict(
        star=args.star,
        mask_words=args.mask_words,
        owner_keys=args.owner_keys,
        records=args.records,
        positions=args.positions,
    )
    for key in ("retire", "defer"):
        if getattr(args, key):
            flags[key] = True
    if args.support:
        require(args.retire, "support filtering needs retirement")
        flags["support"] = args.support
    if args.reuse:
        if args.reuse in {"oldest", "newest"}:
            require(
                args.guard not in (None, "fallback")
                and not args.support
                and not args.defer
                and args.policies == ["Meeting"],
                "ordered overlap needs guarded meetings",
            )
        else:
            require(args.support, "reuse requires support")
        flags["reuse"] = args.reuse
    if args.guard:
        flags["guard"] = args.guard
    jobs = list(product(args.policies, args.modes))
    require(jobs and len(jobs) == len(set(jobs)), "launch schedule")
    pins = {k: identity(getattr(args, k)) for k in ("image", "packet", "binary")}
    arm = "G-joint" if args.joint else "G-role"
    args.output.mkdir()
    plan = dict(
        schema="fiber-campaign-v1",
        pins=pins,
        settings=FLAGS,
        timeout=args.timeout,
        arm=arm,
        jobs=jobs,
        flags=flags,
        os=platform.system(),
        arch=platform.machine(),
    )
    if args.active_identities:
        plan["active_identities"] = True
    save(args.output / "plan.json", plan)
    failed = False
    for slot, (policy, projection) in enumerate(jobs):
        folder = args.output / str(slot)
        folder.mkdir()
        request = dict(bags, **flags, policy=policy, projection=projection)
        command = folder / "request.json"
        save(command, request)
        meta = run(
            folder,
            [args.binary, arm, "reach", args.image, command],
            FLAGS,
            args.timeout,
        )
        save(folder / "resources.json", meta)
        status = meta["status"]
        if status == "ok":
            try:
                row = json.loads((folder / "stdout").read_bytes())
                status = check(row, request, expected, args.joint, diagonal=diagonal)
            except (KeyError, TypeError, ValueError) as error:
                status = "invalid: " + str(error)
        failed |= status != "ok"
        save(folder / "verdict.json", status)
        print(args.output.name, policy, projection, status, flush=True)
    require(pins == {k: identity(getattr(args, k)) for k in pins}, "changed inputs")
    return int(failed)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("binary", "image", "packet", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--policies", choices=ORDERS, nargs="+", default=ORDERS)
    p.add_argument("--modes", choices=MODES, nargs="+", default=MODES)
    p.add_argument("--positions", action="store_true")
    p.add_argument("--retire", action="store_true")
    p.add_argument("--defer", action="store_true")
    p.add_argument(
        "--guard",
        choices=(
            "selected",
            "fallback",
            "narrow",
            "fold",
            "combined",
            "mask",
            "leaders",
            "dynamic",
            "finger",
            "clipped",
            "safe",
            "aligned",
            "dense",
            "hull",
            "dense-hull",
            "byte-hull",
            "small",
            "implicit",
            "borrowed",
            "sealed",
        ),
    )
    p.add_argument("--star", action="store_true")
    p.add_argument(
        "--active-identities",
        action="store_true",
        help="assert that every ID with positive weight in both bags is an active vertex",
    )
    p.add_argument(
        "--support", choices=("support", "last", "exhaust", "saturate", "either")
    )
    p.add_argument(
        "--reuse",
        choices=(
            "separate",
            "oldest",
            "newest",
            "leader",
            "minimum",
            "raw",
            "joint",
            "epoch",
            "minseed",
            "epochseed",
            "minlate",
            "epochlate",
            "minunit",
            "epochunit",
            "minsplit",
            "epochsplit",
            "min8",
            "min64",
            "minall",
            "epoch8",
            "epoch64",
            "epochall",
        ),
    )
    p.add_argument("--joint", action="store_true")
    p.add_argument("--timeout", type=int, default=180)
    p.add_argument("--mask-words", type=int, default=2**19)
    p.add_argument("--owner-keys", type=int, default=2**20)
    p.add_argument("--records", type=int, default=2**22)
    options = p.parse_args(argv)
    require(
        options.timeout > 0
        and min(options.records, options.mask_words, options.owner_keys) >= 0,
        "limit",
    )
    return options


if __name__ == "__main__":
    raise SystemExit(launch(parse_args()))
