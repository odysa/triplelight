# What separate incoming and outgoing classes buy

[Prefix transport](role-prefixes.md) compares a grouped search with
a term-by-term search. There is an intermediate alternative. Group
terms only if **both** their incoming and outgoing predicate-tagged
neighborhoods agree. One directory then suffices, but some searches
repeat work whose future depends on just one direction. This note
compares those choices on exactly the same endpoint packets. It
also checks the event counts of a physical reader independently.

```mermaid
flowchart LR
  subgraph before["Before · joint classes"]
    X[ID x] --> J[Both neighborhoods]
    J --> A[Forward cursor]
    J --> B[Reverse cursor]
  end
  subgraph after["After · separate roles"]
    Y[ID x] --> S[Successor fiber]
    Y --> O[Predecessor fiber]
    S --> C[Shared forward cursor]
    O --> D[Shared reverse cursor]
    C --> E[Keep ordered actual IDs at meetings]
    D --> E
  end
```

## A comparison for every refinement

Let $P$ be a pair of partitions, one per direction. Within each
part the corresponding predicate-tagged neighbors are identical,
including the original opposite term IDs. Let $Q$ be any coarsening
that still has this property in both directions. Use one common
ascending ID order. Keep the same rule in both searches, either
direct or unrestricted literal meetings. Keep the same filtered
list policy, one of Group, Coalesced, Cells, Marks or Predicate
in [the six tapes](role-events.md#six-ordered-tapes). Determine
liveness from actual fibers, so it is constant within either
partition.

**Refinement lemma.** The minimum retained-prefix price under $Q$
is at most that under $P$. This holds also under any fixed live-event
capacity with arbitrary offline evictions. It applies to moving from
joint classes to separate exact roles. A missing role is one empty
class under both choices even if the term has occupied classes in
the other role.

*Proof.* At a fixed original list, a first occurrence under $Q$
is also first in its $P$ subclass, including when the relevant
class is a joint cell. Every coarser mark is thus present under
the finer filter. In traversing that list delete the extra fine
marks. A deleted step either has a dead continuation or an earlier
representative of its coarser continuation. Its coarser arrival
also occurred earlier. A later expansion of another fine class
within the same coarse class repeats an entire original list.
Erasing that expansion, including its end, is safe. Inducting in
FIFO order gives a monotone prefix map $\lambda$ from each fine
tape to its coarse tape. It has unit increments or stays put,
and its composition with the fine raw-prefix map is exactly the
coarse raw-prefix map.

Every direct certificate transfers to the coarser class. Exhaustion
still maps to exhaustion. For literal meetings lift each fine prefix
to any raw preimage. This is possible at every position because
the raw-prefix map is onto. Apply [the literal equivalence](role-masks.md#exact-equivalence-at-every-cut)
first from fine to raw and then from raw to coarse. The composition
just proved ensures the coarse cuts are precisely the images under
$\lambda$. Taking the maximum mapped depth per coarse root now
gives the [same retained and dynamic price inequalities](role-prefixes.md#offline-and-online-costs).
∎

The conclusion compares **minima**. The [three-pivot regression](role-prefixes.md)
also separates joint and independent classes. Every active joint
class there is a singleton. In the coarser representation $x$ and
$t$ share an incoming class. The tested outgoing lists retain their
first $b$ and first arrival at the class of $t$. All prices in the
regression concern initial lists. Skipping a dead continuation
changes none of these deciding depths. Hence the two minima are
$2k-1$ and $2k-2$, while the paired prices change from $2k$ to
$4k-6$. The [tests](test_role_prices.py) check both cell and role
marks with all three liveness policies through $k=256$.

## Selecting all YAGO path predicates

Start with the [five registered panels](role-events.md). Their two
YAGO inputs use the first predicate by SPO order, which happens
to be RDF type. To see whether the conclusion transfers to larger
neighborhoods, take **every** IRI carrying `+` or `*` in the
[compact](../../bench/results/system-yago-v1/compact/queries.json)
and [expanded](../../bench/results/system-yago-v1/expanded/queries.json)
YAGO v1 suites. The four predicates are label, location, neighbors
and subclass. Reuse the 17-by-17 weighted sampling rule separately
on each predicate and each view. The [eight packets](../../bench/results/role-prefix-yago/registry)
contain exact integer term IDs and minimum positive distances.
These are derived workloads. They do not execute the original
SPARQL filters, variable bindings, inverse directions or star
diagonals.

The [selection audit](role_yago.py) checks both graph hashes, both
query manifests and the multiset of predicate counts. On a fixed
graph a predicate occurring in a unique number of triples has an
unambiguous ID under dictionary renaming. All ten view–predicate
combinations, including RDF type, pass this test. Matching counts
alone could not establish that two unknown inputs were the same
graph. The graph hashes and the [registered sorted exports](../../bench/vldb/unified/radical/results/spans/registry/README.md#input-sha-256-values)
identify the inputs. The audit then reruns the reverse oracle and
requires byte-identical packets.

The [manifest](../../bench/results/role-prefix-yago/predicates.json)
also records actual subject and object counts, and both maximum
degrees. Reporting just the edge count would hide the difference
between a predicate with a few large lists and one with many short
lists.

| View and predicate | Edges | Max F / R | Positive pairs / mass | Raw | Joint Marks | Role Marks | Role Predicate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Compact type | 10,896 | 13 / 558 | 42 / 222 | 127 / 254 | 121 / 242 | 119 / 238 | 85 / 170 |
| Compact label | 22,392 | 4 / 865 | 21 / 104 | 118 / 236 | 33 / 66 | 33 / 66 | 33 / 66 |
| Compact subClassOf | 166,360 | 15 / 3,814 | 26 / 125 | 348 / 696 | 348 / 696 | 322 / 644 | 306 / 612 |
| Compact location | 6,981 | 31 / 646 | 25 / 144 | 91 / 182 | 57 / 114 | 57 / 114 | 56 / 112 |
| Compact neighbors | 9,748 | 27 / 18 | 22 / 101 | 209 / 418 | 196 / 392 | 172 / 344 | 169 / 338 |
| Expanded type | 10,896 | 13 / 558 | 42 / 222 | 127 / 254 | 121 / 242 | 119 / 238 | 85 / 170 |
| Expanded label | 361,199 | 336 / 865 | 19 / 94 | 48 / 96 | 32 / 64 | 32 / 64 | 32 / 64 |
| Expanded subClassOf | 166,360 | 15 / 3,814 | 26 / 125 | 348 / 696 | 348 / 696 | 322 / 644 | 306 / 612 |
| Expanded location | 6,981 | 31 / 646 | 25 / 144 | 91 / 182 | 57 / 114 | 57 / 114 | 56 / 112 |
| Expanded neighbors | 9,748 | 27 / 18 | 22 / 101 | 209 / 418 | 196 / 392 | 172 / 344 | 169 / 338 |

The final four columns give **minimum / paired** events with
literal meetings available. The role arm uses separate classes.
The joint arm refines each active class by its opposite role.
All ten panels have the same minimum and paired costs when
**direct** proofs alone are allowed in the role arm, mode for
mode. For example, the role Marks schedule uses three meeting
proofs for subclass but spends 644 events with either rule.
A useful meeting on a single pair need not reduce total work.

Expanded label illustrates the need to retain both directions
as controls. In Raw it costs 2,252 events to answer only forward,
48 only backward and 96 paired. With role Marks those figures are
32, 34 and 64. The largest outgoing list has 336 entries, yet
the best direction changes after grouping. The much smaller
compact label array has an outgoing maximum of four and a paired
Raw price of 236. The samples on the two views have different
positive pairs. These results do not isolate a causal effect of
fanout.

Across all 13 panels, role Marks strictly reduces the optimum
with meetings under joint Marks on nine and ties on four. The
paired schedule improves on eight and ties on five. For 10M,
30,156 becomes 30,093 in the optimum but both schedules use
49,602 events. There is no measured paired regression on these
packets. The example above rules out assuming that in general.

## Physical cross-check

The [v1 replay](role_native.py) takes the independent staircases
and predicts seven fields for each completed run. They are
forward and reverse events, starts per orientation, number of
class pairs, number of rounds, pairs settled without buying
another event, decisions by literal meetings, and free diagonal
weight. The last quantity is zero for positive closure. The
implementation opens the forward cursor first in a paired policy.
If its existing depth certifies the pair, the reverse cursor may
never be opened. It gives direct proofs precedence over meetings.
The replay follows these conventions, including the shorter final
round of Early. It then checks the packet hash, exact weighted
request, schedule, physical counter values and final mass.

Five packets × two images × five modes × five policies give
250 attempts. The five modes here stop at Marks. Predicate
is a further logical control. All 240 completions agreed on the
seven fields and weighted mass, including 120 separate-role and
120 joint runs. The other ten were the five Reverse schedules
per image on 10M. They refused under a 4,194,304-record limit
without returning an answer. No comparison treats partial counters
as proof of a completion. This record budget cannot be interpreted
as bytes. The [check receipt](../../bench/results/role-prefix-panels/native-v1.json)
binds each arm's packet, binary and image hashes to the counters
checked on its completed slots. The event verifier does not
certify individual physical reads, peak memory or latency.
The [G6 exposure study](role-exposure.md) adds a separate
calculation for dynamic records and the cost of prefetching
aliases, with synthetic checks at the admission boundary.

## Replay

The four tables cover [five separate-role](../../bench/results/role-prefix-panels/prices.json),
[five joint](../../bench/results/role-prefix-panels/joint-prices.json),
[eight further separate-role](../../bench/results/role-prefix-yago/prices.json)
and [eight further joint](../../bench/results/role-prefix-yago/joint-prices.json)
panels. Each arm and panel has six filters and two proof rules.
All 312 minima have [prefix and packing certificates](role-events.md#why-the-minimum-can-be-checked-without-max-flow)
with 38,884 nonzero clause counts in total. The profiles store
only demands and deciding depths. They omit the RDF graph and
individual physical responses.

Verify the published tables without the graphs. Rust is required
for the small independent traversal tests. The term and role tests
compare 38,511 class-pair entries with the default grouping, plus
42,261 with the joint refinement. The 130 comparisons of verified
minima check both proof rules for the five non-Raw modes across
the 13 panels.

```sh
python3 -B -m docs.vldb.role_prices \
  | cmp - bench/results/role-prefix-panels/prices.json
python3 -B -m docs.vldb.role_prices --joint \
  | cmp - bench/results/role-prefix-panels/joint-prices.json
python3 -B -m docs.vldb.role_prices --yago \
  | cmp - bench/results/role-prefix-yago/prices.json
python3 -B -m docs.vldb.role_prices --yago --joint \
  | cmp - bench/results/role-prefix-yago/joint-prices.json
python3 -B -m unittest docs.vldb.test_role_prefixes docs.vldb.test_role_masks docs.vldb.test_role_prices
```

To reconstruct the eight added packets and audit their predicate
choice, supply the registered source directories and a writable
`OUT`. The standalone reverse executable below checks every
published packet byte for byte. Reconstruct each of the four
price tables by adding `--rebuild "$OUT/role-events" "$SOURCE"
--proofs "$OUT/new.json.gz"` before the pipe in its verification
command. The rebuild reads the source arrays, profiles both
orientations again and generates new bounds.

```sh
rustc --edition=2021 -D warnings -O docs/vldb/role_events.rs -o "$OUT/role-events"
rustc --edition=2021 -D warnings -O bench/vldb/unified/radical/study/fixtures/registry.rs -o "$OUT/registry"
python3 -B -m docs.vldb.role_yago "$SOURCE" "$OUT/registry" \
  | cmp - bench/results/role-prefix-yago/predicates.json
```

The machine replay additionally requires the original ten campaign
directories and their indexed per-attempt JSON receipts, named
`role-skew`, `joint-skew` and analogously for `compact`, `expanded`,
`citations` and `ontology`. The summary hashes alone do not
reconstruct those logs.

```sh
python3 -B -m docs.vldb.role_native "$G5" \
  | cmp - bench/results/role-prefix-panels/native-v1.json
```
