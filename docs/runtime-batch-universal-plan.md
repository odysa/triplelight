# From the finite grid to an unrestricted price

The [last grid entry](runtime-batch-stair.md) is resolved. This
follow-up attempts a formula for every positive integer h,k and
every d ∈ [1,h] in the
[deterministic negative reservation model](runtime-batch-cap.md).
It was designed with the previous finite census available. It
changes only the mathematical simulators.

```text
Old implementation in the simulator
  saturate → wait for exactly d slots → one scalar prefix → saturate
Proposed implementation
  derive threshold interval from h,k,d
  saturate → first slot allowance at most threshold → one scalar prefix → saturate
  price all competing policies → choose one before reading lists
```

## Predicted formula

Take S = h(k+1)/(k+h) and χ = 1+⌈(h−1)/d⌉. Keep the known
one-posting and one-lane prices. At χ = 2 take min(S,2).
For χ ≥ 3 write r = χ−2 and a = h−2−rd, so 0 ≤ a ≤ d−1.
For a ∈ {0,1} take the better of saturation and S, adding
the [single-scalar policy](runtime-batch-scalar.md) at
k = 2, χ = 3 and a = 1.

For a ≥ 2 the candidate is

```text
m = χ+a−1
min(S, Q, R)
Q = χ(k+2)/(k+χ)
R = [m(k+2)−a]/(k+m).
```

When R is smallest, take a deliberate singletons starting at
the first unclipped heap allowance ≤ τ. Expect every integer
τ ∈ [d+⌊(a−2)/r⌋, d+a] to achieve R. A smaller threshold
should miss a full charge Q on a shifted example. Check this
only where R is strictly best. Make no claim of maximality
of the upper endpoint.

## Frozen arithmetic checks

1. Reopen the previous 2,176 prices by ordered digest. Extend
   to every 1 ≤ h ≤ 96, 1 ≤ k ≤ 32, 1 ≤ d ≤ h.
   Independently compute the weakest shifted response for each
   permitted initial intersection width one and two by optimizing
   singleton counts for every feasible number of groups. Combine
   with the earlier waiting and parity lower bounds. Keep all
   mismatches and policy ties. Cross-check the optimized response
   against bounded composition counts for h ≤ 16.
2. In every new-grid case with a ≥ 2 and R strictly best, check
   every proposed τ. Enumerate possible numbers of learner groups
   before a crossing, suffix lengths, deliberate scalar counts
   and extremal support prices. Check each pre-onset boundary,
   participant charge and post-onset scalar estimate. Evaluate
   the first missed threshold at τ_min−1, including the case
   where it never activates.
3. For (h,k,d) = (8,2,4) and (34,2,9) use 3h initial owners,
   N = 3h+⌈h/2⌉, one expansion after h owners, w = 16, head = 8
   and B = 16N+8j. Vary j = 0,…,a+1. Compare saturation, the
   exact-d rule and both threshold endpoints. Use shifted keys
   on each rule's own cuts with the first intersection of width
   two. Also use an adjacent identical-owner control immediately
   after the expansion. Include q = 2,8 pulses, finite and
   infinite terminal versions. Check the exact optimum, a feasible
   alignment and all learner bills by direct independent scans.
   Preserve reciprocal losses.
4. Add two symbolic examples outside this scan panel,
   (104,2,24) and (134,2,30), and check every proposed threshold
   there. All numerical records derive from synthetic postings
   or integer price calculations. No engine or dataset timing
   is involved.
