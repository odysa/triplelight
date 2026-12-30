# A lane changes the order of work

The [candidate](../incidence-lanes-source-01/README.md) changes the order of inverse lookups for one specialized scalar count. The [previous packed reader](../incidence-packed-01/README.md) already reduced source-level fetches. Two large predicates accounted for most of its observed time losses. Those observations motivated this routing rule. Every arm here uses the same newly built binary on the same authenticated [Coarse layout](../incidence-coarse-source-01/METHODS.md). The previous recordings are work references only.

## Question and independent answer

Bind the same predicate IRI to `ex:P` in each pattern and repeat the count separately for every inverse-mode predicate.

```sparql
PREFIX ex: <urn:example:>
SELECT (COUNT(*) AS ?count) WHERE {
  ?x ex:P ?a .
  ?x ex:P ?y .
  ?b ex:P ?y .
}
```

On a single RDF set each middle edge (x,y) admits exactly u(x) choices of a and v(y) choices of b, where u and v are the subject and object degrees for P. Triple aliases may coincide. This gives

```text
C = Σ_(x,y) u(x)v(y)
  = Σ_x u(x)² + Σ_(x,y) u(x)(v(y)−1).
```

The join accumulates the first term by subject runs. A singleton object needs no correction. A homogeneous block or a posting covering every subject in a block can supply a closed-form weight. The inverse is needed for unresolved corrections. The actual result is at most n², because an outer pair of triples determines at most one middle edge.

The [independent oracle](../incidence-packed-source-01/oracle/README.md) counts objects from original SEG forward labels in bounded stripes. It weighs complete subject runs by the sum of their in-stripe object degrees, then sums over stripes. This path does not decode Coarse. The [plan](receipts/freeze/plan.csv.gz) and [answers](receipts/freeze/truth.csv.gz) cover all 8,604 predicates. Select mode I before joining the answer rows to any trial. A wrong answer, changed order or missing predicate invalidates a pass. The 4,265 predicates in other encodings remain outside the speed comparison.

## How the stage works

```mermaid
flowchart LR
    A[Object degrees and block counts] --> B{Resolved by a guard?}
    B -->|Yes| C[Add known correction and queue zeros]
    B -->|No| D[Queue object degree minus one]
    C --> E[Per-block array of W integers]
    D --> E
    E -->|Full or final stripe| F[Read inverse slots for nonzero weights]
    F --> G[Multiply by subject degrees and accumulate]
    H[Subject run boundaries] --> G
    H --> I[Sum of squared subject degrees]
    I --> J[Exact bag count]
    G --> J
    C --> J
```

A predicate with n edges uses blocks of B = 2^b subject slots and q = ceil(n/B) lanes. Each lane lists inverse slots in object order. One object can visit many lanes. The immediate path alternates between lanes as it visits the records. The staged path writes a u32 coefficient per position, separately in each lane. A full stripe drains immediately. A final partial stripe drains at the end. This adds no persistent index bytes.

For a lane with t positions consumed, after each full drain the prefix of length W floor(t/W) has been accounted for. The outstanding suffix has length t mod W and contains coefficients in posting order. A known contribution, including a sampled jump, consumes the corresponding positions using zero placeholders. When a stripe of length k ends at t, its position i addresses ordinal jB + t − k + i in lane j. The lane checks the resulting local slot against its actual length. Each unresolved term is added exactly once with the same operand as immediate evaluation, even at block or sample boundaries. Resolved terms cannot be added twice. The accumulator uses u128 and all coefficients fit in u32 under the frame bound. Correctness depends on a validated immutable producer image. No partial-read path can certify data it skips.

Every non-shortcut staged predicate pays 4qW bytes for the extra array, n slot writes, n slot reads and Σ_j ceil(length_j/W) drains. The logical charge for initialization and transfers is 4qW + 8n bytes per invocation. Zero placeholders count. The inverse register survives each drain. No staged arm should change the chosen backend's inverse word count, straddles, tile probes or any other source counter. Those are checked **per predicate**. Larger batches could change locality, instruction scheduling or prefetch behavior. The experiment has no hardware counters to distinguish those explanations.

## Routing and contrasts

Use only frame size n, object count g and block exponent b. Simple chooses the packed joint reader when 4g > n and the scalar guard otherwise. Hybrid uses joint plus staging if b = 18, n ≥ 2²⁶ and 4g < n. Otherwise it follows simple. Equal quarter density selects guard. A whole-frame singleton or regular-degree certificate can finish before stage allocation.

| Schedule | First leg in process order | Second leg |
|---|---|---|
| time | guard, simple, hybrid256, hybrid2048 | reverse |
| stages | joint, stage256, stage2048 | reverse |

The primary comparisons are simple versus guard and each hybrid versus simple. The latter two change both the source backend and staging on the selected pair. Hybrid2048 versus hybrid256 compares widths under fixed routing. In the separate stages schedule, joint versus either forced stage isolates staging while fixing the backend. Compare within schedule only. Full work traces also include stream and anchors. Neither has its own timing arm here.

Each process runs one first pass and one immediate repeat over its mapping. Pair positions within the same leg, first against first and repeat against repeat. A clean win requires smaller total kernel and pass clocks at all four positions. Process order reverses once. The four paired positions are correlated. They cannot rule out drift, interference or shared cache effects.

## Reading the tables

* [Pairs](data/pairs.csv) sums four pass clocks or four kernel totals. Reduction is 100 × (baseline − candidate) / baseline for total pass time. Every signed delta elsewhere is candidate minus baseline. A positive delta denotes a slowdown or extra cost. Loss counts cover four positions per predicate. A predicate may contribute multiple losses.
* [Passes](data/passes.csv) preserves both legs and pass positions. Nearest-rank p50, p95 and p99 refer to paired per-predicate kernel deltas within one position. Rows per second use selected triples divided by pass duration. Kernel clocks include scratch allocation and destruction but exclude parsing. Pass clocks include parsing and receipt buffering, with output outside the pass. [Resources](data/resources.csv) include process launch, output and polling overhead. Maximum RSS includes mapped pages. Faults come from wait4.
* [Medians](data/medians.csv) sorts the four observations separately for each column and averages the two central values, preserving half-nanoseconds. The paired delta median uses differences before taking the median. Subtracting two marginal medians can give another number.
* [Cohorts](data/cohorts.csv) starts each contrast with a disjoint partition. The two selected predicates appear separately. Remaining active predicates allocate a stage under forced staging. Shortcuts do not. The later heavy, other, simple_joint, simple_guard and all groups overlap the partition. The median of each frame's four-pass sum gives each predicate equal weight. The median of the four group totals weights expensive predicates more heavily.
* [Work](data/work.csv) distinguishes distinct payload span from source fetches under the reader's reuse model. Both exclude catalog, degree tile probes, scratch and stage traffic. The combined source and stage charge adds initialization and transfers only. The recorded peak sums the largest live frame scratch and the preallocated receipt array. These logical models cannot measure physical memory traffic or peak RSS.
* [Largest losses](data/largest.csv) gives the twelve largest positive changes per pair and position for inspection. Complete loss files are linked from the [results](README.md). Numeric pair IDs restart for each schedule and map through [pairs.csv](data/pairs.csv). In those files pass 0 means first and 1 means repeat. Preserve predicate IDs as strings or unsigned integers when importing into spreadsheets.

The host reports arm64 Darwin with 10 logical processors. Every acquisition includes digest checks outside the measured pass. Cache state is uncontrolled and likely warm. This is a single-image, single-count experiment. It provides no HTTP latency, general embedded query timing, cold-cache result, ingestion rate or cross-engine comparison.
