# Work, information and the graph adversary

## Ordered proof model

The input is a finite simple directed relation on labelled vertices, one known
predicate, a fixed common goal and an ordered list of fully bound positive-length
demands. A duplicate receives its earlier verdict. A vertex can return to itself
through a nonempty walk. Each posting is strictly increasing by label. Each
cursor is a FIFO breadth-first traversal. Positions on the two sides are disjoint.
An edge delivery and a posting end each cost one logical event, including on
empty lists. A root is expanded once. Arrivals include actual returns to the root
and exclude zero-length seeds.

The selected FIFO restarts on a new root. The opposite FIFO is retained at the
common goal. A positive proof needs the other endpoint as an arrival or, in
meeting mode, a common actual arrival on the two sides. Exhaustion with no
positive proof establishes failure. Only a completed selected negative whose
root differs from the goal publishes the root and reached vertices. This closed
union can skip whole postings at boundaries. There are no other free verdicts
apart from already established results. In particular, positive suffixes cannot
be transferred. Ordinary deliveries remain mandatory even with visible degrees.

For positive integer prices p,q set K=p+q. Let F count selected deliveries,
U count distinct selected keys (posting, preceding ID or START), and R count
opposite deliveries. Each side's key also includes its orientation.

    S = p F + q U
    W = S + K R
    OPT = min_j [p F(j) + q U(j) + K j].

The offline comparator buys j opposite cells and finishes in the same demand
order with the shortest permitted selected prefixes. It must use one j for both
price terms. Against any proper opposite prefix all earlier eligible negatives
must exhaust selected work and publish the same closed union. Skipping inside
it never reaches a new vertex outside. Revealing an interleaved plan's final
opposite prefix first can only shorten its selected requirements. Full opposite
exhaustion answers all demands. Thus this minimum prices the best interleaving
with the same evidence. The comparator knows the graph but must buy its proof.

The online policy knows the prices, labels, demands, sorting rule, public family
and allowed metadata. It learns unseen neighbors through paid FIFO returns only.
It may retain its own transcript. Arithmetic, prior-cell lookup and free proof
checks are outside W. Assume enough memory and no interruption. The objective is
the supremum over **fixed** inputs of expected W divided by that input's OPT.
Zero-price cases are excluded. The input precedes private randomness.

## Positive repeated work and committed pairs

Let h≥2, b a positive multiple of K/gcd(p,q), and use pairwise distinct labels
unless shared explicitly. For each of h roots x give it one edge to y. The y
posting contains b−1 small private sinks then the goal g. Place z other private
predecessors of g before y in the opposite order. Set

    F = h(b+2),  U = 2h+b,  z = (pF+qU)/K.

This is integral after every full root since F−U=(h−1)b. Physical selected work
is discounted on all b cells of y after the first root. For any cutoff j≤z
opposite arrivals are disjoint decoys. Every selected word must finish, including
in meeting mode. A larger cutoff alone costs more than S. Hence OPT=S.

A proposed selected cell costs K if new and p otherwise. Compare its resulting
selected price with K(R+1). Below it, buy selected only. On a strict crossing
buy opposite first and waive selected only if opposite settles this pivot.
At equality commit both in either order, allowing the same one-way waiver on an
opposite-first settlement. This includes adaptive or randomized tie directions.
Every opposite event through z is useless. Consequently each complete step has
R=floor(S/K) and the finish has **W=2 OPT pathwise**. The final selected
event of every root after the first is a discounted tie. The repeat fraction
(h−1)b/[h(b+2)] tends to one when both parameters grow.

A second construction makes the successful paths private. Each root points to
y then a private t, and t points to g. The y posting has b−1 sinks and its END.
The FIFO visits y before t, then reaches g before opening y's children. Keep
z lower predecessors of g before all t and use F=h(b+4), U=4h+b to set z.
The dead posting's END is now the repeated tie. No shared positive suffix can
supply the goal. The same calculation applies. Both constructions depend on
the stated proof and tie rules. [Terminal waivers](TERMINAL.md) change a rule.

## Two arms with hidden cycle length

For arbitrary causal interleavings, take one demand x→g. All deliveries cost K,
so divide by K. Choose a nonempty increasing list of candidate cycle lengths
k₁,…,kₙ with maximum H, a≥0 guard pairs, M=2H and c=4a+2.

Start from disjoint length-M cycles f and r, numbered from zero. The f cycle
follows physical edges, the r cycle follows transposed edges. Set x=f₀ and
g=r₀. Add a private low and a private high outgoing sink per guard pair at each
main vertex and the same number of low and high private incoming sources. Every
main label lies strictly between the low and high labels.

* In world (s,i) shorten side s to kᵢ by exchanging the successors at kᵢ−1 and
  M−1 in that side's orientation. Its remaining vertices form a separate cycle.
* In the positive world exchange physical arcs f_(M−1)→x and g→r_(M−1) for
  f_(M−1)→r_(M−1) and g→x. The main x-to-g path has 4H−1 edges.
* The two original cycles supply the reference transcript. They need not be a
  candidate world.

All worlds share labels, all labelled in/out degrees and the first and last a
neighbor IDs on every posting in both orientations. Only middle entries change.
To hide local and global first/last row fences at a specified width B, take a
divisor d of B with 0 < (a mod d) < d−1. Add (−4Ha mod d) isolated self-loop
rows after the low labels and before the main labels, then (−(2a+1) mod d)
such rows after **each** main label. There are 4Ha low rows in either order.
Every main listing starts at global offset zero modulo d. Its changed cell has
offset a modulo d and there is a later high row. Thus the centers are interior
even at the end of a partial block. For a single predicate all six triple sorts
reduce to the two checked orders. For a=1, B=256, d=4 suffices.
This construction does not hide encoded sizes, checksums or arbitrary probes.

### First differences and proof prices

Number events from one. Define d(1)=a+1, d(k)=c(k−1)+1 for k≥2. At the first
center a low entries precede the main successor. Until the second center the
FIFO also processes the high entries, the first END, a queued low sink ENDs
and the next low entries. Later center gaps are c because the previous high
sink ENDs are also pending. The excursion through a shortened cycle costs c
per main vertex, with 2a+2 main deliveries and 2a empty-list ENDs.

The first observed difference on the short side is Dᵢ=d(kᵢ). Its full exhaustion
cost is Lᵢ=c kᵢ. Both components remain disjoint. The other word agrees with the
reference through its full length cM ≥ Lᵢ+T, where T=Dₙ. The exact negative
OPT is Lᵢ. Both positive words first differ at d(M)≥2T.

On the positive input, direct OPT is d(4H−1). A meeting split at k edges from x
costs d(k)+d(4H−1−k). Private leaves cannot meet. For H≥2 both sides having
at least two edges minimize this sum. For H=1 split at one and two. Thus a split
at H attains meeting OPT=d(3H−1)+T. After paying T on both arms, finishing F
still attains meeting OPT. Direct-only mode adds T to direct OPT.

See [the finite game](GAME.md) for the exact expectation against the best
adaptive single-cell schedule. No construction supposes that all possible
executors must procure evidence through these two words.
