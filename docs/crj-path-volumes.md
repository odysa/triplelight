# Two WDBench result bags exceed the response limits

The original requests failed the 1 GiB query budget in the local replay.
A failure to materialize a result is insufficient evidence that the result
is large. We checked the cardinalities separately. These are counts, with
no claim of full answer delivery, typed bag agreement or query latency.
The original requests and their failures stay in the coverage denominator.

## From a failed attempt to a checkable bound

```mermaid
flowchart LR
  subgraph Before
    A[Full answer request] --> B[Query memory limit]
  end
  subgraph After
    C[Same request] --> D[Original failure kept]
    E[Checked HDT] --> F[Numeric scan and witness histogram]
    G[Loaded disk store] --> H[Sorted scans and set intersections]
    F --> I[Compare intermediate counts and exact totals]
    H --> I
    I --> J[Compare lower bounds with response limit]
  end
```

The [receipt tests](../bench/vldb/crj/reference/test_path_counts.py) check
source hashes, graph identity, matching counters, both lower bounds and
the four recorded memory failures. The full scans require the dataset.

## How to check the bounds

1. Verify the upstream query bytes, HDT checksum, graph mapping and
   reverse index. Parse the original SELECTs with Jena. Require the exact
   repeated-variable structure and fresh visible columns.
2. Check the object aliases on the indexed HDT. Open a fresh JVM with the
   same mapped graph for the numeric SPO scan. Confirm a gapless subject
   sequence, the full object bitmap and the expected triple count.
3. Compute a lower bound and an exact count directly from these edges.
   Emit no result bindings or RDF identifiers.
4. Open the actual TripleLight disk snapshot in a separate Rust process.
   Merge sorted subject and object keys for the active domain. Recompute
   both counts by different traversal and multiplicity formulas. Check each
   intermediate counter and preserve every discrepancy.
5. In a tiny fixture compare the same formulas against materialized SELECTs.
   Include blank nodes, object-only literals, an unrelated predicate, a
   returning self-edge, two roots sharing a target and an ancestor cycle.

The [HDT program](../bench/vldb/crj/reference/HdtPathCounts.java) uses
distinct subject and object dictionaries sharing an initial ID interval.
A subject-only ID can coincide numerically with an unrelated object-only
ID. Restrict cross-role continuations to the shared interval. An object-only
target still contributes its own zero-length reachability witness. The
[loaded-store program](../bench/vldb/wdbench/examples/path_counts.rs)
instead compares the store's full tagged term IDs in a single dictionary.

The target graph is `derived-55-v1`, with 1,253,567,798 triples. The
[variant](../bench/vldb/wdbench/variant.json) changes the lexical forms of
55 object-only IDs in 56 triples. The [mapping check](../bench/vldb/wdbench/jena/HdtVariant.java)
requires distinct replacements absent from the original dictionary and
checks all modified reverse hits against forward triples. No queried
predicate changes. After this check the two plans can count on the numeric
edges alone. Separate answer strings in the original HDT and the target
graph could differ. A cardinality check cannot verify answer strings.

## Closed sequence of stars

Let $D$ be the union of subjects and objects across the active graph.
It contains named nodes, blank nodes and object literals. A term appearing
only as a predicate contributes nothing. Repeated blank nodes denote the
same RDF node within a graph. No cross-graph comparison of blank labels
is needed. These are the [SPARQL path rules](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns)
for unbound zero-length paths and hidden sequence positions.

In `paths/152` the first star uses one relation $L$ and the second uses
$R$. A solution has a visible term $x$ and a private intermediate term
$z$. Its multiplicity after projection is the number of distinct $z$
such that $x L^* z$ and $z R^* x$. Each star is a set of endpoint pairs,
even where the underlying graph has cycles.

* Every $x$ in $D$ has the witness $z=x$. Further walks from $x$ back to
  itself add no additional witness for this $z$. This gives the lower
  bound $|D|$.
* For $x\ne z$ both stars must use a positive path. The HDT scan computes
  forward reachability under $L$ and tests a complete $R$ closure from
  each possible $z$. The sorted-index scan instead intersects forward
  $L$ reachability and reverse $R$ reachability from $x$, removing the
  shared root once. Nonidentity witnesses can begin only in the
  intersection of $L$ subjects and $R$ objects.

## Duplicated sequence with independent private variables

In `c2rpqs/304`, fix a subject $x$. Let $m$ be its number of direct
links on the extra predicate. Let $T$ be its direct type set of size
$c$. The direct type projected as a visible variable is independent of
both sequence positions. A sequence starts with a fresh private choice
$t$ from $T$ and ends at a shared visible target $y$ in the reflexive
ancestor closure $A(t)$. Define $f(y)=|\{t\in T:y\in A(t)\}|$.

The two identical sequence expressions bind separate private positions.
The ordered choices mapping to $y$ contribute $f(y)^2$. This yields

$$
N_x=m c\sum_y f(y)^2\quad\ge\quad m c^2.
$$

The bound uses the $c$ diagonal pairs of equal private choices, taking
the identity step after their first links. For exact counting the HDT
program accumulates the histogram by target, updating each square by
$2n-1$ when a frequency increases to $n$. The Rust program instead uses

$$
\sum_y f(y)^2 = \sum_{t\in T}|A(t)|
   + 2\sum_{t<u}|A(t)\cap A(u)|.
$$

This follows by expanding the square and counting both orders of every
pair of different private choices. Both methods sum $N_x$ over subjects.
They traverse cyclic ancestor graphs with visited sets. Eviction of
memoized closures only causes recomputation. Neither implementation
constructs the projected Cartesian products.

## Results and limitations

The [HDT receipt](../bench/results/crj-closed/oversize-hdt.json) and the
[disk receipt](../bench/results/crj-closed/oversize-rust.json) agree on
all common counters.

| Request | Lower bound | Exact rows | Source of excess |
|---|---:|---:|---|
| `paths/152` | 364,795,285 | 364,795,290 | 5 nonidentity intermediate bindings |
| `c2rpqs/304` | 5,243,874 | 250,612,228 | Ancestor closures and overlaps over 3,648,766 joint subjects |

The domain combines 92,498,623 subjects and 305,877,616 objects, with
33,580,954 shared terms. The disk merge found 388,781 blank nodes and
259,908,613 literals. Blank labels never enter the receipts. The second
query's direct bound alone exceeds both the 100,000-row limit of the
standard trials and a larger one-million-row limit. The exact numbers
also exceed the 32 MiB body limit even at one byte per solution.

The [controls](../bench/results/crj-closed/oversize-controls.json)
preserve both requests on two embedded workers, the baseline
`f30cb0c84c79a76849c5363f67652616b8f6b31c` and a local early prototype
with the optimization disabled. The corresponding executable hashes are
in the receipt. Every request returned `memory_limit` before a body was
available. Do not relabel those outcomes as successful oversized replies.
These sizes indicate a hard limit on complete SELECT response coverage.
They say nothing about whether a more efficient streaming engine could
produce an initial page or count.

The first HDT checker exited with status 3 with no cardinality. Reopening
the graph in the same JVM still exhausted the 768 MiB heap. Isolating
the mapping check and the numeric scan in consecutive JVMs at the same
heap limit succeeded. This limit excludes file-backed mappings. The Rust
fixture initially missed inline short literals in its diagnostic literal
counter. It now counts both store literal tags. The ID-union calculation
uses full term IDs throughout. The two checks use different access paths
and closure algorithms but share the algebraic interpretation. A matching
total cannot exclude compensating binding errors.

## Replay

Use the pinned [WDBench inputs and Jena tool](../bench/vldb/wdbench),
the reverse HDT index and immutable derived disk base. Set `hdt` to the
HDT file, `wdbench` to the source checkout, `java_tool` to the compiled
Jena tool directory, `reverse_index` to the FOQ index directory and
`store` to the disk base. Choose new output paths for every attempt.

```bash
python3 -B bench/vldb/crj/reference/path_counts.py "$hdt" hdt-counts.json \
    --source "$wdbench" --tool "$java_tool" --index "$reverse_index" --heap-mb 768
export CARGO_TARGET_DIR="$PWD/target"
cargo build --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
    --release --features spool --example path_counts
python3 -B bench/vldb/crj/reference/compare_path_counts.py "$store" "$wdbench" \
    "$CARGO_TARGET_DIR/release/examples/path_counts" hdt-counts.json disk-counts.json
cargo test --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
    --release --features spool --example path_counts
```
