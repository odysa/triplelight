# How the count avoids expansion

For a single fixed predicate P in a default RDF graph, the worker specializes

```sparql
SELECT (COUNT(*) AS ?count)
WHERE { ?x :P ?a . ?x :P ?y . ?b :P ?y . }
```

Let u(x) and v(y) be subject and object degrees for P. Each middle edge (x,y) admits u(x) choices for a and v(y) for b, independently. Triple aliases may coincide. Therefore C = Σ_(x,y) u(x)v(y). This counts solution mappings with bag multiplicity after duplicate input triples are removed. Bounds n ≤ C ≤ n² follow because each outer-edge pair determines at most one middle edge in a simple relation. Multiplication and accumulation in the join use checked u128 where the terms could exceed u64.

```mermaid
flowchart LR
    A[Validated SEG] --> B[Original S and forward labels F]
    B --> C[Stripe counts and independent bag sums]
    A --> D[Verified Coarse construction]
    D --> E[Subject runs and block weights]
    D --> F[Object degrees and block histograms]
    E --> G[Base plus residual corrections]
    F --> G
    D --> H[Selected inverse slots]
    H --> G
    C --> I[Exact per-predicate comparison]
    G --> I
    J[Frozen layout roster] --> I
```

## Independent answer path

The [SEG oracle](oracle/README.md) partitions object labels into stripes of at most 24 × 2²⁰ values. Each stripe first counts labels in F. A second scan of S and F accumulates the observed in-stripe degrees for every complete subject run and multiplies by its full length. Each edge belongs to exactly one stripe and all subject multiplicities remain global. This uses at most 96 MiB of u32 degree counters. It does extra scans on skewed large predicates. The oracle validates E and the shape of the original inverse but neither supplies counts. It does not consult the Coarse plan or the candidate. The collector later selects the fixed I roster, checks every output in numeric predicate order, and rejects a missing or extra row.

## Inverse path

The [Coarse construction](../incidence-coarse-source-01/METHODS.md) orders subject slots by subject then object for each predicate. Split n slots into q = ceil(n / 2^b) blocks, allowing a short last block. Each inverse block is a lane of b-bit local slot numbers in object order. For an object y, a histogram identifies how many consecutive fields belong to each lane. A cursor per lane gives their starting positions without a new persistent index.

Use the decomposition

```text
C = Σ_x u(x)² + Σ_y (v(y) − 1) Σ_{x adjacent to y} u(x).
```

The first term is the cost of assigning unit object degree to every edge. The [degree reader](candidate/degree.rs) stores run starts in 64-slot bitmasks plus two surrounding positions. A subject crossing a page, tile or block retains its complete degree. When every v equals one, return the first term immediately. When u is constant d, return d Σ_y v(y)². Otherwise advance each lane by the cell count, even when its weight need not be read. Unit v gives zero correction. In a uniform block, multiply the count by the common u. If the count equals the number of distinct subjects touching that block, RDF simplicity forces one occurrence per subject, so use the sum of their full degrees. All remaining cells [read inverse slots](candidate/join.rs) and resolve degrees from the tiles. The rank of a lane cursor is the cumulative count of preceding objects, including skipped ones. This invariant and final lane exhaustion give the same weighted sum as a complete inverse scan.

## Packed arithmetic

* [S and E](candidate/stream.rs) use a 64-bit reservoir. A field that crosses a word consumes the remaining low bits then takes the deficit from the next word. Width 64 reads a whole word. Width zero emits a constant or unit-slope span without fetching payload. In an increasing E span the first degree is the first endpoint minus the preceding page's endpoint. Only subsequent differences are necessarily one. A rising S span may start by continuing the preceding subject.
* [Histogram H](candidate/histogram.rs) has no data for q = 1. Otherwise let d = v(y), m = min(d, q−1), M = max(d, q−1) and w = floor(log₂(M/m)). The m monotone values are block IDs for d < q, otherwise cumulative block ends excluding the last. Their low fields occupy mw bits. The high bitmap uses m + floor(M/2^w) bits. For zero-based rank i and set-bit position t its value is (t−i)2^w plus low field i. A single cached word helps adjacent reads. Straddles retain the latter word.
* A singleton has exactly s = floor(log₂(q−1)) + 2 histogram bits when q > 1. For a maximal unit-degree interval [x,y), [the jump policy](candidate/join/postings.rs) sets z = g if y is the final object boundary g and z = R floor(y/R) otherwise, for sample stride R. Skip [x,z) only if z > x and either z = g or (z−x)s ≥ 64(2 + ceil(q(b+1)/64)). Otherwise visit the records normally. The final partial interval [z,y) always uses normal decoding when a jump occurs.
* For an interior jump the walk word at z/R−1 must match the expected histogram position after advancing (z−x)s bits. Read q successive (b+1)-bit lane counts from the corresponding sample, rejecting backward or overflowing positions and any total increment other than z−x. A terminal jump uses known lane lengths and the histogram end. All skipped terms have zero residual. These checks rely on an authenticated, previously validated immutable producer image. They do not authenticate skipped data in isolation.

## What counters mean

Trace runs compare guard, stream, anchors and joint under the same executable. Their two factors are sequential extraction of S, E and H, and singleton jumps. The separate subjects, ends and hist arms are checked on synthetic inputs. Four timed processes use guard, joint, joint, guard, with two passes each. Timing disables work counters. Only the combined change has a full timing comparison.

Logical payload bytes equal eight times the sum of S, E, H, auxiliary and inverse word charges. Span counts distinct covered words. Fetches charge repeated source reads under each policy. Catalog words, scratch allocation, output receipt space and operating-system RSS are separate. A word fetch need not cause a memory transfer. An adverse synthetic case skips 96 singleton records from object 160 to 256. It saves two whole H words while reading three auxiliary words, increasing span by eight bytes. Keep this regression even if fetches decrease.

The historical [acquisition](acquisition/README.md) verifies the complete prior guard, descriptor-level fast spans for all frames and independently reconstructed skip behavior for 28 predeclared real frames. The full register-cache sequence is modeled exactly only on the tiny cases. One controlled layout and one join pattern cannot establish performance for arbitrary SPARQL workloads.
