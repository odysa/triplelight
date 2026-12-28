# How much can one complete history hide about another order?

An observer knows the exact paid history for one order of reachability demands. How accurately can it predict the work of the same evaluator on a second order before reading any more edges?

**Across all nonempty histories and alternative orders, the supremum of the largest compatible cost divided by the smallest is four.** A prediction equal to the baseline cost has worst-case multiplicative factor two, and no predictor using just this information can guarantee a smaller factor. The example has seven positive tickets, a directed graph of depth one, identical vertex IDs, identical incoming and outgoing degrees at every ID, and identical paid events at every step of the baseline. Even fixed-length samples from both ends of every ordered row can agree.

## What is measured

Use a finite immutable directed graph for a single predicate. A ticket `(s,t)` asks whether a path of positive length goes from s to t. The two orders p and q permute the same nonempty set of distinct, already bound tickets. Process each order from fresh state. Repeated copies in a bag can keep their payloads for replay after the first occurrence.

* Give every source an independent forward FIFO search and every target an independent reverse FIFO search. Keep the roles separate even at equal IDs. Seed each root for free. Read its oriented adjacency rows in increasing ID order. Pay one event per returned neighbor, including a repeat, and one per actual end of row. A root is a positive arrival only on a real return.
* Inspect the two retained prefixes before paying. A direct hit in either direction proves the ticket. The mixed variant also accepts a vertex positively reached by both searches. An exhausted search without a positive witness disproves the ticket.
* If undecided, pay **both** next events, then recheck. Retain all progress. Use no third root, oracle answers, speculative steps or evictions. The public degree table aids the observer only.

Write `R(p)` for the number of paired rounds. Event work is `2 R(p)`. A baseline history gives every paid reply, its role and position, and the ticket boundaries. It includes no unread row contents, access traces from hidden probes, or summaries that encode them. Compatibility requires the same orders, rule, labeled vertex set, degree table and baseline history. The two proof rules are analyzed separately.

## Why the factor cannot exceed four

Fix a graph. Let h and x be the final vectors of per-role event counts for p and q. Each ticket has an upward-closed local proof predicate on its two prefix lengths. Every final vector still certifies every ticket. In an undecided round of p, at least one of the two next events belongs to x. Otherwise the current two prefixes already dominate the corresponding prefixes of x. Charge that round to such an event. No event is charged twice. Exchanging orders gives

$$
\max(R(p),R(q))\le \sum_v \min(h_v,x_v).
$$

In particular `R(p)/2 ≤ R(q) ≤ 2 R(p)` on each compatible graph. If q stays within h on any completion, every decision of q replays identically on all completions. If costs differ, every completion therefore uses at least one event beyond h, giving

$$
2R(q) \ge R(p) + \sum_v (x_v-h_v)_+ \ge R(p)+1.
$$

Thus the ratio across compatible completions is strictly below four on each finite instance. The bound concerns uncertainty across graphs compatible with one history. On a *single* graph the order ratio remains at most two.

## Seven tickets approaching four

Take integers `H ≥ 3` and `1 ≤ L ≤ H−2`. All edges go from a source side to a disjoint target side. Label core sources `A < B` and targets `X < Y`. Lower-case `a,b` are auxiliary targets and `x,y` auxiliary sources. There are three core edges `AY, BX, AX` and four auxiliary edges `Aa, Bb, xX, yY`. Each two-letter name denotes both a directed edge and a ticket. The ordered core lists have the following exact form. Ranks start at one.

| Role | Private vertices at the start | Remaining neighbors in order |
|---|---:|---|
| F(A) | H−3 | a, X, Y |
| F(B) | H−2 | b, X |
| R(X) | H−3 | x, A, B |
| R(Y) | H−2 | y, A |

The opposite lists `R(a), R(b), F(x), F(y)` have their respective core partners `A, B, X, Y` at rank L on the easy graph and H on the hard graph. The next section constructs them explicitly. All four switches use the same bit for this pair of graphs.

| Order | Tickets | Rounds per ticket | Total rounds |
|---|---|---|---:|
| p, either graph | AY BX AX Aa Bb xX yY | H, H, 0, 0, 0, 0, 0 | 2H |
| q, easy | Aa Bb xX yY AX AY BX | L, L, L, L, H−1−L, 1, 1 | H+3L+1 |
| q, hard | Aa Bb xX yY AX AY BX | H−2, H−1, H−2, H−1, 1, 1, 1 | 4H−3 |

The first two tickets of p expose exactly the four core lists through their last neighbor. Each remaining ticket already has a hit. The four initial tickets of q have disjoint role pairs. Next AX reaches rank H−1 on both core roles, leaving one round each for AY and BX. Ties, including `L = H−2`, pay both events. Every ticket ends by a direct hit in a root row. No row end is needed, and the two sides of a ticket have disjoint sets of positive arrivals. This gives the same histories under either proof rule.

For instance, H = 128 and L = 1 give 256 baseline rounds and either 132 or 509 rounds in the second order. For fixed L the ratio `(4H−3)/(H+3L+1)` tends to four. A single point prediction within factor β of both costs requires their ratio to be at most `β²`. This proves the minimax factor two. To make both ends of every row agree for any fixed sample depth k, choose `L = k+1`.

## Labeled construction and collisions

Put `d = H−L ≥ 2`. Give each side fresh contiguous IDs in the following block order. The source side comes first. All named blocks, even those of the same size, are disjoint. Primes denote distinct shadow vertices.

| Source side | Target side | Size on each side |
|---|---|---:|
| low anchors | low anchors | L−1 |
| private padding for X, Y | private padding for A, B | H−3 and H−2 |
| low fillers for A, B | low fillers for X, Y | d per core vertex |
| x, y | a, b | 2 |
| x′, y′ | a′, b′ | 2 |
| A, B | X, Y | 2 |
| high fillers for A, B | high fillers for X, Y | d per core vertex |
| high anchors | high anchors | L−1 |

Install the seven ticket edges and the private padding edges in the core table. For each core vertex C with opposite auxiliary c, connect its d low fillers to c′ and its d high fillers to c in the easy case. In the hard case exchange c and c′ for those edges. Orient every edge from the source side to the target side, including for C equal to X or Y.

On each side connect every anchor to **all** opposite fillers, auxiliaries and shadows. There are no other edges. Each affected row now starts with L−1 common low anchors and ends with L−1 common high anchors. These sets are empty at L = 1. In an auxiliary row the core vertex follows the low anchors immediately on the easy graph. On the hard graph it follows d further low fillers and hence has rank `L+d = H`. The same padding protects the lists belonging to the fillers themselves. An observer can choose *any* row on either side.

| Vertex type | Degree on its nonempty orientation |
|---|---:|
| Core | H |
| Private padding | 1 |
| Auxiliary | H+L−1 |
| Shadow | H+L−2 |
| Filler | 2L−1 |
| Anchor | 4d+4 |

The opposite orientation at every ID is empty. A switch preserves each ID's degrees. Only its auxiliary, shadow and 2d filler rows change. All differ first at rank L from either end. Each side has `6H−2L−1` vertices. The total is `4H−3 + 8d + 16(L−1)(d+1)` edges, counting the core and padding edges, the switch edges and the anchor edges. The anchor construction can use quadratic space in H. Its purpose is to protect arbitrary row choices.

## Exact cost of resolving independent switches

Use n ≥ 1 disjoint copies with disjoint ID ranges and concatenate each order by copy. Promise the observer the whole construction except for one independent easy/hard bit per copy. Denote easy and hard rounds by `u = H+3L+1` and `v = 4H−3` and write `r = v/u`. The total for j hard copies is `nu + j(v−u)`.

Each permitted probe depends on at most one named copy. A copy is exposed when a reply distinguishes its bit. Consider an adaptive observer on the all-easy input. If its transcript exposes t copies, changing any remaining bits preserves every reply and hence every decision. In particular all remaining copies can simultaneously be hard. A guaranteed interval containing the total needs upper/lower ratio at least

$$
1+(1-t/n)(r-1).
$$

This is exact on the promised family. Read t predetermined bits. With j hard among them return `[nu+j(v−u), nu+(j+n−t)(v−u)]`. The ratio is worst at j = 0. Thus a guaranteed ratio `1 ≤ α < r` needs at least `ceil(n(r−α)/(r−1))` exposed copies in the worst case. Exact determination needs n. For a point estimate with multiplicative factor β substitute `α = β²` and use the geometric mean of the interval endpoints.

The cost in physical observations depends on the interface.

* **Ordered prefixes.** Allow adaptive requests for any incoming or outgoing list, from either end in the fixed ID order. Charge newly exposed neighbor positions, including positions passed to reach a later one. No changed list was touched during p, and no extra positions are free in this probe model. Fewer than L positions from either end reveal nothing on a changed list. Exposing a copy therefore costs at least L additional labels, even with prefix reuse or when the row is encountered inside a longer FIFO traversal. Reading L incoming labels at a distinguishes the bit. Exact recovery costs nL on this family. If a whole prefix is one unit request, only the n-request lower bound applies. The free samples allowed in the indistinguishability statement would also change the additional label charge.
* **Indexed access.** The exact rank of A in R(a), a sorted lookup returning that position, or a one-based select at L suffices in one query per copy. Arbitrary Boolean membership can test an edge from a known low filler to a. Boolean membership restricted to the seven tickets always returns true. If neighbor order is unconstrained, a differing neighbor can appear first. These interfaces do not carry the L multiplier.
* **Excluded information.** A global index, compressed skip, arbitrary reordering of a list, or a query aggregating several copies can bypass these charges. The proof addresses probes with the specified replies and costs. It makes no latency, byte, cache, or unrestricted database lower bound.

For any fixed `1 ≤ α < 4` take `L = floor(cH)` with `0 < c < (4/α−1)/3` and H sufficiently large. The limiting ratio `4/(1+3c)` exceeds α. Thus a positive fraction of copies must be exposed, giving worst-case Ω(nH) extra sequential labels or Ω(n) indexed probes for certified intervals.

For randomized **exact** answers with error at most `δ < 1/2` on every input, use independent fair bits. Conditional on the coins and a transcript leaving any bit unexposed, the chance of guessing the total correctly is at most 1/2. Fixing all other bits still leaves two distinct totals. The probability of exposing every copy must be at least `1−2δ`. Some input therefore needs at least `(1−2δ)n` expected local probes, or `(1−2δ)nL` expected sequential labels. This argument does not give the same bound for probabilistic approximation.

## Reproduce

Run from this directory with Python 3.12 and standard library only.

```sh
nice -n 18 python3.12 -IBS -Werror verify.py | cmp - expected.json
```

The verifier builds both ordered adjacencies from edges and independently steps each FIFO through neighbors and ends. It checks all 16 combinations of the four auxiliary switches, including combinations outside the two-graph promise. It checks degrees, disjoint IDs, ranks, row samples from both ends, entire baseline traces, both proof rules, disjoint-copy totals and every subset of revealed bits for five copies. A separate control runs all 512 directed three-vertex graphs including loops on five fixed ticket menus and all order pairs. It checks answers against transitive closure and verifies the prefix-overlap inequality. For each fixed baseline order and proof rule it compares repeated degree/history signatures to the first representative, counting comparisons per alternative order. If q never leaves the recorded prefixes its whole trace must agree. Finite checks support the construction. The inequalities and limiting statements follow from the arguments above.
