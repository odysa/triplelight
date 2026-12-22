# Causal grouping after a drop in lane capacity

[Boundary pricing](runtime-batch-edge.md) determined the saturation
policy's exact worst case on the registered resource model and left
81 cells with unmatched bounds for the best deterministic causal
policy. This new analytical round was designed with that grid in hand.
It targets the 30 h=3 cells and the 15 remaining cells with u≥3.
The other 36 cells involve coupled intervals and retain their
previous bounds unless separately addressed. This is a follow-up
on known discrepancies. No execution switch is proposed.

```text
Previous lower examples
  choose pulses for each completed group → count effects of all cuts
New lower example
  observe current width → choose current list colors from earlier residue
  → compare completed same-color runs in FIFO order

Previous upper policy
  always take largest affordable group or use all singletons
New upper policy
  saturate until capacity first falls to d
  → take a fixed number of singletons once → resume saturation
```

## Fixed scope

Keep the [causal transient-head game](runtime-batch-cap.md), with
empty support, full fixed-posting exposure, no cross-batch sharing
and the same byte limits. Each current batch width is committed
before revealing the next owners' primary postings. A deterministic
learner may remember all completed work and know the fixed postings.
This is not a randomized lower-bound experiment. Write
χ = 1+⌈(h−1)/d⌉ and u = h−1−(χ−2)d.

1. **Hidden colors.** For h≥3 and k≥2 the proposed all-ready
   causal lower bound is min(2,h(k+1)/(k+h)). Use the previous
   parity postings. Choose r=3 when h=3 or k≥3 and r=4 otherwise.
   Each learner singleton takes the current color. At each wider
   group give the first owner that color only if the current run
   has length nonzero modulo r. Leave the interior empty. Switch
   colors and activate the last owner. Compare by pure runs of
   up to r consecutive owners. The prediction is a telescoping
   charge with only bounded initial and terminal loss in pulse units.
2. **Intentional singletons.** At χ≥3, u≥3 consider saturating
   until the first batch start where the learner's heap allowance
   equals d, before clipping by readiness. Take a = u−1 singletons
   there, then resume saturation. Put m = χ+a−1 and

   `R = [m(k+2)−a]/(k+m)`.

   The predicted causal optimum is R if all these conditions hold.

   * k≥2, max(k,2+1/(k+2)) ≤ R ≤ min(S,k+1−1/(d−1),χ(k+2)/(k+χ)),
     where S=h(k+1)/(k+h).
   * Define χ′ = 1+⌈(h−1)/(d+1)⌉. If χ′<χ require
     χ′(k+2)/(k+χ′) ≤ R.
   * Otherwise require u′ = h−1−(χ−2)(d+1) ≤ 2,
     (χ−1)(k+2)/(k+χ−1) ≤ R and
     [χ(k+2)−(3−u′)]/(k+χ) ≤ R.

   A clipped prefix of whole learner singletons has no crossing
   charge. A target that overlaps m+1 groups instead of m is
   predicted to have two additional single-owner boundaries.
   It requires a neighboring charge. Preserve every failure and
   retain all prior gap signatures.

## Finite checks

* Reopen all 2,176 prior cells by exact arithmetic. Check every
  previous difference against its registered label. Enumerate
  all post-drop compositions via the independently counted
  coefficient histogram for each new intentional-singleton claim.
* On every ordered partition of 1,…,9 owners at h=3,4,5 and
  k=2,3,8, use eight parity pulses. Compare actual learner,
  comparison and optimum by direct interval scans and check the
  telescoping discrepancy, including endpoint losses. Also check
  that every common learner prefix produces identical lists.
* For each predicted intentional-singleton cell, enumerate every
  crossing geometry. The comparison prefix has one initial piece
  of any positive size and zero or more subsequent pieces of size
  at least d+1. Attach every nonempty post-drop suffix keeping
  total length at most h. Check the charged prices for every number
  of active groups and singleton count, including a last clipped
  group. Retain a count and order digest for these records.
* For each such cell run the charged two-posting construction
  against the new policy with first overlap two and q = 2,16
  pulses, with both finite and shortened terminal postings. Use a
  common initial 3h owners and reveal another ⌈h/2⌉ after the
  learner's first h. Compare the same input to pure saturation,
  the optimal feasible comparison and an exhibited alignment.
  Separately use identical even keys on the first two newly
  separated owners, all fixed postings odd. Record any increase
  in fixed work. All scans use w=16, s=8 and Δ=sd.

Preserve ordered generated records and verify replay. These checks
do not measure allocator behavior, CPU time or a corpus response.
