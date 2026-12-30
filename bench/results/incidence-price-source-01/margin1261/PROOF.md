# When should a count read rows and columns together?

## Problem and result

Let $A$ be the zero-one matrix of a fixed RDF predicate. A subject and an object have distinct roles even when the two terms agree. Feasible row and column sums $r_i,c_j$ are known. Empty axes give zero. So are integral messages $a_i,b_j$ at their endpoints. Count

$$F(A)=\sum_{i,j} a_i A_{ij} b_j.$$

For example, `?x p ?u . ?x p ?y . ?v p ?y` with distinct variable names and no filters has $a=r$, $b=c$. A solution may reuse the same triple. Fixing a middle edge leaves independently $r_x$ choices of $u$ and $c_y$ of $v$. Reversing either leaf changes its message. Other messages may come from different leaves. Shared leaves, cross-leaf filters, and ordering a page need additional information.

Pay a fixed, finite, additive nonnegative price to inspect each entire row or column. Decide which postings to inspect using only the margins, messages and prices. The answer has to be exact for **every** simple relation consistent with those margins. Prices may depend on length, orientation or encoding. This is a deterministic, nonadaptive model with a fixed set of full-list probes. It excludes early stops within a posting, conditional later probes, metadata that reveals additional incidences and joint discounts between probes. Prices describe list access after obtaining the margins. They exclude computing the plan and returning answers.

**Result.** A minimum-price plan can be computed after sorting the two margin vectors. Some optimum in each independent piece has one of four forms. Leave unread all rows with one common message and every column, or the converse. Alternatively, omit a rectangle on the high-degree or low-degree side of a cut with slack exactly one. These last two possibilities allow both unread sides to contain several message values. In a family with parameter $t\ge3$, this costs four adjacency entries versus $t+3$ for the best choice restricted to one direction. A query still pays for obtaining all the margins.

The terms “omit” and “unread” refer to **lists**. The unknown cells form the rectangle $U\times V$ on unread rows $U$ and columns $V$. These probes reveal every other cell, sometimes twice. An empty set on either side leaves nothing to determine.

## Decomposing the margins

Sort rows by nonincreasing degree, with positions numbered from one. For $0\le k\le m$, define
$$g(k)=\sum_j\min(k,c_j)-\sum_{i\le k}r_i.$$
Every feasible matrix has nonnegative slack. Equality forces every column to contribute exactly $\min(k,c_j)$ entries to the first $k$ rows. Thus between consecutive zeros $s,t$ only rows $s<i\le t$ and columns $s<c_j<t$ can vary. Columns with $c_j\ge t$ are full throughout these rows. Columns with $c_j\le s$ are absent there. Each such full rectangle contributes the product of its two message sums.

Subtract the full columns from row degrees and $s$ from the degrees of the varying columns. The resulting pieces have disjoint row and column sets. Any combination of fillings of the pieces is feasible with the fixed exterior, and a single list touches at most one piece. Within a nontrivial piece the slack at every internal cut is positive, since it equals the original slack at the translated cut. All columns have sums strictly between zero and the number of rows. The first and last internal inequalities exclude full and empty rows. A piece without varying cells can be skipped. The transpose also has strictly positive internal slack. Indeed, a tight top-$h$ column cut forces all rows of degree at least $h$ to meet those columns completely and all remaining rows to avoid the complementary columns. Both row classes are nonempty since there are no full or empty columns. Their boundary is a tight row cut.

## Which interchanges are possible?

Use local degrees and positions in one nontrivial piece. Fix two rows $T$ and two columns $J$. Ask whether some filling puts a two-by-two permutation matrix there. Swapping the two diagonals would leave every margin unchanged. Reserve one unit at each endpoint and forbid all four positions in the residual problem. Integral max flow gives the following necessary and sufficient cut condition for each row set $R$ of size $k$, with $z=|R\cap T|$.

$$\sum_{i\in R}r_i-z \ \le\
\sum_{j\notin J}\min(c_j,k) + \sum_{j\in J}\min(c_j-1,k-z).$$

Indeed, flow from the source into row nodes has residual row capacities, allowed cells have capacity one and columns drain to the sink with residual column capacities. With $R$ fixed on the source side, each column can choose the cheaper side independently. Equal residual totals and saturation give a filling. Integer capacities yield an integral solution. Either diagonal may then be installed.

Relative to the usual slack of $R$, for $z=1$ the required extra slack is one. For $z=0$ it is the number of selected columns with $c_j\le k$. For $z=2$ it is the number with $c_j\ge k$. The endpoint cuts always pass. Since every internal slack is at least one, a violation needs slack one and an extra requirement of two. Such an $R$ must be a maximum-sum set of $k$ rows. Ties permit more than one such set.

**Only strict drops matter.** Call a cut with $g(k)=1$ and $r_k>r_{k+1}$ a candidate. Suppose a slack-one set excluding both rows blocks the switch and $r_k=r_{k+1}$. Then
$$g(k-1)+g(k+1)=2-\#\{j:c_j=k\}.$$
At $k=1$, the upper neighbor is internal because at least two rows are excluded. At most one column can have degree one, so two low columns cannot block the switch. Otherwise both neighbors are internal, have unit slack, and no column has degree $k$. Remove a smallest row from this top set. The smaller cut still excludes the pair and still has both column sums below or at the cut. Repeat until a strict drop. For a blocking set containing both rows, move up by adding the largest remaining row instead. The tied terminal case $k=m-1$ would require two columns of degree $m-1$, again impossible.

Fix rows of ranks $i<i'$. Let $L$ be the largest candidate with $k<i$ or zero if absent. Let $H$ be the smallest with $k\ge i'$ or $m$ if absent. Each candidate has a unique top set. Columns $j,\ell$ admit an interchange on these rows exactly when
$$\max(c_j,c_\ell)>L\quad\text{and}\quad\min(c_j,c_\ell)<H.$$

Since $L<H$, on any subset of columns the graph of admissible pairs is edgeless or connected. If any edge exists, the two extremes in degree are adjacent and every remaining vertex joins at least one extreme. Transposing gives the analogous result for rows at a fixed column pair. With all columns available some edge always exists. Otherwise all columns have degree at most $L$, impossible since two excluded rows already contribute slack at least two, or all have degree at least $H$, impossible since two included nonfull rows already give deficit at least two.

## Optimal unread rectangles

A monochromatic side means its messages are constant. Then the unknown contribution follows immediately from the opposite residual degrees. With nonnegative prices, the largest saving of this kind comes from omitting an entire message class on one side and all lists on the other.

Now suppose both unread sides have at least two messages. If some interchange in $U\times V$ is feasible, hold its row pair fixed. By connectivity some admissible column pair in $V$ has unequal messages. Fix that pair and use connectivity in the other direction to choose unequal row messages in $U$. The two fillings differing only by that interchange are indistinguishable on the probes, yet the answers differ by $(a_i-a_{i'})(b_j-b_{j'})\ne0$. The fixed set of probes cannot be correct on both.

If both sides have at least two different messages, the preceding argument proves an interchange must be impossible on the whole unread rectangle. Existence of any interchange implies existence on the extreme-degree columns by the pair criterion. Now transpose and use the extreme-degree rows at those columns. Ties can be broken arbitrarily with distinct vertices chosen on each side. Conversely if the extreme pair in each direction is blocked, no interchange is possible. The criterion places the whole unread rectangle inside one of two corners at some candidate cut.

* Low leaves rows $i>k$ and columns $c_j\le k$ unread.
* High leaves rows $i\le k$ and columns $c_j\ge k$ unread.

**One exception suffices.** For the first $k$ rows $I$ and any subset of columns $J$, the classical structure entry
$T(I,J) = k |J| + r(I^c)-c(J)$
counts holes in $I\times J$ plus ones in $I^c\times J^c$ by cancellation, where $r(\cdot), c(\cdot)$ sum the indicated degrees. Minimizing over $J$ gives $g(k)$. Both $\{j:c_j>k\}$ and $\{j:c_j\ge k\}$ are minimizers. The first witnesses the low corner and the second witnesses the high corner. At a candidate cut both give one. Do not sum the two bounds, since the lower incidences and upper deficits coincide in number in a column with degree exactly $k$. Each corner has at most one exception. This proves that the entire containing corner can be left unread. Thus the complete candidate families are the two monochromatic choices and these two corners. Nonnegative prices allow expanding any valid unread rectangle to a canonical one without increasing cost. Finite lists and a minimum over pieces give an optimal plan.

For a low corner, compute the sum of row messages weighted by residual degrees and the analogous column sum. Their product is the remaining contribution, since at most one edge remains. For a high corner, do this with missing degrees instead and subtract the result from the product of the two message sums. For a monochromatic side simply multiply its constant by the opposite residual message mass. These reductions require only a fixed number of counters per piece. A probe may return fixed exterior edges or edges seen on the other side. Charge full price, include only cells inside the variable piece in the residual calculation and skip duplicate contributions. Add the fixed exterior once.

## Complexity

Sort both axes and form prefix sums of prices. For $B$ input bands a sweep needs only cumulative row boundaries and distinct column degrees. Slack is affine between consecutive events. Strict row drops occur at row boundaries. A zero plateau contains only forced rows. Other consecutive zero events delimit independent pieces. Grouping messages by sorting and pricing each cut by binary search gives $O(B\log(B+1))$ planning time and $O(B)$ space under unit-cost arithmetic. Each tied degree run intersects at most one variable piece, since a tight cut in its interior forces both neighboring cuts tight by concavity. No vertex expansion is necessary. The bound excludes list reads and forming residual sums.

## A separating family

Take $t+2$ rows and columns for $t\ge3$. Both margin vectors are $(t+1,t,\ldots,t,1,1)$ with $t-1$ copies of $t$. Use degrees as messages and prices. A full $t$ by $t$ core plus the edges $(1,t+1),(t+1,1),(t+2,t+2)$ has these margins. Every internal slack equals one. For example, for $k\le t$ the column capacity is $tk+2$ and the top rows have $tk+1$ ones. At $k=t+1$ only the last unit row remains. The core can lose one edge in a different realization. There are no invariant core edges.

Reading rows alone can omit one message class, since the unread columns span every degree. For any two rows an admissible column pair with unequal messages exists. To see this, the maximum column degree exceeds $L$, since otherwise slack one at $L$ could not pay for two excluded positive rows. Similarly the minimum degree is below $H$, since otherwise two nonfull rows included at $H$ give deficit at least two. The connectivity argument then applies. The largest omitted class has price $t(t-1)$, leaving $t+3$ entries to read. The same holds for columns.

The high corner at $k=t$ leaves the entire core unread. Only four singleton postings are read, counting a repeated edge twice in the displayed example. The only strict drops occur at $1,t$. The remaining possible corners leave at least one side with a constant message, so cannot beat the best unidirectional plan. The separation counts posting entries. The planner still needs the margins and its arithmetic can dominate.

## Relationship to earlier work

The degree product sum is a known graph statistic. For example, the
[bivariate moments of Lin and Wang, §1.2](https://arxiv.org/pdf/2510.04249)
contain this case with both parameters equal to two. It is useful here
because it captures the exact number of SPARQL solutions for a simple
alternating path. The [FAQ framework](https://arxiv.org/abs/1504.04044)
already expresses such sums of products. Counting a product without
enumerating its members is a standard database technique.

The mathematical setting builds on [Ryser's interchange theory](https://doi.org/10.4153/CJM-1957-044-3),
[Brualdi's survey of binary matrices with prescribed sums](https://www.sciencedirect.com/science/article/pii/0024379580901056),
the [component decomposition of Brualdi and Manber](https://doi.org/10.1016/0095-8956(83)90069-2)
and the [structure matrix as described by Kuba](https://cyber.bibl.u-szeged.hu/index.php/actcybern/article/download/3360/3345).
The one-incident or one-hole test follows from that classical structure
identity. Ordinary feasibility can be restricted to degree drops
([Miller, Theorem 3.4](https://arxiv.org/pdf/1205.2686)). The tie argument
above needs to preserve particular *unit* obstructions for named endpoints.

[Query-based data pricing](https://homes.cs.washington.edu/~magda/papers/koutris-jacm15.pdf)
already minimizes the price of determining views. A different question,
whether a linear statistic can be recovered from a given partially
disclosed table, also has a long history in
[statistical disclosure control](https://doi.org/10.1137/0406037).
Here a single choice of whole lists must suffice for every simple
relation with the given labeled margins. The result to evaluate is
the necessity of the four canonical forms for that optimization, plus
the associated algorithm and extraction of an answer from each form.
The comparison is a scoped positioning of the result, without a claim of priority.
