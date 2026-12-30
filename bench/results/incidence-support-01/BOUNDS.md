# What can be shared from the ordered support census?

An incidence is a pair of a key and a predicate in one role. For role S the key is a subject. For role O it is an object. A key with d different predicates has fanout d. A single incidence can represent many triples. Its degree counts those triples. The support list records each predicate once.

These bounds use only marginal histograms, the joint counts and independently pinned degree maxima. Every claim below concerns this data and the stated class of representations. It gives no lower bound on RDF storage in general.

## Coinciding keys versus coinciding labels

Write S and O for the subject and object incidence sets, and S(x) and O(x) for their label lists. Let H count keys present in both roles and C count pairs in both roles. The count of distinct labels over those keys can be very different from C. The latter adds one for each occurrence of a label at a matching key.

The measured union of pairs is |S| + |O| − C. From the distinct endpoint count alone, any object-only key must add at least one pair outside S, and conversely for S-only keys. This gives the lower bound 1,097,585,173 records. The observed union is 1,180,945,810 records.

The most that can disappear by coalescing one label at the same key is exactly C label occurrences, before role information and any degrees are charged. Here C = 14,029,448, or 1.174% of |S| + |O|. In a fixed 14-bit ordinal body, this saves at most 196,412,272 bits, or 24,551,534 bytes without padding. This bound is specific to removing duplicate ordinals. Other techniques can also compress gaps, skew, keys, or correlated lists.

### A ceiling from marginal fanout

Let A(j) and B(j) count keys with at least j labels on the two sides. At each paired key, the intersection size is bounded by the smaller fanout. Expand that minimum as a sum of indicators of reaching depth j on both sides. Among any m paired keys, at most m, A(j), and B(j) keys can reach depth j together. Thus an upper bound on common pairs at those keys is

    U(m) = Σ_j min(m, A(j), B(j)).

The corresponding fanout capacity is attained by pairing both fanout sequences in descending order and taking the first m. The actual key identities and label sets may prevent such alignment. The bound needs no independence assumption.

The full H = 33,580,954 paired keys have capacity 94,691,333. Before observing C, the marginal fanouts improve the union lower bound to 1,100,283,925. Inverting the monotone bound, the least m with U(m) ≥ C is 385,547. At most C keys can have a positive intersection. Therefore between 19,551,506 and 33,195,407 of the H keys have disjoint lists. The lower endpoint means **at least 58.22% of shared keys lack even one common label**.

A separate calculation limits exact-list interning across roles at the same key. Equal lists must have equal fanout. For each fanout d, keep the lesser of the two role counts as available matches at d. Pick the E largest d values from this multiset, where E is the measured number of equal lists. Their sum bounds the number of common pairs those E equal lists could hold. Each list has at least one label. Here E = 3,494 and the resulting interval is 3,494 to 525,126 pairs. At least 13,504,322 common pairs belong to unequal lists. A criterion requiring full equality would miss those pairs. No conclusion follows for a separate dictionary that can share across different keys.

## Omitting a fixed group of common predicates

Consider a set F of k predicates used for every key. A list of d labels loses at most min(k,d) incidences. Summing over keys gives the marginal cap in [label_caps.tsv](label_caps.tsv). Each of the P − k other predicates must still occur at least once, so at least P − k incidences remain. To bound how many keys can vanish entirely, spend the incidence cap on the smallest fanouts first, using only fanouts at most k. This is a relaxation that allows incompatible keys to spend the same global label budget.

The object ranking uses the exact number of distinct objects in each predicate. Its first eight therefore maximize covered O incidences. Write G for their observed mass. For k ≤ 8 a ceiling is G − (8 − k), since each remaining predicate contributes positively. For k > 8 each new label contributes at most floor(G/8), the upper bound on the eighth-largest mass. Use the minimum with the marginal cap. The subject ranking instead uses triple count. It may differ from ranking by distinct subjects. Its measured eight-label coverage supplies no corresponding maximum.

For a single F of eight labels in both roles, at most 619,266,492 subject and 185,947,814 object incidences can be omitted. Even granting both maxima simultaneously, **389,760,952 role incidences remain**. The maxima need not be attained by the same F. The independent drop8 policies choose two lists by different ranks. Their actual combined removal is 508,753,701 incidences. Nothing in these counts identifies those predicates or their overlap. Removing a label from the support map still requires consulting its original predicate frame when the label could match.

## From support to join multiplicity

The [degree bounds](join_bounds.tsv) describe three SELECT patterns on one simple graph with bag semantics. Every variable name below is unconstrained except for the equalities displayed. Different variables may bind the same term. The same triple may fill two roles.

| Shape | Two triple patterns | Count |
|---|---|---|
| ss | ?x ?p ?a . ?x ?p ?b | Σ over (x,p) of S-degree squared |
| oo | ?a ?p ?x . ?b ?p ?x | Σ over (x,p) of O-degree squared |
| so | ?x ?p ?a . ?b ?p ?x | Σ over common (x,p) of S-degree × O-degree |

The query would count all bindings, including choices of the predicate. No query was executed here. For a fixed (x,p), the two leaves are chosen independently, giving the indicated product. If the labels are instead required to differ, the number of ordered **label choices** at one key is d(d−1). [Fanout buckets](fanout.tsv) sum these choices exactly. Counting the corresponding triple bindings would require weighting the labels by degree.

For one role let m be the number of incidences, u the number of unit degrees, T the number of triples and D the maximum degree of a single incidence. D comes from the pinned historical census. The lower and upper witnesses below relax incidence identities and use only these totals.

- For a lower bound on the sum of squares, reserve one degree D and all u units. Split the remaining mass T−u−D as evenly as possible among m−u−1 entries. Transferring one unit from a larger to a smaller entry separated by at least two reduces the square sum until the entries differ by at most one.
- For an upper bound, initialize each nonunit entry to two and concentrate the remaining mass on as few entries as possible, topping each at D. Moving a unit from a smaller unfixed entry to a larger one increases the square sum. The bounds concern relaxed degree vectors and may be loose for a realizable RDF graph.

For shape so, C is a lower bound because every contributing product is positive. For an upper bound choose the C largest entries of each side and align the larger with the larger. Exchanging an inverted match does not decrease the sum, by the nonnegative product of the two degree differences. For a fixed descending opposite vector with zeroes past C, moving a unit from a later nonunit entry to an earlier unsaturated one cannot lower the dot product. This yields the same concentrated degree vectors as above, independently on each side. [The implementation](bounds.py) evaluates the dot product on at most four constant runs per role.

Those assumptions permit a wide interval for so, from 14,029,448 through 7,018,890,724,245. Sparse support overlap alone gives weak information about multiplicity. The measured dual stream does contain both degrees. The public release intentionally retains only the commitments and aggregates.

## Validation and limits

The [offline tests](tests.py) exercise 2,916 small fanout cases and 10,000 aligned degree-product cases. They also reject 23 receipt mutations and 17 model changes. The tests check formulas on finite domains and complement the arguments above.

The role histogram reconstruction checks total keys, incidences, triples, triple mass at keys with multiple labels, maximum fanout and the fixed-width bit formula. The ledger verifier checks table, directory, padding, shared key and payload identities. Exact page-by-page layout choices for adaptive lists, codebook collisions or differential rows require the original sequence. Independent agreement on the two ordered degree streams does not certify a working on-disk encoder or a query plan.
