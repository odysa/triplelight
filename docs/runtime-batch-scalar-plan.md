# Does a single scalar after a capacity drop close the gap?

The [two-event panel](runtime-batch-sponsor.md) found 11 unresolved
labels with h = d+3 ≥ 6 and k = 2. At the single remaining h = 4,
k = 3, d = 2 case, this new calculation predicts failure. Both
predictions use earlier data. All observations concern the
[abstract causal game](runtime-batch-cap.md), without graph reads.

```text
Price at the first allowance of d
  full d groups       → critical width h covers (1,d,2)
  one true singleton  → critical width h covers (1,1,d,1)
                         transfer to left and right neighbors
                         charge earlier sponsor together
```

## Claim to check

For k = 2 and h = d+3 ≥ 6, saturate until the first batch
start with d heap slots, take one deliberate singleton, and
resume saturation. The exact deterministic minimax price should
then be 11/5. A comparison containing four groups must have
geometry (1,1,d,1). Two singleton boundary transfers and the
true singleton give 13/6 before pairing, 22/10 when paired.
Three-group crossings have a true singleton. Three-group
comparisons before the change have both edges of width one.
The shifted lower at initial intersection width two should
match, including all ordered replies.

## Frozen checks

* Reopen all 2,176 previous prices and the full 12 unresolved.
  At k = 2 test every possible prefix of a crossing with internal
  groups at least d+1, every positive suffix and every possible
  participant count and charged group subset, including the
  option to omit the true singleton. Check all earlier receiver
  sizes up to h and the late scalar. Check every shock composition
  by independent coefficient and recursive enumeration.
* For k = 2, h ∈ [6,16] and d = h−3, compare the single-scalar
  rule and saturation in both directions. Use the earlier shifted
  construction with initial width two, the coupled construction
  and an adjacent identical-owner control. Build each of the
  first two attacks against both rules. Use q = 2,16 pulses for
  shifted and identical, q² coupled pulses under the waiting
  construction with t = s = 0, first width h, second width two.
  No infinite terminal for the waiting construction. Retain both
  finite and infinite terminal for the other two. Check each
  bill by exact offline optimization and direct simulation.
* Use h = 4, k = 3, d = 2 and the same coupled choices as a
  counterexample to a generalization at 13/6. Include the first
  finite q = 2 control even if the limit has not emerged.
  Record every increase, tie, decrease and violated extrapolation.
  Require ordered replay against the prior archive digest.
