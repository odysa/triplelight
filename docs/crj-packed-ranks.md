# Packed ranks for closed-prefix SCC search

See the [same-boot GCP ablation](crj-packing-ablation.md) for the controlled comparison.

`TL_CRJ=meeting TL_CRJ_CLOSED=packed` is an explicit ablation of the
[closed-prefix count and row plans](crj-closed.md). The gate, active graph,
candidate IDs, traversal order, component representatives, target order
and bag semantics are unchanged. Only the marks and two traversal stacks
switch rank representation. The default and the `count` control retain
native indices.

## Width proof and reservation

For $D$ candidate terms, every vertex rank, active stack position and
lowlink is in $[0,D)$. The seek cursor and the successor-with-deletion
structure can also store $D$. Each maximum code can mark a missing stack
entry or absent component. These fields only admit actual positions and
the missing code. Neither field uses a one-past cursor. The layout rule
chooses two bytes for $D\le 65{,}535$, four for larger values up to
$2^{32}-1$, then native width. A numeric RDF term ID never enters a
narrow field.

The transition rules use order comparisons, minimum, indexed access and
increment of a valid position. Converting an in-range rank to the selected
width preserves every comparison. The missing marker is greater than
every live position. Increment happens on a native index and can produce
at most $D$. By induction on the traversal steps, choosing a width
preserves successor, active, DFS and component states and the sequence of
probe requests. Every four-vertex graph was checked at all three widths
against transitive closure, with equal labels and probe counts. Additional
tests traverse rings on both sides of the 16-bit boundary. Reserving one
byte less than the required workspace rejects the stage before its first
probe.

A mark contains three ranks, an active entry one rank, and a DFS frame
three ranks. The stage precharges $7 D w$ bytes with rank width $w$.
`scc_bytes` reports this request even on a refusal. ID buffers, labels,
component order, sparse targets, accumulators, staged output and the disk
cache have separate lifetimes. Process
RSS and total query memory include other allocations.

## Completion under memory limits

In the [WDBench replay](../bench/results/crj-closed/packed/wd.json),
`paths/201` has 34,743 candidate terms. The requested SCC workspace fell
from 1,945,608 to 486,402 bytes. With a 2 MiB query cap and separate
512 MiB disk cache, only the packed arm completed the original SELECT
and the derived COUNT on both HTTP and embedded workers. Both arms
failed at 1 MiB. Both completed at 3 MiB and 1 GiB. All completed
answers agreed with the independent typed check.

The boundary set has one directed ring and one collection of self-loops
at each of 65,535 and 65,536 vertices. Each query uses two fixed links.
All four expected counts equal their vertex count. For each mode and
limit the mirrored order produces eight requests per arm.

| Query budget | Native successes per interface | Packed successes per interface |
|---|---:|---:|
| 2 MiB | 0/8 | 0/8 |
| 3 MiB | 0/8 | 8/8 |
| 4 MiB | 0/8 | 8/8 |
| 5 MiB | 8/8 | 8/8 |

At 2 MiB the packed 65,535-vertex searches completed the SCC pass and
failed during later stages. The 65,536-vertex case exceeded its budget
before that pass. An aggregate that declines can be followed by another
attempt to enumerate rows, repeating the candidate work. Both attempts
are preserved in the [embedded](../bench/results/crj-closed/packed/ids/boundary-2m.jsonl)
and [HTTP](../bench/results/crj-closed/packed/http/boundary-2m.jsonl)
records. A fast capacity refusal cannot be counted as a fast answer.

## Cost when both fit

The [embedded samples](../bench/results/crj-closed/packed/ids) and
[HTTP samples](../bench/results/crj-closed/packed/http) used 16 MiB query
budgets and a 128 MiB disk cache. The prior executable was built from
`ef755670424cbf2ed0b406cd70e9561fe4ed34d8`. Native and packed arms used
the same executable built from `cb76a54e61e3ed2dd2598b9cef9326a93370eb5d`.
These are medians of four worker CPU totals per arm, in milliseconds,
including startup, one warmup round, three measured rounds, serialization
and shutdown. The workers ran serially on a shared development machine.
Each block mirrored arm order. No OS cache eviction or host isolation was
used. All 5,952 requests including warmups matched the typed answers.

| Mode and set | Prior native | Current native | Packed | Packed vs current native |
|---|---:|---:|---:|---:|
| Embedded default | 37.15 | 36.61 | 39.02 | +6.6% |
| Embedded pressure | 108.76 | 120.01 | 116.58 | −2.9% |
| Embedded boundary | 521.44 | 500.00 | 517.04 | +3.4% |
| HTTP default | 66.82 | 63.70 | 59.45 | −6.7% |
| HTTP pressure | 142.01 | 150.89 | 151.29 | +0.3% |
| HTTP boundary | 539.34 | 524.98 | 540.16 | +2.9% |

Both interfaces spent about 3% more worker CPU on the boundary set
under packed ranks. The prior native worker also differs from the current
native worker, including an increase on the pressure set. The small
sample, startup costs, simultaneous unrelated processes and variable
CPU scheduling preclude causal claims about those differences. The
capacity gain motivates further controlled evaluation. It does not
establish a reason to enable the plan by default.

## Replay

Generate the [default and pressure sets](crj-closed-counts.md) and add
the following boundary set. Build and verify each disk base once. In the
commands, `worker` and `prior` are files for the selected `mode`, either
`ids` or `http`. Choose new output paths.

```sh
driver=bench/vldb/crj
python3 -B "$driver/workloads/closed_counts.py" "$work/boundary" \
  --sizes 65535 65536 --links 2 --families ring loops
for set in default pressure boundary; do
  suite="$work/$set"
  python3 -B "$driver/reference/packed_cost.py" "$suite" "$suite/store" "$worker" \
    "$work/$mode-$set.jsonl" --mode "$mode" --before "$prior"
done
for cap in 2 3 4 5; do
  python3 -B "$driver/reference/packed_cost.py" "$work/boundary" "$work/boundary/store" \
    "$worker" "$work/$mode-$cap.jsonl" --mode "$mode" --diagnostics \
    --memory-mb "$cap" --blocks 1 --runs 1 --warmups 0
done
for cap in 1 2 3 1024; do
  python3 -B "$driver/reference/closed_probe.py" "$store" "$wdbench" "$worker" \
    bench/results/crj-closed/independent.json "$work/wd-$mode-$cap" --mode "$mode" \
    --repeat 1 --include-count --arms count packed --memory-mb "$cap"
done
```

The first JSONL record identifies the inputs and query order. Each
following record covers a worker. The first latency array is a warmup
when `warmups=1`. Its entries follow the declared order. Worker CPU
is the sum of `user_ns` and `system_ns` from child resource accounting.
The separate diagnostics include every failed attempt and SCC reservation.
