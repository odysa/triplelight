# A single object stream with weighted transposition

TripleLight research prototype A, Level 4. The [executable and index](../bench/vldb/unified/succinct/) implement an immutable set of opaque RDF ID triples. The production storage format, defaults and SPARQL planner are unchanged.

## Research question

Can a reverse join avoid both an explicit inverse edge permutation and an inverse traversal per matching edge? First collapse each distinct subject–predicate pair to one row. Transpose *rows* before assigning them unequal lengths. Store the sole object sequence in the order induced by that transposition. A subject boundary then maps to a reverse result boundary using ranks and two expansions. This permits range restriction and intersection counts without allocating the reverse posting list.

The useful invariant is the change of unit from groups to edges **between** two stable maps. A one-edge-per-row model gives wrong answers on ordinary RDF graphs. An object list stored in original subject order would lose the contiguous predicate slice needed by the second map.

## Architecture

```mermaid
flowchart LR
  subgraph before["Native comparison store"]
    I["Input IDs"] --> S["SPO index"]
    I --> P["PSO index"]
    I --> O["OSP index"]
    I --> Q["POS index"]
  end
  subgraph after["Isolated succinct prototype"]
    U["Three ordered local ID maps"] --> A["A · groups in SP order"]
    A --> X["X · one P per SP group"]
    X -->|"stable partition by P"| B["B · lengths in PS order"]
    B --> Y["Y · one O per edge in PSO order"]
    Y --> D["Object ranks and stable PS occurrences"]
    D -->|"inverse select"| B
    B -->|"inverse select"| X
    X -->|"group ownership"| A
    D --> J["Reverse range and intersection"]
  end
```

The first subgraph depicts the production comparison on the two training dumps. Each native artifact contains four materialized triple orders. In the prototype, arrows denote transformations of integer positions. There are no persisted arrows, pointers to edges, cached permutations or object posting replicas.

## Specification

Write `n` for distinct triples, `m` for distinct (S,P) groups and `s,p,o` for role alphabet sizes. All positions and dense ordinal codes are zero-based. All intervals are half-open. Distinct ascending IDs per role define independent order-preserving maps. Numeric ordinal equality across *different* roles does not imply RDF term equality. Zero and the maximum unsigned 64-bit integer are ordinary IDs.

1. Scan ascending SPO, discarding adjacent duplicates. In ascending SP order, `A` is a length-`m` bitvector with a one at the first group of each subject. `X` is the length-`m` predicate code sequence. Within one subject its labels are strictly increasing.
2. At each layer of `X`, record the current bit for every position and stably partition zeros before ones. Consume bits from least significant to most significant. At the terminal layer the groups are in PS order, by LSD radix sorting.
3. `B` is a length-`n` bitvector with a one at the first edge of each group in **PS** order. Each row is nonempty. A group’s length is the difference of neighboring one-selects. The row payload is its strictly increasing sequence of object codes.
4. Concatenate these rows once. Store the resulting length-`n` sequence `Y` as a second wavelet matrix, this time consuming the most significant bit first. Numeric descent is now possible for object intervals. Equal object occurrences remain in their original PS order, even though different labels occupy bit-reversed terminal order.
5. A constant alphabet needs no matrix levels. Each matrix label is then zero and both positional maps are identities. An empty relation has three empty alphabets, no layers and no groups.

For a group-start vector `V`, define `cut_V(i) = select1(V, i)`, extended by the vector length at one past the final group. Its inverse owner at position `j` is `rank1(V,j+1)−1`. Write `A(i)` and `B(i)` for the two cuts. Rank is exclusive.

At a matrix layer with `z` zeros, define `f₀(i) = i − rank1(i)` and `f₁(i) = z + rank1(i)`. For matrix `M` and fixed label `a`, let `M_a(i)` compose the layer maps along that label’s bits. The result is an **absolute terminal cut**, including the offset of its label. Using a source item’s own bits instead maps its position to the terminal occurrence. At inversion the terminal side of `z` reveals the bit, and selecting the corresponding occurrence recovers the previous position. There is no terminal-to-source array.

### Example

For triples `(0,1,3), (0,1,9), (1,0,9), (1,1,9), (2,0,3)`, the SP rows are `01, 10, 11, 20` and their labels are `1,0,1,0`. Transposing groups gives `10, 20, 01, 11`. `A = 1011`, `B = 11101` and the object stream before ordinal coding is `9,3,3,9,9`. For predicate 1 and object 9 the matching subjects are 0 and 1. The boundary before subject 1 maps through `A` to group cut 1, through `X₁` to PS cut 3, and through `B` to edge cut 4. The first four edge positions include two nines, one from predicate 0. Subtracting the cut at subject 0 cancels that occurrence and leaves exactly one match below subject 1. Omitting `B` would incorrectly use edge cut 3.

## Proof and operators

**Stable interval lemma.** For a fixed label `a`, items in a source interval `[l,r)` bearing `a` occupy exactly `[M_a(l),M_a(r))` in stable order. A stable binary partition maps the matching items to exactly the interval of their two ranks plus the appropriate offset. Apply this observation once per bit. Filtering by all bits identifies exactly that label, proving the lemma. Reversing every partition by select is a bijection on positions.

**Lossless reconstruction.** A group ordinal in `A` determines its subject by owner and its predicate and PS ordinal by forwarding through `X`. Adjacent cuts of `B` identify exactly the group’s sorted objects in `Y`. Groups cover the entire edge sequence once because the first map bijects groups, every row is nonempty, and adjacent cuts partition `[0,n)`. Conversely a terminal object occurrence inverted through `Y` identifies a PSO edge, whose `B` owner inverts through `X` to the SP group and hence the subject. The per-role maps preserve both equality and order within a role. Duplicate collapse gives set semantics.

**Weighted subject boundary theorem.** For fixed predicate `p` and object `o`, define

```text
C[p,o](x) = Y_o(B(X_p(A(x))))
N[p,o]([a,b)) = C[p,o](b) − C[p,o](a)
```

Then `N` counts exactly the subjects in `[a,b)` adjacent to `o` under `p`, and the corresponding terminal interval lists them in increasing subject order. Applying the lemma to the SP interval selected by `A` gives a contiguous PS interval for `p`. Expanding its cuts through `B` includes every edge of those groups, regardless of row length. The second lemma application restricts to `o` while retaining the PS order. No subject repeats in this final interval since every triple is distinct. Thus the formula is exact and `0 ≤ C(x+1)−C(x) ≤ 1`. In particular, subject seek can project its lower bound to the stable stream without scanning earlier answers.

**Reverse intersection.** Maintain one subject interval and its corresponding terminal slices for two PO bindings. A zero length proves emptiness. If either length equals the interval width, that side contains every subject there, so the answer is exactly the other side. Two identical nonempty terminal slices also imply equality because an occurrence belongs to one triple. COUNT can add the surviving cardinality in constant time. Enumeration visits the surviving ordered subjects. Otherwise bisect the *subject* interval, transform its midpoint independently by each `C` and recurse left then right. At a smaller slice of at most eight entries, invert its positions and test the other binding by exact lookup. The split partitions the answer without duplication. The base cases are exact and interval width decreases strictly, proving termination, order and correctness. Dense enumeration similarly bisects at 16 or more hits covering at least one quarter of the current band. These thresholds are engineering choices. The theorem holds for any terminating split strategy that checks its leaves exactly.

**Forward intersection.** Two SP bindings give two ordered distinct object rows. Descend their object matrix intervals synchronously by label prefix. A missing branch prunes both inputs. A cardinality equal to `2^remaining_bits` proves that the row covers that entire code interval, permitting the analogous COUNT shortcut. Unused codes in a partially filled alphabet cannot trigger a false certificate. Equal nonempty spans give equal descendant sets. Visiting zero children first preserves numeric order.

**Remaining cases.** SO bindings drive from the smaller of subject group count and global object frequency. The former route scans P labels in ascending order and checks the row’s object rank. The latter scans stable PS occurrences of the object and keeps the fixed subject. Both produce distinct ascending predicates. Other intersections merge tail IDs after translating through the relevant alphabets and buffer the first ID sequence. They reconstruct no full triples.

| Requested order | Prefix of length one in A1–A4 | Two fixed keys |
|---|---|---|
| SPO | Iterate SP groups and their sorted O rows | SP gives one physical row |
| PSO | Restrict SP groups by S cuts and project through `X_p` | PS gives that same row |
| POS | Descend `Y` over one P slice by increasing O and recover stable subjects | PO uses `C` |
| OPS | Clip P boundaries, then iterate fixed O in terminal PS order | OP uses `C` |
| SOP | Gather and sort matching (O,P) pairs per S | SO uses the smaller candidate side |
| OSP | Gather and sort matching (S,P) pairs per O | OS uses the same candidate choice |

For an unbound leading column iterate its ordered alphabet inside the requested band. For exact triples test row presence and a nonempty object rank interval. For SP seek, the number of objects below the requested lower bound is the offset in that sorted row. All sinks may stop at their first result. Sorted-prefix synthesis still pays its up-front preparation cost. Total count and P, O, SP and PO degrees use interval lengths. S degree sums the weights of its SP groups. SO count runs the candidate filter.

## Space and time model

Let `w(k)=ceil(log₂ k)` for `k>1` and zero otherwise. The core information-bearing bits before word rounding are

```text
m(1 + w(p)) + n(1 + w(o)).
```

Each bitvector of length `L` takes `8 ceil(L/64)` payload bytes and `8 ceil(L/512)` navigation bytes. Multiply by `1+w(p)` for the `m` vectors and `1+w(o)` for the `n` vectors. This is a fixed sampling overhead close to one eighth on long vectors. The title “succinct” describes the data structure family. The prototype does not establish asymptotically vanishing redundancy. Independent navigation maps, descriptors, rounding, magic and a checksum are counted in the serialized image. No extra terminal select array is stored. A4 fits three 128-bit partial populations into the existing 64-bit sample for vectors of at most `2³²−1` positions. Longer vectors use full-width samples. A checked linear prediction precedes a binary predecessor search. Predictions affect speed only.

A1 and A2 use contiguous offsets or explicit sorted 64-bit local maps. A3 and A4 also use arithmetic progressions, a tiny missing-ID list for nearly complete intervals, a rank bitmap for compact universes and Elias–Fano for sparse offsets when smaller. The latter stores the low `ℓ` bits and unary high positions `i + (offset_i >> ℓ)`. Choose `ℓ = 1 + floor(log₂(floor(max_offset/k)))` on the sparse branch with `k` entries. The high vector has fewer than `2k` bits. All remapping bytes are billed to navigation. The external dictionary mapping RDF terms to opaque IDs is separate.

**Lower bounds.** For fixed allowed role universes `s,p,o` and arbitrary sets of `n` triples there are `binom(s p o,n)` possible relations. A fixed-length worst-case code needs at least the base-two logarithm of this number. If the ordered positive row lengths `d₁…d_m` are supplied, choosing the occupied cells and their object subsets gives `binom(s p,m) × ∏ᵢ binom(o,dᵢ)` relations. Without supplied weights, sum over all compositions of `n` into `m` positive parts at most `o`. These counts assume allowed universes and do not require every label to occur. They quantify missed savings on long sorted rows. Even the object sequence alone costs `n w(o)` bits here. Arbitrary silent ID remapping is not free. For example a role’s arbitrary size-`k` subset of the full 64-bit domain has `binom(2⁶⁴,k)` possibilities. Two independent high-entropy roles can exceed a 12 B/triple goal before any navigation or lexical dictionary. Structured or shared vocabulary changes this bound.

Let `R` be one bitvector rank and `T` one select. The implementation uses `R=O(1)` fixed-size word probes and `T=O(1+log(1+n/512))` with a bounded in-block scan. Let `P=w(p)` and `O=w(o)`. The following costs exclude mapping raw IDs, whose binary search or bitmap/EF navigation is charged separately.

| Operation | Upper cost |
|---|---|
| Forward group and edge | `O(P R + T + O R)` from an SP ordinal |
| Invert terminal occurrence | `O((P+O) T + R)` |
| Exact, SP lower bound or reverse cut | `O((P+O) R + T)` |
| Reverse seek | Two cuts and at most one inverse on a sparse band, plus up to logarithmically many dense subdivisions |
| S, P, O degree | `O(d_S (P R+T))` for `d_S` SP groups, `O(P R+T)`, `O(O R)` respectively |
| SO candidates | At most `min(d_S, frequency(O))` candidate checks, each bounded by a forward test or inverse |
| SPO scan | `O(s T + m(P R+T) + n O R + n)` |
| PSO scan | `O(p P R + m(P T+R+T) + n O R + n)` |
| POS or OPS scan | `O((p+o)(P+O)R + (p+n)T + n((P+O)T+R+1))` in the sparse case |
| SOP or OSP scan | Underlying traversal plus `O(Σ dᵢ log(1+dᵢ))` sorting and peak `O(max dᵢ)` pairs for degrees of the leading key |
| SP join | Two row lookups plus `O(R)` per visited pair of matrix nodes, at most `O(1+min(d₁,d₂) O)` nodes |
| PO join | Two cuts per visited internal subject node, at most `O(1+min(d₁,d₂) log(1+s))` nodes, with up to eight inverse/member probes per sparse leaf |

The PO bound concerns cardinality. Enumeration adds output conversion and any required inverse visits. Both direct joins hold a depth-bounded recursion stack. Other joins buffer up to the left degree. There is no constant-time select assumption, universal worst-case optimality result, or transfer of a bound for a graph traversal to storage probes.

**Construction.** The API receives resident sorted SPO. The builder coalesces duplicates, collects labels, sorts local P and O vocabularies and counts edges per predicate. A further linear pass scatters object ordinals into disjoint predicate regions. Stability within a predicate preserves S and then O. Binary matrix levels reuse ping-pong ordinal vectors. Work after SPO sorting is bounded by `O(n log n + m P + n O)` plus reading input duplicates. Temporary space is linear, including at most two full ordinal arrays for each matrix under construction, label maps, row positions and frequencies. The builder performs no external writes. The driver’s sorted input, reference sorts, query checks and image copy are in process memory.

For external construction, the proposed schedule is to stream-deduplicate SPO once, count predicate weights, partition the object ordinal stream by predicate or radix bucket while retaining order inside each bucket, then stream consecutive stable partitions for the two matrix builds. With bounded fanout `F` the partition routing can require `ceil(log_F p)` passes and the basic binary construction still moves `m P + n O` ordinal words per direction. Dictionary-to-ordinal translation can require separate external joins. This is a cost warning and a design sketch. These passes have not been implemented or measured at billion scale. Fewer sorted triple files alone do not imply faster ingestion.

**Locality.** Stable terminal ranges favor contiguous result generation. Rank/select repeatedly visit different matrix layers, and inverse selection can probe many nonlocal directory pages per output. A contiguous logical interval can therefore cause substantial read amplification. The benchmark charges nominal vector bytes per inspected 64-bit payload, sample or map word, including repetitions and failed predictions. Compact scalar descriptors loaded at open, arithmetic, call frames and intermediate cursor state are excluded. `decoded` counts full RDF ID rows reconstructed at emission. `buffered` counts appended IDs and gathered ordinal pairs, `sorted` counts the submitted pairs. Counts and direct joins can answer with zero complete triple decodes. These counters do not measure filesystem I/O, cache misses or CPU cycles.

## Research context

The closest comparison is [WaterFowl](https://arxiv.org/pdf/1401.5051). It already associates subject boundaries with a predicate wavelet tree and uses object wavelet trees over a preorder traversal of a subject-rooted forest. [HDT-FoQ](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf) already uses a predicate wavelet tree over SP groups and adds separate OP-S navigation. [Hexastore](https://www.vldb.org/pvldb/vol1/1453965.pdf) shares terminal lists between orders. None of bitmap delimiters, one predicate occurrence per SP row, shared terminal lists or wavelet-encoded objects constitutes a novelty claim here.

* [RDF-3X](https://www.vldb.org/pvldb/vol1/1453927.pdf) provides six compressed orders and aggregate indexes. [Compressed RDF tries](https://pages.di.unipi.it/pibiri/papers/RDF19.pdf) exploit monotone integer coding and cross-order structure. [CompactLTJ](https://link.springer.com/article/10.1007/s00778-025-00945-5) studies compact ordinal tries and switching between them.
* [The Ring](https://aidanhogan.com/docs/ring-graph-wco.pdf) already derives six orders from cyclic navigation and uses wavelets in joins. [RDFCSA and its LTJ extension](https://lbd.udc.es/Repository/Publications/Drafts/1763133134795_rdfcsa-wco-InfSys26.pdf) use suffix-array navigation, with SPO and OPS structures in the extension. [BWT indexes for optimal joins](https://drops.dagstuhl.de/storage/01oasics/oasics-vol131-manzinis-festschrift/OASIcs.Manzini.14/OASIcs.Manzini.14.pdf) analyze permutation and rotation covers. Our row contraction changes stream cardinality. Its expensive SO and synthesized access orders prevent interpreting it as a counterexample to bounds about efficient full-cardinality order covers.
* [Compact binary relations](https://barbay.cl/Publications/2013-IC-CompactBinaryRelationRepresentationsWithRichFunctionality-BarbayClaudeNavarro.pdf) and [wavelet matrices](https://users.dcc.uchile.cl/~gnavarro/ps/is14.pdf) supply the underlying sequence operations. [BitMat](https://www.cs.rpi.edu/~zaki/PaperDir/WWW10.pdf), [TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf) and [k²-Triples](https://arxiv.org/abs/1105.4004) establish compressed bit-matrix joins, auxiliary incidence summaries and hierarchical predicate partitions respectively.
* [Prejoining on compact graphs](https://users.dcc.uchile.cl/~gnavarro/ps/grades26.pdf) accelerates joins by combining selected subsets before the main operation. Prejoining, interval intersection, recursive bisection, saturation certificates, Elias–Fano coding, sampled rank, binary select, and stable sorting are established ideas.

The candidate contribution to investigate is the weighted transposition invariant and its consequence for *both* subject seek and output-independent reverse COUNT. The same terminal order simultaneously addresses point lookup, rank-only interval slicing and equality/density certificates. This literature review has not established first priority. A stronger evaluation should compare against a subject-ordered second wavelet layout with a separate reverse mapping, a mature Ring implementation, and both independent and shared native indexes on the same inputs.

## Reproduction and measurements

The [standalone driver](../bench/vldb/unified/succinct/main.rs) can build, serialize, reopen and independently check all six output orders. It tests adjacency, seek, degree, exact membership and ID intersections against sorted references. The [test suite](../bench/vldb/unified/succinct/tests.rs) covers all 256 binary relations on IDs 0 and `u64::MAX`, duplicate input, absent keys and bands, mixed-order intersections, sink stop, sample boundaries, skewed weights, packed alphabets and accidental image corruption. Readers accept trusted same-version images. The checksum is for accidental corruption. Untrusted images and durability are outside its contract.

```sh
U=bench/vldb/unified/succinct
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 --test "$U/main.rs" -o /tmp/succinct-tests
/tmp/succinct-tests --test-threads=1
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 "$U/main.rs" -o /tmp/succinct
/tmp/succinct uniform 1000000 128
/tmp/succinct @/path/to/citations/rows.bin 352807 512
python3 "$U/evidence.py"
python3 "$U/evidence.py" --revision a4 --fixture repeated --output /tmp/replay-repeated
```

[Rust source revisions and audit](../bench/vldb/unified/succinct/evidence.py) and [CSV records with process measurements](../bench/vldb/unified/succinct/results/) are included. A replay needs the original commits available locally, writes to a new output directory, and checks reported work, answer cardinalities and image size. The driver itself checks every emitted ID against an independent reference. A1 and A2 predate file input, so their real-graph replays use driver `7751863f` with the original index modules. Raw binary dumps are sorted distinct little-endian triples of three unsigned 64-bit IDs. Actual input files are verified by SHA-256 in the replay.

| Revision | Isolated change from preceding revision | Wire image |
|---|---|---|
| A1 `2f542435` | Single-copy matrices, sorted transpositions, direct SP intersection | TLSUCC01 |
| A2 `c4e24634` | Weighted reverse cuts, direct PO intersection and sparse/dense traversal | TLSUCC01 |
| A3 `9145746e` | Local alphabet compilation | TLSUCC02 |
| A4 `b5da5fdc` | In-sample partial populations and checked select prediction | TLSUCC03 |

These are successive controlled code changes. The ablation does not estimate all interactions among changes. One Apple M1 Max, 64 GiB, Darwin arm64, Rust 1.100.0, one process at lowered priority and one sample per cell. Other work was active on the host. The measurements are **exploratory**, with material scheduling noise. They are not a same-boot controlled GCP comparison. Builds start at sorted IDs and end at the resident index. Image write and open are timed separately. Each process includes generation or file read, independent sorts and all query checks. A process peak RSS includes the oracle. The driver writes no spill files. The samples use the newly opened in-memory image, without deliberate cold-cache eviction. Full scans include assertions in the sink. Timer percentiles are nearest rank over 128 synthetic or 512 real calls by operation. A scan has one timing. Queries draw their prefixes from deterministic samples of edges, thereby oversampling hubs. No timeout was configured. All 28 cells completed.

### Storage

| Fixture | Triples | A1/A2 bytes | A3/A4 bytes | A4 index B/triple | A4 build M triples/s | A4 process peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Uniform, five four-edge rows per subject | 1,000,000 | 2,742,528 | 2,742,528 | 2.743 | 3.54 | 75.6 |
| Repeated 1,024-wide neighborhood | 1,000,000 | 1,547,200 | 1,547,200 | 1.547 | 16.57 | 70.0 |
| Skew, one 125,000-subject PO hub | 1,000,000 | 3,271,160 | 2,820,776 | 2.821 | 6.71 | 78.8 |
| Tagged IDs with holes | 1,000,000 | 12,293,336 | 3,515,912 | 3.516 | 4.52 | 89.1 |
| Independent high-entropy 64-bit IDs | 1,000,000 | 20,221,064 | 15,899,696 | 15.900 | 2.73 | 116.9 |
| Gene Ontology projection | 71,496 | 628,960 | 195,624 | 2.736 | 8.51 | 9.2 |
| cit-HepTh projection | 352,807 | 1,183,512 | 805,456 | 2.283 | 9.51 | 29.5 |

Training projections use the native dictionary IDs from [GO basic, 2026-08-05](https://release.geneontology.org/2026-08-05/ontology/go-basic.obo) and [SNAP cit-HepTh](https://snap.stanford.edu/data/cit-HepTh.txt.gz). GO keeps five directed ontology relations. The citation projection has one predicate, so `X` requires zero layers. The measured native control has four indexes and no shared POS. Its native `index_bytes` includes metadata inside the index files. The dump wrapper's additional 96 bytes belong only to the interchange artifact. For storage comparison only, add the exact same dictionary and a 170-byte native manifest to each image. The prototype does not itself produce a compatible manifest.

| Projection | Native index B | A4 payload B | A4 navigation B | A4 framing B | Dictionary B | Native total B/triple | A4 illustrative total B/triple |
|---|---:|---:|---:|---:|---:|---:|---:|
| GO | 881,669 | 168,960 | 26,568 | 96 | 219,531 | 15.405 | 5.809 |
| cit-HepTh | 3,456,905 | 708,800 | 96,560 | 96 | 155,204 | 10.239 | 2.723 |

The measured index reductions of 77.8% and 76.7% concern these two low-predicate projections. A1’s explicit maps cost 459,920 and 474,632 navigation bytes respectively, including samples. The A3 reduction is largely a correction for that overhead. Large unstructured alphabets remain expensive. The sparse synthetic case still misses 12 B/triple even before a lexical dictionary.

### Weighted reverse cuts

Totals below are milliseconds over the entire set of sampled calls, with hits verified against independent sorted arrays. The comparison isolates A2’s operator change at identical serialized size.

| Fixture | PO seek A1 | PO seek A2 | PO common COUNT A1 | PO common COUNT A2 |
|---|---:|---:|---:|---:|
| Uniform | 0.250 | 0.320 | 0.507 | 0.318 |
| Repeated | 41.436 | 0.155 | 178.780 | 0.133 |
| Skew | 2,186.597 | 0.315 | 7,472.152 | 1.607 |
| Tagged | 0.349 | 0.374 | 0.596 | 0.348 |
| Sparse | 0.741 | 0.472 | 0.906 | 0.350 |
| GO | 7.331 | 1.279 | 32.939 | 9.275 |
| cit-HepTh | 43.199 | 1.289 | 156.386 | 41.148 |

On skew the PO seek workload fell from 2,134,812,680 to 747,720 nominal inspected bytes. PO common COUNT fell from 9,288,661,136 to 4,370,216 nominal bytes and from 1,501,435 buffered IDs to zero. These gains reflect a deliberately weak baseline that inverted every earlier match and an extreme full-support hub. GO’s 512 sampled PO intersections were all empty. The citation projection yielded 1,284 hits. No inference about absolute production speed follows.

**Failures and tradeoffs.** Uniform PO seek increased from 681,600 to 837,400 inspected bytes when adding the extra rank cut. POS full scans rose from 81 to 95 ms on GO and 422 to 686 ms on citations despite identical A1/A2 nominal read counts on both. A3 shrank tagged IDs but made sparse SPO scanning slower and increased sparse process RSS from 98.2 to 117.0 MiB relative to A2. A4 cut nominal reads, yet its first sparse reverse common COUNT took 13.572 ms total, against 0.392 ms in A3. An identical A4 replay took 0.323 ms, with exactly 616,392 nominal bytes in both A4 runs. Both measurements are retained. The [replay directory](../bench/vldb/unified/succinct/results/replay/) has A1 GO and A4 repeated and sparse replays. On citations A4 spent 4.02 s wall and 1.79 s user CPU across the process, illustrating why wall-clock outliers on this host cannot establish wins. SOP and OSP both still materialize one ordinal pair per edge over a complete scan. High-degree prefix seek can incur the entire prefix preparation cost. No single variant dominates these workloads.

## Integration boundaries

The prototype supports RDF graph set semantics on already interned IDs. Its binary intersections join distinct IDs. A conjunction with two fixed patterns sharing one variable can therefore be counted directly. For a larger basic graph pattern, conditional counts remain valid only under the same bound prefix. Multiplicities from independent private witnesses must be summed with their weights before a SPARQL aggregate. A full domain on one side alone certifies membership, not equal weight. In particular this implementation does not claim SPARQL multiset, unbound-variable, graph-name, blank-node scope, expression, inference or update semantics.

Forward and reverse positions are candidates for resumable CRJ cursors. A storage-level certified interval proves adjacency for a fixed predicate and endpoint. It cannot itself prove transitive reachability. The traversal would need to charge sampled cuts, inverse selections, query-local buffers and paused cursor state in addition to visits. A guarantee about visits need not imply one about bytes or time. HTTP, full SPARQL, CRJ composition, multiway execution, production ingestion, controlled cold-cache measurements and the billion-triple WDBench corpus remain outside the A1–A4 evidence.
## Mainstream reverse controls

The [reverse panel](../bench/vldb/unified/succinct/reverse_bench.rs) binds the native production adapter at `a0a97a7a` and the A4 library at `7d2fc03b` in one process. Separate processes exercise default native behavior and `TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive`. Native cache budget is 32 MiB. Two fully materialized POS-only controls share an array with one (P,O,offset) tuple per row and one 64-bit S per edge. Binary search chooses a key and a lower bound. Intersection uses either ordinary linear merge or exponential galloping with binary refinement. These arrays use 1,154,064 B on GO and 3,378,824 B on citations including vector capacities. They are specialized reverse-access baselines and provide no forward index.

A separate ordered-set oracle answers each probe before timing. All strategies execute the same deterministic 512 probes per stratum and check each result outside the timer. One primer is retained as round zero. Twelve warm rounds rotate measurement slots among three seek and four COUNT arms, with a common cyclic offset to query order. The tables report medians of within-round p50s in microseconds. The [CSV records](../bench/vldb/unified/succinct/results/reverse/a4/) include p95, p99, maxima, total per-call time, answer counts and observed native dispatch. Timing overhead is included. Sub-clock-resolution calls can register zero.

| Default native policy | Native | A4 | Array | Galloping |
|---|---:|---:|---:|---:|
| GO, existing seek target | 0.500 | 1.917 | 0.208 | — |
| GO, random lower bound | 0.333 | 1.875 | 0.187 | — |
| GO, edge-sampled common COUNT | 1.479 | 4.312 | 0.375 | 0.270 |
| GO, distinct top-64 COUNT | 2.791 | 63.667 | 0.583 | 0.583 |
| Citations, existing seek target | 0.646 | 2.104 | 0.291 | — |
| Citations, random lower bound | 0.521 | 2.167 | 0.270 | — |
| Citations, edge-sampled common COUNT | 5.479 | 21.333 | 0.750 | 0.562 |
| Citations, distinct top-64 COUNT | 10.896 | 340.166 | 3.041 | 3.166 |
| Citations, guaranteed overlap COUNT | 5.625 | 22.917 | 0.709 | 0.562 |
| Citations, equal-binding COUNT | 4.209 | 0.729 | 0.417 | 0.167 |

The skew win over A1 does **not** generalize to mainstream baselines. The A4 representation has low image size, but each inverse hop navigates many dependent levels. Frequent disjoint or sparsely overlapping high-degree rows defeat the saturation shortcut. Equality is a favorable control. The stronger native packed policy accepted 1,044 of 30,720 warm citation intersections and zero of 30,720 GO intersections, falling back for the remainder. No packed acceleration is implied for declined cases. The separately retained 32-query smoke runs do not enter the table.

```sh
U=bench/vldb/unified/succinct
python3 "$U/reverse_panel.py" > /tmp/reverse-summary.csv
python3 "$U/reverse_panel.py" --data /path/to/pilots --output /tmp/new-reverse-panel
```

The data root must contain `l4-pilot-ontology` and `l4-pilot-citations` with `db` and `rows.bin` from their native receipts. The replay verifies ID and dictionary digests, rebuilds the two source revisions in temporary directories and runs independently checked queries.

## A5 full-scan experiment

Revision `22e82ff2` keeps the A4 image. Complete unbounded scans can invert each bitplane using two ordinal arrays. Start at the last layer with zero suffix codes. For each layer, read its bits left to right and take the next reconstructed suffix from the matching zero or one run. Combine the suffix with this layer’s bit. Stable partitioning proves by backward induction that the resulting column is the original source sequence. The algorithm sweeps contiguous words once per layer and charges every ordinal written. The reconstructed P column gives every group’s PS position by stable counting. Additional transposition, sorting and bucket work is charged. The transient arrays are discarded on return. Seek and range visits stay scalar.

This revision restricts the sweep to 256–1,398,080 edges using a conservative 48 bytes per edge plus 1 KiB of fixed reserve under a 64 MiB transient budget. Larger relations use the earlier scalar path. This threshold limits the applicability of the experiment. It also avoids projecting a full-column gain onto billion-scale data. Even an early stop on an unbounded visit incurs preparation before its first result.

[All A5 records](../bench/vldb/unified/succinct/results/a5/) retain work and process costs. Citation POS fell from 818.6 to 66.2 ms and OPS from 1,076.7 to 36.9 ms. GO POS fell from 74.0 to 6.5 ms. The million-edge uniform process consumed 6.30 s user CPU with A4 and 0.71 s with A5, while peak RSS grew from 75.6 to 86.9 MiB. Its SPO sweep read 2,437,560 nominal image bytes and wrote 18,550,322 transient ordinal positions. This is repeated workspace traffic, not a count of simultaneously resident positions. The evidence audit includes this fifth revision.
## A6 segmented scans

Revision `f36e7697` retains the small image sweep and partitions larger relations up to `2³²−1` edges into windows of at most `2¹⁹` edges. Subject windows gather complete leading subjects, reorder requested runs by physical position and restore the requested order within that window. Physical PSO scans simply split the source range. Other reverse scans descend object prefixes until the selected stable interval fits. Inverse selection is necessary only through the prefix. The remaining matrix suffix is decoded in two contiguous ordinal workspaces. Prefix windows are disjoint in the primary order, so concatenating sorted windows requires no final merge.

A single oversized OSP object can trigger a complete forward membership pass over groups. An oversized SOP subject may require scanning the object alphabet. These fallbacks bound workspace but can repeat a large amount of work on adversarial graphs. Above the 32-bit ordinal limit full scans revert to the earlier scalar implementation. Window sorting charges all prepared ordinal triples, including those skipped by a subsequent early stop.

[Ten-million-edge uniform runs](../bench/vldb/unified/succinct/results/scale/) checked all 60 million emitted rows per revision and the existing point probes. A5 triggered its scalar fallback and A6 used windows. Both produced a 27,422,136-byte image. User CPU for the entire process changed from 120.87 to 36.20 seconds and peak RSS from 779.6 to 789.0 MiB including the retained input and independent sorted reference. In the A6 run, construction from sorted IDs took 1.574 s.

| Scan elapsed s | SPO | SOP | PSO | POS | OSP | OPS |
|---|---:|---:|---:|---:|---:|---:|
| A5 | 14.14 | 13.47 | 6.37 | 24.76 | 33.01 | 32.25 |
| A6 | 4.51 | 3.91 | 3.05 | 3.44 | 10.09 | 9.15 |

`evidence.py --revision a6-10m --fixture uniform --output /tmp/succinct-scale` reproduces the segmented trial. Replace `a6-10m` with `a5-10m` for the scalar control. High-prefix inverse selection and repeated sorting still limit reverse throughput. This is an in-memory sorted-input experiment.

## A7 wordwise reverse projection

Revision `0a47a2ab` adds a query-local alternative for reverse COUNT. A selected leaf interval starts as a mask of ones. Inverting a stable binary partition deposits consecutive child bits at positions of the requested bit in the parent. Repeating this step through `Y` gives a PSO edge mask `M`. It contains at most one selected edge per PS row. Let `E` mark the last edge of every row, least significant bit first. Compute

```text
H = E AND NOT (E − M)
row_mask = extract(H, E)
```

Each selected bit subtracts from exactly one end marker. Borrow propagates toward that marker and cannot cross it because every row contains at most one match. Unselected rows retain their marker. Carrying the borrow between consecutive words therefore yields exactly one cleared marker per selected row, even when a row spans many words. Extracting these marker positions gives the PS mask. Deposit through `X` and repeat the same contraction at subject boundaries, where a fixed predicate also gives at most one matching row per subject. Two such masks are aligned in global subject ordinal space, so popcount of their bitwise AND is the exact intersection count.

This experiment generalizes the rank formula to a whole set. Bit extraction and deposit have prior use in [compressed selection pushdown](https://badrish.net/papers/bmi-sigmod2023.pdf). [Bit-parallel wavelet construction](https://www.kurpicz.org/assets/publications/dcc_2023.pdf) also operates on packed branches. The specific two-stage lift and contraction is a research hypothesis. The Rust implementation uses portable software extraction and deposit, including a fixed 2 KiB byte-select table independent of the graph. Any hardware acceleration remains unmeasured. All query-local mask bit slots, including zeros and repeated writes between levels, are charged as transient positions.

The default remains off. `TL_SUCCINCT_LIFT=all` tries every eligible nonequal, nonempty reverse COUNT after retaining the full-domain shortcut. `auto` requires both lengths to reach `max(128, ceil(n/2048))`. Both decline above `2²⁴` edges to bound temporary space. These are diagnostic thresholds. Time depends on cumulative parent span length, which can be linear in the image per layer under extreme skew. The [forced](../bench/vldb/unified/succinct/results/reverse/a7-all/) and [thresholded](../bench/vldb/unified/succinct/results/reverse/a7-auto/) panels replay via `reverse_panel.py --study a7-all` or `--study a7-auto`.

| Default native policy, median of p50s in µs | A4 | A7 forced | A7 thresholded |
|---|---:|---:|---:|
| GO edge COUNT | 4.31 | 46.19 | 4.21 |
| GO heavy COUNT | 63.67 | 70.31 | 64.06 |
| Citations edge COUNT | 21.33 | 135.50 | 20.73 |
| Citations heavy COUNT | 340.17 | 227.10 | 228.06 |

The citation heavy median improved, yet the thresholded p99 rose to 1.71 ms from 1.15 ms. Heavy median still trails native by roughly 21×. Scanning many parent words for few survivors is too expensive on sparse relations. Neither mask mode merits activation by default.
## A8 frequent objects on a shared subject support

A7 spends time reconstructing masks. A8 (`00dba0d9`) asks whether some masks should be the *only* representation of their edges. It partitions whole object labels before building the core relation. Selected edges leave `A,X,B,Y` entirely. Every other edge follows the original weighted construction. `TL_SUCCINCT_LEAVES=64` sets an experimental build-time row budget. The default is zero. A successfully factored image has magic `TLSUCC04` and restores independently of the environment. A declined build retains `TLSUCC03`.

```mermaid
flowchart LR
  I["Distinct ordered triples"] --> F["Choose an object prefix by support size"]
  F -->|"all other objects"| C["Contracted A, X, B, Y"]
  F -->|"selected objects"| U["Ordered union of incident subjects"]
  U --> M["One aligned mask per selected OP pair"]
  M --> J["Bitwise AND and popcount"]
  M --> S["Ordered row heads"]
  C --> S
  S --> E["Canonical query results"]
```

The candidate pass uses [Misra and Gries](https://www.cs.utexas.edu/~misra/scannedPdf.dir/FindRepeatedElements.pdf) with 4,096 counters. An exact recount retains labels of frequency at least 64 and strictly above `n/4097`. Sort by descending count with ascending ID as the tie-break. For each subject `s` compute the minimum candidate rank `i(s)` among its incident objects. An absent rank sorts last. The union size for the first `j` labels is exactly `U_j = Σ_{i<j} count(i(s)=i)`, so a single pass prices every prefix without constructing any tentative masks. Let `K_j` be the number of distinct OP pairs of that prefix. Choose the longest prefix satisfying both the row budget (at most 256) and `8 K_j ceil(U_j/64) ≤ n` bytes of raw mask data. The product is monotone. This optimizes prefix length only, with no optimality assertion across subsets or workloads. The first label alone can exhaust the budget.

Each row stores its two raw keys and one bit per union subject. Key bytes and bit words are payload. The subject remap and rank samples are navigation. Per-row and image headers are included. The union map may repeat IDs used by the residual core, but every triple has one physical owner. Disjointness follows because the classifier assigns *all predicates* of an object together. Thus SP × SP intersection counts are the sum of two disjoint object intersections. PO × PO counts use a wordwise AND on two promoted rows, weighted rank descent for two residual rows, or test a residual stream against the selected row after translating subject IDs. A heap with one candidate per active selected OP pair merges sorted streams with the core in all six orders. Every push, sort and decoded head is charged, including candidates discarded upon early termination. Mixed-role joins still use a buffered merge.

This is related to [alphabet partitioning for rank/select](https://users.dcc.uchile.cl/~gnavarro/ps/isaac10.1.pdf), vertical RDF bitmaps and adaptive postings. The particular experiment measures whether disjoint extraction with one shared support makes the weighted representation more useful, while charging forward reconstruction. It does not claim bitmap intersections, frequency classes or heavy-hitter detection as new.

[Ordinary probes and scans](../bench/vldb/unified/succinct/results/a8-64/) and the [reverse panel](../bench/vldb/unified/succinct/results/reverse/a8-64/) use the same graph and query generators as above. Use `--revision a8-64` with `evidence.py` or `--study a8-64` with `reverse_panel.py`. The independent set oracle passed. Two earlier private-operator tests failed under the opt-in flag because they passed the whole graph to the matrix-only reference after extraction. The [original failure](../bench/vldb/unified/succinct/results/a8-64/internal-fixture-failure.txt) is retained. Both tests now verify public merged output on those exact rows and independently exercise a complete unextracted matrix. All 18 tests passed separately at budgets 0, 1, 8, 64 and 256. The initial replay script also failed to create nested Rust source directories. After correcting that staging bug, the [citation replay](../bench/vldb/unified/succinct/results/replay/citations.csv) reproduced every logical work count and each size component.

| Default native panel, median of p50s in µs | Native | Sorted array | A8 |
|---|---:|---:|---:|
| GO, top-64 COUNT | 2.77 | 0.63 | 15.40 |
| GO, edge-sampled COUNT | 1.29 | 0.31 | 4.13 |
| Citations, top-64 COUNT | 10.92 | 3.29 | 0.125 |
| Citations, edge-sampled COUNT | 4.98 | 0.71 | 20.73 |
| Citations, top-64 seek | 0.27 | 0.083 | 0.125 |
| Citations, hit seek | 0.38 | 0.146 | 1.94 |

The citation heavy control aligns exactly with the 64-row budget on a single-predicate graph. It is a favorable diagnostic. It cannot establish a general advantage. GO has multiple predicates, and its top-64 PO pairs need not equal the pairs admitted by whole-object ranking. The index grew from 805,456 to 825,024 bytes on citations and from 195,624 to 237,392 on GO. Skew and repeated synthetic indexes shrank from 2,820,776 to 2,539,496 and from 1,547,200 to 1,460,680 bytes. Build cost regressed even on declined cases. For example the one-million-edge uniform build took 211 ms versus 140 ms in A5 with unchanged bytes. The citation build took 76 ms versus 47 ms. On skew, the ordinary reverse common COUNT median rose from 2.83 to 14.92 µs. These regressions rule out default activation.

### Disjoint rank controls and a dense POS baseline

The [budget panel](../bench/vldb/unified/succinct/results/frontier/a8/) at `e2382cfa` tests whether the 64-row result survives changing the sampling distribution and budget. Run `python3 bench/vldb/unified/succinct/reverse_panel.py --study frontier-a8` to audit it. Append `--data DIR --output NEW_DIR` for source-pinned replay with the same input directories as the reverse panel. Native uses its default policy. A separate dense POS control stores independent aligned bitmaps over the entire distinct subject alphabet with a sorted PO key table. It answers COUNT by AND and popcount. Its measured vector capacity plus struct occupies 116,326,360 B on GO and 73,263,912 B on citations. All mask budgets below are *upper bounds*. The table charges serialized whole-relation images including local alphabets and navigation. All methods exclude the common external dictionary.

| Fixture | Budget | Actual OP masks | Support size | Edges removed from core | Image B |
|---|---:|---:|---:|---:|---:|
| GO | 0 | 0 | 0 | 0 | 195,624 |
| GO | 16 | 16 | 2,716 | 2,773 | 202,336 |
| GO | 64 | 63 | 5,216 | 5,650 | 237,392 |
| GO | 256 | 79 | 5,900 | 6,345 | 255,664 |
| Citations | 0 | 0 | 0 | 0 | 805,456 |
| Citations | 16 | 16 | 8,188 | 18,386 | 786,752 |
| Citations | 64 | 64 | 10,519 | 35,819 | 825,024 |
| Citations | 256 | 225 | 12,522 | 66,199 | 1,061,808 |

PO keys rank by decreasing degree then increasing raw key. Each interval draws two distinct keys uniformly within it for COUNT, and a random key and independent edge subject for seek. The extra `count_r1_16_rest` group pairs ranks 1–16 with ranks 257 onward. Existing edge, overlap, heavy and skew groups are retained. Every strategy first gets a recorded primer. Two complete rotations then balance eight COUNT strategies for 16 rounds and seven seek strategies for 14 rounds. All 2,252,800 calls including primers across both 512-query panels matched ordered-set answers. The smaller 32-query smoke experiments are retained separately.

| Warm COUNT, median summed µs for 512 calls | Native | Array | Gallop | Dense | Core | ≤16 | ≤64 | ≤256 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| GO, 1–16 | 2,061 | 432 | 382 | 109 | 47,727 | 9,667 | 30 | 34 |
| GO, 17–64 | 1,357 | 279 | 272 | 141 | 30,580 | 30,434 | 21,273 | 12,078 |
| GO, sampled edges | 859 | 207 | 108 | 382 | 4,152 | 4,077 | 3,625 | 3,462 |
| Citations, 1–16 | 11,918 | 3,434 | 3,666 | 92 | 424,251 | 31 | 39 | 46 |
| Citations, 17–64 | 4,558 | 1,309 | 1,324 | 114 | 150,797 | 147,528 | 48 | 57 |
| Citations, 65–256 | 3,133 | 672 | 629 | 192 | 63,786 | 62,724 | 61,628 | 22,166 |
| Citations, 257–1024 | 2,815 | 432 | 323 | 306 | 28,419 | 27,922 | 27,491 | 27,451 |
| Citations, sampled edges | 3,729 | 454 | 293 | 353 | 20,153 | 18,778 | 16,640 | 14,695 |

One citation configuration simultaneously reduces index bytes relative to the core and wins on ranks 1–16. It fails on the next range. Tiny p50 values can hide tail costs. At budget 256, GO ranks 17–64 report p50 of 125 ns and p99 of 70.6 µs. Citation ranks 65–256 report 312 ns and 165.3 µs. Even one cold operand can dominate total service time. A 42 ns timer quantum further weakens sub-microsecond comparisons. Use these experiments to identify where aligned support helps. They do not establish a robust end-to-end winner.

## A9 adjacent weighted cuts

At revision `daa6cb10`, `TL_SUCCINCT_SEEK=pair` changes the residual kernel when two fixed coordinates leave S or O. Let `s` be the smallest subject ordinal whose external ID reaches the requested lower bound. The interval `[C[p,o](s), C[p,o](s+1))` has length zero or one. A positive length certifies the first qualifying subject directly. An empty interval still gives the exact successor rank `C[p,o](s)`. Compare it with `C[p,o](|S|)` before paying for one inversion. For SP→O, a single descending range-rank walk returns both the count of smaller object codes and whether the equal branch survives. Only a missing candidate with a nonempty suffix needs the extra source-to-symbol walk. A singleton row can read its only object directly. Neither path changes the image or allocates a query buffer.

The [same balanced study](../bench/vldb/unified/succinct/results/frontier/a9/) with `--study frontier-a9` preserved every answer. For the core-only reverse kernel the median of per-round p50s for known hits fell from 1,875 to 667 ns on GO and from 1,979 to 666 ns on citations. Default native p50s in the latter run were 292 and 416 ns. Inspected bytes per 512 known hits fell from 1,171,248 to 561,720 on GO and from 1,224,744 to 472,992 on citations. On independent bounds GO reads instead rose from 1,019,320 to 1,074,888 and citations rose from 1,096,192 to 1,138,104. GO p99 for those bounds rose from 2,438 to 2,666 ns and citations from 3,417 to 4,167 ns. The second adjacent cut incurs cost even on misses.

[Standalone hit probes](../bench/vldb/unified/succinct/results/a9-64/) with a 64-mask budget also show both directions. On uniform 1M, SP→O p50 fell from 792 to 584 ns and PO→S from 1,916 to 625 ns. On repeated 1M, PO→S p50 rose from 875 to 1,000 ns despite fewer nominal bytes. These observations are separate local processes. Additional tests compare all selected two-column lower bounds against independently sorted gapped sets with duplicate, zero and maximum IDs. The independent `b8429a0d` validator passed 262 fixtures together with pair seek and the mask budget.

## A10 reuse the object sort

The [A10 runs](../bench/vldb/unified/succinct/results/a10-64/) at `1fc1cd87` use `TL_SUCCINCT_BUILD=ranked` with the A9 seek and a 64-mask budget. Collect O once per distinct SPO edge, sort it, and compute candidate frequencies by run length. Discard duplicates and merge out all admitted labels before building the residual O alphabet. For a threshold strictly above `n/4097` there are at most 4,096 survivors. Every such label was guaranteed to be a candidate in A8. Ties still favor smaller O. Therefore selection, pricing and the final image are unchanged. This skips two graph-wide hash passes. It may sort more IDs because selected objects are now included initially. Temporary storage for the initial O column is 8 bytes per source row including duplicate capacity. The implementation still relies on a memory-resident input.

Tests compare every byte across both constructions, including a 262,208-row fixture just at the selection threshold and one just above it. All recorded query work and image sizes agree with A9. Uniform 1M construction fell from 202 to 134 ms, repeated from 106 to 78 ms, skew from 237 to 171 ms, tagged from 289 to 212 ms, sparse from 394 to 342 ms and citations from 69 to 52 ms. GO rose from 16.4 to 17.2 ms. These are single local timings, sensitive to host activity and initial allocation.

## A11 compact stable partitioning with lookahead

At `349dd13b`, `TL_SUCCINCT_BUILD=packed` changes only matrix construction. `fused` combines it with A10. With at most `2^32−1` source rows each local ordinal fits in 32 bits regardless of the width of raw RDF IDs. Larger sources retain the original word-width path. A matrix of length `m` uses two temporary symbol columns totaling at most `8m` bytes, down from `16m` on 64-bit systems. Other construction vectors and the resident SPO input remain. A one-layer matrix needs one column.

First count the ones of the initial bit. For each nonfinal layer, write packed words and scatter symbols into stable runs starting at 0 and `m−ones`. In the same pass count ones of the *next* layer in the current input. Every permutation preserves this count. Thus every scatter has its exact boundary before reading its input. The final layer writes only its packed words. For `b≥1` layers this visits `(b+1)m` symbol entries and writes `(b−1)m` scattered symbols, compared with `(2b−1)m` visits and the same scatter count in the original. At one layer the lookahead path has an unnecessary initial count. No improved asymptotic bound is claimed. The algorithm and width reduction are engineering techniques.

Run `python3 bench/vldb/unified/succinct/build_panel.py` to check the [294 individual build records](../bench/vldb/unified/succinct/results/build-a11.csv). Add `--data DIR --output NEW.csv` for source-pinned replay. Each instruction starts a fresh process, generates or loads sorted IDs outside the timed build and writes the image for independent SHA-256 verification after timing. One recorded primer and six rounds balance every arm across all starting slots on each input. All images were byte-identical by digest for each fixture and budget. The process measurements cover input preparation, serialization, reopening and writing the image in addition to construction. The [full operation runs](../bench/vldb/unified/succinct/results/a11-64/) verify A9–A11 have identical answers, work counters and image sizes with the same seek policy and 64-mask budget.

| Median build ms | Core | Packed core | Leaves | Ranked leaves | Packed leaves | Fused leaves |
|---|---:|---:|---:|---:|---:|---:|
| GO | 9.03 | 6.70 | 17.43 | 13.98 | 14.74 | 9.30 |
| Citations | 40.69 | 37.09 | 74.45 | 48.76 | 63.10 | 44.35 |
| Uniform 1M | 141.29 | 71.67 | 217.76 | 147.82 | 168.54 | 77.31 |
| Repeated 1M | 64.03 | 49.93 | 130.33 | 86.21 | 104.74 | 79.67 |
| Skew 1M | 157.36 | 107.08 | 272.98 | 186.86 | 202.53 | 131.91 |
| Tagged 1M | 231.23 | 150.98 | 325.84 | 238.98 | 232.39 | 177.20 |
| Sparse 1M | 331.74 | 225.28 | 429.82 | 309.78 | 327.46 | 231.33 |

The packed core has the lowest construction median in all seven cases. Its median uniform process RSS fell from 54.6 to 49.7 MiB, while sparse rose from 93.0 to 93.6 MiB. Sorting and alphabet storage can dominate peak memory. One [10M uniform run](../bench/vldb/unified/succinct/results/scale/a11.csv) checked all six scans, retained the 27,422,136-byte core and built in 0.698 s vs 1.574 s for the earlier A6 run. Whole-process user CPU was 34.52 s and RSS 733.3 MiB. The runs include independent references, occupy different time windows and cannot establish end-to-end ingestion speedups over a production RDF loader.

## A12 signed subject sets and support-sensitive admission

A12 (`cf80d0ff`) keeps the disjoint whole-object decomposition. A row over the shared support H is a sampled bitmap or a sorted packed list with an explicit sign. A negative list represents all of H except its entries. Selected edges leave the residual matrices entirely. `TL_SUCCINCT_SLICES=signed` holds A8 admissions fixed. `TL_SUCCINCT_SLICES=priced` changes admission using the new costs. Both require a nonzero row budget. The research image `TLSUCC05` adds an eight-byte tag per row, with zero for the dense case, a length for inclusions and the top bit set for exclusions. A full row has no payload words. The decoder validates ordinal order, bounds, truncation and zero padding. Older images remain readable.

```mermaid
flowchart LR
    X["Sorted SPO"] --> D["Before<br/>whole-O admission priced as dense"]
    D --> B["Aligned row bitmaps"]
    D --> R["Residual weighted matrices"]
    X --> E["After<br/>ordered whole-O candidates"]
    E --> S["Shared subject support H"]
    E --> Q["Remaining edges only<br/>weighted matrices"]
    S --> P["Positive ranks"]
    S --> N["Excluded ranks"]
    S --> M["Dense masks"]
    P --> J["Exact COUNT by set algebra"]
    N --> J
    M --> J
```

**Space and monotonicity.** Write `u=|H|`, let `d` be the fixed cardinality of an OP row and select the smallest lane width `b∈{8,16,32,64}` that represents `u−1`. The charged words for this row, including its tag, are

`1 + min(⌈u/64⌉ + ⌈u/512⌉, ⌈min(d,u−d)/(64/b)⌉)`.

Its key, H, external dictionary and the rest of the store are additional costs. The priced policy caps the sum at `⌊n/8⌋` words and imposes a separate row limit of 4,096. For each admitted label, adding more labels can only increase u. Neither `min(d,u−d)` nor b decreases. Both alternatives in the minimum are nondecreasing. New rows have positive prices. Feasible *frequency prefixes* form an initial interval. Binary search therefore finds the longest affordable prefix in that family. This gives no optimality over arbitrary subsets, query mixes or complete store bytes.

During an SPO pass count each pair degree once per distinct triple and record each subject's earliest incident candidate. A suffix that already exceeds the row cap is permanently infeasible because distinct pair counts can only grow. Drop its keys immediately. At most the row cap plus one live pair counter is needed. A discarded suffix cannot invalidate an earlier subject's minimum incidence in any remaining prefix. The builder knows each selected row’s degree and support size before allocating words. Filling a negative row uses gaps in its ascending ranks.

**Direct operations.** For stored lists A and B, put `h=|A∩B|`. The four positive/negative combinations have cardinalities `h`, `|A|−h`, `|B|−h` and `u−|A|−|B|+h` by inclusion–exclusion. A dense operand can test each entry of the other list and subtract that count from its popcount for a negative list. No query-side complement is materialized. Bitmap and list hybridization are established techniques, including [Chambi et al.](https://arxiv.org/abs/1402.6407) and [Pibiri](https://arxiv.org/abs/1907.01032). The set identities are elementary. The research hypothesis concerns support-dependent pricing, reversible whole-label extraction and the residual weighted ranks.

**Failures and gains.** Use `reverse_panel.py --study frontier-a12-signed` and `--study frontier-a12-priced` for the [fixed admission](../bench/vldb/unified/succinct/results/frontier/a12-signed/) and [repriced](../bench/vldb/unified/succinct/results/frontier/a12-priced/) panels. Both use A11 fused construction and A9 pair seek. Each includes 2,252,800 checked calls plus separate smoke runs. At budget 256, citations went from 225 dense rows at 1,061,808 B to 10 dense and 215 positive rows at 788,952 B. Repricing admitted 31 more positive rows at 788,936 B. None used exclusions. On GO, 79 rows became one dense and 78 positive at 202,872 B, still above the 195,624-byte core.

On citations ranks 65–256, repricing reduced p99 from 165.2 µs with dense rows to 1.92 µs while p50 rose from 333 to 1,375 ns. In the same repriced panel the array, gallop, dense and native p50s were 1,333, 1,250, 209 and 5,187 ns. On ranks 17–64, p50 rose from 84 to 2,666 ns. Dense bitmaps avoid scalar list merging. On GO ranks 1–16 p50 rose from 42 to 1,146 ns. The [4,096-row standalone](../bench/vldb/unified/succinct/results/a12-priced-4096/) shows a different weakness. The repeated synthetic 1M graph fell from 1,547,200 B in the core to 28,280 B. Its 977 subjects and 1,024 objects induce almost full rectangles favorable to exclusions. Reverse common COUNT p50 was 42 ns but forward common COUNT p50 was 47.3 µs. Larger cohorts increase the work of checking rows along the opposite axis. On citations that configuration took 15.96 µs for an SP prefix count, versus 0.29 µs for A11 at 64 rows. All four standalone variants are included in the evidence audit.

## A13 packed-rank intersections

At `a2302a04`, `TL_SUCCINCT_INTERSECT=word` intersects two signed lists directly over complete 64-bit words. All lanes in a row use the same width b. For a pair of words compare each left lane with each cyclic rotation of the right word. For each XOR difference, clear every high bit and add the low-bit mask, then OR with the original difference. The sum of two low parts fits in one lane. The resulting high bit stays zero exactly when the entire lane was zero. OR the resulting match flags over rotations and popcount the lane indicators. Strictly ascending IDs ensure at most one match per lane. Retire the word whose maximum is smaller, or both on equality. Its contents cannot match any future word on the other side. Scalar rank merge handles short tails and excludes padding. This is a portable packed implementation of established blockwise comparisons. See [Lemire, Boytsov and Kurz](https://arxiv.org/abs/1401.6399) for SIMD intersection methods and earlier approaches.

The [A13 panel](../bench/vldb/unified/succinct/results/frontier/a13-priced/) uses the same images and answers as priced A12. Audit with `reverse_panel.py --study frontier-a13-priced`. At budget 256 the citation ranks 17–64 COUNT p50 changed from 2,666 to 709 ns and ranks 65–256 from 1,375 to 417 ns. The latter read 925,360 nominal bytes per 512-query round, down from 2,909,488, with p99 of 958 ns. In the same latter stratum native p50 was 4,917 ns, array 1,333 ns, gallop 1,250 ns and dense 209 ns. On GO ranks 1–16 the change was 1,146 to 334 ns. The residual weakness persists. Citation ranks 257–1,024 at the same budget have p50 of 51.73 µs against native 5.04 µs. A query crossing two unselected rows does not benefit from the packed kernel.

## A14 proving coverage on the opposite axis

A14 (`1a0d2155`) adds `TL_SUCCINCT_CERTIFICATES=rows`. For one predicate shared by every extracted row, compute the minimum certified all-ones prefix on H. A full dense mask contributes u. A negative list contributes its first omitted rank or u when empty. Unproven cases contribute zero. Every smaller rank belongs to every extracted row, so the extracted contribution to a forward (S,P) COUNT is the number of extracted rows when P matches and zero otherwise. The same proof applies to the intersection of two certified ranks at the same P. The scalar cutoff costs one in-memory word, recomputed at build and open. No extra copy of an edge or serialized data is needed.

For mixed reverse COUNT a full extracted row covers the entire residual subject domain if its support progression contains the latter progression. Check that both endpoints fit, the initial offset is divisible by the support step and, unless the residual has only one element, the residual step is divisible by the support step. The result then reduces to the exact residual row cardinality. Irregular alphabets decline. Separate access improvements bound fixed-O enumeration by two key searches, use exact OP count lookup, and stop forward seek at the first viable extracted object or the first smaller residual answer.

The same executable ran with and without the new switch, both with A13 word intersection. The [control](../bench/vldb/unified/succinct/results/a14word-priced-4096/) and [certificate](../bench/vldb/unified/succinct/results/a14-priced-4096/) examples below use a 4,096-row cap. The evidence audit includes signed 64 and priced 256 controls too. Image sizes agree. All results agree with independent sorted inputs.

| Median operation ns | Without | With | Nominal bytes without | Nominal bytes with |
|---|---:|---:|---:|---:|
| Repeated, SP common COUNT | 61,541 | 42 | 31,195,136 | 2,048 |
| Repeated, SP seek | 7,417 | 125 | 3,866,208 | 25,600 |
| Skew, PO common COUNT | 21,209 | 4,083 | 2,694,320 | 2,177,016 |
| Citations, SP seek | 9,500 | 1,083 | 14,556,704 | 571,400 |
| Citations, PO prefix COUNT | 875 | 500 | 7,332,800 | 308,160 |
| Citations, SP common COUNT | 22,292 | 22,875 | 20,001,352 | 19,100,952 |
| GO, PO common COUNT | 4,708 | 5,041 | 4,465,024 | 4,465,024 |

Bytes cover all 128 synthetic or 512 graph probes for the operation. The repeated rectangle is a near-best case. Its 42 ns reaches the local timer increment. A14 runs experienced higher wall times on unrelated operations than previous panels on the same host. The table compares the new same-binary controls. This panel is a single local sequence with no interleaving. Reductions in charged work support narrower claims than timing alone.

## A15 a jointly coded degree and candidate directory

A15 (`f79b7dc1`) asks how much reverse-oriented extraction can help forward joins with one additional byte per participating subject. It currently applies to a signed cohort with K ≥ 4 distinct object keys, all at one predicate P. Let its local subject support be H and its sets be `S_j⊆H` in increasing object order. For a subject s let `B_s={j : s∈S_j}`. Its degree `d_s=|B_s|≥1`. There is still exactly one authoritative stored membership representation per row. The new directory stores a small conservative cover and an exact degree.

```mermaid
flowchart LR
    T["Selected OP rows on H"] --> A["Before<br/>scan all K memberships for s and t"]
    T --> B["After<br/>build subject profiles"]
    B --> D["Allocate 256 codes<br/>across observed degrees"]
    D --> C["One byte per s<br/>degree and cover"]
    C --> F["SP count<br/>exact degree"]
    C --> M["Common objects<br/>intersect covers"]
    T --> V["Verify surviving memberships"]
    M --> V
    F --> R["Add residual weighted result"]
    V --> R
```

**Feasibility.** Assign every observed degree d one resolution `t_d=2^l`. Use at most 16 bins and, for level l above zero, at least four rows per bin. Object row j maps to `⌊t_d j/K⌋`. Store the set of occupied bins. At most `min(d,t_d)` bins can be occupied. Reserve **all** nonempty patterns with this bound, even unused ones. The class consumes `c(d,l)=Σ_{i=1}^{min(d,t_d)} binom(t_d,i)` codes. The decoder orders classes by degree and patterns by numeric mask. Every code therefore identifies both degree and cover. Level zero costs one code per degree. More than 256 distinct degrees causes a fallback. All covers expand to a common 16-bit grid by replicating a coarse bit across its child bins.

**Allocation proof.** Let `C_l(s)` contain every row in a bin occupied by s at level l, and let `V(d,l)=Σ_{s:d_s=d}|C_l(s)|`. Every true common neighbor lies in `C(s)∩C(t)`. For each fixed partner t, the sum of candidate row counts over all s is bounded above by `Σ_s|C(s)|`. For an ordered list of degrees, the least such upper bound at exact code cost b after class i is

`F(i,b)=min_l {F(i−1,b−c(d_i,l))+V(d_i,l)}`.

Set `F(0,0)=0` and all infeasible entries to infinity. Conditioning on the last class and using disjoint code ranges proves the recurrence by induction. Minimize the last row over b ≤ 256. The uniform control uses the finest single feasible level for every class. Hence the adaptive solution never has a larger **unilateral upper bound** than the uniform solution. It can have greater pair-specific work or elapsed time. No query traffic or held examples enter the objective. The solver takes `O(256·5·D)` transitions for D distinct degrees after the profile pass. A test enumerates all allocations for a five-degree graph. Additional tests exhaust every 16-bit mask at five unequal grid sizes.

**Query proof.** Look up the exact degree for (s,P). For a pair of subjects, intersect the two expanded covers and verify both stored memberships of each surviving row. Bin i corresponds to `[⌈iK/16⌉,⌈(i+1)K/16⌉)`, so adjacent surviving bins can merge without missing rows. False positives only cost work. Different predicates cannot produce a selected common object because the selected object labels occur exclusively at P. The residual object alphabet is disjoint, so hot and cold cardinalities add. An empty cover intersection proves only the absence of common *selected* objects.

**Space and limits.** The `TLSUCC06` directory adds `8+8⌈D/4⌉+8⌈|H|/8⌉` serialized bytes including padding. Each 16-bit descriptor stores degree minus one and the level. The derived decoder uses at most 256 four-byte entries. A lookup charges eight bytes for its containing code word and four for the decoder entry. The implementation reconstructs and checks every code against the authoritative memberships on open, with a transient 16-bit remaining-degree counter per subject. That time cost is substantial. More than one selected predicate declines this directory. Earlier image readers in this module remain available.

**Context.** [gStore](https://www.vldb.org/pvldb/vol4/p482-zou.pdf) uses RDF graph signatures and verification. [Ding and König](https://arxiv.org/abs/1103.2409) study preprocessed in-memory intersection and [FESIA](https://users.ece.cmu.edu/~franzf/papers/icde2020_zhang.pdf) uses segmented bitmap filtering before exact intersection. [Characteristic sets](https://www.csd.uoc.gr/~hy561/papers/storageaccess/optimization/Characteristic%20Sets.pdf) group RDF subjects for cardinality estimation. Neither support filtering nor knapsack optimization alone is new. The candidate contribution under investigation is joint one-byte decoding of an exact selected degree and a nested interval cover, with the support-sensitive allocation bound and disjoint residual verification. Priority remains unestablished.

**Ablation.** All [off](../bench/vldb/unified/succinct/results/a15-off/), [degree](../bench/vldb/unified/succinct/results/a15-degree/), [uniform](../bench/vldb/unified/succinct/results/a15-uniform/) and [adaptive](../bench/vldb/unified/succinct/results/a15-adaptive/) runs use the same executable, prior A14 switches, priced 256 and corresponding `TL_SUCCINCT_DIRECTORY` setting. The latter three used exactly the same bytes. On citations the image rose from 788,936 to 801,744 B, compared with the 805,456 B unextracted core. The ordinary SP prefix COUNT p50 fell from 11,625 to 417 ns with adaptive allocation.

| Citation SP common COUNT | p50 ns | p95 ns | p99 ns | Nominal B per 512 calls | Image open ms |
|---|---:|---:|---:|---:|---:|
| Off | 11,542 | 19,959 | 24,333 | 8,586,776 | 0.47 |
| Exact degree only | 11,541 | 16,208 | 18,458 | 8,599,136 | 4.25 |
| Uniform | 6,000 | 18,459 | 22,750 | 6,192,664 | 5.06 |
| Adaptive | 2,708 | 13,458 | 18,792 | 3,992,200 | 3.12 |

These local diagnostic timings compare separate processes. Adaptive allocation gains little on repeated 1M because A14 already certifies the dominant rectangle. The directory adds 1,000 bytes there and open rose from 0.54 to 2.10 ms. GO declined the single-predicate directory. The tests include directory framing, incorrect degrees and candidate coverage checks.

### Matched forward controls

At `83265be2` the [forward panel](../bench/vldb/unified/succinct/results/frontier/a15-forward/) runs A15's four images in one process with the native adapter, forward-only sorted arrays and a forward-only dense bitmap control. Rebuild and audit with `reverse_panel.py --study frontier-a15-forward` and the same optional replay flags. The image manifest pins SHA-256 digests across replays. Controls and the ordered-set oracle take a projected (O,S,P) view so their keys are (S,P) and returned tail values are O. The tested indexes use canonical IDs and SPO access. All 2,467,840 calls including primers matched the oracle across the two full runs. As in the reverse panel, 32-query smoke runs are separate. The GO fallback produced four identical image hashes. A15 citations used 801,744 B for each directory arm, 3,423,920 B for the forward-only array and 73,357,800 B for dense forward masks.

| Citations, median of total µs per 512 warm probes | Native | No directory | Degree | Uniform | Adaptive | Gallop | Dense |
|---|---:|---:|---:|---:|---:|---:|---:|
| Edge-sampled SP common COUNT | 3,453 | 7,857 | 5,245 | 4,200 | 2,870 | 232 | 403 |
| Overlap-selected SP common COUNT | 3,332 | 5,824 | 5,778 | 5,083 | 3,865 | 261 | 420 |
| Top-64 SP common COUNT | 3,613 | 14,919 | 14,671 | 13,448 | 13,035 | 876 | 185 |
| Edge-sampled SP degree | 1,285 | 4,596 | 211 | 202 | 200 | — | 338 |
| Known-hit seek | 353 | 638 | 652 | 659 | 655 | — | 155 |

The adaptive edge-sampled p50 was 3.96 µs vs native 6.48 µs, while p99 was 21.15 vs 14.77 µs. Overlap-selected p50 also improved, 5.33 vs 6.25 µs, yet total time regressed. Frequent subjects and clustered positive answers remain difficult. The one-direction galloping control won ordinary intersection at more than four times the bytes of the full relation. This diagnostic does not imply a production or server advantage.

## A16 pruning observed support tries

A15 reserves codes for every possible occupancy pattern at each selected degree and resolution. A16 (`abe48e11`, `TL_SUCCINCT_DIRECTORY=pruned`) can spend the same 256 labels on only the patterns present. Group subjects by exact degree. Within each group build a trie branching at the next occupancy refinement, from one bin up to the same finest grid as A15. Equal finest patterns have a frequency. For a node v let `C(v)` be the union of the *finest* covers below it, and `f(v)` its total frequency. Replacing the subtree by one label costs `f(v)|C(v)|` in the A15 objective. This OR is the smallest sound union of finest bins for a single label covering those descendants.

**Pruning proof.** For exact budget one the optimum is the cost of replacing v. For more than one label every pruning must keep the root split and allocate at least one label to each child. Minimize the sum of the children's optimum costs over allocations adding to the specified budget. Combine degree roots in the same fashion, disallowing a merge across different degrees. This proves exact optimality for this family by induction. Unary chains can collapse without changing the objective. If a split already exceeds the available budget, no deeper refinement is feasible. Every A15 solution induces a pruning using at most its code count by cutting each degree at its chosen level and discarding empty patterns. Its fine-bin OR can only shrink each retained cover. Consequently the optimum unilateral bound is never larger than A15's. This does not prove a pairwise guarantee or optimality for arbitrary set clustering.

With V observed trie nodes and budget B=256, a loose bound after constructing the trie is `O(VB²)` operations and `O(VB)` retained cost entries. The solver caps each child’s budget by the minimum remaining cost of its siblings and recomputes convolution traces during recovery. Profiles use one four-byte record per support subject temporarily. The worst case can exceed the memory of the compact output by a large factor.

**A byte partition determines its own table.** The `TLSUCC07` image stores only the packed code bytes in addition to the prior signed image. The directory consumes `8⌈|H|/8⌉` bytes. On open enumerate actual memberships using direct packed-list reads, dense masks or gaps of negative lists. Recover each subject's degree and occupied bins. A code shared by different degrees is invalid. The degree and bin union over each code determine its entire table entry. The structural checks reject mixed-degree codes, nonzero padding and gaps in the code alphabet. The open process consumes four temporary bytes per support subject plus at most 1,024 bytes of decoder entries. This procedure uses a different membership traversal from A15 verification, so open-time differences include that change.

The [independent scoring script](../bench/vldb/unified/succinct/cover_score.py) reconstructs the 256 selected citation labels, degree populations and true support directly from the one-predicate source, parses both image suffixes and checks every actual membership against the decoded cover. For row j let `m_j` count the subjects whose cover includes j. The unilateral objective equals `Σ m_j`. The number of candidate positions over all ordered support-subject pairs with replacement, before self shortcuts, is `Σ m_j²` by counting pairs separately at each row. A tighter unilateral bound alone does not order the latter quantity.

| [Citation scores](../bench/vldb/unified/succinct/results/frontier/a16-forward/cover.csv) | Codes reserved | Codes used | Unilateral | Pair positions |
|---|---:|---:|---:|---:|
| None | 0 | 0 | 3,247,872 | 41,205,752,064 |
| Uniform | 161 | 97 | 2,428,544 | 23,110,157,440 |
| Adaptive | 255 | 246 | 1,481,040 | 8,640,783,984 |
| Pruned | 256 | 256 | 1,430,176 | 8,024,944,192 |

The 12,687 participating subjects cover 70,647 actual incidences at 54 distinct degrees. There are only 37,428,865 true common positions across ordered pairs. Even the pruned upper bound leaves over 200 candidate positions per true one. The [standalone pruned image](../bench/vldb/unified/succinct/results/a16-pruned/) was 801,624 B vs 801,744 B with A15 and opened in 0.88 vs 3.45 ms. Construction rose from 61.1 to 73.4 ms. A different host run can change these single-sample timings.

Use `reverse_panel.py --study frontier-a16-forward` for the [matched panel](../bench/vldb/unified/succinct/results/frontier/a16-forward/) at `a9831e6f`. Its 2,467,840 calls including primers passed. On citation edge-sampled forward common COUNT pruned p50 was 3.33 µs vs adaptive 3.54, native 5.92 and galloping 0.42. Pruned p99 was 19.38 µs vs adaptive 18.52 and native 13.87. Overlap-selected total per 512 probes rose from adaptive 3.37 to pruned 3.52 ms despite fewer nominal bytes read. Top-64 remained at 12.16 ms vs native 3.60 and galloping 0.88. Tightening the bound has limited value while individual residual probes cost many dependent reads.

## A17 exact bounds derived from the partition

A16's serialized code only names a subject class. A17 (`3f7a5115`) keeps the same image. For each class c derive `L(c)=⋂_{s∈c}B_s` and `U(c)=⋃_{s∈c}B_s` at build and open. A single scan of the selected canonical rows counts members per class. Set the lower bit if the count equals the nonzero class size, and set the upper bit if the count is positive. Work after class sizes is `O(KC+Σ_j recovery(S_j))` for K rows and C classes. Store exactly two 64-bit words per class per 64 rows. At 256×256 the vectors and owner use 16,464 B on this host, plus one optional pointer in the directory. The A16 table remains resident too. Two scratch arrays of 256 machine words count class sizes and current row incidences. Serialized image accounting excludes these derived structures.

For two enabled classes, rows in `L(c)∩L(d)` contribute one each without a lookup. Inspect only `(U(c)∩U(d))∖(L(c)∩L(d))`, skipping exact membership on a side whose lower bit is set. This follows directly from the inclusions `L(c)⊆B_s⊆U(c)`. Count residual common objects separately. The implementation charges 16 nominal bytes each for two code words and two enabled flags, then 32 per mask pair. Every inspected row charges 24 descriptor bytes and the actual membership lookups. A disabled class on either side falls back to A16. This prototype applies the mask pair only to the cardinality operation.

**Replication matters.** An exact class with `L(c)=U(c)` materializes its complete selected neighborhood in RAM. `TL_SUCCINCT_ENVELOPE=shared` clears and disables every such class, including all singletons. `all` permits them, explicitly accepting derived partial replication. Even nonexact classes store collective membership information. On citations 13 singleton codes account for 608 of the 854 lower-bound incidences. Both variants use identical space. The [off](../bench/vldb/unified/succinct/results/a17-off/), [shared](../bench/vldb/unified/succinct/results/a17-shared/) and [all](../bench/vldb/unified/succinct/results/a17-all/) arms retain A16's pruned directory and A14's other switches. Open took 0.89, 1.15 and 1.17 ms, respectively. Build took 70.7, 68.0 and 80.1 ms. Each is a single sample.

**Exact full-support accounting.** Fix row j and consider every ordered subject pair with replacement, before self and complete-row shortcuts. Let b be its A16 coarse-cover count and e its true degree. Use B and E for the corresponding counts restricted to enabled subjects. Let a and d count those enabled subjects whose upper and lower masks contain j. Fallback pairs contribute `b²−B²` candidate positions, and `b(b+e)−B(B+E)` membership tests because only a true first side checks the second. Enabled pairs contribute `a²` candidate positions, `d²` certain matches and `(a−d)(a+E)` tests. The uncertain first side checks a partners, while the uncertain second side checks only E actual positive first sides. Sum over j. The [independent source scorer](../bench/vldb/unified/succinct/cover_score.py) computes the formula without enumerating the pairs, and [small exhaustive tests](../bench/vldb/unified/succinct/test_cover_score.py) check it against explicit probes.

| [Citation totals](../bench/vldb/unified/succinct/results/frontier/a17-forward/envelopes.csv) | Candidate positions | Certain matches | Tests |
|---|---:|---:|---:|
| Pruned | 8,024,944,192 | 0 | 8,419,996,205 |
| Shared | 4,056,697,518 | 2,222 | 4,361,563,751 |
| All | 4,038,264,036 | 8,176 | 4,339,180,527 |

True matches total 37,428,865. Most of the reduction comes from negative evidence. The full policy still needs 116 tests per true pair-position, and broad classes rarely certify positives.

**Matched experiment.** At `04f62516` the driver erroneously ran all groups for 8 rotations per cycle, including seven-arm groups. The auditor rejected the [unbalanced panel](../bench/vldb/unified/succinct/results/frontier/a17-unbalanced/). Its raw outputs remain separate. `c70006f2` restores per-group rotation limits. Use `reverse_panel.py --study frontier-a17-forward` to audit or replay the [corrected panel](../bench/vldb/unified/succinct/results/frontier/a17-forward/). All 2,467,840 full-run operations including primers matched the set oracle. On GO the experiment declined and all four image hashes matched. On citations the [manifest](../bench/vldb/unified/succinct/results/frontier/a17-forward/citations.images.csv) confirms byte identity between A16 pruned and both derived variants.

| Citations, median of total µs per 512 warm common-object probes | Native | Pruned | Shared | All | Gallop | Dense |
|---|---:|---:|---:|---:|---:|---:|
| Edge sampled | 3,404 | 2,882 | 2,276 | 2,227 | 236 | 400 |
| Overlap selected | 3,206 | 3,573 | 3,148 | 3,128 | 260 | 433 |
| Top 64 | 3,664 | 11,816 | 9,511 | 8,260 | 883 | 183 |
| Heavy × edge | 3,655 | 5,482 | 4,234 | 3,813 | 375 | 385 |

Shared edge p50/p95/p99 were 3.13/11.06/15.25 µs vs native 6.35/11.60/15.35. On top-64 pairs shared p99 was 38.71 vs native 18.42 µs. Allowing singleton replication helped top-64 p50 substantially more than the uniform-pair counts suggest, 17.65 to 15.98 µs. Overlap totals were close to native but shared p99 remained worse at 21.67 vs 13.37 µs. None of these local in-process results establish an end-to-end SPARQL improvement.

The transport studies below use research revision identifiers. They were measured on the flat, unextracted graph with optional replication disabled. The release applies their traversal changes directly to the A17 image and excludes separate A18–A25 representation experiments. Reproduction checks both the exact image digest and independently computed ordered answers.

## A26–A28 ordered scans by owner propagation

A 10M-edge skewed graph exposed a practical failure of single-copy storage. For a bound P, the prior POS scan traced each occurrence through the inverse object and predicate matrices. In one 4M-result scan this charged 12,608,757,864 nominal image bytes. The index itself has 32,695,584 bytes. The prior unbound OPS path also sorts overlapping temporary windows. The following alternatives leave both the stored representation and its construction unchanged. They are opt-in and affect ordered scans only. Membership, COUNT, intersection and standalone seek remain separate operations.

### Before and after

```mermaid
flowchart TB
    subgraph before["Per-occurrence navigation"]
        Y0["Object occurrence"] -->|"inverse select per bit"| B0["PSO position"]
        B0 -->|"row rank"| X0["PS group"]
        X0 -->|"inverse select per bit"| A0["SP group"]
        A0 -->|"owner rank"| S0["Subject"]
    end
    subgraph after["One transient ordinal per source position"]
        A["S runs across SP groups"] -->|"stable X digits"| X["S tags in PS order"]
        L["Fixed P support or coverage proof"] --> X
        X -->|"run expansion in place"| B["Tags in PSO order"]
        B -->|"carry via Y partitions"| Y["Numeric O leaves"]
        Y -->|"preserve PS order on ties"| OP["OPS or bound POS"]
        Y -->|"local reordering by SP"| OS["OSP"]
        B -->|"consume independent Y inverse"| PS["PSO"]
    end
```

A26 `2eeb2108` uses `TL_SUCCINCT_SWEEP=carry` in the final implementation. Start from the ordered S ordinals across the SP delimiter runs. Pass those ordinals through X, the same stable least-significant-digit partitions used at construction. The resulting order is ascending P, then S. For a fixed predicate, either lift its terminal X interval to a mask over SP positions and read the owner rank at each set bit, or use the complete-support certificate. Each S has at most one group for that P. Exactly |S| groups imply owners 0 through |S|−1, so no bitplane traversal is needed to construct the owner list. One-key scans in the experiment use the compressed mask algorithm introduced in A7.

Let `g` groups own `e` consecutive edges. Store the `g` owner tags in the last `g` positions of a vector of length `e`. Walk B delimiters forward and copy one tag into each row's entire destination span. Every unvisited group owns at least one edge, so immediately after row `i` at least `g−i−1` output positions remain. Its writes cannot overwrite an unread owner. This is a linear expansion with no second group array. Global object-first scans pack the PS or SP key in one u32. Ineligible widths take the original path.

Pass the tags through Y. At a digit, split the current consecutive range by rank, stably distribute tags using the digit stream and descend the zero child before the one child. By induction on depth each child contains exactly the tags of its O prefix in **source order**. Numeric traversal of the prefix tree and stability at a leaf give ascending O and then PS, or S within a fixed P. For global POS run the same procedure over each consecutive P range. OSP sorts only out-of-order ties on the packed SP key. No terminal address walk is needed for any emitted tag. The sort accounting charges the complete stable radix transpose once per input position, plus each independent tie sort. The buffered counter also charges each written intermediate plane and minority copy. The lower nominal image reads trade against substantial temporary traffic.

For source-direction scans, undo Y from last digit to first. Each step merges two stable substreams and adds the digit to its suffix. PSO consumes these values with the forwarded S owners. SPO and SOP restore X and advance one cursor through B at each predicate. In increasing SP order a predicate cursor sees subjects in exactly PS order, so no suffix probe is needed. SOP first budgets the largest S group, then reorders the local OP pairs. An oversized group causes a charged fallback before first emission.

### Scratch and time

At an internal node with `h` tags, ordinary scatter switches two planes. When the opposing plane has room only for the minority, save ones and compact zeros forward, or save zeros and compact ones backward. The retained group always moves toward visited positions. Restoring the minority completes the stable permutation. For the inverse, save a minority suffix and merge the majority in the opposite direction to protect unread values. Thus a full stable binary partition or merge requires at most `h + floor(h/2)` u32 positions, with no recursion allocation per child. All affected paths reject oversized plans. The 64 MiB scratch guard reserves 64 KiB for short paths and stack space, leaving 16,760,832 ordinal slots. These bounds cover live algorithm buffers. Process RSS also includes the resident index, allocator retention and file loading.

For `m` SP groups, `n` edges and digit widths `dP` and `dO`, global OPS requires `O(m dP + n dO + n)` work, including at most one `O(dP)` walk per predicate. OSP adds the per-object tie sorts. Fixed POS restricted to `e` edges uses `O(e dO + e)` after owner construction. A partial P support can require scanning masks covering the entire X input, even for very few matches. `large` and `carry` use a provisional lower bound of 32,768 output edges. `all` forces small inputs through eligible kernels for tests. Segmented matrices, extracted-object overlays, bounded ranges, more than 65,536 P labels on full scans and plans above the scratch cap use existing paths. For global O-first traversals the bound accommodates roughly 11.17M edges. A billion-edge full scan would still use the older windows. A fixed-P scan can qualify independently.

A27 `26f33502` adds `TL_SUCCINCT_SWEEP=large`. For a reused non-leading bitmap O alphabet of cardinality at most `n/4`, reserve one ordinal offset per mapped symbol when feasible. Expand set positions once, adding the original u64 base on lookup. The first version of A26 exposed a large SOP regression under contention. Repeated O selects charged 726,958,984 image bytes on that scan. A27 used 94,134,024 bytes, moving the cost into 401,560 additional buffered offsets. Progressions, hole lists and Elias–Fano maps are unchanged.

A28 `a1168e78` adds independent `TL_SUCCINCT_ROUTE` controls. `twin` computes the local zero ordinal as the current input index minus preceding ones. `byte` uses the mask byte to select eight within-byte offsets from a 2 KiB read-only table. Both remove a dependent counter update for every digit. `narrow` keeps two u16 planes during suffix inversion and widens only after 16 digits, when the outgoing plane is dead. One extra guard half-word covers an odd number of symbols. `both` combines the scalar population cursor with the narrower inverse. These are elementary implementation optimizations. The architectural hypothesis is that carrying an aligned payload through both the contracted and expanded matrices can recover complete RDF orders with a practical fixed workspace.

### A28 diagnostic on ten million skewed triples

The [process ledger](../bench/vldb/unified/succinct/results/transport-a28.jsonl) has seven proof processes and 38 timed ones. Each loads the same immutable 32,695,584-byte image. SHA-256 over ordered little-endian SPO triples is checked against an independently produced packet before the timed rounds, which retain the cheaper fold check. The three main optimized arms also check all six full orders and two additional fixed-P prefixes. All 45 subprocesses passed. This is an Apple arm64 training diagnostic with other jobs on the machine. Cache state is unknown. It covers four heavy scans in fixed order, with one full Latin rotation across the six optimized arms, bracketed by two old controls. The four times are medians in milliseconds. CPU and peak RSS cover the whole process, including reading and opening the immutable image.

| Method | POS 4M | POS 260k | OPS 10M | PSO 10M | Median CPU s | Maximum RSS B |
|---|---:|---:|---:|---:|---:|---:|
| Prior | 13,426 | 968 | 12,402 | 5,223 | 28.444 | 88,211,456 |
| Carry | 311 | 33.6 | 952 | 1,920 | 2.941 | 142,491,648 |
| Carry + bitmap | 324 | 35.3 | 916 | 1,055 | 2.239 | 144,015,360 |
| + population cursor | 184 | 25.5 | 586 | 1,073 | 1.784 | 143,982,592 |
| + byte routes | 162 | 25.0 | 501 | 1,042 | 1.683 | 144,097,280 |
| + narrow inverse | 320 | 34.9 | 1,008 | 664 | 1.818 | 162,463,744 |
| + population cursor and narrow inverse | 179 | 26.6 | 563 | 575 | 1.325 | 164,986,880 |

Each plus row starts from carry with bitmap expansion. Process CPU fell about 21.5× for the combined variant against prior, at **1.87× peak RSS**. The 4M scan's nominal inspected bytes dropped to 22,829,384, while buffered positions increased from zero to 73,896,913 and sorted positions from zero to 4M. OPS sorts 14M positions by our accounting versus 10M previously. The prior path can stop earlier when only the first result is consumed. This experiment establishes no improvement for small prefixes, system-wide latency or billion-row scans. The single-copy representation remains a space/time tradeoff against full permutation indexes.

The [standalone build check](../bench/vldb/unified/succinct/results/transport-a28-build.txt) comprised a 240 MB sorted SPO input, 2.378 s in construction, 14.9 ms to write into memory and 14.1 ms to reopen. The full process reached 840,761,344 B peak RSS, including the reader's input buffers. Rebuilt and original images are byte-identical, with 29,000,000 payload bytes, 3,695,496 navigation bytes, zero replicas and 88 bytes framing. These figures omit the RDF term dictionary and parsing.

To audit, run `python3 "$U/transport_panel.py"` and `python3 "$U/test_transport_panel.py"`. The constructor and query kernels use the standard library. Only the proof driver links the same SHA-256 crate as the common trial. This standalone replay uses the frozen subset of independent answers embedded in the ledger. To re-extract it, replace `--replay BIN IMAGE` with `--generate BIN IMAGE PACKET`, where PACKET is the original 755-operation directory. The runner pins both packet digests and the normalized subset digest. The synthetic generator is [seeded.py](../bench/vldb/unified/adaptive/seeded.py) at `a7202e5c`, file SHA-256 `f9e8fc4ae785b0275e5c21ade58263b41b81c919931c84d52ad8d0f256b75490`.

```sh
U=bench/vldb/unified/succinct
T=$(mktemp -d)
python3 bench/vldb/unified/adaptive/seeded.py "$T/rows.bin" --rows 10000000 --seed 0x17a2b3c4d5e6f709
rustc +1.100.0 --edition=2021 -O -Ccodegen-units=1 "$U/main.rs" -o "$T/build"
"$T/build" "@$T/rows.bin" 10000000 1 build "$T/image"
cat > "$T/Cargo.toml" <<EOF
[package]
name = "transport-check"
version = "0.0.0"
edition = "2021"
publish = false
[workspace]
[[bin]]
name = "transport-check"
path = "$PWD/$U/transport_bench.rs"
[dependencies]
sha2 = "=0.11.3"
[profile.release]
codegen-units = 1
EOF
cargo +1.100.0 build --release --manifest-path "$T/Cargo.toml" --target-dir "$T/target"
python3 "$U/transport_panel.py" --replay "$T/target/release/transport-check" "$T/image" --output "$T/panel.jsonl"
```

## A29–A31 inverse cursors and recycling support space

A29 `60147a79` combines byte routing with narrow inversion as `TL_SUCCINCT_ROUTE=byte-narrow`. The `fan` variant goes further when O labels need 17 to 24 bits. After the low 16 bits have been restored into a u16 plane, there are `k` leading wavelet levels still to invert. Attach a bit cursor to each prefix shorter than `k` and a suffix cursor to each full `k`-bit prefix. Calculate each child's start by rank at its parent's start. For every source position, follow one root-to-leaf path, consuming a bit from each successive stream and the next suffix at the leaf. The result combines the path's high bits and that suffix.

Induct on path length. A node consumes positions having its prefix in source order. Each child sees precisely its stable subsequence, which by construction has a contiguous interval at the next wavelet level. The leaf's next suffix therefore belongs to the original position that reached it. Widening writes the final u32 value once, replacing `k` full-width inverse passes. This needs `O(2^k)` initial cursor positions and `O(kn)` digit reads. There is no asymptotic speedup. On 10M PSO the high-bit transducer reduced buffered positions from 249,868,655 to 210,361,582 with 112 more nominal image bytes.

A30 `68da03d8` adds `TL_SUCCINCT_SPILL=pair`. In the minority evacuation step only, write the same tag to both next free destinations and advance the chosen one. The unchosen candidate is always a free slot in the visited region or one extra guard slot beyond the minority. If the short plane has no spare slot, keep the earlier conditional implementation. This reduced median OPS time in the local panel but charged 17,211,549 additional transient positions. It can waste work on predictable input.

A31 `ed6be36c` addresses global POS. Repeated traversal of many small P windows amplified the number of ranks needed to order by O. Instead, invert Y just once and use a temporary counting scatter within each P. This can exceed the live-memory budget. Let `S` and `O` denote the role cardinalities, `g_p` the number of groups at P and `e_p` its edge count. Treat a full P support as implicit and an incomplete one as the cheaper of an increasing S list and a dense bitmap. Then

```text
f(g) = 0 if g=S, otherwise min(g, ceil(S/32))
R    = sum_p f(g_p)
H    = O + ceil(O/32)
M    = max(n + floor(n/2),
           n + max(m + floor(m/2), R + H + max_p e_p))
```

`M` is the required u32 slot bound, apart from the optional role-offset map and guards. First materialize the restored O ordinals, then reuse a single arena for owner transposition, support compaction and counting scatter. Each support ends at or before its original end, so the in-place pass cannot destroy later owners. A reused temporary bitvector prevents overwriting the same predicate's input during conversion. The histogram and its occupancy bits only occupy the arena once compaction has freed their slots. For a fixed P the input rows are in S order. The counting scatter preserves those ties exactly. Every nonempty O bucket can now be emitted in numeric O order. `TL_SUCCINCT_POS=lists` uses `f(g)=g` for comparison. `compact` uses the reduced representation. Either path can decline before any emission, with the admission work charged.

On the skewed 10M graph, 500,000 subjects support all first three predicates, five more predicates have dense incomplete support and the last 120 have sparse lists. `R` is 1,278,125 slots. List-only needs 18,414,109 slots before the optional offset map, exceeding the cap. Compaction needs 16,000,000 plus 401,560 offset slots and admits this plan. Nominal bytes for 10M POS fell from 242,926,952 to 29,185,760 at identical 14M sorted positions. Buffered positions rose from 210,246,520 to 306,362,822, including temporary masks and occupancy bits.

The [follow-up panel](../bench/vldb/unified/succinct/results/transport-a31.jsonl) reloads exactly the same image. All six variants passed ten ordered proofs each, followed by six rotations for five timed scans per process. Run `python3 "$U/transport_panel.py" --study a31`. The replay command accepts the same flag. Timings below are medians in ms. Use comparisons within each panel since host contention differed.

| Variant | POS 4M | OPS 10M | PSO 10M | POS 10M | SPO 10M | Process CPU s |
|---|---:|---:|---:|---:|---:|---:|
| A28 both | 143 | 474 | 519 | 810 | 513 | 2.394 |
| Byte + narrow | 136 | 440 | 490 | 680 | 519 | 2.293 |
| + fan | 128 | 430 | 436 | 707 | 434 | 2.127 |
| + paired writes | 129 | 394 | 425 | 699 | 450 | 2.098 |
| + lists | 132 | 401 | 430 | 720 | 430 | 2.076 |
| + compact | 130 | 394 | 422 | 422 | 428 | 1.833 |

The lists and compact rows are alternatives on top of paired writes. Both use the fan cursors. The compact row peaked at 165,150,720 B process RSS. Selection remains provisional. Changes to POS in the fan and paired variants with no corresponding work change illustrate the noise in these local timings.

## A32–A34 bounded owner navigation

Global propagation needs at least one tag per edge. A32 `723fa553` binds just a high prefix of O. Split the Y interval by its leading digits until it contains at most `C` occurrences or represents one complete object. Visit the zero child first. Each surviving tile therefore covers a disjoint consecutive interval of O keys, in ascending order. A giant terminal tie can be streamed in smaller pieces for POS and OPS. OSP must sort all ties on its SP key. A preflight checks for giant OSP ties and defers the entire call before emission if necessary.

For two positions `i<j` in one tile, their inverse positions in Y's parent are ordered because each is the select of the same digit at increasing rank. Induct over the fixed high digits. Source PSO positions therefore increase, and B owner ranks are nondecreasing. Within one predicate the distinct PS ranks recover increasing SP positions by exactly the same argument on X. Hence two stacks, each holding one sequential select cursor per level, suffice to reconstruct all owners. A repeated group uses its previous tag. A change of polarity, backwards jump, gap over 128 ranks or walk over eight words resets the affected cursor via ordinary select. All speculative word reads and resets count. The scan then carries tags only through the remaining suffix levels of Y.

The upper bound is two `C`-word planes plus fixed cursor and call-stack state, independent of the number of edges. For a prefix of depth `d` and size `k` the Y cursor stack makes `kd` selects. Bounded gaps reuse words. An adversarial sparse path can still force binary anchors on nearly every call. This is a workspace guarantee. It does not imply a sublinear-time result for enumerating an unbounded output. One initial test failed because a 128-slot budget that rejected an entire 4,097-row array now streamed the query successfully. The revised tests exercise the original full-plane refusal, a successful 17-tag tiled traversal and rejection when even one two-plane entry cannot fit.

### A33 a temporary index on owner slack

When the predicate alphabet has at most 256 symbols and the memory check admits the extra work, `434927fc` can replace the second cursor stack by a temporary PS-to-S map. Restore X into a byte plane. For a predicate with `g` groups let `s_i` be its zero-based i-th subject ordinal. Strict increase implies that `x_i = s_i-i` is nondecreasing in `[0,S-g]`. A complete support stores no symbols. Otherwise select `b` in {8,16,32} minimizing

```text
g b / 8 + 4 floor((S-g) / 2^b).
```

Store low bits in whole bytes and a cumulative end for every high bucket except the last. The current high bucket advances while its end does not exceed `i`. Its index and low bits recover `x_i`, hence `s_i`. Empty buckets need no special case. A Y tile visits PS ordinals in increasing order, so its cursor never needs to retreat. For `P` predicates and `m` groups, total temporary map data `M` and run-header size `R`, the guarded byte bound is `P R + max(2m, m+M, M+8C)`, plus the role-offset reservation and stack guard. If rejected, the original monotone cursor path remains available. `TL_SUCCINCT_OWNERS=rows` stores four-byte differences everywhere for an ablation. `gaps` uses the width rule. The byte alphabet is an eligibility choice for this temporary map. There is no new on-disk structure.

### A34 words of prefix membership without stored masks

A34 `f7e4668e` implements a second way to invert a fixed prefix, using the same stable-subsequence fact. For a slice of up to 64 bits at level `j` let `E` mark the positions with the requested polarity. Ask level `j+1` for exactly `popcount(E)` membership bits, in order. Deposit the result at the set positions of `E`. The deepest layer returns its own `E`. The parent candidates and the child's consecutive input positions are in order-preserving bijection, proving by induction that the returned word marks exactly the source positions with the entire prefix. Every gate keeps a single current bitplane word, an offset and a polarity. It can begin unaligned, retaining the unused suffix for the next request. No full-length masks are formed.

With `r_j` the number of positions still admitted before digit `j`, the stream reads at most `sum_j(ceil(r_j/64)+1)` payload words for one tile, plus the rank setup. It processes `O(d ceil(r_0/64))` small recursive calls at worst. This can backfire for many tiny tiles because each restarts at the same source range. `TL_SUCCINCT_STEP=pull` uses the sparse software bit deposit. `table` instead splits the availability word into bytes. Each byte mask `m` has `2^popcount(m)` valid packed inputs, so concatenating all small tables needs just `3^8 = 6,561` bytes plus 512 bytes of base addresses. The count follows by the binomial theorem. This constant table and the A28 route table belong to executable memory, shared across queries and independent of the graph. They are absent from the index image.

```mermaid
flowchart LR
    subgraph prior["Whole graph"]
        X["All SP owners"] --> B["Expand all n tags"]
        B --> Y["Carry all Y digits"]
    end
    subgraph bounded["Disjoint high-O intervals"]
        P["Numeric prefix partition"] --> J["Select cursor or word pull"]
        J --> A["Increasing B group ranks"]
        A --> L["X cursor or owner slack"]
        L --> T["At most C tags"]
        T --> C["Carry only remaining digits"]
        C --> O["Emit leaf or sort OSP ties"]
    end
```

### Fixed workspace versus global reconstruction

The [A34 process ledger](../bench/vldb/unified/succinct/results/transport-a34.jsonl) uses the same 10M image, with `TL_SUCCINCT_TILE=524288` for the bounded arms. Two tile planes consume 4,194,304 B. The temporary owner map is optional and charged separately within the original 64 MiB limit. The global control enables all A31 switches. Other arms use the same controls plus the specified tile options. Each of seven proof processes checks 4M POS and 10M OPS, POS and OSP against independent SHA-256. Six balanced rotations time the first three scans, bracketed by two processes using independent selects. Audit using `python3 "$U/transport_panel.py" --study a34`. Use the same flag to replay. Median times are milliseconds.

| Method | POS 4M | OPS 10M | POS 10M | Median CPU s | Maximum RSS B |
|---|---:|---:|---:|---:|---:|
| Tiled, independent selects | 3,166 | 8,985 | 5,462 | 14.722 | 77,447,168 |
| Global A31 | 136 | 403 | 484 | 1.049 | 161,857,536 |
| Tiled, cursor | 323 | 1,838 | 1,087 | 3.255 | 79,413,248 |
| Cursor + owner rows | 313 | 1,164 | 1,045 | 2.569 | 103,530,496 |
| Cursor + owner gaps | 306 | 1,125 | 978 | 2.413 | 87,670,784 |
| Pull + gaps | 245 | 889 | 875 | 2.054 | 88,457,216 |
| Byte table + gaps | 203 | 795 | 812 | 1.829 | 87,670,784 |

Independent selects use `TL_SUCCINCT_STEP=seek`. The cursor is the default within opted-in tiles. The owner rows, owner gaps and word pulls use the respective variables above. All tiled arms stream the same number of output triples. On OPS the cursor reduced nominal image reads from 9,761,216,296 to 992,961,312 bytes. Reusable owner gaps cut them to 170,741,432. The table version read 187,439,616 bytes because the high planes are revisited per tile. It took less CPU than the cursor variant and 74% more than global A31, at 54% of its peak RSS. The owner map costs another query-time stable transpose of four million groups. No result establishes that a particular tile size scales to billion-edge scans, nor that the byte table helps on another CPU.

### A35 and A36 domain width and bound-predicate selection

`c1232a6c` switches to u64 transient tags when the combined S and P ordinal widths exceed 32 bits. Admission halves the maximum number of tags. The owner map check also charges the wider planes. The test uses 65,537 distinct S and P labels, S values reaching u64::MAX, and both OPS and OSP under a 2,048-slot cap. No wider durable record appears. Images with over 2³²−1 edges still bypass this experimental scan path. With `TL_SUCCINCT_TILE=auto`, ordinary eligible sweeps run first, then a denied request can use up to 1,048,576 tags. An explicit numeric capacity requests tiles first.

`102fb509` observes that A34 works equally for X if *all* its digits are requested. X uses least-significant digit first, which changes traversal order but leaves exact equality to a P code invariant. For one P use `TL_SUCCINCT_SELECT=walk` to invert increasing PS ranks, or `pull` or `table` to consume membership words without relation-length temporary masks. The `cached` arm retains materialized masks with the same sequential owner cursor. The original mask version still owns the default within this opt-in path. A complete P support remains an identity mapping under every choice.

The [bound-P panel](../bench/vldb/unified/succinct/results/transport-a36.jsonl) reuses the 10M graph and validates six independent ordered digests per arm. Audit with `python3 "$U/transport_panel.py" --study a36`. All optimized arms explicitly use `TL_SUCCINCT_SWEEP=all` for this test, overriding the provisional 32,768-result minimum. Six timed rotations are bracketed by two controls. The 10k column pools the observations from all five 10k prefixes. The 260k column uses one prefix. Both are medians under local contention.

| Subject support | 260k ms | 10k ms | Slot 280 nominal bytes | Slot 280 buffered positions |
|---|---:|---:|---:|---:|
| Prior | 1,420 | 66.02 | 35,189,712 | 0 |
| Materialized mask | 29.99 | 5.92 | 3,536,064 | 9,105,632 |
| Mask + owner cursor | 30.29 | 6.71 | 3,536,064 | 9,105,633 |
| Increasing PS ranks | 35.66 | 6.86 | 2,786,704 | 145,626 |
| Word pull | 37.21 | 8.69 | 3,317,320 | 145,626 |
| Byte table pull | 31.83 | 8.06 | 3,317,320 | 145,626 |
| Tiled cursor | 36.49 | 6.16 | 2,788,184 | 145,627 |

Lower temporary traffic did not guarantee lower latency. The materialized mask won this sample and uses roughly `m/4` bytes of scratch before disposal. At one billion SP groups this exceeds the configured memory cap even for a small output. Increasing PS ranks and word pulls remain eligible as a function of the requested rows and fixed cursor state. The bound concerns workspace. Billion-edge timings remain unmeasured here.
