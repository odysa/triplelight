# Finite advice bounds

These proofs concern the deterministic worst case for exact scalar
probes. The [access contract](THEORY.md) allows arbitrary advice, but
the same advice must serve all queries in the stated family.

## Why five probes cannot suffice at 80 bytes

Use 4,096 signals and 640 advice bits. Partition the signals into 314
successive blocks of size 13 and one block of size 14. For every block
right endpoint a request the B page starting at (a−1)4n+n. In the
self-join use (a−1)(4n+1)+1+n. The first returned inner subject reveals
Rₐ for every fixed 1≤L≤4,096. Differences give the 315 block sums.
If each page took at most five reads, simulating the batch would expose
at most 1,575 distinct signal coordinates.

Use independent blocks under a **nonuniform** input distribution. Within
a block of size q draw the number of ones j with probability proportional
to pⱼ, then choose a uniform vector of that weight. The masses are
symmetric, pⱼ=p_{q−j}. The first halves including the center are

    q=13   3330 4954 6406 7800 8667 9750 9965
    q=14   3793 5091 6364 7636 8400 9333 9800 9600

Let wⱼ=pⱼ/(Σp · binom(q,j)) be an individual vector's probability.
Use γ=6/5. At a transcript exposing a ones with u unexamined coordinates
in this block define

    stop(u,a) = max over j=0,…,u of binom(u,j) w_{a+j}
    V(0,a) = w_a
    V(u,a) = max(stop(u,a), [V(u−1,a)+V(u−1,a+1)] / γ).

For a fixed advice message, the batch is one binary tree on previously
unexamined coordinates. A successful leaf specifies every block sum.
Its unconditional probability mass, even before restricting to the
correct message, is bounded by the product of the stop values. At each
node the sum of successful leaf masses discounted by γ to the negative
number of **further** distinct reads is at most the product of V values.
Induct from the leaves. A split affects exactly one block, replacing
one factor by the sum of its two children divided by γ. Invalid paths
can be discarded.

Summing over messages, every input must be covered by its true message.
A cap of five probes per page therefore requires at least

    [1/(γ⁵ V₁₃(13,0))]^314 · [1/(γ⁵ V₁₄(14,0))]
      = (51666875/12636486)^314 · (628093375/141528384)
      > 2^640

messages. Thus **at least six scalar probes** are needed on some input
and request. The 32-probe plan could still be improved.
Fixing random tapes extends the proof to
zero-error algorithms with a worst-case cap. The input distribution
used here gives no corresponding six-probe result for the uniform mean.

[discount.py](scripts/discount.py) uses exact fractions and checks the
strict inequality. It also compares the product bound with 54 tiny
adaptive-tree optima. [search.py](scripts/search.py) is the optional
floating-point candidate generator. Only the explicit integer masses
and rational verification enter the proof.

## One prescribed sum page

Request just the final first-half marker with e=n. Its first term
reveals Sₙ. Write m=2^s for the maximum number of advice messages,
t for the scalar read cap and u=n−t. A fixed-message tree leaf prescribes
the sum of at least u unobserved bits. Its success fraction under uniform
bits is at most binom(u,⌊u/2⌋)/2^u. Summing over leaves and messages gives

    m binom(u,⌊u/2⌋) ≥ 2^u.

For u≥2 equality cannot suffice. It would require every successful leaf
to fill a largest Hamming layer of its remaining bits, while a correct
all-zero path must use the strictly smaller zero layer. Storing the
sum of min(n,m−1) fixed bits and reading the rest gives an upper bound
max(0,n−m+1). Thirteen bits can encode the whole sum for n=4,096.

### A stronger layer test

For each message suppress repeated reads, extend unassigned paths
arbitrarily and pad the tree to exactly t distinct reads. Choose the
input's weight w uniformly in any integer interval [l,h] within [0,n],
then choose a uniform word at that weight. Even under adaptive probes
the observed number a of ones has the hypergeometric distribution

    H_w(a) = binom(w,a) binom(n−w,t−a) / binom(n,t).

Conditional on w, all transcripts with a ones have the same probability.
There are binom(t,a) of them. Each leaf can report just one weight.
Consequently every feasible cap satisfies

    m D_t(l,h) ≥ h−l+1,
    D_t(l,h) = Σ_{a=0}^t max_{w=l,…,h} H_w(a).

For each a the sequence in w is unimodal by the ratio of consecutive
binomial terms. Its maximum equals its initial value plus all positive
increments. Summing gives

    D_t(l,h) = 1 + Σ_{w=l}^{h−1} TV(H_w,H_{w+1}).

For t>0 put k=⌊t(w+1)/(n+1)⌋. The increments of H from w to w+1 are
positive only above k and nonpositive at or below k. Couple the two
samples by changing one failure to success. Crossing k requires including
that item and exactly k other successes. Hence

    TV(H_w,H_{w+1}) = binom(w,k) binom(n−1−w,t−1−k) / binom(n,t).

For t=0 the distance is zero. Write C=binom(n,t) and G_w for the
distance numerator. A violating interval exists iff a contiguous sum
of C−mG_w exceeds (m−1)C. A maximum-subarray scan checks every interval.
Discarding a random sampled item maps each larger sample law to the
smaller one by the same stochastic map. This cannot increase the sum
of pointwise maxima, so binary search can find the cutoff.

[layers.py](scripts/layers.py) checks all 4,549 small interval identities
through n=12. At n=4,096 the interval from 1,144 to 2,952 violates the
bound at t=984 for s=7. The interval from 1,324 to 2,772 fails at
t=2,372 for s=6. Thus at least 985 and 2,373 scalar probes are needed,
respectively. The two tests can complement one another. At four advice
bits the central test gives 3,934 versus 3,933 for the layer test.
[The full table](expected/layers.json) retains both.
