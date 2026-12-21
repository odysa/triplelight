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
