# Buying adjacency once for several aggregates

A predicate is a simple bipartite relation. The database knows each
labeled degree and may ask for entire adjacency lists at fixed,
nonnegative, additive prices. One set of lists must work for every
possible filling of the degree margins. Only the answers, never an
intermediate bag of bindings, need to be returned.

[The single-aggregate argument](../margin1261/PROOF.md) establishes two
facts about a free piece between consecutive tight row cuts.

1. Fix two rows. On any subset of the columns, join two columns when
   the four positions admit a binary interchange in **some** filling
   of the original margins. This graph is edgeless or connected.
   The same statement holds after transposing.
2. If a rectangle with at least two rows and two columns contains no
   such interchange, it lies entirely in a high or low corner of a
   unit-slack cut, with at most one hole or at most one edge.

The fillings in point 1 may be different on every edge of the graph.
This distinction explains why a fixed plan has a simple characterization.
It need not hold after conditioning on some particular replies.

## Arbitrary linear scores

Replace the scalar product attached to cell $(i,j)$ by a given element
$w_{ij}$ of an abelian group. Return the sum of the occupied cells.
Examples include a vector of COUNTs, each gated by its own filter,
or a sum of products with a filter coupling the two endpoints. Scores
must be fixed before reading this relation. A label computed from the
unknown incidences themselves is outside the model unless it is supplied
as additional input independent of which filling is realized.

**Theorem.** In each free piece a minimum-price plan can leave one of
the following unread rectangles.

* A rectangle $U\times V$ on which $w_{ij}=x_i+y_j$ for some row and
  column potentials. This includes an empty rectangle.
* A canonical high or low corner at a unit-slack cut.

Only the first case changes the optimization algorithm. The corners and
the decomposition by tight cuts are identical to the scalar case.

**Proof.** Fix an adequate set of probes and consider the unread
rectangle. If there is no possible interchange, apply point 2 or use
additivity on a singleton axis. Otherwise pick a row pair that supports
some interchange. By point 1 its column graph on $V$ is connected.
Take any edge $j,\ell$ of this graph. For these columns the transposed
graph on $U$ has an edge and hence is connected too. Along one of its
edges $i,i'$, flipping the four entries changes no read list. The scores
therefore satisfy

$$w_{ij}-w_{i\ell}=w_{i'j}-w_{i'\ell}.$$

This difference is constant over $U$ for the selected pair of columns.
Sum differences along any path in the connected column graph. The same
conclusion follows for every column pair in $V$, including pairs that
may never permit an interchange. For any pivot $a\in U,b\in V$,

$$w_{ij}=w_{ib}+w_{aj}-w_{ab}.$$

Conversely let $d_i,e_j$ denote the residual degrees in the unread
rectangle and $N=\sum_i d_i=\sum_j e_j$. Its contribution in the
additive case is

$$\sum_i d_i w_{ib}+\sum_j e_j w_{aj}-Nw_{ab}.$$

In the low corner either no edge remains or the two positive residual
degrees identify its endpoints. In the high corner subtract its possible
single hole from the full score sum. Each rule determines the result.
The whole containing corner may be chosen in place of any smaller
unread rectangle inside it at no additional price. This proves the claim.

**Optimization.** Consider each nonempty pivot $(a,b)$ in turn.
Put an edge between row $i$ and column $j$ exactly when
$w_{ij}+w_{ab}\ne w_{ib}+w_{aj}$. An additive rectangle through the
pivot is an independent set of this bipartite graph containing the two
pivot endpoints. Both are isolated and may always be added. The complement of a maximum-weight independent set is a minimum-weight
vertex cover. Compute it by the standard minimum cut construction, with source-to-row and column-to-sink arcs priced by
their lists and every conflict arc priced above the sum of list prices.
Also test buying one entire axis, and both kinds of corners. With $m$
rows and $n$ columns this uses at most $mn$ flow instances, each with at
most $mn+m+n$ arcs. This is a polynomial reference algorithm. A dense
score matrix may itself exceed the size of the graph.

## A batch of rank-one counts

Suppose there are $d$ integer answers. The score at $(i,j)$ in coordinate
$k$ is $a_{ik}b_{jk}$. For pivot $(u,v)$ the mixed difference in this
coordinate factors as $(a_{ik}-a_{uk})(b_{jk}-b_{vk})$. It vanishes for
all unread $(i,j)$ exactly when the left coordinate is constant on unread
rows or the right coordinate is constant on unread columns. Each answer
may choose a different side in each free piece.

Two algorithms avoid materializing the score matrix.

* For each of the $2^d$ partitions of the coordinates, group rows by
  agreement on the first part and columns by agreement on the other.
  Leave the heaviest price class unread on each side. These choices are
  independent given the partition. With hashing, this takes expected
  $O(2^d d(m+n))$ time on word-sized keys, including construction of the
  joint signatures, in one free piece. A deterministic sort adds a
  logarithmic factor.
* For each pivot add a node for coordinate $k$. Put a large-capacity
  arc from each disagreeing row to the node, and from the node to
  every disagreeing column. These arcs forbid precisely the source-side
  row and sink-side column pairs that would disagree in that coordinate
  on both sides. This uses $O(d(m+n))$ arcs per pivot. It gives
  polynomial dependence on $d$ while keeping the conflict relation
  implicit.

The corner comparison is still required. If entire message vectors
coincide, those endpoints can be merged for the additive search by
summing their prices. Do not merge degrees for the corner comparison.
The factorization argument needs separate answers in a domain without
zero divisors. It does not apply to a single sum where terms cancel or
to arithmetic modulo a composite number. The general matrix rule still
applies in either case.

In the integer reference, each full corner score is a product of
two vector sums. The fixed exterior consists of column prefixes in
row-degree order and takes one running sum of row vectors. If $M$
lists are bought with $L$ total entries, the batch reduction after
sorting and planning takes $O(d(m+n+L))$ arithmetic steps plus $M$
reader calls under standard constant-time indexing assumptions.
A repeated edge can cost two reads while contributing only once.

The reference prioritizes inspectability. It re-sorts axis orders at
execution and uses native Python arbitrary-precision integers. It tests
all pivots and need not coalesce equal signatures. These costs should
be counted before drawing any conclusions about wall-clock performance.
