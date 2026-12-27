# Randomization under undisclosed FIFO work

**For a price plateau at m, random bits cannot improve the uniform online
factor.** The opponent fixes the graph and price before the scheduler
draws its coins. Each graph can be acyclic with in-degree and out-degree
at most two. Meeting certificates are allowed.

Use the [reply model](bound.md). Every announced cursor may advance at any
time. The price is unobserved. The scheduler can retain and reason about
every past reply. To obtain a reply at a cursor it must deliver that
cursor's preceding FIFO prefix, including cache hits, repeated discoveries
and list ends. Each role has its own keys. There is no arbitrary lookup
by vertex, degree or future content. An answer needs a certificate from
the two incident prefixes.

Let U(k)=[k>0] and C(k)=min(k,m). Suppose a randomized rule has expected
cost at most (1+p) times the optimum on every fixed input in world F and
at most (1+q) times the optimum on every fixed input in world R. The
comparator knows the graph and the price. A competitive rule must certify
almost surely.

| Case | Price in world F | Price in world R | Announced demands | Necessary |
|---|---|---|---|---:|
| One hidden price | C everywhere | U everywhere | one source, N targets | pq ≥ m |
| One hidden bit swaps prices | forward U, reverse C | forward C, reverse U | N disjoint pairs | pq ≥ m² |

The worst uniform factors are at least 1+√m and 1+m respectively. An
[equal-service rule](bound.md) attains the second. The first is the sharp
limiting factor of the [common-price clock](../crj-ticks-01/plateau/saturation-proof.md)
as resolution grows with unbounded arithmetic. The finite-resolution
bound has its own rounding term. For m=1 both cases coincide. [The swapped case](preference.md) has a matching upper bound along
its entire Pareto frontier.

## A hidden decision behind a shared tree

One scout per side can discover the lengths of two shared paths. We put
a private test behind the shared work instead. Learning every reply in
that work still leaves the next test undisclosed.

Build two disjoint components in traversal order. Reverse physical arcs
in the one reached from targets. Every demand is negative. On one side
use n roots, a power of two, with d=log₂ n. One stage has three parts.

1. A private entry for root i has two children. The first is leaf i of
   a binary tree directed toward its root H. The distance to H is d.
   For n=1 the first child is H. The second child is a private marker.
   Stable IDs put the tree first.
2. H starts a shared binary tree with w vertices including H. Fill by
   levels to height h=⌊log₂ w⌋. Expanding it takes L=2w−1 replies,
   one per edge and one per vertex for the list end.
3. From the marker a private path of d+h edges ends at a test vertex.
   Its row is empty or has one edge to this root's private entry in the
   next stage. The final stage always ends.

At each distance the tree vertices precede the private path vertex by
FIFO induction. All L occurrences for this root precede its test. The
other replies cost at most D=4d+2h+5 per participating root at unit
price. There are three at entry, 2d on the merge path before H, 2(d+h)
before the test on the private path, and at most two at the test.
Each stage uses fresh vertices. Every key in the shared tree is common
to the participating roots of that side and to no other stage.

Allocate even the unreachable entries. For each possible transition
allocate four further vertices with arcs a→c and b→d. Include a→b exactly
when the continuation is absent. These unreachable components keep total
vertex and edge counts fixed. Labels are independent of test outcomes.

## A finite random reference

Fix T and s>0. Let the shared widths L_F,L_R grow with L_F/L_R tending
to s. Write c=m and let e=1 in the common case or e=m for swapped prices.
Choose an integer K>T large enough that

    c K L_R ≥ T L_F + c T L_R,     e K L_F ≥ T L_R + e T L_F.

A fixed multiple of T suffices for all sufficiently large trees at this
scale. Use **K+1** stages on each side, allowing K successful transitions.
In the common case F has a single root whose first K tests always
continue. Each remaining side has N roots and independent Bernoulli(δ)
continuation bits, one per root per stage up to K. All these bits are
independent of algorithm coins. Take N a power of two.

Run the rule on this reference. Serialize committed batches in a fixed
order respecting each cursor. The following two properties define a good
event.

* Some demand survives K transitions on both sides. Failure probability
  is at most (1−δ^(2K))^N by independence across pairs. In a star the
  only source always survives, so the same bound suffices.
* At every random stage on either side none of the first m−1 distinct
  revealed private tests continues. If fewer are revealed only these
  count. Failure probability is at most 2K(m−1)δ. Conditional on every
  past revelation and the choice of the next test, a new reached test
  still has success probability δ. No other accessible reply discloses
  its bit. Apply this union bound before conditioning on survival.

For any ε>0 choose δ small and then N large enough that the total failure
probability is at most ε. On the good event, the first success at a random
stage required at least m different cursors to pass its shared tree. Its
keys cost at least mL under C and L under U. A deterministic single root
under C costs L. The surviving pair forces one side through K successes,
since its prefixes cannot meet and one must exhaust.

## Cut the graph before sampling the coins

For each side i and x=1,…,T delete all continuations of that side at
stage x and adjust unreachable padding. Use price world i. These 2T
transformations are fixed before sampling the rule's coins. Couple each
run to the reference using the same coins. The only accessible changes
are at tests that would succeed in the cut layer. Until the first such
reply the transcripts are identical, including announced next keys. All
the work charged before that reply persists. If the reference never sees
such a success its entire transcript persists.

Record, in reference order, the first successful continuation in each of
the first T layers of each side. Letters on each side occur in increasing
order. Append any missing letters in order at the end. On the good event
only one side can be missing letters. Let b_i(x) count the other side's
letters strictly before (i,x). Every cross pair has one earlier letter.

    Σ_x b_F(x) + Σ_x b_R(x) = T².

For the F cut, the bill divided by L_F is at least
x + (c L_R/L_F)b_F(x). For the R cut the bill divided by L_R is at least
x + (e L_F/L_R)b_R(x). A missing letter obeys the same bound because
the other side alone paid for K successes. This uses the choice of K.
Further commitments within a tie can only increase the bill.

Exhausting every root on the cut side is feasible. Its bill divided by
that side's L is at most x+η, with η=T max_i(n_i D_i/L_i). All work
outside the shared trees is bounded by charging one per occurrence.
For fixed T, δ and N, η vanishes as the trees grow.

## Sum the guarantees

Let S=T(T+1)/2 and P be the probability of the good event. Apply each
assumed upper bound on **each fixed input**, then average over the random
references and sum over x. Let B_i be the expectation of the sum of
b_i(x) on the good event, counting zero elsewhere. The upper bound is
never conditioned on the online rule's coins.

    P S + (c L_R/L_F) B_F ≤ (1+p)(S+Tη),
    P S + (e L_F/L_R) B_R ≤ (1+q)(S+Tη),
    B_F+B_R = P T².

Move P S to the right, divide by the coefficients of B_i and add. Let
tree sizes grow at fixed limiting ratio s. Use P≥1−ε, make ε arbitrarily
small by the finite choices above, then let T grow. For every s>0,

    2 ≤ p s/c + q/(e s).

Minimizing the right side gives pq≥ce. If either excess factor vanished,
taking s sufficiently small or large would contradict the inequality.
Thus any better guarantee must fail on an ordinary finite graph with a
price fixed independently of the coins. No expectation of a quotient
was replaced by a quotient of expectations.

## Limits

The construction can use exponentially many roots in T and tree widths
much larger than that population. A plateau at m places no bound on the
number of possible visitors. The proof leaves open the randomized case
of a fixed population or a hard limit of m possible visitors per position.
Degree probes, arbitrary reordering, transferring a complete negative
closure as a proof, price feedback, or skipping FIFO deliveries require
separate analysis. No latency or prevalence claim follows. The
[finite tests](traps.mjs) check the graph, disclosure coupling and count.
They do not prove the limit argument.
