"""Reconcile the acquisition's distinct-word and repeated-fetch accounting."""

from collections import namedtuple

from evidence import BASE, HEADER, Stage, csv_bytes, data, population, require
from timing import strata

Record = namedtuple("Record", ["iteration", *HEADER[1:]])
LOSS_HEADER = "arm measure predicate control observed added_bytes"
SUMMARY = (
    "predicates n g answers fields inverse_words s_span s_fetches e_span e_fetches "
    "h_span h_fetches a_span a_fetches skipped_groups skipped_ones span_bytes "
    "fetches_bytes tile_probes peak_scratch peak_with_receipts"
)
FIXED = (
    "s_values s_span e_values e_span cells fields inverse_words straddles neighbor_words "
    "equal uniform complete singleton_frame regular_frame tiles_bytes blocks_bytes "
    "lane_bytes mode_bytes long_objects scratch_bytes"
).split()


def costs(r):
    return (
        8 * (r.s_span + r.e_span + r.h_span + r.a_span + r.inverse_words),
        8 * (r.s_fetches + r.e_fetches + r.h_fetches + r.a_fetches + r.inverse_words),
    )


def records(rows, old=False):
    result = []
    for raw in rows:
        r = Record(*raw, *((0,) * 7 if old else ()))
        require(
            r.fields + r.equal + r.uniform + r.complete + r.singleton_frame + r.regular_frame
            == r.n,
            "partition",
        )
        require(
            r.scratch_bytes == r.tiles_bytes + r.blocks_bytes + max(r.lane_bytes, r.mode_bytes),
            "scratch",
        )
        require(
            r.s_values == r.n
            and r.s_span <= r.s_fetches
            and r.e_span <= r.e_fetches
            and r.h_span <= r.h_fetches
            and r.a_span <= r.a_fetches,
            "coverage",
        )
        result.append(r)
    return result


def measures(rows, control, overall):
    totals = dict(zip(HEADER, map(sum, zip(*rows, strict=True)), strict=True))
    result = {k: v for k, v in totals.items() if k in HEADER[11:35] + HEADER[36:42]}
    scratch = max(r.scratch_bytes for r in rows)
    result.update(
        predicates=len(rows),
        n=totals["n"],
        g=totals["g"],
        answers=totals["answer"],
        peak_scratch=scratch,
        peak_with_receipts=scratch + rows[0].receipt_heap,
        tile_probes=8 * (totals["fields"] + totals["neighbor_words"]),
    )
    if overall:
        result["catalog_bytes"] = rows[0].catalog_words * 8
    for index, name in enumerate(("span", "fetches")):
        values = [costs(r)[index] for r in rows]
        delta = [val - costs(c)[index] for val, c in zip(values, control, strict=True)]
        result[name + "_bytes"] = sum(values)
        result[name + "_delta"] = sum(delta)
        for sign, count in (
            ("loss", sum(x > 0 for x in delta)),
            ("tie", delta.count(0)),
            ("win", sum(x < 0 for x in delta)),
        ):
            if count:
                result[name + "_" + sign] = count
        if overall:
            result[name + "_with_catalog"] = sum(values) + result["catalog_bytes"]
    return result


def reconcile(stage, selected, tables):
    declared = stage.report["results"]
    checks, losses = [], []
    control = tables["guard"]
    for arm, rows in tables.items():
        for r, c in zip(rows, control, strict=True):
            for measure, old, new in zip(("span", "fetches"), costs(c), costs(r), strict=True):
                if new > old:
                    losses.append((arm, measure, r.predicate, old, new, new - old))
        for key, ids in strata(selected).items():
            got = measures([rows[i] for i in ids], [control[i] for i in ids], key == "all")
            require(got == declared[arm][key], arm + " " + key + " trace report")
            checks.append((arm, key, *(got[k] for k in SUMMARY.split())))
    raw = csv_bytes(LOSS_HEADER, losses)
    stage.table("losses", raw)
    if stage.name == "mini":
        require(data("fixture-losses") == raw, "fixture losses")
    for index, name in enumerate(("span", "fetches")):
        g, s, a, j = [sum(costs(r)[index] for r in tables[arm]) for arm in BASE]
        effect = dict(
            stream_minus_guard=s - g,
            anchors_minus_guard=a - g,
            joint_minus_stream=j - s,
            joint_minus_anchors=j - a,
            interaction_bytes=j + g - s - a,
            joint_minus_guard=j - g,
        )
        require(effect == declared["effects"][name], "factor effects")
    return csv_bytes("arm cohort " + SUMMARY, checks)


def validate(stage, tables):
    tag = "fixture-geometry" if stage.name == "mini" else "geometry"
    geometry = stage.table("geometry", data(tag))
    markers = [list(map(int, r.split(b","))) for r in geometry.splitlines()[1:]]
    sample = []
    for i, (geo, g, s, a, j) in enumerate(zip(markers, *(tables[x] for x in BASE), strict=True)):
        p, stride, ss, sf, es, ef = geo
        require(
            g.predicate == p and g.s_span == ss and g.e_span == (es if g.e_values else 0),
            "axis geometry",
        )
        require(g.fields <= 2 * (g.n - g.g), "non-unit upper bound")
        require(
            all(getattr(x, k) == getattr(g, k) for k in FIXED for x in (s, a, j)), "guard policy"
        )
        require(
            s.s_fast == j.s_fast == sf
            and s.e_fast == j.e_fast == (ef if g.e_values else 0)
            and s.s_fetches == j.s_fetches == ss
            and s.e_fetches == j.e_fetches == g.e_span,
            "packed axes",
        )
        require((a.s_fetches, a.e_fetches) == (g.s_fetches, g.e_fetches), "scalar axes")
        require(
            g.h_span == s.h_span
            and s.h_values == g.h_values
            and g.h_values == j.h_values + j.skipped_ones,
            "H conservation",
        )
        require(
            (a.h_span, a.h_values, a.skipped_groups, a.skipped_ones, a.a_span, a.a_fetches)
            == (j.h_span, j.h_values, j.skipped_groups, j.skipped_ones, j.a_span, j.a_fetches),
            "jump agreement",
        )
        require(
            j.h_fetches <= min(a.h_fetches, s.h_fetches) <= g.h_fetches
            and j.skipped_groups <= j.skipped_ones <= g.equal,
            "skips",
        )
        if i % 97 == 0 and g.g <= 8192 and g.n > 1 << g.b:
            sample.append((i, p, g.g, stride))
    if stage.name == "trace":
        require(
            stage.report["sentinels"]
            == {"frames": len(sample), "labels": sum(x[2] for x in sample)},
            "sample",
        )
    return csv_bytes("ordinal predicate g stride", sample)


def reports():
    trace = Stage("trace")
    selected = population(trace)
    require(tuple(x[0] for x in trace.reg["jobs"]) == BASE, "trace order")
    tables = {arm: records(trace.records(arm, selected, arm, 1)[0]) for arm in BASE}
    prior = Stage("prior")
    require(prior.pins["guard.tsv"] == trace.reg["prior_guard"], "historical guard")
    history = {}
    for arm in ("scan", "guard"):
        history[arm] = records(prior.records(arm, selected, arm, 1)[0], old=True)
    for r, c in zip(tables["guard"], history["guard"], strict=True):
        require(r[:8] == c[:8] and r[9:36] == c[9:36], "guard drift")
    results = []
    for arm, rows in history.items():
        current = measures(rows, history["scan"], True)
        summary = prior.report["observed"][arm]
        old = summary["groups"]["all"]
        for key, field in (
            ("span_bytes", "payload_bytes"),
            ("fetches_bytes", "fetch_bytes"),
            ("peak_with_receipts", "peak_scratch_with_receipts"),
            ("tile_probes", "tile_probe_bytes"),
            ("fields", "fields"),
        ):
            require(current[key] == old[field], arm + " prior " + key)
        for kind, plural in (("win", "wins"), ("loss", "losses"), ("tie", "ties")):
            prefix = "span_" + kind
            require(
                current.get(prefix, 0) == summary["against_scan"].get("span_" + plural, 0),
                "prior span",
            )
        results.append((arm, *(current[k] for k in SUMMARY.split())))
    return {
        "trace": reconcile(trace, selected, tables),
        "sample": validate(trace, tables),
        "prior": csv_bytes("arm " + SUMMARY, results),
    }
