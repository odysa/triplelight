"""Audit a physical comparison from small, portable receipts alone."""

import bridge_grammar as grammar
import bridge_points as points
import bridge_limits as limits
from bridge_plan import ORDERS, GRAMMAR, schedule
from flow_checks import cache_start, integer, reconstruction
import order_policy as prior
import order_receipts as audit
from order_receipts import strict
from order_siblings import pipeline
from scale_policy import require


def constructed(folder, phase, source):
    sig = audit.image(strict(folder / "image.json"))
    if phase.arm == "P":
        return points.build(folder, source, sig)
    if phase.arm == "D":
        row = audit.construction(folder, phase)
        header = row["header"]
        bound = source["limits"]["D"]
        require(
            bound["eligible"] is True
            and header["array_bytes"] == bound["array_bytes"]
            and header["grant"] == bound["grant"]
            and header["inventory"]["labels"] == source["census"]["pos"]["labels"],
            "succinct preflight or label count",
        )
        return row
    if phase.arm == "E":
        build = strict(folder / "stdout")
        require(
            build["mode"] == "occurstrict256"
            and all(integer(x) for k, x in build.items() if k != "mode")
            and build["width"] == 256
            and build["rows"] == phase.rows
            and build["ns"] > 0
            and build["bytes"] == sig["bytes"],
            "wrong adaptive construction",
        )
        parts = {k: build[k] for k in audit.SECTIONS}
    else:
        frame = strict(folder / "columns.json")
        build = grammar.counters(folder / "stdout")
        parts = grammar.validate_build(
            build, source["census"], source["limits"]["F"], frame, sig["bytes"]
        )
    require(sum(parts.values()) == sig["bytes"], "incomplete image accounting")
    return dict(
        image=sig,
        sections=parts,
        header=build,
        index_bytes_per_triple=sig["bytes"] / phase.rows,
    )


def grammar_scan(folder, phase, build):
    data = grammar.counters(folder / "stdout")
    overhead = 4096 if data["headers"] > 237 else 0
    size = build["image"]["bytes"]
    peak = data["open_extra"]
    require(
        data["verified"] == 1
        and data["rows"] == data["source_rows"] == data["distinct"] == phase.rows
        and data["image"] == size
        and data["headers"] == build["sections"]["framing"]
        and data.get("catalog_extra", 0) == overhead
        and data["check_workspace"] <= peak
        and data["walk_workspace"] <= data["check_workspace"]
        and all(
            integer(data[k])
            for k in (
                "read_bytes",
                "check_probes",
                "check_bytes",
                "sorted",
                "buffered",
                "scratch",
            )
        ),
        "incomplete grammar scan",
    )
    fits = int(size + overhead + peak <= grammar.GRANT)
    sweep = data["sweep_extra"]
    require(
        data["allow_ops"] == data["allow_pos"] == fits
        and data["allow_spo"]
        == int(
            fits and sweep <= grammar.SWEEP and size + overhead + sweep <= grammar.GRANT
        )
        and data["allow_" + phase.action] == 1,
        "grammar admission",
    )
    if phase.action == "spo":
        require(data["scratch"] <= sweep, "sweep overrun")
    else:
        require(
            data["scratch"] == data["sorted"] == data["buffered"] == 0, "hidden sort"
        )
    return data


def scanned(folder, phase, build, feeds):
    order = phase.action
    if phase.arm == "A":
        digest = feeds[order]["sha256"]
        require(
            (folder / "stdout").read_bytes() == (digest + "  -\n").encode(),
            "wrong independent stream digest",
        )
        return dict(sha256=digest)
    if phase.arm == "D":
        return audit.ordered(folder, phase, build["image"])
    if phase.arm == "E":
        fields = reconstruction(folder, "E", order, phase.rows, build["image"])
        require(
            fields["leaves"] > 0
            and fields["read_bytes"] > 0
            and all(
                integer(fields[k])
                for k in (
                    "buffered",
                    "sorted",
                    "peak_heads",
                    "peak_rows",
                    "peak_queue_bytes",
                )
            ),
            "incomplete adaptive reader",
        )
        return fields
    if phase.arm == "P":
        return points.scan(folder, phase, build)
    return grammar_scan(folder, phase, build)


def assess(folder, phase, source, known, build):
    sizes = {k: v["bytes"] for k, v in source["store"]["files"].items()}
    if phase.action != "build" and phase.arm != "A":
        sizes["image"] = build["image"]["bytes"]
    cache_start(strict(folder / "cache.json"), phase.inputs, phase.state, sizes, 4096)
    row = pipeline(
        folder,
        phase.orders,
        phase.rows,
        known,
        prior.ADDRESS_BYTES,
        prior.RESERVE,
        prior.DEADLINE,
    )
    require(not (folder / "stderr").read_bytes(), "worker warnings")
    if phase.action == "build":
        if phase.arm in ("D", "F", "P"):
            limits.check(phase.arm, source, folder)
        row.update(constructed(folder, phase, source))
    else:
        row["scan"] = scanned(folder, phase, build, row["feeds"])
    elapsed = row["resources"]["wall_ns"]
    row["pipeline_rows_per_s"] = phase.rows * 1e9 / elapsed
    return row


def storage(store, image):
    """An accounting comparison. The production manifest is a fixed common charge."""
    physical = image["bytes"] if image else store["index"]
    total = physical + store["dictionary"] + store["metadata"]
    return dict(
        index=physical,
        dictionary=store["dictionary"],
        metadata=store["metadata"],
        total=total,
        index_per_triple=physical / store["rows"],
        total_per_triple=total / store["rows"],
    )


def replay(root, arm, source, anchors):
    """Derive eligibility and coverage from completed steps, not worker headlines."""
    successes, failures = {}, {}
    known = dict(anchors)
    build = None
    store = source["store"]
    for phase in schedule(arm, store["rows"]):
        folder = root / phase.name
        note = strict(folder / "verdict.json")
        require(
            note["phase"] == phase.name and note["boot"] == source["boot"],
            "phase or boot drift",
        )
        if note["status"] != "ok":
            require(
                isinstance(note["status"], str)
                and note["status"].startswith("failed "),
                "unknown status",
            )
            failures[phase.name] = note["status"]
            continue
        row = assess(folder, phase, source, known, build)
        if phase.action == "build":
            build = row
        if arm == "A":
            known[phase.action] = row["scan"]["sha256"]
        successes[phase.name] = row
    size = None
    if build:
        require(strict(root / "final.json") == build["image"], "image changed")
        size = storage(store, build["image"])
    if arm == "A":
        size = storage(store, None)
    unsupported = [o for o in ORDERS if arm == "F" and o not in GRAMMAR]
    return dict(
        arm=arm,
        successes=successes,
        failures=failures,
        storage=size,
        unsupported=unsupported,
        feeds=known,
        complete=not failures,
        six=not failures and not unsupported,
    )
