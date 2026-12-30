# Protocol, counters and verification

## Reproduce the tables without a graph

Run these checks from this directory. Python uses only the standard library. The script reads the retained tables and checks rebuilt tables in memory.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror audit.py
python3.14 -IBS -Werror audit.py
```

[Source and rebuild instructions](../incidence-packed-source-01/README.md) and [worker methods](../incidence-packed-source-01/METHODS.md) describe the separate experiment that generates fresh worker records. Full execution requires the registered, validated and immutable images. The evidence checks here use recorded outcomes. They cannot independently recompute the underlying graph, its source hashes or the observed clock times.

## Population and reference

The [original storage receipt](../incidence-coarse-01/evidence/verified.json) identifies an image of 4,814,939,928 bytes. The row order is predicate, subject, object (PSO). The predicate, object, subject (POS) view groups positions by object. Each predicate has one frame. Of 8,604 input frames, exactly 4,339 use inverse positions (I). The [frozen plan](data/plan.csv.gz) determines eligibility by mode. The 4,265 forward and hybrid frames remain in the plan and reference table. Their counts never enter the timing denominator.

For one predicate P on an RDF set, let n be its triple count, g its number of distinct objects and d(x), e(y) its two degrees. The middle-edge identity in the [experiment](README.md) gives

    C(P) = Σ over (x,y) in P of d(x)e(y)
         = Σ over x of d(x)² + Σ over (x,y) in P of d(x)(e(y)−1).

Coincident bindings are legal. Neither distinctness nor inequalities between different variables are imposed. Simplicity of P gives n ≤ C(P) ≤ n². For the upper bound sum over all subject-object pairs instead of just the edges. The worker checks accumulation with unsigned 128-bit arithmetic. This identity does not cover projecting the bindings, graph patterns with shared leaves, path semantics or arbitrary filters.

An independent executable operated on the original SEG representation and produced [one reference answer per predicate](data/truth.csv.gz). The oracle works from the subject and forward-label columns. Its representation and traversal differ from the candidate's inverse positions. The trial compares the predicate, n, g and exact answer in plan order on every pass. The answer check uses individual values. Summing the answers serves only to describe this population.

| Commitment | SHA-256 |
|---|---|
| Coarse input | `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50` |
| Frozen plan TSV | `6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702` |
| Full SEG answer TSV | `92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58` |
| Selected answer rows without header | `6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04` |
| Prior guard trace | `cbe0b6184d1c053b98c2060a7da0be6843e5e461f3e9e037cb156193d21e9521` |

## What the four packed variants change

S gives each edge's subject in PSO order. E gives cumulative posting ends in object order. Each object and each block of 2ᵇ edge positions define a cell. A compressed histogram H describes its multiplicity. Each block has a lane of local inverse positions. The cell's positions follow the earlier objects in that lane. Once e(y) is known from successive ends, every edge in the cell has the same correction factor e(y)−1.

* The **guard** policy skips corrections for unit object degrees. A uniform-degree block contributes its degree times cell occupancy. A cell covering a complete block can use the block's total degree mass. A frame containing only unit object degrees requires only the base sum. A frame with constant subject degree d contributes d times the sum of squared object degrees. The scalar control uses these tests. For the remaining cells the kernel reads the local positions and probes a temporary array that recovers each subject's whole degree across block and tile cuts.
* **Stream** retains the packed S and E words while unpacking fields. Width-zero pages process constant or unit-slope ranges directly. A unit-slope E page may start with a non-unit difference. Consecutive equal S values across pages still form one run. H retains its most recently fetched word and charges a new fetch when a displaced word returns.
* **Anchors** defers singleton columns while scanning E. A column with zero correction still advances one lane. To skip several at once, the decoder consults existing walk offsets and sampled lane counts. It checks monotonicity, bounds, total advance and consistency with the skipped H length. Scalar decoding handles unskipped tails.
* **Joint** uses both mechanisms. Neither adds persistent fields to Coarse.

For q = ceil(n / 2ᵇ) > 1, one singleton H record costs s = bit_length(q−1)+1 bits. For a run [x,y), set z = g if y = g. Otherwise set z = R floor(y/R), where R is the frame's sampling stride. Require z > x and either a terminal jump or

    (z−x)s ≥ 64(2 + ceil(q(b+1)/64)).

At the end of a frame, known extents replace the anchor reads. The two-word allowance in the internal threshold covers the walk word and a possible extra sample word at a misaligned start. It does not guarantee a strictly smaller union of touched words. Skipped data cannot be authenticated by partial reads alone. This experiment relies on prior validation of the complete immutable generation.

## Counters, ablations and hidden work

The earlier trace contains a full inverse scan and the first guard implementation. This packet retains their individual records and the [original summary](seals/prior-report.json). That summary also preserves the exploration of a degree-mode pivot. Its mode-only and combined variants increased payload span against scan on 440 and 385 predicates respectively. The current scalar guard must reproduce every earlier guard row through `scratch_bytes`, except that its receipt allocation grew from 272 to 320 bytes per reserved predicate. The new timing control and the joint candidate use the same executable.

Each of the four current trace processes produced 4,339 records. Their variant numbers are 2 (guard), 6 (stream), 7 (anchors) and 8 (joint). The S, E, H and auxiliary anchor columns count 64-bit words. For channel c in {span, fetches} the byte measure is

    8 × (s_c + e_c + h_c + a_c + inverse_words).

Span counts distinct covered words per disjoint region. Fetches include repeated extraction after the policy's declared word reuse. Packed page descriptor reads belong to the axis. Lane accesses are monotone and full blocks start on word boundaries. A lane retains its last loaded word. Inverse words therefore carry the same charge in both channels. Each table excludes the common catalog charge of 8 × (4 + 19 × 8,604 + 18 × 4,339) bytes. Inclusive totals appear in the [trace report](seals/trace-report.json).

The [counter ledger](data/trace.csv) reports degree tile probes separately as 8 × (fields + neighbor_words) bytes. It prices logical probes. Real cache lines, vector writes, allocator traffic and external memory bandwidth are unmeasured. The `fields` count plus `equal`, `uniform`, `complete`, `singleton_frame` and `regular_frame` equals n. All four arms retain identical field, inverse-word, straddle, neighbor-word and guard-decision counts. Within the inverse frame population, 1,986 predicates require no inverse word under guard or joint.

The streaming arm saves 6,991,728,136 S fetch bytes, 1,233,575,760 E fetch bytes and 5,695,226,608 H fetch bytes against guard. This decomposition uses the counter columns. Separate S, E and H variants ran on the miniature only. The 2 × 2 interaction for any aggregate Y is Y(joint) + Y(guard) − Y(stream) − Y(anchors). The span interaction is zero. Repeated-fetch savings overlap. No per-component time was identified.

The verifier also uses a descriptor walk to check [axis coverage](data/geometry.csv.gz). A predeclared [sample](data/sample.csv) takes zero-based I-frame indices divisible by 97, restricted to g ≤ 8,192 and q > 1. On 28 frames with 82,815 object labels, the collection verifier reconstructed skip extents, auxiliary charges, H span, H value counts and scalar H fetches from sampled E metadata. The raw sample is omitted here. The public audit rechecks the sample membership and coverage. Independent reconstruction of the entire retained-word H sequence is confined to the miniature. The descriptor walk, sample checks and input hashes are outside worker times and payload counters.

## Clocks and losses

The [host receipt](seals/host.json) records Darwin arm64 and ten logical CPUs reported to the supervisor. The worker intervals within each stage do not overlap. The registered [timed schedule](seals/time-registration.json) was G₀, J₀, J₁, G₁. Each process mapped the same image and performed two full passes. The prior trace serves as a work invariant only. There was no controlled eviction. The image digest preceded acquisition. Neither pass qualifies as a verified cold-cache trial.

1. Each **kernel** clock wraps the predicate computation, including allocation and destruction of its scratch. Parsing the frame occurs outside this clock.
2. Each **pass** clock includes catalog processing, frame decoding, receipt allocation and buffering, the kernels, timing checks and answer bounds. It stops before the receipt table is printed. Every row repeats its pass clock. [timing.py](timing.py) checks equality and counts the clock once.
3. The supervisor measures **process** elapsed time from before launch through child collection. This includes mapping, checks, output and polling. The polling interval was 10 ms, with no hard scheduling bound. The process clock covers both passes. [clocks.csv](data/clocks.csv) separately reports pass minus kernel sums and process minus pass sums. Summed process durations exclude gaps between launches.

All four timed processes completed with zero status and no timeout. The trace deadline was 240 s per process, the timed deadline 420 s. The operation counters were zero in the 34,712 timed records. The 17,356 current trace records have zero timers. The same arm's first and repeat positions share a process. Each measured percentage is a ratio of summed durations. The [cohort table](data/cohorts.csv) reports joint minus guard. The percentages in the article divide this difference by the corresponding guard sum. Each percentile is the sorted frame time at one-based rank ceil(km/100) for m predicates in that cohort.

The peak working vectors cost 63,140,040 bytes. The reserved receipt heap costs 2,753,280 bytes. Their sum of 65,893,320 bytes excludes the mapping, OS cache, stack, allocator overhead and 64 KiB output buffer. The external timed worker RSS peaks were 3,625,402,368 bytes for guard and 3,595,272,192 for joint. Per-process RSS includes mapped pages and varies with residency. The two guard processes recorded no major faults. The joint processes recorded eight and sixteen. The trial does not identify why.

For every leg, position and predicate, subtract guard from joint. A positive difference is a loss and appears in [losses.csv](data/losses.csv). [recurrence.csv](data/recurrence.csv) counts how many times each predicate slowed down and sums work by that count. [largest.csv](data/largest.csv) ranks by signed cumulative difference over all four positions and keeps the largest ten. These are retrospective diagnostics. The predeclared comparison requires both the kernel sum and the whole pass to decrease in all four positions. It provides no confidence interval and no claim about a future workload.

## Adversarial checks

The [miniature](data/fixture-summary.csv) includes all 511 nonempty 3 × 3 relations, adversarial boundaries and repeated and sparse values. Its 538 I frames contain 40,144 triples. One additional F frame tests eligibility. All eight policies were traced once and repeated twice as functional checks. Those 12,912 records do not enter graph timings. The source kit calculates expected counts from the miniature edge lists, including a direct triple-loop check for at most nine edges. Its independent model predicts the counter rows. [Twelve malformed inputs](data/faults.csv) produced expected errors with exit status 1. The worker emitted either the header alone or, for the rejected image extent, nothing.

The [span counterexample](data/negative.csv) has 513 triples, 257 objects, b = 9, R = 64 and answer 208,193. The skip at [160,256) saves two H words but the two sampled lane positions start at bit 60 and need two words. The walk adds one more. Joint fetches fall from 6,632 to 944 modeled bytes while span increases from 856 to 864. Every positive span or fetch delta from the fixture's eight arms against guard is retained in [fixture-losses.csv.gz](data/fixture-losses.csv.gz). The full-size trace had no positive deltas on these two measures.

## Public evidence boundary

[The audit](audit.py) checks the original inventory commitments in [seals](seals/) and the report and registration digests. The two controlling SHA-256 roots are `cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930` for the trace and `c3bc78f27ba6279ce5b1dbaf9b8edc8da0a20f785e37fab32331e1d02b4fe0c8` for timing.

The compressed CSV tables preserve the exact decimal fields of the original worker TSVs. Read identifiers as integers to avoid rounding. Decompress gzip and replace delimiters with tabs to recover the original values and digests. For [fixture.csv.gz](data/fixture.csv.gz), split by worker and remove the worker column first. [evidence.py](evidence.py) verifies the input commitments and checks the restored worker streams against their original SHA-256 records. [work.py](work.py), [fixture.py](fixture.py), [timing.py](timing.py) and [totals.py](totals.py) rebuild the derived tables. The original inventories refer to private capture files. They document provenance and are separate from the distributable package's [checksum list](SHA256SUMS). No raw graph image, sampled axis payload or executable is distributed here.
