# How reservation pressure changes FIFO grouping

This follow-up to the [FIFO grouping game](runtime-batch.md) studies
a proposed transient-head contract. It adds no runtime switch.
The pressure profile is mathematical, with synthetic exact checks.
No store, physical worker, time, RSS or completion inference is involved.

```text
V24 implementation
  reserve h heads until traversal finishes
       → every frontier growth competes with that allocation
New analytical contract
  compact retained frontier → measure free bytes → choose legal batch
       → reserve its heads → check postings → release heads
       → expand owners and grow the frontier → next batch
```

## Scope

Keep V25's immutable owner order, empty support, full exposure and
unit costs. There are N owners in the current suffix. A common charged
anchor, if present, is outside it. For i completed owners let F(i)
be the number discovered, with i < F(i) ≤ N and F nondecreasing.
These owners cost wF(i) bytes, held until the end. A batch of two
or more owners needs s bytes per head. Permit one owner at a time
from a scalar register regardless of remaining space. No other
memory is concurrent. Require B ≥ wN. Capacity for the comparator is

```text
c(i) = max(1, min(h, floor((B−wF(i))/s)))
f(i) = min(F(i), i+c(i)).
```

The learner can optionally have Δ ≥ 0 extra bytes. Its endpoint
function uses B+Δ. Define d = max(1,min(h,⌊Δ/s⌋)). It always
has capacity for d owners when that many are ready. The base case
Δ = 0 gives d = 1. This formula does not treat an extra s bytes
as a free second register.

In the causal model, the learner sees N,h,k,B,w,s,Δ and the
current F(i), past choices and completed scans. It commits before
learning any undiscovered frontier or the lists of owners in the
next batch. It may know the fixed postings. All inputs are fixed
independently of its private coins. Compare separately with a
schedule that knows all of F before choosing any cuts. Neither
may change its width midway through a batch.

## Registered questions and predicted prices

1. The reverse earliest predecessor rule should retain the factor
   two upper bound with full knowledge of F, even when f decreases.
2. With causal discovery and Δ = 0, the deterministic minimax ratio
   should be exactly h(k+1)/(h+k) under unit prices.
3. With Δ ≥ 0 and h ≥ 2 write χ = 1+⌈(h−1)/d⌉. The conjectured
   causal deterministic price for fixed probes alone is exactly χ.
   For unit prices, expect a lower bound χ(k+1)/(k+χ) and an upper
   bound min(h(k+1)/(h+k),χ(k+2)/(k+χ)). The lower bound should be
   exact when k = 1.
4. The upper bound should be exact if u = h−1−(χ−2)d ≥ 3 and
   k² ≥ 2χ. A missing first or second trigger should cause a lasting
   shift across different owners. Only the lower-bound construction
   uses this shift. The upper bound covers arbitrary support-free
   inputs. Keep every failure of the shifted construction outside
   the predicted regime.
5. With Δ = 0, one undisclosed jump to full frontier storage should
   force randomized causal ratio at least

   `1 + k(a−1)(2h−a) / [2h(k+a)]`

   for every integer 1 ≤ a ≤ h. The hidden active owners occupy the
   final a slots of one feasible block. Uniform width-h phases before
   the jump should meet this bound on the restricted family in the
   limiting game. At fixed k we expect the lower bound to approach
   1+k as h grows, matching the singleton upper bound asymptotically.

## Finite checks

The existing [suffix oracle](../bench/vldb/component_flow/batch.py)
and independent direct bill calculation will be reused wherever
actual postings are generated. For r pulses the concentrated family
places all r even keys on each active owner, with all odd successors
in every fixed posting. The shifted family uses xᵢ = 4i and yᵢ = xᵢ+2,
posting successors xᵢ+1 and xᵢ+3, alternating active owners within
each learner block. Omit x₁ in the first block and x₀ in every
later block. Terminating the first posting one step earlier tests
the infinite-gap discount for every final y. Generated word sizes
are w = 16 and s = 8 unless stated otherwise.

| Panel | Frozen domain |
|---|---|
| Readiness | All monotone F through N = 6, h = 1,…,min(N,5), w = 16,24, B−wN in the distinct set {0,s(h−1),sh}, every d = 1,…,h. Compare both schedules with every feasible interval. |
| Concentrated drop | h = 1,…,6, k = 1,2,4, all d and first widths 1,…,h. Use 16 pulses and an undisclosed jump just after the first batch. |
| Shifted drop | h = 4,…,8, d with u ≥ 3, k = 2 and the least integer with k² ≥ 2χ, all ordered compositions of h−2 with parts at most d. Use 16 pulses, first width two and both terminal prices. |
| Resource bounds | h and k = 1,…,16 and d = 1,…,h. Independently count all feasible post-jump compositions by part count and singleton count for each width with u ≥ 3. Check the exact regime and record all weaker constructions. |
| Randomized drop | All h and k = 1,…,16 and active widths 1,…,h. Verify the limiting prices and integral maximizer. For h = 2,3,4 use eight possible jump positions, every feasible full pre-jump partition, all active widths and every phase. Direct posting checks use k = 2, eight pulses. |

Preserve all generated records, their order digest and an independent
repeat derivation. The proof must separate startup terms from limiting
prices, specify which metadata is available before a decision, and
distinguish the abstract storage contract from allocator behavior.
