# FIFO windows for bounded coverage checks

This [registered experiment](../bench/results/runtime-accounting/flow/window-plan.json)
keeps the existing [batched flow](runtime-flow-physical-plan.md)
and [segmented frontier](runtime-linear-plan.md) switches independent.
An active batch already owns consecutive immutable IDs in its FIFO.
Do we need a second 64-bit copy of each ID beside the current head?
The candidate preserves random lane access from a single fixed-size
window. The ordinary path, serial guard, storage and eligibility are
unchanged. No default, environment or planner switch enables it.

```text
Copied
    queue → pop each owner → (vertex, head) × b → gap checks → expand

Window
    queue → inspect segment lengths → one 8-byte window + head × b
              ↖ retained entries ← lane position ← gap checks
                                                   or expansion
    completed expansion → inspect next ready range including new entries
```

Configure `MemoryBudget::with_component_flow`, optionally apply
`with_component_linear_frontier`, then `with_component_window()`.
Both owner representations share the same generic loop, comparison
order, conditional probe state, storage calls and cancellation points.
The entry sizes are 16 and 8 bytes respectively, charged in full before
attempting exact allocation. A configured b-lane batch uses 16b or 8b
reserved heap bytes, including during all frontier growth. A compact
eight-byte stack record replaces no heap grant. Stack layout, compiler
temporaries, allocator rounding and the shared graph lie outside these
figures. A one-lane window has no guaranteed total-space saving.

## Constant-time addressing across arbitrary cuts

The [window](../crates/triplelight-exec/src/join/support_guard/flow/lanes/window.rs)
stores a 32-bit initial offset, a 16-bit boundary mask, an 8-bit starting
segment and an 8-bit length. Active lengths range from 1 to 16. The
first window holds just the anchor, the only discovered vertex at
startup. For each following window, inspect the retained lengths
starting at the previous last segment. Take consecutive entries up
to b or the currently ready prefix, whichever comes first. A bit j
marks a new segment **after** lane j. Neither queue implementation
moves an ID when it appends or relinks. Segments have no internal
holes. No expansion can invalidate an existing position.

For lane i take the low i bits of the mask. Their population count
plus the starting segment gives the exact segment. For a zero masked
value add i to the initial offset. Otherwise subtract the bit length
of the masked value from i. That counts entries since the most recent
boundary. This works even when all 16 lanes occupy different segments.
The maximum shift is 15 and no lookup needs to scan or binary-search
the directory. After advancing the final head, read each retained owner
again by the same formula for expansion. The next window uses current
lengths, allowing the newest segment to grow while preserving every
earlier position. Only an empty next window after successful expansion
can establish complete negative support.

The 15 boundary bits suffice and are necessary in a restricted model.
Fix the same initial coordinate and length b. Let the decoder have
only those two values, stored metadata and a requested lane, with no
access to live lengths, pointers, cut counts or allocation history.
There are 2^(b−1) partitions into nonempty consecutive segments, and
two different partitions disagree on some requested position. A
fixed-length code therefore needs at least b−1 bits. Every partition
at b≤16 can occur under externally clipped grants. First fill two
eight-entry segments. At the start of each following segment hold
another reservation leaving exactly the intended extension, return
the reservation after admission, then fill the segment. The directory
can hold two earlier segments and sixteen further segments. For an
actual width-16 batch, the first two segments can supply the previous
full window. A first expansion can discover all requested additional
owners. This is a capacity model, not a claim that the registered
single-threaded queries create such pressure. If all lengths are
available to the decoder or capacities follow a public deterministic
rule, this information lower bound need not apply.

## Price the extra work separately

Let n be the number of non-anchor discoveries, w the number of
non-anchor windows reached and q the number of those windows with
fewer than b lanes. Each populated window inspects the segment of
the last position of the previous window, or segment zero on the
first one. It then inspects through its own last segment and tests an
absent successor exactly when the current window is short. If the
last window ends in zero-based segment k, the counts telescope to
`k+w+q` for w>0. A final unsuccessful gather after an exhausted
non-anchor window adds exactly two checks. An exhausted anchor with
no other discoveries needs just one check. There are at most eighteen
segments, so `D≤2w+19` for directory inspections. This is attained
with eighteen singleton segments in a chain, clipped grants, b≥2
and complete exhaustion.

Every recovered non-anchor owner precedes either a leading seek or
the first closure seek of its expansion. If L is the number of charged
leading seeks including the anchor, these extra reads satisfy
`A≤L+n`, allowing one final denied or interrupted seek after an
owner read. Reaching any such owner requires at least one previous
leading seek on the anchor. On a complete walk without cutoffs,
`A=L−L₀+E`, with L₀ the anchor's leading calls and E the expanded
non-anchor vertices. A batch whose heads repeatedly cross gaps can
need many more owner reads than it has distinct vertices.

The report records A and D, alongside the unchanged work definition.
A directory scan is bounded by nineteen entries and every subsequent
seek keeps its cancellation and work checks. The new report fields
cannot overflow. Each owner read is paired with a distinct seek, with
at most one denied seek covered by prior dictionary work, and w is
bounded by the vertex cap. To expose the locality cost, compare A+D
to 1/8, 1 and 8 times the saved scratch bytes, reporting strict excess
counts. This is a sensitivity calculation assigning equal prices to
these two kinds of extra accesses. It does not subtract copied-owner
reads, cursor stores, cache effects or arithmetic and is no calibrated
runtime model.

## Frozen panels

The [controller](../bench/vldb/component_flow/window.py) reuses both
historical panels. The [verifier](../bench/vldb/component_flow/window_verify.py)
requires the entire old traces to remain byte-identical after removing
the two new counters and extra arms. Both raw IDs with verification
decoding and fully owned execution require exact typed bags, fresh
non-spilling ledgers and complete retention of resource refusals.
Every previously complete proof must remain complete, and no successful
answer may become a refusal. Report IDs as paired comparisons without
counting the second interface as an independent graph.

* **Shallow** uses the same 594 support fixtures, including seeded and
  adversarial gap schedules. Keep all 13 existing arms and apply each of
  three additional combinations of window and linear frontier to all ten
  batched schedules. The 594 × 2 × 43 panel contains 51,084 requests.
  Verify the 15,444 historical tickets, count and seek decisions, term
  index probes, exact owner reads, directory counts and overlapping peaks.
  At this allowance copied and window checks must perform identical
  charged work for any fixed index and mode.
* **Deep** keeps all 28 cyclic depth, fan and clustered-residue fixtures
  and all eleven original quota settings. Add the thresholds 16n+64 and
  24n+64 bytes, both at threshold and one byte short, under expanded
  work and vertex allowances. Add window variants to both eight-lane
  aligned arms for a total of nine arms. The 28 × 15 × 2 × 9 panel
  contains 7,560 requests. Check the 4,312 prior receipts and predict
  additional counters with a [separate ordinal model](../bench/vldb/component_flow/window_model.py)
  using cumulative end positions and visible discovery counts. A
  memory refusal remains possible under ordinary fallback.

In addition to these 58,644 requests, unit tests decode all 32,768
partitions of a 16-lane window in permuted order. A queue test checks
4,096 deterministic pseudorandom positions on each physical index
under singleton clipping and later queue growth. Tests cover byte
thresholds, witness multiplicities, all earlier work cutoffs on a
revisited-owner graph, cancellation, storage errors and grant cleanup.
The diagnostic is synthetic and shared-host. No clock, cold-cache,
production enablement or corpus coverage inference is registered.

## Reproduction

Use a clean checkout of the measured revision and the ignored test
binary from the [frontier build instructions](runtime-linear-plan.md).
The guarded runner needs 15 GiB plus 256 MiB free. It creates a new
output directory. Each of two serial worker processes flushes an
ordered ticket trace before proceeding. Failures leave the raw trace
and log for diagnosis.

```sh
a=bench/results/runtime-accounting/flow
m=bench.vldb.component_flow.window
python3 -B -m "$m" plan | cmp - "$a/window-plan.json"
python3 -B -m "$m" run "$binary" /tmp/window-fresh
```
