# FIFO grouping under hidden posting costs

This is an analytical follow-up to the [FIFO owner window](runtime-window.md).
That design changes the representation of a cursor. This study holds
representation fixed and asks **which cursors should run together**.
Every run below is a finite mathematical check. No physical graph,
SPARQL worker, host timing, memory limit or storage counter enters it.

## Interface

A contiguous batch of up to h ready owners uses the unchanged
[V20 sweep](../bench/vldb/component_flow/model.py) with one group of
all k fixed postings, k ≥ 1. Each owner pays one initial seek. At each
center x the sweep pays k to inspect successors. Their maximum g(x)
determines the next action.

* If g(x) = x, the component has a witness and checking stops.
* If g(x) is infinite, no remaining owner can supply a witness.
  The batch ends without charging a movement.
* Otherwise g(x) > x. Every owner with an old head below g(x)
  pays one new seek, even if that seek reaches exhaustion.

Owners have fixed ordered lists, independent of the partition.
After i complete owner expansions the first F(i) owners are known.
F is nondecreasing, and i < F(i) ≤ N before the end. Batch [i,j)
requires j ≤ min(i+h,F(i)). The all-ready case models an already
discovered suffix. A forced anchor is a common additive prefix.
The offline comparison can choose any feasible partition with the
same scan, full exposure, order and startup charges. In particular it
cannot clip gaps or probe another center out of order.

```text
Fixed on every arm
  immutable owners, discovery order, readiness limits and k postings
New independent variable
  FIFO cuts → full exposure per batch → owner and fixed seeks
Comparator
  interval bills → suffix dynamic program → minimum feasible sum
Verifier
  independent direct interval scans × every feasible tiny partition
```

For negative instances all checks must complete. A partitioning rule
knows F, N, k and h. It commits before seeing any primary keys or
posting lengths. A randomized rule chooses a distribution independent
of those hidden lists. Adversarial lists are fixed before its random
choices. The supported controls also let the learner see the lengths,
both ends of every primary and all the fixed keys. There is no
speculative head probe, early regrouping or inter-batch cursor sharing.
These restrictions separate scheduling from adaptive intersection.

This question combines established ingredients.
[Online and Offline List Batching](https://web.cs.unlv.edu/bein/pubs/batchsur08.pdf#page=7)
considers consecutive jobs with setup and completion times.
[Mirzazadeh](https://uwspace.uwaterloo.ca/items/77f80dc1-d2ac-41f0-bb25-d03c6538750c)
investigates comparison proofs for expressions over ordered sets.
Here a batch bill depends on which owners share a successor request.
We claim no priority for partition dynamic programming, randomized
grid offsets, the ordered union-intersection or adaptive intersection.

## Hypotheses fixed before execution

1. Taking the largest currently ready batch is 2-competitive on
   negatives for any readiness sequence, even with distinct constant
   prices for primary and fixed seeks. Each optimum batch overlaps
   at most two greedy batches. A terminal infinite interval may require
   a startup credit.
2. For unit prices the best deterministic metadata-only rule attains
   exactly `min(2,h(k+1)/(h+k))` when k ≥ 2, and 4/3 when k = 1,
   h ≥ 2. Width one is exact. The candidate is the better guaranteed
   choice between singleton batches and the largest ready batches.
3. With all owners ready, uniformly shifting a width-h grid has
   sharp ratio `2−min(1/h,2k/[h(k+h−1)])` for h,k ≥ 2.
   This is minimax over static randomized rules when k ≥ h.
   At k = 1 the exact minimax ratio is `1+(h−1)/(3h)`.
   At h = 2 the static values also hold for arbitrary readiness
   if unavailable pairs are split. For h ≥ 3, a short alternating
   readiness schedule can force a ratio at least `1+k/(k+3)`.
   This last bound exceeds the all-ready value for k > 3(h−1).
4. For supported inputs no static randomized partitioning has a
   finite ratio over all lengths and h ≥ 2. Even common first and
   last m keys and known posting lengths permit a lower bound
   `q(k+1)/[(m+1)(2k+3)]` on two owners of length q+2m.

The exact results apply only to the stated batching game. A fixed
price for an abstract prefix request does not imply a fixed CPU,
cache or I/O cost. No ratio is asserted for an adaptive CRJ engine.

## Frozen finite controls

Keep every input in generation order. Verify every support bit,
each bill for an enumerated partition, each optimum, every applicable
inequality and all ties and losses. Preserve the complete traces and
failures. A repeated derivation must give the same decompressed bytes.

| Panel | Grid and purpose |
|---|---|
| Exhaustive | N = 1, 2, 3, all widths 1 through N, k = 1, 2, keys in {0,1}, all postings including empty, every monotone F. Compare the DP to all partitions. |
| Adversarial readiness | 2m+2 owners, m = 1, 2, 3, 4, 8, 16, 32. F(i) = min(N,2⌈i/2⌉+2). h = 3, k = 2, 6, 7, 14. Activate each of the m consecutive triples starting at odd offsets. Use 64 distinct finite misses per active owner. Check every feasible cut pattern for m ≤ 4. |
| Deterministic opponents | Every all-ready partition of 8 owners at h = 2, 3, 4 and k = 1, 2, 3. Construct a concentrated identical support-free set or parity pairs that straddle its boundaries. Use 32 finite steps. Check the finite construction separately from its asymptotic limit. |
| Phase shifts | Uniform all-ready phases at h = 2, 3, 4, 8 and k = 1, 2, 3, 4, 8. For k = 1 use one distant identical pair. For k ≥ 2 alternate homogeneous runs of h and separately h−1 owners. Use eight runs with every offset, finite pulses of 8 and 64 steps and a separate terminal-discount variant. |
| Capacity prices | For the same widths, k = 2, 3, 4, 8 and all learner lengths 1 through h, check the exact limiting mixed-block price by averaging every offset at both homogeneous lengths. |
| Early witnesses | k = 1, 2, 8, m = 0, 1, 4, q = 1, 2, 8, 64, 512. Check both placements, their visible information and the exact two-action game. Include positive inputs in the tiny exhaustive panel as well. |

The full-width phase rule applies only to all-ready residuals.
The h = 2 policy also has a feasible arbitrary-readiness construction.
The negative proof needs no unknown-value oracle at execution time.
Membership-table operations, fallback evaluation and output delivery
are excluded. Short supported walks and extreme counterexamples
belong in separate denominators.
