# Preserving each read optimum while removing reciprocal RDF payloads

**Question.** Which payloads can an immutable store omit if every
request must retain its own least possible native-read cost?
The [preceding model](pos-reciprocal.md) fixed the primary access
path and fetched a descriptor even when its donor could have served
another lookup. Here one query may read a native frame once for
several purposes, choose an alternate source before touching the
primary payload, or scan the complete object posting.

This [study](../bench/results/system-yago-v10/README.md) gives
an offline physical-design algorithm and executable certificates.
A query engine would still need a directory, a planner and a reader.
The objective excludes third-order lookups, CPU, decoding, output
cost and cache interactions across requests.

```mermaid
flowchart LR
  subgraph Before
    A[Separate fixed requests] --> B[Primary descriptors]
    B --> C[Cold donor charge]
  end
  subgraph After
    P[Paired keys and verified alternatives] --> G[One local read cut]
    G --> R[Residual implications]
    R --> F[Projected constraints across requests]
    F --> S[Global storage cut]
    S --> X{Missing conditional map}
    X -->|Yes| T[Split on the map]
    T --> S
    X -->|No| V[Reconstruct and charge each native plan]
  end
```

## 1. Physical rules

Use two arrays A and B, here POS and OSP, over the same distinct
triples. The [two substitution audits](pos-reciprocal.md#model)
establish exactly which full frames can be reconstructed from one
or two consecutive frames in the opposite array. The eligible set
is fixed. For each eligible rank $i$ choose whether to omit its
payload ($d_i$) and whether to keep an alternate locator ($m_i$).
Omission implies a locator. A locator is also permitted beside a
native payload. An omitted rank requires all its donors to remain
native, even on requests that never use them. This invariant provides
a one-hop fallback for keys outside the optimization workload.

Each retained payload costs its measured inline bytes $b_i$.
A locator costs 22 bytes, the forward descriptor size. For the
indexed variant any order with a locator also pays 40 bytes per
256 logical ranks, rounded up to whole pages. One possible address
scheme uses a 32-byte presence bitmap and 8-byte prefix count per
page. A popcount gives the index in the dense locator array. Keep
these pages resident. Rank fences, term IDs and ordinary rank
directory widths are fixed, with a zero-length entry identifying
an omitted payload. Costs for file headers, alignment or a stronger
integrity format remain open. This is a size model for a hypothetical
layout.

Divide each native array into fixed stripes by greedily packing
whole frames under 256 KiB. Stripe boundaries are set on the original
widths and retained after omission. One request reads each purchased
native rank once. Adjacent purchases can share a call within a
stripe. A skipped logical rank breaks the run even if physical bytes
were removed. Charge native payload plus $c$ per call. Buying otherwise
unneeded native ranks to join calls is allowed. Every payload and
locator charge is nonnegative. These rules do not bound the total
intermediate memory required to combine the reads.

The optimizer knows the candidate geometry before charging reads.
This assumption may require offline hints. Discovering all these
options on a live query can itself require extra lookups.
A lookup that bypasses its own requested frame pays $h$ for its
locator. This includes a mapped shortcut from a retained rank.
A bypass requires every named native donor, subject to the
object clipping rule below. Ineligible ranks have no such shortcut.
When extracting the logical rows, assign each requested rank exactly
one producer. Shared physical reads do not duplicate solutions.

### Two bound lookups and the object alternative

The generated BGP fixes $s,p,o,t$ and has atoms `?x p o`,
`s ?q t` and `?x ?q ?v`. The first two lookups use the POS
$(p,o)$ and OSP $(t,s)$ intervals. The third uses the unchanged
SPO relation after each candidate $(x,q)$ is known. Only the
first two lookups are priced here.

The first can instead be evaluated by reading all native OSP frames
$W$ of object $o$ and filtering on $p$. A binary decision $U$ buys
that entire range. This waives every POS locator lookup, even for a
rank with no offer. For an eligible POS rank, if the alternate
locator names donors $D_i$, only $D_i\cap W$ is needed in this
query. Every matching row of that rank belongs to $D_i$ by the
verified substitution and to $W$ by its object value. Filter row
positions and keys after retrieval. This intersection is nonempty
for each requested eligible rank. A full wildcard therefore satisfies
all clipped donor requirements automatically. The OSP lookup still
has to return its own $(t,s)$ list, which can share any native ranks
already purchased. The independent and direct controls in the
[protocol](../bench/vldb/yago_routing/README.md) restrict these
choices.

## 2. A minimum cut for one read

Initially keep every payload and every locator. For each relevant
rank in a request let $k_i$ mean **skip** that native payload. For
role A an active bit lies on the source side of the cut. For B it
lies on the sink side. The wildcard is active on the source side.
Within B reverse all arc directions and swap terminals.

* Read cost $b_i(1-k_i)$ is a unary arc. Start of a run costs
  $c k_{i-1}(1-k_i)$, a directed arc. Use $k_{i-1}=1$ at the
  start of a stripe or after an unavailable gap.
* When skipping a required rank, every corresponding opposite
  donor must be read. A hard A-to-B arc prohibits both endpoints
  being skipped. A rank without an alternative must be read.
* The wildcard vertex implies native reads of all ranks in $W$.
  An ineligible required POS rank can be skipped only when $U=1$.
  An eligible POS bypass pays $h k_i(1-U)$ by one arc. With no
  wildcard the ordinary price is $h k_i$.
* Start with the required ranks and all possible donor and wildcard
  ranks. Add every same-stripe interior gap costing less than one
  call. A more expensive gap can always be dropped in favor of
  splitting. At equality this keeps at least one optimal extension
  of any feasible layout.

These terms give a cut of exactly the request price in both
directions. The capacity of a hard arc is one more than a feasible
all-native direct read. The cut includes every choice needed to
attain the minimum for this model.

## 3. Projecting the optimal choices

Let $R_q$ be the graph of positive residual capacities after solving
request $q$. Include reverse residual arcs. By the
[Picard–Queyranne characterization](https://doi.org/10.1007/BFb0120902),
a valid terminal partition is a minimum cut exactly when no residual
arc crosses from its source side to its sink side. Indeed, the
capacity above the flow value equals the total residual capacity
crossing that cut, including flow returned on reverse arcs.

Now connect local and global decisions. Omission implies a local skip
whenever the rank is present in the candidate read graph. Skipping a
requested rank using its locator requires a mapping. With no wildcard
these are the implications $d_i\Rightarrow k_i$ and
$k_i\Rightarrow m_i$ in role orientation.

**Projection lemma.** Keep both terminals as global vertices. Retain
a global arc $p\to v$ for each path from global input $p$ to global
output $v$ whose internal vertices are local. A fixed assignment of
global bits extends to a local minimum precisely when it respects
all these arcs.

Necessity follows by transitivity. For sufficiency, start with the
true global source-side vertices and close forward through the
connectors and residual arcs. Reaching any false global vertex would
contradict a retained path implication. Assign all reached locals
to the source side and the rest to the sink side. This is closed
and therefore optimal. Local vertices of distinct requests are
disjoint, so the projected systems can be intersected.

The all-native, fully mapped deployment attains every request's
minimum. Restricting a deployment can only remove choices. Thus
minimizing total read cost with **any strictly positive weights**
forces equality with the individual minimum on every request.
Changing relative frequencies while preserving support leaves
these feasible layouts unchanged. Removing a request or introducing shared cache state can
change this conclusion.

### Optional metadata under a wildcard

For a requested POS rank with a possible object fallback, omit the
ordinary mapping implication. Instead require

$$
k_i\Rightarrow (U\lor m_i).
$$

Fix all global bits. Each missing locator adds an edge $k_i\to U$
to that local residual system. Every such edge ends at the **same**
vertex, so a simple forbidden path traverses at most one. Alongside
the ordinary arcs, retain one conditional clause

$$
p\Rightarrow(v\lor m_i)
$$

for every local path $p\leadsto k_i\to U\leadsto v$ with only the
middle edge conditional. Include source and sink endpoints. A path
visiting another global vertex can be split at that vertex. The
preceding closure argument now applies under any assignment of the
global bits, proving necessity and sufficiency. Multiple independent
wildcard targets in one query would require a different argument.

## 4. Minimizing storage on the read floor

Use the same two polarities for omission and mapping bits. Retaining
a payload costs $b_i(1-d_i)$, a stored mapping costs $22m_i$.
Every mapped rank implies its role's directory activation with the
fixed page cost. Omission implies a stored map, and conflicts between
two omitted ranks have the same hard A-to-B arcs as in the
[reciprocal model](pos-reciprocal.md#exclusion-and-a-two-color-cut).
Add the projected hard implications. With no conditional clauses
one minimum cut solves the storage problem. Summing all possible
finite payments and adding one is sufficient for hard capacity.

With conditional clauses, relax any whose locator is still undecided.
If the resulting layout violates one, branch on the locator. When
present the clauses for that locator are satisfied. When absent
they become ordinary implications. Prune infeasible branches and
bounds no better than the best feasible saving. This gives exact
selection upon closure, with at most $2^{m+1}-1$ storage cuts for $m$
distinct disputed locators. The replay refuses a still-open search
after its stated budget. There is no claim of polynomial-time
search over conditionals.

### Why the condition matters

The [two-rank test](../bench/vldb/yago_routing/test_routing.py)
uses identity offers, widths $(90,30)$ and $(30,86)$, call price
64 and locator price 86. A standalone A0 request costs 154 and
requires native A0. The other request needs A0 and B0 and may
scan both B ranks. Its optimum 180 is attained by either native B0
plus the A0 locator, or both native B ranks in one call.

Omitting B1 therefore requires the A0 locator. Keeping B1 permits
that locator to be absent. The respective source-side assignments
are both feasible, but their intersection omits B1 and lacks the
A0 locator. Closed sets of ordinary implications, even after
eliminating auxiliary vertices, are closed under intersection.
This witness precludes representing every feasible assignment by
ordinary cut closure in these variables.

Before directory charges the relaxed saving is 64. Two child cuts
give 8 and 42. The optimum omits B1 and buys the A0 locator.
Charging both 40-byte directory pages leaves the all-inline image
best. The [exhaustive checker](../bench/vldb/yago_routing/route_exhaust.py)
retains this reversal.

## 5. Scope and implementation

At any point projection needs one local flow, the accumulated global
constraints and the input workload. The straightforward elimination
visits a residual graph for each unfixed input and can emit many
implications. The implementation deduplicates them. The second pass
reconstructs all native reads from the chosen global layout and
checks their full charges. A sum of local graph sizes describes
work, while peak local and final global sizes describe separate
graphs. Neither count is process memory.

The prior [materialized-view selection literature](https://arxiv.org/abs/cs/0003006)
already treats shared physical alternatives across queries. Minimum
cut, residual closure and Boolean variable elimination are standard.
The specific result here combines one-hop reciprocal frame constraints,
paid routing metadata, native contiguous reads and a shared object-scan
waiver on the pointwise optimum. We make no priority claim for the
underlying cut constructions or general guarantees for unrestricted
RDF physical design.
