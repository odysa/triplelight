"""Offline accounting for the two full PO scans and two reverse traversals.

A successful list traversal consumes both endpoints of every block exactly
once and the complete interior stream, including stride tags. The directory
entry's sampled cost and payload length are persisted but not queried. Reconcile
nominal reads against that independent wire length. Only the diagnostic proof
contains list counters and cumulative A cache snapshots. Never project these
onto a timed pass or substitute requested cache bytes for nominal reads.
"""

from panel import LIMIT, SLOTS, require

LABELS = set(map(str, SLOTS))
CACHE = ("cache_hits", "cache_misses", "cache_read_calls", "cache_requested_bytes", "cache_evictions")
LIST = (
    "directory_lookups",
    "directory_comparisons",
    "directory_key_bytes",
    "list_hits",
    "fence_probes",
    "decoded_list_blocks",
    "block_header_bytes",
    "list_payload_bytes",
    "list_entry_bytes",
    "probe_rows",
    "probe_read_bytes",
    "forecast_read_bytes",
)


def cache_delta(proof, slot):
    if not slot:
        return {}  # No pre-request snapshot for the first query after open.
    before, after = [(row.get("extra") or {}).get("cache") for row in proof[slot - 1 : slot + 1]]
    if before is None or after is None:
        return {}
    delta = dict.fromkeys(CACHE, 0)
    require(len(before) == len(after) == 6, "cache orders")
    for old, new in zip(before, after, strict=True):
        for field, x, y in zip(CACHE, old, new, strict=True):
            require(type(x) is type(y) is int and 0 <= x <= y, "cumulative cache snapshots")
            delta[field] += y - x
    return delta


def list_work(raw, pair):
    extra = raw["extra"]
    meter = extra["reverse"]
    listing = next((x for x in extra["lists"] if x["po"] == pair), None)
    blocks = meter["opened_blocks"]
    expected = (raw["rows"] + 255) // 256 if listing else 0
    require(
        meter["lookups"] == int(bool(extra["lists"]))
        and meter["hits"] == int(bool(listing))
        and meter["comparisons"] >= meter["lookups"]
        and meter["fence_probes"] == 0
        and meter["block_headers"] == blocks == expected,
        "full posting traversal",
    )
    keys = 16 * meter["comparisons"]
    fields = dict(
        directory_lookups=meter["lookups"],
        directory_comparisons=meter["comparisons"],
        directory_key_bytes=keys,
        list_hits=meter["hits"],
        fence_probes=meter["fence_probes"],
        decoded_list_blocks=blocks,
        block_header_bytes=24 * blocks,
        list_payload_bytes=0,
    )
    if listing is None:
        require(raw["read_bytes"] >= keys, "missing directory charge")
        return fields
    payload = listing["bytes"] - 40 - 24 * blocks
    require(
        payload >= 0 and raw["read_bytes"] == keys + 8 + 24 * blocks + payload,
        "list payload and nominal read mismatch",
    )
    sample, cost = listing["probe_rows"], listing["probe_read_bytes"]
    return dict(
        fields,
        list_payload_bytes=payload,
        list_entry_bytes=listing["bytes"],
        probe_rows=sample,
        probe_read_bytes=cost,
        forecast_read_bytes=min(LIMIT, cost * listing["subjects"]) // sample,
    )


def explain(packet, start, events):
    proof = start.get("proof", {}).get("log", [])[1:]
    for row in events:
        if row["label"] not in LABELS:
            continue
        i = row["slot"] % len(packet["queries"])
        query = packet["queries"][i]
        op = next(iter(query))
        pair = query["scan"][1:] if op == "scan" else query["reverse"][::-1]
        known = row["verdict"] == "completed"
        count = row["rows"] if known else None
        emitted = count * (24 if op == "scan" else 8) if known else None
        nominal = row["read_bytes"] if known else None
        evidence = dict.fromkeys((*CACHE, *LIST))
        if known and row["window"] == "proof":
            if row["arm"] == "A":
                evidence.update(cache_delta(proof, i))
            elif row["arm"].startswith("D-lists"):
                evidence.update(list_work(proof[i], pair))
            elif row["arm"].startswith("D-tier"):
                extra = dict(proof[i]["extra"], lists=proof[0]["extra"]["lists"])
                evidence.update(list_work(dict(proof[i], extra=extra), pair))
        yield dict(
            **{
                k: row[k]
                for k in (
                    "name",
                    "pilot",
                    "archived",
                    "trial",
                    "position",
                    "arm",
                    "status",
                    "window",
                    "slot",
                    "label",
                    "verdict",
                )
                if k in row
            },
            op=op,
            rows=count,
            emitted_bytes=emitted,
            nominal_read_bytes=nominal,
            nominal_bytes_per_subject=nominal / count if nominal is not None and count else None,
            nominal_amplification=nominal / emitted if nominal is not None and emitted else None,
            **evidence,
        )


def compare(rows):
    """One dataset at a time. Match pressure estimates to the actual D-fixed query."""

    def key(row):
        return row["trial"], row["window"], row["label"]

    fixed = {key(r): r["nominal_read_bytes"] for r in rows if r["arm"] == "D-fixed" and r["status"] == "ok"}
    for row in rows:
        reference = fixed.get(key(row)) if row["status"] == "ok" else None
        nominal = row["nominal_read_bytes"]
        estimate = row["forecast_read_bytes"]
        yield dict(
            row,
            fixed_read_bytes=reference,
            saved_nominal_bytes=reference - nominal
            if reference is not None and nominal is not None
            else None,
            forecast_over_fixed=estimate / reference if reference and estimate is not None else None,
        )
