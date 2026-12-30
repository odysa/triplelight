# Where page sharing introduces hard choices

The following reductions apply to the [fixed full-list model](THEOREM.md). In all examples the prices are one per page, the required sets are public, and the whole graph is a single predicate. All instances use binary matrices and polynomial-size descriptions. The source problems are unweighted Vertex Cover and Max-Cut on simple undirected graphs. The constructions below do not assume a particular physical RDF encoding.

## One free piece, arbitrary score, pages shared between axes

For a graph on N vertices make N rows and N columns with all degrees one. Use W equal to the graph's zero-diagonal adjacency matrix. A single page pᵥ holds row v and column v. All feasible matrices are permutations. For 0 < k < N, slack is N−k > 0.

If adjacent vertices u,v both lack their pages, the identity permutation and the permutation swapping u and v agree on every paid list. Their scores differ by two. Thus the paid vertices cover the graph. Conversely pay for a vertex cover and probe both lists on every purchased page. The remaining submatrix of W is zero, which determines the score. The optimum is the minimum vertex-cover size.

This proof uses neither an expensive pivot nor distinguished dummy pages. Every page holds exactly two lists, each list requires one page, and the two lists on a page are on opposite axes. The lists could be represented by the forward and inverse images of one permutation position. If diagonal matrix positions are forbidden, the identity witness is no longer valid. RDF does not impose such a restriction on numeric endpoint lists.

## One predicate with multiple independent pieces

Place square blocks along a diagonal in a fixed order. Fill every off-diagonal block above the diagonal with ones and every block below it with zeros. Only the diagonal squares are variable. In each construction the external shifts add an equal constant to all row degrees of a piece and another equal constant to all its column degrees. Row groups have strictly decreasing degrees across boundaries. At the end of each complete row group every column has contributed its maximum possible prefix mass. Thus these boundaries are zero-slack cuts, the exterior is forced by the global margins, and any combination of the local fillings is feasible. No granted exterior information supplies an interior bit.

The page layout can be independent of this degree order. In the constructions below multiple subject lists can share a page. No column page is shared with a row, and each list belongs to exactly one page.

### Minimal chain with fixed external messages

For each edge uv of a Vertex Cover instance make a two-by-two piece with local row and column degrees (1,1). Use messages (1,2) on each axis of every piece. The two permutations score 5 and 4 locally. Each piece therefore requires probing at least one of its four lists, and any one list suffices.

Put the first row on the page for u and the second on the page for v. Give each column a private unit page. Any solution paying a column page for this edge can replace that page by one endpoint page without higher cost. Consequently the optimum is the minimum vertex-cover size. These messages must be independently supplied because both rows in this piece have equal degree, as do both columns.

### Four-by-four construction using degrees themselves

A four-by-four replacement suffices for the same reduction when Wᵢⱼ is the product of the two **global** degrees. Give the first two high vertices local degree 3 and the last two low vertices degree 2 on both axes. In one feasible filling both mixed quadrants are full, the low-by-low quadrant is empty, and the high-by-high quadrant is a perfect matching.

For any selected high row and high column choose the matching to avoid their intersection. Those vertices together with any low row and low column then show the anti-diagonal of a switch. Exchanging diagonals changes the self-degree score by exactly one because the global degree shifts cancel in the two differences. If the unread rows and columns both retain mixed classes, an indistinguishable pair always exists. Reading either whole row class or either whole column class suffices by additivity. The local internal slacks are 1,2,2. There is no additional tight cut.

Put both high rows of edge uv on u's page and both low rows on v's page. Column lists have private pages. Paying for a whole column class costs at least as much as paying for an endpoint page, and no other piece needs those private pages. So the optimum is again the vertex-cover size. Vertex pages here may hold many lists. The next construction needs room for only two.

## Degree-only hardness with at most two lists per page

Take a Max-Cut instance with no isolated vertices. For each vertex v of degree dᵥ set Dᵥ = max(2,dᵥ). Make a square of side 2Dᵥ, with Dᵥ high vertices of local degree Dᵥ+1 and Dᵥ low vertices of degree Dᵥ on each axis. Combine the pieces using the same forced exterior. The target is the exact self-degree score

    Σᵢⱼ rᵢ Aᵢⱼ cⱼ.

Thus this construction applies to the bag count of the three-edge pattern with a central edge and independent private leaves at its endpoints, all three predicates equal. It uses no arbitrary query weight matrix.

Write D for a local Dᵥ. The local slack is (D−1)k for 1 ≤ k ≤ D and D(2D−k) for D+1 ≤ k ≤ 2D−1. Every piece is free. The same matching construction works at every D ≥ 2. For any high-low row pair and high-low column pair there is a switch changing the score by one. Hence every sufficient plan reads one complete degree class of rows or one complete degree class of columns. Either suffices.

For every incidence of an edge at v allocate one low and one high row in v's piece. Label the classes 0 and 1. The two pages for edge uv have these contents, using the rows allocated to that incidence only.

| Page | First list | Second list |
|---|---|---|
| A | row u, class 0 | row v, class 1 |
| B | row u, class 1 | row v, class 0 |

Give every remaining row and every column its own private page. No page contains more than two lists. Each full column class costs D private pages, so one can replace it by either full row class at cost at most D, without affecting any other piece. Redundant row probes can then be discarded. There is an optimum choosing one full row class per piece.

Let xᵥ denote the omitted class. If xᵤ and xᵥ differ, exactly one of the two edge pages is free. If they agree, neither is free. Each piece also costs Dᵥ−dᵥ private padding pages. Thus

    price(x) = 2|E| − cut(x) + Σᵥ (Dᵥ−dᵥ)
             = Σᵥ Dᵥ − cut(x).

The optimal price equals Σᵥ Dᵥ minus the maximum cut. This proves hardness with unit prices, separate axes, one page per list, at most two lists per page and the graph's own degrees as messages. For a triangle Dᵥ = 2 throughout and the optimum is 6−2 = 4 pages. For a four-cycle it is 8−4 = 4 pages.

## Physical scope of the reductions

The page incidence patterns can be realized by ordinary, padded, fixed-width list records stored together by page. For example encode the global axis as a bitmap per list with a page large enough for two records, and use one unused padded slot on a private page. The address order need not be degree order. The pages then contain exactly the requested whole lists, so accidental exposure of a partial third record is unnecessary. The page byte size in this construction scales with N. The first chain construction with unbounded occupancy also needs a page large enough to pack all incident rows. These are complexity reductions in the abstract page model. They do not establish hardness for a fixed 4 KiB format, a fixed frame-size regime, subject identifiers mandated in degree order or a specific compression layout.

The Max-Cut layout can interleave rows from distant pieces in physical order. Restricting every page to two lists does not bound how many pages cross a cut between successive pieces. For physically piece-ordered, noninterleaved postings the frontier can be tiny. The [boundary algorithm](BOUNDARIES.md) explains when the exponential choice disappears.

### A fixed-payload variant with implicit forced regions

There is also a bounded-capacity version of the four-by-four construction if the storage model allows the forced exterior to be implicit in public margins. It is useful to distinguish this hypothesis from full explicit bitmap records.

First reduce Vertex Cover to maximum degree three. Remove isolated vertices. Replace each vertex of degree d by the alternating path

    p₁ — q₁ — p₂ — q₂ — … — q_(d−1) — p_d.

Attach each original incident edge to its own p vertex. The path has an internal cover of size d−1 consisting of all q vertices. This is the unique cover of that size because the only independent subset of d vertices of a path on 2d−1 vertices uses every odd position. Any internal cover containing a p costs at least d. Replace it by all d p vertices, preserving all external edges it covered. A minimum cover therefore costs Σᵥ(dᵥ−1) plus the original minimum. The new maximum degree is three, including the attached edges.

Apply the four-by-four reduction to this graph. At most three incident edges put two rows each on any vertex page. Store the four local incidence bits of every such row in its assigned slot. Even the largest page needs only 24 variable payload bits. Column slots are likewise complete locally. The global list is recovered exactly by adjoining its known exterior from the public margins. The physical assignment of list to page and slot, the axis identities and the public margins must be available independently. Their space is real, and their access has to be prepaid or separately charged under the model. No omitted forced byte of a pre-existing explicit layout has been declared free.

This realizes hardness at bounded variable payload per page for a hypothetical layout organized around the mathematical decomposition. Its assumptions would have to be established separately for an existing compressed file format.
