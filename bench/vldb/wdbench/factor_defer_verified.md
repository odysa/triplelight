# Matched OPTIONAL schedules on 47 WDBench COUNT mirrors

The [initial replay](factor_compressed_verified.md) tested eight
ordered controls and a direct consumer using the scalar source.
Two [independent](factor_hdt.md) and [synthetic](factor_source.md)
checks address different limitations. The former computes lengths
without using engine answers. The latter isolates the degree
consumer with a matched source. The new replay crosses the
[delayed schedule](factor_defer.md) and all previous consumers
with each of the four prior source policies. The input still
consists of derived scalars. They cannot establish completion
of the original SELECT bags.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[47 derived counts] --> B[Direct with scalar roots]
        A --> C[Ordered and eager on four sources]
        B --> D[Historical lengths and prior status]
        C --> D
    end
    subgraph After
        E[Same 47 counts] --> F[Four source policies]
        F --> G[Direct, ordered, eager and delayed]
        G --> H[Preserve all 752 receipts]
        I[Independent HDT lengths] --> J[Score only after capture]
        H --> J
        K[Original 423 receipts] --> L[Replay overlapping controls]
        H --> L
    end
```

## Registration

Freeze all earlier syntax and reference tiers. The
[registration](../../results/optional-defer-verified/schedule.json)
has SHA-256
`7072010f6b15af8c9c582c2bd63dd116d3e0fdfe16db751ba64e7fd59ac836f4`.
Its ordered assignment digest is
`341851ff1ce69c24a40cbc41286c27f29ac173e662f3c0b30e7277140dabb51e`.
Both were recorded before either earlier graph check. The native
worker revision is `09689f67fdbb7281f0d06e391067beb90e9215e9`.
Use the same store, source floors, cost scores, scratch budget,
worker scope and switches as the preceding experiment. There
are 26 typed controls, three blank-node length controls, eleven
prior native lengths and seven earlier memory refusals.
Even if an HDT answer later becomes available, retain those
original groups.

Number requests by their rank in the existing assignment.
For each of sixteen zero-based offsets take the strided batch
starting at that offset and rotate the complete control list
by that offset. Run one low-priority process at a time. Open
a fresh worker for every assignment, using a shared operating
system file cache. Each worker gets the same 3 second query
limit and 2 second supervisor grace, 60 second startup limit,
128 MiB query budget, 64 MiB cache setting and 64 MiB private
scratch limit. Leave the last 90 seconds empty for starting
new requests. Stop below 15 GiB plus the scratch allowance.
Retain every outcome, including unsupported and invalid
answers, all admission refusals, timeouts, pressure stops,
recoveries, shutdown failures and control disagreements.

Sample the worker's resident bytes and physical footprint
before and after each request and every ten milliseconds
while waiting. The observed maxima are lower bounds over the
process sample interval. They include the worker baseline and
memory-mapped pages. They are distinct from peak simultaneous
query reservations, posting workspace and retained pool limits.
The shared operating-system file cache is not reset. The
embedded worker supplies packed projection counters only.
They exclude scalar posting traffic, dictionary reads and
whole-query index bytes. Keep those distinctions when comparing
with synthetic byte controls. Make no latency claim.

## Scoring

The [supervisor](factor_defer_verified.py) sends one COUNT
mirror to the native worker and no expected answer. Verify
canonical typed nonnegative integer output and replay the
same worker budget and projection ledgers. Heads or descriptor
refusal leaves the query in the outcome denominator and outside
the probe comparison. Compare independent HDT counts only
after the native archive is closed. A reference failure is
explicitly unsupported for independent scoring. It cannot
be filled by a prior engine cardinality.

For each of the nine overlapping controls per request, report
whether both completed and matched on the answer, actual source,
logical probes and projection counters. Count sample-dependent
RSS separately. The direct cursor control supplies the scalar
work with full mandatory counters. Check that dropping those
extra fields reproduces direct scalar work. Compare each consumer
across sources by removing common mandatory work, including
dead keys and terminal seeks. Keep actual planner choices,
reader declines and accepted empty intersections distinct.

Compare direct, ordered and delayed under the same actual
producer only on complete equal counts. Report an explicit
inactive, different-source, incomplete or disagreement label
otherwise. Include accepted empty domains in the active probe
totals. The logical 3/2 inequality applies under the narrow
conditions of the [proof](factor_defer.md). A lower scalar price
need not imply lower resident bytes or lower decoder work.

Public artifacts contain aggregate counters and digests only.
Keep raw terms, result bags, assignments and process logs
private. Reproduction requires the independently sealed earlier
archives and local graph permissions.

Record all-mode agreement separately from independent checks.
Divide the delayed scalar probe count by the smaller matched
direct or ordered count for each active triple, round up to
millionths, and report the lower median and maximum. This
keeps inactive and incomplete cases out of both the numerator
and denominator. The active mandatory component always pays
at least one probe.

## Reproduction

Use the [same native worker build](factor_verified.md) at
the registered revision. Set `EARLY` to the private 423-attempt
archive and `HDT` to the private independent response archive.
The capture command accepts neither reference location.
Use an empty output directory, a fresh worker per request
and an allocated stop time in UTC.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-defer-verified
R=bench/results/vldb-wave75
S="$B/factor_defer_verified.py"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/schedule.json"
cmp "$OUT/schedule.json" "$P/schedule.json"
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --private "$OUT/private" --worker "$WORKER" --store "$STORE" --stop "$STOP"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" \
  --private "$OUT/private" --prior "$EARLY" --hdt "$HDT" \
  --comparison bench/results/optional-compressed-verified/report.json
python3 -B -m unittest discover -s "$B" -p test_factor_defer_verified.py
```

## Recorded replay

Every completed result in the
[full report](../../results/optional-defer-verified/report.json)
was one canonical integer binding equal to the independent HDT
cardinality. Two reductions gave SHA-256
`b42a73c9ffc38bfc01396cd833545c1ec68f1d5ca10bec9d3d027790cd7c7190`.
The report also commits to the native binary and private archive.
Hashes of sampled memory and fresh workers can vary on another
run. Keep all 752 assignments when comparing reports.

| Earlier evidence for the original SELECT | Cases | Assignments | HDT matches | Timeouts | All sixteen complete |
|---|---:|---:|---:|---:|---:|
| Typed Jena bags | 26 | 416 | 416 | 0 | 26 |
| Blank-node lengths | 3 | 48 | 48 | 0 | 3 |
| Native lengths | 11 | 176 | 151 | 25 | 8 |
| Memory refusals | 7 | 112 | 112 | 0 | 7 |
| Total | 47 | 752 | 727 | 25 | 44 |

All three partial cases came from the eleven native lengths.
Their completed controls agreed. The earlier 423 assignments
contribute 407 identical matches on the captured answer, actual
source, logical probes and projection events. Sixteen timed out
on replay. Leave these gaps open. No successful earlier receipt
is substituted.

| Timeouts in 47 attempts | Scalar | Cursor | Packed | Auto |
|---|---:|---:|---:|---:|
| Direct | 3 | 2 | 2 | 3 |
| Ordered | 3 | 3 | 3 | 2 |
| Eager | 1 | 1 | 0 | 0 |
| Delayed | 1 | 0 | 0 | 1 |

### Matched work

For each producer policy, 38 nonempty and three empty active
domains gave a complete direct, ordered and delayed comparison.
Three inactive and three incomplete cases stay outside the
work table. The minimum column adds the smaller of direct and
ordered **per case**. Each number is a logical scalar probe
count. Packed posting work is separate. Pooling the 47 raw
per-mode totals would compare different completed subsets.

| Producer policy | Direct | Ordered | Per-case minimum | Delayed |
|---|---:|---:|---:|---:|
| Scalar | 13,159,117 | 13,794,447 | 13,069,645 | 12,817,353 |
| Cursor | 13,159,117 | 13,794,447 | 13,069,645 | 12,817,353 |
| Packed | 13,070,441 | 13,705,771 | 12,980,969 | 12,728,677 |
| Auto | 13,070,441 | 13,705,771 | 12,980,969 | 12,728,677 |

The aggregate hides frequent losses. In each row delayed used
more probes than the per-case minimum on **24 of 41**, tied
seven and used fewer on ten. The lower median ratio was 1.000896
and the largest 1.104839, rounded up. The 252,292 aggregate
saving comes from the magnitude of the gains. Against ordered
alone, delayed used fewer on 34 and tied seven. Against direct,
it won 13, tied four and lost 24. The seven earlier memory
refusals contribute 8,563,970 delayed scalar probes and only
1,670 savings against their per-case minimum. These derived
counts leave the large SELECT delivery costs intact.

### Memory and physical controls

For the delayed consumer the paired scalar and packed controls
have 46 complete pairs. Four used fewer probes and 42 tied.
The packed reader accepted four, declined 40 and was ineligible
on three of its 47 assignments. The paired saving of 88,676
scalar probes leaves the measured query reservation unchanged
in all 46 comparisons. Sampled peak RSS increased on 33, tied
one and decreased on twelve. Sampled growth increased on 38,
tied one and decreased on seven. Across all assignments 14,267
process samples were available with no missing samples. The
largest observed RSS was 1,114,390,528 bytes and the largest
query reservation was 720 bytes. The worker and its mapped
pages dominate these distinct scopes. These observations cannot
establish a runtime or physical-byte improvement.
