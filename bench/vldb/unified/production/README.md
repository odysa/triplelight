# TripleLight baselines for the unified relation experiment

This benchmark-only crate implements the [ordered ID contract](../contract.rs).
Use the same checkout for the engine, adapter and harness. The baseline
design is existing TripleLight. The adapter introduces no new storage format
in the engine and changes no defaults.

| API | Arm | Physical default graph | Remaining orders |
| --- | --- | --- | --- |
| `Production` | A | Independent V5 SPO, PSO, POS, OSP | Derived SOP, OPS |
| `Independent` | B | All six independent V5 permutations | None |
| `Shared` | C | Four orders with POS eligible to reference OSP | Derived SOP, OPS |

Keep C at V5 to isolate sharing. A separate C run with `TL_ADAPTIVE=all`
measures a joint change. `projection()` returns the observed projection
format flag and the number of 22-byte OSP descriptors. A projected file
can contain zero references. The builder can also decline transposition
under its memory limit and write an ordinary POS index. Preserve each
case in results and do not report a sharing benefit on declined builds.

## Execution boundary

```mermaid
flowchart LR
  subgraph Before
    N[N-Triples] --> E[External builder]
    E --> D[Dictionary and manifest]
    E --> P[Physical permutations]
    D --> S[DiskSnapshot]
    P --> S
  end
  subgraph Benchmark
    S --> U[Native attach]
    S --> X[Strict SPO export and receipt]
    X --> I[Common opaque IDs]
    I --> O[Sorted distinct input]
    O --> R[Raw order writers and POS transposition]
    R --> H[Dictionary-external image]
    H --> Q[Restore files and open raw orders]
    U --> T[Snapshot calls]
    Q --> T
    T --> J[Contract probes and checked intersection counts]
  end
```

Add `production` as a path dependency and import
`production::contract::{Index, Work, ORDERS}`. Use one of two entry points.

* `Production::attach(base)`, `Independent::attach(base)` and
  `Shared::attach(base)` open an immutable native snapshot through
  `DiskSnapshot`. The public engine handles scans, counts, seeks and
  eligible compressed intersection counts. Time attachment separately.
* `Index::build(sorted)` consumes a sorted SPO slice, including duplicate
  rows. Use `from_sorted` for a fallible variant. This starts **after**
  dictionary construction, ID assignment and SPO sorting. The raw builder
  deduplicates adjacent equal triples. It streams SPO directly, uses one
  production fixed-width sort per other independent order, and tries POS
  transposition in C. The 24-byte sort records preserve arbitrary IDs.
  Each serial sort gets up to 64 MiB per run, excluding the input slice,
  directory, merge buffers and allocator. Transposition has a 64 MiB
  decision budget. This deliberate ID-only path does not measure native
  N-Triples ingestion or reproduce the native builder's compact scratch,
  order detection or worker scheduling.

The ID-only reader links the repository's unchanged private index, codec,
fixed-sort and derived-order source modules by path. These private operations
lack a public arbitrary-ID builder with OSP sharing. Both readers use the
same production ordering, block checks, cache-share divisors and derived
sorter. The raw adapter treats the base as read-only for spill placement.
Keep `TMPDIR` and `TRIPLELIGHT_SCRATCH_DIR` on the measured volume. Set
`production::set_cache_budget_mb(mb)` before opening any index. Run separate
processes for each policy. Enable adaptive writing only for an explicitly
labeled C variant. The library uses Unix file APIs.

### ID invariant

TripleLight's disk writer reserves zero. For a finite sorted relation let
`m` be the least absent nonnegative ID across all three coordinates. Write
`x + 1` for each ID below `m` and leave each ID above `m` intact. This
bijection onto its image preserves strict order and equality. Decode by
subtracting one from each stored value at most `m`. A prefix naming `m`
is empty. A lower bound at `m` skips to `m + 1`. At most `3n` distinct
IDs exist in an input of n rows, so a bitmap of `3n + 1` bits rounded up to
a word suffices when zero occurs. Ordinary native dumps have `m = 0` and
use no bitmap or ID translation. The same rule permits both zero and
`u64::MAX` in one fixture.

ID order is the native numeric order. SPARQL term collation requires a dictionary.
Preserve dictionary IDs, term kinds and blank-node scope by exporting a
single immutable base. Check both the dictionary and SPO digests before
comparing independently built stores. Mismatches require investigation.
An ID-only image cannot resolve RDF terms, execute general SPARQL or account
for dictionary work. Run HTTP and full embedded queries on native snapshots
in separate panels.

### Operation costs and unavailable counters

All six orders return canonical SPO triples in the requested ordering.
A scan accepts 0–3 bound coordinates and an optional half-open interval
on the next coordinate. A seek completes one row through at most three
successive native seeks. The adapter stops invoking a stream sink when it
returns false. A batch already read still counts in full.

A and C use the production derived-order algorithm. With two bound keys
SOP routes to OSP and OPS routes to POS by swapping the keys. For a wider
scan, each first-key group is reordered from its sibling. If groups of
sizes g are sorted in memory, work includes the source scans and
`O(sum g log g)` comparison work. Large groups can spill. Include derived
memoization, sorting and scratch in request costs. Count never fabricates
a free derived permutation.

`intersect_count` first tries the native ordered-tail operation. Enable it
with `TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive`. On refusal it executes
the contract's common buffered merge. Streaming `intersect` always uses
that merge so callbacks can stop immediately. A left stream of length l
and right stream of length r therefore cost up to l buffered IDs and
`O(l + r)` comparisons, plus the scans. `packed_counts()` reports accepted
and declined count attempts. Impossible prefixes rejected before dispatch
do not increment either.

The engine exposes no complete nominal-byte or reconstructed-donor count
on cache hits. `Index::METERED` is false. Its `Work` increments cover
delivered batch rows, explicitly assembled seeks and common merge buffers.
Exclude incomplete logical counters from comparisons. In separate single-
request diagnostics enable both of the following before process start.

* `TRIPLELIGHT_TRACE_BLOCK_CACHE=1` supplies cumulative per-order
  `cache_trace()` hits, misses, read calls, requested bytes and evictions.
  Subtract snapshots. Requested bytes are distinct from physical disk I/O.
* `TRIPLELIGHT_TRACE_DERIVED=1` supplies regrouped rows, groups, sort time,
  spill rows, peak spill bytes and memo events via `take_derived_trace()`.
  Drain once before and once after each request. Both trace sources are
  process-wide. Use one backend and one active worker.

### Stored size

`Index::write` serializes the unchanged index files in SPO, SOP, PSO, POS,
OSP, OPS order, skipping absent orders. A 64-byte header contains a
seven-byte version, one arm byte, the eight-byte ID fence and six u64 file
lengths. A 32-byte SHA-256 header digest follows. Integers are little endian.
`Index::open` restores files in an isolated temporary directory, opens the
production readers, and charges reconstruction time and temporary bytes.
Header and directory checks happen at open. Payload CRCs are checked on
access. This envelope is for trusted, same-revision experiments.

For k physical files and n distinct rows, disjoint byte classes are

* **Payload** contains SPO body bytes.
* **Navigation** contains `36 k ceil(n / 256)` directory bytes plus
  22 bytes per POS reference. OSP donor bytes are charged once to OSP.
* **Replicas** contain all remaining non-SPO body bytes. This convention
  describes a physical split and implies no information-theoretic bound.
* **Framing** contains 56 bytes per order and the 96-byte image envelope.

The four fields sum to the exact image length. Native reports omit the
96-byte adapter envelope and instead charge the actual manifest and
unified dictionary. Use native bytes for end-to-end bytes per triple.
Report no ratio when the relation is empty.

## Reproduction

From this directory, use the project's Rust toolchain.

```sh
cargo test --locked --all-targets
TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive TL_PACKED_TRACE=1 \
  cargo test --locked --test matrix cross_frame -- --nocapture
cargo clippy --locked --all-targets -- -D warnings
cargo build --locked --release --bin production-dump
```

The suite enumerates every subset of a six-triple adversarial domain
containing zero, sparse holes and both u64 endpoints. It checks duplicates,
all six orderings, interval bounds, early exit, counts, seeks, intersection
and image round trips against sorted sets. Other fixtures exercise spill
cleanup, shared and independent frame boundaries, and a native typed
dictionary including blank nodes, tagged text, unusual numeric lexical
forms and prefix-related IRIs. The native test rebuilds A, B, C and
adaptive C in separate processes, verifies each snapshot, resolves terms,
compares exported IDs byte-for-byte and checks both digests across builds.

For a native run, use a clean environment, the checkout's own
`triplelight` CLI and a new directory per arm. Keep worker counts and
external build budgets identical. Record timing and resource use around
each build. Verify and export outside the timed run.

```sh
triplelight build-disk graph.nt A --build-external --orders=4
triplelight build-disk graph.nt B --build-external --orders=6
TL_SHARED_POS=share triplelight build-disk graph.nt C --build-external --orders=4
for arm in A B C
do
  triplelight verify "$arm"
  production-dump "$arm" "$arm" "$arm.spo" > "$arm.json"
done
cmp A.spo B.spo
cmp A.spo C.spo
cmp A/dictionary.unified B/dictionary.unified
cmp A/dictionary.unified C/dictionary.unified
```

`production-dump A|B|C BASE OUTPUT` creates a new headerless stream of
three little-endian u64s per row and prints a JSON receipt. It accepts
standalone RDFSNAP4 or RDFSNAP6 default graphs with the specified order set,
a unified dictionary and no sidecars. Unsupported formats, overlays,
unattributed files, wrong order sets and non-strict streams are rejected.
Use only a successful exit and a complete receipt. Retain failed outputs
for diagnosis. The contract has infallible query methods, so a checked
engine read error aborts the trial and must be recorded by its supervisor.

## Isolated dictionary for experimental readers

`production::Terms::open(directory, &receipt)` opens only an immutable
`MANIFEST` and `dictionary.unified`. Copy these two files into an otherwise
empty directory after a verified native export. Supply the JSON receipt
from that export. An unstripped directory, symlink, inconsistent order mask,
graph catalog, unsupported version or unexpected file is refused. Opening
reads the dictionary to check its full digest and also checks its native
directory identity against the manifest. Lookup, batched borrowed terms,
literal bounds and IRI text-order guarantees use the original lazy reader.
The dictionary cache takes three shares out of seven for A or C and three
out of nine for B. Its process-wide counters are separate from index work.

Before exposing a new reader, call `terms.verify_relation(&index)`. It
streams the complete strict SPO sequence into the same digest calculation
as the native export. A mismatched digest, count, order, duplicate or zero
ID rejects the binding. This makes neither layout assumptions nor claims
that the five other orders were independently checked. Run the row oracle
on those orders as well. Charge dictionary verification, full SPO reading
and any native or candidate cache warming separately at startup. A query
immediately following verification has no certified cold-cache state.
Receipts are versioned experiment evidence from the trusted build process.
They provide no adversarial authentication.

## Stream a native order without a full staging file

The separate `production-feed` binary writes one complete physical order to
standard output and a JSON receipt to standard error. Each row is three
little-endian u64 IDs in **key order**. A POS record contains predicate,
object and subject in that order. Use the base directory containing
`MANIFEST`, and check both ends of each pipe.

```sh
set -o pipefail
cargo build --locked --release --bin production-feed
production-feed spo "$base" 100000000 sample.spo 2> spo.json | consumer-spo
production-feed pos "$base" 2> pos.json | consumer-pos
```

Replace the consumers with readers of headerless 24-byte keys. A successful
producer checks nonzero IDs, strict ordering and equality to the order's
reported count, then emits the count and SHA-256 of the full stream. A sample
is optional and only accepted on SPO. Its file must be new. Check its receipt
and digest before use. A failed process may leave partial bytes, so keep the
failure log and withhold that output from experiments.

For a nonempty store of size n, let k be the requested sample size, 1 ≤ k ≤ n.
After consuming i rows we retain floor((ik + floor(n/2)) / n). The counter
starts at floor(n/2), adds k and emits on each wrap modulo n. Subtracting
n − k when a wrap is due avoids overflow. Each step emits at most once and
the final count is k. Every prefix differs from its proportional share by
at most half a row. Emission preserves native SPO order in bounded buffers.

These are deterministic systematic ranks. Periodic order, low-degree stars
and paths can be distorted. The subset has the original sparse ID ranges.
It does not represent an independently loaded RDF database or a random
sample, and full-store dictionary bytes cannot be assigned proportionally.
Report the sample as an ID-only construction control. Full-graph stream
counts and any input reads belong to a separate experiment. The
`native_agreement` integration test compares all six streams against independent
sorts over resolved terms for four layouts and checks the inverse formula
for each retained rank, digest and refusal to replace an existing output.

## Recover the other native orders

The four direct choices are `spo`, `pso`, `pos` and `osp`. They use
`native-feed-v1`. The two remaining choices require `--regroup BYTES`.

```sh
set -o pipefail
production-feed pso "$base" 2> pso.json | consumer-pso
production-feed osp "$base" 2> osp.json | consumer-osp
production-feed sop "$base" --regroup 2147483648 2> sop.json | consumer-sop
production-feed ops "$base" --regroup 2147483648 2> ops.json | consumer-ops
```

These last two commands are **independent reference generators**.
Even on a six-index store they read the strict physical sibling (SPO or
OSP), bypassing the engine's derived-order implementation. Across groups
the leading ID strictly increases. Within each group, swapping the last
two columns is injective, so sorting the swapped tails yields exactly
one strict target stream. A monotone group needs no sort. For group sizes
$d_i$ the comparison work is bounded by
$O(n + \sum_{i \in U} d_i \log d_i)$, where $U$ contains the disordered
groups. The leading-ID transition and final drain handle runs spanning
any number of input batches.

The grant covers **trailing pairs only**. Require at least 16 bytes.
Reserve at most $\min(n, \lfloor B/16 \rfloor)$ pairs once and refuse
the first group that does not fit. No spill files are opened. Charge
the fixed reservation even if most pages remain untouched. Snapshot
buffers, I/O buffers, stack, allocator overhead and hashing are additional
costs. Measure whole-process peak memory separately. Do not report this
streaming reference as native query latency or as an index build.

A successful `native-regroup-v1` receipt binds the emitted order, encoding,
row count and digest to `source_order` and `source_sha256`. Match the
source digest against its direct feed. The `regroup` object reports the
grant, bytes per pair, reserved bytes, largest group in pairs, group count,
number of groups sorted, rows in those groups and spill bytes (zero).
Reject either a process failure or a missing receipt, even if the consumer
accepted a complete prefix.

The tests sort every subset of a two-prefix domain (4,096 inputs), exercise
zero, repeated, decreasing and maximum IDs and propagate broken pipes.
The native test also computes the largest group independently, admits the
exact byte count and requires a refusal one byte below it on each layout.
