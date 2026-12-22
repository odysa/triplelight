# Preserving a warm component cache when substituting exact counts

**Result.** On a recorded WDBench path trace, substituting
previously proved component cardinalities removes between
175,018,615 and 175,153,280 searches plus visits in a model
preserving cache state and every original failure. This is a
conditional calculation on 558 archived attempts. The
[experiment](../../../../bench/results/wd-product-probes/hydration/README.md)
includes JVM tests with unchanged answers and cache state on
generated RDF graphs. It makes no elapsed-time claim on the
full graph.

## 1. Why omitting a known row is insufficient

The [earlier scalar replay](../../../../bench/results/wd-product-probes/README.md)
uses the original measured price of each attempt.
It can deduce 53 of 408 successful scalar answers before the
corresponding attempts. In 51 of the 53, the computation also
wrote to the interpreter's shared cache. Dropping those probes
could make later hits become expensive misses or avoid collisions
that caused later misses. A fixed-price comparison alone does
not account for either effect.

The present rule can also help on queries whose complete answer
is still unknown. It works inside a product with several
disconnected mandatory components. Retain the command and all
required metadata effects. Evaluate unknown components normally.
For a suitable known component, return the proved answer in place
of graph work, reproducing the cache lookup and write if applicable.

```mermaid
flowchart LR
  subgraph "Earlier accounting"
    A["Whole query known"] --> B["Omit its scalar debit"]
    B --> C["Later prices assumed fixed"]
  end
  subgraph "Component intervention"
    D["Exact component known before query"] --> E["Compile the original seed"]
    E --> F["Reproduce an anchored cache hit or fill"]
    F --> G["Retain unknown components and all attempts"]
    G --> H["Bound search and visit reductions from the trace"]
  end
```

[Answering queries using views](https://www.cs.ubc.ca/~laks/cpsc504/levy95answering.pdf),
[semantic caching](https://www.vldb.org/conf/1996/P330.PDF)
and [workload-aware SPARQL caching](https://cs.au.dk/~karras/sparql_caching.pdf)
all precede this work. Here the questions are more specific. When
can an exact deduction from scalar products stand in for a component
of an already chosen evaluation plan **without changing subsequent
memoized calls**? How tightly can we bound the resulting change in
work if only aggregate per-query counters survive?

## 2. Contract and substitutions

Use only the pinned HDT
[forest counter](../../../../bench/vldb/crj/reference/volume/VolumeCount.java)
on the same graph snapshot as the prior results. Keep its
single-threaded order and direct-mapped cache, including exact
signature comparison on hits. We study full bag counts. No
statement concerns returning rows or choosing one LIMIT slice.

[Align plans](binding.py) by comparing each lowered atom in order.
Check variable equality, hidden sequence endpoints, predicate names,
orientation and path operator. Reject unmatched syntaxes. Require
one mandatory branch and a canonical product of its independent
components. A predicate variable occurring in a triple must be
private to it. [Check the actual seed positions](anchors.py) against
the original components, including the planner's choice to move
ground atoms first. Each root atom belongs to its component.
Equal duplicate ground atoms are interchangeable for this test.

Maintain the earlier [product ledger](../product_timeline.py).
Before opening the status, counters or answer for a command, compute
[exact lengths](prefix.py) for individual seeds. A prior count is
a measurement of one complete product. Exponents retain multiplicity.
Only substitute positive integer lengths fitting signed 64 bits.
For a positive monomial, the exponent vector must reduce to zero
in the quotient by the observed positive vectors. The corresponding
product of rational powers must evaluate exactly. For example, if
counts for $XY$ and $Y$ are 35 and 7, infer $X=5$ for a later
$XZ$, without requiring any knowledge of $Z$. This rule is
sufficient and can miss other opportunities.

An eligible seed is **flat** if neither of its two rooted subtrees
has a child edge. This allows tests at a vertex. It forbids any
nested call to `extend` during execution of the seed. There are
two cases.

* A nonanchored flat seed never accesses the component cache.
  Compile all routes, endpoints and subtree tests in their usual
  order. Return the proved size directly.
* An anchored flat seed makes one root lookup. Compile exactly as
  usual and perform the original lookup. On a hit the size must
  agree. On a miss write the proved scalar to the original key and
  slot, including any eviction of its predecessor.

A [private patch](../../../../bench/vldb/crj/reference/hydration/HydratedCount.patch)
to the benchmark interpreter implements these changes.
[Compilation](build.py) checks the original registration and
dependencies, then creates a separate Java class. Nothing changes
in the registered JVM code, native query engine or user API.

**State lemma.** In a successful positive one-branch evaluation,
every seed runs and returns a positive size. Replacing any eligible
subset as above preserves the answer, compiled signature IDs,
endpoint dictionary lookups, rule tables, cache keys and values
at every seed boundary. This includes repeated factors, cache
hits on earlier substitutions, and evictions.

**Proof.** Induct from identical logical state before the seed.
All route and name allocations leading to the cache lookup or
graph scan occur in the same order. The graph walk itself would
allocate no further logical names. Each flat seed has exactly the
cache effects in the two cases above. Equal returned sizes give the
same checked multiplication and positive continuation. At traversal
exit the interpreter restores the queue length and clears visited
bits. Page allocations, scratch contents outside the queue and
temporary loop variables need not agree. They cannot affect a
future functional answer in this model. Thus an unchanged seed
sees the same logical inputs and cache, finishes with the same
effects and incurs exactly its original logical graph work.

We apply the lemma **after** identifying successful positive
attempts in the archive. Keep every control, refusal, timeout,
zero answer and unsupported request unchanged. For a partially
executed failure keep its original stop point, work and cache
writes, including any surviving partial warmup. This defines a
trace intervention conditional on the original outcomes. It
does not assert that timeouts, memory allocation or deadlines
would recur under a live counterfactual. No order change or
cache hit on an unverified answer is required. The first
unjustified fact, status substitution or layout mismatch would
invalidate the suffix. The accounting checks fail closed on these
inconsistencies.

## 3. Initial bounds from surviving counters

A successful request has debit $1+S+V$, where $S$ counts HDT
searches and $V$ visits. The intercept always remains. The state
lemma leaves every unmodified component unchanged. If all seeds
are replaced then exactly $S+V$ disappear. For a partial
substitution at most $S+V$ disappear.

For a positive single direct triple of bag size $d$ without
a cache hit, at least $d$ visits and one search are necessary.
With no diagonal condition there are exactly $d$ visits.
For a single anchored positive closure, a distinct reached
endpoint requires an edge, apart from the possible free
starting node of `*` or `?`. Ignore other shapes for this first
lower estimate. Allow the recorded number of hit slots to hide
the most expensive replaced anchored calls. [This estimate](account.py)
remains valid if the hits really belonged to retained components.

**First-use refinement.** For every syntax, including multi-branch
and failed requests, register every possible anchored key before
the next command. The key contains the exact rooted route and
child tree together with the anchor IRI. It represents the
interpreter's anchored signature and endpoint. Distinct mapped
IRIs cannot alias under the dictionary round-trip checks, and
each absent term receives its own code. Child lookups use a
different signature flag. A first possible use therefore cannot
hit. Later uses may still miss. This overapproximates possible
earlier writes, since even a skipped branch enters the set.

Also bound the work that must survive. For a positive result
divide by the product of the substituted sizes to get the product
$N$ of retained sizes. This division uses the actual measured
answer **only for auditing the cost**. One retained seed then
has size exactly $N$. For $r>1$ retained seeds, their sizes are
at least one. If each one has a certain miss or no cache and
a linear work floor $d_i+a_i$, their total work is at least
$\lceil rN^{1/r}\rceil+\sum_i a_i$ by arithmetic and geometric
means. [Use integer comparisons](refine.py) for this ceiling.

## 4. Inferring hidden calls from counter conservation

The [last refinement](conservation.py) considers each candidate
hit mask of the anchored seeds. Retain only masks compatible with
first-use misses, recorded hits and writes, and nested lookups.
Limit enumeration to 4,096 masks per command, otherwise retain
the previous bound. Let $L$ be the total number of lookups
minus the number of anchored seeds. Every successful anchored
seed issues one root lookup. All other lookups are nested,
including nested hits. There is such a lookup iff some nonflat
seed executes without a root hit. Indeed a
positive seed with a child must have some successful extension,
which visits its first child. The reverse implication follows directly
from which code paths can call `extend`.

For each mask form intervals for searches, visits, traversals
and discoveries of each seed. A root hit costs zero in all
four fields. One missed direct anchored degree $d$ is exactly
one search and $d$ visits. A fixed number of matched vertices
can also bound a closure whose individual visit count was lost.

**Queue bound.** Suppose a missed anchored seed consists of a
single closure on $k$ fixed oriented predicate choices followed
by one direct edge to a fresh variable. No further tests, internal
sequence states or filters are allowed. Let $N$ bound this
component's positive bag count. Then

$$
 V_{\rm seed}\le k(L+1)^2 + N,\qquad
 S_{\rm seed}\le k(L+1) + L .
$$

Every admitted endpoint issues exactly one child lookup.
The closure queue therefore holds at most $L+1$ vertices.
A positive-length path may exclude the initial vertex, or
include it upon returning through a cycle. It never expands it
twice. Every scanned edge ends inside that queue. Each fixed
label and direction can hit each ordered pair at most once.
The [strict SPO check](../../../../bench/vldb/crj/reference/sizes/SubjectSweep.java)
on the same graph verifies distinct triples. For a repeated
alternative count each syntactic occurrence in $k$. There is
at most one search per expanded vertex per choice. The direct
child misses add at most $L$ searches and together at most
$N$ visits, since every child hit or miss contributes its entire
degree to the output. Without the set-of-triples condition, a
self-loop repeated arbitrarily many times would invalidate the
queue bound. With multiple children, their filters could discard
an arbitrarily expensive sibling.

Use the smaller bounds of the measured peak live queue and
total discoveries when available. A stand-alone positive
closure of size $d$ has a queue of size $d$ or $d+1$, with
the second possible only for `+`. A `?` route expands just
the initial vertex.

For each field, let $t$ be its measured total and $A,H$ the
interval sums of substituted and retained components respectively.
Their work is nonnegative and additive. Intersect $A$ with
$[t-\max H,t-\min H]$. An empty intersection rejects the mask.
For each survivor add the resulting lower bounds for searches
and visits, and similarly the upper bounds. Take the interval
hull over all survivors and intersect with the earlier proof.
Reject the calculation if no mask survives. This relaxation does not enforce
all correlations between counters or across commands. A feasible
mask is a possibility allowed by our inequalities, without an
existence guarantee. Every real mask remains inside them.

A concrete use of the bound is a direct degree 9,181,487 beside
a closure with one direct leaf. A hit on that degree would have
to leave all 10,264,485 units of graph work to its sibling.
The sibling has size 1,082,037 and at most 537 child lookups.
Even the loose queue upper bound with one oriented predicate
cannot explain those totals. Thus the direct root missed.
The initial estimate allowed a hit there. This reasoning never
supplies an unmeasured answer or reclassifies a failed command.

## 5. Limits

The pricing is specific to this exact interpreter, event model
and graph. The model ignores the cost of interpreting syntax,
solving the scalar system, producing the authenticating evidence,
looking up metadata and executing arithmetic. It charges the
original attempts for every failure. The bounds would not apply
to a shared concurrent cache with intervening evictions, an
alternative plan discovering fewer rows, bag-valued edges in
the underlying graph, or a view at a different revision. We
treat signs and scalar equalities as properties of the pinned
measured workload. General SPARQL conformance requires separate tests.
