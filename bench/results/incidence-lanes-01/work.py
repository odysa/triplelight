"""Reprice source reads, lane allocation and slot transfers independently."""
from itertools import combinations

from records import ARCHIVE, CONTROLS, HEAD, NEW, PRIOR, heavy, manifest, need, sha, tsv

WORK = ("arm", "staged_frames", "staged_edges", "batches", "source_span_bytes",
        "source_fetch_bytes", "stage_init_bytes", "stage_transfer_bytes",
        "source_plus_stage_bytes", "peak_scratch_bytes", "peak_with_receipts_bytes",
        "catalog_bytes", "tile_probe_bytes", "inverse_fields", "inverse_words", "reused_words")


def ceildiv(n, d):
    return (n+d-1)//d


def route(arm, f):
    if arm.startswith("stage") or (arm.startswith("hybrid") and heavy(f)):
        return "joint", (256 if arm.endswith("256") else 2048)
    if arm in NEW:
        return ("joint" if 4*f.g > f.n else "guard"), 0
    return arm, 0


def staging(arm, current, tables, index):
    backend, w = route(arm, current)
    original = tables[backend][index]
    n, block = current.n, 1 << current.b
    q = ceildiv(n, block)
    if current.singleton_frame or current.regular_frame:
        w = 0
    if w:
        need(q <= 1024, "too many lanes")
        expected = (w, 4*q*w, n, (q-1)*ceildiv(block, w)+ceildiv(n-(q-1)*block, w),
                    n, n, original.fields+original.straddles-original.inverse_words)
        need(expected[-1] >= 0, "negative register reuse")
    else:
        expected = (0,)*7
    need(current[-8:-1] == expected, arm+" lane accounting")
    need(current.scratch_bytes == current.blocks_bytes+current.tiles_bytes+current.lane_bytes+4*q*w,
         arm+" scratch allocation")
    if arm in NEW:
        restored = current._replace(scratch_bytes=current.scratch_bytes-4*q*w)
        need(restored[:-8] == original[:-8], arm+" changed source work")


def costs(row):
    span = 8*(row.inverse_words+row.s_span+row.e_span+row.h_span+row.a_span)
    fetch = 8*(row.inverse_words+row.s_fetches+row.e_fetches+row.h_fetches+row.a_fetches)
    need(span <= fetch, "more covered words than fetches")
    return span, fetch, row.scratch_bytes, fetch+row.stage_bytes+4*(row.stage_reads+row.stage_writes)


def corroborate(stage, tables):
    geo = [tuple(map(int, r.split())) for r in stage.table("geometry").splitlines()[1:]]
    for row, descriptor in zip(tables['guard'], geo, strict=True):
        p, _, s, _, e, _ = descriptor
        need(row.predicate == p and row.s_span == s and row.e_span == e*bool(row.e_values),
             "axis geometry")
    if stage.name == 'mini':
        return
    pins = manifest(ARCHIVE/"prior.sha256", PRIOR)
    need(pins["geometry.tsv"] == stage.pins["geometry.tsv"], "historical descriptors")
    for arm in CONTROLS:
        # Historical rows have seven fewer work fields and a smaller receipt.
        head = HEAD[:-8]+["variant"]
        rows = (r[:8]+(8604*320,)+r[9:-8]+(r.variant,) for r in tables[arm])
        need(sha(tsv([head])+tsv(rows)) == pins[arm+".tsv"], arm+" historical trace")


def reconstruct(stage, tables):
    corroborate(stage, tables)
    baseline = list(map(costs, tables['guard']))
    losses = [("arm", "measure", "predicate", "guard", "observed", "added_bytes")]
    columns = ("span", "fetches", "scratch", "source_plus_stage")
    summary = stage.report["results"]
    products = []
    for arm, rows in tables.items():
        totals = [0]*4
        for i, row in enumerate(rows):
            staging(arm, row, tables, i)
            for j, value in enumerate(costs(row)):
                totals[j] += value
                old = baseline[i][j]
                if value > old:
                    losses.append((arm, columns[j], row.predicate, old, value, value-old))
        reported = summary[arm]['all']
        for column, amount in zip(columns, totals, strict=True):
            need(amount == reported[column+"_bytes"], arm+" "+column)
        volume = sum(r.stage_items for r in rows)
        active = sum(r.stage_width != 0 for r in rows)
        peak = max(r.scratch_bytes for r in rows)
        init = sum(r.stage_bytes for r in rows)
        tiles = 8*sum(r.fields+r.neighbor_words for r in rows)
        need(totals[3] == totals[1]+init+8*volume and active == reported["staged"]
             and peak == reported["peak_scratch"] and tiles == reported["tile_probes"]
             and peak+rows[0].receipt_heap == reported["peak_with_receipts"], "stage totals")
        products.append((arm, active, volume, sum(r.stage_batches for r in rows),
                         totals[0], totals[1], init, 8*volume, totals[3], peak,
                         peak+rows[0].receipt_heap, 8*rows[0].catalog_words, tiles,
                         sum(r.fields for r in rows), sum(r.inverse_words for r in rows),
                         sum(r.stage_reuse for r in rows)))
    need(tsv(losses) == stage.table("losses"), stage.name+" complete trace loss ledger")
    for measure in ("span", "fetches", "source_plus_stage"):
        key = measure+"_bytes"
        for x, y in combinations(CONTROLS+NEW, 2):
            difference = summary[y]["all"][key]-summary[x]["all"][key]
            need(difference == summary["effects"][measure][y+"_minus_"+x], "work differences")
    return [WORK, *products], len(losses)-1
