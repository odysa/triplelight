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

## Results at the frozen revision

The [aggregate report](../../results/optional-compressed-verified/report.json)
covers every assignment. All 423 workers shut down cleanly with a valid
typed scalar and a complete plan. All nine modes agreed on each of 47
counts and matched the 40 frozen lengths where available. Of those
40, the 11 native lengths came from the same engine. At registration
only the 26 typed originals and three blank lengths supplied independent
checks. The seven open queries have no prior length in this study.
These 47 projections are a separate diagnostic from SELECT completion.

The table counts queries with fewer, equal and more scalar probes
than direct lookup. Cursor reproduced scalar work. Auto reproduced
the packed totals, including every accepted intersection. Joining
each row of probes to the same source shows that point reads improve
on the ordered consumer in 34 cases, tie in eight and lose in five,
under each of the four source policies.

| Consumer | Root source | Probes | Fewer | Equal | More |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | Scalar | 50,462,414 | 0 | 47 | 0 |
| Ordered | Scalar or cursor | 52,089,641 | 7 | 7 | 33 |
| Ordered | Packed or auto | 52,000,965 | 10 | 5 | 32 |
| Point reads | Scalar or cursor | 46,446,165 | 12 | 7 | 28 |
| Point reads | Packed or auto | 46,357,489 | 15 | 5 | 27 |

Most queries paid more probes than direct lookup even under point
reads. The 11 native queries account for 3,948,035 of the 4,016,249
net scalar savings despite five wins and six losses there. All three
blank cases lost. The seven open cases saved 984 net probes with
two wins and five losses. Aggregates and case counts answer different
questions under this concentration of work.

### Reader outcomes

Each ordered or point consumer activated on 44 cases. Three typed
cases had no reader request. Forced packed access accepted four typed
cases and declined 40 before emitting any root. Auto chose the cursor
seven times and attempted 37 intersections, four accepted and 33
declined. All four combinations of those consumers and packed or auto
sources show the same physical counters. In each combination the four
successful intersections emitted 297 live roots. Eight sparse postings
containing 295,607 rows took 611,628 bytes to build in total. Readers
reported 638,943 payload bytes over 298,240 frame rows, of which 294,144
used masks and 4,096 were decoded. They reported no donor rows.
These operations replaced 88,676 counted probes. Compressed projection
itself has a cost outside that scalar count.

A separate [post hoc audit](../../results/optional-compressed-verified/admission.json)
uses only the existing forced and auto receipts. It checks necessary
conditions for cold, full posting construction at the frozen worker
revision. The selective filter and multi-list streaming switches were
unset. No posting persisted from an earlier request. Use the shortest
and longest exact input lengths and the most generous admission limit
over all four indexes. The full reader requires at least 512 rows per
list and a longest list at most 16 times the shortest. A single payload
can use at most half the pool after directory overhead, less the posting
header. The largest possible payload here was 294,424 bytes. Even a dense
bitmap needs one bit for each distinct ID. A sparse posting charges
four bytes per boundary ID. An interior lane contains 256 distinct IDs,
so the difference from the previous upper fence is at least 256.
The width bound after subtracting one is at least eight bits per value.
Thus the same one-bit minimum is conservative for either layout.

| Violated necessary conditions among 40 declines | Queries |
| --- | ---: |
| Length ratio only | 20 |
| Length ratio and minimum length | 4 |
| Length ratio and payload capacity | 5 |
| All three | 2 |
| Payload capacity only | 3 |
| None identified by these bounds | 6 |

The bounds exclude 34 cases, including all seven where auto chose
the cursor. Six declines remain unexplained by these conditions.
The receipt does not identify which guard ran first. Removing any
one guard cannot establish that a posting would fit or be preferable.

### Memory observations

The direct median and maximum query reservations were 128 and 512
bytes. All eight other controls had median 160 and maximum 720 bytes.
Each control recorded 141 operator output rows across 47 SELECT COUNT
requests, counting a row at each enclosing operator boundary. All
reported zero flat join rows, spill bytes, query reservation refusals
and remaining reservations. Posting pools summed to 2,260,992 bytes
per worker. The largest observed single posting workspace request
was 276,876 bytes including scratch.

The 5,712 paired process samples were all available. Across the nine
controls, lower medians of sampled maximum RSS ranged from 1,099,628,544
to 1,103,167,488 bytes. The overall sampled maximum was 1,150,877,696
bytes. Median sampled growth above the first observation ranged from
8,486,912 to 8,650,752 bytes, with a maximum of 21,381,120 bytes.
The largest sampled physical footprint was 1,148,536,176 bytes.
This whole-process observation and the query reservation ledger have
different scopes. Neither establishes a peak for the reader alone.

Replay the admission audit with the original private archive and
the byte-identical aggregate report.

```sh
python3 -B "$B/factor_compressed_admission.py" "$CHECKOUT" "$R" "$OUT/private" \
  "$OUT/report.json" "$OUT/admission.json"
cmp "$P/report.json" "$OUT/report.json"
cmp "$P/admission.json" "$OUT/admission.json"
```
