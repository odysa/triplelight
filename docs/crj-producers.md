# Constructing requests before reachability search

A competitive bound over requested endpoints leaves two costs unconstrained.
The join can generate many requests, and forming their rows can exhaust memory
before the first search. These experiments isolate two structural reductions.
Both require explicit process settings. Ordinary queries retain the existing
plan. The [prefix oracle](crj-prefix-inspection.md) and
[paired search](crj-execution.md) bound a separate operation.

## Architecture

Before this change

```mermaid
flowchart LR
  BGP["BGP scan or product"] --> P["Binding or pair stream"]
  P --> C["CRJ or ordinary closure"]
  C --> R["Bag of solutions"]
```

With the opt-in operators

```mermaid
flowchart LR
  Q["BGP and closure"] --> G{"Structural conditions"}
  G -->|Bounded unary axis| M["Batched reverse propagation"]
  M --> A["Scan incident edges and replay bits"]
  A --> R["Bag of solutions"]
  G -->|Same predicate, return| D["Intersect predicate domains"]
  D -->|Component labels| T["Keep internal edges"]
  T --> E["Enumerate fixed witnesses"]
  E --> R
  D -->|Vertices or domain only| F["Enumerate prefix and test return"]
  G -->|Other or declined| B["Existing pair producer or ordinary evaluation"]
  F --> R
  B --> R
```

### Reverse propagation

Let `S` be a unary list of seed nodes, `R` a single directed predicate
and `A` an incident relation. For each seed `s`, the target bindings have
`A(x,v)` and `R+(v,s)`, with optional inversion and zero length. The fixed
triple keeps its witness `v` even when projection hides it. The recognized
axis has a single free slot, so its elements have multiplicity one. Each
query starts from one empty mapping. A seed filter may restrict this
list first. An additional BGP triple runs as an ordinary join after the
incident relation. Check every alias and direction in
[the recognizer](../crates/triplelight-exec/src/path/source/support.rs).

`TL_CRJ_SUPPORT=scalar` processes one seed per pass. `bits` packs at most
64. A vertex maintains three masks for reached, pending and sent seeds.
A seed begins pending. Only star initially marks it reached. Sending a
pending bit traverses a real edge, which always marks the bit reached at
the destination even if already sent. This distinction admits genuine
positive cycles. Enqueue a destination only when new pending bits first
appear. On exhaustion open the incident list once per reached vertex and
replay its reached bits once per adjacent binding.

**Correctness.** Induct on delivery. Each reached bit has either the
allowed identity or a real walk from the seed in the reverse relation.
Every newly discovered bit is eventually sent exactly once per vertex.
Induction on a shortest witness gives the converse, including a final
return to a previously sent seed. Alternative walks to a fixed `(s,v)`
create no duplicate bit. Different middle bindings survive projection
with their multiplicities. The result is bag-equivalent. An unordered
solution sequence may have different physical order.

**Work.** Assign each expansion to one of the previously unsent bits
it delivers. These charges inject into scalar vertex expansions. Charge
each scanned edge to the same seed at the same vertex. An incident probe
has a nonempty reached mask and can be charged once as well. This gives
three separate non-increase inequalities for completed passes. It says
nothing about memory, random access cost or elapsed time. Staggered
arrivals can repeatedly scan the same list. Disjoint frontiers offer
little opportunity for sharing. Each batch retains at most 131,072
marked keys, further limited by the available budget. A query-wide
allowance of `2^24` propagation list openings and edge visits bounds
speculation. Output rows are budgeted separately. A declined speculative
pass can still incur repeated work, and ordinary memory and cancellation
errors remain possible.

### Closed walks

Consider a chain of `k` fixed steps of the same directed predicate, with
a closure from its end back to its start. The guard accepts one to 32
links, fresh consecutive slots, and the matching return predicate and
orientation. It excludes statistics-driven plans, wide tables and capped
strips. Let `D` intersect the predicate's subject and object domains.

Every successful fixed walk belongs to a closed directed walk of positive
length, even when the return is empty. Every vertex therefore occurs in
`D` and in a cyclic strongly connected component. For an edge on this
walk, following the remainder of the walk reaches its source again. Its
endpoints must be in the same component. Conversely, a nonempty chain
of edges internal to one component always has a return. For a positive
return to the same vertex the existing fixed chain itself is a witness.
Singleton components require a self-loop. This proves that testing
component equality on **edges** suffices. Testing only that both vertices
are cyclic admits one-way bridges.

`TL_CRJ_CLOSED=domain` enumerates prefixes within `D` and tests the
return. `vertices` first removes acyclic vertices and keeps the test.
`components` only enumerates within-component edges and elides the
return search. The latter stores components on the probe side and keeps
the outer scan in ascending ID order. It emits every fixed witness,
including repeated projected rows. The number of paths within a dense
component can still be exponential in `k`. The graph and output buffers
reserve capacity before use, including the overlap at reallocation.
Refusing a speculative stage discards partial output.

These are applications of established fixed-point propagation, bit
parallelism and strongly connected components. We make no priority
claim for those algorithms. The contribution under test is a choice
of **where to construct or eliminate endpoint demand** while retaining
SPARQL witness counts. A suffix eliminated by a component proof is
outside the pair scheduler's cost model. See [related work](crj-related-work.md).

## Same-boot controlled experiment

The pinned reference `198e542090339656f5ed3cd02a8e35851b1cff90` and
candidate `ec899a322e06527b0c5eb5e3514325ed9dff76f0` share an
n2-highmem-4 boot on GCP. The measured Rust sources are unchanged in this
integration. The arm called `main` denotes that frozen reference. The
candidate with no controls is `disabled`. Each graph uses the reference
external builder and a verified common store. Four threads, statistics
off, a 128 MiB cache, 256 MiB query budget, 8 s timeout plus 2 s grace,
100,000 rows and 32 MiB per body. The experiment uses warm repeated
queries. It makes no cold-cache or billion-triple timing claim.

The support suite uses nine shapes at 8, 64 and 129 seeds. The closed
suite uses six shapes at 8, 32 and 64 nodes or arms. There are 45
query instances. Both modes use one diagnostic run per arm, then two
mirrored blocks with a fresh worker per arm and direction. Each start
runs one warm-up and three timed observations per query. All **9,792
attempts** matched independent fixture answers, including warm-ups and
diagnostics. Request clocks exclude diagnostic logging. The percentiles
below pool timed observations. QPS uses client wall time per serialized
call. RSS is the maximum worker high-water mark in MiB and includes
mapped pages.

| Suite | Interface | Arm | p50 ms | p95 ms | p99 ms | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| Support | Rust | main | 26.562 | 310.847 | 935.672 | 11.7 | 39.3 |
| Support | Rust | bits | 0.648 | 2.262 | 5.331 | 718.2 | 40.2 |
| Support | HTTP | main | 27.614 | 313.767 | 944.763 | 11.5 | 98.1 |
| Support | HTTP | bits | 1.336 | 4.642 | 7.320 | 504.9 | 86.3 |
| Closed | Rust | main | 0.442 | 340.871 | 347.036 | 38.6 | 38.7 |
| Closed | Rust | components | 0.062 | 1.399 | 1.472 | 3028.4 | 29.5 |
| Closed | HTTP | main | 1.047 | 351.480 | 357.390 | 36.9 | 71.6 |
| Closed | HTTP | components | 0.462 | 3.573 | 4.737 | 1197.3 | 76.1 |

### Ablations and counterexamples

Each ratio is the geometric mean of reference over treatment latency
after taking medians within blocks, then the median across blocks for
each case. Losses count slower paired case medians. The suites were
designed to expose these operators. Their ratios are unsuitable as
estimates of the mean gain for a real workload.

| Reference → treatment | Rust ratio | Losses | HTTP ratio | Losses |
|---|---:|---:|---:|---:|
| Support main → meeting | 6.537 | 0/27 | 4.999 | 0/27 |
| Meeting → scalar support | 4.196 | 0/27 | 2.513 | 1/27 |
| Scalar → batched support | 1.247 | 5/27 | 1.127 | 6/27 |
| Support main → integrated | 34.022 | 0/27 | 14.028 | 0/27 |
| Closed main → meeting | 3.404 | 1/18 | 2.341 | 3/18 |
| Meeting → intersected domain | 1.381 | 4/18 | 1.144 | 5/18 |
| Domain → cyclic vertices | 1.148 | 11/18 | 1.032 | 12/18 |
| Vertices → internal edges | 2.039 | 1/18 | 1.423 | 0/18 |
| Closed main → integrated | 10.752 | 0/18 | 3.852 | 1/18 |

Across the 27 diagnostic cases, scalar and batched support each produced
38,134 incident bindings. List openings fell from 42,214 to 6,945,
edge visits from 47,518 to 6,612 and incident probes from 41,009 to
4,424. The worst Rust loss against scalar was 14.2% longer. Component
labels reduced the number of fixed prefixes examined from 59,952
after vertex pruning to 5,600, exactly the number emitted. Removing
acyclic vertices alone leaves most work intact on bridge-heavy graphs.
Component discovery added 3,554 seeks. The disabled build lost 23/27
Rust support comparisons with a 0.982 ratio. Two blocks on one machine
are insufficient for a reliable claim about small effects. All losses
are in the [paired ledger](../bench/results/crj-producers/effects.json).

## Reproduction and independent validation

```sh
r=bench/results/crj-producers
python3 -B bench/vldb/crj/replay_campaign.py "$r" > replay.json
cmp "$r/summary.json" replay.json
python3 -B bench/vldb/crj/producer_effects.py "$r" > effects.json
cmp "$r/effects.json" effects.json
```

Build the release `triplelight` binary with `server` in both pinned
checkouts and the separate `bench/vldb/wdbench` package with `spool`
for `wdbench-ids`. Use separate Cargo targets and put both binaries for
each build in its own directory. Invoke the [Linux driver](../bench/vldb/crj/producers.sh)
with two binary directories and a fresh path on an idle host.

```sh
bash bench/vldb/crj/producers.sh "$base" "$candidate" "$scratch"
```

Using the [pinned source, HDT and reverse index](crj-workloads.md),
the independent Java programs resolve `c2rpqs/6`, `c2rpqs/273`,
`c2rpqs/152` and `paths/201` to 0, 1,445, 0 and 92 rows respectively.
The [support](../bench/results/crj-support/independent.json) and
[closed-walk](../bench/results/crj-closed/independent.json) receipts
pin their full typed bags. These are supplemental checks of selected
fragments. They provide no full-corpus coverage claim.

```sh
ref=bench/vldb/crj/reference
python3 -B "$ref/closure_check.py" "$hdt" "$work/support.json" \
  --source "$src" --tool "$tool" --index "$index" --support
python3 -B "$ref/closed_check.py" "$hdt" "$work/closed.json" \
  --source "$src" --tool "$tool" --index "$index"
```
