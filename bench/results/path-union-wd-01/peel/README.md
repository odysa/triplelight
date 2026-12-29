# Checking nonempty returns with Apache Jena

**Degree peeling retained 1,094 vertices for T. Only 235 could return to
themselves.** On its 2,213 remaining labeled triples, Apache Jena ARQ
returned exactly the same typed answers as the [earlier HDT scanner](../source/README.md).
An independent Python traversal also found the same 235 vertices. Peeling
safely discards impossible answers, but its survivors still need a path test.

| Case | Surviving vertices | Retained labeled triples | Returning vertices | Survivors with no return |
|---|---:|---:|---:|---:|
| A | 30 | 30 | 30 | 0 |
| B | 46 | 47 | 46 | 0 |
| D | 2,371 | 3,367 | 204 | 2,167 |
| T | 1,094 | 2,213 | 235 | 859 |

The procedure preserved all four full answer sets. It ran separately
from the [Linux delivery study](../acquisition/README.md). Jena evaluated
the original requests **on reduced graphs**. This comparison establishes
no full-store Jena performance, HTTP latency, speedup or comparable memory
budget.

## Where peeling stops

Fix a finite directed graph and keep the original labels of the selected
edges. Repeatedly delete any vertex with no remaining predecessor or no
remaining successor. Every vertex on a nonempty closed walk has both along
that walk. An induction over deletions shows that every such walk survives.
The residual graph is induced, so no new walk can appear. This argument
covers self-loops and arbitrary changes of label along a walk. The four
requests test a repeated endpoint of a positive path. Zero-length paths or
additional joins need separate analysis.

A sharper characterization explains the difference between survivors
and answers. **A vertex survives exactly when a directed walk from a
cycle to a cycle passes through it.** Following predecessors forever inside
the residual graph repeats a vertex. This gives a cycle leading to the
survivor. Following successors gives a cycle reachable from it. Conversely
the two cycles and their connecting walk support both degrees at every
vertex, so none can be the first one deleted. This also proves independence
from the deletion order.

If a survivor cannot return, the two cycles must belong to different
strongly connected components. Two self-loops connected by a one-way chain
can keep arbitrarily many such vertices while the answer stays at two.
As a quick check, if the residual graph has exactly one edge per vertex
on average, all indegrees and outdegrees equal one. It is a permutation of
cycles and every survivor must answer.

### Which work can be shared

Let `K(G)` denote the induced survivor graph. For any edge subset `F` of
`G`, the same supporting walks show that `K(F)` lies inside `K(G)`.
Consequently peeling `F` again inside `K(G)` gives exactly `K(F)`. One
can share a reduction for a superset of labels and then restrict the
labels for each query. This is a correctness property for future batch
processing. The archived study peeled each mask separately.

The reverse order is unsafe. Put one edge from u to v under one label
and the return edge under another. Peeling either label alone discards
both vertices. The union answers both. The two-label check enumerates
every assignment of each of nine directed pairs, loops included, to
neither label, either label or both.

| Procedure on three vertices | Graphs missing at least one answer out of 262,144 |
|---|---:|
| Union the two individual answer sets | 19,494 |
| Peel each label, then query the union of the survivors' edges | 18,630 |
| Peel the union, then query it | 0 |

The middle procedure recovers all missed answers on 864 assignments but
still fails on the rest. The [exhaustive model](exhaustive.py) evaluates
every assignment as one bit of a truth table. It checks simultaneous
degree deletions against positive Boolean transitive closure, the cycle
characterization and subset reuse. It also tests all 65,536 single-label
graphs on four vertices. In 2,760 of those graphs at least one survivor
has no return. These counts concern finite synthetic enumerations only.

## How the answer check worked

The macOS run read the source HDT of the mapped 1,253,567,798-triple graph.
A closed walk uses only terms that occur in both subject and object roles.
All 55 mapped object-only terms remain unable to act as subjects under
the checked substitution ledger. The run shares the earlier HDT layout
decoder and mapping assumptions. Errors there could affect both checks.

The projector verified forward and reverse labeled incidences. It began
each mask with fresh degrees over 33,580,954 shared terms. It checked
deletions by rank, counting incident edges whose opposite endpoint
survived or had not yet been removed. Survivors needed both degrees
positive. It exported every remaining labeled triple, using the original
IRI bytes, without any earlier component labels or answer-based pruning.

Each graph went to a fresh JVM running strict ARQ 5.4.0. The ledger binds
the graph bytes and triple count, zero graph warnings, the unchanged query
and its complete response. The checker requires exactly the projected
variable, bound IRIs, original UTF-8 spellings and no duplicate rows.
Order is irrelevant. All four typed bags matched their sealed references.

The [aggregate record](record.json) sums **case occurrences**. A shared edge
used in two masks counts twice. The 45,206,896 edge occurrences refer only
to selected labels with shared endpoints. The totals classify a deletion
as a source, sink or isolate by its degrees at that instant. These counts
can depend on queue order even though the final graph does not.

## Replay

From the result root, use CPython 3.12 or 3.14 with its standard library.

```sh
python3.12 -IBS -Werror peel/verify.py --source source
python3.12 -IBS -Werror peel/test_peeling.py
python3.12 -IBS -Werror peel/test_replay.py
```

The public replay verifies file commitments, arithmetic, the binding to
the earlier reference table and [synthetic results](model.json). Tests
enumerate all legal deletion orders on three vertices, preserve parallel
labels and reject invalid deletion certificates and altered ledgers.
The public data omit graph edges, requests, raw bodies, individual answer
hashes and machine details. These aggregate checks alone cannot verify
membership of the private answers.

Custodians can add the sealed original inputs and their independently
saved receipt digest. The optional `--kit` checks the producer source
manifest and its shared HDT decoder. No archived code is executed.

```sh
python3.12 -IBS -Werror peel/verify.py --source source \
  --kit "$KIT" --panel "$PANEL" --capture "$CAPTURE" --receipt "$RECEIPT"
```

This recomputes the public reduction and joint typed commitment. It verifies
the archived residual triples against the projector transcript and the
Jena graph and response ledgers. It also runs [iterative Tarjan search](peeling.py)
on the captured graphs and checks reachability from and to cycles.
The combined history commitment binds the source record, registered kit,
panel and capture receipt. The original deletion ranks were discarded
after their native check. Offline replay can establish the residual degree
condition but cannot rule out omissions from the original HDT without a
new source pass.
