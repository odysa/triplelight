# Column admission and break-even

Run from the checkout root with Python 3.10+ and one or two release builds
with the server feature. Use the [same build flags](../README.md) for both
revisions. The baseline creates one temporary external-sort disk base that
both executables must support.

```sh
python3 -m unittest discover -s bench/vldb/admission
RAYON_NUM_THREADS=4 python3 bench/vldb/admission/run.py /tmp/admission.json \
    --binary /path/to/baseline --candidate /path/to/candidate \
    --subjects 200000 --requests 8 --trials 2
```

Omit `--candidate` for single-binary diagnostics. For a smoke run use
`--subjects 10000 --requests 3 --trials 1`. The minimum graph size keeps
every predicate above the 4096-row admission floor. The 32-request maximum
keeps all query parameters distinct within each predicate pair.

## Workload

Fixed-width subject IRIs occupy one contiguous interval in dictionary order.
The key starts 1/16 into that interval. Values normally stop 1/12 before its
end. Each phase introduces a fresh key and value predicate except the last.

| Phase | Value domain and multiplicity |
|---|---|
| dense | One value per subject in the interval |
| density81, density79 | Periodic holes on either side of 80% occupancy, with both endpoints retained |
| far | Dense first half plus one value on the very last subject |
| extra | One extra value on the last subject of the dense value interval |
| mixed | Independent key and value fan-out, including a two-key, three-value subject |
| patchy | Eight populated bands alternating with seven gaps |
| revisit | Return to the dense pair after the six other phases |

All queries join the pair on subject and compute integer COUNT, SUM and
decimal AVG per integer key. Varying HAVING excludes a different key after
aggregation, keeping the join fixed within each phase. An independent
streaming Python oracle reads the generated N-Triples subset, collapses
duplicate triples, enumerates each subject's key × value pairs and builds
typed bindings. Values lie within ±7 so the reference can round the mean
to 28 fractional digits without exceeding the engine's decimal range.
Every response must match the [typed bag digest](../run_queries.py).

## Cache pressure

Use `--pressure` for an alternate graph of eleven dense pairs with different
key and value mappings. Three pairs each receive `--requests` queries, then
eight unrelated pairs receive alternating one and two queries. Finally
each of the first three pairs receives `--requests` new queries. Inspect
the first strategy on each revisit and any cache events to assess retention.

```sh
RAYON_NUM_THREADS=4 python3 bench/vldb/admission/run.py /tmp/pressure.json \
    --binary /path/to/baseline --candidate /path/to/candidate \
    --pressure --subjects 100000 --cache-mib 128 --requests 8
```

`--cache-mib` sets the server cache budget (default 6144 MiB). Only a
fraction goes to columns. Repeat at 1 MiB to exercise fallback and with
the default for a roomy cache. The oracle accepts any execution strategy
that returns the correct answer. This budget is distinct from process RSS.

Use `--shift` in place of `--pressure` at 90 MiB to test sustained changes
in demand on the same graph. Warm two pairs for `--requests` each, then
switch to two unseen pairs for twice that many requests each. At 100,000
subjects the column allowance in this configuration fits two pairs.

## Reading a run

Trial order alternates AB, BA, one fresh server at a time. Statistics finish
before request one. No query warm-ups are discarded. Timings cover loopback
POST through the last response byte. They exclude generation, indexing,
statistics, memory sampling, oracle checks and a separate traced replay.
Filesystem caches may be warm.

Sample and trace arrays follow `queries` in order. `domains` records actual
subject spans, densities, edge counts and multivalued subjects. `joined_rows`
counts bindings before grouping. Each timed process has initial and
per-request RSS in KiB. Linux also reports the process high-water mark,
including statistics. After all trials, another process per binary replays
the full sequence with plan tracing. `cache` contains diagnostics only when
the binary emits `column_cache` events.

Each paired trial records cumulative A minus B milliseconds from the first
request, both overall and reset per phase. Positive means B saved time.
`break_even` is the earliest one-based prefix with strictly positive savings
through the last observed prefix. It is null if B ends tied or behind. A
late crossover has little follow-up evidence. Inspect both orders and the
complete curves before drawing conclusions.
