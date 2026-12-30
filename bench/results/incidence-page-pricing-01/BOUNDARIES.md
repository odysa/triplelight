# Pages crossing pieces and frames

## Exact frontier algorithm

Use one global ordering of the independent variable pieces. For each physical page p let first(p) and last(p) be the first and last pieces with a relevant list requiring that page. Here a relevant list means one containing a variable part, even when most returned cells are forced. Costs of all such lists include their forced exterior. A page never needed by a relevant list need not be purchased at nonnegative prices. If a fixed header must always be loaded, charge it once in advance and zero its subsequent incremental price.

After piece t define

    F(t) = {p with first(p) ≤ t < last(p)}.
    w    = max over t of |F(t)|.

A page with a gap in its uses must stay in the frontier across that gap. The cost of the global optimum depends on these page identities.

For rank one, bounded centered rank, or any model with an explicit exhaustive menu of canonical probe sets, retain a minimum cost per subset B of F(t) already paid. Initially F(0) is empty. For any menu item in piece t+1 let C be the union of pages for its required lists. The transition is

    cost' = cost + price(C minus B)
    B'    = (B union C) intersect F(t+1).

Take minima for equal B'. A previously paid page used now necessarily belongs to F(t). A page dropped at t+1 will never be needed again. Hence every transition charges precisely the new pages. Conversely a global exact plan can be canonicalized one piece at a time by shrinking the required list sets, which never increases the union. This proves optimality by induction. The final frontier is empty. The space for two consecutive cost layers is $O(2^w)$, excluding the menus and reconstruction. The time is at most $2^w$ times the work to visit every menu item once. For small w a page can be shared across a very long sequence cheaply if few other pages remain live at the same time.

For the rank-one sweep a menu can be summarized by the cost of the pages internal to a piece and the mask of required incoming and outgoing frontier pages. The free-interval and class tests in [THEOREM.md](THEOREM.md) apply to each frontier page, so no explicit enumeration of dense posting sets is necessary. Transition work can be $O(w+1)$ per candidate and state after the local summaries.

### Arbitrary weights

For arbitrary W a bipartite local conflict graph can also be handled with bounded frontiers. Assign a purchased or forbidden status to each straddling page when it first appears, and charge any purchase then. Retain the status until last use. At a piece enumerate consistent incoming and outgoing assignments, respecting their intersection. This uses at most $4^w$ pairs. Remove fixed purchases from local costs. A forbidden page rules out any list requiring it. For a corner or complete orientation reject any plan requiring a forbidden page. For an additive pivot, remove covered edges, force neighbors of forbidden vertices and reject an edge with both endpoints forbidden. The remaining internal-page problem is the bipartite weighted cover from the theorem, provided no internal page serves both axes in this piece. An extra factor $2^h$ suffices with at most h mixed internal pages by branching on them.

Any preselected but unused page can be removed after reconstructing the winning plan. Conversely the assignments induced by the union of any optimal set of lists are enumerated, so the minimum is exact. This formulation also handles a straddling page used on opposite axes in different pieces. Once its status is fixed no local conflict can reprice it. With bounded w and h the arbitrary-score problem is polynomial for explicit page sets. Unbounded h within just one piece can already be hard.

### A sufficient physical ordering

Suppose there are two separate single-pass posting streams in disjoint page namespaces. Each contains the lists of each piece contiguously. Both streams follow the same piece order or its reversal. Assume page intervals partition each byte stream, and all dependencies of a list are included in its contiguous extent. At any piece boundary an earlier and a later relevant list can share only the page straddling that byte boundary in each stream. Thus w ≤ 2 and at most four frontier states suffice. A very long list can touch many pages while contributing at most one shared page at either boundary. A page crossing several pieces stays live, still costing just one bit of state. The same argument gives w ≤ b for b separate such streams.

Separate frame directories, sampled navigation tables and shared coded lanes can add more dependencies. If streams share a physical file, even a page crossing a frame or stream boundary must be assigned its actual common identity. A count of at most two pages per list, or of at most two lists per page, alone gives no width bound. The Max-Cut construction in [HARDNESS.md](HARDNESS.md) pairs the rows of graph neighbors even when their logical pieces are far apart.

## The aligned SEG experiment

The [page-source packet](../incidence-page-source-01/README.md) preserves a specific numeric SEG reader. Its query fixes one predicate and sums the product of original subject and object degrees over every central edge. The [list-score argument](../incidence-price-source-01/margin1261/PROOF.md) explains its three-edge bag semantics.

The [reader](../incidence-page-source-01/pageexec1281/src/seg/blocks.rs) charges distinct 4,096-byte file-aligned read windows for forward labels F and inverse slots V. It clips at file end. A fresh bank is opened for each predicate. For a nonempty interval of file bytes $[a,b)$, include pages $\lfloor a/4096\rfloor$ through $\lfloor (b-1)/4096\rfloor$. Use actual file offsets, including the frame offset. There is no alignment reset at a piece, axis, descriptor or frame boundary. A single F/V bank charges a page touched by both orientations once. A page straddling two predicate frames can be charged again by the next bank.

The [planner](../incidence-page-source-01/pageexec1281/src/schedule/physical.rs) includes the cost of reading F/V layout metadata. Preloaded windows cost zero incrementally. A packed axis may have descriptor words even when a zero-width run has no payload. An implicit inverse requires no V payload or directory. The worker checks its predicted window set against actual application reads. S/E margin reconstruction, headers, physical I/O and cross-predicate reuse are outside this byte objective.

An active piece has a positive logical list-entry price under its cheapest single orientation. With no active piece, the score needs no F/V probes. With one, the planner compares all degree-class omissions and admissible strict unit-drop corners. The page-union calculation is exact over these candidates at the observed addresses with the same mandatory planner reads. The theorem additionally gives one-piece optimality among fixed direct list plans **if** addresses and prices are fixed across every margin-consistent filling, no metadata or fragment discloses further incidences, and the required page sets fully describe all allowed probes. A physical compressor's widths and offsets can depend on its input. Charging the observed windows alone cannot establish that information restriction.

With several active pieces, the planner changes the one with the largest local logical entry cost, breaking ties toward the earliest. It fixes other pieces to their local choices and also compares the original uniform, local and mixed frame policies. That finite candidate family has an exact minimum. A global optimum may require several simultaneous changes. The frontier algorithm above is an alternative for bounded layouts. Neither it nor the general-score algorithms in [CERTIFICATES.md](CERTIFICATES.md) is implemented by the aligned reader.

## A gap even at frontier width one

Use three consecutive four-by-four pieces with local margins $(3,3,2,2)$ on both axes and the forced exterior from [HARDNESS.md](HARDNESS.md). In each piece reading a whole high or low class on either axis suffices. These four choices are exhaustive up to redundant probes. The only internal strict degree drop is at rank two, where the slack is two.

All pages cost one. Each bracket shows the two individual lists of a row class. Every column list has its own private page. Equal letters denote the same page.

| Piece | High rows | Low rows | Entry costs in order of high rows, low rows, high columns, low columns |
|---|---|---|---|
| 1 | X, X | a, b | 22, 20, 6, 4 |
| 2 | X, Y | W, W | 14, 12, 14, 12 |
| 3 | Y, Y | c, d | 6, 4, 22, 20 |

The entry prices include the full original degrees. Rows have exterior shifts 8, 4, 0 and columns 0, 4, 8. The local entry rule probes low columns in piece 1 and low rows in pieces 2 and 3, preferring rows at a tie. The uniform rule probes low rows. There is no cheaper logical corner. The most expensive local rule is in piece 2.

| Choices compared | Best unit page price |
|---|---:|
| Original logical rules plus any change confined to piece 2 | 5 |
| Any single change from the local entry choices | 4 |
| Choose each piece's cheapest pages independently | 3 |
| Joint optimum over all 64 combinations | 2 |

Changing only the estimated costliest piece cannot release either private pair paid by the other two pieces. Changing one of the end pieces can release its two pages at the price of one. The independent page choices buy X, W and Y. Reading high rows everywhere needs just X and Y. At least two pages are necessary because pieces 1 and 3 have no common page.

The contiguous row order below realizes frontier width one. Vertical bars show piece boundaries. Padding allows up to three records on a page.

    a b X X   |   X W W Y   |   Y Y c d

This is an abstract page assignment used to test the policy's search scope. It does not assert that these tiny lists occupy separate 4 KiB windows in SEG.

For an example that also preserves within-piece degree order, use two pieces. The last class of the first and first class of the second share page X costing three. The alternative row class in each piece has a separate page costing two. Each whole column class costs four. The independent choices cost four together. The joint minimum buys X once for three.

## Why fragments can change the answer

Use independent two-by-two and three-by-three permutation pieces. Put a one on the first diagonal cell of each local weight matrix and zeros elsewhere inside those pieces. This can be realized by row and column indicators and a known exterior contribution. Page P contains the entire smaller piece and the first membership bit of the larger one. Every complete list of the larger piece requires page Q. All pages have unit prices.

In the direct list model at least two pages are needed, and P,Q suffice. If the paid page exposes even the one extra bit, P alone answers both local scores. A zero membership bit leaves more than one possible larger row. This gap uses a fixed acquisition with no adaptive choice.

[examples.py](examples.py) checks the three-piece union, the two-piece weighted boundary and both levels of fragment visibility by direct enumeration.
