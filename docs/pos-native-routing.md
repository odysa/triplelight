# Routing a posting between native RDF orders

Can we use the ordinary POS and OSP files to answer a fixed
`?x P O` request with fewer cold payload bytes? The [WDBench
screen](../bench/results/wd-pair-scope/README.md) found no instances
of the original paired POS and OSP pattern. It found 1,394 mandatory
queries with at least one direct POS request. Here we study those
native alternatives without a stored cross-order map.

The [measurements](../bench/results/wd-native-routing/README.md)
show little room within the tested read contracts. The contribution
is a way to bound that room, including the cost of finite positional
reads, before building a runtime optimization.

```mermaid
flowchart LR
  subgraph Before
    P[Fixed predicate and object] --> N[Read corresponding POS list]
  end
  subgraph After
    D[Checked V5 directory fences] --> U[Whole prefix alternatives]
    D --> H[Subject interval overlaps]
    U --> C[Uncapped cut]
    U --> E[Bounded exact enumeration]
    H --> F[Four-state lower and upper bounds]
    H --> B[Exact call occupancies]
    B --> W[Assign one producer per matching row]
    I[Independent small payload reads] --> W
  end
```

## 1. What one purchase buys

Assume a fixed RDF set, two complete native orders of that same set,
and a resident directory giving every frame's last key, compressed
length and offset. Physical and logical order coincide within each
file. Use one cold accounting interval. A paid frame costs its full
compressed width. Each positional call costs $c \geq 0$ additional byte
equivalents and may contain consecutive whole frames in a single
file up to $C$ bytes. Every frame individually fits. Skipped frames
break a run. Buying an extra frame to bridge a gap is legal. No
purchased frame needs to be bought twice within this interval.

The [V5 reader](../crates/triplelight-storage/src/disk_index/reader.rs)
uses a 256 KiB read limit. We use that value as $C$, independent of
any runtime setting that could further reduce a particular read.
The objective excludes directory access, computation, checksums,
dictionary lookup, merging, decoding, downstream joins, early exits,
operating system cache state and any additional scratch memory.
It models a complete-list decision. A seeker with bound subjects
can have a different and much lower cost.

Filtering OSP by object and predicate produces the same subject IDs
in ascending order as filtering POS by predicate and object. Each
subject occurs once for that fixed pair. Reusing physical work across
logical occurrences still requires serving each occurrence with its
original bindings and multiplicity. Nothing here changes OPTIONAL
scope, path semantics, or the remaining query plan.

## 2. Whole lists, multiple requests

The mandatory probes are `?x P O` and any companion `?y ?q T`. For
the former take either the full matching POS interval or the full OSP
interval of object `O` and filter its predicate. For the latter always
take the full OSP object interval. The planner can merge overlapping
reads in each file. Intersections, path traversals and later bindings
are outside this accounting interval.

**Intervals.** For a tuple prefix, let $l$ be the first last-key fence
whose prefix is at least the target, and $u$ the first strictly above.
An absent fence has index $n$, the number of frames. The ordinary
candidate range is $[l,\min(u+1,n))$. The successor frame may continue
a prefix whose previous fence equalled the target. Its contents can
also prove absence. The trimmed sensitivity uses only frames actually
containing matches. It credits advance knowledge of boundary contents.
It therefore omits any payload read required solely to confirm absence.

**Uncapped cut.** Split each order into cells at all candidate interval
endpoints, retaining gap cells. A cell needed by any selected interval
must be read in full. An unneeded cell can be skipped or bought in
full to bridge its neighbors. A partial overread cannot improve this
uncapped objective. Introduce a vertex per cell, with source side
meaning skip for POS and buy for OSP. For POS, arcs from the source
charge each purchased width. An arc of capacity $c$ from the preceding
cell charges each start, treating the source as the initial predecessor.
For OSP reverse the arcs and swap the terminals.

For each request introduce a vertex $u$ on the source side exactly
when using OSP. Add hard arcs from every associated POS cell to $u$
and from $u$ to every corresponding OSP cell. A mandatory OSP cell
gets a hard arc from the source. A capacity one greater than the sum
of finite costs suffices. Any finite feasible purchase satisfies
the implications. Conversely each cut avoiding hard arcs buys one
complete alternative per request and pays precisely for widths and
starts. This is an application of a standard directed minimum cut.
The [solver](../bench/vldb/wdbench/paired_route.py) checks its value
against exhaustive uncapped assignments.

**Exact finite calls.** Identical OSP spans can be grouped. Once
bought, that span can answer all its predicates. Removing a now
unnecessary POS requirement cannot increase the optimum since all
its old frames remain legal padding. This also works for different
objects whose complete candidate ranges happen to coincide.

For a fixed assignment coalesce the mandatory intervals. Partition
the sorted union runs into groups. Buy the entire window from the
first through last run of each group. This suffices because every
paid component has a first and last required frame and all gaps
inside that component are bought. A contiguous window takes the
fewest calls by greedily reading the longest fitting prefix. Its
first call ends at least as far as any other first call. Trimming the
covered part from any remaining schedule and inducting proves the claim.
Minimize the partition price by trying each final group. A gap wider
than $c$ may always be cut. Removing it breaks at most one positional
call into two, saving more bytes than that one extra call costs.

At most four distinct mandatory keys occur in a query on this corpus.
The bounded solver enumerates every grouped alternative. The cut gives
a lower bound once calls are capped. Greedy grouped predictions need
not attain the optimum. For example, two 5-byte POS frames can instead
read two overlapping OSP intervals of lengths $1+5$ and $5+1$. At
$c=0$ each prediction favors POS, while the OSP union costs only 7.

## 3. Split a single list at subject boundaries

The second experiment admits mixing the two roles within **one**
`(P,O)` list. It prices different lists independently. It does not
combine this flexibility with the preceding multi-request optimization.

Fix $p,o$ and consider every possible positive 64-bit subject $s$.
Define monotone injections $A(s)=(p,o,s)$ and $B(s)=(o,s,p)$. For
each last-key fence $f$ of an order $R$, use the integer threshold

$$
h_R(f)=\max(\{0\}\cup\{s:R(s)\leq f\}).
$$

The candidate subjects of frame $i$ thus form
$(h_R(f_{i-1}),h_R(f_i)]$, with threshold zero before the first
frame. Repeated thresholds give empty intervals. In OSP, if the fence
is $(o,b,d)$, the threshold is $b-\mathbf{1}[d<p]$. This accounts
for an object and subject spanning several frames with different
predicates. The [implementation](../bench/vldb/wdbench/paired_cover.py)
uses integer endpoints, including the largest representable ID.

Require a purchase of at least one endpoint for **every** intersecting
POS and OSP interval pair. Each matching RDF row is in exactly one
such pair, so this suffices. Emit every matching bought POS row. While
reading selected OSP frames, suppress any matching subject whose POS
frame was bought. The POS threshold sequence identifies that owner
without a payload lookup. The two filtered streams can then be merged
in subject order. The ownership rule prevents double emission.

This contract can overstate the reads necessary for a particular
graph. Its hypothetical universe includes integers which cannot be
subjects. It ignores cardinality constraints, the possibility of
returning data from directory keys alone, adaptive discoveries and
shorter certificates from other indexes. **Optimality below is for
this conservative overlap cover.** It is not an information-theoretic
lower bound for an RDF query engine.

## 4. Streaming the overlap constraints

Within a role, intervals are disjoint and ordered. Start with the first
frame in each role and advance the one whose upper endpoint is smaller.
At a tie, advance POS first. The intervening comparison at that same
endpoint has empty overlap. Require at least one purchase whenever
the common upper endpoint increases. Each possible overlap is seen
once. Once either list ends no remaining frame is necessary. There
are at most $m+n-1$ nonempty pairs for $m,n>0$ candidate frames.

Without a cap retain two bits for the purchases of the two active
frames. Upon advancing one role, freely choose its new bit and charge
the new width when purchased, plus $c$ if its predecessor was skipped.
A start at the first frame is always charged. Discard both-skip
states at a nonempty overlap. For each of the four states keep the
cheapest history. Earlier decisions no longer affect feasibility or
future costs. This gives a linear-time lower bound, constant space
for its value and linear traceback space.

For an upper bound first stripe the full span of each role into greedy
capped reads, even where the eventual mask skips some frames. Charge
a fresh call when a purchase crosses a stripe boundary. The same
four-state calculation now gives a feasible schedule. Repacking both
its mask and the uncapped mask under the actual cap gives a second
upper bound by taking the cheaper of those two schedules.

## 5. Exact finite-cap frontier

Instead of purchase bits, keep occupancies $x=(x_A,x_B)$. Zero
means the active frame was skipped. A positive value records the
number of bytes already in that role's most recent greedy call.
Skipping resets to zero. Buying appends the width if it fits the
current positive call and otherwise starts a new call. The other
role is unchanged. For each identical occupancy pair keep the least
charged history. The greedy argument above proves exactness for each
fixed mask. The sweep retains exactly the information needed to test
future overlap constraints.

**Restart bound.** Let $P(x)$ be the cost already charged to a state
and $M(x)$ its positive coordinates. At a common sweep step, $x$ can
replace $y$ whenever

$$
M(x)\supseteq M(y),\qquad
P(x)+c\,|\{r:x_r>y_r>0\}|\leq P(y).
$$

Use the same remaining purchase bits. Feasibility follows from the
superset condition for the currently active frames. In one role, only
the initial continuation can differ. After a skip both occupancies
reset. If $y_r=0$, its first new purchase already pays for a start.
If $0<x_r\leq y_r$, every addition fitting the first call under $y$
also fits under $x$. Otherwise starting a fresh call for that first
continuation suffices, at extra cost at most $c$. These comparisons
construct feasible partitions. Greedy packing can only reduce their
call counts. Summing over both roles gives the inequality. The extra
restart can be necessary, for example with a cap of four, occupancy
four versus three and one remaining byte to buy.

The reference code merges identical states and applies this pruning
in increasing price order. With $K$ the largest retained frontier,
time is $O((m+n)K^2)$ and the scoring frontier occupies $O(K)$ space.
Recovering the explicit mask takes $O((m+n)K)$ additional space with
the stored traceback. The elementary bound $K\leq(C+1)^2$ is loose.
The implementation refuses a retained frontier above 16,384 to keep
its 16-bit parent records lossless. No measured input reaches that
guard. The proof assumes fixed call prices, positive widths, immutable
orders and no repeated purchases. Alignment-dependent prices, hidden
donor reads and a global cache shared by successive requests would
require more state.
