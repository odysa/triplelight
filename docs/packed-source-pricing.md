# Pricing source retention when only the targets are warm

In the [clipped-mask trial](packed-clipped-evaluation.md), a repeated
intersection could hit every target and still issue physical source
reads. Can the same charged bit masks eliminate those rereads without
taking workspace from the next call?

This **post hoc model** uses the archived diagnostic counters for 96
four-call sequences under the combined policy. It reconstructs all 384
calls, including observed payloads, read counts, grants, frame work and
ordered answer hashes. The additional policies and collisions below
are predictions. They have no CPU, allocator, HTTP or latency results.
The [native spare-source experiment](packed-source-owners.md) tests
ownership and a separate concurrent grant collision. The subsequent
[registered comparison](packed-source-evaluation.md) measures both
publication strategies in one optimized binary.

```mermaid
flowchart LR
  subgraph Observed
    A[Freshly read source] --> B[Candidate batch] --> C[Retained target fragments]
  end
  subgraph Proposed
    D[Granted single batch] --> E{Complete source owners?}
    E -->|yes| F[Masked candidates]
    E -->|no| G[Direct source with optional capture]
    G --> F --> H[Retained target fragments]
    I[Next grant] --> J[Reclaim idle source if needed]
  end
```

## Fixed-route bound

A **source** is the smallest sorted list in the conjunction. A **target**
is one of the lists filtering its candidates. Each snapshot sees
A, B, A, B, with A equal to B in the same panel. No source is a target
within one sequence. For the same source, every paid occurrence scans
the same complete owner frames.

Consider only schedules that preserve the baseline grants, target
placements and physical route. The masks are permanent within this
four-call horizon. A source entry can start on a paid scan, using the
same full-prefix identity as clipped targets. It must cover every
selected owner before reuse. Keep the original workspace debit even
on hits. This fixed-route optimum bounds avoided source traffic for
these schedules only. Eviction, interleaved users and changing owner
sets would require separate models.

Let `n` be the full list length, `F` the number of full-prefix frame
indices, and `W = 1 + floor(last/64) − floor(first/64)` the inclusive
word span. Reconstruct the original 64-bit build's charge
`C = 176 + 8 (W + ceil(F/64))`. Eligibility requires `n ≥ 512`,
`2W ≤ d n` and `C` within half of usable POS capacity. The density
sweep uses `d` in {1, 2, 4}. The existing dense rule is `d = 1`.
After 776 B of directory metadata, capacities are 97,528 and 589,048 B
at 11 and 64 MiB.

For call `t`, slack is capacity less accepted scratch and retained
targets through that call. The sum of charges for all captured
sources must fit the slack at **every** call. This preserves the
earlier successful grants. Previously failed grants cannot become
successful merely by reducing free capacity. With monotone target
growth and no source retirement, the end-of-call total plus scratch
also bounds every intermediate grant. Occupancy `M` is the sum of live
source charges over calls, starting with the capture. It is measured
in byte-calls. It does not model time between requests.

For each of at most two eligible sources, enumerate no start or one
start before its last paid occurrence. A start on the last occurrence
saves nothing and consumes credit. Every remaining persistent schedule
has exactly one such choice per captured key. Sum avoided direct payload
`S` and calls only on later paid hits, excluding decoded boundary
frames already served by the memo or shared cache. Maximize `S − ρ M`
for nonnegative rent `ρ`. On ties, prefer more reads avoided, then lower
occupancy and final charge. Replaying all **224** feasible enumerated
schedules at `d = 4` through the cache model confirms the route, target
costs, physical totals and occupancy. The narrower schedules are
subsets. A separate test enumerates yes/no decisions at every event
for all 4,680 binary sequences of length 1–4 with four possible slack
values and six rents.

## Tradeoff

Figures sum 24 independent snapshots per row. The zero-rent columns
give the maximum bytes avoided. Final resident charges are summed
across snapshots and do not represent simultaneous process memory.

| Cache | Panel | Observed combined B | d=1 avoided B | d=2 avoided B | d=4 avoided B | d=1 final B | d=4 final B |
|---:|---|---:|---:|---:|---:|---:|---:|
| 64 MiB | Same | 783,774 | 13,887 | 58,062 | 64,854 | 2,088 | 176,376 |
| 64 MiB | Cross | 868,990 | 17,384 | 29,734 | 35,960 | 8,096 | 240,512 |
| 11 MiB | Same | 2,447,047 | 13,887 | 18,162 | 18,162 | 2,088 | 27,040 |
| 11 MiB | Cross | 1,410,071 | 17,384 | 20,234 | 21,366 | 8,096 | 91,152 |

The online **spare** model uses only a single prepaid batch and `d = 1`.
Capture if credit fits. Reclaim idle source-only charges before denying
a grant they would prevent. Hold no source pin while invoking a target
or consumer. This pays 8,352 byte-calls in each same panel and 28,336
in each crossed panel, saving 9 and 12 reads on 3 and 10 sequences
respectively. No tested baseline grant changes and no forecast
reclamation is needed on these 96 sequences. Deferring capture until
the second paid scan saves 9,258 B on same and **zero** on cross, yet
leaves the same final source charges. Unconditional `d = 2` capture
leaves 8,384 B more than the zero-rent optimum on the 64 MiB same
panel without saving an extra byte.

There is an exact rent interval for this empirical comparison. For
every fixed-route alternative write `ΔS` and `ΔM` relative to spare.
Spare maximizes the primary objective when `ΔS ≤ ρ ΔM` for every
alternative. Positive `ΔM` gives a lower bound, negative `ΔM` an
upper bound, and equal-charge competitors must save no more. Intersecting
these inequalities across **all** 96 cells and all `d = 4` choices gives

```text
525/3488 ≤ ρ ≤ 379/1192     (approximately 0.150516 to 0.317953)
```

The lower witness is 64 MiB same cell 9, with 9,975 extra bytes saved
for 66,272 more byte-calls. The upper witness is 11 MiB cross cell 1,
with 1,516 bytes forfeited for 4,768 fewer byte-calls. Each witness
strictly wins beyond its endpoint. Endpoint ties concern only the
primary objective. This calculation gives a sensitivity range for
these traces. It supplies neither a machine-specific conversion factor
nor a worst-case guarantee.

## Two sequences that break irrevocable capture

Both forecasts start with fresh 11 MiB caches. Eager capture and a
policy protecting every currently eligible target agree on these
examples. In both, A's 12,720 B of target state remains valid when B
asks for temporary workspace. Deferring until the second A still
loses the final B grant.

* **Dense.** Add `zeta` with 538 IDs spaced by 64 to the generated
  graph. A is `dense ∩ middle ∩ lower`, B is `zeta ∩ all`. B asks for
  84,717 B and fits by 91 B. Capturing A at 448 B leaves a deficit of
  357 B. The first B jumps from 5 to 139 reads. A later decoded-cache
  hit makes the eager byte total look good even with 1,076 additional
  scalar probes.
* **Sparse.** Use the original graph and `d = 2`. A is
  `shifted ∩ middle ∩ lower` and B is `stride ∩ middle`. A's 16,568 B
  displaces B's 82,099 B scratch request. Avoiding 950 direct source
  bytes costs an additional 17,637 total bytes and 130 reads.

| Case | Policy | Bytes | Reads | Scalar probes | Refund B |
|---|---|---:|---:|---:|---:|
| Dense | No capture | 85,875 | 16 | 0 | 0 |
| Dense | Eager | 46,175 | 147 | 1,076 | 0 |
| Dense | Second | 85,875 | 150 | 538 | 0 |
| Dense | Spare | 85,875 | 16 | 0 | 896 |
| Sparse | No capture | 62,709 | 13 | 0 | 0 |
| Sparse | Eager | 80,346 | 143 | 4,096 | 0 |
| Sparse | Second | 100,550 | 146 | 2,048 | 0 |
| Sparse | Spare at d=2 | 62,709 | 13 | 0 | 33,136 |

Reclaiming restores both baseline routes in this serial model, but
captures and discards the same mask twice. Even this model predicts
wasted allocation and publication on one-shot demand. Pinned entries
in concurrent readers, role changes and eviction of useful masks can
change the tradeoff.

## Replay

```sh
p=bench/vldb/packed_study
python3 -B "$p/source_price.py" bench/results/vldb-packed-clipped/physical.json.gz > source-report.json
shasum -a 256 source-report.json
python3 -B -m unittest discover -s "$p" -p 'test_source_price.py'
```

Report SHA-256
`e4ed2db3299dc23e9b1267029953d0aa817d37d086aaff3616a1f0502ecdd6ef`.
The script rejects any change to the [archived physical input](../bench/results/vldb-packed-clipped/physical.json.gz).
It emits every source offer, selected policy, nonzero change and
adversarial call. The generator, graph hashes, answer digests and
collision definitions are sufficient to reconstruct both extra inputs.
