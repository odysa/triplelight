# Three labels suffice for hard static list selection

The [general decision test](PROOF.md) checks a fixed set of probes.
Here the probes themselves must be chosen. This proof uses a balanced
subclass and proves the required criterion again within that subclass.

**Theorem.** Given labeled margins and the joint edge counts between degree classes of a simple bipartite graph, minimum-cost static whole-list determination of

    F(A) = Σᵢⱼ aᵢ Aᵢⱼ bⱼ

is NP-hard. This holds when each list costs its original degree, row messages lie in {1,2,3}, column messages lie in {1,2}, and every nonempty nonfull cell is half full. The decision version on the balanced subclass defined below is NP-complete. Unit list prices also suffice. The decision input lists vertices explicitly,
uses integer data in binary and asks whether the budget suffices. The
source problem has three specified terminals.

Here all vertices, messages, margins and prices are public. A purchase set is fixed before seeing any incidence. It pays the sum of the prices of the selected rows and columns, even if an edge is encountered twice. It succeeds when any two fillings agreeing on these complete lists have equal F. The messages may vary within a degree class. If both messages were functions of their respective degrees, the joint table alone would determine F and no hardness statement of this form could apply.

## A balanced subclass with its own certificate

Write Rᵢ and Cⱼ for degree classes on the two sides. A cell is empty, full or **active**. An active cell has exactly |Rᵢ||Cⱼ|/2 edges, with both sizes even and at least four. Each vertex's specified degree is the sum of all opposite class sizes across full cells plus half their sum across active cells. Each side's class degrees are distinct. These conditions are easy to verify.

A realization always exists. Bisect each active class in any way, mark the halves 0 and 1, and join equal marks in each active cell. This fills exactly half each local row and column. Every vertex in each such cell has at least two neighbors and at least two vacancies there. Other fillings need only preserve the stated margins and cell counts.

For each class form the set of messages on its unread vertices. An empty set means all its lists were bought. Call a class mixed if this set has size at least two. A purchase is valid exactly when, for each mixed class, the union of unread message sets of its active neighbors has size at most one. Apply this on both sides.

* **Necessity.** Take two unread rows of one class with different messages and two unread columns of active neighbors with different messages. The columns can lie in the same class or two different classes. In the bisection construction assign opposite marks to the two rows and opposite marks to the two columns. Exchange the present diagonal of this 2 by 2 rectangle for the absent diagonal. Each touched cell keeps its total because the rows belong to one class. All vertex degrees stay fixed. The observed lists are unchanged and the two answers differ by a nonzero product of message differences. Transposition proves the column condition.
* **Sufficiency.** Account once for every forced edge and each additional edge seen on a bought list. Subtract their incidences from vertex degrees and cell counts. The remaining edges connect unread vertices through active cells. For a mixed row class, all remaining opposite messages have one common value b. Its contribution is b times the sum of each row's message times its remaining degree. An empty neighbor union contributes zero. Do the same for mixed column classes. These two collections of edges are disjoint because mixed classes cannot be adjacent. Every remaining cell has constant messages on both sides, so multiply its remaining count by those two values.

Thus there is a polynomial-time check of a proposed purchase on this subclass. No general criterion outside the subclass is needed. With positive costs, one can keep all vertices bearing a sole unread message, or keep an entire mixed class unread. These enlargements preserve the criterion.

## Embedding any active class graph

Choose distinct even sizes uᵢ ≥ 4 on the active row side and distinct even sizes vⱼ ≥ 4 on the active column side. Prescribe the desired active bipartite graph. Pick D larger than the sum of all these sizes. Give active classes target degrees dᵢ = D+i and eⱼ = D+j, with indices starting at 1.

For each active row class add a private column class of size

    dᵢ − Σ_{j adjacent to i} vⱼ/2 .

Fill its entire cell with that row class. For each active column class analogously add a private row class of size

    eⱼ − Σ_{i adjacent to j} uᵢ/2 .

Fill its entire cell with that column class. Leave every other unspecified cell empty, including cells between private classes. Give every private vertex message 1. All private sizes are positive integers. Private column degrees equal uᵢ and private row degrees equal vⱼ. On each side those degrees are distinct and below D. The active targets are distinct and above D. Hence the intended classes are precisely the true degree classes. Private lists disclose nothing beyond the public joint table.

## Reduction from three-terminal cut

Use the unit-weight case of [Dahlhaus, Johnson, Papadimitriou, Seymour and Yannakakis, Theorem 3](https://doi.org/10.1137/S0097539792225297). Number the n vertices and m edges of the undirected input starting at 1. Prescribe different labels 1, 2 and 3 for its three terminals. The minimum cut cardinality equals the minimum number of differently labeled edges. Deleting those edges separates the terminals. Conversely, after a separating deletion, color each remaining component by its terminal or arbitrarily if it contains none.

Construct the following active classes. Each graph edge gives a column class adjacent to its two endpoint classes. Each vertex also gets a leaf column class adjacent only to its row class. Leaves are active, unlike the full padding classes used in the embedding.

| Active class | Size | Messages |
| --- | ---: | --- |
| Vertex i | uᵢ = 3pᵢ, with pᵢ = 2(m+i+1) | For nonterminals place pᵢ copies each of 1, 2, 3. For a terminal give every vertex its prescribed label. |
| Edge j, 1 ≤ j ≤ m | vⱼ = 2(j+1) | One copy of 2 and all remaining messages 1 |
| Leaf m+i | vₘ₊ᵢ = 8pᵢ | 4pᵢ copies each of 1 and 2 |

All sizes are even and at least four. Row sizes are distinct. Edge sizes increase strictly and are smaller than every leaf size. The leaf sizes increase strictly too. Use the embedding with

    T = m(m+1)/2,      D = 1 + T + Σᵢ uᵢ + Σⱼ vⱼ .

The second sum includes leaves. Edge endpoints are distinct. Parallel edges, if present, each receive their own column class. Charge each list its original degree, including its forced neighbors. Define the baseline B = Σ over nonterminals i of 2pᵢ dᵢ.

**Every labeling gives a purchase.** Leave exactly the chosen row color unread in each class. For each edge with unlike endpoints, buy its one minority column. Leave everything else unread. Every mixed column class sees at most one row color and no row class is mixed. The cost is

    B + Σ_{j with unlike endpoints} (D+j)  ≤  B + mD + T .

**Every optimum yields a labeling.** If row class i is mixed, its leaf must have at most one unread color. Then at least 4pᵢ of its lists are paid, costing at least 4pᵢ eₘ₊ᵢ. Buy every row in class i and release all lists in that leaf. This costs at most 3pᵢ dᵢ < 4pᵢ eₘ₊ᵢ in new purchases and remains valid. In fact the released lists can be reconstructed from those rows and the public full cells. This contradicts optimality.

Thus the row purchases alone cost at least B. If a row class is completely bought, they cost at least B + pᵢ dᵢ. This exceeds B + mD + T since pᵢ > m+1 and D > T. Each row class therefore has exactly one unread color, with terminals fixed. For each differently colored edge, its column class sees two different unread messages. It cannot be mixed, so costs at least eⱼ = D+j. This matches the construction for that labeling.

**Recovering the cut.** If OPT denotes minimum purchase cost, then

    floor((OPT − B)/D) = minimum three-terminal cut cardinality.

Equivalently a cut of size at most K exists exactly when a purchase of cost at most B + KD + T exists. The perturbation over any cut is at most T < D. The construction remains polynomial if all vertices and even a witness filling are expanded. With s = n+m, active sizes are O(s), D and padding sizes are O(s²), the total vertex count is O(s³), and the total edge count is O(s⁴). All numerical quantities are polynomially bounded.

For **unit list prices**, keep the identical degree realization. Replace every dᵢ and eⱼ in the cost proof by 1. The leaf exchange remains strictly improving, the extra cost of an empty row class exceeds m, and OPT equals the revised B plus the ordinary minimum cut size.

## Tiny checks

Run `python3.12 -IBS -Werror check.py` from this directory. It uses only synthetic examples and the standard library. It checks the switch criterion against direct enumeration of all fillings and purchase masks in small instances, including one with two active neighbors. It also verifies actual class degrees and padding arithmetic and compares the purchase optimum with a separate edge-deletion search on small terminal-cut instances, for both price models. The proof above supplies the general claim.

The direct enumeration reports 90 fillings of the 4 by 4 single-cell example and 166 valid masks out of 256. The three-cell example uses the same switch argument at the smaller 2 by 2 cell size, outside the stated minimum size for the hardness construction. Its active degrees are 2 and 1, already distinct on both sides. Its 16 fillings give 196 valid masks with variation on both sides and 220 in each of the two cases with only a cross-class conflict. All 64 simple graphs on four labeled vertices and three additional five-vertex cases match under both price models. These checks use no corpus or native executable. The terminal-cut source and its relation to this reduction are described in the [context](CONTEXT.md).
