# Single-plan cost and certificate model

## Legal evidence

Take one immutable relation, a fixed selected orientation, a common opposite endpoint, sorted adjacency lists and fixed first-occurrence demand order. Repeated roots share a verdict. Their row multiplicities and ordinals survive filtering. A star self-pair checks whether the endpoint is a subject or object in the active graph, including other predicates. A plus self-pair needs a nonempty return. A missing predicate leaves only possible zero-length evidence.

An ordinary delivery reads the next neighbor or the end of the current posting. The key identifies the orientation, posting head and preceding neighbor, including a start marker. The end immediately after the maximum ID still counts, even when synthetic. Each pivot attempts each selected key at most once. A common opposite FIFO never restarts. Direct evidence consists of reaching the endpoint or exhausting a side. Meeting evidence also accepts a vertex actually reached by both sides. Seeds alone do not witness a meeting.

After an ordinary negative selected exhaustion for a root other than the goal, retain every reached vertex and the root. At a later posting boundary a retained vertex can skip its whole list. The retained union is closed under the selected edges and excludes the goal. Indeed every retained successor was either visited in the completed search or already covered by a previous closed set. The union can record the first owner of each vertex. A failed plus self-return does not publish the goal. A canceled or unfinished selected traversal cannot publish its own negative certificate.

## One offline plan

Let F count selected deliveries, U count distinct selected keys and R count opposite deliveries. Opposite events are all distinct and side identities are separate. For fixed positive integers p,q put K=p+q. The cost is

    W = p(F+R) + q(U+R) = pF + qU + KR.

The comparator chooses one opposite cutoff j from zero to its exhaustion L. It buys that prefix, then uses the shortest selected prefixes that complete the demands in order under the same evidence permissions. At a proper cut j<L, all earlier eligible negatives must finish selected work. They publish the same closed union for every proper cut, since opposite discovery or a meeting would contradict negativity. Skipping a covered list cannot discover anything outside the union. At j=L opposite information alone resolves the demands.

Write F(j),U(j) for the selected counts of this plan. The exact denominator is

    OPT = min_j [p F(j) + q U(j) + K j].

With fixed evidence and order, interleaving a final j opposite deliveries cannot improve this denominator. Revealing all j first only makes positive evidence earlier, and the proper-cut negative argument preserves earlier publications. In particular, no plan can combine different cutoffs for its two cost coordinates. On `floor` with equal prices and direct evidence, the minimum distinct cost is 7 at zero and minimum delivery cost is 8 at eight. The combined minimum is 16 at eight. The observed 32 would falsely exceed a factor of two if compared with 15.

### Computing the curve

Let ρ(y) be the earliest positive-length opposite arrival rank of y or L when absent. Generate each ordinary selected word with previous closed lists erased. Before a paid event e belonging to pivot x, the event's deadline is the minimum of L, ρ(x), and, with meetings enabled, ρ(y) for every earlier selected arrival y of this pivot. An arrival at e affects subsequent events only. That occurrence is required exactly when j is strictly smaller than its deadline. A distinct selected key is still required if any occurrence is required, hence its deadline is the maximum of the occurrence deadlines.

Two histograms therefore provide all selected multiplicities and distinct counts. A separate oracle recomputes the traversals from scratch using positions within each posting. Both count every cut, including final opposite exhaustion. A missing predicate needs no paid work at j=0.

## Scheduling and the factor-two bound

Let S be the selected tokens paid so far. A token is a pivot and a selected key. Write G(S) = p times token count plus q times projected key count. It is monotone and subadditive. A proposal e has incremental cost K on a new key or p on a repeat. Exact knowledge of freshness is required before delivery.

1. If G(S ∪ {e}) is below K(R+1), buy e alone.
2. At equality, buy e then the opposite event, committing both even if e succeeds.
3. On a strict crossing, buy the opposite event first. If a direct hit, permitted meeting or exhaustion resolves the pivot, waive e. Otherwise buy e.

Apply free skips and known verdicts before proposing a token. At proposal boundaries G(S) < K(R+1). It holds initially and follows by the three cases since one increment is at most K. Immediately after any j-th opposite event, selected price is at most Kj. Equality purchases the pair exactly at Kj. The strict case has yet to deliver its proposed token.

Let A be the final selected token set. At any j≤R split just after the j-th opposite event, using the empty prefix for zero. Let P be the paid selected tokens at that split and O(j) the selected tokens of the offline j-plan. Every later paid token lies in O(j). At a proper cut the same earlier negatives have to publish, so the selected words agree until a verdict. If an earlier selected event or opposite arrival already gave a witness against j, the live pivot would have ended by the later discovery. This also covers the selected event bought after a strict opposite step. At exhaustion there is no remaining selected suffix. Consequently

    G(A) ≤ G(P) + G(A minus P) ≤ Kj + G(O(j)).

When G(A) ≥ KR this also pays for the opposite side. Otherwise the last opposite purchase was strict and waived its proposal e. A tie or paying that proposal would have reached KR. For j<R the proposal e was still required against the first j arrivals, so (A minus P) ∪ {e} lies in O(j). This remains true if further selected tokens were paid after the waiver. By monotonicity and subadditivity

    KR ≤ G(A ∪ {e}) ≤ G(P) + G((A minus P) ∪ {e}) ≤ Kj + G(O(j)).

For j=R the opposite bill is already Kj. For j>R use G(A)<K(R+1)≤Kj. Thus both G(A) and KR are at most OPT, giving W≤2 OPT. The replay checks both inequalities on every job. Zero-price cases have zero cost and an undefined ratio.

## Limits

The rule assumes exact unbounded retention and exact novelty quotes. A lookup to price a proposed start may be canceled. No charge for the lookup, table writes, wall time, physical blocks, resident memory or allocation is included. The proof excludes arbitrary demand reordering, random access to unseen cells, variable prices, evictions and alternative negative evidence. It does not imply a simultaneous factor-two bound against independently optimized coordinates.

[The bounded-arity covering framework of Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf) already provides generic approximation and online guarantees for monotone covering with submodular costs. In known FIFO words, each threshold states that the selected occurrence must be bought or its opposite deadline reached. The purpose of the argument here is to check a concrete delivery order and the strict-crossing waiver under a specified evidence model. No priority claim is made.
