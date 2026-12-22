# Boundary overlaps when the FIFO is nearly full

This analysis extends the [transient reservation game](runtime-batch-cap.md).
It is motivated by the 780 unresolved cells in its post-registration
recount. Those cells and the construction used for larger residuals
are already known. The new formulas and checks below precede the new
enumeration. No engine or workload measurements are planned here.

```text
Earlier upper bound
  each comparison interval → count intersecting groups and movements
New upper bound
  locate a full-overlap batch → inspect its two boundary groups
       → identify the trigger behind a second movement on one owner
       → jointly price that interval and its neighbor when necessary
```

## Predictions

Retain empty support, full fixed exposure, the same monotone discovery
and the same reservation and information model. Study the **particular**
algorithm G that always commits the largest affordable ready batch.
Its worst-case ratio need not equal the best causal deterministic
price. Use k ≥ 2 fixed postings and d ≥ 2 guaranteed lanes, capacity
h ≥ d, χ = 1 + ⌈(h−1)/d⌉ and u = h−1−(χ−2)d. The proposed exact
worst-case prices are

| Condition | Saturation price |
|---|---:|
| χ = 2 | 2 |
| χ ≥ 3 and u ≥ 3 | χ(k+2)/(k+χ) |
| χ ≥ 3 and u ∈ {1,2} | max(A,C,P) below |

For the last case set e = 3−u. The three separate constructions use

```text
A = (χ−1)(k+2)/(k+χ−1)
C = [χ(k+2)−e]/(k+χ)
P = [(χ+2)(k+2)−e+1]/(2k+χ+2).
```

In particular, simply deducting the unavoidable singleton overlaps
from the old price may underestimate the ratio. A trigger in a
neighboring batch can move the lone owner before its local turn.
A pair of interleaved comparison batches is predicted to attain P.
Check the sufficient condition k²+e ≥ 2χ and C ≥ P for equality
of the new saturation and causal deterministic minimax ratios in
the last case. Compare with all previous lower and upper bounds,
including the singleton policy.

## Frozen checks

1. Use all previous 2,176 (h,k,d) cells through h,k = 16 and
   1 ≤ d ≤ h. Retain prior prices for cases outside the new domain.
   Compare both causal deterministic bounds using exact fractions.
   Report all equalities, improved prices, remaining gaps and cases
   where omitting P would give the wrong price for G.
2. For N = 1,…,8 enumerate every nondecreasing profile F with
   i < F(i) ≤ N. Use w = 16,32,64, s = 8, B = wN, h = 4,…,N and
   2 ≤ d ≤ h restricted to χ ≥ 3 and u ≤ 2. Check the overlap and
   edge conditions for every comparator interval, including all
   neighboring legal intervals, against G's actual cuts.
3. For all h = 2,…,9 and 2 ≤ d ≤ h test k = 2,3,8 and q = 2,16,64.
   Each construction uses w = 16, s = 8, B = wN, Δ = sd. Check
   q pulses per comparison component. When χ = 2 use q full
   learner groups with an opposite-color owner at each end and
   a feasible comparison pairing neighboring equal colors. For
   χ ≥ 3 use the previous two-posting shifted lists with first
   intersection width two when u ≥ 3. With u ≤ 2 use both widths
   u+1 and one to test A and C, and the paired family for P.
   Include both finite and shortened fixed postings on the shifted
   and paired cases. Retain startup and infinite-gap differences.
4. In the paired case start G with h owners and then two. The
   discovery sequence is h+2 through i=h, 2h+1 at h+1 and
   N = 2h+1+⌈h/2⌉ afterward. The comparison uses intervals
   [h−2,h+1) and [h+1,2h+1). For r = 0,…,2q−1 define
   xᵣ = 4r, yᵣ = xᵣ+2, zᵣ = xᵣ+4. Fixed postings begin at 2
   and 6 with stride 8. Additional postings duplicate the second.
   Use the even and odd pulses in the two comparison batches
   respectively. In G's second batch give the owners x,y of their
   own parity. Elsewhere assign x,z of the same pulse together,
   alternating two owners per comparison and learner intersection
   where available. Omit x on each such intersection's first pulse.
5. On each constructed input check the proposed comparison and
   greedy bills and the optimum of the unchanged suffix DP by
   direct interval walks. Verify feasibility, lack of support,
   fixed probes, primary movements and startup charges separately.
   Retain every generated case and its order digest. Use a repeated
   derivation and preserve counterexamples if a prediction fails.

No new static-policy optimality is inferred from equality for G
alone. The analysis excludes positive witnesses, clipping, partial
fixed-posting exposure, allocator failures, dynamic resizing and
timing or storage costs.
