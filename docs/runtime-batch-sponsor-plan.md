# Can a learner escape a coupled boundary by waiting?

The [previous grid](runtime-batch-padding.md) retains 36 causal
gaps. All involve the two-batch upper price P from the
[boundary analysis](runtime-batch-edge.md). This follow-up was
designed with those cases available and targets the 24 with
h = d+2 ≥ 5. All tests use the mathematical empty-support game,
without storage or worker access.

```text
Fixed saturation example
  two scheduled groups → interleaved pulses → coupled price
Causal construction
  wait for first nonsingleton → activate its final two owners
  → give a bounded waiting period the same even pulses
    → all singletons → one aligned comparison
    → another nonsingleton → couple its last two owners
       → expose the capacity drop → price every suffix composition
```

## Prediction

For k in {2,3}, d ≥ 3 and h = d+2, the deterministic causal
minimax ratio should be P = [5(k+2)−1]/(2k+5). The comparison knows
all future primary lists and readiness counts. The learner knows
the fixed postings and all earlier scans but commits each width
before seeing any of that group's primary lists. Retain full
exposure, unit charges and no state across scans. The construction
is adaptive to the deterministic rule and gives no randomized
lower bound.

Write L = h−2. The first h singleton choices should cost the
singleton ratio S in the limit. Once the first nonsingleton
appears, exhausting L further singletons should cost at least

`[k+2+L(k+1)]/(k+1+L)`.

If only s < L singletons intervene before another nonsingleton,
let the target have m intersections and a singleton intersections,
including the first. The limiting price should be at least

`[(m+2)(k+2)−a+1+s(k+1)]/[2k+m+2+s]`.

The all-singleton branch at h = 4 and the composition (1,1,d)
at h = d+3 are anticipated obstructions. Keep the weaker prices
and every previous unresolved label.

## Frozen checks

* Open all 38 prior strict coupling cells, including the two
  previously solved by other policies. For every initial singleton
  count t = 0,…,h−1, first wider width 2,…,h, intervening count
  s = 0,…,L−2 and second wider width 2,…,L−s, check the prefix
  geometry. Check both long singleton branches. Independently
  count all compositions of h−1 into parts at most d by number of
  parts and singleton count. Retain exact minima and discrepancies.
* For those cells with h ≤ 7 use q = 2,4 and Q = q². Run the
  initial h singleton branch. Also take t in {0,h−1}, first width
  in {2,h}, then either all L singletons or s in {0,L−2} followed
  by width in {2,L−s}. Deduplicate repeated choices. After the
  drop use full d then residual h−1−d, all singleton parts and
  (1,1,d) when it has the right total. Include one test with a
  learner group crossing the target's far end per geometry by
  extending its last part to d if possible.
* Use N = 6h+⌈h/2⌉, s_head=8, w=16, B=wN and Δ=8d.
  Use the previous interleaved fixed postings 2 and 6 modulo 8,
  extending through 8Q+6. Early singleton keys are 8i for i<q.
  The two donor owners alternate the Q even pulses x,z, omitting
  x at the first. Waiting owners always get x,y on those pulses.
  The next wider group gets the opposite pulse parities at its
  final two positions. Assign the remainder as before with all
  other lists empty. Simulate legal cuts, compare the learner,
  aligned comparison and optimum against direct bills, and
  verify identical observed prefixes under different continuations.

Reopen all 2,176 previous parameter labels and retain every change
and residual. Preserve ordered generated records and verify replay.
Finite examples are arithmetic and observation checks. The lower
claim itself depends on the limiting construction.
