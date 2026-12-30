# Audit of the fixed full-list model

I found no mathematical counterexample under the stated information restriction. The formulation needs feasible simple binary margins, fixed finite nonnegative prices and fixed integral messages that are available independently of the unknown incidences. If a file's true compressed length discloses an incidence, pricing that length as available information changes the set of possible matrices. Reading a list in the model pays for its entire length, including its forced exterior and any repeated encounter. A planner may not silently delete such charges. Self-loops are allowed. In particular, equal RDF term IDs on opposite axes do not impose a forbidden diagonal.

The claim is existence of an optimal canonical plan. Many optima outside the candidate list are possible. Free redundant probes are one example. A zero-length axis, an all-zero graph, a forced matrix or globally constant messages on either axis admit zero probes. With negative prices even a forced list could be profitable to read.

## Checks on the argument

1. Consecutive zero cuts determine both constant exterior blocks and independent variable pieces. A variable column of degree c in the row stripe (s,t] has its first s entries filled and none below t. Subtract only these known entries. The remaining column sum is c−s. The row shift is the number of columns of degree at least t. Every combination of local fillings extends to a global filling. A nontrivial piece has at least two vertices on either axis. Its first and last internal slacks rule out full and empty rows. A tight proper transposed cut would divide the rows into two nonempty classes by whether they fill its selected columns. Their boundary is a tight row cut.
2. After reserving the four endpoints of a switch, all residual capacities are nonnegative. For a source-side row set of size k containing z of the two reserved rows, the extra demand on ordinary slack is the sum, over the two selected columns, of min(c,k) − min(c−1,k−z), less z. It equals the number of selected c≤k for z=0, one for z=1, and the number of selected c≥k for z=2. The two endpoint cuts cannot fail. The only failures therefore occur at maximum-sum row sets at unit slack. Integral flow and installation of either diagonal give sufficiency.
3. A switch on unequal-message pairs changes the answer by the product of two nonzero integers. Signs, repeated values and zero messages do not require genericity. The witness matrix is allowed to depend on the row and column pairs. It suffices that it and its switched partner agree on the fixed probes. One need not exhibit switches for all pairs in a single filling.
4. A nonempty induced graph of admissible pairs spans the entire selected vertex set. In the strict-threshold version below, when an edge exists, the minimum degree is below H and the maximum degree exceeds L. The extremes form an edge. A third vertex below H can reach the maximum, and every other vertex exceeds L and can reach the minimum. Tied extrema must use distinct vertices. Applying this once on each axis proves both the unequal-message witness and the unrestricted extreme pair witness.
5. Without any switch the rows of each unknown block are nested by inclusion. A descending residual column sort then places every row's ones first. Equal column sums imply identical columns within that block. For canonical rectangles the stronger one-exception property below suffices. For a one-direction plan, if all columns remain unread and have at least two messages, two distinct row messages cannot remain unread. Otherwise the largest column degree is above L because a low blocking cut would leave at least two positive rows outside. Likewise the smallest column degree is below H since an upper blocking cut would contain at least two nonfull rows. This gives the necessary switch.
6. Charge exterior cells once. Restrict probe arithmetic to the variable piece, visiting each observed variable incidence once even if two lists show it. For example, both margins (3,3,1,1) have a forced upper-left 2×2 and two independent off-diagonal permutation pieces. Summing all returned products and also adding the complete forced block would count some incidences twice.

## Reduction to strict degree drops

The original overlap argument checks out. It can be omitted entirely.

Suppose g(k)=1 at a tie r[k]=r[k+1], with ranks starting at one. The second difference g(k−1)+g(k+1)−2g(k) is minus the number of degree-k columns. When both adjacent cuts are internal, their slacks are at least one. Thus both slacks are one and no column has degree k.

For a lower blocker the chosen maximum-sum set excludes both reserved rows, so k≤m−2. At a tie with k≥2 remove a lowest-degree member from that set. The resulting maximum set still excludes both rows, has unit slack, and both selected column degrees are now at most k−1. A tied k=1 cannot block, since g(2)=2−#{c=1}≥1. For an upper blocker add a highest-degree unused row, increasing k by one. Both selected column degrees are then at least k+1. A tied k=m−1 cannot block because g(m−2)=2−#{c=m−1}≥1. The boundary arguments each require m≥3, guaranteed by the original blocker.

Iterating gives an equivalent blocker at a strict degree drop. Number the two selected rows i<h. A strict drop has a unique maximum row set. The largest low blocking cut L is at most i−1, and the smallest high cut H is at least h. Missing thresholds have defaults 0 and m respectively. Thus L<i<h≤H, even when the two selected rows tie. For any degree-compressed implementation it suffices to test unit candidates at strict row drops and to detect zero cuts at the prefix-sum breakpoints.

## One exceptional cell

At a strict unit drop k let P be the top k rows. Split columns into D and its complement, assigning the degree-k ties either way, with all degrees above k in D and all below k outside D. In any realization,

    g(k) = number of zeros on P × D
         + number of ones on (rows outside P) × (columns outside D).

Both summands are nonnegative integers. For a high rectangle take D to include degree-k ties. For a low rectangle put these ties outside D. The former misses at most one cell and the latter contains at most one cell. This also proves sufficiency of each such probe plan directly.

If h,w are unread sizes, u,v the sums of unread row and column messages, and a,b the corresponding residual degree-weighted sums, the low contribution is ab. The high contribution is uv−(wu−a)(hv−b). Either identity also covers zero defects. These products require exact arithmetic.

## Prices and separating examples

In the original high-corner construction a full t×t core is possible. To remove any particular core cell (i,j), exchange it with the singleton (t+2,t+2). Both cross cells are absent before this switch. In the strict-drop formulation only cuts 1 and t need examination. The high corner at t costs four. The best single orientation costs t+3 for t≥3. At t=2 the larger color class by price is the singleton hub class, and the best one-sided and mixed plans tie at four.

A low rectangle hides at most one incidence of the variable piece. With per-entry pricing it therefore costs at least E−1 where E is the local edge count. An orientation with no positive fixed exterior always costs at most E−1 by omitting some positive-degree class. A strict improvement by a low corner under this tariff requires fixed exterior load on both axes.

### A low winner using the degrees as both messages and prices

For t≥3 use 6t vertices per axis. The first 2t vertices on each side are universal. The remaining 4t vertices have these local margins on both sides.

| Count | Local degree | Original degree |
|---:|---:|---:|
| 2 | 3t | 5t |
| 2t−1 | 2 | 2t+2 |
| 2t−1 | 1 | 2t+1 |

Make the 2×2 hub block full. Each degree-two vertex meets both opposite hubs. Match one singleton pair, then distribute the other 2t−2 singleton leaves evenly over the hubs on the opposite side. Each hub has local degree 2+(2t−1)+(t−1)=3t.

Local g(1)=t. From k=2 through 2t+1 the slack is one. It then increases with slope one up to k=3t and decreases with slope minus one to zero at k=4t. The only strict drops are k=2 and k=2t+1.

* Low at 2 reads the four original hub lists at total cost 20t.
* Either high candidate costs (2t−1)(6t+4).
* Low at 2t+1 leaves a monochromatic row side.
* One direction has total eligible list cost 8t²+12t−3. The best omitted message class has price (2t−1)(2t+2), leaving 4t²+10t−1. This exceeds 20t at every t≥3.

There are 20t²+12t−3 total edges, of which 12t−3 lie in the variable piece. Even charging a linear margin scan and a comparison sort, the mixed algorithm costs O(t log t) under unit-cost arithmetic. A one-direction fixed plan pays Ω(t²) in posting entries. This separation specifically uses full original lists. A format that skips preidentified forced subranges for free changes the model.

For a smaller distinct-message example take three universal vertices per axis around local margins (4,1,1,1,1). All four degree-one leaves have different messages. The two hubs cost 14 together. A single direction costs 16. Direct projection over 17 possible fillings and 1,024 local probe masks checks these numbers.

## Algorithmic details

A run-compressed sweep checks the sorted distinct breakpoints from the row prefix boundaries and column degree values. Between neighboring breakpoints the slack is affine. Nonnegative endpoints ensure feasibility there. An interior zero requires both endpoint values to be zero, so the whole omitted interval is forced. Strict row drops are breakpoints already. Per-message price aggregation by sorting yields the comparison-model bound including arbitrary integer messages. Python hash grouping of arbitrary integers, as in the historical implementation, does not imply a deterministic worst-case sorting bound.
