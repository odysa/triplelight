# How much can an optimizer learn from one completed search?

Suppose a change to a join plan delivers the same pairs in a new order. Do we need to execute the new plan to find its traversal cost? For the [paired model](../README.md), a completed trace gives a certified interval. It also bounds **how many more events would resolve the uncertainty**. A narrow interval can be useful even when the new search visits a part of the graph absent from the original trace.

This is a counterfactual analysis tool for engine developers. Running a plan first and analyzing its replacements has a cost. On a stable graph with identical demands, a live answer cache could simply return the previous answers. The experiment concerns the work a different ordering *would have required* without that cache. It gives no elapsed-time guarantee, prediction on a new snapshot or policy for turning on CRJ.

## Assumptions and units

Each distinct endpoint role has its own deterministic event stream. One round advances each role of an unresolved pair by **one event** and then tests for completion. One paid neighbor or row end counts as one event. There is no test between the two advances. Positive arrivals along a nonempty path can prove a direct hit or a meeting. Exhaustion settles any remaining negative. Neither a root seed nor a second copy of a binding buys a new event. Reuse across requests is local to the two roles, with all previously purchased prefixes retained.

A ticket e with two distinct roles is settled at depths i,j if a fixed Boolean predicate P_e(i,j) is true. It is increasing in each coordinate. Direct and meeting certificates both have this form. The proof below also applies to arbitrary increasing predicates of two coordinates. It excludes choices or deductions dependent on a third role, changes of adjacency order, lookahead, eviction, speculation, dropped answers and stops at a result limit. A cyclic graph and a source equal to its target are allowed. The two roles remain separate in that case.

Let h be a retained vector of prefix lengths settling **every** requested ticket. Any proposed order can be checked using only events inside this box. No suffix length or unread neighbor is needed. The order is fixed throughout a comparison. A permutation of the original distinct tickets suffices, but the bounds also apply to a different menu certified by h. For a smaller menu, ensure the proof rule and tapes are unchanged. Retain the original input if replay must preserve duplicate rows, payloads or their order.

## A replay that can continue past a missing event

Process the proposed tickets in order starting at depth zero. Until the current ticket is settled, advance both roles if both are below h. If one is at h, advance just the other. They cannot both be at h while the ticket is unresolved. Call this a capped replay. It is a calculation on recorded history. A real paired search always pays for both events.

Let B count replay rounds advancing both roles, U count those advancing only one, and D = B + U. Let Q be the proposed execution's **actual paired rounds**, and E the total number of role events it would buy beyond h. A role event is keyed by role and position, even if the same physical row was visited by another search.

**Interval and read bound**

    B + E <= Q <= B + U
    U = 0 exactly when E = 0
    B + 1[U > 0] <= Q <= D

Thus U bounds the number of extra role events for an exact replay. For the price alone at most max(U−1, 0) additional events suffice. Double round counts to get logical traversal events. Retrievals, scheduler work, allocations, degrees and elapsed time are different units.

### Proof by coupling the two histories

Settling one ticket under the unrestricted paired rule cannot increase the sum of absolute depth differences between two states. Suppose it takes k more rounds from the slower state. At least one of its incident depths must have been behind by k or more. Otherwise just before its final round both depths would already have dominated the other state's final pair, contradicting monotonicity. On that coordinate the difference shrinks by k. On the other it grows by at most k. Other depths are unchanged. Equal round counts preserve the distance.

From the capped state at the start of a ticket, compare its capped settlement to a fresh unrestricted settlement from that *same* state. They share all initial paired rounds. If the capped run then takes u positive single steps, the unrestricted run needs a further a paired rounds with 1 ≤ a ≤ u. The capped proof is available by then, or a stream has already exhausted. The depth difference on these two coordinates is a and u−a. The cost of this discrepancy in the sum of absolute differences is exactly u.

Apply the triangle inequality after each ticket, using the nonexpansion for the unrestricted step from the two incoming states. The distance between final vectors x (real) and z (capped) is at most U. The same bound holds for every common ticket prefix with its own U.

Let P be the sum of positive components of x−z and N the absolute sum of negative components. Since z ≤ h, P ≥ E. We have

    P + N <= U
    P - N = 2Q - (2B + U)

The upper bound follows from P−N ≤ U. For the lower bound use P−N ≥ 2E−U. The first attempted single step is also the first step for which the real execution must read outside h. Its prefix cannot shrink. If no such step occurs the two runs coincide. This proves all three claims.

### Exact price before buying the last missing event

When U is zero or one, return D. Otherwise follow the real execution using cached events, fetching a missing event only when it is actually needed. Stop if the next fetch would be number U. That event would be compulsory, so E ≥ U. Both cost endpoints then equal D. If there is no such fetch, the run completes with the exact count. This does not reconstruct the last witness, the final cursor positions or a query result. The separate original trace already certifies all tickets. The code in [clipped.py](clipped.py) takes its proposed order twice, once for the interval and once for refinement.

If the old trace is itself paired on the same menu and used A rounds, any new complete run needs at least one token of each old pair of advances. Otherwise the final depths for that ticket would both be at or below their unresolved pre-round values. These A tokens are distinct and lie inside the original box. Hence 2Q ≥ A + E for that box. The same counting argument gives Q ≤ 2A. A larger box may reduce E, which preserves the inequality. The tables show this extra lower bound separately.

## More retained information can only tighten the interval

For the same order and initial state, increasing any cap by one cannot increase D or decrease B. If it changes a replay step, it increases B by at least one. Thus the exact-price endpoints B + 1[U > 0] and D are nested under any extension of the retained prefixes. The proof assumes that each cap extends the *same* stream without changing the proof predicate.

**Starting-depth lemma.** With fixed caps, adding one unit to any starting depth within its cap decreases each of D and B by either zero or one.

To see this, induct on the remaining tickets. Unrelated tickets pass the difference along. Consider a ticket incident on the raised left coordinate, with a and b events remaining under the two caps. After d steps the advances are min(d,a) and min(d,b). The number of paired rounds is min(d,a,b). The raised start changes a to a−1. By monotonicity the duration d stays the same or falls to d−1.

* If d stays the same, the final states are identical once d ≥ a. Only the local pair count can fall, by at most one. For d < a the extra left unit persists, with both local counts unchanged. Apply the induction hypothesis.
* If the duration falls by one, d ≤ a. Otherwise both left coordinates would already have reached the cap at step d−1 of the original run. The final left depths now coincide. If d > b the final right depths also agree and both local counts change by at most one. If d ≤ b, both local counts fall by one and the raised run ends one unit behind on the right. By induction, its remaining cost for each count increases by zero or one.

Exchanging left and right handles a raised right depth. This proves the lemma for any feasible starting vector.

**Cap lemma.** Raise a left cap by one. The first difference, if any, replaces a right-only advance by a pair. Compare the suffix starting immediately after this step. The two left positions are now frozen at their respective caps. With other depths equal, this change can only reduce the total remaining D and increase or preserve the remaining B.

For the last statement, induct through the remaining tickets. For a ticket not using this frozen role, the same action occurs in both runs. On its own tickets only the partner can advance. The higher frozen position may save t of those single steps and leaves that partner t events behind. First compare suffixes with the same partner depth by induction. Then use the starting-depth lemma t times for the raised cap. The shortfall adds at most t to the remaining D and cannot reduce the remaining B. This proves the claim. The first changed step itself increased B by one. The argument is symmetric for a right cap.

This is a statement about nested sets of available prefixes. It does not say that acquiring more evidence pays for itself.

## Sharpness on actual graphs

For every H ≥ 2 and j between 1 and H there is a bipartite DAG with three requested edges. Pad the adjacency lists with disjoint sources and sinks so that the forward and reverse arrival ranks are

| Ticket | Forward | Reverse |
|---|---:|---:|
| e = (s,t) | H+1 | H |
| f = (x,t) | H | 2H |
| g = (s,y) | H | j |

The source IDs satisfy s < x and the target IDs y < t. Every walk has length at most one. Interior meetings do not occur. Use H−1 smaller filler targets before y on s and before t on x. Insert H−1 incoming neighbors below s and H−1 between s and x at t. At y choose j−1 smaller and H−j larger incoming neighbors besides s. Swap all unused fillers to a spare target so every labeled in-degree and out-degree stays fixed. [The constructor](test.py) gives disjoint integer ranges.

The original order e,f,g uses 2H rounds. It purchases H events on each forward role and 2H at t. It never opens the reverse row at y. Every paid event and answer is identical across j. Under g,f,e the capped replay spends H single steps at s, H pairs on f and nothing on e. Thus B = U = H. The true cost is j + H. Both endpoints and every integer between them occur.

With j = H−1 and j = H, the first H−2 replies on the unseen reverse stream agree. Every other requested role stream agrees in full. An exact price algorithm restricted to sequential prefixes on these roles needs H−1 new events in the worst case. This matches the price bound. Direct access to an arbitrary rank, lookup in another posting, count summaries for subranges, or knowledge of the entire graph falls outside this lower bound. A separate four-role example considers the width of ambiguity with richer observations.

## Checks

Run from this directory. Use a fresh scratch path outside the packet.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test.py | cmp - expected.json
```

The executable checks include 55,296 ordered comparisons over the 16 directed two-node graphs on all four tickets and the 512 directed three-node graphs on a specified three-ticket menu, every permutation pair, direct and mixed certificates, and repeated tickets. An independent calculation uses the minimum over first-arrival and exhaustion corners. In 36,853 comparisons no extra events were necessary to reconstruct the full execution. In 43,383 the price was already exact. These are exhaustive counts for those menus, not a workload sample. An additional 42,560 cap and 170,240 start comparisons enumerate increasing predicates on depths 0 through 2, including predicates that do not come from graphs.

## What the history study can certify

Use the sibling generator and spelling diagnostic. Put this packet in `order/pricing/`. From this directory, choose a new absolute path for `OUT`.

```sh
mkdir "$OUT"
(cd ../../generator && python3.12 -IBS -Werror kit.py generate "$OUT/panels")
python3.12 -IBS -Werror history.py "$OUT/panels/data" ../../spelling/diagnostics.tsv "$OUT/report"
python3.12 -IBS -Werror reuse.py "$OUT/panels/data" ../../spelling/diagnostics.tsv "$OUT/sharing"
diff -ru report "$OUT/report"
diff -ru sharing "$OUT/sharing"
```

We use all 79 active panels. Candidate counts reflect **five proposals for each** and are not independent. Reverse first-occurrence order, sort the distinct pairs by source, sort by target, sort by a fixed hash, or group by the sum of the two ranks modulo the larger role count. Row-major and column-major give the same partner sequences and the same price. The number of distinct proposals varies with the panel.

The original history is **reconstructed**. [history.py](history.py) checks how often the modeled round, event and edge totals reproduce the original [diagnostics](../../spelling/diagnostics.tsv). It cannot authenticate the whole original execution from those totals. Number order and lexical order on bare IRIs are sensitivity controls. The latter matched direct-mode round counts but missed three meeting panels. We then checked how the store numbers RDF terms. Sorting complete terms with the closing angle bracket puts the term for 100 before the term for 10. This order reproduced all 79 × 6 forms × 2 modes of the original diagnostic. The comparison is explanatory. It was developed with the recorded counts available.

All prefix quotes receive only retained role states. Independent [first-arrival checks](oracle.py) on the full graph compute the true price of each proposal. The additional tests below disclose exactly what information each can reuse.

* **Role** retains only a separate event prefix per current search, with hits and exhaustion.
* **Row** retains a neighbor sequence, including an end if purchased, on each (direction, row) key. It takes the longest observed prefix across all roles. Reconstruct each FIFO until the next unavailable reply. A completed row can serve many searches.
* **Degree** also gives the observer the exact degree of each relevant oriented row. A fully witnessed row can acquire an end for free. This includes degree-zero rows.
* **Dual** also indexes witnessed edges in the opposite direction. Use these extra neighbors only when they supply the entire row as certified by the degree. Never jump over an unknown gap.

The last two controls supply metadata that the first two do not have. Every recovered tape is checked against actual BFS, including exhaustion. The checks require nested horizons and test the direction of both price bounds after every extension. No result assumes constant-time rebuilding.

| Mode | Evidence | Exact prices / 395 | Certified cheaper | Certified worse | No increase certified | Extra reads for price |
|---|---|---:|---:|---:|---:|---:|
| Paired | Role | 156 | 16 | 0 | 237 | 6,814 |
| Paired | Row | 182 | 30 | 20 | 245 | 4,255 |
| Paired | Degree | 183 | 30 | 23 | 245 | 3,889 |
| Paired | Dual | 226 | 44 | 66 | 259 | 2,703 |
| Meeting | Role | 156 | 49 | 0 | 272 | 4,301 |
| Meeting | Row | 168 | 56 | 6 | 279 | 2,595 |
| Meeting | Degree | 188 | 56 | 12 | 281 | 2,261 |
| Meeting | Dual | 228 | 64 | 41 | 285 | 1,718 |

Extra reads count missing per-role events during independent price refinements for all proposals. They exclude assigning and checking the interval. They are not physical I/O counts. Without extra information the lower bound missed **every** actual regression, including all 85 meeting losses. An unflagged rewrite can still regress. The safe condition is an upper bound no greater than the incumbent.

### Using the upper bound

For each panel keep the original order unless the least upper bound among the proposals strictly beats its work. Break proposal ties in the order above. Score the chosen order independently. This table gives sums across 79 panels with one choice per panel. Hindsight uses the cheapest actual price among these same proposals and the incumbent. It is not a search over all orders.

| Mode | Evidence | Switches | Original rounds | Selected rounds | Hindsight |
|---|---|---:|---:|---:|---:|
| Paired | Role | 10 | 4,609 | 4,507 | 4,204 |
| Paired | Row | 15 | 4,609 | 4,283 | 4,204 |
| Paired | Degree | 15 | 4,609 | 4,283 | 4,204 |
| Paired | Dual | 20 | 4,609 | 4,217 | 4,204 |
| Meeting | Role | 24 | 3,205 | 3,041 | 2,956 |
| Meeting | Row | 25 | 3,205 | 3,030 | 2,956 |
| Meeting | Degree | 25 | 3,205 | 3,030 | 2,956 |
| Meeting | Dual | 28 | 3,205 | 3,001 | 2,956 |

No chosen order used more rounds than the original. The meeting comparison makes the overhead visible. Across panels the row representation kept 4,341 reply positions and reconstructed 8,234 role positions. The dual representation held 9,205 row positions after reconstruction and received 16,146 degree fields. These are counts summed over separate panels, without byte packing or peak-memory claims. Selection and five replays could easily cost more than the traversal saved. This is an offline tool, with no execution flag.

[All proposals](report/prices.tsv) retain the three term orders. The `lower` and `upper` columns give the capped interval. Columns `low` and `high` in that file add the original paired charge bound. [Sharing comparisons](sharing/receipt.tsv) use only the capped interval. See also the [uncertainty lower bound](../uncertainty/README.md) for what even an exact degree table can hide.
