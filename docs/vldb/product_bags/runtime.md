# Mixed terminal path products

Use `TL_FACTOR_ANCHORS=mixed` with a query budget to select the mixed admission rule. The absent and unknown settings decline both rules. The existing `product` setting retains its all-closure shape. Each setting is a separate experimental arm. The new arm also rejects all-closure requests, so it cannot take credit for the earlier rule's completions.

```mermaid
flowchart LR
    subgraph Before
      z[Terminal projection or COUNT] --> a[Prove all roots have private closure witnesses]
      a --> k[Distinct walk endpoints]
      k --> p[Degree count and optional ID scatter]
    end
    subgraph After
      x[Same terminal gate] --> m[Independent policy]
      m -->|product| s[Walk roots only]
      m -->|mixed| r[Walk roots plus disjoint fixed roots]
      s --> c[Shared variable partition and projection proof]
      r --> c
      c --> h[Charged closure frontier]
      c --> d[Borrowed singleton key]
      h --> u[Shared prefix and spoke evaluator]
      d --> u
      u --> v[Checked count or final projected IDs]
      u -->|resource refusal| w[Drop partial work and retry ordinary query]
    end
```

## Admission and the row proof

The whole-query and terminal-count checks, plan representation and final scatter come from the [anchored product executor](../terminal-anchors.md). The parser represents a slash as two atoms linked by a private existential variable. First reserve the root and prefix of each closure. Reject any second use of a hidden endpoint in an extra edge, or any reuse of a root or hidden witness between those paths. Only for `mixed`, scan ordinary fixed-predicate edges with one variable and one RDF constant. The first edge incident on an unassigned variable now drives that variable. Repeated fixed edges to the same root are guards. A named blank in a query is never treated as a constant.

After roots have been chosen, every remaining spoke must touch exactly one root. Its other endpoint is a constant or a fresh projected variable. This rules out cross-component edges, loops, correlated leaves and unbound subtrees. A fixed edge that would create a false separation of two connected variables therefore causes refusal. SELECT must project every root and leaf exactly once. COUNT must be the supported whole-group count of solutions. OPTIONAL, UNION, GRAPH, slicing, ordering, volatile expressions, other aggregates and a subquery are outside this proof. The proof uses fixed arrays for up to four roots and sixteen triples including prefix and direct drivers. Every root consumes one triple and every fresh leaf another, so the number of visible columns is bounded by sixteen.

For component i let Kᵢ be the set of reachable hidden values at the end of a closure or the singleton containing the direct constant. If the direct constant does not exist in the dictionary the component is empty. An absent star endpoint may denote itself, but it has no incident prefix edge. Let Pᵢ(k) be the fixed predicate's posting in the indicated orientation. Let mᵢ(r) be zero if any guard fails and otherwise the product of leaf degrees at r. Then

```text
Nᵢ = Σ_{k ∈ Kᵢ} Σ_{r ∈ Pᵢ(k)} mᵢ(r)
N  = Πᵢ Nᵢ
```

For a direct drive the outer sum has one term. The graph is a set of triples, so each root incidence at that constant has multiplicity one. For a closure two distinct k may yield the same r. Both incidences survive, while two paths to the same k inside the closure yield one incidence. Independent components may return equal RDF terms, including the same blank identifier. The product still ranges over all combinations because variable names are disjoint. The output repeats every duplicate and writes the original term ID to its requested column.

## Resource boundaries

The direct frontier borrows its one key from the stack. It allocates neither a queue nor a visited set. It shares prefix lookups, degree checks, guard handling, checked arithmetic and column placement with the walk component. The diagnostic `keys` counts the direct key as well as completed closure keys. A bare direct component needs one exact prefix count during the first pass. A direct component with extra predicates may scan an entire posting even for zero output.

For a nonempty successful SELECT with width w, the consumer requests capacity for Nw term IDs and charges actual vector capacity. It writes Nw cells after initialization. At most one frontier reservation coexists with the final array. With A available bytes the charged walk capacity is c = max(1, min(65,536, floor(A / 128) − 8)). The reservation requests 128(c + 8) bytes or declines. The direct case adds zero frontier bytes. COUNT stops after the first pass with one scalar and allocates no projected Cartesian buffer. As with the existing path operator, these are reservation limits on logical storage. Snapshot cursors, decoding, storage caches, fixed stack arrays, allocator rounding and delivery buffers have separate lifetimes. No whole-process memory bound follows.

The consumer uses checked u128 product and sum arithmetic. A local overflow remains provisional because a later component may be empty. The final unresolved overflow of terminal COUNT reports an error. SELECT rejects an unaddressable projection. Before resource fallback the candidate abandons its private buffer, even after some columns were filled. Cancellation and storage errors propagate. The candidate has no spill file or partial-output channel. Ordinary execution after refusal retains its own costs and limits. In particular a query whose first closure reaches the frontier limit may fall back even if a later direct posting was empty. There is no claim of optimal driver order.

## Controls

Two independent checks are available in addition to the [registered native panel](native.md). The normal test compares complete decoded results and serialized raw IDs with the unbudgeted evaluator. It includes repeated hidden witnesses, plus and star cycles, absent terms, exact lexical constants, shared blank IDs, order and slicing boundaries, aliasing, late storage errors, cancellation, resource refusal and an immediate retry. A single-byte shortfall is tested during the replay phase.

The longer generated check evaluates every pair of binary relations on two vertices and 32 choices of prefix, closure and direct direction, star or plus, and direct relation. Positive reachability on two vertices is exactly one or two hops. A separate loop therefore enumerates all assignments of the private intermediate without invoking a path traversal. It counts each intermediate once, then checks both the full visible multiset and the scalar. The expected denominator is 8,192 graphs with orientations, including 3,396 empty results and 1,428 results with repeated visible rows, totaling 12,576 projected rows.

```sh
cargo +1.100.0 test --offline --locked -p triplelight-exec --lib mixed_terminal
cargo +1.100.0 test --offline --locked -p triplelight-exec --lib --features rdf-12 mixed_terminal
cargo +1.100.0 test --offline --locked -p triplelight-exec --lib mixed_product_graphs -- --ignored --nocapture
```

The initial test build failed before it could execute either control. Its packet commitment check used `LowerHex` on an entire digest array. The fixed test formats each byte individually. The private error log has SHA-256 `99a3f2cd321a7fad04e1d0eed71a79ce1e0b06982d992f558857cb52e984fd38` and the initial test source has SHA-256 `2635f299bece32dde8cdd9462c72fc7e7b33e0129e98a43432e476039dfeed54`. The normal check and the generated check then passed in both feature configurations with the exact denominators above. Neither result measures real-world execution time.

### Frozen worker

[The release schedule](../../../bench/results/wd-product-bags/schedule.json) binds the native plan to Rust revision `d15fe550314fa537fe8a5f998e8ca29c4f21070e`. The syntax packet agreed with the Rust algebra recognizer on all 2,658 original requests in both configurations. Both recognized 103 and declined 2,555, with zero disagreements. The packet uses placeholder slots. It cannot establish that a live query selected this operator, completed, or returned the right answer.

The full executor library gate passed 537 tests with default features and 546 with `rdf-12`, each with twelve ignored tests. The packet check and generated enumeration were invoked explicitly. Both Clippy configurations passed. The structural check retained the one pre-existing finding. No experimental setting changed by default.
