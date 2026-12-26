# Exact finite two-arm game

Use the labelled cycles and permissions in [MODEL.md](MODEL.md). Here the
online policy can choose either side after **every** delivered event. It need
not commit pairs. The lottery below uses the promise on candidate graphs.

## FIFO certificates

Let D₀=0, δᵢ=Dᵢ−Dᵢ₋₁, T=Dₙ and Zₜ=Σᵢ≤ₜ δᵢ Lᵢ. The exact normalized values are

    deterministic    1 + max_i D_i / L_i
    randomized       1 + λ,   λ = max_t D_t² / (2 Z_t).

Fix all private coins and follow the reference until both lists of threshold
probes, events at the Dᵢ ranks, have been ordered. If a long side exhausts
first, append the missing probes in any order respecting each arm. Its cost
cM≥Lᵢ+T already covers all bounds below. Before world (s,i)'s probe, including
the decision to purchase that event, all observations agree with the reference.
An unprobed such world remains consistent. If both arms have passed T, there
are no missing probes. A nonterminating run on a possible input has infinite
cost and cannot improve the bound.

In world (s,i), pay at least Lᵢ plus the opposite threshold progress preceding
that probe. Each earlier opposite probe j contributes its δⱼ. Partial work
between probes can only increase this bill. Even abandoning the short side
for opposite exhaustion pays at least this much. For every i the later probe
of the two at level i gives the deterministic lower bound.

For any prefix t, assign probability δᵢ Lᵢ/(2Zₜ) to each side's world i≤t. Each
pair of threshold probes on different sides in the prefix charges δᵢδⱼ exactly
once, to the later one, after dividing by the appropriate world's OPT. The
total excess numerator is at least Dₜ². Average the fixed-seed inequality over
the private coins. This is a fixed prior and a worst **fixed** input lower
bound. Choosing a different graph after observing a random seed is unnecessary.

For the upper, probe sequentially up to each requested threshold. Once a return
differs, finish its side. Deterministically advancing both sides to each next
threshold costs at most Lᵢ+Dᵢ. For a lottery, partition levels into consecutive
blocks. Within a block (l,h] advance the first arm through h and then the other
through h. One fair orientation coin for the whole script gives expected
opposite wait (D_l+D_h)/2 to every level in the block, on either side.
The construction below achieves waits at most λ Lᵢ.

When no difference appears through T on both sides, use the positive fallback
in [MODEL.md](MODEL.md). With meetings the ratio is one. Direct-only excess is
T/d(4H−1) ≤ T/(2Lₙ) ≤ λ since Zₙ≤T Lₙ. Thus including this positive graph does
not change either value.

## Constructing a lottery

A nondecreasing wait vector y is realizable if

    2 Σ_{i≤t} δ_i y_i ≥ D_t²     for all t, with equality at n.

Start with nondecreasing upper bounds uᵢ satisfying the inequalities, initially
λ Lᵢ. Clip all uᵢ to a common cap until the endpoint is exact. The implementation
takes the smaller of the current bound and the remaining weighted average.
Before the clipped part the prefix inequalities follow from feasibility.
Across a flat suffix the slack is a concave quadratic in Dₜ with nonnegative
endpoints, hence every intermediate prefix is feasible too.

The following decomposition avoids enumerating all partitions. Initially the
remaining probability mass m is one. Use slack
sₜ=2 Σᵢ≤ₜ δᵢ yᵢ−m Dₜ² for the unnormalized residual. Cut at all zero slacks,
including zero and n. On each open interval between consecutive cuts l,h the
block profile has slack Hₜ=(Dₜ−D_l)(D_h−Dₜ) at unit mass. Remove a ticket
with mass min sₜ/Hₜ over interior indices.

* This mass is positive and at most m. The mean of a nondecreasing vector on
  a prefix of a block is at most its full-block mean m(D_l+D_h)/2.
* The residual inequalities survive by construction. Within each old block
  the same amount is subtracted from each coordinate. At every tight cut t
  the adjacent residuals satisfy yₜ≤m(Dₜ₋₁+Dₜ)/2 and
  yₜ₊₁≥m(Dₜ+Dₜ₊₁)/2, using the new m. Thus the residual stays nondecreasing.
* Each removal creates another tight cut or uses up all mass. With all prefixes
  tight the residual is exactly m times the singleton-block profile.

This yields at most n nested partitions. All arithmetic in the checker is exact.
The construction uses O(n²) rational operations after finding the bounds.
Numerator sizes and the cost of arbitrary-precision operations are separate.

## Dense lengths

For levels 1,…,n the largest prefix controls. Dᵢ/Lᵢ is increasing. The ratios
Dₜ²/(2Zₜ) are running weighted means of (Dᵢ+Dᵢ₋₁)/(2Lᵢ). The latter sequence is
(a+1)/(2c), (5a+4)/(4c), then 1−(3c−2)/(2ci) for i≥3. Direct substitution
gives, for n≥2,

    λ = T² / [ c (c n(n+1) − 2(5a+1)) ].

There is a closed form using at most **four** partitions. Let πⱼ leave the first
j levels singleton and put the rest in one block. Merge identical partitions.

    w_n = λ
    w_0 = (2λc − D_1)/(T − D_1)
    w_2 = λ a/(T − D_1)
    w_1 = 1 − w_0 − w_2 − w_n.

Here π₂ and πₙ receive separate contributions even when n=2. Nonnegativity
of w₀ follows from λ≥D₁/(2c). Expanding w₁ gives
T[(4a+1)n−6a−1]/[(cn(n+1)−2(5a+1))(T−D₁)]≥0. The first mean is λc.
For i≥4 consecutive means differ by λc from πₙ alone. The third minus the
second is [λ(D₃−D₁)+w₂(T−D₁)]/2=λc when n≥3. Since every partition has
the same weighted total, the common residual on levels 2,…,n must vanish.
For n=1 just toss the orientation coin.

Both values tend to two for fixed a as n grows. Together with the strict
upper bound in [TERMINAL.md](TERMINAL.md), this rules out any uniform factor
below two even with adaptive randomized interleaving, in this FIFO model
with unbounded finite graph sizes. This supremum concerns scalable graph families. It says nothing about
typical inputs or a fixed machine's maximum label space.

## Free logical inference on the promised graphs

Change only the stopping permission. A policy may now infer the sign from
its observations, including the full public promise, with zero error. A
negative cannot be distinguished from the positive before its own Dᵢ or an
opposite d(M)≥2T. The positive can be identified at 2T and no earlier, since
an untested final candidate on either side remains consistent. In the charging
argument, a reference continuation leaving the positive at d(M) already paid
for every missing bound Dᵢ+T. Append remaining probes as before.

* Using shortest **identifying** prefixes as denominators, replace Lᵢ by Dᵢ.
  The positive denominator is 2T. The deterministic value is two and randomized
  value is 1+maxₜ Dₜ²/(Dₜ²+Σᵢ≤ₜ δᵢ²).
* Against the original FIFO denominator, the full prior alone gives a lower
  bound (2T²+Σδᵢ²)/(2Zₙ), tending to two on dense levels. The exact finite
  value follows below with bᵢ=Dᵢ. Include the positive floor 2T/OPT_positive
  when taking the worst ratio. Such a cross-model ratio can be below one.

With no positive alternative, free inference on promised negatives costs zero.

## General bill versus denominator

The following is a statement about ordered ranks. Graphs must independently
justify the observation and charging conditions above. Let bᵢ≥Dᵢ be the bill
for finishing the distinguished arm, cᵢ≥Dᵢ its reference denominator, and the
other arm sufficiently long to protect bᵢ+T. Knowing which arm differed must
permit finishing for bᵢ. For the short-arm worlds alone the deterministic
value is maxᵢ (bᵢ+Dᵢ)/cᵢ. The exact randomized value is

    max_{t, μ} [ D_t² + 2 Σ_{i≤t} δ_i b_{μ(i)} ] / [ 2 Σ_{i≤t} δ_i c_{μ(i)} ],
    where i ≤ μ(i) ≤ n.

Move each prior increment δᵢ to the same arm's later target μ(i), multiplying
by its reference price before normalization. Its probe cannot be earlier,
so it still pays the opposite progress at i. The same pair argument gives
the lower bound, including when several terms move to one target.

At a proposed value v the tightest nondecreasing wait caps are
uᵢ=min_{j≥i}(v cⱼ−bⱼ). These caps satisfy the cumulative inequalities exactly
when all displayed lower bounds hold, by choosing each minimizing j. Clip and
decompose as before. The implementation starts with identity transfers and
raises v to the best prefix ratio for the current suffix minimizers until all
inequalities hold. Each increase requires changing a minimizing affine bound
before another increase. Ties favor the earliest index and a pair of affine
functions crosses at most once. O(n²) iterations of O(n) rational operations
suffice. For ordinary FIFO work bᵢ=cᵢ=Lᵢ the identity transfer already works.

For the additional positive world with inference, the same scripts finish at
2T if all probes match. Taking the maximum of that world's separate floor and
the short-arm value is necessary and sufficient.
