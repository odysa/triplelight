# What a quotient of RDF endpoints does and does not save

Design G is a candidate physical representation. Its intended advantage
is to evaluate operations on small classes while retaining the original
term IDs, order and multiplicities. The [ordered prefix analysis](role-prefixes.md)
tests when a class search can replace an interrupted term search.
The class construction, bitmap and
wavelet navigation all have direct precedents. This note gives tests
that could distinguish an implementation and three families on which
counting only the class triples would be misleading. There are no G
performance measurements here.

## The two partitions

Fix one immutable graph with set semantics and a shared universe of
endpoint IDs. Treat `s` as an ID even when it has no outgoing edges
and likewise for `o` with no incoming edges. The entry of matrix
$A$ at $(s,o)$ is the **set of predicate IDs** on that ordered pair.
Write $S(s)$ for the class of equal rows and $O(o)$ for the class of
equal columns. Equality compares all predicate-tagged neighbors.
An implementation can first group by fingerprints and must then
establish actual equality.

Each class rectangle has a constant entry. First change the source
within its row class, then change the target within its column class.
Thus with one quotient triple per nonempty class pair and predicate,

$$
 (s,p,o)\in G \iff (S(s),p,O(o))\in Q.
$$

Conversely any two partitions with this property can merge only
equal rows and equal columns. These partitions are therefore the
unique coarsest pair up to renaming, **given one partition per axis,
no exceptions and uniform cells**. A common class map for both
roles has to refine both partitions. The coarsest such map assigns
each term the pair $(S(x),O(x))$. Per-predicate partitions, partial
stars, overlapping rectangles and exception records have different
constraints.

```mermaid
flowchart LR
  subgraph joint["Common partition"]
    X[Term x] --> J[Pair of row and column classes]
    J --> R[Refined relation]
  end
  subgraph independent["Separate partitions"]
    Y[Term x] --> S[Subject class]
    Y --> O[Object class]
    S --> Q[Class triples]
    O --> Q
    O --> H[Shared IDs at a change of role]
    H --> S
  end
```

## Prior work most likely to limit a claim

| Precedent | What it covers | Distinction to examine |
|---|---|---|
| [Lorrain and White, 1971](https://doi.org/10.1080/0022250X.1971.9989788) and [Borgatti, §6.2, Fig. 13](https://www.analytictech.com/borgatti/papers/2modeconcepts.pdf#page=17) | Structural equivalence and separate partitions of identical rows and columns in a two-mode matrix. | A matrix entry can carry several predicate IDs. Full equality includes loops and the exact neighbors in the original ID space. |
| [Ren and Wang, PVLDB 2015, Definitions 2 and 7](https://www.vldb.org/pvldb/vol8/p617-ren.pdf#page=5) | Their data hypernodes group equivalent vertices for exact subgraph isomorphism. Remark 2 gives complete adjacency between adjacent classes. | The paper's data graph has vertex labels and undirected edges. RDF also needs different subject and object roles, equality of reused variables, bag semantics and terminal order. |
| [Bigerl et al., ISWC 2022, §§3–4.1](https://link.springer.com/chapter/10.1007/978-3-031-19433-7_4) | **Closest RDF index.** Hashing the Hypertrie shares equal tensor slices reached under different keys. In particular, equal $h[s,:,:]$ or equal $h[:,:,o]$ are exactly the two tests above. | Sharing child nodes in a tensor index and replacing both endpoint alphabets by classes have different physical costs. Charge class maps, all higher-level keys and ordered expansion. Compare a representation sharing just one axis at a time. |
| [Karim, Vidal and Auer, JIIS 2020, pp. 10–11](https://arxiv.org/pdf/2003.05238#page=11) and [Adler, Böttcher and Hartel, ITR](https://arxiv.org/pdf/2306.01028#page=6) | Repeated RDF predicate–object stars become surrogate entities with query rewriting. Grammar compression supports triple queries by selecting and expanding relevant rules. | Partial stars can survive an extra private edge per subject. The full-row test may lose every merge. Include both cases. |
| [Fan et al., SIGMOD 2012, §§3–4](https://www.pure.ed.ac.uk/ws/files/17753436/Fan_Li_ET_AL_2012_Query_Preserving_Graph_Compression.pdf#page=5) | Query-specific quotients preserve reachability or graph-pattern answers. Equal ancestors and descendants can suffice for the former. | Exact labeled one-hop facts are stronger. Removing a transitive shortcut may preserve reachability while changing an RDF answer. |
| [Barbay, Claude and Navarro, Fig. 4 and §§4–5](https://arxiv.org/pdf/1201.3602#page=10) and [Claude and Navarro, §4](https://users.dcc.uchile.cl/~gnavarro/ps/spire12.4.pdf#page=5) | A binary relation stored as a sequence with bitmap boundaries supports access, rank and select. A wavelet matrix supports the same sequence primitives. | The relation from nonrepresentative IDs to representatives has degree at most one. A membership bitmap suffices in place of unary list lengths. Skipping the minimum uses a known member per class. These ingredients alone give no novelty claim. |

There are also close internal comparisons. The
[shared-star prototype](../unified-radical.md#weighted-positive-reachability-over-the-grammar)
already separates sender and receiver roles for a fixed predicate.
Its bridges require a common term. The
[succinct prototype](../unified-succinct.md#a17-exact-bounds-derived-from-the-partition)
can recover some exact neighborhoods over selected rows on open.
The [adaptive prototype](../unified-adaptive.md) compresses local
incidences and can retain selective reverse information. Test whether
a persistent global factorization helps after charging construction
and original-order navigation.

## Preserving the same term across roles

For subject class $i$ and object class $j$ let

$$
 H_{ij}=|\{x:S(x)=i,\ O(x)=j\}|.
$$

A change from target class $j$ to source class $i$ has $H_{ij}$
choices for the shared RDF term. The matrix is derived from the two
maps. It can be stored, built on demand or accessed by intersecting
member lists. An explicit copy costs physical bytes.

For a basic graph pattern with constant predicates, choose the
class of each variable in every role it occupies. Discard any
assignment failing a quotient triple. Multiply **once per distinct
variable** by the size of the chosen class for a variable in just
one role, or by $H_{ij}$ for a variable in both. Sum over assignments.
This gives the exact number of solutions. For fixed classes all
compatible original IDs satisfy the same triple tests. Choices for
different variables are independent and may coincide. Every original
mapping selects just one such class assignment. This argument covers
repetition, including a self-loop pattern. Filters, variable predicates
shared with endpoints, distinct projections and optional groups need
their own checks.

Let $R$ be the Boolean subject-to-object class matrix for one
predicate. Write $B_{ij}=[H_{ij}>0]$. Positive reachability between
the endpoint classes is

$$
 R(B^\mathsf{T}R)^*
$$

over the Boolean semiring. Every internal step through $B^\mathsf{T}$
can choose a common term independently, since each adjacent $R$ cell
is a complete rectangle. Conversely each original walk supplies
those choices. For a weighted product of endpoint sets, sum weights
within each applicable role class and multiply the two sums once
per positive class cell. Path witnesses contribute no multiplicity.
For a zero-or-more path, identity on the original terms adds only
the equal-ID pairs still missing. Handle SPARQL's rules for bound
terms absent from the graph at the query boundary.

**Six IDs suffice to expose a wrong join.** Use subject classes
$\{1,3,4\}$ and $\{2,5,6\}$ and let $R$ be diagonal. Give the
object classes the same members, then change them to $\{1,3,5\}$
and $\{2,4,6\}$. The quotient, class sizes and minima are unchanged.
The two $H$ matrices are

$$
 \begin{pmatrix}3&0\\0&3\end{pmatrix}
 \quad\text{and}\quad
 \begin{pmatrix}2&1\\1&2\end{pmatrix}.
$$

A two-edge pattern from 1 to 6 has zero solutions in the first graph
and one via 5 in the second. The number of self-loops falls from six
to four. Positive reachability grows from 18 ordered pairs to 36.
Equating classes by representative loses correct paths. Multiplying
their sizes invents witnesses.

## Three costs hidden by a small quotient

Fix $k$ public anchor terms $a_1,\ldots,a_k$ with the first $k$
IDs. Give $a_i$ class $i$ in both roles. Other terms have larger
IDs. Fix one predicate $p$ and the diagonal quotient
$Q=\{(i,p,i):1\le i\le k\}$. Every class is distinct in its role,
as witnessed by the anchors. The number of RDF triples is

$$
 \sum_{i=1}^k |S^{-1}(i)|\,|O^{-1}(i)|.
$$

A term in object class $i$ and subject class $j$ can equivalently
be viewed as an arc $i\to j$ of a directed multigraph $D$.
Our RDF relation then joins consecutive arcs of $D$. This is the
classical [line digraph](https://doi.org/10.1007/BF02854581).
The [partition characterization, §2.4](https://www.math.ucdavis.edu/~saito/data/digraphs/bang-jensen-gutin_digraph-book.pdf#page=60)
already describes exactly this union of complete rectangles.
Parallel arcs in $D$ stand for distinct RDF terms. No triple is
duplicated.

Prices below are bits of information in **all** graph-dependent
data that vary across the family. The dictionary and query IDs are
fixed. For $N$ distinguishable graphs, a fixed-length encoding with
exact answers needs at least $\lceil\log_2 N\rceil$ bits. This
does not force extra space for a table recoverable from other data.
There is no time bound in this argument.

### Positive reachability alone

Anchors correspond to loops at every vertex of $D$. Thus $a_i$
reaches $a_j$ by a positive RDF path precisely when $i$ reaches
$j$ in $D$, allowing zero steps in $D$. A walk between $i$ and
$j$ can be prefixed and suffixed by the anchor loops. Conversely
delete the two anchors from a positive path to obtain such a walk.

Take $k=2r$ and allow an arbitrary subset of the $r^2$ arcs from
the left half to the right half, in addition to the fixed loops.
Each such arc is exactly one positive reachability verdict between
a left and a right anchor. There is no other way across. Group all
$2^{r^2}$ choices by the extra outdegrees on the left and indegrees
on the right. There are at most $(r+1)^{2r}$ signatures. Keep a
largest group. Its members have the same class sizes, number of
terms, quotient triples and number of RDF triples. Assign extra
IDs in groups by arc head so that the entire subject map is fixed.
The object map still has to convey at least

$$
 k^2/4-k\log_2(k/2+1)
$$

bits in the worst case, possibly through other linked structures.
This is the familiar two-layer counting argument behind
[succinct reachability](https://arxiv.org/pdf/1204.1957#page=4)
transferred to a diagonal RDF quotient with fixed margins.

### Counting a repeated variable

For each ordered pair $i\ne j$, independently choose from one to
$M$ parallel arcs $i\to j$. Keep the anchor loops. The two-edge
conjunction $(a_i,p,x),(x,p,a_j)$ has exactly $H_{ji}$ mappings.
One count query per ordered pair recovers all choices. Each of the
$2k$ extra degrees has at most $1+(k-1)(M-1)$ possible values.
Grouping by these degrees and fixing the subject map as before gives

$$
 k(k-1)\log_2 M-2k\log_2(1+(k-1)(M-1))
$$

bits for some common size signature. Every bridge is present and
every positive reachability verdict is true across this family.
Only the counts distinguish these two-edge patterns.

### Exact original-ID lookup

Now fix **all** overlaps. Place $m\ge1$ extra terms in every
ordered class cell, in addition to the anchors. Then
$n=k+mk^2$ endpoint IDs, $k(1+mk)^2$ distinct triples and every
positive reachability verdict are fixed. All pairs of roles occur.
The common refinement has $k^2$ classes and $k^3$ quotient triples,
while the two separate partitions need only $k$ quotient triples.

There are exactly

$$
 \frac{(mk^2)!}{(m!)^{k^2}}
$$

assignments of the remaining labeled IDs to the cells. They induce
different RDF graphs. Testing $(x,p,a_i)$ for each $i$ identifies
$S(x)$, and testing $(a_j,p,x)$ identifies $O(x)$. So even with
$H$ and both sets of minima fixed, exact lookup requires the base-two
logarithm of that many states, rounded up. This count is tight if
arbitrary lookup time is allowed. Rank the assignments by the
lexicographic order of the cell names at successive IDs.

For $k=256$ and $m=1$ the graph has 65,792 endpoint IDs and 16,908,544
triples. The 256 quotient triples and the fixed population matrix
still leave $65{,}536!$ labeled graphs. This requires at least
954,037 bits, or 119,255 whole bytes. Two plain eight-bit streams
for the nonrepresentatives use 131,072 bytes before adding any
navigation overhead. The example fixes every minimum at a public
ID. In a general layout their positions must also be encoded.

**Avoid charging the same information twice.** More generally, fix
the subject and object class counts $r_i,c_j$ of $N$ nonanchor
terms. Partition their assignments by the extra populations $h_{ij}$.
Counting the same assignments first by role and then by cell gives

$$
 \frac{(N!)^2}{\prod_i r_i!\prod_j c_j!}
 =\sum_{h:\,\mathrm{margins}(h)=(r,c)}
       \frac{N!}{\prod_{ij} h_{ij}!}.
$$

Thus a code can group assignments by $h$ without enlarging its
state space. Conversely a physically stored second copy of the
populations, an index on those populations or a cache used to
accelerate them belongs in the measured byte ledger.

## What to compare

Consider one role with $n$ original dense positions and $k$ classes.
Mark the $n-k$ nonminimum positions. In their order, store the dense
class number of each in a wavelet matrix. Number classes by increasing
minimum. A zero in the bitmap recovers its class by zero-rank. A
one uses one-rank and sequence access. The first member of a class
comes from zero-select. Its other members come from selecting that
symbol in the sequence and applying one-select to those positions.
A plain bitmap and fixed-width levels cost

$$
 n+(n-k)\lceil\log_2 k\rceil
$$

bits before rank/select support, padding, offsets, ID translation
and any table for $H$. The formula assumes $k\ge1$. Charge both
roles unless one map is shared.

The members of one class are sorted. The union of classes ordered
by minimum generally is not. In the six-ID example, concatenating
the subject classes emits 4 before 2. A reference strategy merges
$d$ ordered member lists with a heap. When bitvector rank and select
are constant-time, a straightforward implementation takes
$O((d+h)\log(k+1)+h\log(d+1))$ work and $O(d)$ heap entries to
initialize the streams and emit $h$ original IDs, excluding the
quotient lookup. Starting at a lower bound may still inspect all
$d$ classes. Other strategies may improve on this control.

Compare the unfactored relation, one-sided sharing in each direction,
one joint partition, two independent partitions and any selective
replication at fixed original IDs. Include clustered and interleaved
members, the examples above, a private predicate per source, sparse
and dense product queries and all six orders. Record full-file bytes,
construction memory and scratch, reopened memory, classes visited,
seeks, merge work, original IDs produced, full query timings and
answer checks. A win in scalar counts can disappear on ordered
enumeration. Compare the same endpoint products and charge all
setup before relating these figures to reachability joins.
