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

## Correction after an aborted first generation

The first attempt at `700865deac9fe73bbae8ed866dc2b39fd02d906f`
stopped at h = 6, k = 2, d = 3 with `wrong rule challenged`.
The prescribed second width two is legal. At h > 4 the waiting
frontier reveals h−2 at that point, so neither rule actually takes
width two there. The first 271 ordered records survive in the
[partial archive](../bench/results/runtime-accounting/flow/batch-scalar-incomplete.jsonl.gz)
with decompressed SHA-256
`4a282dafa92ad41eae9f9439200db1e9293f22b6a8ae07f0f72aa6b9d94baccd`.
They must agree with the same prefix of the corrected generation.

Retain **all** original width-two inputs and bill the prescribed
widths directly under a separate `forced` label wherever they
differ. Bill both actual rules on those same inputs and retain
their outcomes as controls. Add a post hoc second width h−2 when
it differs from two and require the intended schedules there.
Leave all other predictions, checks and arms unchanged.
