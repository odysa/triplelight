# V36. Exact bag propagation along an anchored sequence

This is an opt-in whole-SELECT experiment. It targets excessive open
intermediate relations in connected fixed-predicate queries. The incumbent
remains the default. The experiment cannot make a disconnected component
empty by dropping bindings, approximate a positive bag, or truncate a result
to fit a resource limit.

## Architecture

Before

```text
run_select
  ├─ flat SELECT / single-path IDs
  └─ ordinary pattern evaluation
       └─ joins and path operators → rows → projected IDs → optional term decoding
```

After

```text
run_select
  ├─ flat SELECT / single-path IDs
  ├─ optional whole-query chain
  │    ├─ incidence validation → steps in anchored order
  │    ├─ stage → lower-bound posting seeks on the active snapshot
  │    │         └─ reached bits + pending FIFO + checked prefix weights
  │    ├─ hidden cut → distinct (term ID, multiplicity)
  │    └─ terminal step → staged IDs in requested column order
  └─ ordinary pattern evaluation on decline or resource refusal
       └─ prior implementation unchanged
```

An accepted chain exits through the existing raw or owned delivery path.
An unsuccessful speculative traversal releases all its dynamic buffers before
ordinary evaluation. All branches use the original immutable snapshot.
Storage errors, cancellation and timeout escape as query errors, even when
a complete prefix has already been staged. Independent per-request
`MemoryBudget` objects allow the control and three intervention modes
in the same build. No environment variable affects selection.

## Closed admission rule

The root must project exactly one or two columns of a mandatory default-graph
join. A stack-bounded recognizer accepts three through eight atoms, at least
one closure, exactly one constant occurrence, and one simple chain from that
constant. The final one or two endpoints are the projected variables in
either order. Each preceding connector must be a private blank label.
This includes the existential blanks that the parser inserts for `/`.
An edge is a fixed predicate. A closure is zero-or-more over one directed
label. An atom can also be the alternative of two such closures. The
recognizer reverses directions when walking an atom backwards.

Each visited node has exactly one unused incident atom until exhaustion.
A cycle or branch would give two choices on the first visit to its
junction. A disconnected component would strand an unused edge. Self-loops
in the *pattern* are explicitly excluded. Cycles in the data graph work.
Constants are exact RDF terms, including lexical forms and language tags.

The rule rejects subqueries, OPTIONAL, UNION, GRAPH, aggregates, aliases,
BIND, FILTER, VALUES, DISTINCT, REDUCED, LIMIT, OFFSET and ordering. It also
declines named datasets, graph substitutions, user extensions, non-simple
entailment and forced wide tables. No correlated input can reach this hook.
Unordered SELECT allows answer permutation but demands an exact multiset.

## Bag invariant

For step `i` let `R_i(u,v)` equal 0 or 1 for an ordinary edge or
reachability relation. Zero-or-more includes its identity. For an
alternative, add the arm relations, including a possible value of two.
Seed weight is one at the fixed anchor. A cut after step `i` needs only

```text
w_i(v) = sum_u w_(i-1)(u) R_i(u,v).
```

Each distinct prefix assignment with endpoint `u` can combine with exactly
the witnesses of the current atom at `u`. No earlier connector occurs in
the unprocessed suffix. Distributing the sum proves the invariant by
induction, including multiplicities hidden by projection. A closure counts
a reachable endpoint once per source, irrespective of how many walks reach it.
Different arms still contribute independently, following [SPARQL 1.1,
property path evaluation](https://www.w3.org/TR/sparql11-query/).
The last step keeps the
incoming endpoint when both terminal variables are projected. It emits
one projected tuple per witnessed copy, including all equal tuples.

An isolated fixed term can support a zero-length identity against a single
variable. The next atom in these chains has two variable or existential
endpoints. Its identity requires an active subject or object. Thus an absent
anchor or a term that occurs only as a predicate cannot complete the chain.
A missing predicate leaves an ordinary edge empty and its star as identity.

Each closure batch propagates up to 32 source bits. A vertex records all
bits ever seen this generation and its pending subset. The FIFO contains
each pending vertex once.
An arrival adds only fresh bits. Popping sends the pending bits once along
each edge. Along any path, a bit discovered at a predecessor therefore
eventually reaches the successor. Conversely each arrival witnesses a path.
At most one discovery per (source, vertex) can occur in each arm, so even
cycles terminate. Each completed batch leaves the queue empty. A new
generation lazily invalidates reached masks without clearing prefix weights.
Checked addition accumulates contributions across batches and alternatives.

## Ablations

| Arm | Incoming copies per traversal | Sources per closure batch |
| --- | ---: | ---: |
| Off | Existing evaluator | Existing evaluator |
| Replay | 1 | 1 |
| Weighted | All copies of one endpoint | 1 |
| Masked | All copies of one endpoint | Up to 32 |

Replay already changes join order and transports cut weights. It replays a
separate traversal for each copy. Weighted isolates duplicate-source reuse
while retaining scalar traversal. Masked isolates sharing of pending visits
among distinct sources. A batch can revisit a vertex with newly arrived
bits. A shared queue saves seeks only when those visits coalesce.
For a given source set with no resource stop, the sum of outgoing scans
per vertex in a single arm lies between one and the number of sources
reaching it. Masking cannot increase this sum over serial weighted
traversal. Sparse disjoint branches can make savings zero. None of these
bounds converts directly to latency or physical page reads.

### Prior work

The weighted cuts use natural-number bag semantics as in
[Green, Karvounarakis and Tannen, PODS 2007](https://www.cs.ucdavis.edu/~green/papers/pods07.pdf).
[Then et al., PVLDB 8(4)](https://www.vldb.org/pvldb/vol8/p449-then.pdf)
share work among breadth-first searches at matching levels.
[Li, Ntarmos and Zhao, WO2024175206A1](https://patents.google.com/patent/WO2024175206A1/en)
describe the especially close MS-RCH algorithm with a FIFO, per-vertex
query sets and bit operations across levels. Source-bit propagation
also appears in TripleLight's endpoint support frontier. These are
established mechanisms. The experiment tests their combination with
exact hidden-cut multiplicities, a single checked table, staged result
delivery and rollback for a restricted SPARQL query class.

## Cost and memory contract

Each metered event costs one unit, with a separate cap on attempted staged
rows. The report partitions work into dictionary or domain checks, input
seeds, lower-bound seeks, open-addressing probes, hash initialization in
blocks of at most 64 slots, arrivals, reductions, transfers and staged row
requests. This counts successful charges before the associated operation.
A denied allocation can leave a charged event. Only `complete` commits
any output. Each posting walk charges a terminal miss except when its last
ID is the largest unsigned value. The work cap includes hash collisions and
rehash probes. It does not bound time inside storage, allocator delays,
parsing, final serialization or any later fallback.

On a 64-bit build, the dynamic payload before replacement is

```text
16 × input_capacity + 32 × cell_capacity + 4 × slot_capacity
  + 8 × staged_term_capacity.
```

A cell contains an ID, a 64-bit weight, generation, reached mask, pending
mask and queue link. Hash load is at most one half. Replacement reserves
old plus requested new capacity before growth and reconciles actual vector
capacity afterwards, following the shared path buffer contract. Old hash
slots and an undersized consumed input can be discarded before a transfer.
The ledger covers requested vector payload and reported capacities,
excluding allocator rounding beyond vector capacity, stack objects, query
metadata, storage probes and caches, and caller-owned results. The winning
ID buffer is charged while staged and its permit is released on handoff.
The ledger is therefore distinct from process RSS. Legacy flat BGP and
row-boundary counters do not enumerate weighted cuts.

A failed grant, overflow in weight, capacity, slot or generation, or either
logical cap stops speculation, drops staged rows and restores ordinary
evaluation. Overflow does not wrap. An interrupt is checked at the first
event and every 256 events, plus completion. Checkpoints cannot interrupt
a blocking storage operation. The experiment never writes scratch files.
An ordinary fallback may use any scratch policy of its own budget.

## Reproduction

```sh
cargo +1.100.0 test --offline --locked -p triplelight-exec --lib path::sequence::chain
cargo +1.100.0 test --offline --locked -p triplelight-exec --features rdf-12 --lib path::sequence::chain
WDBENCH="$checkout" WDBENCH_CHAIN_KEYS="$private/chain.json" \
  cargo +1.100.0 test --offline --locked -p triplelight-exec --lib \
  anchored_chain_eligibility -- --ignored --nocapture
ci/deslop.sh
```

The private syntax check hashes all 2,658 SELECTs and all admitted SELECTs
as sorted arrays of query SHA-256 digests. It never opens a graph.
The gate admits 37 syntactic cases, four paths and 33 C2RPQs. The admitted
multiset hash is
`84b08b547b4510f1ebe2a755f476793d2076f80eee080997fac02f167d0fe09f`.
Admission does not establish activation, successful delivery or improvement.

Rust checks include all 512 directed graphs on three active nodes against
independent Boolean transitive closure with integer bag products. Two
projection widths cover 8,192 oriented three-atom patterns. A first test
oracle missed the valid reversed ordering of the two projected nodes at
width two, code 379. The recognizer correctly admitted it. The independent
undirected criterion now includes both orders. Tests also exercise
alternatives, repeated sources, 65 source labels, inverse edges, exact
lexical constants, blank connectors, fallback after a staged prefix, each
byte limit below a measured peak, counter overflow, corrupted seeks,
post-staging interruption and reuse of the same budget after abort.
