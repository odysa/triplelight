# One shared load moment suffices for rounding

Use the [same model and notation](PROOF.md) on roster 29, with all
singleton checks. Additional checks may use any subsets containing
neither A nor B. Write μₜ for the law used by the singleton check at t.
All these laws share the distributions of complete column histories.
Add just this condition for 0 ≤ ε ≤ 1.

~~~text
| E under μ56 of (L56−64)² − E under μ57 of (L56−64)² | ≤ ε.
~~~

The **same** load is measured in both laws. Comparing each law's own
load at its own gap would be a different restriction. If V is the
minimum expected bill under this condition, then

~~~text
(1−ε)/50  ≤  V − 1949  ≤  259(1−ε)/7946.
~~~

The threshold for a strict increase is exact. At ε = 1 the original
1949 construction works. At every smaller tolerance rounding up gives
1950, the feasible integer minimum. The interval leaves the unrounded
value open for ε < 1. In particular, even exact agreement on this
moment is weaker here in objective value than checking both gaps of A
together, which costs 1949.5.

## A bound that uses only the ordinary and mixed prices

Write X = L56−64, δ = −E[X] ≥ 0 and q = V−1949. The ordinary bound
gives q ≥ δ/2 because gap 56 has price ½. Under μ56, −64 ≤ X ≤ 0,
so E[X²] ≤ 64δ. Hence under μ57, E[X²] ≤ 64δ+ε. In this second law
L57 ≤ 64, so the integer floor expression for A satisfies

~~~text
2(F_A−64) ≤ 2 max(0,X) ≤ X² + X.
~~~

The first inequality follows by rounding down (1 + X + L57 − 64)/2.
The second uses the integrality of X. Thus 2E[F_A−64] ≤ 63δ+ε.
The mixed price for A gives 2q ≥ 1−63δ−ε. Combining with 2q ≥ δ
gives **q ≥ (1−ε)/128**. The [basic check](strong.py) tests the
integer inequalities over all 29,705 pairs of load deviations in
the bounding rectangle. The height is two, so the first load is
at most 456 words. The second is at most 64.

This argument also gives a simple upper bound. In the new 1949
construction, μ56 has L56 = 64 and μ57 has L56 equal to 63 or 65
with probability ½ each. The discrepancy is one. In the A-only
construction use the same row for both laws, making both moments ½.
Take the second construction with probability 1−ε and the first with
probability ε for every check. This preserves common marginals across
checks and gives **q ≤ (1−ε)/2**.

More generally let K be a positive integer and p > 0. Suppose the
ordinary certificate pays p/2 on both endpoints of a pair at capacity
K. Replacing those terms by p(F−K) improves the minimum by p/2.
Assume F is integer, satisfies 2F ≤ 1 + Lᵤ + Lᵥ, and its expectation
is fixed by the shared marginals. With the remaining prices nonnegative
the same argument gives a gain of at least p(1−ε)/(2K) over the ordinary
lower bound. This is conditional on those two certificates.

## A sharper lower bound from ordinary price perturbations

On this roster let O be the ordinary priced bill and s = E[O−1949].
This expectation is common across checks. Each history has O ≥ 1949.
For an endpoint t of either special pair let Dₜ = 64−Lₜ and δₜ = E[Dₜ].
Consider adding p **eighths** to the price at t alone. The
[network verifier](moment.py) computes the decrease in the minimum
numerator relative to 15592.

| Endpoint | p = 0 | p = 8 | p = 12 | p = 16 |
|---|---:|---:|---:|---:|
| 56 | 0 | 196 | 372 | 604 |
| 57 | 0 | 196 | 368 | 600 |
| 216 | 0 | 136 | 292 | 524 |
| 217 | 0 | 136 | 288 | 520 |

Taking bₚ from the first row, every history satisfies

~~~text
8(O−1949) ≥ max_p (p Dₜ − bₚ).
~~~

Take N special pairs and require r endpoint moments per pair to agree
between their two singleton laws, each to tolerance ε. Write m = Nr.
For the constants below the checker verifies on all 65 integers
0 ≤ d ≤ 64 that

~~~text
4m d(d−h−1) ≤ h max_p (p d − bₚ).
~~~

| N | r | m | h | Lower coefficient multiplying 1−ε |
|---:|---:|---:|---:|---:|
| 1 | 1 | 1 | 24 | 1/50 |
| 1 | 2 | 2 | 35 | 1/37 |
| 2 | 1 | 2 | 35 | 1/36 |
| 2 | 2 | 4 | 45 | 2/47 |

Under μₜ use d = Dₜ to get E[Dₜ²]−δₜ ≤ hδₜ + (2h/m)s.
In the opposite endpoint law the left side increases by at most ε.
As above, in that law twice the expected excess of the pair's floor
row is at most E[Dₜ²]−δₜ. Average these bounds over the r measured
endpoints in each pair. Sum over pairs and use the corresponding
mixed lower certificate. With Δ the sum of the m measured deficits,

~~~text
2q ≥ N(1−ε) − (h/r) Δ − (2h/r)s.
~~~

The ordinary prices give q ≥ s + Δ/2. Substitution yields
q ≥ m(1−ε)/(2(r+h)), as tabulated. For four moments, using only
E[Dₜ²] ≤ 64δₜ under μₜ would have given 2(1−ε)/65 instead.

## A sharper upper bound by deleting stays

Start with the four maximal checks at 1949. In the two rows that
include gap 56, L56 = 64 on both histories. In the two rows omitting
56, L56 is 63 or 65 with equal probability. For the following
construction a block can be one column, or use either of the two
three-block partitions from the proof, one partition at a time.

In any sampled history let dᵢ count selected stays in block i that
span gap 56. Erasing a block means removing just those stays. This
can only reduce loads and keeps all other stays eligible. Let
S = E[sum_i dᵢ²]. The common block marginals give the same S for
each row. Set H = 4098−S and α = (1−ε)/H.

* In a row that includes 56, erase every block together with
  probability α. Otherwise leave the history unchanged.
* In a row that omits 56, erase each block with probability α in
  mutually exclusive events. Leave the history unchanged for the
  remaining probability. The number of blocks never exceeds H.

In every row each block's law is the same mixture of its preexisting
law and its erased law. Use the resulting row for any check contained
in its support. The transformed μ56 has E[X²] = 4096α. For μ57,
erasing block i changes X² by dᵢ²−2Xdᵢ. Here sum_i dᵢ = 64+X,
E[X] = 0 and E[X²] = 1 before erasure. Thus the new moment is
1 + α(S−2). The discrepancy is exactly 1−Hα = ε.

Bill changes add over blocks. Erasing every block costs an extra
259/2 in expectation by direct replay. Hence q ≤ 259α/2. This gives
the following upper bounds on q per unit of 1−ε.

| Preserved marginals | S | H | Upper coefficient |
|---|---:|---:|---:|
| Each column | 125 | 3973 | 259/7946 |
| Blocks of 225, 2, 1 | 3551 | 547 | 259/1094 |
| Blocks of 223, 4, 1 | 3227 | 871 | 259/1742 |

The [exact replay](moment.py) checks all four rows at ε = 0, including
complete weighted block distributions after erasure, capacity, bills
and actual moments. Interpolating with the original laws covers every
ε in the stated interval. [Negative controls](controls.py) show why
the common orientation matters. Computing S before the initial swap
of columns 119 and 165 would give divisors 541 and 865 for the two
block partitions. The resulting discrepancies at nominal zero tolerance
are 6/541 and 6/865. Simultaneous preservation of both partitions by
the original four rows does not imply it for the erasure construction.

Sharing all bivariate column-history laws would fix this moment since
the square of an additive load uses products of at most two terms.
The argument above requires only the specified moments and gives no
general optimizer for choosing which correlations to retain.
