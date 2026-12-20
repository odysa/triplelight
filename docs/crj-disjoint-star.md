# A bounded emptiness check before Cartesian expansion

A disconnected mandatory join can exhaust its working memory before it
ever visits a factor with zero solutions. For example, a two-edge factor
may require one variable to be both an object under one predicate and
a subject under another. Even very long lists can have disjoint support.

The experiment is off by default. Run a fresh process with
`TL_CRJ_DISJOINT=1` and a query working-memory budget to opt in. The
setting is read once, separately from `TL_CRJ`. The separate
[`shared` protocol](crj-disjoint-shared.md) extends the check to active
graph views and partial bindings. Other settings leave the ordinary
plan in place. This is an executor experiment. Both Rust
and HTTP workers keep their original row, byte, time and memory limits.

```mermaid
flowchart LR
  subgraph Before
    A[Flat BGP] --> B[Materialize planned prefixes]
    B --> C[Join disconnected factor]
    D[Star count] --> E[Bounded center test]
  end
  subgraph After
    F[Eligible flat BGP] --> G[Find isolated stars]
    G --> H[Shared bounded center test]
    I[Star count] --> H
    H -->|One exhausted support| J[Empty BGP]
    H -->|Inconclusive| K[Original plan]
  end
```

## Scope

The [preflight](../crates/triplelight-exec/src/bgp/product/mod.rs) runs
at the [flat BGP boundary](../crates/triplelight-exec/src/bgp/flat.rs).
An already chosen wide table takes precedence. The input must be one
empty binding with no pushed filter, fused membership test or selected
graph view. The BGP must have 3–16 patterns, all with fixed predicates
and different endpoint slots. A candidate center occurs in at least
two patterns and strictly fewer than all patterns. Every other variable
on those spokes must be private to its one pattern. Thus the factor is
a disconnected simple star. Slot indices can be arbitrarily large.

For every candidate, read center keys under a fixed prefix. Outgoing
spokes with a free leaf use PSO, incoming ones POS. For a fixed object
use POS with the predicate and object bound. For a fixed subject use
SPO with the subject and predicate bound. These accesses need no
derived permutation regrouping on a four-order store.

## Why early return is sound

For a mandatory star with center `x` let \(S_i\) be the sorted set of
IDs appearing at `x` in spoke \(i\). Any solution requires
\(x\in\bigcap_i S_i\). Start with lower bound zero. Replace it after
each seek with the first ID at least that large in the current set.
Every possible common key remains at least the new bound. If a seek
exhausts a set, a solution is impossible. The containing BGP is empty
because a natural join with an empty mandatory factor is empty. The
surrounding algebra, including any enclosing left join, still runs.

The existing star-count test makes at most two passes. The guard can
miss an empty intersection, for example with alternating odd and even
ID lists. A surviving lower bound is never used to suppress a result,
to estimate its multiplicity or to manufacture a successful capped
answer. The original plan still determines the exact bag and may
return its original resource error. Cancellation interrupts a seek
sequence. Storage errors propagate to the query.

For \(n\) patterns the guard does \(O(n^2)\) slot work. Each qualifying
star has one shared center and constant or private leaves under fixed
predicates. Its spokes belong to no other qualifying center. At most
\(2n\le32\) seeks follow, with one fixed stack array of 16 prefixes,
no scan request, and no candidate or solution buffer. A backend's cost
per seek can still be high. Running the guard on a nonempty bag
cannot save any downstream work. This makes timing losses on ordinary
queries an essential negative control.

## Replay

The frozen full meeting sweep failed on `multiple_bgps/171` in both
interfaces. The derived-graph Jena full request timed out after
60,004,211,917 ns (60.004 s on the engine meter). That attempt remains
a timeout. An [independent control](../bench/results/crj-reference/disjoint-171.json)
uses only a mandatory two-pattern component. Its join variable must
occur in the shared subject/object section of the HDT dictionary.
The subject role has 380,567 shared terms in 680,971 triples. The
object role has **zero** in 1,417,500 triples. Jena also returns zero
rows on that component in both orders. The resulting full SELECT bag
has zero rows, seven projected variables and typed digest
`d493da11ec2ba2abf1b7b7ca8859c9f5ab978bd0dd660f47704e1980910c8a81`.
This is a separate proof on the frozen graph. The executor uses only
the active snapshot's index prefixes.

To regenerate the HDT receipt from the private inputs, point `HDT_TOOL`
at the pinned Java tool directory containing `classes/` and `lib/`,
`INDEX` at the checked HDT index directory, `SOURCE` at the original
query checkout and `HDT` at the uncompressed graph. Use a fresh file
for the output.

```sh
python3 -B bench/vldb/crj/reference/disjoint.py --tool "$HDT_TOOL" \
  --index "$INDEX" --source "$SOURCE" --heap-mb 1024 "$HDT" disjoint-171.json
python3 -B -m unittest discover -s bench/vldb/crj/reference -p test_disjoint.py
cargo test --locked -p triplelight-exec --lib bgp::product
cargo test --locked --test graphs disjoint_star::
```

The unit tests cover all ordered pairs of supports over three keys,
both orientations and both leaf forms on both spokes, inconclusive
holes, cancellation and ineligible shapes. The process test exercises
an unset flag, two non-enabling settings and the opt-in. It checks
a tiny-budget refusal, a genuine empty bag, the nonempty over-budget
counterpart, projection duplicates, OPTIONAL left rows, named GRAPH
and FROM views. A reproducible 128-case randomized test computes each
projected multiplicity independently from four degrees. No claim about
whole-corpus speed follows from those checks.

## Serial worker check on the billion-triple base

[Eight fresh workers](../bench/results/crj-reference/disjoint-workers.json)
execute the same pinned full request. For each limit policy the driver
starts embedded off, embedded on, HTTP off and HTTP on in that order.
Every process checks the 1,253,567,798-triple graph before the request.
Startup and validation are outside its query meter. The private source
never enters the artifact. The standard worker launcher strips optimizer
environment variables, so an identical shell shim sets the one test
switch after sanitization in the enabled arm only.

| Policy | Rows | Body | Timeout | Embedded off | Embedded on | HTTP off | HTTP on |
| --- | ---: | ---: | ---: | --- | --- | --- | --- |
| Standard | 100,000 | 32 MiB | 60 s | Memory limit | Empty bag | Memory limit | Empty bag |
| Expanded | 1,000,000 | 512 MiB | 180 s | Memory limit | Empty bag | Memory limit | Empty bag |

All four successes match the independent digest above, checked with
both the ordinary full-body verifier and the streaming SELECT parser.
The projection names are part of that digest. The four controls remain
resource refusals. These are local unoptimized Rust builds with one
Rayon thread, a 16 MiB index cache, a 1 GiB logical query budget and no
Linux cgroup. The same executable serves each interface across both
policies and settings. The historical source was `18763b1e`. The two
guard method bodies remained byte-identical when integrated into the
Cartesian product module. Local clocks are diagnostic only. Cache state,
startup, build profile and other work on the host preclude a performance
comparison or an inference about other queries.

```sh
probe=bench/vldb/crj/reference/disjoint_workers.py
python3 -B "$probe" bench/results/crj-reference/disjoint-workers.json --verify
python3 -B -m unittest discover -s bench/vldb/crj/reference -p 'test_disjoint*.py'

# For a new serial capture from the private inputs.
cargo build --locked --features server --bin triplelight
cargo build --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
python3 -B "$probe" fresh-disjoint.json --source "$SOURCE" --store "$STORE" \
  --http target/debug/triplelight --ids bench/vldb/wdbench/target/debug/wdbench-ids
```
