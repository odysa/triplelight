"""Reconcile A/B/C projection proofs, stream prices and disjoint wire bytes."""

from hashlib import sha256
import re
import struct

from panel import require
from receipts import integer

B = "B-independent"
ZERO = "C-shared-zero"
RESERVE = "C-shared-reserve"
BP = {ZERO: 0, RESERVE: 400}
OPTIONS = (B, ZERO, RESERVE)
ADAPTERS = ("A", *OPTIONS)
PRICE = ("bp", "baseline", "cap", "eligible", "retained", "extra", "donor_removed")
COST = ("stored", "primary", "extents", "references", "donor", "requests", "score")
ADMISSION = ("budget", "fixed", "rows", "blocks", "predicates", "pso_decoded", "stage", "spills")
MARKERS = (
    ("admission", "pos_stream decision=admit", ADMISSION),
    ("price", "pos_reverse", PRICE),
    ("cost", "pos_cost arm=ordered", COST),
)


def enabled(plan, arm):
    return arm in ADAPTERS and any(a in OPTIONS for a in plan["arms"])


def recipe(arm):
    options = dict(TRIPLELIGHT_TRACE_BLOCK_CACHE="1")
    if arm in BP:
        options.update(TL_POS_OUTPUT="stream", TL_POS_REVERSE_BP=str(BP[arm]), TL_POS_OUTPUT_TRACE="1")
    return [arm[0], options]


def diagnostic(path):
    """Publish only numeric fields. A killed builder may have emitted a prefix."""
    result = dict(decision=None, admission=None, price=None, cost=None)
    for line in path.read_text(errors="replace").splitlines():
        if line.startswith("pos_stream decision="):
            decision = line.split()[1].split("=")[1]
            if decision in ("budget", "predicates", "admit"):
                require(result["decision"] is None, "multiple POS admissions")
                result["decision"] = decision
        for key, tag, fields in MARKERS:
            if line.startswith(tag + " "):
                match = re.fullmatch(tag + "".join(" " + name + "=([0-9]+)" for name in fields), line)
                if match:
                    require(result[key] is None, "duplicate POS trace")
                    result[key] = dict(zip(fields, map(int, match.groups()), strict=True))
    return result


def inspect(path, arm):
    """Inspect the TLABC01 container while it still exists, outside process clocks."""
    with path.open("rb") as f:
        header = f.read(64)
        require(header[:8] == b"TLABC01" + arm[0].encode() and f.read(32) == sha256(header).digest(),
                "production header")
        lengths = list(struct.unpack("<6Q", header[16:]))
        require(96 + sum(lengths) == path.stat().st_size, "production file length")
        f.seek(96 + sum(lengths[:3]))
        magic, rows, stride = struct.unpack("<8sQQ", f.read(24))
        require(magic in (b"RDFIDX05", b"RDFPOS01") and stride == 256, "POS codec")
        shared = magic == b"RDFPOS01"
        blocks = (rows + 255) // 256
        directory = 36 * blocks
        require(lengths[3] >= 56 + directory, "POS length")
        f.seek(lengths[3] - 56 - directory, 1)
        entries = f.read(directory)
        require(len(entries) == directory, "short POS directory")
        references, stored = 0, 0
        if shared:
            for (length,) in struct.iter_unpack("<28xI4x", entries):
                references += length == 22
                stored += length
            require(stored == lengths[3] - 56 - directory, "POS directory length mismatch")
        return dict(lengths=lengths, shared=shared, references=references, rows=rows)


def capture(folder, arm, ok):
    return dict(
        wire=inspect(folder / "image", arm) if ok else None,
        trace=diagnostic(folder / "build" / "stderr") if arm in BP else None,
    )


def verify_files(folder, start):
    meta, arm = start["physical"], start["arm"]
    if arm in BP:
        require(meta["trace"] == diagnostic(folder / "build" / "stderr"), "changed POS trace")
    if "image" in start and (folder / "image").exists():
        require(meta["wire"] == inspect(folder / "image", arm), "changed production inventory")


def inventory(arm, wire, rows, size):
    lengths, shared, refs = wire["lengths"], wire["shared"], wire["references"]
    blocks = (rows + 255) // 256
    physical = 6 if arm == B else 4
    fixed = 56 + 36 * blocks
    require(
        wire.keys() == {"lengths", "rows", "shared", "references"}
        and integer(wire["rows"]) and wire["rows"] == rows and type(shared) is bool
        and integer(refs) and refs <= blocks and (shared or not refs) and (arm in BP or not shared)
        and len(lengths) == 6 and all(integer(n) for n in lengths)
        and all(n >= fixed if arm == B or i not in (1, 5) else n == 0 for i, n in enumerate(lengths)),
        "production orders",
    )
    require(
        size["total"] == sum(lengths) + 96 and size["payload"] == lengths[0] - fixed
        and size["navigation"] == physical * 36 * blocks + 22 * refs
        and size["framing"] == 96 + 56 * physical,
        "production section accounting",
    )
    return fixed


def proofs(start, wire):
    snapshots = {}
    for name, record in (("target", start), ("scans", start["scans"])):
        rows = record.get("proof", {}).get("log", [])[1:]
        previous = [0, 0]
        for row in rows:
            flag, refs = row["extra"]["projection"]
            require(flag is wire["shared"] and integer(refs) and refs == wire["references"], "projection proof")
            counts = row["extra"]["packed_counts"]
            require(len(counts) == 2 and all(integer(n) and n >= a for a, n in zip(previous, counts)),
                    "packed counts")
            previous = counts
        snapshots[name] = previous if rows else [None, None]
    return snapshots


def check_price(arm, trace, wire, fixed):
    admission, price, cost = trace["admission"], trace["price"], trace["cost"]
    require(admission and price and cost and trace["decision"] == "admit", "missing reverse price")
    require(
        admission["fixed"] <= admission["budget"] == 192 << 20
        and admission["rows"] == wire["rows"] and admission["blocks"] == (wire["rows"] + 255) // 256
        and admission["stage"] == admission["spills"] == 0,
        "stream budget or shape",
    )
    extra, retained = price["extra"], price["retained"]
    require(
        price["bp"] == BP[arm] and price["cap"] == price["baseline"] * BP[arm] // 10_000
        and extra <= price["cap"] and 5 * retained <= extra
        and extra + retained <= price["donor_removed"] <= 65535 * retained
        and retained <= price["eligible"] <= wire["references"] + retained
        and cost["requests"] >= cost["references"] == wire["references"]
        and cost["score"] == 1000 * cost["stored"] and cost["primary"] >= cost["stored"]
        and fixed + cost["stored"] == wire["lengths"][3] == price["baseline"] + extra,
        "reverse price disagrees with POS",
    )


def validate(start, size):
    arm, meta = start["arm"], start["physical"]
    wire, trace = meta["wire"], meta["trace"]
    require(meta.keys() == {"wire", "trace"} and (trace is None) == (arm not in BP), "physical records")
    if trace is not None:
        require(trace.keys() == {"decision", "admission", "price", "cost"}
                and trace["decision"] in (None, "budget", "predicates", "admit"), "admission decision")
        for key, _, names in MARKERS:
            fields = trace[key]
            require(fields is None or (set(fields) == set(names) and all(map(integer, fields.values()))),
                    "invalid POS trace fields")
    if size is None:
        require(wire is None, "inventory after failure")
        return "build_failed", {}
    fixed = inventory(arm, wire, start["build"]["log"][0]["input_rows"], size)
    observed = proofs(start, wire)
    if arm not in BP:
        label = "independent"
    elif not wire["shared"]:
        require(trace["price"] is None and trace["cost"] is None, "price without projection")
        label = "fallback_independent"
    else:
        check_price(arm, trace, wire, fixed)
        label = "shared" if wire["references"] else "projected_no_references"
    return label, observed


def reconcile(zero, reserve):
    a, b = zero["wire"], reserve["wire"]
    left, right = zero["trace"], reserve["trace"]
    price = right["price"]
    require(
        all(left["price"][k] == price[k] for k in ("baseline", "eligible"))
        and a["lengths"][:3] + a["lengths"][4:] == b["lengths"][:3] + b["lengths"][4:]
        and b["lengths"][3] - a["lengths"][3] == price["extra"]
        and a["references"] - b["references"] == price["retained"]
        and left["cost"]["primary"] + price["extra"] == right["cost"]["primary"]
        and left["cost"]["requests"] - right["cost"]["requests"] == price["retained"]
        and left["cost"]["donor"] - right["cost"]["donor"] == price["donor_removed"],
        "unreconciled C pair",
    )


def audit(plan, checked):
    selected = [(s, size) for s, size, _ in checked if enabled(plan, s["arm"])]
    zero = {s["trial"]: s["physical"] for s, _ in selected if s["arm"] == ZERO}
    rows = []
    for start, size in selected:
        arm, trial, meta = start["arm"], start["trial"], start["physical"]
        label, observed = validate(start, size)
        sharing = label
        trace, wire = meta["trace"] or {}, meta["wire"] or {}
        price, cost = trace.get("price") or {}, trace.get("cost") or {}
        paired = None
        if arm == RESERVE:
            paired = bool(wire.get("shared") and (zero[trial]["wire"] or {}).get("shared"))
            if paired:
                reconcile(zero[trial], meta)
            if wire.get("shared"):
                label = "unpaired" if not paired else "reserve_active" if price["retained"] else "reserve_unused"
        rows.append(dict(
            trial=trial, arm=arm, build_status=start["build"]["resources"]["status"],
            activation=label, sharing=sharing, paired=paired, stream_decision=trace.get("decision"),
            **{"stream_" + k: (trace.get("admission") or {}).get(k) for k in ADMISSION},
            pos_bytes=wire["lengths"][3] if wire else None,
            projected=wire.get("shared"), references=wire.get("references"),
            **{k: price.get(k) for k in PRICE}, **{"ordered_" + k: cost.get(k) for k in COST},
            target_proof_rows=max(0, len(start.get("proof", {}).get("log", [])) - 1),
            scans_proof_rows=max(0, len(start["scans"].get("proof", {}).get("log", [])) - 1),
            **{scope + "_" + key: observed.get(scope, [None, None])[i]
               for scope in ("target", "scans") for i, key in enumerate(("packed", "fallback"))},
        ))
    return rows
