# A randomized rule for a hidden capacity change

The [deterministic theorem](runtime-batch-universal.md) leaves
private randomness untreated. This follow-up asks for exact finite
prices against an oblivious input when the comparison and learner
have equal peak budgets. Retain the negative-only, full-exposure
posting model. Every owner has a nonempty interval of feasible
batch lengths starting at one. The interface supplies the current
interval only at a batch start. These intervals are independent of
the random seed or previous cuts.

```text
Unconditional full-width grid
  random phase → take through next grid line when ready

Proposed rule
  random endpoint residue in 0,…,h−1
  each dispatch → use its feasible nonscalar endpoint of that residue
              └→ if none, take exactly one
```

For k = 1, with primary movement and fixed seek prices 1 and p ≥ 0,
predict the exact expected worst-case ratio

```text
max_{1≤m≤h} 1 + p(m−1)(2h−m) / (2h(p+m)).
```

For any k ≥ 1 predict the fixed-probe-only ratio (h+1)/2. For
arbitrary k, the first formula with p the sum of fixed prices
should extend to postings whose missing intervals induce invariant
primary movement. Preserve failures outside these assumptions.

## Checks

1. Enumerate every interval profile for 1 ≤ h ≤ N ≤ 7. Include
   profiles impossible under the memory law. Evaluate every color,
   every feasible comparator batch, and every nonempty subset of
   participating owners. Test endpoint forcing and the expected
   number of excess occupied learner batches.
2. For h = 1,…,128 compare integer maximizing suffixes directly
   with the continuous derivative rule at p = 0, 1/4, 1, 3, 16, 256.
   Retain all ties. Confirm the fixed-probe limit.
3. Construct hidden jumps with h = 2,…,9 and every active suffix,
   every placement in two full h-owner blocks, and two and eight
   repeated pulses. Compare exact average color bills to saturation,
   scalar and the offline dynamic program. Check finite and infinite
   last gaps and one or three equal fixed postings by direct scans.
   Include a clipped-grid policy as an adverse control.
4. Test alternating shifted pulses with unequal gap endpoints and
   give an explicit positive input where finishing early breaks the
   proof. Retain failures of the unqualified movement claim. State
   any execution savings only as counts in this mathematical model.

Only synthetic Python scans and arithmetic are involved. No new
engine option, graph access or timing protocol is part of this study.
