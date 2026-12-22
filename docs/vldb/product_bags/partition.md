# Factoring typed bags before comparing blank nodes

In projected SPARQL answers, the engine and reference may use
different names for the same blank node. A valid comparison permits
one bijection for the entire answer. It must preserve repeated uses
of the same term in different variables, rows or disconnected parts
of a query. It must also preserve every duplicate caused by a hidden
binding. The [earlier checker](../anchors/terms.py) refused any row
containing distinct blank nodes.

Consider two independently generated columns, each ranging over
the same s blank nodes. The result contains all s² ordered pairs.
A direct comparison joins all s labels into one component. The unary
marginals have no co-occurring labels at all. Their label sets still
have to agree across columns. Two disjoint alphabets of size s would
give the wrong answer.

```text
Before
  full projected rows → at most one blank name per row → compare bags
                             └─ distinct blanks → unchecked

After
  full typed bag → prove exact product partition
                          ↓
                   weighted marginals
                          ↓
             global blank co-occurrence graph
                ├─ oversized → unchecked
                └─ name each component → one global bijection
                                         ↓
                               compare original full bags
```

This is an offline reference operation. Every supplied row still
counts. No equivalence follows from counts alone, and the routine
does no approximate matching.

## Prior work and scope

Prime factorization of set relations appears in Section 6 of
[Olteanu, Koch and Antova](https://arxiv.org/pdf/0705.4442).
[Ryabko's independence clustering](https://papers.neurips.cc/paper/6990-independence-clustering-without-a-matrix.pdf)
uses an oracle for comparing mutual information in the known-law
case. [W3C RDF dataset canonicalization](https://www.w3.org/TR/rdf-canon/)
addresses graph and dataset blanks. Here the input is a projected
multiset, its empirical distribution is exact, the queries return
one binary independence result, and labels can be shared across
otherwise independent columns.

The proposed combination is an incremental group test for exact
multiset products, with a support-sensitive oracle bound, and a
monotonicity guarantee for global renaming after projection. This
does not establish priority for factorization, group testing or
canonical labeling individually.

## Representation and independent products

Let N be the mass of a finite nonempty bag B and R an upper bound
on its number of distinct rows. Partition the named columns into
blocks. For each block A use the **counting** marginal B_A, summing
all original multiplicities at each projected row. A k-block
partition is valid exactly when

```text
N^(k−1) B(t) = product over A of B_A(t projected to A)
```

for every tuple t. This is independence under the normalized
distribution B/N. To check the identity, compare the product of
the marginal support sizes with the original support size, then
check the integer equality at every positive row. Each positive row
maps injectively to a tuple of marginal rows, so equal support
sizes exclude missing combinations. No Cartesian expansion is
required.

The finest valid partition is unique. For two valid partitions,
project one product onto each block of the other. Each such
projection splits over the nonempty block intersections, so the
common refinement remains valid. Repeat over all partitions. A
constant column can always form a singleton. On an empty answer
we return all singleton blocks by convention and compare only the
empty bag and its schema.

## Recovering the finest partition

[The algorithm](partition.py) processes one nonconstant column j
at a time. Assume the previous prefix has its finest partition.
Projecting any valid enlarged partition back onto that prefix gives
a valid old partition. Thus the new block containing j includes
whole old blocks. Every remaining old block stays separate. Indeed
the new factor containing j is independent of all remaining columns,
whose joint law is still the old product.

This identifies a group test. For a subset S of previous blocks,
test whether their union is independent of the entire rest of the
new prefix, including j. It is independent exactly when S contains
no block that must join j. A positive dependency answer says at
least one of them joins, even when no individual pair of columns
is dependent. Ask about the full remaining list, then binary-search
its shortest dependent prefix. Only its last block joins. Keep the
earlier ones intact and repeat on the suffix. Every test still
uses the full prefix, including blocks already classified.

Let n count the nonconstant columns, k the final number of
nonconstant blocks and b the maximum number of independent
nonconstant blocks at any processed prefix. For n positive,

```text
b ≤ min(n, floor(log₂ R))
binary tests ≤ n−1 + (n−k)(1 + ceil(log₂ b)).
```

Each block has at least two possible values and independent
supports multiply. For each column after the first there is at
most one final negative test. Each positive test removes an old
block after at most `ceil(log₂ b)` further binary responses. Exactly
n−k old blocks join new ones. The implementation separately scans
for constants and verifies the final multiblock equality. Those
steps are outside the binary-test count. A binary test can process
up to R rows and n columns. Hash table operations and integer
arithmetic are additional work. These are oracle bounds, with
no corresponding latency claim.

For a matching leading term let the algorithm receive n distinct
column names, the promise that all are nonconstant, a support bound
R and access to binary independence answers only. Choose m ≤ n
with `2^m ≤ R`. Use independent uniform binary columns for the
first m and let every subsequent column copy one of the first m
independently of the other design choices. This gives `m^(n−m)`
different finest partitions. A binary decision tree must sometimes
make at least `(n−m) log₂ m` queries. The lower bound still holds
if binary tests on any projected subset are allowed. It would not
apply to an implementation freely examining the whole table.

Put `L = min(n, floor(log₂ R))`. Choosing
`m = min(L, floor(n / log₂ n))` gives the worst-case leading term
`(1+o(1)) n log₂ L` as L grows. Indeed `m/n` tends to zero and
`log m / log L` tends to one. When L stays at least two and bounded,
two representatives already give a linear lower bound for growing
n. The empty and all-constant cases require no queries.

## Why the factorization helps with blank labels

In [the canonicalizer](blanks.py), give every distinct blank
identifier one global vertex, reused across every marginal. Join
vertices that occur in one marginal row, treating single labels as
isolated when they have no neighbors. Each distinct marginal row
that mentions a blank belongs to exactly one connected component.
Preserve the marginal's column block, ordered physical terms,
repeated positions of the same label and exact multiplicity.

For each component try every local labeling and keep the least
sorted record list with its witnessing assignment. Sort components
by these lists and give each a contiguous fresh range of labels.
Equal local labelings or equal component lists may tie. Exchanging
either leaves all canonical marginal multisets identical. A global
renaming maps the graph, components and lists bijectively, so two
equivalent answers reach identical canonical marginals. The product
identity then gives identical complete bags. Conversely, equality
of those canonical bags gives a global bijection by composing the
two witnesses. The implementation substitutes the labels in the
original rows and computes their complete unordered typed digest.
Digest comparison has the ordinary assumption that no collision
occurs. No local label is silently reused across different
components.

Let w be the largest blank component size. For each component C let
L_C be the sum of arities of its **distinct** marginal rows containing
blanks. The number of term positions transformed during enumeration
is

```text
W = sum over C of |C|! · L_C.
```

Both w and W are nonincreasing under every valid product refinement.
An edge in a refined row appeared in a parent row, so no refined
component can span two old components. Assign each refined row with
blanks to one parent row projecting to it. A parent can be assigned
at most one child from each finer block. Their arities sum to at
most the parent arity. Each child's component factorial is at most
the parent's. Summing proves the claim.

Consequently the finest partition maximizes coverage under these
two admission limits among valid product partitions for this
enumerator. The checker refuses w above six or W above 2,000,000,
returning no answer digest. In the s-by-s example, w drops from
s to one and W from `2 s² s!` to `2s`. This comparison is scoped
to exhaustive component naming. More powerful graph isomorphism
techniques may handle larger components. Factoring also costs
additional scans, even on cases where the earlier single-label
rule already sufficed.

## Exhaustive checks

The [receipt](../../../bench/results/wd-product-bags/exhaustive.json)
covers all 6,561 bags on three binary columns with each row's
multiplicity in zero through two. It checks 32,805 candidate
partitions by independently reconstructing every Cartesian tuple.
Across 7,483 comparisons against valid partitions the finest choice
reduced w in 422 and W in 866, with no increases. Each symbol in
this experiment is treated as a global blank identifier.

A separate 512-bag family covers all directed binary set relations
on three labels, including loops. All six permutations were tried
directly. Both directions of equivalence agreed in all 104 classes.
The lower-bound generator realized 256 distinct partitions with
eight columns and sixteen rows. The implementation made 15–19
binary tests on those inputs. Further tests cover unequal weights
at full support, parity, constants, duplicated blank occurrences,
linked refusals, datatype and language differences and failure at
the naming budget.

```sh
python3 -B -m unittest docs.vldb.product_bags.test_partition
python3 -B -m docs.vldb.product_bags.exhaustive | cmp - bench/results/wd-product-bags/exhaustive.json
```
