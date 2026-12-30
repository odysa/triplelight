# What does an exact degree-pair index let a join skip?

The [guide](README.md) maps the proofs to the finite checks. The
[extensions](EXTENSIONS.md) strengthen the witness bound and extend
separation. [Hardness](HARDNESS.md) concerns the choice of the purchase.

## A decision theorem for a fixed set of probes

A predicate gives a simple bipartite graph. Each RDF term has distinct
left and right roles. A loop between the two roles is legal. Let $A$
be its binary incidence matrix. Keep each named vertex's degree and the
exact table $H_{gh}$ of edges with left degree $g$ and right degree $h$.
Let $R_g,C_h$ be the classes, of sizes $n_g,m_h$ respectively. Then

$$
0\leq H_{gh}\leq n_g m_h,\qquad
\sum_h H_{gh}=g n_g,\qquad \sum_g H_{gh}=h m_h.
$$

The sets are finite. The degrees and counts are nonnegative integers,
and classes in the table are nonempty. The only constraints are the
named degrees, the class memberships, the joint totals and binary
entries. In particular no extra pairs are forbidden. A class with
degree zero is harmless. We call a class pair a block or cell, and an
individual matrix coordinate a position.

Fix these data before any access. We can buy an entire row or column.
A **fixed** purchase must recover

$$F(A)=\sum_{i,j} W_{ij} A_{ij}$$

for **every** graph with these statistics, using only the purchased lists
and these statistics. We allow weights in any additive abelian group.
A vector of integer weights, for example, gives several counts in one
pass. In a bag join, fixing one central edge can leave independent choices
on either side, with multiplicities $a_i,b_j$. The weight is then
$a_i b_j$. The messages must remain fixed over the family of possible
central relations. Counts from other predicates satisfy this assumption
when we hold those predicates fixed. For the motivating bag count, the
leaf variables are private, the central triple is present at most once,
and multiple witnesses contribute with multiplicity. Additional variable
equalities, DISTINCT or path deduplication require a fresh derivation of
the weights.

Test the purchase using the **original** classes and table. Remove all
purchased vertices and discard classes with no remaining vertex. Connect
two remaining classes exactly when $0<H_{gh}<n_g m_h$. The slack of such
an edge of this class graph is

$$s_{gh}=\min(H_{gh},n_g m_h-H_{gh}).$$

In the following test ignore any edge with slack one whose two endpoints
both have exactly one neighbor. Such an edge is an isolated component.
All vertices still mentioned in the test are unpurchased.

**Theorem.** A fixed purchase suffices if and only if both tests pass.

1. In each left class $g$, for every pair $i,i'$ in that class, the
   difference $W_{ij}-W_{i'j}$ is independent of the choice of $j$ in
   the union of the neighboring right classes.
2. The transposed condition holds at every right class.

A test on an empty set or a singleton passes. The neighboring classes
in a test contribute only their unread vertices. Replacing a class size
by its unread size in the slack formula would change the problem.
No assumption is needed on connectivity of the space of graphs after observing particular lists.

For scalar products over the integers the rule simplifies. If the unread
messages in one class take at least two different values, then all unread
vertices in all its neighboring classes must have the **same** opposite
message. Different constants in two neighboring classes would fail this
test. For rings with zero divisors use the original difference test.

## Realizing a local trade before seeing the lists

Fix two distinct rows in one class $g$ and two columns incident with this
class in the class graph. We can build a realization putting a two by two
permutation at these four positions in each of the following cases.

* The columns have distinct degrees.
* Their degrees agree and the cell has slack at least two.

First work separately in each right class $h$. Arrange its $m_h$ columns
on a circle. For successive left classes $t$, distribute $H_{th}$ units
consecutively around that circle, continuing where the previous class
left off. Each column gets exactly $h$ units overall. Its allotment from
class $t$ is the floor or ceiling of $H_{th}/m_h$, never more than $n_t$.

In a partial cell of class $g$, with $n_g\geq2$, at least one column
receives between one and $n_g-1$ units from this class. Call such columns
mixed. When two columns are requested in that cell, $m_h\geq2$ and slack
at least two ensures at least two mixed columns. Indeed when the average
lies below one, exactly $H_{gh}$ columns receive one. Above $n_g-1$ use
the same argument for holes. Between the bounds every column is mixed.
Permute columns of each right class to give the requested columns mixed
allotments.

Now distribute each left class's allotments among its rows. Go round a
circle of $n_t$ rows, giving each column its allotted number of
consecutive rows. A column never repeats a row. Every row has exactly
$t$ edges. In class $g$ visit the two specified columns first. Their
runs of lengths $u,v$ lie strictly between zero and $n_g$. Consecutive
cyclic runs intersect in $\max(0,u+v-n_g)$ rows, strictly fewer than
either length. Each has an exclusive row. Permute rows within $g$ so the
two named rows are exclusive to different columns.

With no specified positions this argument constructs a realization from
the initial conditions alone. Here it also produces an exchange. Switching
the two present edges to the other diagonal preserves all vertex degrees
and the table, since the rows have the same degree. It changes no
purchased list. Transpose for the analogous column statement.

This also characterizes all possible two-by-two trades. A checkerboard
with rows in distinct classes and columns in distinct classes would
change four block totals. Touching two blocks requires an edge and a
hole in each. Touching a single block requires two of each. The
construction and its transpose realize every permitted case.

A different pair of graphs may be used for each trade. The two graphs
in that pair have identical purchased lists, but their common answers
need not be those of a previously observed transcript. The
[fixed-transcript example](CONTEXT.md#what-fixed-answers-can-break)
shows why this distinction matters.

## Necessity

Consider the left test for two rows of class $g$. A trade forces their
difference to agree on the two chosen columns. If $g$ has at least two
neighbors, each column can be compared to every column of a different
neighbor. In particular two columns of the same degree can be compared
through a third one of different degree. For a single neighbor with slack
at least two the second trade construction compares them directly.

There is one remaining case. Suppose $g$ has one neighbor $h$ and their
cell has slack one. A nonexceptional edge means that $h$ has another
neighbor. Use the **transposed** trade construction with any two columns
of $h$. The difference between these columns must agree on both specified
rows of $g$, by comparison to an unread row of that other neighbor. This
is exactly the required equality. Transpose the entire argument for the
right test. Every comparison uses the existence of its own pair of
witnesses. No single filling has to admit all the trades.

## Computing the answer

Account once for all edges seen on purchased lists. Also account for the
unread parts of all originally empty and full cells. Deduct these
contributions to the vertex and class counts. For an exceptional edge the
remaining cell has at most one edge or at most one hole, according to its
original majority. It is the only unknown cell of each of its endpoint
classes. The remaining row and column sums therefore locate the edge or
hole exactly if it still exists. This explains why no test is needed on
the exceptional components.

Let $\rho_i,\kappa_j$ be the remaining individual margins and $K_{gh}$
the remaining cell totals. Choose an unread representative $i_g,j_h$
per incident class. For each remaining partial cell define
$z_{gh}=W_{i_g j_h}$. Set $x_i=W_{ij}-W_{i_g j}$ using any remaining
neighboring column, and $y_j=W_{ij}-W_{i j_h}$ using any remaining
neighboring row. The tests make both choices immaterial. Hence

$$W_{ij}=x_i+y_j+z_{gh}.$$

The outstanding score is just

$$\sum_i x_i \rho_i+\sum_j y_j \kappa_j+
  \sum_{g,h} z_{gh} K_{gh}.$$

Vertices without remaining neighbors need no corrections. This proves
sufficiency and gives a direct algorithm. Values on a known complete
cell can still take time to sum. For product scores use the product of
the two sums of messages.

## An integral form of the criterion

This section gives the first construction, checked by
[verify.py](verify.py). The [cycle construction](EXTENSIONS.md)
improves its length bound.

Form $D=A-B$ for two feasible graphs agreeing on the purchased lists.
Then $D$ is an **integer sum** of trades on unread positions, each
admitted in some member of the original family. This statement concerns
the difference lattice. It does not assert that every intermediate
matrix in the sum remains a graph agreeing with the observed lists.

Take the free abelian group on the matrix positions modulo the subgroup
generated by admitted trades on unread positions. Use the image of each
position's generator as its weight. Every available trade has zero score,
so the comparisons in the necessity proof give both tests. Sufficiency
now says the graphs have equal scores. Their difference therefore lies
in the subgroup.

There is an explicit short expression. Restrict the unread vertices to
the endpoints in the support of $D$. Write $E_{ij}$ for the unit at
position $(i,j)$. Take a representative row $u_g$ and incident column
$p_g$ per left class, and a representative column $v_h$ and incident row
$q_h$ per right class. Use both rectangles below with coefficient $D_{ij}$
for every nonzero position.

$$ E_{ij}-E_{u_g j}-E_{i p_g}+E_{u_g p_g} $$

$$ E_{u_g j}-E_{u_g v_h}-E_{q_h j}+E_{q_h v_h} $$

The last two terms of the first line cancel by zero row totals, the last
three terms of the second by zero class and column totals. The sum
recovers $D$. Ignore zero rectangles. Each remaining rectangle is a
trade or a sum of two using a third row or column as in the necessity
proof. Exceptional components cannot occur on this support because their
remaining entries agree. This gives at most four trades per changed
position. The union of vertices used by the expression equals the
endpoints of changed positions. This inclusion in one direction holds
by construction. The other direction follows because the sum must
change those positions. The expression therefore avoids every list
on which the two graphs agree.

## From determination to a small optimization problem

For integer product weights define a conflict to be a set of two rows
and two columns admitting the trade above (or its transpose), with
different row messages and different column messages. In particular the
two cells may be the same only if they have slack at least two. A fixed
purchase works **exactly when it hits all conflicts**. The proofs above
give both directions, including the case where comparison through a third
vertex is needed. A trade that cannot be carried out on the observed data
may still be a conflict. We require the purchase to work on all fillings.

More generally a conflict for group-valued weights is an admissible
trade whose alternating four-term sum is nonzero. The same hitting
condition follows immediately from the integral form. The next
collapse uses the scalar product assumption.

With nonnegative additive prices collapse vertices within the same degree
class having the same message. A probe variable for such a group buys all
its lists for their summed prices. This reduction is exact for product
scores. If some member of a group remains unread, unbuying all members
preserves the sets of available messages and the class graph. No
conflict can use two members of the same group. The collapse also
preserves the fractional covering optimum. Each grouped conflict
expands to all choices of one member per group. Taking the minimum
fraction per group therefore preserves feasibility and cannot raise
the cost. Copying the grouped value to each member gives the converse.

For example, suppose **every** class pair forms a partial cell with
slack at least two. The optimum is the minimum of three simple prices.

* Buy all rows except for one common message of maximum saved cost.
* Do the same on the columns.
* On **each** class of each axis independently retain one message of
  maximum saved cost, buying the exceptions.

The first two methods allow any set on the opposite side. If neither
side is globally constant on the unread vertices, completeness forces the
last form. Sparse tables can yield more plans and a harder optimization.

## A linear-size separation procedure for products

Relax the group purchase variables to fractions between zero and one,
with fractional cost minimized subject to total mass at least one in
every conflict. There is no need to store a rectangle list. For each row
class, first find its two cheapest fractions belonging to different
messages. Opposite them we need a minimum-cost pair of column groups

1. incident to this row class through partial cells,
2. of different messages, and
3. from distinct column classes unless their common cell has slack at least two.

Keep only the two cheapest distinct messages in each column class. If a
pair from different classes uses a more expensive group, one of the two
cheapest can replace it since the other group forbids just one message.
For the same class the two cheapest already give the best pair. Visit
each neighbor once. Compare its two candidates to the two cheapest
distinct messages over the previous neighbors, and try the within-class
pair if allowed. Update the two minima. The sum of the best two pair
prices is the cheapest conflict of this orientation at the row class.
Repeat on the opposite side. The time per separation pass is linear in
the number of groups plus partial cells. Skipping a class without a pair
does not lose a conflict. The same procedure with zero for unread and
one for purchased gives a verifier and an explicit four-vertex witness.
The running time describes one separation call. Solving an entire
linear program requires additional work. This counts unit-cost arithmetic and comparisons
with adjacency lists available. The Python reference uses dictionaries
with expected constant-time operations. Exact rational numerators and
denominators have additional bit cost.

## Approximation and its limitation

Each conflict has two groups on each side. This is the classical
$(2,2)$ case of the [split hypergraph cover bound of Aharoni, Holzman
and Krivelevich](https://cris.technion.ac.il/en/publications/on-a-theorem-of-lov%C3%A1sz-on-covers-in-r-partite-hypergraphs-2/).
The same conflict size holds for arbitrary additive-group weights before
any collapsing. Here is the rounding argument for nonnegative prices. Given feasible
fractions, choose $t$ uniformly in $(0,1)$. Buy a left group for fraction
at least $t/2$ and a right group for fraction at least $(1-t)/2$.
A missed conflict would have mass strictly below one. Each group is
bought with probability at most twice its fraction. Trying one point in
each interval between threshold changes gives a deterministic purchase of
price at most twice the fractional price. A factor two relative to the
**optimum** requires an optimum fractional solution or an adequate dual
certificate. A greedy packing is only a lower bound.

This relaxation still has gap approaching two **on realizable tables**.
Take $n$ even, $n\geq2$, on each side with one degree class of degree
$n/2$. Give every vertex a different message on its own side and unit
price. Any pair of rows with any pair of columns forms a conflict.
The cheapest purchase costs $n-1$. Fraction one quarter on every vertex
costs $n/2$ and is optimal by averaging all conflict constraints. The
ratio tends to two even though the complete case has an exact direct
algorithm. The gap is a limitation of the relaxation.

## What can the classes describe?

The proof only needs the degrees **inside** each class to agree.
One may refine degree classes using the other role's degree, a fixed
attribute or membership in another predicate. In that version $g,h$
are class names. Their vertex degrees replace $g,h$ in the two margin
equations. “Different degrees” in the trade proof then means different
classes. Trades must preserve the refined table. Refinement can change
the cheapest sufficient purchase only downward, since the old table is
recoverable by summing cells. Storage and acquisition costs can increase. Public labels must be fixed
throughout the family and impose no extra constraints on the hidden
matrix. To see the issue, in a two-by-two degree-one matching give
every vertex the common color equal to the hidden bit at position
(1,1). Revealing that color identifies the matching, although class
sizes and numerical totals are unchanged. Treating this color as an
independent label could demand an unnecessary probe.

Consider an edge $(i,j)$ of predicate $p$. Write $r,c$ for its two degree
arrays, extending missing roles by zeros. Directed walks of length three
contribute $c_i r_j$ per middle edge. Allowing either orientation at each
leaf with bag union contributes $(r_i+c_i)(c_j+r_j)$. The table on
$r_i,c_j$ need not determine either total. Refining by $c_i,r_j$ makes
both scores constant per cell. For example, take the three directed
edges 0 → 2, 1 → 3 and 2 → 0. Switching the first two to 0 → 3 and
1 → 2 preserves all named degrees and the three edges in block (1,1).
The directed score drops from 2 to 1 and the bag-union score from 9
to 8. The criterion prices the intermediate case with only the coarser
table available. Smaller purchases can be slower, especially with many
short postings.

## Scope and precedents

Bipartite degree-class tables and their realization conditions are
established [Azizi et al., Theorem 2.1](https://doi.org/10.1093/comnet/cnx014).
[Restricted swaps](https://arxiv.org/abs/1302.3548) already play a central
role in joint degree realizations. Sums of arbitrary functions of a pair
of endpoint degrees are also known, for example in
[Cruz et al., Definition 2](https://doi.org/10.3390/math12132043).
The question here is which **additional, named lists** an exact
aggregate needs when messages can differ within a class. Like
[query-based pricing](https://homes.cs.washington.edu/~magda/papers/koutris-jacm15.pdf)
this optimizes a sufficient set of views. The quantifier here ranges
over every completion with the prescribed summary. Adaptive policies,
time, bytes in shared blocks and the cost of acquiring the summary are
different objectives. Nothing here establishes optimality for them.
See [context and limitations](CONTEXT.md) for multigraph moves,
support pricing, prior covering bounds and the distinction between
static and conditional witnesses.
