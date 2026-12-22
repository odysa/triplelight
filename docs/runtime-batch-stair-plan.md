# Can unequal waiting lengths defeat every deterministic cut?

The [earlier ledger](runtime-batch-scalar.md) leaves one open
cell, h = 4, k = 3, d = 2. The deterministic lower and upper
prices are 13/6 and 24/11. I first tried improving the upper
bound by observing earlier primary motion and avoiding bad
adjacent groups. That proposal could fail when a comparison
ended before an unobserved empty middle owner. The present
construction uses precisely those empty positions to force
the existing upper bound.

```text
Old coupling
  last two positions of next group → only one choice of cut near the donor
New coupling
  first position → earlier comparison
  empty middle   → individual empty comparisons
  last position  → independent four-owner target
  variable earlier waits → separate pulse counts at the first and later waits
```

Keep the [causal game](runtime-batch-cap.md), empty support,
three fixed postings and the [even and odd keys](runtime-batch-sponsor.md).
Take N = 32, w = 16, s_head = 8, B = wN and Δ = 16.
Keep F(i) = i+4 until the final owner o of the second wider
group, then expose N at o+1. For an all-wait stop reveal N
just after the final waiting owner. Leave unused primaries
empty and drain them feasibly.

## Predictions and checks

* Stop after four initial singletons. Otherwise the last two
  owners of the first wider batch alternate D even x,z pulses,
  omitting the first x. The first subsequent waiting singleton
  has Y even x,y pulses and every later one Z. Stop if 13
  waits occur. If the next wider group appears after s waits,
  use the first and last owners for even and odd x,y at
  D pulses if s = 0, Y if s = 1 and Z otherwise. Extend odd
  pulses to the remaining three owners as before.
* Price the learner against a feasible comparison by 11 times
  its bill minus 24 times the comparison's bill. Ignoring
  initial and terminal corrections, expect, for s = 0,…,6,

```text
0, 31D−11Y, 20Y−11Z−5D, 20Y+9Z−41D,
31D−52Y+29Z, 31D+20Y−23Z, −5D+20Y−3Z.
```

  Subsequent choices repeat s = 3,…,6 with 8Z extra per full
  block of four waiting owners. The stop at 13 should give
  31D−52Y+24Z. Check (D,Y,Z) = (2,3,4) and (10,13,18),
  and retain the equal-length controls (2,2,2) and (2,3,3).
  The listed witnesses with Y = Z should be insufficient.
* For q = 1,2,4 multiply (2,3,4) by q². Initial singleton lists
  use q keys 8i. Check all t = 0,…,3 initial waits, first
  wider widths 2,…,4, then s = 0,…,12, second widths 2,…,4
  and parts (1,2), (2,1), (1,1,1). Also extend the latter
  two choices' final group by one empty owner. Include both
  all-wait branches. Test simultaneous observation consistency
  at every committed prefix. Use two independent scan methods
  and exact dynamic optimization. Preserve any cheaper comparison,
  startup effects and low finite prices.
* Reopen the 2,176 labels and the previous failures, with the
  earlier archive digests fixed. Keep every generated record
  and replay the checked bills. No graph, engine runtime or
  randomized lower claim is involved.
