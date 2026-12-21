# What early cycle proofs cost in a reachability join

On ten WDBench batches and 17 worker configurations, **170 of 170**
embedded results agree with the independent HDT answers. At width four
one collective proof resolved three negative demands on `c2rpqs/143`.
The query finished with 24 **more** cursor events. Every event skipped
on the four participating roles was needed by a later demand.

A cursor event is a delivered edge or exhausted adjacency list. A
physical adjacency read may serve several deliveries. Counts and
equivalence here come from a frozen local worker. They do not establish
GCP latency, throughput or performance on the entire suite.

## A sufficient test for a group of negative answers

A live dependency from pair P to pair Q records a path contact. A
positive Q suffices to prove P. Mutual implication therefore gives
equal truth values within a strongly connected component. One final
answer can settle its class, including when its sign is negative.

To make a decision *without* a final answer, demand more evidence.
Every member must have its own complete conditional cut. The cut must
reduce any positive witness to a strictly shorter positive witness
at an unresolved neighbor or contradict a settled false answer.
If all unresolved neighbors remain in the component, the shortest
positive path across its members could have no such neighbor. Hence
the entire component is false. A missing exit, an unfinished adjacency
scan or equality alone is insufficient.

```mermaid
flowchart LR
  subgraph Before
    S[First live sink] --> A[Advance each offered role]
    A --> Q[Recheck one demand]
  end
  subgraph After
    D[First live sink] --> F{Every member has a closed cut}
    F -->|Yes| E[Exclude the component]
    F -->|No| U[Retain verified implications]
    U --> V[Advance under the selected budget]
    V --> T[Transfer a final answer to its class]
  end
```

The implementation uses the existing dependency search. It keeps
only encountered classes, unions by size and splices the member rings.
It never inserts a guessed sign. These rules apply to the current
bounded path operator and to a single immutable snapshot.

## Controlled differences

All signs, full worker counters and rerun commands appear in the
[proof and methods](crj-posting-oracle.md#sign-equivalence-and-simultaneous-exclusion).
The worker commit is
[58e8aa9a](https://github.com/odysa/triplelight/commit/58e8aa9a49cecc5c8e2157014d5375e004054af2).
The ten batches form a selected cohort. One expanded answer has
709,993 rows. A limit increase changes which results are observable.

| Width four, ten batches | Deliveries | Change from its control |
| --- | ---: | ---: |
| Ordinary sink | 541,232 | 0 |
| Transfer only | 541,232 | 0 |
| Simultaneous exclusion only | 541,256 | +24 |
| Both | 541,256 | +24 |
| Fixed representative | 541,456 | +224 |
| Budgeted representative | 541,346 | +114 |
| Four units per read and one per delivery, control | 490,869 | 0 |
| Same price with both rules | 490,922 | +53 |

The [intervention](crj-posting-oracle.md#why-the-early-negative-increases-work-on-query-143)
holds the graph and encounter order fixed. One unpriced collective
proof bypassed 51 rounds, or 204 events. All four affected roles
caught up after 369,411 further deliveries. Altered progress elsewhere
added 107 and avoided 83. At the mixed price, nine more reads and
53 more deliveries cost 89 additional units. A seven-vertex example
reproduces increased work without the large graph. The two intermediate
priced treatments use a simulator. Their forecasts stay separate from
measured worker runs.

## Limits of the result

A permanent representative can miss a cheap exit at another member
for arbitrarily long. The [reserve proof](crj-posting-oracle.md#why-advancing-a-single-representative-needs-a-budget)
bounds deliveries against a **chronological** optimum by paying for
extra rounds from savings on earlier full offers. A stronger offline
planner can use implications through retired demands. The chronological
bound does not carry over. The [escape-row experiment](crj-posting-oracle.md#paying-for-implications-through-earlier-answers)
tests a reference scheduler under stronger proof rules. It checks
6,720 schedules and 25,240 maximal vectors independently.

The experimental `TL_CRJ=cycle-` policies stay off by default.
Contraction, component search and shortest-witness reasoning have
established precedents. The question investigated here is how their
certificates change the remaining prefix work and its appropriate
offline comparison. A faster solver would need to reduce that work or
offset it with cheaper scheduling.

## Reproduction

```sh
r=bench/results/crj-posting-oracle/signs
python3 -B -m unittest discover -s bench/vldb/crj/postings -t .
python3 -B -m bench.vldb.crj.postings.sign_checks | cmp - "$r/checks.json"
python3 -B -m bench.vldb.crj.postings.cycle_checks | cmp - "$r/cycles.json"
python3 -B -m bench.vldb.crj.postings.sign_row_checks | cmp - "$r/rows.json"
python3 -B -m bench.vldb.crj.postings.cycle_dispatch report
python3 -B -m bench.vldb.crj.postings.cycle_effect_dispatch report
python3 -B -m bench.vldb.crj.postings.cycle_effect_dispatch small
```

The public receipts contain counters and hashes. The reconstruction
instructions in the methods use the original input and a local private
workspace for actual RDF identifiers and traversal tapes.
