# Peak retained prefix events for fixed proof requests

What would it cost to replay an already known series of reachability
decisions for several consumers? This is an **offline reconstruction**
on the [measured role reader](../role-refinement.md). It does not
reorder a live paired search. The operation counts used to rebuild
the demands are the measured ones. The peak pressures below are
computed, with no timing or memory measurement.

```mermaid
flowchart LR
    subgraph Before
        A[Positive endpoint demand] --> B[Fixed paired schedule]
        B --> C[Measured event totals and scalar answer]
    end
    subgraph After
        B --> D[Reconstructed per-contact prefixes]
        C --> D
        D --> E[Immutable prefix blocks]
        E --> F[Two or three ordered request queues]
        F --> G[Clipped schedule and peak]
        F --> H[Independent full-grid price]
    end
```

## What a request means

Use all thirteen [endpoint packets](../role-events.md) with positive
reachability, separate incoming and outgoing roles, positional
iteration, no early half steps and the Meeting schedule. The
policies compared are Raw and Marks. Use the same sixteen sampled
edges and duplicated first occurrence as the earlier study.
Across the thirteen products each policy makes 3,184 distinct
class-pair decisions and sums to 4,289 weighted answer occurrences.
The [capture replay](../role_archive.py) verifies the archived
programs, worker plans, positive masses, logical work and all
refusals, including schedules outside this subset.

For each distinct root pair in source-major order, recover the
forward and reverse search lengths after its decision using the
verified [certificate stairs](../role_prices.py) and the
[lockstep replay](../role_native.py). Check the totals against
the corresponding physical receipt. The checkpoint model asks
for the **entire current prefix of each consulted cursor**,
omitting an unconsulted reverse cursor. The alternative called `shortest`
in the file asks for the sufficient corner minimizing $(a+b,a,b)$
among $(a,b)$ covered by those lengths. This is a local minimum of
the two requested prefix lengths, with ties favoring reverse
evidence. A corner may certify existence by contact, by one direct
arrival or absence by exhaustion. Neither shortest path length nor
minimum aggregate retention is implied.

Split each cursor at all positive depths requested from it. A block
is the interval between consecutive depths, starting at zero. Its
weight and refund equal the number of events in the interval.
Requesting a depth names every block up to that depth. A repeated
reference within one request is free. On the first request
materialize an object and hold it through the last request for
it. Count every simultaneous block **before** any last-use release.

This rule supports lazy reconstruction of contiguous prefixes. If
a later request needs to extend the cursor, it requires all its
earlier blocks too. They cannot have expired. The first release
of any block implies that no future request can require its
successors. The service may thus finish producing a cursor after
its greatest demanded depth. The model excludes indexing the
witnesses, the BFS queue, additional metadata, prerequisites for
recovering a path from its events and the schedule itself.

The original order and both alternatives use the *same* requests.
For $k=2,3$ put the entire source row of zero-based rank $s$ on
queue $s\bmod k$. Preserve the original order within a queue.
Serial serves queues consecutively by index. Interleaving may
change order across queues and may pause midway through a row.
No contact can change either of its demands. Consumer identities
for two and three queues are different, so neither optimum must
dominate the other.

## Results

Every row sums separate per-product peaks over **thirteen**
products. Total counts distinct requested events over whole
products, without refunds. Lower is the sum of the largest
single request in each product. Wins counts optima strictly
smaller than the row-major pressure. No comparison lost against
row-major or Serial, both of which are feasible interleavings.

| Plan | Evidence | Total | Lower | Row-major | Serial 2 | Opt 2 | Wins 2 | Serial 3 | Opt 3 | Wins 3 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw | Checkpoint | 653,028 | 122,205 | 282,786 | 290,122 | 273,975 | 6 | 323,366 | 274,372 | 6 |
| Marks | Checkpoint | 637,228 | 121,266 | 275,898 | 283,062 | 266,509 | 6 | 315,514 | 266,904 | 7 |
| Raw | Local corner | 617,397 | 111,378 | 244,071 | 255,267 | 240,890 | 6 | 282,645 | 238,985 | 4 |
| Marks | Local corner | 606,291 | 110,118 | 238,947 | 249,883 | 235,727 | 5 | 276,621 | 233,856 | 7 |

The citations product contributes 8,194 of the 8,994 saved events
for three-queue Marks checkpoints. Its independent lower bound
from the largest request is 115,710, far below the exact 242,751.
On the ontology, a hypothetical limit of 317 admits the exact
three-queue schedule but excludes row-major (412) and Serial (410).
Switching that product to local corners already takes row-major
down to 261. Optimizing its three queues saves nothing further.
These examples were chosen after inspecting the ledger.

## A large separation from row order

Take two sources, $n\ge2$ distinct targets and the complete directed
bipartite predicate from sources to targets. Number each shore in
queue order. Add a distinct self-loop per term under a second
predicate to distinguish the classes without providing any paths
under the first. There is no meeting between positive arrivals
since the shores are disjoint. In source-major order both cursors
advance once per pair. The two direct depths at cell $(i,j)$ are
$j$ forward and $i$ reverse, using one-based indices.

Use the local-corner model. The first row requests the first
reverse event of every column. The second requests only its first
forward event at column one, then the first **two** reverse events
at every later column. Row-major holds $n-1$ first reverse events
at the row boundary. The next request raises this to $n$. As
each new two-event request is served, its second event adds at
most one to the remaining first events. The peak is exactly $n$.

Two queues can alternate by column, first row then second row,
releasing each column immediately. Every request now fits in two
units and one request needs two. The ratio $n/2$ is unbounded.
The [graph checks](test_panel.py) reconstruct the witnesses
through $n=128$. This is a consequence of the **requested**
proof policy. The original online search still uses $4n$ events
and would be a different experiment.

## Validation

The [script](panel.py) obtains the exact price and a concrete word,
rejects a budget one below it and [executes](reference.py) the word
by explicitly maintaining membership counts. A second,
[full product](lattice.py) dynamic program uses no projection or
threshold. For consumed vector $x$, let $O(x)$ be weight ever
opened, $R(x)$ the sum of refunds due, and $B(x)$ the best peak.

$$B(0)=0,\qquad
 B(x)=\min_{i:x_i>0}\max\bigl(B(x-e_i),O(x)-R(x-e_i)\bigr).$$

The price of an edge restores every refund due *on* that edge,
including charges and refunds within the same request. Compute
never-opened weight by a suffix sum over vectors just before each
object's first use on each queue. An absent coordinate uses its full
queue length. Compute refunds by a prefix sum over last-use
vectors with zero for an absent coordinate. These arrays use
unsigned 64-bit totals under a checked input bound.

All 104 exact prices agree. Across those inputs the
[projected algorithm](README.md) has 320,132 tuples per pass,
versus 30,118,948 states of the full grids. The former also pays
for bisection, updating the trees over the hidden queue and
examining predecessor edges. Neither state count is a time ratio.
All paths, including ties and the losing three-queue choices,
are in the [result](../../../bench/results/role-prefix-panels/lifetime.json).

```sh
python3 -B -m unittest docs.vldb.lifetime.test_queues docs.vldb.lifetime.test_panel
python3 -B -m docs.vldb.lifetime.panel > lifetime.json
cmp lifetime.json bench/results/role-prefix-panels/lifetime.json
```
