"""Independent reduction of native samples, process receipts and clock intervals."""
from decimal import Decimal
import json
import math

import facts as f
from facts import need, nat, same


def phase_samples(raw, writer, transport, phase, duration):
    header, *data = raw.splitlines(keepends=True)
    need(header == ("\t".join(f.SAMPLE)+"\n").encode() and len(data) >= 2, "trace header")
    roles = {"dictionary"} if phase == "map" else {"producer", "writer"}
    if transport == "pipe":
        roles.add("importer")
    rows = []
    for line in data:
        values = tuple(map(int, line.split()))
        need(line == ("\t".join(map(str, values))+"\n").encode() and min(values) >= 0, "trace grammar")
        rows.append(values)
    # Reconstruct sample maxima from columns. A sum of marginal peaks would
    # silently move nonconcurrent processes or files onto the same time point.
    vectors = dict(zip(f.SAMPLE, zip(*rows, strict=True), strict=True))
    times = (0, *vectors.pop("elapsed_ns"))
    gaps = [b-a for a, b in zip(times, times[1:])]
    need(min(gaps) > 0 and times[-1] <= duration, "sample order")
    free = vectors.pop("free_B")
    positive = {k: sum(x != 0 for x in vectors[k+"_rss_B"]) for k in f.ROLES}
    need({k for k, count in positive.items() if count} == roles, "role coverage")

    def total(keys):
        return tuple(map(sum, zip(*(vectors[k] for k in keys), strict=True)))

    need(total([r+"_rss_B" for r in f.ROLES]) == vectors["rss_sum_B"], "concurrent RSS")
    for unit in f.UNITS:
        need(total([k+"_"+unit for k in f.KINDS]) == vectors[unit], "concurrent storage")
        vectors["scratch_"+unit] = total(["codes_"+unit, "other_"+unit])
        vectors["transient_"+unit] = total(["staged_"+unit, "scratch_"+unit])
    last = {k: v[-1] for k, v in vectors.items()}
    peaks = {k: max(v) for k, v in vectors.items()}
    cap = f.DICT+f.IMAGE[writer]+(f.CODES if transport == "file" else 0)
    need(min(free) >= 512 << 20 and peaks["rss_sum_B"] < 17 << 30 and
         peaks["logical_B"] <= cap+(12 << 20), "meter limits")
    if transport == "pipe":
        need(peaks["codes_logical_B"] == 0, "pipe code file")
    need(last["rss_sum_B"] == 0 and last["other_logical_B"] == 0 and last["staged_logical_B"] == 0
         and last["codes_logical_B"] == (f.CODES if transport == "file" else 0)
         and last["image_logical_B"] == (f.IMAGE[writer] if phase == "build" else 0)
         and last["dictionary_logical_B"] == f.DICT and last["metadata_logical_B"] == 692,
         "terminal footprint")
    facts = dict(peaks=peaks, positive=positive, samples=len(data), min_free_B=min(free),
                 maximum_gap_ns=max(max(gaps), duration-times[-1]))
    return facts, last


def account(raw, writer, transport):
    wall_record = f.parse(raw["construction.json"])
    wall = nat(wall_record["wall_ns"], True)
    need(wall <= 21600*10**9 and raw["construction.json"] == f.encode(dict(wall_ns=wall)),
         "construction receipt")
    phases, terminal = {}, {}
    stop = 0
    for label in (["map", "build"] if transport == "file" else ["build"]):
        record = f.parse(raw[label+".json"])
        need(set(record) == {"complete", "begin_ns", "elapsed_ns", "usage"} and
             record["complete"] is True and f.encode(record) == raw[label+".json"], "phase schema")
        start = nat(record["begin_ns"])
        duration = nat(record["elapsed_ns"], True)
        need(stop <= start < start+duration <= wall, "phase order")
        stop = start+duration
        roles = {"dictionary"} if label == "map" else {"producer", "writer"}
        need(set(record["usage"]) == roles, "wait4 roles")
        for process in record["usage"].values():
            need(set(process) == {"done_ns", "exit", "rss_B", "sys_s", "user_s"} and
                 nat(process["done_ns"], True) <= duration and nat(process["exit"]) == 0 and
                 nat(process["rss_B"], True), "wait4 exit or resources")
            need(all(type(process[key]) is float and math.isfinite(process[key]) and
                     0 <= process[key] <= 216_000 for key in ("sys_s", "user_s")), "wait4 CPU")
        samples, terminal[label] = phase_samples(raw[label+".tsv"], writer, transport, label, duration)
        phases[label] = record | samples
    peak = {k: max(v["peaks"][k] for v in phases.values()) for k in phases["build"]["peaks"]}
    return wall, phases, peak, terminal


def producer(raw, writer, transport):
    data = raw["producer.stderr"]
    if transport == "pipe":
        need(f.sha(data[:128]) == f.MAP_LOG, "pipe map log")
        data = data[128:]
    else:
        need(f.sha(raw["dictionary.stderr"]) == f.MAP_LOG and not raw["dictionary.stdout"], "map log")
    first, *scans, last = data.splitlines(keepends=True)
    need(scans == [b"825288511 predicate groups, 1253567798 triples\n"]*4, "HDT scan receipts")
    handoff = f.parse(first)
    preflight = nat(handoff["preflight_ns"], True)
    wanted = dict(dictionary_sha256=f.SHAS["dictionary.unified"], receipt_sha256=f.MAP, preflight_ns=preflight)
    need(first == (json.dumps(wanted, sort_keys=True)+"\n").encode(), "handoff receipt")
    feeder = f.parse(last)
    fixed = dict(format="hdt-pso-v1", variant="derived-55-v1", order="PSO", scope="full",
                 hdt_sha256=f.HDT, codes_sha256=f.SHAS["codes.u64le"], triples_offset=6894095612,
                 pso_sha256=f.ORDERS["PSO"], rows=f.N, bytes=24*f.N, predicates=f.P,
                 source_rows=f.N, source_groups=825288511, canonical_predicates=f.P, terms=364803889,
                 prefix_bits=9, memory_mib=6144, census_passes=1, scatter_passes=3,
                 slab_rows=434418308, charged_bytes=5038014180, scratch_disk_bytes=0)
    clocks = {k: nat(feeder[k], True) for k in (*f.FEED_CLOCKS, "wall_ns")}
    need(last == (json.dumps(fixed | clocks, separators=(",", ":"))+"\n").encode(), "producer schema")
    need(sum(clocks[k] for k in f.FEED_CLOCKS) <= clocks["wall_ns"], "producer clock partition")
    w = f.parse(raw["writer.stderr"])
    elapsed = None
    if writer == "seg":
        elapsed = nat(w["elapsed_ns"], True)
        expected = dict(ok=True, command="build", order="-", rows=f.N, predicates=f.P,
                        bytes=f.IMAGE[writer], elapsed_ns=elapsed)
        need(raw["writer.stdout"] == b"", "SEG writer diagnostics")
    else:
        expected = dict(rows=f.N, bytes=f.IMAGE[writer], frames=f.P, adopted=8271, slots=16649783)
        need(f.sha(raw["writer.stdout"]) == f.LEDGER, "HELD decisions")
    same(w, expected, "writer counters")
    return clocks, preflight, elapsed


def usage_ns(process, key):
    # Report the numerical conversion separately from the original seconds.
    return int((Decimal(str(process[key]))*10**9).to_integral_value())


def metrics(slot, wall, phases, peak, terminal, clocks, preflight, writer_elapsed):
    writer, transport = f.SCHEDULE[slot]
    total = sum(p["elapsed_ns"] for p in phases.values())
    build = phases["build"]["elapsed_ns"]
    users = [process for p in phases.values() for process in p["usage"].values()]
    user, system = (sum(usage_ns(u, key) for u in users) for key in ("user_s", "sys_s"))
    last = terminal["build"]
    result = dict(slot=slot, block=1+slot//4, writer=writer, transport=transport, rows=f.N,
                  wall_ns=wall, rows_per_s=decimal_rate(wall), elapsed_phase_sum_ns=total,
                  phase_gap_ns=wall-total, map_ns=phases["map"]["elapsed_ns"] if "map" in phases else None,
                  build_ns=build, user_ns=user, system_ns=system, logged_cpu_ns=user+system,
                  cpu_per_wall=format(Decimal(user+system)/wall, ".6f"),
                  preflight_ns=preflight, feeder_ns=clocks["wall_ns"], writer_ns=writer_elapsed,
                  build_minus_feeder_ns=build-clocks["wall_ns"],
                  feeder_remainder_ns=clocks["wall_ns"]-sum(clocks[k] for k in f.FEED_CLOCKS),
                  peak_group_rss_B=peak["rss_sum_B"], image_B=f.IMAGE[writer], dictionary_B=f.DICT,
                  samples=sum(p["samples"] for p in phases.values()),
                  maximum_gap_ns=max(p["maximum_gap_ns"] for p in phases.values()))
    result.update({k: clocks[k] for k in f.FEED_CLOCKS})
    for unit in f.UNITS:
        result["pair_"+unit] = last["image_"+unit]+last["dictionary_"+unit]
        for name in ("", "scratch_", "staged_", "transient_"):
            result["peak_"+name+unit] = peak[name+unit]
            result["end_"+name+unit] = last[name+unit]
    return result


def decimal_rate(wall):
    return format(Decimal(f.N*10**9)/wall, ".6f")
