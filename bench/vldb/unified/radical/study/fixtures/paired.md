# Two-ended shortest search over physical grammar heads

The [operator](../../reach/ordered/paired/mod.rs) accepts two independent
bags of (u64 term, u64 weight) occurrences, one fixed predicate p, a
schedule and a requested allocation budget. It returns the sum of
the products of the weights over reachable endpoint pairs. A positive
path is mandatory even on the diagonal. A richer call also returns
one shortest chain per positive rectangle. It keeps every positive
occurrence separate in sorted (ID, weight) order. A zero weight drops
that occurrence. Duplicates in the RDF input describe one edge. A
second edge between the same terms on another predicate changes no
p-path. Repeated bindings inside a bag contribute independently.

This is a specific p+ join. It does not evaluate arbitrary regular
paths, equality constraints on a repeated endpoint variable, correlated
bags, p* or named graph semantics. No product of physical path counts
is ever used as an endpoint multiplicity. The diagonal for an equality
constraint, for example, would need a different aggregation rule.

```text
Before
  endpoint classes → one forward search for each source
                      ↳ requested terminal-head index → proofs
After
  endpoint classes → sorted source seeds   → persistent forward FIFOs
                   ↘ sorted receiver seeds → persistent reverse FIFOs
  each class pair  → previous intersections + new head contacts
                   → certified shortest distance or exhaustion
                   → weight product → checked running total
                   ↳ optional parent traces → ordered path rectangles
```

The implementation reuses the same immutable relation. Forward,
reverse and paired policies change only which FIFOs may advance. The
storage layer supplies the incidence operations without depending on
the choice of schedule. Forward jumps use the previous constant-support
certificate. Reverse jumps use the opening of a new receiver interval.

## Relation and path invariants

Write a rule h as U(h) × V(h), with U the subjects in the physical
series and V all objects paired with p by that rule. Start with
the live heads where V is nonempty. They give an edge-disjoint cover
for p. Add a directed transition g → h if V(g) intersects U(h). The
least ID in the intersection can be used as its label. The algorithm
generates these transitions on demand. It never stores the full
head graph. The forward engine may also visit a dead rule that covers
a subject but carries no p object. It has no successor and cannot be
a reverse seed or predecessor.

For s and t define A(s) as the live heads covering s, and B(t) as
the heads containing (p,t). A walk of k ≥ 1 edges gives k heads
from A to B, one per edge. Consecutive heads share the raw interior
term as a bridge. Conversely, any such head walk and **any** one
bridge per transition give a valid raw walk, since every cross product
within a rule is present. Thus shortest positive edge distance is one
plus minimum transition distance. The distance is infinite when
there is no path. A common seed head gives a one-edge hit. A common
endpoint ID alone gives no evidence of positive reachability.
The correspondence holds even for a shortest positive return to s.
An earlier visit to the same raw endpoint does not suppress this
first positive return.

Adjacent sorted positive occurrences with equal A are grouped.
The target side groups equal B in the same way. This is a sufficient
test and can split equal neighborhoods. Each ordered class pair
represents disjoint occurrence positions and has the same shortest
interior chain for all its members. The sum over hits is exactly
Σ mass(left block) × mass(right block). Weight sums per block fit
u128 on a 64-bit host since both number of elements and each weight
are at most 2⁶⁴−1. Products and additions are checked only on positive
cells. A failed request returns no partial count or proof.

## Enumerating the transpose

The [reverse reader](../../reach/ordered/neighbors.rs) intersects
the increasing physical subject IDs of U(h) with the contiguous,
increasing p-object subsequence. Both sides can jump by lower bound.
On equality at label t it finds all physical receiver intervals
covering t. Their posting ranges map to every predecessor rule g.
The bridge ID is the matched subject. Enumerating complete active
rows in either direction before advancing a FIFO is essential.

A group covering both the previous match and t was already visited.
Groups active at the previous match can disappear at their ends, but
disappearance cannot introduce a predecessor. Hence it is safe to
skip to the next logical receiver start strictly after each match.
At that next match only groups opening after the previous match need
to be emitted. The folded directory yields logical pieces in
start order, so the binary search uses the logical interval start.
For implicit singleton receivers the next label suffices. For periodic
subject runs only actual progression members participate. The
forward and reverse engines therefore produce the same live-head
support and the same first meeting IDs for each transition. Repeated
offers of a head beyond its first bridge have no effect.

## Why the stopping test works

The following statements hold after seeding and after every complete
head expansion, including across requests against other roots.

1. For a given FIFO each discovered head stores its exact minimum
   transition distance from its seed set in that orientation. If
   requested, it stores the predecessor head and a valid raw bridge
   at the first discovery. Queue order has nondecreasing depth.
   This follows by textbook multi-source BFS induction. No search
   changes the seed set, edges, decisions or queue of an unrelated root.
2. If the next unexpanded depths are f and r, all heads reachable
   within those respective radii have been discovered. Expanding
   every previous depth suffices, even while the current layer is
   partly consumed. Every path with ℓ ≤ f+r transitions has at least
   one joint discovery. Choose the head after min(ℓ,f) transitions.
   Its remaining suffix has length at most r.
3. Each class pair starts by checking already discovered contacts.
   Probe the shorter queue in the other orientation's index. After
   a candidate cost b, a suffix at depths strictly above b cannot
   improve or tie. Zero is final. Probe every fresh arrival during
   subsequent expansions against the other discovered set. Arrivals
   on both halves of one round meet on the second probe. These rules
   preserve the minimum sum b of both depths over joint discoveries
   at the start and after each round. The fields for the two queue
   positions remain valid for the entire request.
4. A finite b is realizable by concatenating the recorded traces.
   If b ≤ f+r+1, any strictly shorter path has length at most f+r,
   so its joint discovery would contradict the minimality of b.
   If one FIFO is exhausted, it already contains every reachable
   head in its orientation. Intersection with the opposite seed
   set certifies the optimum, including a negative when none exists.
   This includes empty seed sets. With one active direction the other
   depth remains zero until success or exhaustion.

Thus reuse is safe after a previous direct hit, earlier termination,
unequal progress, or exhaustion. Ties choose the least head among
known minimum-cost contacts. The result is deterministic for a fixed
input, policy and physical layout. Equal distances need not yield
identical chains under different schedules. The paired unit is one
whole head expansion on each side. Its costs are not ordered literal
edge-prefix costs, and the corresponding competitive bounds do not
follow from this proof.

### First-contact failure

Let each number be a distinct singleton owner head. Use p-edges
0→2, 0→4, 2→6, 6→8, 8→12, 4→10, 10→12 and 12→14. Insert irrelevant
triples on odd subjects to prevent consecutive owner sharing. From
0 to 14 the forward seed is 0 and the reverse seed is 12. The first
round places 2,4 and 8,10 into the two queues. Expanding 2 and 8
gives a common head 6, corresponding to **five** physical edges.
The remaining depths are both one. The candidate cost is four
transitions, exceeding the stopping threshold of three. The next
round reveals 0→4→10→12→14, the true four-edge answer.

## Costs, limits and comparison to prior work

For H heads, S subjects, D distinct labels and R receiver groups,
use the packed navigation costs for this particular F image. A point
at a physical subject probes its covering intervals. A nontrivial
forward jump searches for the next support change. On reverse
expansion h, let u be the size of U(h), d the predicate vocabulary,
m the number of rank comparisons in the outer loop, z the matched
labels, and k the offered predecessor postings. Each outer step
advances at least one rank, hence m ≤ u+d. A safe time bound is
O(m log(2+u+d)) rank comparisons plus the z covering queries, up to
z log(2+R) logical receiver-start probes and k inverse owner lookups.
A covering query can inspect many nested or crossing intervals and
several groups can own the same label. Folded interval lookup and
inverse incidence can require several packed column reads. The
measured index reads include all such charges.

For positive endpoint occurrence widths a,b, sorting costs
O(a log(2+a)+b log(2+b)) plus sorting the head signatures of
distinct IDs. Let x,y be the numbers of classes after grouping.
At most H(x+y) heads can be expanded. The number of contacts includes
up to xy scans of the shorter queue of each pair, potentially Hxy
lookups, plus at most H(x+y) fresh insertion checks. A passive sorted
seed array uses binary search. The first expansion builds a paged
head-to-queue index for that cursor. Its lookups are constant time.
No asymptotic gain is claimed over one-way search. A separate count
of logical contact probes avoids confusing these probes with packed
index accesses.

A started index requests 24 ceil(H/16,384) bytes of top descriptors,
3,072 bytes for each touched group of 16,384 heads, and 1,024 bytes
for each touched page of 128 heads, on the tested 64-bit target.
One queue element costs 16 bytes and optionally a 16-byte parent
step. The proof may retain even steps irrelevant to the final hits.
If each class touches much of the graph the search can require more
memory than a single shared frontier. The limit covers requested
dynamic vector capacities and retired growth capacities, including
the retained proof, with fail-closed allocation accounting. It
excludes caller inputs, stack, allocator overhead, the immutable
relation, the external path buffer and process/runtime costs. It
does not recover from an OS allocation abort.

The scalar result contains a u128 word. It uses the same shortest
schedule to isolate witness costs, with immediate exits for an empty
positive input or absent predicate. The richer call retains sorted
occurrences and the proof rectangles. Its row iterator scans the
target strips in source-major order, reusing one trace for each
ordered rectangle. Reporting all positive pairs can require ab
chains. A path of k edges reads k−1 interior bridge steps plus two
root sentinel checks. It writes 8(k+1) raw output bytes before text
formatting, walking and reversing the forward trace in place. This
output is charged separately. The caller can request individual
chains without materializing all pairs.

Feder and Motwani already establish compressed shortest paths via a
bipartite clique partition in [section 4.1](https://web.eecs.umich.edu/~pettie/matching/Feder-Motwani-clique-partitions-graph-compression.pdf).
Cerf et al. distinguish approximate early contact from exact
vertex-balanced bidirectional BFS in [their search analysis](https://arxiv.org/pdf/2410.22186#page=9).
There is no priority claim here for compressed BFS or the correction
after a first contact. The system question is whether direct traversal
of both orientations of one stored RDF grammar, with its physical
bridge jumps and persistent partially expanded endpoint classes,
can return weighted ordered rectangles at a useful measured cost.

## Validation

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --test study/replay.rs -o "$OUT/test"
"$OUT/test" --test-threads=1
```

The [targeted tests](../../reach/ordered/paired/tests.rs) include
all 512 directed three-vertex graphs, sparse position-page boundaries,
a long positive cycle, the first-contact counterexample, checked
overflow and retry on exact admission boundaries. They compare every
reported chain against original triples and a physical BFS. Other
fixtures independently compare all live head pairs in both orientations,
including first bridge IDs on folded, strided and overlapping layouts.
A 26×26 weighted occurrence product over one complete block needs one
rectangle and no head expansion.
