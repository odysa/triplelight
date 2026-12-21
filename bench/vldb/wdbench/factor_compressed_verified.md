# Checking compressed OPTIONAL roots on the mapped WDBench graph

The [static census](factor_compressed.md) finds 47 derived
COUNT requests with two or three mandatory unary constraints
on a common root. A projection change can avoid a large SELECT
answer. It cannot establish that the original SELECT would fit
the same budget. This diagnostic keeps every eligible case and
keeps different kinds of evidence separate.

## Evidence before and after

```mermaid
flowchart LR
    subgraph Before
        A[Generated degree maps] --> B[Known scalar and mandatory work]
        B --> C[Paired plain and traced processes]
    end
    subgraph After
        D[All 47 pinned requests] --> E[Freeze assignment and reference tier]
        E --> F[Fresh traced process per request and mode]
        F --> G[Private typed response and worker ledger]
        F --> H[Process sampling and posting events]
        G --> I[Aggregate agreement and work by tier]
        H --> I
    end
```

## Registration

The [schedule](../../results/optional-compressed-verified/schedule.json)
fixes 423 requests. The plan digest is
`cf6dc89fe61130534ae5cae295ba33bd7e55148adc99b63ceba1d74b5b75937b`.
The schedule file SHA-256 is
`b2ac7f7e7c4d0f386a05977dc75b64d652d599a098cd5d7e869ed5eb06115de7`.
Use the [same body and graph mapping](factor_verified.md).
Establish these tiers from the original receipts before testing.

| Tier | Requests | Expected result available at registration |
| --- | ---: | --- |
| typed | 26 | Original Jena and embedded typed bags agree |
| blank | 3 | Original complete lengths agree, blank-node labels prevent a typed comparison |
| native | 11 | A completed embedded count of rows over the output cap, no independent length |
| open | 7 | Prior embedded memory refusal and no independent length |

Validate a single nonnegative canonical `xsd:integer` binding with
the correct result and variable structure on every successful
reply. Check any frozen length. Check agreement among all returned
integer values in each case and count missing comparisons.
Agreement within this engine supplies a consistency check only.
Any later independent study keeps its own registration and
does not change the labels or denominator here.

Sort by the original case rank. Assign zero-based ranks to nine
strides by residue. Use direct with a scalar mandatory scan,
then ordered and point-read schedules each with scalar, forced
cursor, forced packed and auto access, in that order. Rotate
the nine controls left once per stride. Within a stride visit
every assigned request of one control in ascending rank order
before proceeding to the next control. Clear all inherited
experiment settings. Set the same [isolated posting controls](factor_compressed.md)
on every invocation, with a single Rayon thread, planner and
posting traces, and the runtime budget ledger enabled.

Use the pinned four-order disk graph read-only. Confirm its
manifest both before and after and the triple count at each
start. Launch one worker at a time, with a fresh process for
every request. Process-local posting state starts afresh.
The shared OS file cache persists across starts. Leave it
untouched. Use 64 MiB cache, 128 MiB query budget, 64 MiB
scratch monitoring, a three-second query timeout, two seconds
of supervisor grace and a sixty-second startup ceiling.
Stop new attempts with 90 seconds left or less than 15 GiB
plus the scratch allowance free. Record every unstarted
assignment and every refusal. Do not retry or replace
attempts. Publish no timings.

## Validation and memory scope

Retain private raw replies, observations, decisions, traces and
resource ledgers. Replay the full source schedule, validate
each available budget report including unwind and spill cleanup,
and publish only digests and aggregates. Distinguish a forced
cursor, an attempted packed reader that declines, a failed
reservation and an unconfirmed interrupted plan. Include
projection work observed before refusal or cancellation.
A committed scalar includes no partial projection.

Check matching successful pairs with plans and clean exits.
The scalar and compressed source must give the same OPTIONAL
work after subtracting mandatory probes. Each accepted
intersection eliminates a seek per key of the smallest list
and possibly its terminal seek. Cross-check the [ordered and
point-read identities](factor_follow.md) for like sources.
For three-way intersections the planner exposes the smallest
and largest lengths. Bound the sum of input lengths by counting
the third length between them. Keep the direct comparator,
all probe increases, and all unavailable pairs.

Record query reservations separately from per-pool posting
limits, attempted workspace, posting bytes and external memory
samples. A worker's RSS includes executable pages, allocator
state, mappings, caches, scratch and live results. On Darwin
read the owned child's [rusage_info_v2 fields](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/resource.h)
through the [same process meter](factor_race.md). The
[Darwin task ledger](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/kern/bsd_kern.c#L1209-L1212)
reports resident size and physical footprint separately.
Sample immediately before and after the request and at
approximately 10 ms intervals during the scratch watch.
Preserve unavailable observations. Report the lower median
and maximum of per-request sampled maxima and growth above
the first sample. Sampling can miss transient allocations.
These are lower bounds on process peaks during observation.
They do not isolate the operator's resident contribution or
give a whole-run peak. No process measurement is added to
the query budget.

## Reproduction

Build the runtime-probe ID worker at
`ea1d7b4c148fb5efa72aaa32727e91e43ee525c2` using the
[original recipe](factor_verified.md). Use the same pinned
sources and graph, an empty private output location and an
allocated UTC window. Set `STOP` to the cutoff formatted
as `YYYY-MM-DDTHH:MM:SS`. Collection uses Darwin. Reduction
and registration use the archived inputs without a live store.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-compressed-verified
R=bench/results/vldb-wave75
S="$B/factor_compressed_verified.py"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --private "$OUT/private" --worker "$WORKER" --store "$STORE" --stop "$STOP"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" --private "$OUT/private"
python3 -B -m unittest discover -s "$B" -p test_factor_compressed_verified.py
```
