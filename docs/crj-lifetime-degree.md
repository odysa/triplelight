# Peak complexity changes at three partners per endpoint

Consider a known sparse support whose mutual first pairs form a
perfect matching. In each row and column, requests must run in
increasing partner order. Each matching cell purchases one retained
arrival on each endpoint. Other cells purchase nothing. The peak
is billed after purchases and **before** refunds on the same cell.
Each endpoint is refunded at its final request. The objective is
the smallest attainable peak over all legal schedules.

For exactly this ledger we obtain the following boundary.

| Maximum number of partners | Complexity |
| --- | --- |
| Two on both sides | Linear time, optimum at most three |
| Two on either one side alone | Polynomial time by the [forest algorithm](crj-lifetime-typical.md) |
| Three on both sides | NP-complete to decide a given threshold |

The lower bound holds for all-positive inputs of one fixed path
query with one binding per real demand. In particular it holds for
ordinary retained paired breadth-first search under the specified
order rule, even with distinct roots and only one reached literal
per root. It concerns how to schedule that execution model.
A different plan may recognize the common witness and bypass this
entire retained-table computation.

```mermaid
flowchart LR
    subgraph Before
        S[Two orders per type] --> L[Open from first removal through second]
    end
    subgraph After
        M[One paid pair per type] --> A[Real row held to left exit]
        M --> B[Real column held to right exit]
        P[Ordered paths with private openings] --> A
        P --> B
    end
```

## At most two partners

Contract matching cells into vertices indexed by their row. For any
other cell `(i,j)` draw an arc from `i` to the row `u` matched to
`j`. Its destination is strictly smaller, because `(u,j)` is first
in that column. At degree two every vertex has at most one incoming
and one outgoing arc. These are disjoint directed paths, with
isolated vertices allowed. A cycle cannot occur.

Process each component separately from its source, purchasing one
matching cell at a time. Immediately serve the extra request between
the new pair and the preceding one. Only a single endpoint can
remain live before a purchase. If any extra request exists, at the
second of the two purchases it links, the earlier endpoint needed
by the request still occupies one unit. Thus the exact peak is
three with any extra request, two with only isolated pairs and zero
on the empty support. Following paths from their sources visits
each request once after a linear validation pass on the ordered
partner lists.

## The reduction for three partners

Take a nonempty simple graph `G` with `n` vertices and `m` edges.
Write `w(π)` for the largest number of earlier vertices with an
unseen neighbor at any prefix of permutation `π`. Its minimum
`vs(G)` is the Vertex Separation optimum, NP-hard to compute even
for planar subcubic graphs by
[Monien and Sudborough](https://www.sciencedirect.com/science/article/pii/030439758890028X).

Use the [two-shore construction](crj-lifetime-channels.md) with a
different multiplicity. Each of the `d=2m+n` ordered pairs
`(v,u)`, comprising both edge directions and all self-pairs, now
uses **one** channel `h` with three distinct symbols. Replace
every symbol, including each primary, by an ordered block of `B`
distinct types, using the same internal order on its two lines.
The parameters are

```text
C = 2(n+d)      total number of lines
B = C+5         types per block
M = B(n+3d)     number of types
```

| Shore | Line | Blocks in order |
| --- | --- | --- |
| Left | `I_v` | `P_v` followed by all its outgoing `X_h` |
| Right | `U_h` | `X_h, Z_h` |
| Left | `V_h` | `Z_h, Y_h` |
| Right | `O_u` | all its incoming `Y_h` followed by `P_u` |

Block orders among channels at each vertex are fixed arbitrarily.
Each type occurs exactly once per shore.

### Building the demanded positions

Each left occurrence gives one data row, and each right occurrence
one data column. Put one purchasing request between the two
occurrences of each type. To implement a left line with data rows
`r₁,…,r_s`, add private dummy columns `a₀,…,a_s` and the two
requests `(r_i,a_{i−1})`, `(r_i,a_i)` for each `i=1,…,s`.
Call them the entry and exit of that occurrence. Mirror this on
every right line with dummy rows. Give each dummy its own new
singleton on the opposite axis and one purchasing request with it.

Order each axis by placing singletons first, then data, then
dummies. Within the data and within the dummies concatenate their
respective lines in any fixed order, preserving the local orders
of occurrences and dummy indices. All purchases are mutual firsts.
Inside each line every entry precedes its exit, and each nonfinal
exit precedes the next entry on their shared dummy. Thus touches,
defined as **entries**, occur in strict line order no matter when
the purchases or exits happen.

There are `M+C/2` dummies per axis and just as many singletons.
Consequently there are `3M+C` endpoints per axis, `3M+C`
purchasing requests and `7M+C` requests in total. Every degree is
at most three, and after deleting all purchases the remaining
support is a disjoint union of paths and isolated vertices.
Even after contracting purchases and orienting the remaining arcs
as above, each directed path has length at most two. Dummies
paired with singleton columns are sources and dummies paired
with singleton rows are sinks. The entire construction has size
`O((n+m)²)`.

### Unavoidable live endpoints

For any legal execution, order vertices by the last entry of
their `P_v` block on `I_v`. Look immediately after that entry
for a vertex `v`, writing `S` for the set of earlier vertices.
Consider each earlier vertex `u` having a neighbor `a` outside
`S` and also `u=v` with `a=v`. No `X` entry of the selected
channel `h=(a,u)` on `I_a` has occurred yet. This holds at the
exact cut even for `a=v`.

* If `O_u` has not touched its entire `Y_h` block, no primary
  entry there has happened. The sender `I_u` has touched all
  `B` primary types. The corresponding `B` right endpoints
  were purchased and cannot have exited.
* Otherwise, if `U_h` has touched its full `X_h` block, all
  `B` left `X_h` endpoints are pending. If it has not, then
  `U_h` has no `Z_h` entry yet. If `V_h` has completed the
  `Z_h` entries, all `B` right `Z_h` endpoints are pending.
  Otherwise `V_h` has no `Y_h` entry yet, so the receiver's
  `Y_h` touches leave all `B` left `Y_h` endpoints pending.

All these endpoints are distinct by receiver. Purchases made early
cannot delete a pending unit because that requires its exit. Taking
the largest frontier over the extracted permutation gives a lower
bound `B(w(π)+1)`, even after all refunds at the cut.

### Constructive upper bound with trial purchases

Given a vertex order, use the following order of individual line
occurrences.

1. At `v` take the `P_v` block on `I_v`, then send on each
   outgoing channel in line order. Send each `X` type consecutively
   on `I` and `U`, then each `Z` type consecutively on `U` and
   `V`.
2. Drain all still pending `O_u` whose closed neighborhoods have
   been processed. In receiver order take each `Y` type on `V`
   then `O` consecutively. Finally take the primary block on `O`.

The self-pairs ensure each receiver drains after its sender. Serve
a line occurrence by first buying its data pair if still unopened,
then performing its entry and exit. Immediately before each dummy
is first needed, buy its private pair. All prerequisites are
satisfied by construction.

Before each vertex the only pending data endpoints are `B`
primary endpoints per frontier vertex. A new primary block
increases this baseline by at most `B`. Each channel type is
served on both lines consecutively, so at any trial there are at
most `B(w(π)+1)+2` live data endpoints. The two extra units
cover a purchase before the first exit, including when the entire
new primary block is already pending. Draining receivers only
decreases primary occupancy.

Between dummy purchases each line holds at most one boundary
dummy. In particular serving an entry clears its preceding dummy
before the following one needs to be purchased. A dummy purchase
may transiently add both the dummy and its private singleton,
so even a trial takes at most `C+2` such units. The peak is
therefore at most

```text
B(w(π)+1) + C + 4 = B(w(π)+2) − 1.
```

Together the bounds imply `floor(OPT/B) = vs(G)+1`. Thus a
Vertex Separation threshold `k` maps exactly to
`B(k+2)−1`. A full list of request positions is a certificate
whose orders and trial peak admit polynomial verification.

## Transfer to a fixed RDF query

Use the [mutual-first traversal](crj-lifetime-gate.md) with this
support. For every demanded pair give one fresh private middle
node to the two ordinary joins. The path predicate links every
source to the common least-ID hub and the hub to every target.
Each source also has one later private successor, and every target
one later private predecessor, preserving distinct root roles.
All role representatives on each side keep the displayed order.

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> ?w .
  ?w <urn:b> ?t .
  ?s <urn:p>+ ?t .
}
```

Under the paired policy, a mutual first demand opens two untouched
tapes, immediately reaching the hub on both. Every subsequent
request is already positive at its two retained prefixes. Hence the
sparse model's payments and final refunds are exact under this
query. No transient bytes, planning costs or wall time are
identified with the retained arrival count.

## Checks

The [generator and path algorithm](../bench/vldb/crj/rectangle_proof/lifetime_degree.py)
feed an [independent price replay](../bench/vldb/crj/rectangle_proof/lifetime_degree_checks.py).
The [receipt](../bench/results/crj-rectangle-proof/lifetime-degree.json)
includes exhaustive checks of all 151 nonempty degree-two supports
with mutual first matching through four endpoints per axis against
the full ideal oracle. All 75 labeled source graphs through four
vertices are expanded. Their 1,589 constructive schedules obey the
bounds, and the checks also extract permutations from 225 other
orders, including seeded random choices among all currently
enabled cells.

Paired breadth-first replay on the complete source graphs of one
through three vertices checks all six role projections. The
four-vertex clique uses the raw role policy. Its expansion has
7,060 endpoints per axis, 16,420 requested true pairs and 14,120
paid events. The constructive order peaks at 200 and the row
sweep at 2,362, with identical histories for each purchasing cell.
Here `B=45` and the proof locates the optimum between 180 and 224.
The constructive execution narrows the upper endpoint to 200.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_degree_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-degree.json -
```
