# When can one skipped read cause a cascade?

A filter skips part of a cold scan of distinct keys. Both executions
then read the same ordered subset of the full scan one or more times. **Can the
saved reads cost more misses farther down a cache hierarchy?**

If downstream partitions refine upstream ones, the answer is **no** for
FIFO, LRU and insertion-marked CLOCK with cyclic filling. Every cache,
at every depth, gets a separate guarantee for every key. A retained key
cannot add a miss. An omitted key can add at most one, and only if it
avoided a miss on the first unfiltered target pass. The omission already
saved one preparation miss at that cache. Stable policies can differ
between caches.

Merging routes changes the answer. With freely ordered distinct keys
of each route, a first unsafe merge of capacity $q$ admits a construction
with **exactly $q+1$ additional target misses on one pass after one
omission**. This is sharp for that layer. Merging
can also be safe. The capacity and the routes into earlier caches matter.

## An example with five keys

Use preparation and target $(a_1,a_2,a_3,b_1,b_2)$. Delete only $a_1$
from preparation. The diagram shows requests on misses.

~~~mermaid
flowchart TD
    R["First cache · 4 slots"]
    A["Branch A · 1 or 3 slots"]
    B["Branch B · 1 slot"]
    V["Merged cache · 2 slots"]
    R -->|a keys| A
    R -->|b keys| B
    A --> V
    B --> V
~~~

| Slots on branch A | Merged target misses after full preparation | After deletion | Change including preparation |
| ---: | ---: | ---: | ---: |
| 1 | 5 | 5 | −1 |
| 3 | 0 | 3 | +2 |

With three slots the first branch initially holds all the $a$ keys.
Only the two $b$ keys reach the merged cache, where both hit. With the
deletion, $a_1$ arrives first and displaces $b_1$. Reloading $b_1$
displaces $b_2$. Increasing an intermediate capacity can invalidate the
deletion guarantee even while both target counts fall.

## Four results

1. [The refinement proof](PROOF.md) gives an exact three-row baseline
   table and a test for a fixed input with arbitrary routing. Refinement
   on the targets suffices even if preparation-only keys cross branches.
   The rank check and the recurrent-load check serve different purposes.
   A first-pass prefix alone can fail on pass two.
2. [The route criterion](ROUTES.md) characterizes **universal** safety
   over arbitrary allowed routes, assuming freely available distinct
   keys of each route in any needed order. If any workload fails at any
   level, a one-deletion, one-pass example with a prefix target exists.
   Other workloads can first fail later.
3. [The forest algorithm](FOREST.md) decides this criterion in
   $O(D(K+V))$ dictionary and integer operations for $D$ levels, $K$
   routes and $V$ caches. It returns a compact counterexample when the
   guarantee fails. Testing neighboring levels separately is insufficient.
4. [The swap-memo extension](MEMO.md) adds a front memo of width $h$
   that exchanges hits with its newest entry. For universal per-key
   safety from the first stable level onward, every reachable cache
   immediately after it needs at least $\max(1,h-1)$ slots **and** the
   stable route test must pass with the memo treated as stable. With
   insufficient width even one route can lose a retained hit. One
   deletion suffices within two passes.

## Use the decision procedure

Place [forest.py](forest.py) on the import path. Give it the catalogue
of allowed routes. Each integer names one cache in a single layer.
The index of a route in the catalogue is zero-based. The reported level
is one-based.

~~~python
from forest import first_failure

routes = ((0, 1, 3), (0, 2, 3))
assert first_failure(routes, (4, 1, 1, 2)) is None
result = first_failure(routes, (4, 3, 1, 2))
assert result.level == 3 and result.cache == 3
assert result.threshold == 1 and result.route == 1
assert result.auxiliary == ((0, 3),)
~~~

For a returned witness, each pair in `auxiliary` gives a route index
and a multiplicity. Split these keys into $Y$ visiting the failing
cache and $Z$ going elsewhere at that level. Let $X$ be $q$ fresh keys
of the reported route, where $q$ is the actual capacity of the failing
cache. Prepare $Y,X,Z$, read $Y,X$ once and compare with deletion of
the first preparation key. Every copy denotes a distinct key.
For the swap-memo model check the first stable widths separately.

## Replay without a database

Use standard-library CPython 3.12 or 3.14, Bash and `cmp`. From this
directory run

~~~sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh --extended
~~~

Both commands first verify the manifest and then compare all checker
output. [The checker](verify.py) has a direct physical-slot implementation
of CLOCK, separate FIFO, LRU and memo transitions, a multiset search
independent of the forest algorithm, and a smaller brute-force multiset
cross-check. The standard panel covers the following cases.

* All nonempty catalogues on two binary levels with capacities one to
  three and on three binary levels with capacities one to two.
* All four-layer binary choices for three distinct routes including the
  all-first-node route, with capacities one or two on used caches.
* Split and merge examples, a compressed witness with a 121-bit capacity,
  and checks of the sharp memo examples through width 15.
* All preparation deletions and target subsets for one to three keys on
  three binary levels up to cache relabeling, using a fixed mixed policy
  assignment. The three-pass replay checks 179,104 pairs. It retains
  1,404 observed violations, **all outside** the saturation certificate.
* 20,460 memo comparisons each for ordered and reordered continuations,
  including a later wide cache after smaller first caches.

The extended panel adds homogeneous stable policies, reordered filtered
continuations on certified stable controls, more multiset cases, deeper
histories and six-key memo cases. Counts across panels overlap. They
describe finite checks, with no claim about workload frequency or speed.

## Scope and related work

These are replacement-count results in a serial mathematical model.
The [two-level analysis](../merge-cache-deletions-01/README.md)
supplies the victim-order argument and the memo cut. Its
[source correspondence](../merge-cache-deletions-01/TRANSFER.md)
describes TripleLight's eight-slot memo, giving a first stable threshold
of seven under the model. Further levels here are a generalization.
Process counters alone cannot establish cold state, distinct preparation,
route stability, ordered containment, serialization or unconditional
admission. Concurrency, varying scans, warm starts, bypass and invalidation
require separate analysis.

The two-level note places the problem alongside Reineke and Salinger
on LRU smoothness, Peserico on CLOCK conservativeness, and Neumann and
Weikum on RDF join skipping. Those references provide context. No
priority claim is made for this extension. See also the companion
[width-eight](../merge-cache-eight-01/README.md) and
[arbitrary-width](../merge-cache-width-01/README.md) results on the
cost of omissions with insufficient first stable capacity.
