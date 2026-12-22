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

## A18 recursive weighted transposition

A18 (`026d5d95`) targets a different source of redundancy. In each PS row, many sorted object ordinals may share a high prefix. The ordinary wavelet representation sends those high bits through every stable partition once per edge. Can a row send each observed high prefix only once, without losing reverse navigation? This study treats the A1 transposition itself as a recursive representation primitive. It applies independently to the entire graph or to the residual graph after signed extraction.

### Representation

Each nonempty row is a strictly increasing list of D-bit object ordinals, with `D=⌈lg |O|⌉`. Split this width at selected suffix lengths `D > j₁ > … > jₖ = 0`. At each stage, partition every current row into maximal runs with the same next digit. A digit has `jᵢ₋₁−jᵢ` bits, with `j₀=D`. Keep one digit per run and one delimiter bit per retained digit, set on each row's first digit. Represent the digit sequence by an MSD wavelet matrix. Concatenate the suffix lists **in the stable terminal order of the retained digits**. Each retained digit corresponds to exactly one nonempty child row. Continue on those rows. At suffix width zero every digit already identifies one actual edge because the triples are distinct.

`TLSUCC08` prefixes the ordinary image header with 16 bytes holding its identifier and a bitmask of positive suffix widths. Persist the bands deepest first. The bottom delimiter length is the residual edge count, and each higher length is exactly the next delimiter's one count. This avoids per-band size fields. The top delimiter must have one bit set per PS group. A flat image remains byte-identical to the earlier format. Each incidence belongs to one terminal digit, with its path of shared prefix digits and no stored inverse permutation.

```mermaid
flowchart TB
  subgraph before["Flat object stream"]
    S["One PS group"] --> B["One position per edge"]
    B --> Y["All D bits at every position"]
  end
  subgraph after["Recursive transposition"]
    G["PS groups"] --> A["Starts of high digits"]
    A --> H["Stable high-digit matrix"]
    H -->|"one child per terminal occurrence"| W["Starts of suffix rows"]
    W --> P["Next stable digit matrix"]
    P -->|"repeat through suffix zero"| L["One terminal per edge"]
    L -->|"select, then row owner"| P
    P -->|"select, then row owner"| H
    G --> E["Monotone cumulative excess"]
    A --> E
    E --> Q["Exact group counts and full-domain proof"]
  end
```

**Correctness.** Within each row a digit appears once, in sorted order, and its remaining suffixes remain sorted and distinct. Stable transposition preserves the order of all rows having that digit. For any consecutive set of current rows, expand its two row boundaries to digit positions, then map those cuts through the exact digit's matrix ranks. The result selects precisely the corresponding consecutive child rows, even if the interval is empty. Repeating this operation proves the weighted boundary theorem by induction down to the final digits. Inverting a terminal position uses inverse select and delimiter ownership once per level. Thus the terminal stream for a full object still has PS order. A fixed predicate substream has strictly increasing subjects. Numeric range enumeration descends digits in increasing order. Multi-row PO seeks and the reverse interval COUNT proof remain valid unchanged at the logical level.

**Joining two PS rows.** Synchronize their high-digit searches. Each surviving high digit determines a different child-row ordinal in each operand. Intersect those suffix rows recursively and emit in digit order. These subanswers are disjoint. A complete high-digit row alone cannot prove full coverage. For instance, two lists containing only even and only odd codes can both hit every high prefix. The tests include this counterexample and every nonempty cut mask for a seven-bit graph with uneven multiplicities and several predicates. Both early termination and complete enumeration are checked.

### Restoring the degree shortcut

The first prototype (`f3b10742`) [lost the bounded-work full-domain certificate](../bench/vldb/unified/succinct/results/bands/uncounted-interval.txt) because the top-level cardinality counts packets. Let `Pᵢ` be the number of high-digit packets before PS group i, and `Tᵢ` its original edge boundary. The surplus `Eᵢ=Tᵢ−Pᵢ` is monotone because each packet contains at least one edge. For a consecutive interval of whole PS groups, the edge mass is exactly its packet count plus the difference of the two surplus values. This restores exact degree and allows full-domain COUNT when the true weight reaches the object alphabet size. A complete high-digit count is a cheap necessary filter before computing that weight.

With m PS groups, n edges and M top packets, the final surplus is `F=n−M`. F=0 needs no storage. Otherwise set `b=bit_length(⌊F/m⌋)`. Retain m low values of b bits and a unary high vector of length `m+⌊F/2ᵇ⌋` with ones at `i+⌊Eᵢ/2ᵇ⌋`. The final boundary is implicit. Charge the entire Elias–Fano structure as navigation. The arithmetic must use PS order throughout. `b17dd453` [failed an irregular-order test](../bench/vldb/unified/succinct/results/bands/mixed-order.txt) by subtracting PS cuts from offsets originally emitted in SP order. Enumerating both delimiter sets in increasing physical order fixes the underflow and removes the need to sort any offset array.

### Exact space optimization

Define `Mⱼ` as the total number of distinct `O≫j` prefixes counted separately within each PS row. Then `M₀=n` and `M_D=m`. For each adjacent pair x,y in the same sorted row accumulate one count in `f[bit_length(x XOR y)]`. The pair crosses a prefix boundary at j exactly when its histogram position exceeds j. Every row contributes one first prefix. Thus

`Mⱼ = m + Σ_{r>j} f[r]`.

These values are independent of the other chosen cuts. A higher-level stable transposition only reorders rows. It cannot merge two runs across different parent prefixes. This is the property that permits pricing exponentially many split sets from one adjacent-pair pass.

A sampled bitvector of length x occupies exactly `V(x)=8(⌈x/64⌉+⌈x/512⌉)` bytes. For any arc from width h to j, its complete matrix and delimiter cost is `(h−j+1)V(Mⱼ)`. Add `V(m+⌊F/2ᵇ⌋)+8⌈mb/64⌉` to a top split arc with positive surplus. A nonempty cut set pays the 16-byte extension. The minimum-cost continuation from width h is the minimum, over allowed j<h, of that arc cost plus the optimum continuation at j, starting with zero at width zero. The first arc uniquely decomposes any solution. Induction proves exact optimality among these band choices. Internal digit widths are capped at 20 for construction memory. The final digit can use the remaining word width. Flat wins a tie. The search takes `O(n+D²)` time and `O(D)` additional words including the histogram.

The [separate Python checker](../bench/vldb/unified/succinct/band_score.py) recomputes whole-object admission with explicit subject sets, directly counts occupied prefixes per row, and enumerates every legal mask on both 15-bit pilot graphs. All 65,536 candidate prices across the four graph and extraction combinations agree with the chosen minimum and the measured flat, one-cut and optimal image totals. Use `band_score.py` to recompute the optimum from the [recorded counts](../bench/vldb/unified/succinct/results/bands/packets.csv), or `band_score.py --data <pilot-root> --output <new.csv>` to regenerate them. This claim concerns the total image price given the chosen physical family and extraction. Other decompositions can be smaller.

**Construction and access costs.** Stable terminal digit order is reversed-bit order for each MSD matrix. Histogram the edge mass by reversed digit and scatter each suffix once into that bucket. The first edge of each run starts a child row. Write one high digit at the front of the consumed source array and discard unused capacity. No edge sort joins these layers. A loose bound for the object cascade is `O(kn + Σᵢ (jᵢ₋₁−jᵢ)M_{jᵢ} + Σ_{i<k}2^(jᵢ₋₁−jᵢ))` operations with k band matrices. Temporary ordinal space is linear in n, with at most one active scatter histogram and up to three symbol columns while packing high digits. All earlier local-ID mapping costs remain. Exact forward-to-reverse cuts spend D rank layers plus up to k−1 extra delimiter selects. Inversion spends D select layers and k row-owner ranks. A synchronous intersection also pays for each matched prefix expansion, even if suffixes turn out disjoint. These costs can outweigh saved bytes. Full ordinal sweeps invert the bands bottom-up with the same stable histogram rule and transient columns. A18 falls back to the scalar six-order implementation for a split residual above the full-column threshold, and declines the A7 lift for split inputs. The earlier windowed fast path applies to flat streams.

**Prior work.** [The wavelet matrix](https://arxiv.org/abs/1405.1220) establishes stable layered partitions. [Run-bounded FM-indexes](https://drops.dagstuhl.de/storage/00lipics/lipics-vol265-sea2023/LIPIcs.SEA.2023.7/LIPIcs.SEA.2023.7.pdf) already exploit run heads and lengths. [Partitioned Elias–Fano](https://homepages.dcc.ufmg.br/~mirella/DCC851/Exemplos%20Artigos/ottaviano-SIGIR2014-bestpaper.pdf) uses partition-cost optimization. [Faster Wavelet Tree Queries](https://arxiv.org/abs/2302.09239) explores multiary wavelet primitives, and [Trie-Compressed Intersectable Sets](https://arxiv.org/abs/2212.00946) treats synchronized compressed intersection. A18 investigates a specific combination of invariants. Each sorted row contracts prefix occurrences independently, transposes children by the parent's stable terminal order and preserves a common reverse occurrence coordinate. The same adjacent-change histogram prices every depth, including the extra exact-weight navigation term. We have no priority result for that combination.

### A18 results and limitations

Set `TL_SUCCINCT_BUILD=fused TL_SUCCINCT_SEEK=pair` and independently vary `TL_SUCCINCT_CHAIN=off|one|optimal`. One allows at most one split. Optimal selects any number by the recurrence above. Both compare with the flat image. The second panel also applies A17's pruned, shared-only switches at 256 extracted rows. The [294 construction runs](../bench/vldb/unified/succinct/results/build-a18.csv) use one primer and six balanced rotations of six arms per fixture. Audit with `build_panel.py --chain` or rebuild from the pinned commit with `--data <pilot-root> --output <new.csv>`. All six policy images are also covered by `evidence.py` with names such as `a18-core-optimal` and `a18-shared-one`.

| Fixture and extraction | Chain | Image B | Median build ms | Median open ms | Process RSS MiB |
|---|---|---:|---:|---:|---:|
| Citations core | Flat | 805,456 | 32.68 | 0.31 | 25.36 |
| Citations core | One | 698,552 | 33.51 | 1.30 | 25.60 |
| Citations core | Optimal | 672,512 | 37.24 | 1.29 | 28.21 |
| Citations shared | Flat | 801,624 | 58.57 | 1.14 | 27.44 |
| Citations shared | One | 725,560 | 59.70 | 1.97 | 27.53 |
| Citations shared | Optimal | 709,832 | 62.19 | 2.13 | 28.19 |
| Repeated 1M core | Flat | 1,547,200 | 59.44 | 0.63 | 43.85 |
| Repeated 1M core | One | 705,016 | 50.03 | 0.35 | 42.82 |
| Repeated 1M core | Optimal | 563,872 | 60.17 | 0.28 | 42.81 |
| Repeated 1M shared | Flat | 1,167,432 | 92.89 | 1.32 | 41.23 |
| Repeated 1M shared | One | 536,256 | 84.57 | 1.11 | 40.02 |
| Repeated 1M shared | Optimal | 430,416 | 91.04 | 1.07 | 40.05 |

[Core](../bench/vldb/unified/succinct/results/a18-core-optimal/) citations chose suffix lengths 13, 11 and 9. The four streams contain 48,599, 106,043, 191,423 and 352,807 digits. The image fell 16.5% to 1.91 bytes per triple before the shared term dictionary. Build slowed by 14% and open by about four times. Extraction and partitioning interact. Factoring out frequent objects makes the remaining streams less compressible, so the [combined](../bench/vldb/unified/succinct/results/a18-shared-optimal/) image was 37,320 B larger than the optimal core. On repeated data one cut improved space and build time simultaneously. The other five fixtures retained flat storage. Planning time on these inputs has no image payoff.

| Citations core, local probes | Flat | One | Optimal |
|---|---:|---:|---:|
| Full SPO sweep ms | 48.46 | 45.31 | 41.48 |
| Reverse adjacency p50 µs | 71.67 | 66.33 | 55.42 |
| Reverse adjacency p99 µs | 3,921.67 | 3,433.83 | 3,066.75 |
| PO seek hit p50 µs | 0.88 | 0.96 | 1.13 |
| SP seek hit p50 µs | 0.88 | 1.33 | 1.38 |
| SP common COUNT p50 µs | 1.75 | 2.29 | 3.04 |
| SP common COUNT p99 µs | 10.08 | 12.17 | 14.96 |

These [flat](../bench/vldb/unified/succinct/results/a18-core-off/), [one-cut](../bench/vldb/unified/succinct/results/a18-core-one/) and optimal query runs were separate diagnostics with 512 probes per operation. Only construction used balanced rotations here. Optimal charged 2,861,336 nominal bytes for the forward common counts vs flat 1,492,600. Reverse adjacency's lower median still hides expensive positive lists. At 256 extracted rows combined optimal reverse adjacency p99 was 168 µs. Shared-only flat remained faster for SP COUNT intersections. This is a storage improvement with a substantial point-query penalty.

## A19 restoring direct successor descent

`db864b25` adds two orthogonal controls to the image from A18. With `TL_SUCCINCT_ROUTING=near` a singleton parent span buys its first child boundary by select and searches the next one or two words for the next set bit. Success is the exact adjacent boundary. Failure buys the original second select. An empty span needs just one select. This bounds extra reads on a very long row. With `route` an SP lower-bound descent retains both the number of smaller digits and the matching digit's terminal address, if present. An exact digit descends directly into the child row for its remaining suffix. If that fails, advance once to the next higher digit and follow first children. A missing digit similarly starts at its lower rank. This is exact since each row is sorted, all descendants of an earlier digit precede the next digit, and each retained digit has a nonempty child. `fused` enables both. Neither modifies the image. Tests force long gaps, word boundaries, missing labels, exhausted child rows and arbitrary starting bounds.

The [core SP](../bench/vldb/unified/succinct/results/frontier/a19-core-spo/), [core PO](../bench/vldb/unified/succinct/results/frontier/a19-core-pos/), [shared SP](../bench/vldb/unified/succinct/results/frontier/a19-shared-spo/) and [shared PO](../bench/vldb/unified/succinct/results/frontier/a19-shared-pos/) panels use `7dc84586`. Audit via `reverse_panel.py --study frontier-a19-core-spo` and substitute the appropriate base and axis. Each panel loads the flat and optimal A18 images, pinned against the construction hashes. The optimal image is opened four times, once per routing arm. Full runs across both pilot graphs completed 12,017,664 checked calls including primers. Each group rotates twice through all eight seek/degree or nine COUNT positions. The direction-specific galloping control applies only to COUNT. Shared retains A17's pruned directory and shared-only envelopes.

| Citations, median p50 µs | Native | Array | Dense | Flat | Optimal | Near | Route | Fused |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Core SP seek hit | 0.67 | 0.25 | 0.25 | 1.08 | 2.00 | 1.67 | 1.60 | 1.31 |
| Core SP seek bound | 0.58 | 0.29 | 0.33 | 1.17 | 1.83 | 1.56 | 1.56 | 1.38 |
| Core PO seek hit | 0.75 | 0.29 | 0.25 | 1.04 | 1.54 | 1.29 | 1.52 | 1.29 |
| Core SP common edge | 6.73 | 0.67 | 0.73 | 2.60 | 6.08 | 4.65 | 6.19 | 4.96 |
| Core PO common heavy | 17.08 | 4.54 | 0.29 | 543.10 | 677.69 | 615.90 | 671.35 | 609.98 |
| Shared SP common edge | 6.75 | 0.71 | 0.77 | 3.31 | 6.83 | 5.19 | 6.69 | 5.29 |
| Shared PO common edge | 9.60 | 0.92 | 0.79 | 29.33 | 35.29 | 33.69 | 35.15 | 33.02 |
| Shared PO common heavy | 18.33 | 5.13 | 0.33 | 1.21 | 1.21 | 1.21 | 1.21 | 1.21 |

Core SP seek hits charged 822,936 B before both improvements and 507,432 B after, compared with flat's 468,680 B. Core SP edge COUNT p99 remained worse at 20.00 µs vs flat 12.63 and native 17.52. Generic reverse heavy intersection remained very slow and p99 rose from optimal 3.81 to fused 5.19 ms in this run. Routing only changes SP seeks, so differences between near and fused on this group are noise. Shared heavy PO queries bypass these changes entirely, reading identical bytes in all five experimental arms. Shared PO edge COUNT p99 remained 239 µs vs native 48. The extracted-rows choice is critical, and neither routing trick by itself closes the cost gap.

## A20 joint extraction and digit selection

The A18 citation regression asks a precise question. Which whole objects should leave the matrix if the matrix can *also* change its digit boundaries? The first tractable family keeps the A12 candidate order fixed and admits only prefixes passing A12’s row and signed-membership budgets. It retains the original O alphabet in any nonempty residual, so removing objects leaves unused codes. This buys stable digit boundaries and makes joint pricing possible in one sweep. Empty residuals drop all three maps. Current image validation requires at most as many O codes as residual edges, so we skip prefixes violating this limit even when another wire format might encode them.

`5cbb8bcd` implements this policy. Use `TL_SUCCINCT_BUILD=fused TL_SUCCINCT_SEEK=pair TL_SUCCINCT_LEAVES=256 TL_SUCCINCT_SLICES=priced TL_SUCCINCT_INTERSECT=word TL_SUCCINCT_CERTIFICATES=rows TL_SUCCINCT_DIRECTORY=pruned TL_SUCCINCT_ENVELOPE=shared TL_SUCCINCT_ROUTING=fused TL_SUCCINCT_CHAIN=optimal`. With `TL_SUCCINCT_JOINT=off` the reference fully extracts the admitted set, compacts O and then prices digits. A nonnegative integer `e` selects the **longest** eligible prefix within `e` percent of the minimum stable-alphabet image, rounded down to whole bytes. Zero thus minimizes bytes with longer prefixes breaking ties. `TL_SUCCINCT_TRACE_CHOICE=1` emits every candidate and the chosen one. All switches are research-only.

```mermaid
flowchart LR
  subgraph old["A18"]
    F["Frequency budget"] --> E["Extract all admitted labels"]
    E --> R["Renumber O"]
    R --> D["Select digit cuts"]
  end
  subgraph joint["A20"]
    G["Frequency budget"] --> K["Whole-object removal order"]
    K --> L["Per-row nearest surviving labels"]
    L --> M["Packet counts for every prefix"]
    K --> H["Role supports and signed row costs"]
    M --> J["Exact total for each prefix and its best cuts"]
    H --> J
    J --> P["Select one and materialize once"]
  end
```

### Removing a label and all of its prefixes

Fix an SP row, its sorted distinct original object codes, and their extraction ranks `0…K−1`. All other codes have rank `K` and survive forever. Write `D` for the code width. For a code `x` deleted at rank `r`, let `L,R` be its nearest left and right codes of **strictly larger** rank. Let `b(x,y)` be the bit length of `x xor y` and define `b(x,missing)=D+1`. Set `h=min(b(x,L),b(x,R))`.

**Loss lemma.** Deleting `x` reduces the number of distinct `q`-shifted codes in the row by exactly one for `0 ≤ q < h` and by zero for `h ≤ q ≤ D`. At deletion, larger-rank neighbors are the remaining row after removing `x`. A shared right-shift prefix occupies a consecutive interval. Any surviving copy of `x >> q` therefore occurs at its nearest remaining neighbor on that side. Two codes have equal shifted prefixes exactly when `q ≥ b(x,y)`. Taking the better side proves the claim, including loss of the whole SP group when both neighbors are absent.

A strictly decreasing stack of pending extraction ranks implements the neighbor test. An arrival pops all smaller ranks. For each pop, the arrival is the first surviving code on its right and the new stack top is its surviving predecessor. An unremoved code empties the stack and serves as the next left anchor. End of row flushes without a right neighbor. Each removable occurrence is pushed and popped once. Unique triples ensure distinct finite ranks within a row. This use of nearest neighbors for the longest common prefix has close precedents in text compression, including [Kärkkäinen, Kempa and Puglisi’s LZ77 factorization](https://arxiv.org/abs/1212.2952). The proposed storage contribution combines all rank-indexed losses with the weighted transposition recurrence and disjoint role support pricing. There is no priority claim for the stack, longest-prefix argument or shortest path.

Initially count each row’s first code at bin `D+1` and each later code at the bit length of its XOR with the previous code. For any shift `q`, the sum of bins above `q` counts exactly the runs of distinct shifted codes. Record one loss in bin `h` at each occurrence’s extraction rank. By the lemma, subtracting those losses preserves the run-count invariant for **every** shift. Suffix sums after each rank supply the entire A18 packet histogram. Changes are local even if deletions split off very many whole rows.

For S and P, the last incident rank determines how long the label survives. For the selected side the first incident rank determines when a subject enters support. Combine disjoint buckets by cardinality, minimum, maximum and gcd of pairwise differences. On union, the gcd becomes the gcd of both component gcds and the distance between their minima. For `k>1` distinct values, the set is an arithmetic progression precisely when `(k−1) gcd = max−min`. Necessity is immediate, and sufficiency follows because there are exactly `k` admissible lattice points. Otherwise cardinality and span determine the A3 representation cost. These statistics suffice to price all maps without building a copy for each prefix.

The price adds 32 header/checksum bytes, the three residual maps, A and X at their surviving widths, the least feasible A18 cost, and any selected section. A nonempty selected section costs 16 header bytes, its support map, 24 bytes per PO key and tag plus signed membership words and any pruned directory. One predicate and 4–256 rows guarantee a degree partition with at most 256 classes, so its padded code bytes are fixed. More general directory choices are outside the priced family.

Given the ranked codes, the loss computation takes `O(n + KD)` time and `O(KD + K + D)` words. Actual A20 uses a binary search on the object alphabet per edge, an expected constant-time label map and `O(p)` temporary predicate records. Pricing all digit schedules costs `O(KD²)` or less, and direct repricing of `B` signed PO rows costs `O(KB)`. Add initial sorting, A12 candidate selection and one ordinary materialization. The proof concerns the **least serialized byte count in this family**. It cannot certify the best arbitrary subset, a reordering of codes, server latency, or a trade-off between CPU and bytes. Packed posting controls and earlier compact renumbering remain valid competitors.

### Verification and negative outcomes

For seven codes across five permanent-neighbor patterns, [the loss tests](../bench/vldb/unified/succinct/terminals/joint/loss.rs) examine all 5,040 rank permutations and every prefix and shift against explicit sets. Additional [image tests](../bench/vldb/unified/succinct/terminals/joint/tests.rs) remove complete roles, include duplicates and extreme IDs, and reopen every admitted prefix in all six orders. [The independent price check](../bench/vldb/unified/succinct/joint_check.py) uses `67489e2e`, whose `TL_SUCCINCT_JOINT=rows:N` diagnostic forces each eligible descriptor count. Each separate process writes an actual image and reopens it. Python obtains the split mask, residual size, support and descriptor count directly from bytes, locating sections by popcount on stored delimiter bits. It also checks all seven zero-extraction digests against A18. Replay with `python3 "$U/joint_check.py" --data DATA --output NEW.csv`, or omit both arguments to audit the retained [physical prices](../bench/vldb/unified/succinct/results/bands/price-check.csv). Open and size checks on all candidates complement the full operation checks on the four selected policies.

| Training fixture | Eligible prefixes | A18 core bytes | Greedy compact bytes | Minimum stable bytes (PO rows) | +1% bytes (rows) | +5% bytes (rows) |
|---|---:|---:|---:|---:|---:|---:|
| GO | 56 | 195,624 | 202,872 | 195,432 (1) | 197,248 (2) | 202,872 (79) |
| Citations | 257 | 672,512 | 709,832 | 665,640 (3) | 672,128 (15) | 698,920 (148) |
| Repeated 1M | 257 | 563,872 | 430,416 | 430,416 (256) | same | same |
| Skew 1M | 2 | 2,820,776 | 2,521,912 | 2,521,912 (1) | same | same |
| Uniform 1M | 1 | 2,742,528 | 2,742,528 | 2,742,528 (0) | same | same |
| Tagged 1M | 1 | 3,515,912 | 3,515,912 | 3,515,912 (0) | same | same |
| Sparse 1M | 1 | 15,899,696 | 15,899,696 | 15,899,696 (0) | same | same |

The 575 predictions exhibit sharply nonmonotone costs. On citations 240 successive changes increased bytes, 13 decreased them and three tied. Three extracted descriptors reduced image bytes 6.2% vs greedy and 1.0% vs the A18 core. The next marginal benefit from removing more data need not repay either a support expansion or another directory. GO alternated the sign of strictly consecutive nonzero changes 25 times.

The [greedy](../bench/vldb/unified/succinct/results/a20-off/), [minimum](../bench/vldb/unified/succinct/results/a20-0/), [one percent](../bench/vldb/unified/succinct/results/a20-1/) and [five percent](../bench/vldb/unified/succinct/results/a20-5/) single-process runs each check 24 operations per graph. These timings were unbalanced diagnostics, including choice logging during joint builds. Citation PO common COUNT p99 rose from 187 µs to 741 µs at minimum size, 611 µs at one percent and 253 µs at five percent. Forward common COUNT p99 fell from 23.5 µs to 15.8 µs at minimum. The minimum policy added substantial build work even on sparse, with no admissible extraction. The repeated graph exposed a more serious regression. Equal image size hid an increase from 46,048 to 4,298,984 nominal bytes for 128 SP COUNT intersections and a p50 rise from 0.625 µs to 35.8 µs. Its full-row shortcut compared the residual degree to the unchanged alphabet cardinality, which includes absent labels. Retaining those labels changes what completeness means.

## A21 certifying occupied codes

`c3b9c5b2` adds `TL_SUCCINCT_LIVE=1`. On loading or building, count distinct extracted O labels present in the residual map, coalescing all predicates of each selected label. Under whole-object extraction each of those codes is empty, every other mapped label is used, and the count is zero when the alphabet has been compacted. The check takes one map lookup per selected object, a walk over the sorted PO descriptors and one machine word of resident metadata. No bytes are written to the image. This relies on trusted images emitted by these builders and does not apply if another design splits occurrences of a label across representations.

Let `v` be the map cardinality minus empty labels. Since each SP row is distinct, any row of exact weight `v` contains all occupied codes. A packet at suffix width `j` has at most `2^j` labels. A complete row needs **at least** `ceil(v/2^j)` packets. It may occupy more when empty codes are scattered. The threshold cheaply rules out small rows and exact weight equality proves coverage, so COUNT can return the other row’s weight. Enumeration still traverses actual matches. Tests use holes in each four-code group, two predicates on every extracted object, incomplete rows, both flat and split storage, and both compact and stable alphabets.

The [disabled](../bench/vldb/unified/succinct/results/a21-0/) and [enabled](../bench/vldb/unified/succinct/results/a21-1/) controls use the same executable, zero-percent joint policy and seven A20 graphs. The repeated 1M case returned all 131,072 matches across 128 SP common counts. Nominal bytes fell from 4,298,984 back to 46,048 and p50/p99 fell from 27.96/31.63 to 0.50/0.67 µs. The other 167 graph/operation records had identical work and answer counters. This addresses the known completeness regression. It did not reduce the cost of generic sparse citation intersections.

## A22 joint construction controls

`225603d4` tests two independent construction accelerators via `TL_SUCCINCT_ASSEMBLY=plan|emit|both`. The plan arm bypasses choice analysis when there are no candidates and no request for a diagnostic trace. Otherwise it translates contiguous known IDs by subtraction, or uses a direct 32-bit table when the interval contains at most four times as many values as the alphabet and no more than 2²⁰ positions. An additional 16-bit table maps their ordinals to ranks when the alphabet fits that cap. Emit applies the same direct table rule to irregular P and O alphabets during final positioning, retaining the original progression and sparse paths. Peak extra allocations are at most 6 MiB for the planner tables or 8 MiB for both final tables, which are released before transposition. Unknown external RDF IDs never use these tables. The durable maps are unchanged.

The [294-process panel](../bench/vldb/unified/succinct/results/build-a22.csv) uses six Latin rotations after one primer per graph/arm. Run `python3 "$U/build_panel.py" --assembly`. Every image digest matches a separately built A18 or A20 reference. All stable arms use the zero-percent policy with A21 enabled and no diagnostic trace.

| Median build ms | A18 core | Greedy | Stable | Plan | Emit | Both |
|---|---:|---:|---:|---:|---:|---:|
| GO | 6.42 | 10.71 | 16.86 | 11.60 | 11.82 | 9.96 |
| Citations | 37.89 | 59.11 | 48.93 | 42.49 | 55.01 | 42.31 |
| Uniform 1M | 71.21 | 86.61 | 110.10 | 76.18 | 117.84 | 86.67 |
| Repeated 1M | 50.80 | 76.97 | 89.61 | 87.29 | 93.01 | 82.30 |
| Skew 1M | 104.80 | 139.30 | 169.93 | 144.58 | 129.14 | 100.03 |
| Tagged 1M | 154.33 | 153.41 | 310.65 | 154.48 | 254.30 | 166.53 |
| Sparse 1M | 255.08 | 254.47 | 361.91 | 217.48 | 407.30 | 229.47 |

Citations with both enabled reached 8.34 million resident sorted edges/s and 26.8 MiB process RSS. It was 28% faster in elapsed build time and 6.2% smaller than greedy, while still slower than core. Skew showed a gain against both comparators. Repeated took longer than greedy at identical bytes. Plan alone dominated the three cases with no admitted extraction. Wall times include local contention, system CPU counters have coarse resolution and these numbers exclude RDF parsing, dictionary construction, sorting into SPO and writing the output.

## A23 a controlled relaxation of single-copy storage

A19’s generic reverse join still pays many inverse selects when lists hardly overlap. A23 asks how much *partial duplication* buys better filtering. The control keeps the same A20 minimum image, occupancy enabled and both construction accelerators. `b690b04b` adds an optional array of subject quotient codes, one per **residual** edge in the matrix’s terminal order. Reading any one quotient cannot in general identify the subject. The array nevertheless copies endpoint information, so the experiment charges every array word to `replicas` plus 16 framing bytes. These are hybrid results. A one-bit omission in particular approaches a duplicate subject stream.

Let `S` be the residual subject cardinality and choose `0 < r < w(S)`. The stored code of an occurrence with dense subject ordinal `s` is `q=s>>r`. A packed array costs `8 ceil(n_res (w(S)−r)/64)` bytes. The first implementation operates on a 64-bit host with at most `2³²−1` residual edges. Other hosts, larger inputs, invalid shifts or tiny alphabets retain the exact unassisted relation. The joint price applies before adding this array. There is no claim that the same extraction minimizes the combined cost.

**Schedule invariance.** For any feasible cuts in A18 the final edge order equals stable sort of the PSO source by bit reversal of the full fixed-width O code. Each wavelet matrix consumes its digit most significant bit first, making reversed digit bits the terminal sort key. Expanding a packet preserves the local suffix order. Induct on levels, since a subsequent stable digit sort places reversed bits of the next digit before all preceding bits and retains PS order on ties. Thus the terminal addresses for quotients can be computed without constructing the final matrices or running an inverse per occurrence. The builder assigns subject ordinals to PSO group starts, propagates them within groups and scatters by a single bit-reversed histogram. This takes `O(n_res + 2^D)` time and temporary `4(n_res + 2^D)` bytes in addition to the packed output, where `D` is residual O width. The histogram can be impractical on a large alphabet.

```mermaid
flowchart LR
  subgraph exact["A20 residual"]
    P["PSO stream"] --> B["Stable weighted bands"]
    B --> X["Terminal intervals by PO"]
    X --> V["Exact rank/select"]
  end
  subgraph assist["A23 optional copied information"]
    P --> H["Stable bit-reversed histogram"]
    H --> Q["Subject high bits in terminal order"]
    X -->|"same positions"| Q
    Q --> R["Merge equal quotient runs"]
    R -->|"ambiguous only"| V
  end
```

A reverse PO interval has increasing distinct subjects and hence nondecreasing quotients. Merge runs directly in the packed array. Disjoint quotient ranges cannot share a subject. An equal quotient restricts the residual subject interval to one aligned bucket of up to `2^r` ordinals and yields exact occurrence spans for both bindings in that bucket. Invoke the weighted subject join on those spans. When a bucket contains exactly two possible subjects and both spans are singletons, two direct tests of the lower subject distinguish all four assignments. Equal test bits give a singleton intersection and unequal bits prove disjointness. These buckets partition the true intersection in subject order. Both enumeration with early stop and COUNT remain exact. This resembles established [segment-wise intersection filtering](https://users.ece.cmu.edu/~franzf/papers/icde2020_zhang.pdf). Here terminal ranks simultaneously locate the coarse evidence and the exact subqueries, so the filter has no independent list or occurrence directory.

Work is linear in examined quotients plus the sum of weighted subquery costs for shared buckets. These spans can still include every occurrence, and a highly unbalanced pair can pay for scanning most of the longer list. The implementation avoids extra query-time vectors. It bypasses the quotient walk for equal spans or a side covering the whole subject domain. The charge includes every packed word load including repeats. As with all existing prototype images, validation checks framing and numeric ranges on trusted inputs and does not reconstruct each claim before serving it.

The [off](../bench/vldb/unified/succinct/results/a23-off/), [one](../bench/vldb/unified/succinct/results/a23-1/), [three](../bench/vldb/unified/succinct/results/a23-3/), [five](../bench/vldb/unified/succinct/results/a23-5/) and [eight](../bench/vldb/unified/succinct/results/a23-8/) arms set `TL_SUCCINCT_QUOTIENT` to the omitted bit count. All 35 graph/arm runs use one diagnostic process each. The enabled runs changed only PO intersection and PO COUNT work counters. [Tests](../bench/vldb/unified/succinct/quotient/tests.rs) also compare every quotient to full inverse navigation across every cut schedule on a five-bit O alphabet.

| Citations, 512 PO counts | Image B | Copied B | p50 µs | p95 µs | p99 µs | Total ms | Inspected B |
|---|---:|---:|---:|---:|---:|---:|---:|
| Off | 665,640 | 0 | 26.75 | 212.79 | 591.92 | 30.62 | 30,772,000 |
| r=1 | 1,272,872 | 607,216 | 1.75 | 28.00 | 165.88 | 6.22 | 6,100,432 |
| r=3 | 1,186,128 | 520,472 | 2.13 | 58.13 | 311.63 | 8.11 | 8,809,032 |
| r=5 | 1,099,384 | 433,728 | 5.17 | 96.88 | 437.67 | 15.07 | 13,885,480 |
| r=8 | 969,264 | 303,608 | 14.88 | 151.88 | 603.17 | 33.57 | 23,195,888 |

The one-bit omission reduced total time 4.9× while increasing bytes by 91%. The eight-bit omission was slower overall even with a better median. GO’s sampled pairs had no common subjects and mostly benefited from early rejection. The repeated 1M case nearly tripled its image at one-bit omission, from 430,416 to 1,274,056 B. Its nominal PO work increased from 292,400 to 378,024 B. This sensitivity motivates measuring substantially cheaper quotient representations and exact no-copy alternatives.

## A24 modular monotone lifting without a list directory

`e9d16eb7` enables `TL_SUCCINCT_PHASE=ef` on A23. Let `U = ceil(S/2^r)` and let `q_i` be terminal-order subject quotients across the *entire* residual. Define `d_i` as the number of strict drops up through position `i` and `z_i=q_i+U d_i`. This is the unique pointwise least nonnegative monotone sequence whose elements reduce to the original quotients modulo `U`. The first value is the least permitted representative. Inductively a nondecrease needs no change of origin and a decrease requires one whole additional universe. A larger choice at any point cannot lower any future choice. Equivalently each adjacent increment is the least nonnegative modular difference, so the arithmetic predates this application.

**Why a global origin works.** All occurrences of one fixed PO label have increasing subject ordinals. Its quotient substream therefore contains no strict drop. Consequently `d` is constant on *any* subrange of that PO interval. The first lifted value determines its origin `U floor(z_first/U)`. Every subsequent quotient in the range is the corresponding lifted value minus that one constant. Neighboring PO ranges may even share the same origin. If there are `k` nonempty PO rows then at most `k−1` drops occur and the lifted maximum is below `kU`. Neither the drop positions nor a separate offset per PO row need to be stored. The exact stable transposition itself supplies the range addresses.

For `N` residual edges, store `b` low bits per lifted value and set bit `i+(z_i >> b)` in a bitvector of length `N+(z_last >> b)`. This is ordinary [Elias–Fano coding](https://homepages.dcc.ufmg.br/~mirella/DCC851/Exemplos%20Artigos/ottaviano-SIGIR2014-bestpaper.pdf). The candidate contribution combines modular monotonicity with transposition-invariant terminal addressability and a single origin per reverse cursor. It requires no new select algorithm. The reader starts with one select for each nonempty cursor, advances through high set bits wordwise, and reads low bits directly. The exact word-rounded replication cost is `8 ceil(Nb/64) + V(N+(z_last >> b))`, charging rank samples as replicas too. Include two additional header words for `b` and the vector length. Try every `0 ≤ b < w(U)` and fall back to raw A23 unless there is a strict net saving. This is a size rule, and can be slower at the same query work. Recovery reads a constant number of words per low code and at most all high words in the selected intervals plus the initial selects. The space guarantee is relative to a **partially replicated** A23 plan.

[The independent verifier](../bench/vldb/unified/succinct/phase_score.py) builds the two original pilot graphs for each shift. Python removes complete labels directly from sorted SPO, sorts surviving rows by reversed stable O codes, predicate and subject, and checks every quotient against raw low bits and high set positions. It also computes the optimal split independently. These [eight profiles](../bench/vldb/unified/succinct/results/bands/phase.csv) cover 1,672,140 positions. Use `python3 "$U/phase_score.py" --data DATA --output NEW.csv` to recreate them and omit both arguments to audit their costs. Exhaustive four-symbol sequences through length seven check minimal lifts, and long tests cover partial cursors and zero low bits.

| Omitted bits | GO replica B | Citation replica B | Repeated replica B | Citation p50 / p99 µs |
|---|---:|---:|---:|---:|
| [1](../bench/vldb/unified/succinct/results/a24-1/) | 126,360 | 509,416 | 158,272 | 2.25 / 162.33 |
| [3](../bench/vldb/unified/succinct/results/a24-3/) | 107,512 | 422,664 | 118,744 | 2.42 / 250.67 |
| [5](../bench/vldb/unified/succinct/results/a24-5/) | 89,200 | 335,912 | 108,808 | 4.71 / 401.33 |
| [8](../bench/vldb/unified/succinct/results/a24-8/) | 62,208 | 205,760 | 105,888 | 12.71 / 460.46 |

For citations at `r=1`, 346,977 surviving occurrences form 23,177 PO rows and 20,418 drops. The best split used nine low bits. The image fell from 1,272,872 to 1,175,088 B and median latency worsened from 1.75 to 2.25 µs. On repeated 1M, replica bytes fell 81% while p99 increased from 7.38 to 11.33 µs. Skew saved only 25,096 B. Uniform, tagged and sparse fell back to packed storage at all four widths. The [disabled control](../bench/vldb/unified/succinct/results/a24-off/) and enabled diagnostic runs still use distinct processes without balanced order.

## A25 comparing projected reverse helpers against ordinary indexes

`5e555902` measures each reverse microkernel against the same keys and expected answers. Both [training graphs](../bench/vldb/unified/succinct/results/frontier/a25-quotient-pos/) include a 32-call smoke round and a 512-call main panel. The latter records a primer and two full rotations per group. Each arm therefore appears 18 times for COUNT, 16 times for seek. Values below are medians of within-round quantiles. All COUNT probes on this native adapter used its fallback path. Reproduce the table using `python3 "$U/reverse_panel.py" --study frontier-a25-quotient-pos`.

| Citations | COUNT sampled edges p50 / p99 µs | COUNT heavy p50 / p99 µs | Seek hit p50 / p99 µs |
|---|---:|---:|---:|
| A20 minimum | 34.33 / 554.10 | 579.90 / 9611.96 | 1.21 / 2.27 |
| Greedy extraction | 28.62 / 211.48 | 1.00 / 2.02 | 1.25 / 3.15 |
| Packed r=1 | 3.10 / 198.21 | 63.15 / 1930.40 | 1.21 / 2.33 |
| Lifted r=1 | 3.33 / 196.88 | 64.04 / 1721.67 | 1.21 / 2.33 |
| Lifted r=3 | 4.25 / 230.92 | 179.10 / 2269.40 | 1.25 / 2.60 |
| Production | 7.85 / 38.62 | 16.10 / 44.69 | 0.71 / 4.58 |
| Sorted POS | 0.83 / 4.77 | 4.12 / 13.81 | 0.27 / 0.90 |
| Galloping POS | 0.54 / 4.35 | 4.25 / 14.23 | — |
| Dense POS | 0.71 / 1.52 | 0.25 / 1.50 | 0.25 / 0.88 |

The memory measures have different scopes. Sorted and dense controls used 3,378,824 and 73,263,912 allocated bytes for the single POS direction. A20 uses a 665,640-byte six-order serialized graph. Greedy spends only 44,192 more bytes here, including 70,647 occurrences across 256 selected descriptors. For the heavy cohort this choice was substantially faster than either partial replica. The lifted one-bit image was 1,175,088 bytes, improved the sampled median over production and had five times its p99. The data support distribution-specific selection, with no universal dominance. Neither the specialized in-memory controls nor their cost accounting represent end-to-end RDF systems.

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

Lower temporary traffic did not guarantee lower latency. The materialized mask won this sample and uses roughly `m/4` bytes of scratch before disposal. At one billion SP groups this exceeds the configured memory cap even for a small output. Increasing PS ranks and word pulls remain eligible as a function of the requested rows and fixed cursor state. This is a space argument, not a billion-edge timing result.

## A37. Signed support programs and an exact forest cover

The flat index pays for all `m` nonempty subject–predicate pairs, even
when many predicates have identical subject sets. A37 changes what a
symbol means in X. A symbol denotes a **shared set of subject ordinals**.
One short, nonrecursive program per predicate reconstructs rank and select
on its actual support. B still has m groups and Y still carries every
object exactly once. This preserves the weighted composition used in reverse
intersections. The experiment is opt-in. No production file format changes.

```mermaid
flowchart LR
    subgraph Before
      S0[Subject] --> A[SP starts] --> X[Predicate matrix]
      X --> R0[PS row] --> B0[Group boundary] --> Y0[Object matrix]
    end
    subgraph After
      S[Subject] --> U[Unary atom starts] --> T[Atom matrix]
      S --> C[Progression]
      T --> F[Add or subtract one atom]
      C --> F
      P[Predicate directory] --> C
      P --> F
      F --> R[PS row] --> B[Same group boundary] --> Y[Same object matrix]
    end
```

### Building the candidate family

For each predicate p, let `D_p` be its increasing list of distinct
subjects, using local ordinal IDs. Equal supports share a class. A
nonempty class D has two options.

* Store D directly as one atom.
* Strip the longest contiguous subsequence of D with constant positive
  gap, breaking ties by the earliest position. The progression forms the
  core and D outside that run is the residual. A singleton uses step one.
  Also consider the progression from first to last with step equal to the
  gcd of adjacent gaps. It contains D. If its missing terms are strictly
  fewer than the first option's residual, store those holes instead and
  subtract them from the progression.

Both contractions give `|R(D)| < |D|`. Only the chosen envelope's holes
are generated, so a sparse high-span set never triggers a universe scan.
The gcd is computed over bounded 32-bit local positions. The selections
depend on the local ID order and can fail under an ID permutation.

Intern all direct sets and residuals by exact list equality, including
the empty set. Add one edge `D → R(D)` for every distinct actual support.
Empty is always available at zero cost. Every vertex has outdegree at most
one and every directed path strictly decreases cardinality. An undirected
cycle would consume one outgoing edge at every vertex of the cycle, hence
would be directed, a contradiction. The resulting graph is a forest.

**Optimization theorem.** For this one fixed alternative per class, the
charged minimum over feasible programs equals a cardinality-sensitive
vertex cover optimum. Each program requires one endpoint of its edge.
Conversely, given a cover, select any retained endpoint of each edge.
Unreferenced atoms can be dropped. Minimize bytes, breaking ties by total
incidences then number of atoms. Every retained nonempty atom now has a
private edge and can be charged to a different predicate. Its size is at
most the support of that predicate. Thus `k ≤ P` and `r ≤ m` for k retained
nonempty atoms and r total retained incidences.

Let `V(t) = 8(ceil(t/64)+ceil(t/512))` bytes and `w(k) = ceil(log₂ k)`
with `w(0) = 0`. For S subjects and P predicates the exact support charge is

```text
16 + 24P + 8k + [k > 0] · (V(S+r) + w(k) V(r)).
```

This replaces `(1+w(P)) V(m)` bytes. Role alphabets, B, Y, outer framing
and checksum widths are the same. The charge includes sample directories
and word rounding. Two dynamic programming tables at each vertex condition
on buying it or skipping it. Entry j minimizes r at exactly j atoms.
If the parent is skipped, require the child. Otherwise take either child
state. Combine children by min-plus convolution. Attach all roots to a
selected, cost-free dummy root. For fixed j the byte function is monotone
in r, so evaluating every finite entry of the root yields the exact
minimum even at wavelet width jumps. Backpointers recover the atom set.
The summed convolution cost and memory are `O(v²)` for v vertices. A
pair in separate subtrees is charged at its lowest common ancestor, and
the extra linear terms sum to at most quadratic work. Construction adds
`O(m log(P+1) + S + v² + r(1+w(k)))` work and `O(m+S+v²)` auxiliary
words on this fixed-width machine. This is an in-memory algorithm.
The prototype admits `P ≤ 1024` and `m ≤ 2³²−1` and uses ordinary X
otherwise. No bound here applies to unrestricted grammar optimization,
arbitrary residual choices, or query latency.

### Navigation and physical contract

When r is nonzero, one marker per subject precedes zero or more
incidences in the unary delimiter U. The atom labels in subject order
pass through an LSD matrix T. A fixed program stores the PS base, count
before the core, first, step, progression count, and signed nullable
atom ID in three 64-bit words. A directory stores the first terminal
address per atom. Let `c` be that atom, `b_c` its base and `a_p` the
logical predicate base. With exclusive prefix ranks,

```text
u(s)       = select₁(U,s) − s               with u(S) = r
E_c(s)     = T_c(u(s)) − b_c                zero for a missing atom
A_p(s)     = min(count, ceil(max(0,s−first) / step))
row_p(s)   = a_p + A_p(s) ± E_c(s)
cut_po(s)  = Y_o(B(row_p(s)))
```

The positive option is a disjoint union. The negative option subtracts
a subset. Therefore each adjacent difference of `row_p` is zero or one,
exactly testing membership. A positive core occupies consecutive positions
in its support. Selection uses arithmetic inside it, or one inverse
atom walk outside it. An incidence at position g belongs to subject
`select₀(U,g)−g−1`. For a negative core with h holes, the j-th retained
position lies in `[j,j+h]`. Binary search on inclusive rank finds it in
`O(log(h+1))` probes. Locating an unknown predicate by PS address adds
`O(log P)` directory reads. Each rank probe costs one marker select and
`O(w(k))` binary ranks, plus existing B and Y navigation for edge cuts.
A37 subject-bound enumeration tests up to P candidates. The scalar
fallback can consequently cost `Ω(SP)` across a subject-major scan.
It also bypasses the older bulk methods. A38 addresses this failure.

The trusted little-endian research image uses `TLSUCC10`, the ordinary
edge and group counts, the three role alphabets, `r,k`, atom offsets,
P programs, U and T, then the ordinary B and Y. Zero atoms omit U and T.
The reader checks framing, sample consistency, extents, atom frequencies
and directory shape. The checksum is for accidental damage. Inputs from
adversarial image authors remain unsupported. `TL_SUCCINCT_FOREST` accepts
`direct` (only intern), `positive` (always strip a run), `strip` (always
use the local signed choice), `cover` (solve the forest), and `auto` (take
the cover only on a strict byte win). All require ordinary, unbanded,
zero-leaf, no-quotient construction. Unknown and absent modes leave
the baseline in place. The byte-only decision has no latency guarantee.

### A37 evidence and limitations

Revision `f4db01c9e2c4da3db5d6f86e31d91830c3391f07` passed 81 tests
including 17,739 weighted small forests compared against all subsets,
every nonempty subset of 13 positions under unsigned and signed
contraction, six-order range checks, duplicate input, early termination,
mixed intersections and malformed images. The independent 262-case
checker from `b8429a0d` passed separately under all five modes with pair
seek and lifted COUNT requested. The lift declines on forest images.

[48 raw image receipts](../bench/vldb/unified/succinct/results/forest-a37.csv)
include process RSS, CPU, build, write and reopen costs. The independent
Python replay reconstructs X by stable inverse scatter and compares every
logical PS row produced by each program to the ordinary support. It also
checks a hash covering the role alphabets, B and Y and re-prices every
support section. These are edge-image bytes. They exclude the external
RDF dictionary, manifest and input. The two native dictionary charges
are 219,531 and 155,204 bytes respectively.

| Training input | Flat | Intern only | Positive | Signed strip | Cover | Auto |
|---|---:|---:|---:|---:|---:|---:|
| Ontology, 71,496 | 195624 | 201160 | 177720 | 177720 | 177720 | 177720 |
| Citations, 352,807 | 805456 | 809032 | 801968 | 801968 | 801968 | 801968 |
| Uniform, 1M | 2742528 | 2455368 | 2455192 | 2455192 | 2455192 | 2455192 |
| Repeated, 1M | 1547200 | 1547384 | 1547096 | 1547096 | 1547096 | 1547096 |
| Skew, 1M | 2820776 | 2841952 | 2700952 | 2700952 | 2700952 | 2700952 |
| Tagged, 1M | 3515912 | 3375352 | 3234712 | 3234712 | 3234712 | 3234712 |
| Sparse, 1M | 15899696 | 16048432 | 16047496 | 16047496 | 16047496 | 15899696 |
| Split, 10M | 32695584 | 29340784 | 28274608 | 28274608 | 28274608 | 28274608 |

On the split fixture the support charge falls from 4,500,032 to 79,056
bytes. The forest uses two atoms totaling 19,999 incidences and 119 pure
progressions. This 13.52% image reduction is highly order-dependent.
Every row in the table ties positive stripping with the full solver.
No negative progression was selected. In particular the extra machinery
has no demonstrated incremental byte win on these eight inputs. The
1M sparse input adds 147,800 bytes before the fallback. On split, first
local builds were 1.38 s ordinary and 1.45 s cover. The recorded replay
instead measured 1.52 s and 2.80 s with process CPU of 1.64 s and 1.82 s.
Both measurements used uncontrolled local load. The process holds the
input bytes and copied triples during loading, so its peak RSS around
815 MB on split cannot isolate the builder. No external sorts or
temporary construction files are used after supplying the sorted dump.

[Raw pilot probes](../bench/vldb/unified/succinct/results/forest-a37/)
preserve a major failure. With pair seek, 256 verified repeated probes
and one verified full traversal of each order, ontology SP seek p50
changed from 875 to 750 ns, while OPS full scan rose from 7.04 to
100.02 ms. Citations SP seek changed from 916 to 959 ns and OPS rose
from 46.44 to 531.46 ms. These diagnostic timings include answer checks,
have uncontrolled caches, and are insufficient for a speed claim.

```sh
U=bench/vldb/unified/succinct
rustc +1.100.0 --edition=2021 -O -Ccodegen-units=1 -Dwarnings "$U/main.rs" -o /tmp/forest37
python3 "$U/forest_score.py"
python3 "$U/forest_score.py" --driver /tmp/forest37 --data "$D" --output /tmp/new-forest.csv
for mode in off cover; do
  TL_SUCCINCT_BUILD=fused TL_SUCCINCT_SEEK=pair TL_SUCCINCT_FOREST="$mode" \
    /tmp/forest37 "@$D/l4-pilot-ontology/rows.bin" 71496 256
done
```

The replay takes the training dump layout used by earlier sections and
`l4-10m-adaptive/rows.bin`. Run it with the exact A37 executable to
reproduce original digests. The script always verifies source hashes.

### What came before

[RDF-TR](https://research.wu.ac.at/ws/files/18758092/HDTpp_journal_Submission_2019%20%288%29.pdf)
groups subject descriptions by predicate family. Its structural sharing
is closely related to interning identical supports on the transposed
incidence matrix. [WebGraph](https://vigna.di.unimi.it/ftp/papers/WebGraphI.pdf)
uses reference lists and intervals. [Zuckerli](https://arxiv.org/abs/2009.01353)
also optimizes references under bounded chain length. [Relative
rank/select](https://users.dcc.uchile.cl/~gnavarro/ps/tcj18.pdf) and
[compact binary relations](https://barbay.cl/Publications/2013-IC-CompactBinaryRelationRepresentationsWithRichFunctionality-BarbayClaudeNavarro.pdf)
are directly relevant to the navigation primitives. Vertex cover on a
tree, knapsack convolution, arithmetic progression compression and
wavelet matrices are established techniques. The candidate contribution
here is the restriction to one deterministic strict contraction, which
turns common atom selection into an exact width-sensitive cover problem
while bounding the number of runtime references by one. This is a
hypothesis about a useful combination of invariants. The observed ties
argue against centering a novelty claim on the optimizer alone.

## A38. In-place expansion of shared supports

A37 saved bytes but invalidated the ordinary bulk operator's assumption
that every PS row had exactly one symbol in X. A38
(`f6615db4beb9abc3ea76d6fb88396212d08a5861`) assigns each atom an
ordinal on its **first use** by predicates in predicate order. The first
predicate using an atom pays for it with some of its output slots.

```mermaid
flowchart LR
    U[Unary markers] --> A[Atom owners in subject order]
    A --> T[Stable LSD traversal of r atoms]
    T --> M[First r positions of m-slot arena]
    D[Programs in reverse predicate order] --> M
    M --> E[All m logical PS owners in place]
    E --> Y[Existing bulk B and Y]
    E --> C[Stable SP order by permutation cycles]
```

**Prefix space invariant.** Let `a_p` be the starting PS position of p.
Every atom consumed by a predicate before p has a distinct first user
before p. A direct atom has size equal to that user's support. Either
kind of residual has strictly smaller size. Thus these atoms occupy a
prefix ending at or before `a_p`. The source of p's own program begins
no later than `a_p` and ends no later than `a_(p+1)`. Processing programs
backwards therefore protects all future reads. The implementation checks
both inequalities for compatibility with earlier images and falls back
to independent list extraction on failure.

For a positive core, copy the residual suffix to its final position,
write the progression, then copy the residual prefix. The two copies
permit overlap. For a complement, evacuate its h holes to partition
scratch. If the actual support has length d, then `h < d` by strict
contraction. Those h subjects occur under other predicates since the
subject alphabet contains only observed IDs. Therefore `h ≤ m−d` and
`h ≤ floor(m/2)`. No additional arena is needed. The PS owner pass takes
`O(P+S+m+r(1+w(k)))` time in m output slots plus at most `floor(m/2)`
required scratch. Output positions with no atom source are written
directly from arithmetic. A bound-predicate scan can bypass the whole
pass and use at most one inverse atom walk per residual incidence.

For subject-major traversal A38 counts PS owners by subject, assigns
each a unique SP destination in predicate order, packs destination
and predicate in one 32-bit slot and resolves the permutation by cycles.
Each swap fixes at least one destination. This adds linear work and a
subject directory. Admission requires `w(m)+w(P) ≤ 32` and enough room
under the ordinary 64 MiB operator cap. The old tiled route assumes
ordinary X, so this revision retains a scalar fallback when the global
signed sweep cannot fit. Larger graphs remain an open problem.

### Replay and counterexamples

The [real pilot panel](../bench/vldb/unified/succinct/results/forest-a38-pilot.jsonl)
rotates six options through all six slots, with one independent executable
invocation per option in each rotation. Each invocation checks every
ordered row, 256 probes of each pair orientation, and their intersections.
The figures below are medians of the sum of six full-order scan times
within each process, in milliseconds. The flat column module and the flat
A31 sweep are both important controls.

| Graph | Flat columns | Flat sweep | Intern sweep | Positive sweep | Cover scalar | Cover sweep |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 41.201 | 19.226 | 20.274 | 18.807 | 340.132 | 19.081 |
| Citations | 252.107 | 145.131 | 139.543 | 138.379 | 1723.715 | 146.418 |

The [split panel](../bench/vldb/unified/succinct/results/forest-a38-split.jsonl)
uses the A28 externally verified SHA-256 and fold sink. Each of three
images passed ten ordered proofs covering all six permutations and
four predicate prefixes, 67,760,000 returned triples per arm. Timed
processes rotate the three images over three slots. Slot IDs 305, 315,
447, 189, 275 and 0 measure two bound predicates, followed by OPS, PSO,
POS and SPO. Median CPU time includes process startup and reopen.

| Split 10M | Edge image B | Process peak RSS B, median | CPU s | OPS ms | PSO ms | POS ms | SPO ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Flat sweep | 32695584 | 164151296 | 1.660 | 324 | 368 | 416 | 400 |
| Positive | 28274608 | 148504576 | 1.817 | 335 | 319 | 347 | 574 |
| Cover | 28274608 | 150028288 | 1.640 | 317 | 318 | 347 | 517 |

This restores bulk access and reveals a 29% cover SPO regression. The
cycle permutation is a likely cause. Equal positive and cover sizes
produce different programs, and the runs have visible timing noise.
Three local rounds, uncontrolled load and an in-memory relation cannot
establish end-to-end speed or cold-cache effects. The experiment passed
83 Rust tests, all five separate 262-case runs with sweep dispatch and
the project structural check.

For reproduction compile `main.rs` as in A37 and `transport_bench.rs`
as in A28 from the A38 revision. The latter links only the verifier
dependency. Supply the same immutable rows and three freshly built images.

```sh
python3 "$U/forest_panel.py"
python3 "$U/forest_panel.py" --driver "$MAIN" --data "$D" --output /tmp/new-pilot.jsonl
for mode in off positive cover; do
  TL_SUCCINCT_BUILD=fused TL_SUCCINCT_FOREST="$mode" "$MAIN" \
    "@$D/l4-10m-adaptive/rows.bin" 10000000 1 build "/tmp/new-$mode.image"
done
python3 "$U/forest_panel.py" --driver "$SWEEP" \
  --split /tmp/new-off.image /tmp/new-positive.image /tmp/new-cover.image \
  --output /tmp/new-split.jsonl
```

## A39. Subject order from the same signed programs

The A38 source path pays for a permutation of all m PS owners. Its cost
is easy to overlook when reporting only POS results. A39
(`31dd10a6b81aacfdc6e322cfa37849f134090458`) instead uses the identity

```text
membership(p,s) = core(p,s) XOR atom(p,s).
```

For a positive core the two inputs are disjoint. For a negative one
the atom is a subset of the core. These two invariants make the same
Boolean circuit correct for both signs. Direct atoms have an empty core,
and pure progressions read a constant zero atom.

Restore T once to r incidence labels in subject order. Stream the unary
markers and accumulate one 64-subject word per atom. For each predicate,
a rolling progression cursor computes its next 64 bits using the current
offset, a period mask and the number of remaining hits. Steps above 64
have at most one hit per word. XOR the corresponding atom mask, then
transpose every 64-by-64 square with six bit-exchange stages. Each
stage exchanges one bit of the predicate and subject addresses. Thus
after all stages, scanning the set bits in predicate-word order emits
the exact predicates of each subject in ascending order. A per-predicate
cursor in B now obtains its next nonempty row. SOP also sorts each
subject's object–predicate pairs. The sum over predicates of their largest
row sizes bounds every subject degree and is used to admit this scratch
before any result.

```mermaid
flowchart LR
    subgraph A38
      R[Atom incidence owners] --> M[Expand m rows]
      M --> C[Histogram and m-slot permutation]
    end
    subgraph A39
      T[r subject-ordered incidences] --> A[64-subject atom masks]
      P[Rolling progression masks] --> X[XOR]
      A --> X
      X --> Q[Transpose 64 by 64 blocks]
    end
    Q --> B[Next PS row of each predicate]
    C --> B
    B --> Y[Object stream]
```

Aside from restoring Y and visiting edges, the source work is
`O(r(1+w(k)) + S + ceil(S/64) (k + 64 ceil(P/64) log₂ 64) + m)`.
It uses `O(r+k+P)` slots apart from the Y array and the SOP pair buffer.
The accounting includes a sort position per delivered membership,
temporary mask writes and the one-time program loads. No PS row tape
is needed. Very sparse inputs with many predicates can waste considerable
work evaluating empty words. In particular A39 does not touch the root
cause of the sparse image increase.

[Four rotating 10M arms](../bench/vldb/unified/succinct/results/forest-a39-split.jsonl)
passed ordered proofs separately on SPO and SOP, followed by four timed
rotations of each arm. Median process CPU includes startup and reopen.
Peak RSS is the median over timed invocations.

| Arm | CPU s | Peak RSS B | SPO ms | SOP ms |
|---|---:|---:|---:|---:|
| Flat sweep | 1.155 | 147537920 | 538 | 664 |
| Cover with cycles | 1.605 | 132579328 | 822 | 1054 |
| Positive with XOR | 1.169 | 122929152 | 592 | 703 |
| Cover with XOR | 1.158 | 121126912 | 589 | 644 |

The XOR path brings the two-scan CPU total close to the flat sweep at
17.9% lower peak RSS. SPO still trails that sweep. The nominal SOP
read count falls from 94,134,136 to 58,058,216 bytes. This is the
operator's logical counter and cannot establish a physical I/O reduction.
The two traces have appreciable wall-clock jitter.

[64 further checked processes](../bench/vldb/unified/succinct/results/forest-a39-pilot.jsonl)
rotate the same arms on both real pilots, 1M uniform and 1M sparse.
Median SPO times for flat versus cover-XOR were respectively 3.01 and
3.47 ms on ontology, 14.25 and 15.49 ms on citations, 41.50 and
41.45 ms on uniform, and 266.60 and 322.02 ms on sparse. Sparse was
forced to expose the loss. The A37 byte guard declines this image.

Replay both A38 commands with `--panel a39`, binaries rebuilt from A39
and fresh output paths. Audit archived receipts with
`python3 "$U/forest_panel.py" --panel a39`. Direct activation requires
`TL_SUCCINCT_SOURCE=transpose` and a signed sweep. The 86-test suite
checks every unit basis vector of the transpose, strides 1 to 131,
partial words, exact scratch rejection, early termination and up to
1,024 predicates. Five independent 262-case runs also passed. Boolean
bitmap operations and bit matrix transposition are standard. The
architectural observation here is that the same signed representation
supporting weighted ordinal rank also permits this source-order circuit
with no materialized inverse.

## A40. Certified shared rank coordinates for reverse joins

To intersect `(p,o,?s)` and `(q,t,?s)` the original search bisects
subject ordinals and transforms each boundary through X, then B and Y.
A40 (`7b13ad09616857302ff339cfc8579df35701d76f`) asks when it can
retire X for the whole join. A certificate supplies two PS row intervals
`[a,a+d)` and `[b,b+d)`. Corresponding rows must name identical subjects,
and every possible common subject must occur inside these intervals.

* The same predicate always supplies identical intervals.
* Byte-identical support programs apart from PS base prove equal
  supports. The retained atom and sign participate in this comparison.
* Pure progressions with the same step and residue align on their
  overlapping ranges. Disjoint bounds or incompatible residues modulo
  the gcd prove emptiness for pure and subtractive envelopes. A positive
  residual may lie outside its progression, so this last rule must decline
  those programs. Tests include a witness of that failure mode.

```mermaid
flowchart LR
  subgraph Before
    S[Subject midpoint] --> X[Two predicate ranks] --> B[PS boundaries]
  end
  subgraph After
    P[Support certificate] --> A[Equal-length PS intervals]
    A --> J[Shared relative midpoint] --> B2[One or two PS boundaries]
  end
  B --> Y[Two object ranks]
  B2 --> Y
  Y --> Z[Prune, count or split]
```

At offset j, the two weighted cuts are `Y_o(B(a+j))` and `Y_t(B(b+j))`.
Distinct triples ensure each terminal interval has at most one match per
position. An interval of length d is therefore full on its entire
support, even when that support is sparse in subject space. Empty and
full certificates recurse after the same relative split. When the shorter
tail has at most eight occurrences, invert each occurrence only to its
PS row and test the corresponding row on the other side. COUNT performs
no subject translation after certification. Ordered output translates
only accepted rows. Time is the cost of the certificate plus one or two
B selects and two Y boundary walks per split, one inverse Y walk and one
Y membership test per short-tail candidate, and output translations.
The algorithm requires logarithmic stack space and no query array.

The [native rotation](../bench/vldb/unified/succinct/results/forest-a40/)
preserves the A25 native adapter, one-direction arrays and dense bitmap
control. The working DB cache budget is 32 MiB. For each input, a
32-query smoke cycle precedes the 512-query study. Each measured COUNT
arm visits ten slots twice, each seek arm visits nine slots twice, and
the recorded primer is excluded from medians. All queries check against
ordered sets. Both image hashes equal the A37 receipts. The table shows
medians of per-round p50s in microseconds for reverse COUNT.

| Input and sampling | Matrix | Same P | Signed | Signed same P | Shared | Arithmetic | Native | Array | Dense |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology heavy | 63.71 | 50.10 | 51.69 | 49.83 | 49.71 | 50.00 | 2.83 | 0.54 | 0.25 |
| Ontology edge | 4.29 | 3.75 | 3.71 | 3.67 | 3.67 | 3.71 | 1.54 | 0.35 | 0.75 |
| Citations heavy | 348.63 | 339.06 | 343.15 | 343.75 | 340.98 | 341.35 | 10.75 | 3.00 | 0.17 |
| Citations edge | 21.56 | 21.04 | 20.98 | 20.92 | 20.94 | 20.63 | 6.10 | 0.71 | 0.67 |

The shared and arithmetic variants have no demonstrated incremental win
over the simple same-predicate control. Eliminating X alone is clearly
insufficient. The best ontology heavy median remains over 17 times the
native one. The specialized dense controls occupy 116,326,360 and
73,263,912 bytes while providing only POS. Raw timings, reads, p95, p99,
native dispatch and process costs remain in the linked panel.

Use `TL_SUCCINCT_ALIGN=predicate|shared|arithmetic` for progressively
stronger entry proofs. All are disabled by default. The 89-test suite
and all five independent signed modes passed. Regenerate using the A40
`main.rs` builder and the A40 `reverse_bench.rs` driver linked to the
A25 adapter (`a0a97a7a`). Pass those binaries as `--builder` and `--driver`
to `python3 "$U/alignment_panel.py" --data "$D" --output NEW_DIRECTORY`.
Running the script without arguments audits the committed receipts.

## A41. Changing the physical axis without an edge replica

The A40 result motivates removing inverse Y select from the reverse
join. Keep the same logical PS ranks r in a universe of size m. In
`TLSUCC11` (`9db4586020f59c62cf977f9e444a23d8e26bd450`), replace B
and Y by a delimiter D marking the first edge of each object and one MSD
matrix T of PS ranks grouped by object. Use a stable counting scatter
over O object labels from the PSO stream. Distinct triples imply strictly
increasing PS ranks within each object. This is an ordinary binary
relation transpose. [Barbay, Claude and Navarro](https://arxiv.org/abs/1201.3602)
already discuss the asymmetric costs of interchanging labels and objects.
The range intersection operation on wavelet trees also has
[prior work](https://arxiv.org/abs/1011.4532).

```mermaid
flowchart LR
  subgraph Before
    R[PS rows] --> B[Edge delimiters B] --> Y[Object labels Y]
  end
  subgraph After
    O[Object rows] --> D[Edge delimiters D] --> T[PS ordinal labels T]
    C[Predicate rank bounds] --> H[Two rank cuts]
    T --> H --> J[Shared PS interval intersection]
    T --> V[Inverse selects for forward enumeration]
  end
```

Let `I = D.group(o)`. The edges for PS rows `[a,b)` touching o are
exactly the physical slice of I with offsets `T.less(I,a)` to
`T.less(I,b)`. This follows from the strict order and gives reverse
ranges in two rank walks. Two slices for the same predicate may be
intersected directly on T because PS rank equality within that predicate
is equivalent to subject equality. COUNT needs no inverse selects or X
access after the cuts. Output visits accepted PS ranks in order and
translates them to subjects. Different predicates still need A40 or the
ordinary subject recursion. Forward seek maps the allowed object interval
to occurrences of r, then uses one inverse T walk per returned object.
A forward intersection visits the shorter list and tests the other row
by rank membership. Full POS enumeration may inspect P times O distinct
pairs even on a sparse graph. This prototype also declines A3 column
expansion and A26–36 transports for the new framing.

The extra construction pass costs `O(n + O)` work, a temporary n-bit
row delimiter with rank samples, n ordinals and O counters, before T
construction. Let `V(n) = 8(ceil(n/64) + ceil(n/512))` bytes and
`w(x) = ceil(log2 x)` for positive x. Every delimiter has length n.
Both encodings have the same alphabets and PS support bytes. The exact
image difference in bytes is therefore `8 + V(n)(w(m) - w(O))`.
The 8 bytes wrap either `TLSUCC03` or `TLSUCC10`. No PS delimiter,
fallback edge sequence or reverse copy survives.

[All 24 build receipts](../bench/vldb/unified/succinct/results/object-a41/costs.csv)
include process RSS, builder time, image costs and hashes. The strict
byte rule rejected transposition on all eight inputs. Its extra cost
was 10,072 bytes for ontology, 8 for citations, 281,272 for uniform,
421,904 for skew and 8 each for repeated, tagged and sparse. At 10M
the change was 32,695,584 to 36,914,360 bytes. The single builds took
1.35 and 1.47 s and peaked at 817.1 and 827.0 MB including driver
inputs. The [all-order smoke runs](../bench/vldb/unified/succinct/results/object-a41/)
expose severe synthesis penalties. On citations, SPO rose from 47.2
to 554.6 ms and OPS rose from 48.6 to 142.7 ms. Every one of 24
operation groups per pilot and orientation checked against independently
sorted rows. Timings from these single scans are diagnostic.

[Separate POS and SPO rotations](../bench/vldb/unified/succinct/results/forest-a41/)
use the A40 native adapter and one cycle with 128 probes per cell after
a recorded primer. The table gives median per-round p50 in microseconds.
Rank uses the same-predicate A40 rule on T. Direct enables the common
ordinal intersection. Signed uses the direct algorithm with A37 cover.

| Input and COUNT sample | A1 | A40 same P | T | Rank | Direct | Signed | Native | Array | Dense |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology POS edge | 7.00 | 6.25 | 4.00 | 2.96 | 2.10 | 1.92 | 2.60 | 0.79 | 1.15 |
| Ontology POS heavy | 103.69 | 79.46 | 55.35 | 32.04 | 6.17 | 6.38 | 4.81 | 0.96 | 0.38 |
| Citations POS edge | 31.44 | 30.85 | 12.42 | 12.02 | 3.50 | 3.46 | 4.65 | 0.98 | 0.83 |
| Citations POS heavy | 517.42 | 503.42 | 204.81 | 202.02 | 42.29 | 42.02 | 16.58 | 4.65 | 0.29 |
| Ontology SPO heavy | 1.54 | 1.46 | 10.50 | 10.50 | 10.12 | 9.65 | 1.48 | 0.29 | 0.29 |
| Citations SPO heavy | 15.38 | 15.44 | 251.38 | 251.73 | 253.19 | 251.12 | 6.88 | 1.79 | 0.29 |

The narrow POS edge COUNT win over native does not extend to heavy
COUNT, seek or the opposite direction. The single-direction array
controls are also faster. Forced T with signed PS support used 187,792
and 801,976 bytes on the two pilot inputs, compared to 195,624 and
805,456 for flat A1. All T tape hashes are identical across support
variants. The verifier independently reconstructed every transposed
label and object cut. The 92 Rust tests and the five 262-case signed
verification runs passed. All changes are opt-in via `TL_SUCCINCT_AXIS=object`
or `price` and `TL_SUCCINCT_ALIGN=direct`. The two panels use separate
processes on a shared local machine. No cross-panel speedup is inferred.

```sh
python3 "$U/object_score.py" --driver "$BUILDER" --data "$D" --output NEW_COSTS
python3 "$U/object_panel.py" --builder "$BUILDER" --driver "$REVERSE" --data "$D" --output NEW_ROTATIONS
```

Build both binaries from A41 following A40. Each script without
arguments checks the associated archive.

## A42. Matching two short projections at rank cuts

A42 (`c8cfa7d0689b954c94e45c5376529ffb4568ca4b`) asks whether two
short rank paths can replace one long directional path. It exposes
a measurable cost of maintaining opposing block counts. Results reject
this design on the current training data.

Let i enumerate PSO edges and j enumerate OPS edges. Let `K = 2^d`,
`1 ≤ d ≤ 15`, `b = ceil(n/K)`, `h = w(b)`. Store both endpoint
delimiters and two h-level MSD projections. Store `U[i] = floor(j/K)`
and `V[j] = floor(i/K)`. No projection includes the opposite low bits.
A tile `(a,c)` consists of all pairs with block numbers a and c.
It forms a contiguous span of U terminals under label c and a
contiguous span of V terminals under label a. This follows from
stability and the contiguity of every input block. The spans have the
same length q, at most K. Their two local orders are related by a
permutation π. There is one physical matching per tile.

```mermaid
flowchart LR
  subgraph A41
    O[Object intervals] --> T[PS ordinal projection]
    T --> PS[PS row labels]
  end
  subgraph A42
    R[PS intervals] --> U[Object block labels]
    J[Object intervals] --> V[PS block labels]
    U --> A[PS ordered tile]
    V --> B[Object ordered tile]
    A <-->|Two reflections| B
  end
```

**Matching proof.** Start each cycle at its least position. Write it
as `v_0 ... v_(k-1)` with `π(v_t) = v_(t+1)`, subscripts modulo k.
Reflections F and G map t to `1−t` and `2−t` respectively. Each
reflection is an involution, `G(F(v_t)) = v_(t+1)`, and
`F(G(v_t)) = v_(t−1)`. Store signed displacements only at positions
of nontrivial cycles. Any such position stays in the marked set after
either step, so a single mask names both streams. Group 64 marked
positions per page with independently packed zigzag widths. Two rank
probes and at most four packed words suffice. The factorization itself
is [classical](https://arxiv.org/abs/1202.5319). Compressed permutation
access in both directions also has substantial
[prior art](https://arxiv.org/abs/0902.1038).

**Cut proof.** Within one endpoint list the opposite edge positions
are strictly increasing, including across block boundaries. For target
cut z, split the list into smaller, equal and greater block labels by
projecting `floor(z/K)`. Only equal labels need refinement. For the
kth such occurrence, the source ordinal is the list start plus the
number of smaller labels plus k. Hence its source block a is known
even when the equal labels span several source blocks. Let x and y be
the two tile starts computed as `U.boundary(aK,c)` and
`V.boundary(cK,a)`. A U terminal t maps to `y + π(t−x)`. Its true
opposing ordinal is below z exactly when that terminal is below
`V.boundary(z,a)`. Stability proves this last equivalence. The
condition is monotone in k because the original list was sorted.
Binary search therefore recovers the exact cut even though π can be
nonmonotone and a can change. The reverse proof swaps the projections
and reverses the reflections. No inverse wavelet select is needed for
the comparison. Endpoint delimiters still use select.

A cut costs `O((h+1)(1+log(1+q')))` rank or word operations, where
`q' ≤ K` is the matching block-label frequency in the endpoint list.
Reporting an endpoint still pays one h-level inverse walk. The direct
join scans the shorter side and uses rank cuts on the other side.
Full POS synthesis can visit P times O pairs. Query scratch consists
of scalar state apart from the existing SOP and OSP transpositions.
Construction uses stable counts, one temporary within-block offset per
edge, object and block counters and `O(K)` temporary cycle space.
Counting and matching take `O(n+K+O)` work before matrix construction.
The two temporary label arrays and matrix construction buffers scale
with n. This remains an in-memory builder.

**Physical accounting.** In `TLSUCC12` the increment over A1 is exactly
`16 + (2 + 2h − w(O))V(n) + 8ceil(M/64) + L` bytes, with M moved
positions and L packed page bytes including padding. Every tile count
can be inferred from either projection. The common count table carries
at most `log2 binomial(n+b²−1,b²−1)` bits by stars and bars, with
row and column totals further constraining it. The image writer charges
the entire second projection including its samples to replica bytes,
a conservative upper bound on that overlap. Most of the second stream
also carries essential information. Recovering the association from
either projection alone is generally impossible. For example, with
two PS positions in one block, two object blocks of size two and all
positions distinct, assigning the other source block to different
positions inside a destination block changes V while U and the
singleton tile matchings can stay unchanged.

The [32 builds and four panels](../bench/vldb/unified/succinct/results/paired-a42/)
compare d equal to 6, 12, 15 and the balanced
`min(15,ceil(w(n)/2))`. At 10M, balanced coincides with 12 and their
images are byte-identical. Both took 2.31–2.32 user CPU seconds.
Peak process RSS was 893–903 MB. All four choices lost on image size
on every input. Balanced stored 51,204,240 bytes at 10M compared with
32,695,584 for A1. Its replica upper bound was 16,875,072 bytes.

| Input | A1 B | Best paired B | Balanced B | M balanced |
|---|---:|---:|---:|---:|
| Ontology | 195624 | 303272 | 308448 | 50285 |
| Citations | 805456 | 1391136 | 1391136 | 255688 |
| 1M repeated | 1547200 | 3234800 | 3234800 | 0 |
| 1M sparse | 15899696 | 16526416 | 16526416 | 380514 |
| 10M split | 32695584 | 51204240 | 51204240 | 6594427 |

Even zero moved positions on repeated leaves a loss of over 2× because
the endpoint universe is much smaller than the edge universe. Medians
of round p50s on heavy COUNT, in microseconds, retain the same controls,
primer and 128 probes per cell as A41. The machine was shared and the
first rotation overlapped local checks. These are diagnostic results.

| Input and order | A1 | A41 direct | d6 | Balanced | d12 | d15 | Native |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology POS | 97.08 | 5.71 | 153.73 | 144.69 | 175.00 | 137.19 | 4.71 |
| Ontology SPO | 1.65 | 10.65 | 11.73 | 9.83 | 7.69 | 5.77 | 1.50 |
| Citations POS | 524.92 | 42.17 | 902.13 | 943.33 | 1030.83 | 1010.04 | 17.13 |
| Citations SPO | 16.67 | 260.69 | 332.65 | 301.60 | 312.13 | 304.69 | 7.06 |

The two extra tile rank walks and repeated boundary refinement dominate.
The balanced six scans on citations took 726–807 ms apiece. The
independent Python parser recovered both delimiters and every projected
label on both real inputs, checked both involution laws and sorted each
tile by actual target position to verify the complete mapping. The
96 Rust tests include every permutation up to eight positions, partial
blocks, 32,768-element cycles and crossing endpoint cuts. All five
262-case independent modes passed.

Use `TL_SUCCINCT_AXIS=paired` or `paired-6` through `paired-15`
(explicit widths 1 to 15 are supported). A42 keeps A41 direct as a
control. Build the two binaries from A42 and run

```sh
python3 "$U/pair_panel.py" --builder "$BUILDER" --driver "$REVERSE" --data "$D" --output NEW_ROTATIONS
```

Running without arguments checks all stored totals and rotations.

## A43. A priced boundary between row supports and edge labels

The A42 matching duplicates coarse counts. A43 returns to a single
incidence payload. The input is the same sorted list of object codes
per logical PS row. Project rows through h binary splits before
storing a conventional suffix. Both the full prefix and the ordinary
matrix are important baselines. Binary child membership follows the
[BRWT of Barbay, Claude and Navarro](https://arxiv.org/abs/1201.3602).
[Quijada-Fuentes et al.](https://arxiv.org/abs/2002.09041) already give
set operations directly on BRWTs. The questions here concern the exact
switch depth for a row-ordered RDF relation, and what a join can certify
before remapping endpoints. No priority claim attaches to binary
membership vectors or the wavelet matrix.

```mermaid
flowchart LR
  subgraph Before
    B[One PS delimiter per group] --> Y[All object digits in one matrix]
  end
  subgraph After
    S[PS ordinal rows] --> F[Zero, one or two membership planes per level]
    F --> C[Stable rows at depth h]
    C -->|Remaining low digits| D[Packet delimiters] --> M[Low-digit matrix]
    C -->|All digits resolved| T[One terminal per edge]
    M --> T
  end
```

Write `D = w(O)`. At depth i a live cell represents one PS row and
one occupied i-bit object prefix. List all left children in parent
order followed by all right children in parent order. A fork is a
parent with both children. If a level has no forks, store just its
right membership bitvector. If every active cell forks, use arithmetic
on the parent ordinal with no planes at all. Otherwise store both
membership vectors. Parent rank in the chosen plane gives the child
coordinate, adding the left population for a right child. Select is
the inverse. If `h < D` append a length-n packet delimiter and one
`D−h` level matrix over low object digits in the stable packet order.
If `h = D` there is exactly one edge per live cell. Omit that entire
suffix. A43 (`60d51df436071adb79d433d354a574980afd4b6d`) uses outer
`TLSUCC13` framing over ordinary or signed PS supports. The h=0
candidate is the original unwrapped image.

**Exact depth price.** Let `a_i` count live cells at depth i. Each
fork has precisely one boundary between its last left and first right
label in that PS row. Conversely, each adjacent pair in a row splits
at precisely its first differing bit, so it names exactly one fork.
The A18 adjacent-XOR histogram therefore gives every
`f_i = a_(i+1) − a_i`. In particular, `sum f_i = n − m`. For level i,
set `c_i` to 0 when `f_i = a_i`, 1 when `f_i = 0` and 2 otherwise.
The ordinary edge price is `(1+D)V(n)`. For positive h add

```text
16 + sum_{0 <= i < h} (8 + c_i V(a_i))
   + [h < D] (1 + D - h) V(n)
```

to the common support and alphabet cost. This includes the outer
magic, depth word, one level tag per level, samples and padding.
One histogram scan and D comparisons find the smallest image in the
family. Ties select smaller h. The result optimizes bytes, with no
query or build-time guarantee. The implemented stable scatter uses
two ordinal buffers and two temporary delimiter arrays and costs
`O(nD)` work. Compression of an all-fork level does not save that
construction pass. A fully implicit rectangle can contain more than
eight edges per serialized byte. Decoder checks now bound the logical
cardinality by the maximum representable input slice and additionally
verify the live-cell recurrence and suffix extents. Files remain
trusted research artifacts.

**Queries.** For a fixed prefix, a PS interval reaches an interval
of active cells with the same increasing PS order. This holds at the
root and persists by stable filtering. Expand at the final packet
delimiter if present and route the low label by matrix rank. Therefore
all occurrences of a given object within a predicate retain subject
order. A cut takes at most D rank levels and one select for a packet
boundary. An inverse takes the suffix inverse and packet ownership,
then at most h parent selects. For an SP row, traverse active children
left to right, then scan the sorted suffix within a packet. Two rows
meet by descending only their common children and intersecting their
suffixes on matching high prefixes. Branching alone says nothing
about the intersection of low digits. Degree must sum the reached
packet lengths. In the worst case this visits up to `2^h` packets.
There is no independent degree index.

[The 40 builds and four rotations](../bench/vldb/unified/succinct/results/fork-a43/)
include an explicit two-plane full-depth control, full-depth with
implicit levels, forced depth two, minimum-price prefix and the
minimum-price prefix combined with A37 automatic support selection.
Columns below are image bytes, excluding the common external dictionary.

| Input | A1 | Two planes | Implicit | h=2 | Minimum | h | Combined |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 195624 | 312000 | 312000 | 204760 | 195624 | 0 | 177720 |
| Citations | 805456 | 893912 | 893912 | 724240 | 630832 | 6 | 627344 |
| 1M uniform | 2742528 | 4302264 | 4302264 | 2663504 | 2663504 | 2 | 2376168 |
| 1M repeated | 1547200 | 281528 | 4248 | 1266528 | 4248 | 10 | 4144 |
| 1M skew | 2820776 | 4378208 | 4378208 | 2783016 | 2783016 | 2 | 2663192 |
| 1M tagged | 3515912 | 6188096 | 3375456 | 3515944 | 3375456 | 20 | 3094256 |
| 1M sparse | 15899696 | 18571880 | 15759240 | 15899728 | 15759240 | 20 | 15759240 |
| 10M split | 32695584 | 44250264 | 44250264 | 32390944 | 32390944 | 2 | 27969968 |

Citations improves 21.7% over A1 before combining supports, and 6.2%
over the A18 core optimum of 672,512 bytes. The repeated case is
particularly regular. Its 976 complete rows and one partial row of
576 objects need only three explicit two-plane levels. The figure is
unsuitable as a general RDF byte estimate. At 10M the incremental
gain over the A37 automatic image is only 304,640 bytes. The combined
process peaked at 813,203,456 bytes and measured 1.60 s for construction
of the identifier index alone. The single runs overlapped other local
work, so they cannot establish a construction speedup.

The price rule also incurs substantial costs. On citations, median
per-round p50s for heavy SPO COUNT were 12.67 µs for A1, 20.71 for
the minimum-price variant and 5.71 for native. For heavy POS COUNT
they were 445.17, 432.88 and 15.00 µs respectively. A41 direct
reached 37.60 µs for heavy POS in this same panel. Pricing does
little to resolve inverse select overhead. The single citations SPO
and OPS scans took 196 and 546 ms, versus 47 and 49 ms for A1 on
the earlier A41 diagnostic. The A43 prefix is currently excluded from
A3 column expansion and the later transports. On ontology the minimum
matches the A1 image. The new reverse arms use the same-predicate
alignment rule when direct intersection declines. Differences there
can include policy effects and timing noise.

The independent verifier reconstructed every PS row and object pair
on both real pilots and every new layout, directly from the stored
planes, packet delimiters and suffix. It checks all h prices, the
separately measured A18 occupancy histograms, support-independent
payload hashes and ordered-set answers for both query directions.
The 100 Rust tests include complete and nearly complete rectangles,
every truncation of the compressed rectangle, irregular duplicate
runs and depth-by-depth price checks. Five independent 262-case
configurations passed. `TL_SUCCINCT_AXIS=binary|branch|branch-2|branch-price`
selects the four isolated variants. Add `TL_SUCCINCT_FOREST=auto` for
the combined arm. Rebuild both drivers from A43 and run

```sh
python3 "$U/fork_panel.py" --builder "$BUILDER" --driver "$REVERSE" --data "$D" --output NEW_ROTATIONS
```

Running without arguments checks the archived accounting and answers.

## A44. Local reverse intersection at the first fork

The same `TLSUCC13` images support a different reverse COUNT operator.
[A binary relation wavelet tree](https://arxiv.org/abs/1201.3602)
already maintains two child-presence maps. [Multi-BRWT](https://doi.org/10.1089/cmb.2019.0324)
also explores hierarchical projected bitmaps, and [Li et al. on selection pushdown](https://www.microsoft.com/en-us/research/wp-content/uploads/2023/06/parquet-select-sigmod23.pdf)
describe deposit and extract operations for compressed selections.
The specific hypothesis here is that both the fork count and local
inverse order of A43 can replace the PS domain when intersecting
tails. The experiment uses portable software deposition. It makes
no priority claim for bitmap projection or for common-prefix pruning.

```text
A40    object a → rank or select → PS ordinal ← rank or select ← object b

A44    PS slice for p → stable shared high digits → local U
                                                 /       \
                                    L-active rows         R-active rows
                                    ↑ pull low a          ↑ pull low b
                                        └── count on L ∩ R ──┘
```

Fix two distinct objects of one predicate and map its PS span through
their common high digits. Each surviving row appears once in this
local interval U, in increasing subject order. A subject containing
both objects must survive. If an object has as many occurrences as
U has cells, it occupies every cell and the answer is the other
occurrence count. If the keys diverge in a binary level, let L and R
be the positions with a child on the corresponding side. Since every
cell has at least one child, the exact number of forks is
`f = |L| + |R| − |U|`. A zero f certifies absence. If each tail fills
its respective child, f is the answer. Both tests need only rank
differences and the two tail lengths.

Otherwise pull each leaf to its side of this split. At the suffix
cut, A7 lifting marks an occurrence in its packet. Distinct RDF edges
give at most one matching occurrence per packet for a fixed object.
At an earlier level, filtered stable order gives child index
`rank(side,i)` for every surviving parent position i, where rank
counts strictly earlier positions. Deposit the child selection at the
set positions of the side plane. Induction proves exact membership
at every step. At divergence the answer is the popcount of the two
deposits ANDed together. The fused version consumes child words
in rank order, skips nonfork words and tests at most three sparse
fork positions directly. No PS subject is decoded. If both objects
reach the same suffix packet domain, simply AND those packet masks.
Distinct predicates, enumeration and over-budget requests use the
existing ordered path.

For each descending path, order the lengths of the local bit domains
as `u_i`, including expanded suffix spans. Source reads are bounded
by rank and packet-boundary lookups plus `O(sum_i ceil(u_i/64))`
words per path. Software deposit additionally visits up to one bit
per selected position per level. Localizing at the shared prefix
removes all word scans above the split. Each mask holds at most
`2^23` logical bits and a guard word. At most three are simultaneously
live, plus `O(D)` control state. `buffered` charges every temporary
logical bit and the A7 path endpoints cumulatively, including failed
requests. The dynamic gate requires at least eight occurrences on the
shorter tail and at most 512 active cells per shorter occurrence
after applying the constant-count certificates. These are exploratory
parameters without a competitive guarantee.

[Four warm training panels](../bench/vldb/unified/succinct/results/fork-join-a44/)
use ten count strata, 128 probes per stratum, one primer and ten
balanced rotations. Each arm opens the same file. Numbers below are
median per-rotation p50 in µs. Full pulls back to the PS root, Local
stops at the common prefix, Merge fuses the split and Plan adds the
gate. Native used its fallback in the citations panel.

| Dataset and h | Pair sample | Native | A1 | Rank | Full | Local | Merge | Plan |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Citations 6 | top 16 | 23.69 | 882.81 | 855.25 | 101.44 | 86.88 | 83.73 | 83.48 |
| Citations 6 | heavy | 11.15 | 333.92 | 329.38 | 72.92 | 62.85 | 59.48 | 59.29 |
| Citations 6 | edge | 3.38 | 20.60 | 21.21 | 28.79 | 24.71 | 22.90 | 19.52 |
| Citations 6 | below rank 1024 | 4.42 | 4.96 | 5.25 | 17.48 | 14.81 | 13.73 | 5.56 |
| Citations 15 | heavy | 10.85 | 333.21 | 297.88 | 63.94 | 53.81 | 50.92 | 50.67 |
| Ontology 2 | heavy | 2.92 | 62.98 | 52.54 | 36.62 | 28.38 | 26.21 | 27.96 |
| Ontology 15 | heavy | 2.92 | 62.77 | 46.83 | 31.04 | 22.48 | 19.65 | 20.71 |
| Ontology 15 | edge | 1.33 | 4.25 | 3.60 | 16.60 | 8.33 | 7.56 | 3.62 |

The minimum-price citations image occupies 630,832 bytes. On heavy
pairs nominal bytes inspected per call drop from 466,683 with Rank
to 46,132 with Merge. Full and Merge respectively buffer 248,286
and 141,630 logical positions per call on average. Total measured
COUNT time over 12,800 calls drops from 2,445 ms to 473 ms with Plan.
The same panel gives native 130 ms. The POS-only raw array takes
3.12 µs on heavy pairs and the dense bitmap takes 0.21 µs, at
3,378,824 and 73,263,912 allocated bytes respectively. The full
depth representation wins against h=6 on heavy pairs while increasing
space to 893,912 bytes. On ontology the price rule declines both
tested cuts. At h=15 Plan increases heavy p95 from 29.35 µs with
Merge to 57.52. Masks can cost more than short ordinal walks and
the gate itself can cost extra rank probes before fallback.

Each timed query checks its answer against independent ordered sets.
The archive audit also compares answer totals with A43 and checks
all rotation slots and counters. Tests cover every pair in irregular
intervals across seven layouts, suffix cap rejection, unaligned word
boundaries, exact no-allocation certificates and nine independent
262-case configurations. Select `TL_SUCCINCT_ALIGN=fork-full|fork-local|fork-merge|fork-plan`.
The rank control uses `direct`. Rebuild the two drivers from
`fc1bc4a5` and run

```sh
python3 "$U/fork_join_panel.py" --builder "$BUILDER" --driver "$REVERSE" --data "$D" --output NEW_ROTATIONS
```

Omit all arguments to audit the archived receipts.

## A45. Bulk reconstruction with one pending owner per row

A43 spent 546 ms reconstructing the citations OPS stream. A45 moves
a single owner tag per active row through the two overlapping
projections. The layout, disk bytes and rank path remain unchanged.

```text
Before   one terminal → packet select → inverse projections → PS label

After    PS owners at head of arena
          ├─ left owners at head    [free space]    pending right at end
          │   └─ recursively emit left in the available region
          └─ move right to head and reuse the entire arena
                         ↓
                expand suffix packets once and emit ordered runs
```

The useful invariant is a capacity bound requiring no stored or
precomputed subtree edge counts. Suppose the current span represents
e edges in a region of capacity at least e. Let the child projections
have l and r live rows and represent L and R edges. Then
`l + r ≤ L + R = e`. Buffer the smaller child in at most `floor(e/2)`
slots. Compact the left child forwards or the right child backwards.
Each input contributes at most one item per child, so these writes
cannot overtake unread input. Place pending right owners at the end.
The left recursion sees capacity at least `e − r ≥ L`. After it
returns the whole region can hold the right child. This induction
also works when all rows fork, with no depth factor in scratch.
The same argument reserves one owner per pending PS row when walking
the predicates for a full POS scan.

At the cut, each owner is expanded to its packet length and passed
to the existing low-digit traversal. Stable partitioning preserves
subject order within equal-object runs of one predicate. For OPS the
root tags already encode predicate and subject in PS order. OSP
sorts each affected terminal run by subject and predicate, with its
full work charged. Emission stops immediately on a rejecting sink.
The radix-sort counter charges one initial position per PS row, one
additional position per actual fork and the remaining packet extras.
This telescopes to n on a complete scan, plus the separately charged
SP-to-PS assignment and OSP tie sorts. Every transient movement,
including spill and sibling relocation, is charged to `buffered`.
For a full scan the extra traversal work is
`O(sum_{i≤h} a_i + n(D−h))` plus rank and cut lookups at visited
nodes and terminal tie sorting. The arena and smaller-side scratch
use at most `n + floor(n/2)` required u32 slots. Extra slack up to
the existing 64 MiB cap can be used for two-sided passes. A large
predicate prefix separately measures its exact mass before admission.
Wider packed tags and unsupported capacities retain the scalar path.

[The panel](../bench/vldb/unified/succinct/results/fork-scan-a45/)
archives a SHA-256 proof and timed ordered folds for every arm. The
pilot oracle uses an independent Python sort in each order. The split
oracle comes from the frozen common query packet. There are five
rotations per pilot and three for split. These are local, warm or
uncontrolled runs sharing the host, without cold-cache or HTTP claims.
Times are median milliseconds per complete scan. The pilot rank and
carry columns use identical images at h=2 for ontology and h=6 for
citations. Implicit uses full depth h=15. Combined uses both byte
rules and therefore declines the prefix on ontology. Matrix uses A1
with the A31 route and compact POS settings.

| Case | Matrix | Rank | Carry | Implicit | Combined |
|---|---:|---:|---:|---:|---:|
| Ontology POS | 2.72 | 83.11 | 5.01 | 6.88 | 2.57 |
| Ontology OPS | 3.78 | 88.51 | 3.93 | 6.00 | 3.69 |
| Citations POS | 35.04 | 477.19 | 39.00 | 49.39 | 37.43 |
| Citations OSP | 39.01 | 479.53 | 37.94 | 45.77 | 37.77 |
| Citations OPS | 36.46 | 475.70 | 37.63 | 45.51 | 35.55 |
| Split 4M fixed P | 105.92 | — | 109.11 | — | 101.77 |
| Split 10M POS | 386.63 | — | 742.02 | — | 800.31 |
| Split 10M OPS | 315.25 | — | 370.82 | — | 330.50 |

Citations OPS nominal reads fall from 432.7 MB to 16.8 MB, with
4.90 million buffered positions. The split panel deliberately limits
the 10M experiment to the A1 matrix and two h=2 arms. It exposes a
major full-POS loss, with 337.9 MB of reads for Carry versus 29.2 MB
for Matrix. Carry currently lacks A31's compact PS scatter and A27's
object ID map. The split processes peaked at 174.5 MB, 148.6 MB and
126.2 MB respectively for Matrix, Carry and Combined. The latter two
use 32,390,944 and 27,969,968 serialized bytes. A45 does not accelerate
the three source-oriented scans.

The 107 Rust tests cover exact admission limits, both transfer
directions, complete and one-child levels, all prefix shapes,
arbitrary u64 domains and early rejection. Five independent 262-case
configurations passed. Set `TL_SUCCINCT_SWEEP=all` and
`TL_SUCCINCT_FORK_SCAN=carry`. Use the `fe88bd5c` builder and the
standalone ordered hash driver, with a writable image cache.

```sh
nice -n 16 python3 "$U/fork_scan_panel.py" --data "$D" --builder "$BUILDER" \
  --driver "$TRANSPORT" --cache CACHE --output NEW_ROTATIONS
```

Without arguments the script audits the receipts. With `--data`
alone it also reconstructs every pilot oracle from the input tapes.

## A46. Inverse projection of entire runs

The complementary direction restores the PS row payload directly.
A45 made this possible by exposing a sequential, reversible iterator
over the logical pair of child-presence bits. No additional offsets
are stored. Older images and the A1 control share one row consumer.

```text
Before   PS row → two-way rank descent → packet → individual labels

After    low digits in packet order
             → interleave child runs and mark parent cuts
             → repeat to PS order
             → PSO, SP transpose or compact POS scatter
```

At a reverse step let the left projection contain l active cells.
The first l packet runs occupy a prefix of the current values by the
stable L-then-R layout. A single delimiter select gives its total
edge length x. The rest contain n−x edges. Evacuate the shorter part.
If the left fits, replay parents forwards in source order, consuming
the next indicated left packet then the next indicated right packet.
Every right value receives the current high digit. At any step, the
number of left values already emitted is at most x. The next
destination therefore cannot overwrite a right value before it is
read. The symmetric backward pass handles a shorter right part.
Mark exactly one start per parent. All low digits in the left packet
sort before all in the right, so induction restores increasing object
order and the correct PS cuts. At h=D all initial packets are
singletons. The last restoration step now directly supplies A31
and A39's source and predicate operators.

Work is `O(nD)`, including `O(n)` moves per restored prefix level
in the worst case. Required allocation during packet merging is
`4(n + floor(n/2)) + 2V(n)` bytes, with both delimiter streams
charged. The old boundary plane is freed after each step and the
half-plane is released before downstream admission. An optional
object-ID map deducts a further four bytes per distinct object from
the budget. The implementation retains the 64 MiB scratch ceiling
and falls back before emission on a failed check. Buffered counts
include writes of all n logical delimiter positions and the rank
samples per step. The inverse charges stored boundary reads once,
excluding internal passes over generated boundaries. Downstream
consumers conservatively charge their ordinary cuts as nominal reads
even when they are temporary.

[Measured rotations and proofs](../bench/vldb/unified/succinct/results/fork-scan-a46/)
reuse A45's checks and images. Map adds the object-ID mapping to
Carry. Merge replaces the scalar or carry path with packet inversion
and the compact PS scatter. All adds the map to Merge. Combined also
uses the A37 support price rule. The citations prefix has h=6.
Numbers are median milliseconds from seven pilot rotations and six
split rotations. Slot assignments rotate across arms, with different
query subsets as listed. The samples are local and uncontrolled.

| Case | Matrix | Carry | Map | Merge | All | Combined |
|---|---:|---:|---:|---:|---:|---:|
| Ontology SPO | 2.85 | 42.79 | — | 9.40 | 3.94 | 3.18 |
| Citations SPO | 10.93 | 173.73 | — | 47.13 | 19.43 | 20.04 |
| Citations SOP | 12.75 | 190.10 | — | 47.94 | 20.87 | 20.82 |
| Citations PSO | 11.54 | 179.54 | — | 47.41 | 19.79 | 19.58 |
| Citations POS | 40.56 | 41.76 | 39.05 | 46.55 | 47.16 | 45.11 |
| Split 10M POS | 538.23 | 1071.40 | 839.63 | 813.15 | 660.30 | 641.16 |
| Split 10M PSO | 407.04 | — | — | 1535.96 | 604.63 | 528.61 |
| Split 10M SPO | 444.55 | — | — | 1866.31 | 601.89 | 559.33 |

On split POS the map and compact inverse each help independently.
Their combination brings nominal reads from 337.9 MB to 32.3 MB
while increasing cumulative buffered positions from 212.4M to 352.0M.
Combined reduces the latter to 288.1M with 128.3 MB peak process RSS
versus 171.1 MB for Matrix. Elapsed time still loses by 19%. Citations
POS actually deteriorates with inversion. The fully implicit-capable
h=15 arm takes 47.59 ms for citations SPO and 76.85 ms for POS.
Inversion is a substantial improvement over individual PS lookups,
but high h and repeated packet moves remain liabilities. Independent
ordered hashes passed for all six split orders and the four-million
edge fixed predicate on Matrix, Merge, All and Combined. The isolated
Carry and Map split arms checked POS only. All 110 Rust tests and
five 262-case signed configurations passed.

Set `TL_SUCCINCT_FORK_SCAN=map|merge|all` with the A45 sweep flag.
The compact POS path also requires `TL_SUCCINCT_POS=compact`.
Use the A45 reconstruction command with `--study a46`, a fresh
output path and the `4ebe77d9` binaries. The immutable cache can be
shared. `python3 "$U/fork_scan_panel.py" --study a46` audits the
rotations and the per-query charges.

## A47. Conditional coding of mixed projections

[Barbay, Claude and Navarro, Section 5](https://arxiv.org/pdf/1201.3602#page=23)
explicitly consider the three-symbol representation of a nonempty
parent row. Its information bound is prior art. The study here
tests a way to cost all three conditional orders and all packet cuts
in advance, with no stored directories for the absent child planes.
It measures the resulting inverse-select penalty as well as storage.

```text
Before    a parents → L[0..a], R[0..a] → stable children
After     a parents → exception mask E → residual mask Q on exceptions
                                         → derive L and R by rank or word
```

Let l and r count the two children, f count shared parents and
`a = l + r − f`. The outcome counts are `a−r, a−l, f` for left
only, right only and both. With those totals fixed, the number of
possible assignments is the multinomial of these three counts.
Designating one state as the default with e exceptions and k of the
second exceptional type gives the same number
`binom(a,e) binom(e,k)`. E marks all exceptions in parent order.
Q selects the second type among just the exceptions. Raw planes then
cost `V(a) + V(e)`, so the most frequent state minimizes bytes
and `e ≤ floor(2a/3)`. Use A43's dual plane if rounding erases the
saving. For two observed states one plane suffices.

The existing extensible `TLSUCC13` level field distinguishes these
cases. Older readers reject unknown tags. With `u=rank(E,i)` and
`v=rank(Q,u)` the two relative cuts for the first i rows are

| Tag | Default | Exceptional types in Q order | Left | Right |
|---|---|---|---:|---:|
| 3 | left only | right only, both | i−u+v | u |
| 4 | right only | left only, both | u | i−u+v |
| 5 | both | left only, right only | i−v | i−u+v |
| 6 | left only | both | i | u |
| 7 | right only | both | u | i |

Add the total left length to any right cut. For a word of E, deposit
the corresponding Q bits at E's set positions. The resulting three
disjoint masks reconstruct both child words for A44–46. An inverse
on a directly stored side uses ordinary select. For an implied side,
find the last word boundary with relative cut no greater than the
target, reconstruct its word and select within it. This takes
`O(log ceil(a/64))` cut probes plus one word selection. The cost
is visible even though both child ranks need at most two bit ranks.

**Planning without building the tree.** Process object codes in PS
row order. If x begins a row, every digit position j admits a new
prefix ending at j. Otherwise x differs from its predecessor y
first at the most significant set bit b of `x XOR y`. Precisely the
digits `0..b` inclusive now end new prefixes. Every row is sorted,
so a previous prefix cannot recur after a change. Mask x to that
suffix and add the result to bit-sliced counters with independent
carries per digit. Their final values are exactly the right-child
counts. The same scan's first-difference histogram gives a and f
as in A43. For D object digits, the number of updates reaching
counter plane k is at most `min(n,nD/2^k)`. Summing gives
`O(n log(D+1) + D log(n+1))` word operations including extraction
of the counters. Word size must cover a code or a count. This planning
algorithm does not improve the stable scatter cost of construction.

[Thirty-two builds and four directional panels](../bench/vldb/unified/succinct/results/ternary-a47/)
compare A43, a same-depth substitution and minimum-price ternary,
all without terminal masks or replicas. The fixed-depth column uses
h=2 for ontology because A43 normally declines there. Joint adds A37
automatic support coding.

| Input | A43 minimum | Same depth | Ternary minimum | h | Joint |
|---|---:|---:|---:|---:|---:|
| Ontology | 195624 | 193680 | 192968 | 1 | 175064 |
| Citations | 630832 | 605440 | 598960 | 7 | 595472 |
| 1M uniform | 2663504 | 2602560 | 2602560 | 2 | 2315224 |
| 1M repeated | 4248 | 2296 | 2296 | 10 | 2192 |
| 1M skew | 2783016 | 2731696 | 2725144 | 3 | 2605320 |
| 1M tagged | 3375456 | 3375456 | 3375456 | 20 | 3094256 |
| 1M sparse | 15759240 | 15759240 | 15759240 | 20 | 15759240 |
| 10M split | 32390944 | 31654536 | 31298048 | 6 | 26877072 |

The 10M joint image uses 2.69 bytes per triple for the identifier
index. It took 1.77 s construction time and 810.1 MB process peak
in one uncontrolled run with in-memory sorted input. This excludes
all term dictionary costs. It saves 17.8% against A1's 32,695,584
bytes. On citations it saves 26.1% against 805,456 bytes. Any
comparison to a full RDF store must include the shared dictionary
and the cost of assigning these identifiers.

The speed losses persist even with all byte savings held fixed.
Citations heavy POS COUNT per-round p50 medians were 470.17 µs for
A43 rank and 82.90 for A44 Plan. With the same h=6 and ternary
coding, Plan took 142.81 µs. At h=7 rank took 818.65 and Plan
145.29. Native took 15.38. Reverse lower bounds went from 2.92 µs
with A43 Plan to 4.67 at h=7. Heavy SPO COUNT rose from 22.69
to 31.83. Ontology heavy POS COUNT also slowed from 39.94 µs at
h=2 to 52.38 at the same depth, then 60.42 at the byte optimum.
This is a size candidate with a measurable query penalty.

The Python verifier reconstructs both child masks from tags and
exception subsequences, then independently checks every PS pair on
the real pilots. It recomputes all prices from the decoded full
levels, checks A43 active counts and verifies that the signed and
ordinary projections have identical bytes. The 112 tests include
all five new mixed bases, every cut and all unaligned 64-bit windows
of a 4,389-cell fixture, ordered-set answers and differential depth
pricing. Five independent 262-case configurations passed. Use
`TL_SUCCINCT_AXIS=ternary|ternary-2|ternary-price`, with A44–46
traversals remaining separate opt-ins. Rebuild from `1073723a`.

```sh
python3 "$U/ternary_panel.py" --data "$D" --builder "$BUILDER" --driver "$REVERSE" --output NEW_ROTATIONS
```

Omit all flags to audit the archived results.

## A48. Construct the projection from adjacent ancestor differences

[Hui's color set size algorithm](https://doi.org/10.1007/3-540-56024-6_19)
counts distinct colors below tree nodes using the shared ancestor
of consecutive occurrences. [Dinklage et al.](https://doi.org/10.1145/3457197)
describe wavelet construction by prefix counting, including
one-scan writing of multiple levels. A48 asks how to apply these
ideas when projection changes the number of rows at every level.
It uses distinct row counts for internal destinations and ordinary
edge counts only at the suffix frontier.

```text
Before   PSO → stable split of every edge × h → suffix matrix

After    PSO → adjacent prefix differences → active counts → level cursors
           └→ each new path writes projected rows, each fork adds a right bit
           └→ one stable scatter of low digits → suffix matrix
```

After depth selection, let each h-bit bucket be a leaf. Within one
PS row, each consecutive run of the same leaf is a packet. For
each new packet, increment the parent of its leaf. Except for the
first packet of the row, decrement the lowest common ancestor of
this and the preceding leaf. Compute all internal subtree sums
bottom-up. At any internal node, if k packets of a row lie below it,
those packets are consecutive because the source is sorted. When
`k>0` the subtree receives k increments and `k−1` decrements for
that row. Empty rows contribute zero. Thus every sum equals the
number of active rows. Intermediate signed differences are
accumulated modulo `2^32`. The final counts are exact for the
admitted `n ≤ 2^32−1`.

At each level, form exclusive starts in bit-reversed prefix order,
the order induced by A43 stable splits. During a second PSO scan,
the first packet of each row allocates one cell at every explicit
ancestor. Each later packet allocates only strictly below the shared
ancestor. Its right bit at the shared ancestor belongs to the most
recently allocated cell there, since all codes of one PS row arrive
together. The earlier choice was left by strict ordering. The
higher ancestors already contain this row and branch. Every
explicit cell and fork is now represented in stable PS order.
A separate cursor per leaf counts edges including repeated high
prefixes, so each edge moves exactly once to the final packet
sequence. At full depth that move is unnecessary.

Let A be the sum of active counts on explicit prefix levels.
Beyond planning and low-digit matrix construction the algorithm
takes `O(n + 2^h + A)` work. Construction uses one array of `2^h`
u32 counters and a second when a suffix remains. The prototype
admits h up to 22, bounding the counters by 32 MiB. It also needs
the source codes, raw output bitplanes and when applicable a
suffix buffer and packet markers. It can write widely separated
words as h grows. It provides no new external-memory bound for
the whole ingestion pipeline.

[All 120 builds](../bench/vldb/unified/succinct/results/projected-build-a48/)
match the previous image hashes exactly. A paired ABBA or BAAB
schedule runs twice per builder and policy. The table shows the
midpoint of the two internal wall durations in milliseconds for
the identifier index. Input term assignment remains excluded.

| Graph and policy | Stable | Paths |
|---|---:|---:|
| Ontology ternary price | 11.91 | 14.03 |
| Citations ternary price | 60.11 | 49.27 |
| Citations full depth | 72.16 | 54.72 |
| Repeated 1M branch price | 82.21 | 45.20 |
| Uniform 1M joint | 132.93 | 142.48 |
| Skew 1M branch price | 164.75 | 183.48 |
| Tagged 1M full depth | 379.45 | 401.66 |
| Sparse 1M joint | 529.86 | 532.25 |
| Split 10M branch price | 2444.98 | 2047.08 |
| Split 10M joint | 2219.88 | 2361.67 |

Host contention makes the split wall ordering unreliable. Both
branch-price processes used 1.80–1.84 s user CPU. For joint, Paths
used 1.81 s versus 1.97–1.98 s for Stable, reversing the wall
comparison. Peak joint RSS was 812.7 MB for Paths and 809.1 MB
for Stable. The expected gains from fewer scatter passes do not
consistently survive cursor and bit writes. The route stays opt-in.

The 26,877,072-byte split Paths image also passed the ordered proof
for all six orders and four fixed-P scans, totaling 67,760,000
positions. SHA-256 time is included in the archived proof durations,
so these cannot serve as query latencies. The verifier peaked at
158,318,592 bytes. The 113 tests include differential cuts and
packet-order checks for all nine depths in a mixed fixture, plus
five additional independent 262-case configurations. Rebuild the
two drivers at `f9bf5028` and run with `TL_SUCCINCT_BRANCH_BUILD=paths`
or reproduce the paired schedule with

```sh
nice -n 16 python3 "$U/projection_build.py" --data "$D" --builder "$BUILDER" \
  --driver "$TRANSPORT" --output NEW_BUILD_PANEL
```

Omit all flags for the archive audit.

## A49. Choosing complete column moves by a closure cut

A47 can spend much of a reverse intersection lifting two high-degree
objects through the same PS hierarchy. A49 gives a selected object
direct access to its PS ordinals. The challenge is to choose a set of
moves accounting for every projected row they jointly eliminate.

`TL_SUCCINCT_AXIS=closure-64` charges 64 extra bytes per selected object
and admits the candidate only when its serialized size plus that charge
beats `ternary-price`. `closure` sets the charge to zero. `detach-64`
and `detach-0` expose the same proposals even when the guard rejects
them. An empty proposal keeps A47. The policy additionally requires
`n + O ≤ 2³² − 1`, where `O` counts distinct objects. Broader inputs
decline this optimizer. The ordinary layout and prior tags do not change.

```text
A47    S → SP support → PS ranks → projected hierarchy                     → all terminals

A49    S → SP support → PS ranks ┬→ live rows → residual hierarchy         → terminals [0,N)
                                 └→ one of k complete object memberships  → terminals [N,n)
          fixed object → lookup selected code → rank within one branch only
          forward row  → stable merge by original object code
```

The `TLSUCC14` wrapper keeps the A1 or A37 support exactly, including
its original PS row count `m`. A word after that support stores a
32-bit column count, a residual hierarchy flag, and a retained row
format. Each detached column in increasing object code order starts
with a 32-bit code and 32-bit degree `t`. One RDF triple contributes
one position in exactly one of two disjoint classes.

* The direct column stores the `t` increasing PS ranks. The cheapest
  representation wins among a bitmap and two Elias–Fano layouts.
  For low width `b` equal to `floor(log₂(m/t))` or its successor, write
  `t` low fields and high unary ones at `i + (r_i >> b)`, ending every
  bucket with a zero. If `V(x) = 8(ceil(x/64) + ceil(x/512))`, charge
  `c = 8 + min(V(m), min_b(V(t + ceil(m/2^b)) + 8 ceil(bt/64)))`.
  Rank uses zero delimiters and lower bound on the bucket's offsets.
  Select combines the corresponding high one and low field.
* The other `N` edges retain their original object codes. Delete empty
  PS rows, rank the survivors and apply A47, allowing the flat optimum.
  The retained row map uses the cheaper of `V(m)` and eight bytes plus
  two omitted ordinals per word. Empty and universal support are implicit.
  With omitted ordinals `z_i`, the `q`-th live row is
  `q + |{i : z_i − i ≤ q}|`. Indeed every preceding omission shifts the
  candidate right once. Both sides of the map use the same ordered list.

For any fixed object these branches preserve PS order. A contiguous PS
interval therefore maps to the half-open interval between its two ranks.
Inverse selection first finds the owning class by terminal range,
then selects its PS owner and reuses the same PS-to-SP inverse as A47.
A forward row interleaves disjoint ordered codes. Conditional on correct
lower layers these identities prove completeness, no repeated edges,
prefix order, and valid seek offsets. Identical RDF IDs in different
roles retain their existing role maps.

The per-object lookup costs `O(log k)` comparisons plus navigation in
one branch. Two detached tails of the same predicate intersect directly
by merging monotone PS cursors or applying wordwise AND on the common
dense interval. Two retained tails can still use A44 after mapping the
PS interval through retained ranks. Mixed tails take the ordinary
subject-domain route. Forward degree, enumeration and intersection
can visit all `k` masks, a serious cost when the chooser favors many
sparse columns. Large scans use the scalar path. A45/A46 do not support
the split image.

### Exactly solvable pricing family

Fix a projection depth `h ∈ [0,D]`, `D = ceil(log₂ O) ≥ 1`, and a
charge `λ ≥ 0` in integer bytes. For a selected set `S` let `a_i(S)`
count nonempty cells `(PS row, high i-bit object prefix)` after deletion.
Let `N = n − Σ_{o∈S} t_o` and `q_h = D−h+1` for `h<D`, otherwise zero.
First price a fixed layout with two raw membership planes per level,
a dense retained-row map and no residual code renumbering.

```text
C_h(S) = 16 + V(m) + [h>0] · 8(h+1) + Σ_{o∈S}(c_o + λ)
       + 2 Σ_{i<h} V(a_i(S)) + q_h V(N).
```

For the last two terms only, replace `V(x)` by `9x/64`. Compute gains
in 1/64-byte units relative to no moves. Each selected label yields
`9 q_h t_o − 64(c_o + λ)`. Each original cell yields 18 iff every
distinct label in that cell was selected. There is no double credit
for removing adjacent labels from one cell. Individual gains miss
this effect. With `D=h=2`, 300 rows containing just codes 0 and 1 and
52 containing just 2 and 3, either of 0 and 1 alone increases the
price. Taking both reduces even the rounded price.

**Claim.** For fixed depth, the smoothed optimum is a maximum closure
of a directed graph of linear size. One solve per depth followed by
rounded repricing returns a solution within `32D` bytes of the minimum
rounded `C_h(S)` over every depth and subset.

**Proof.** Each row forms a binary Patricia tree on its object codes.
A node whose incoming run covers prefix lengths `[l,r)` gets the
joint reward `18 max(0,min(h,r)−l)`. A leaf adds its reward directly
to its shared object vertex. Each interior vertex requires its two
children, including through zero-reward nodes. Closure of such a vertex
requires all its labels. Conversely, assigning every supported vertex
collects every applicable reward, since these rewards are nonnegative.
Each row of size `d` needs at most `d−1` joint vertices and twice that
many implications. Sorted labels permit recursive splits at the first
differing bit of the endpoints, with stack depth at most `D`.

Connect profits from the source, costs to the sink and implications
at one above total profit. A minimum cut never violates an implication,
as rejecting all profits costs less. The source side maximizes accepted
weight and residual reachability gives the inclusion-minimal optimum.
Dropping a label with nonpositive maximum possible marginal contribution
preserves that optimum. A positive standalone label is mandatory. The
implementation bounds a marginal by the sum of all ancestor rewards,
then collapses implications already decided by these tests.

The only rounded differences are nonnegative and below 16 bytes per
variable stream. As `2h + q_h ≤ 2D`, the smoothed optimum's rounded
cost is less than the rounded optimum plus `32D`. Taking the best
rounded candidate across depths preserves the bound. Finally the
actual writer may only lower the price through the cheaper live map,
a new residual depth or A47's conditional encodings. The bound is
relative to the stated raw family. It gives no approximation ratio
against an optimum jointly selecting arbitrary conditional bases or
against query time. ∎

With fixed depth, optimal sets shrink as the charge increases. Let `F` be
the smoothed gain in bytes before charges. It is supermodular by the
positive conjunctions. If `X,Y` optimize charges `λ<μ` respectively,
compare `X` to `X∪Y` and `Y` to `X∩Y`. Summing the two objective
changes gives at least `(μ−λ)|Y∖X|`, while both changes are nonpositive.
Thus `Y⊆X`. This assertion need not hold after changing depth or
rounding. Construction uses at most `D+1` separate integral blocking-flow
solves with the general `O(v²e)` time bound per solve on `v` vertices
and `e` arcs, and `O(n + O·D)` working words prior to dictionary and
input costs. This remains a research construction with no external-memory
guarantee.

[Picard's maximum closure reduction](https://doi.org/10.1287/mnsc.22.11.1268),
[higher-order binary reductions](https://hfs.w.waseda.jp/HOCR.pdf),
[parametric cuts](https://doi.org/10.1137/0218003), and
[Multi-BRWT and column-oriented Elias–Fano storage](https://pmc.ncbi.nlm.nih.gov/articles/PMC7185347/)
are established. The research question is whether sharing label vertices
across PS prefix cells permits useful exact physical design decisions
that a frequency cutoff misses. No claim is made to a new flow algorithm
or to the first hybrid binary relation.

### A49 data and failure cases

Build the same two drivers at `2adb4a220` as for A47, then run

```sh
nice -n 16 python3 "$U/closure_panel.py" --data "$D" --builder "$BUILDER" \
  --driver "$DRIVER" --output NEW_CLOSURE
nice -n 16 python3 "$U/closure_prefix.py" --data "$D" \
  --costs NEW_CLOSURE/costs.csv --output NEW_CLOSURE/frequency.csv
```

Omit flags on both scripts to check the [archived training pilot](../bench/vldb/unified/succinct/results/closure-a49/).
The Python reader reconstructs every PS membership and every residual
edge against the sorted source on replay. The counterfactual independently
prices all 16,757 and 23,181 frequency-prefix choices by tracking the
last removed label per row and prefix. A49 passed 121 tests and five
additional independent 262-case runs. The tests include 1,100 arbitrary
implication graphs, enumeration of all column subsets on 56 skewed
relations at five charges and every depth, and direct intersection
checks on dense and sparse membership sets.

Two local precommit failures are retained in the archive. The first
implementation treated the incoming delimiter locations as PS ordered.
They arrive in SP scatter order. The explicit mixed-predicate fixture
failed before image construction. Iterating the positions of the resulting
delimiter bitmap restores PS order. The subsequent truncation test assumed
that the storage guard always accepted a mixed fixture. It correctly chose
A47. The test now forces the candidate to exercise its parser. Both
failures are covered by the final suite.

| Citations policy | k | Image B | Build ms | Peak MB | Heavy POS COUNT p50 µs | Edge SPO COUNT p50 µs |
|---|---:|---:|---:|---:|---:|---:|
| A47 | 0 | 598,960 | 38.2 | 30.2 | 105.15 | 3.04 |
| Free | 810 | 573,240 | 946.5 | 86.3 | 6.65 | 56.00 |
| 64 | 113 | 577,832 | 132.2 | 37.0 | 6.33 | 11.58 |
| 512 | 11 | 589,784 | 54.3 | 29.7 | 125.29 | 4.04 |
| Production adapter | | | | | 11.25 | 2.35 |

These are forced proposals and in-process identifier queries. Table
latencies take the median of per-rotation p50s over the same 128 probes.
They are warm training screens and include neither HTTP nor a billion-scale
claim. Incorporating the guard increases the 64-byte builder observation
to 135.6 ms and 43.9 MB peak process RSS. A37 support plus this guard
uses 574,344 bytes. The 64-byte proposal's heavy POS p95 and p99 were
13.29 and 16.56 µs versus 24.15 and 35.85 µs for the production adapter.
Specialized POS arrays still win at 3.08 µs p50. Predicate-ordinal search
on the identical 64-byte image costs 49.69 µs p50. Ordinary edge-sampled
POS COUNT remains slow at 31.52 µs versus 3.48 µs in production, with p95
worsening from A47's 108.31 µs to 149.06 µs. The direct benefit is narrow.

On citations 20 of the 113 selected codes fall outside the top 113.
That frequency prefix would occupy 578,440 bytes. The best charged
frequency prefix takes 77 columns at 580,208 bytes, losing just 72
bytes after adding the same charge to both. At zero charge the best
frequency prefix costs 573,424 bytes, a gap of only 184 bytes. Thus
the pilot does not justify a general flow solver on storage grounds.
Ontology rejects both proposals. Free would use 195,288 bytes against
192,968 for A47 while improving heavy POS COUNT from 41.42 to 1.54 µs
and worsening edge SPO COUNT from 0.83 to 11.27 µs. No policy becomes
the default.

## A50. Lower bounds for all projection depths in one pass

The A49 builder spent 946 ms to move 810 columns on fewer than 353k
edges. A50 keeps the same decisions and images. Set `TL_SUCCINCT_CUT`
to `share`, `bound` or `both` to activate independent construction
controls, leaving the prior direct solver at `off`.

```text
A49   per-row Patricia rewards → independent cuts at all D+1 depths → reprice
A50   identical prerequisites → combined multiplicities
                 ↓
      last label per reward → one depth-difference array per candidate
                 ↓
      price lower bounds → undominated depths → exact witness or cut → reprice
```

**Sharing.** Identical child identities and prefix runs imply identical
conditions for collecting a reward. Multiplying its weight by its
occurrence count and decrementing the retained cell counts by that same
multiplicity preserves every subset's value. A direct-mapped table of
at most `2¹⁸` entries checks identity after hashing. Collisions affect
compression only.

**Depth bound.** Order eligible labels by nonincreasing frequency with
ascending code as tie breaker. Assign each positive joint reward to
its last label. Paying that label can only overestimate the true gain,
since collecting the actual reward also requires every other label.
The independent maximum of these relaxed gains gives a lower bound on
the smoothed cost and hence on the rounded cost. On a frequency prefix
every paid last label implies every earlier prerequisite. This is the
usual greedy modular bound for submodular minimization, as in
[Bach, Proposition 3.2](https://www.di.ens.fr/~fbach/submodular_fot.pdf).
The scheduling opportunity comes from computing the bounds together
for all depths. One reward with multiplicity `u` on levels `[l,r)`
adds `u` and `−u` at its two endpoints in the last label's difference
array. Two prefix sums recover the number of credited cells at every
depth. Singleton runs enter the same count. This step costs
`O(G + D·K)` for `G` distinct grant vertices and `K` eligible labels.

Evaluate depths in increasing order of the pair (bound, depth). Stop
when that pair cannot beat the current rounded price and its tie break.
For a surviving depth take exactly the positive relaxed labels. If
every credited reward is supported, this set attains the relaxed
bound. Every optimum must contain its strict positives, certifying
the same inclusion-minimal set as A49. Otherwise solve the cut.
The number of required solves remains `D+1` in the worst case.

[All 88 pilot builds](../bench/vldb/unified/succinct/results/cut-a50.csv)
agreed on the selected depth, charged proposal, counts and complete
image SHA-256 within each workload. A pair of opposite schedules
gives two measurements per cell. Times below are the midpoint of
internal wall observations in ms on a shared machine, excluding term
assignment and serialization. The four columns compare only A49
construction strategies.

| Graph, charge in bytes | Direct | Sharing | Bound | Both |
|---|---:|---:|---:|---:|
| Ontology 0 | 22.20 | 19.77 | 19.22 | 22.77 |
| Citations 0 | 1,357.05 | 1,080.38 | 111.70 | 98.25 |
| Citations 64 | 171.59 | 147.66 | 76.60 | 73.68 |
| Uniform 1M 0 | 3,750.45 | 3,716.98 | 144.26 | 155.36 |
| Repeated 1M 0 | 675.17 | 79.60 | 604.38 | 80.95 |
| Skew 1M 0 | 5,628.16 | 5,289.90 | 206.86 | 214.36 |
| Tagged 1M 0 | 271.70 | 275.59 | 279.28 | 285.69 |

At zero charge on citations the bound leaves one solve out of 16.
On repeated data sharing collapses 999,023 rewards to 1,025, yet
the ultimate guard keeps A47's 2,296-byte image. Uniform and skew
need zero flows and one direct witness each. Uniform shares just 18
rewards out of 658,072, paying extra table probes. The cut controls
add overhead to an already expensive representation search. Against
A47 without that search, a faster planner can still lose.

The combined 122-test run includes 475 additional settings comparing
each depth and full output decisions against sequential cuts.
Five additional independent configurations passed 262 cases apiece.

[Scale screen](../bench/vldb/unified/succinct/results/cut-scale-a50.csv)
used the accelerated builder, then reopened each image in a fresh process,
tested every input triple and compared every emitted POS position with a
separate full sort. All 21 million memberships and 21 million ordered
positions passed, including the 1M skew case. On the 10M split graph both
plans used automatic signed support. Each required one positive-label
certificate and zero cuts out of 20 depths.

| Charge | Moved edges | Image B | Build s | Builder RSS MB | Membership proof s | Scalar POS proof s |
|---|---:|---:|---:|---:|---:|---:|
| 512 | 2,000,000 | 25,639,800 | 1.74 | 836.9 | 11.37 | 17.75 |
| 2,048 | 0 | 26,877,072 | 1.54 | 837.9 | 14.67 | 35.88 |

The 512-byte charge moves 1,560 whole columns. It saves 1,237,272
bytes but adds 0.20 s in this one shared-machine observation. POS
verification charges equality checks per row and excludes the oracle
sort. Both scalar routes are much slower than the A46 packet sweep on
supported representations. Forward scans of this many detached columns
remain unmeasured. This covers neither all six large scans on the new
layout nor the full dictionary. No end-to-end throughput conclusion
follows from the identifier timings.

At `5202b057e` build the standard `main.rs` driver and run the first
command. At `596b8617b` rebuild it with the independent POS check for
the second. The 10M source is the same split graph used in A26–A48.

```sh
nice -n 16 python3 "$U/cut_panel.py" --data "$D" --builder "$BUILDER" \
  --output NEW_CUT.csv
nice -n 16 python3 "$U/cut_scale.py" --data "$D" --builder "$BUILDER" \
  --output NEW_SCALE.csv
```

Omit all flags to audit the two archived ledgers.

## A51. Carry and restore across noncontiguous column moves

A49 uses two ordered spaces with disjoint object domains. A PS lookup
must consider every moved column. Repeating that scalar procedure
across all `m` PS rows can cost `m k` probes on `k` moved labels.
The A51 traversal keeps A49's exact bytes and uses A46 on the residual
space. It is disabled along with the other bulk paths unless requested
through `TL_SUCCINCT_SWEEP=all TL_SUCCINCT_FORK_SCAN=all`.
The `carry` fork setting selects only the object-first and POS route.

```text
Before   enumerate PS rows → probe k masks for each row + navigate retained rows

After    PS owner tags ┬→ live compaction → projection carry ┐
                       └→ gather each mask once → direct tags ┴→ merge object runs
         PS objects    ← merge row runs ← insert holes in A46 retained packets
                                      ↑  count then scatter each mask
```

**Carry.** A query span of PS rows has `m'` owners and `t'` moved
occurrences among `n'` edges. Keep the original tags in scratch if
`m'` slots fit. Visit the selected object columns from high code to
low, reserving each run from the right edge of the main arena. Populate
each run from low PS ordinal to high by a sequential one-select stream.
If scratch fits only `t'`, write the runs to scratch, compact retained
owners in place, then copy the direct runs to the right. The i-th
retained owner always comes from position at least i. This leaves
at least `n'−t'` positions on the left, which suffice for A45 to
carry the retained owners. Merge the two increasing streams of object
codes. No code occurs in both. The merged runs inherit PS order and
feed the existing OSP, OPS and POS consumers. A stopped sink halts
both streams. A full POS scan performs this once per predicate, so
there can still be `k|P|` direct interval probes even when most
predicate slices are empty.

**Restore.** Start with the `N` retained labels recovered in PS order
at the front of an `n`-slot arena. Count direct degrees into `m`
cursors and shift the retained stream right by `t=n−N`. At each
retained row, reserve a direct prefix for it and every intervening
direct-only row, then copy its retained run. Any prefix has added at
most `t` labels, so the next copy can only move left or stay in place.
A final prefix step consumes direct-only rows after the last retained
one. The cursors now point to each direct gap. Visit the moved columns
in increasing code order and scatter to those gaps. Each becomes a
strictly increasing sequence, with the cursor at the start of the
retained suffix. Evacuate the direct prefix of every overlapping row
and merge forward. Set semantics bound this prefix by `k`. This proves
the restored values and delimiter are precisely the PS runs required by
A46, including the all-moved and one-retained-row cases.

The carry plane requires `max(⌊n'/2⌋,min(m',t'))` auxiliary slots
behind the `n'` payload. A bound for the complete PS axis suffices for
every predicate slice. For restore let `M=V(n)/4` and let `C=V(N)/4`
if inner delimiters must be reconstructed, zero for a flat residual.
Before the output consumer's separate admission check the peak in
32-bit slots is at most

```text
n + max(⌊N/2⌋ + 2C, m + M + max(C, k · [N>0])) .
```

The two phases reuse the same allocation. Each old temporary delimiter
is dropped before the next phase's merge buffer. These are query-owned
buffers under A46's 64 MiB limit. The image, allocator, stack, result
sink and external dictionary are separate. Work includes repeated mask
header reads, sequential mask words, direct scatter, copies, cursor and
delimiter writes, and an additional sort charge for each row requiring
a two-run merge. Temporary delimiter traversals within restore are
excluded from nominal index reads. A rejected post-restore consumer
still charges the work before the fallback. The procedure removes a
multiplicative scalar probe factor from full row scans but does not
provide a bound on time to the first result.

## A52. A shared, conditional coordinate system for moved columns

A49 gives each selected column the entire PS universe. The same `m`-row
address can be expensive to repeat inside several sparse encodings. Let
`L` be the live residual rows, `l=|L|`, and `U` the union of selected
columns, `d=|U|`. The new hierarchy is available through
`TL_SUCCINCT_AXIS=closure-local-λ` or the unguarded `detach-local-λ`,
with decimal λ as in A49. Both compare exact per-column bytes at the
old and the projected universe sizes before committing to a smaller
representation. The global guard additionally requires the charged
image to beat A47.

```text
A49 PS row r ┬→ rank_L → residual
             └→ C₀(r), C₁(r), …, Cₖ₋₁(r)

A52 PS row r ┬→ rank_L → residual
             └→ rank_U → C'₀, C'₁, …, C'ₖ₋₁  on d coordinates
                  ↑
         when d=m-l, derive U as the complement of L
```

Every original PS row has positive degree. Hence `[0,m) − L ⊆ U`,
and equality of their cardinalities is necessary and sufficient for
`U` to be determined as that complement. In that case an A52 image
pays zero additional words. Direct rank is `i−rank_L(i)` and select is
zero-select on `L`, or lookup in its packed holes. At open, the first
and last omissions suffice to detect and specialize a contiguous
complement. For other intervals a packed 64-bit start and length
suffice. Otherwise store `d` and one dense or monotone membership
set on `m` positions. Each moved edge then uses its rank in `U` as
its address. `TLSUCC15` uses header bits 35 onward for the support
kind, preserving the A49 delimiter flags and all residual bytes.
Global addresses retain `TLSUCC14` and its exact bytes. This is an
immutable research format with a checksum and structural checks.
The reader assumes trusted builder output. It does not reprove all
semantic invariants at open.

For a PS interval `[a,b)`, compose ranks at both boundaries to address
all direct lists. Empty projected intervals exclude all moved columns
in one test. Inverting a direct hit applies select in its own local
mask, then select in `U`. These maps are strictly increasing on actual
members. A pair of moved columns uses identical local addresses, so
COUNT can intersect there, and enumeration lifts only emitted matches.
The same identity carries the A51 owner tags and recovers its scatter
positions. Full direct enumeration can therefore pay an additional
support select per moved edge. On an active pair of PS rows the
worst-case forward intersection still examines `k` columns. A uniform
independent pair of PS rows reaches this loop with probability
`(d/m)²`, while an arbitrary distribution can concentrate entirely in
`U`. Hardware behavior still requires measurement.

**Conditional entropy.** Given `L`, the selected labels, their positive
cardinalities `t_i` and `d`, there are exactly

```text
binom(l, d−(m−l)) · Σ_{j=0}^d (−1)^j binom(d,j) Π_i binom(d−j,t_i)
```

possible direct relations. Choose the active live rows, then use
inclusion–exclusion to require that the columns jointly cover every
local coordinate. The log of this count is a worst-case conditional
lower bound under fixed-length coding. In the complement case the
first factor is one. The independently encoded local masks disregard
the union constraint in the second factor. This leaves potential
redundancy even before word rounding. The builder computes `U` on
the chosen A49 cut, paying a temporary `V(m)` rank structure, up to
`4d` bytes for the ordered active ordinals when a general mask is
necessary, and linear work in the moved occurrences plus bitmap words
under fixed rank sampling. The cut is still optimal only for A49's
surrogate objective. The support discount can favor a different set.

Coordinate projection and grouping have direct precedents in
[BRWT](https://arxiv.org/abs/1201.3602) and
[Multi-BRWT](https://doi.org/10.1089/cmb.2019.0324).
The experiment tests whether the complement available from A49's
arbitrary full-column split and a common intersection domain repay
their extra navigation. These ingredients alone give no priority claim.

## A53. Certified partitions into total functions

A52 can reject all moved columns at once when a PS row is outside
their common support. An active row can still probe every column.
A53 asks whether the row carries an exact, much shorter witness of
all its direct labels. The opt-in policies are `closure-lanes-λ` and
`detach-lanes-λ`. The latter still requires the new encoding to cost
strictly fewer bytes than A52 on the same column set.

```text
A52 moved coordinate i → k independent membership tests

A53 moved coordinate i ┬→ F₀(i) → selected index g · F₀(i) + 0
                       ├→ F₁(i) → selected index g · F₁(i) + 1
                       └→ …     → selected index g · Fᵦ(i) + b
       inverse lookup  ← one lane and one local symbol per selected index
```

Number the selected labels in increasing object order from 0 to `k−1`.
Let `t` be their total cardinality, `d` the cardinality of their union
and `g=t/d`. Require an integer `1≤g≤min(k,32)`. The cap
bounds the candidate set for an active-row seek in this prototype.
Assign column `j` to lane `j mod g`. For each lane check its exact
sum of cardinalities against `d` and check that no coordinate appears
twice, using one reusable bit per original PS row. The checks cost
`O(t+g⌈m/64⌉+k)` word operations. If either check fails, retain A52.

Price the support and lane representation together. A preliminary
version priced support first on the assumption of independent masks.
A regression fixture with 1,034 PS rows, 17 moved columns and three
functions over 775 active rows defeated that sequence. The independent
masks favored global coordinates, leaving a noninteger `t/m`. Evaluating
the function certificate before ruling out local ranks recovered a
cheaper joint image. Each direct comparison below charges the shared
support itself, including when A52 would have declined it.

**Certificate.** Each lane is a family of disjoint subsets of
`[0,d)` whose cardinalities sum to `d`. Its union must therefore be
all of `[0,d)`. There is exactly one label for each coordinate and
lane. Write its quotient `⌊j/g⌋` in the corresponding function
`F_{j mod g}` at that coordinate. Conversely any sequence of legal
symbols in the functions determines unique labels by the displayed
formula, and different lanes cannot duplicate a label. Recover the
external PS ordinal through A52. The residual still excludes these
whole columns. This is a lossless factorization of the moved relation
and gives exact exclusion of any two distinct labels in one lane.
Equal cardinalities alone do not certify the assignment.

**Space.** For `q_b=⌈(k−b)/g⌉` the serialized direct section costs

```text
8⌈k/2⌉ + V(d) Σ_b ⌈log₂(q_b)⌉  bytes.
```

`TLSUCC16` places `g` above bit 36 of A52's tag. The direct section
stores the sorted column codes as packed u32 pairs and one stable MSD
matrix per lane in lane order. No per-edge occurrence address, color
or secondary letter sequence is stored. Each matrix is built with one
`d`-element source and one same-size partition scratch at a time.
Opening reconstructs the column interval directory in
`O(Σ_b q_b⌈log₂(q_b)⌉)` ranks after reading the bitvectors. It checks
nonempty intervals and total coverage. In memory the per-column
record includes a shared reference, quotient, run and column base.
All columns in a lane reference one matrix. The image excludes those
derived records, which contribute to open time and resident memory.

Given the label set and assignments, ignoring the nonempty-column
constraint gives `Π_b q_b^d` legal function tuples. Requiring all
labels to occur replaces each factor by the number of surjections
`Σ_i (−1)^i binom(q_b,i) (q_b−i)^d`. This describes the conditional
encoding family. It gives no bound on compressibility of an arbitrary
RDF relation. Sampling, byte alignment and whole-bit symbol widths add
redundancy.

**Queries.** Rank in one label is its matrix boundary minus the start
of its terminal interval. Select inverts that matrix at the interval
start plus the local occurrence number. Add the original column base
to obtain the same logical terminal numbering as A52. For one active
row, evaluate the `g` functions and sort at most `g` candidates before
merging with the residual. This costs `O(Σ_b log q_b + g log g + g)`
rank and comparison operations. Forward direct intersection COUNT
only compares corresponding function values, with no candidate sort
or list. For two active rows `i,j` the direct contribution is exactly
`Σ_b [F_b(i)=F_b(j)]`. This is the Hamming agreement of their function
vectors. An inactive endpoint contributes zero. Same-predicate reverse
COUNT for two different labels in one lane is zero, and for the
same label it is the interval length. For two different lanes A53
uses the ordinary reverse search. A long direct posting now needs
inverse matrix traversal per hit. The A51 scatter also inherits that
cost unless accelerated separately.

Grouping structurally disjoint columns has a substantial history,
including [Curtis, Powell and Reid](https://doi.org/10.1093/imamat/13.1.117)
and [Coleman and Moré](https://doi.org/10.1137/0720013) on sparse
Jacobian estimation. Wavelet matrices and multiway support projection
are established. Our hypothesis is that a cheaply certified quotient
assignment inside an arbitrary RDF column cut can reduce storage *and*
produce useful exact join certificates. A deterministic assignment
may reject a colorable instance. An irregular domain can reject the
entire family, and a synthetic generator can confer the relevant
regularity by construction. Those limitations require explicit controls.

### Matched pilot and equal-marginal controls

[Directional audit](../bench/vldb/unified/succinct/dispatch-scope.md)
records the rejected first A52 driver. The following A53 comparison
uses its own one-image driver at `4fcd70e88`. Each query label comes
from an external packet. Verify the [records](../bench/vldb/unified/succinct/results/lanes-a53/)
with `python3 -B lanes_panel.py --graph regular` from the succinct
directory. Repeat with `collision`, `ontology` and `citations`.
Add `--data <pilot-root>` to independently regenerate the synthetic
inputs, expected answers and all six order digests. Rebuilding uses
the same argument plus `--builder <main> --sweep <transport_bench>
--driver <lane_probe> --output <new-dir>`. Compile `lane_probe.rs`
the same way as `main.rs`. See A51 for the transport driver.

The regular generator builds 100,000 subjects each with four
independent choices among 64 labels and six private edges across two
predicates. The first two subjects have fixed label choices. Swapping
two of their incidences preserves every label frequency and row
degree, but violates one-hit coverage in two lanes. This is an
adversarial test of the certificate. Both graphs have 1M distinct
triples. All 400,000 moved regular incidences matched the independent
decoder. The perturbed graph kept A52's exact SHA-256. The two
real pilots also declined. GO had 3,773 hits over 3,603 coordinates,
citations 45,911 over 11,715. Neither ratio was integral. Both real
tests force the candidate columns before checking eligibility.
There is no real-data win demonstrated by this test.

| Regular 1M | A47 | A52 | A53 |
|---|---:|---:|---:|
| Core bytes excluding dictionary | 1,828,776 | 1,557,816 | 1,478,304 |
| Build ms | 168.77 | 196.87 | 208.78 |
| Open ms | 0.85 | 2.01 | 0.90 |
| Builder max RSS, decimal MB | 72.45 | 82.49 | 82.53 |
| Six full order scans, total ms | 1,076 | 867 | 2,086 |
| Active SP COUNT, µs | 4.125 | 32.813 | 1.750 |
| Active SP intersection output, µs | 4.209 | 33.063 | 1.667 |
| Active SP seek, µs | 3.125 | 7.792 | 4.333 |
| Same-lane PO COUNT, µs | 543.584 | 39.396 | 0.834 |
| Different-lane PO COUNT, µs | 540.480 | 37.105 | 790.833 |
| Different-lane PO intersection output, µs | 9,429.854 | 39.146 | 792.250 |
| Frequent PO seek, µs | 14.166 | 0.667 | 1.041 |

Probe medians pool three timed rotations of 128 calls per family after
one primer. The independent Python oracle reads the original SPO rows,
intersects sets and checks ordered output lengths and 64-bit folds.
Full scans also check SHA-256 in separate processes before their timed
pass. Tests include both interrupted and complete emission, duplicates,
sparse support, signed and unsigned storage, and extreme IDs. A second
preliminary test correctly caught six positions of temporary buffering
across two ordered emissions with three lanes. COUNT still requires
zero candidate buffering. Each direct output call has a limit of
one candidate per lane. The failed runs remain in `check-a53*.log`
with whitespace normalized.

Time measurements are single-worker, low priority and uncontrolled for
cache and other load. Each layout ran in a separate process with a
fixed order. The equal-image collision results illustrate timing
variation. The 5.1% storage reduction over A52 coincides with slower
builds, weaker cross-lane joins and a 2.41× full-scan penalty. The
initial design replaces cheap per-column successor walks with a
separate inverse matrix traversal for every occurrence. This diagnoses
the next two experiments.

## A54. Stable traversal across co-covering functions

A53 represents a direct occurrence by its lane, terminal run and
within-run offset. A scalar inverse follows a select in every digit
plane for each occurrence. The two optional A54 kernels operate on
the entire lane. Neither changes the image. With the A51 controls,
set `TL_SUCCINCT_LANE_SCAN=carry|restore|both`.

```text
A53  terminal index → invert every matrix level for each hit → PS owner

A54  active PS owners → stable partitions per lane → global label run offsets
     retained packets ← per-row merge ← scatter inverse functions to aligned holes
```

For carry, let the active part of a PS range have `h` local coordinates.
The `g` lanes contribute exactly `gh` tags. Prefix sum the counts of
each selected label over those coordinates to reserve its contiguous
run. Build the active owner sequence in increasing PS order and carry
it through each lane's stable partitions. Symbol `x` in lane `i` has
global label slot `gx+i`. The destination runs do not overlap, and each
run preserves PS order. The ordered merge with residual label runs can
therefore use exactly A51's procedure. A directory of `k` offsets, `h`
tags and `⌊h/2⌋` scratch positions must fit in the unused part of A51's
temporary grant after staging either owner tags or direct hits. Failing
that check leaves the original carry intact before any output.

In the inverse traversal each active PS row reserves exactly `g` direct
slots without counting hits by label. After inserting those gaps, invert
one lane at a time with A46's stable merge. Write `gx+i`'s object code to
that row's next direct slot. Sort only the direct portion of each active
row before interleaving it with its sorted residual. This requires at
most `O(gd log(g+1))` comparisons for the additional row sorts and
`O(d Σ_b log(q_b+1))` operations for the digit planes, plus local rank
translation, gap insertion and the existing residual route. The required
grant in 32-bit cells is the maximum of A51's peak and
`n + m + V(n)/4 + d + ⌊d/2⌋`. The old delimiter, inverse lane workspace
and final row merge workspace have disjoint lifetimes. When this peak
does not fit, the inverse still accepts A51's smaller grant.

The tests cover a grant short by one slot in both directions. They also
check nonaligned partial intervals, empty ranges, direct and remaining
row overlap, the two owner staging strategies and interrupted output.
Accounting charges sorted positions for each submitted carry and for
every row portion requiring a second sort. Temporary writes charge each
directory offset, repeated lane input, scatter and matrix scratch use.
The limit refers to explicit scratch arrays. It excludes the immutable
relation, stack, allocator metadata and external consumer.

### Isolated sweep controls

The [1M regular sweep](../bench/vldb/unified/succinct/results/lane-sweep-a54/)
at `7a09da893` kept A53's image hash. The four independent combinations
`off`, `carry`, `restore` and `both` passed six SHA-256 order checks
each in separate processes. Timings rotate off, both, both, off.
The checker also verifies which independent toggle changed work
counters for each order. Accounting includes rescans. Nominal index
bytes for SPO fell from 234,453,312 to 83,756,160 while transient
position writes rose from 34,785,041 to 38,482,381. OSP nominal reads
fell from 241,213,208 to 164,427,752 and temporary writes rose from
10,045,684 to 12,845,940. Highest process RSS among all eight runs was
16,809,984 bytes.

| Median elapsed ms | SPO | SOP | PSO | POS | OSP | OPS |
|---|---:|---:|---:|---:|---:|---:|
| A53 | 341.05 | 344.75 | 334.66 | 315.61 | 235.12 | 233.84 |
| A54 | 127.88 | 127.07 | 120.28 | 101.64 | 125.30 | 125.70 |

A54 brings the sum from 1.805 s to 0.728 s on this control.
All observations are shared-host diagnostics. A52's earlier 0.867 s
came from a different process series and binary. A matched comparison
is needed to claim a lead over that layout. Run `python3 -B lane_sweep.py
--graph regular` to audit. Rebuild with `--data <pilot-root> --builder
<main> --sweep <transport_bench> --output <new-dir>`. The supplied A53
reference set can be replaced explicitly with `--reference <folder>`.

## A55. Synchronize two pullbacks before materializing either posting

A53 can reject two different columns in one lane using the certificate
alone. For different lanes its fallback inverts terminal occurrences
separately. Both functions actually have the same active row domain.
Set `TL_SUCCINCT_LANE_MEET=stream` for the A55 experiment, `bytes`
for a byte-table control. The switch is relevant under direct reverse
alignment, including `fork-merge`, on functional images.

```text
A53    left terminal   → inverse selects → merge ← inverse selects ← right terminal
A55    left digit planes → pull 64 owner flags ─┐
                                                ∧ → popcount or ascending IDs
       right digit planes → pull 64 owner flags ┘
```

Within each function's symbol interval the terminal occurrences
correspond to strictly increasing active rows. For each requested
terminal subinterval, including a partial predicate slice, invert only
its first and last position. Intersect the two resulting closed row
ranges. No candidate can occur outside that intersection and every
matching digit inside is still in the requested subinterval.

For a range of at most one word, a digit plane yields an eligibility
word `B`. Its selected child gets exactly `popcount(B)` consecutive
positions, in the same order by stable partitioning. Inductively the
child returns the matches of all remaining digits on that subsequence.
Deposit those bits into the corresponding ones of `B`. The result
identifies exactly the original positions carrying the requested
symbol. The base case with no planes is all ones. The two traversals
consume the same root word unconditionally, including when one side
returns zero. Their output AND now operates in a common coordinate
system. COUNT sums populations. Ordered enumeration repeatedly emits
the least set bit, applies the monotone PS owner map and stops as soon
as requested. There are no query-time lists or decoded triples.

For alphabet widths `a,b≤32` and clipped length `z` the extra storage
is one bounded gate state per level and recursion depth at most the
larger width. Work after the four endpoint inversions is
`O((a+b+1)(1+⌈z/64⌉))` fixed-word operations with a bounded deposit
primitive, plus output. The `stream` implementation iterates selected
bits in the deposit and `bytes` uses A34's byte table. The word-size
constant matters. Sparse postings with a wide joint envelope can still
be cheaper to meet by selecting only their hits.

### Matching the pullback arms

The [same-image probes](../bench/vldb/unified/succinct/results/lane-meet-a55/)
at `0a6df941f` rotate A52, A53, A55 stream and A55 byte table, then
run the sequence in reverse. All 40,960 probes including primers passed.
The two A55 implementations agreed on every nominal work counter.
Only the 256 cross-lane requests per packet changed counters relative
to A53. Median cross-lane COUNT per run was 33.10 and 29.88 µs on
A52, 722.67 and 653.79 on A53, 241.00 and 220.35 for the stream, and
277.02 and 276.56 for the table. The stream recovered a factor of
about three, but remained over seven times slower than separate A52
masks. Sparse few-bit deposits outperformed the byte tables. Reuse
of common coordinates does not make inversion of separate partitions
free. All 1M regular probes use shared-host timings.

Run `python3 -B lane_meet.py --graph regular` to audit. Rebuild with
`--data <pilot-root> --builder <main> --driver <lane_probe>
--output <new-dir>`. The A53 packet and full image digests are
required before running any arm.

## A56. Store certified functions in owner order

A55 recovered a common coordinate system by undoing two stable
permutations. The same coverage certificate permits a representation
that never moves the coordinates. A label test then takes a conjunction
of bit planes at the same offsets in every lane. This is an application
of established vertical bit-parallel storage. See [Li and Patel,
BitWeaving, SIGMOD 2013](https://doi.org/10.1145/2463676.2465322)
and [section 3.3](https://www.cs.albany.edu/~jhh/courses/readings/li.sigmod13.scan.pdf#page=5).
The contribution under investigation is the choice of coordinate
system for a relational cut, making both forward function evaluation
and inverse RDF joins operate over one copy of each edge.

```text
A53    Fᵢ → stable radix levels → label terminal → inverse owner map
A56    Fᵢ → 64-owner tiles of aligned bits ┬→ intersect two equality words
                                          ├→ extract one owner's symbol
                                          └→ checkpointed rank and select
```

Set `TL_SUCCINCT_AXIS=closure-planes-λ` or `detach-planes-λ`. A56 reuses
the A53 coverage certificate. After the A53 function proposal qualifies
against direct masks, A56 tests a second exact size comparison before
the final storage guard. It keeps the smaller function representation,
preferring A53 on ties. The candidate requires each lane alphabet
`2≤q≤4096` and each label count at most 65,535. Ineligible proposals
retain the previous encoding. The guard can still reject all moved
columns.

**Wire format.** In `TLSUCC17` the prefix after the magic and the packed
keys retain A53's representation. For each lane define

```text
b = ⌈log₂ q⌉               T = ⌈d / 64⌉
B = next power of 2 at least ⌈5q / (2b)⌉
P = ⌈T / B⌉                lane bytes = 8 b T + 8 ⌈q P / 4⌉
```

For each tile store `b` little-endian words, least significant plane
first. Bit `r mod 64` of plane `j` is bit `j` of `Fᵢ(r)`. After all
tiles, store the cumulative count of symbol `x` through page `p` in
u16 slot `xP+p`. Each page spans `B` tiles except the last. The formula
for `B` targets a checkpoint cost at most 10% of full page payload.
Rounding and the partial page are charged explicitly. Both arrays use
zero padding. Validation reconstructs up to 64 symbols at a time,
checks every digit, every cumulative count, nonempty labels and both
padding regions. Opening costs `O(db+qP)` operations and `O(q+64)`
temporary counters.

**Queries.** For target `x`, complement each tile plane whose target bit
is zero, AND all resulting words and clear the positions outside the
requested range. An output bit is set if and only if every bit of
the corresponding digit matches `x`. Thus two labels in distinct
lanes require only AND and popcount of the two equality words or
enumeration of their set bits. A full-column meet avoids all endpoint
inversions. For partial occurrence ranges the same clipping proof as
A55 applies. Evaluating a single digit takes `b` bit reads. Forward
COUNT needs just two digit evaluations per lane and the residual
contribution. Rank adds the preceding checkpoint to the population
inside the current page in `O(bB)` operations. Select searches checkpoint
counts before scanning one page, costing `O(log P+bB)`. Accessing a
terminal occurrence address still needs a rank. For infrequent labels
the cost of a whole page can dominate.

**Traversal.** With the A54 options, carrying owners into globally sorted
label runs needs only `k` temporary cursors. Scan the active positions
in increasing order and scatter each tag to the next reserved slot for
its label. Inversion writes each digit directly to the reserved gap for
its row before the at-most-`g` local sort and residual merge. Neither
direction needs another function-sized buffer. Ordinary rank and select
remain the fallback for scalar callers.

### Four layouts in one executable

The [mirrored comparison](../bench/vldb/unified/succinct/results/vertical-a56/)
uses `1b5dddc64` with the same data, executable and physical counters
for every layout. The generator and comparison use A53's exact packet.
A47, A52, A53 with A55's stream, and A56 each run once in that order
and then once in reverse. Full-scan tests set both A54 flags. Each
invocation rebuilds the image, checks all earlier hashes for the three
controls, and issues one primer and three measured cycles of 1,280
independently answered probes. All 40,960 results matched. A separate
process verified the complete six-order SHA-256 sequence for each
layout on its first appearance. The independent Python decoder inverted
A53's stable levels, checked every one of the 400,000 A56 symbols and
every page checkpoint, and verified the retained bytes.

| Regular 1M | A47 | A52 | A53 + A55 | A56 |
|---|---:|---:|---:|---:|
| Core bytes excluding dictionary | 1,828,776 | 1,557,816 | 1,478,304 | 1,465,760 |
| Build ms | 152.83 | 195.26 | 242.92 | 202.11 |
| Write ms | 0.70 | 0.70 | 0.69 | 0.70 |
| Open ms | 0.71 | 2.10 | 0.77 | 2.87 |
| Builder max RSS, decimal MB | 73.52 | 83.19 | 83.17 | 83.62 |
| Six order scans, total ms | 1,186 | 1,368 | 980 | 992 |
| Active SP COUNT, µs | 4.270 | 34.542 | 2.084 | 0.458 |
| Active SP intersection output, µs | 4.344 | 34.469 | 2.041 | 0.458 |
| Active SP seek, µs | 3.323 | 8.406 | 4.584 | 2.688 |
| Same-lane PO COUNT, µs | 498.313 | 40.646 | 1.021 | 0.458 |
| Different-lane PO COUNT, µs | 501.510 | 40.500 | 297.833 | 16.479 |
| Different-lane PO output, µs | 9,145.614 | 40.166 | 299.427 | 16.604 |
| Frequent PO seek, µs | 13.854 | 0.708 | 1.229 | 0.708 |

Cells are medians of two process observations. Probe cells summarize
the two per-process medians after primers. The A52 six-scan observations
differed by roughly a factor of two on this shared host. Treat timings
as diagnostics. The A56 payload plus sample directory for the four
functions was 300,096 + 25,088 bytes, saving 12,544 relative to A53.
A56 repaired A55's cross-lane penalty while increasing open time, and
its build still lost to A47 and A52. GO, citations and the equal-margin
perturbation kept their previous images. There is no basis for enabling
this automatically on arbitrary data.

The [first verifier failure](../bench/vldb/unified/succinct/results/vertical-a56/first-validation.log)
occurred after all eight processes had exited successfully. It required
every physical work counter to be positive, even on the A47 PSO sweep
whose physical PS row order needs no sort. The replay accepts a zero
sort count specifically there and requires identical counter signatures
across repeats. The original measurements are unchanged. Audit with
`python3 -B vertical_panel.py --graph regular` and substitute the other
graph names. A replay adds `--data <pilot-root> --builder <main>
--driver <lane_probe> --sweep <transport_bench> --output <new-dir>`.
The optional `--reference <a53-dir>` points to another A53 run.

## A57. Certify the column plan before building the grant graph

A50 builds a Patricia graph even when its depth bounds prove the
answer without running a flow. Set `TL_SUCCINCT_CUT=stack` to try the
same proof using only a stack, frequency table and histograms.
The nearest-smaller problem is classical. See [Berkman, Schieber and
Vishkin, Journal of Algorithms 1993](https://doi.org/10.1006/jagm.1993.1018).
The reduction here computes the exact all-depth ownership relaxation
of the complete-column projection cost.

```text
A50     row tries → shared grant DAG → relaxed depth prices → proof or cut
A57     row codes → nearest-smaller stack → relaxed depth prices
                                               ├─ upper set → exact rounded plan
                                               └─ unproved → A50 with saved inventory
```

**Claim.** In one sorted PS row, give each eligible object code `x`
the priority `(frequency(x), −x)`. Excluded codes have priority below
all eligible codes. A nonempty prefix is released only by moving
every code in that prefix. Its A50 owner is its lowest-priority code,
provided no excluded code occurs. Let `s(x,y) = D − ⌊log₂(x xor y)⌋`
for distinct codes of width `D`. This is the first prefix length at
which those codes differ. For each eligible `x` take `l(x)` to be the
maximum of zero and the `s` values for its nearest lower-priority
neighbors on the two sides in the row. Then its occurrence owns
exactly the prefix levels `[l(x),D)`, excluding the leaf itself.

**Proof.** All codes with a fixed prefix are a contiguous interval.
If a lower-priority code appears on one side inside that interval,
the nearest one on that side is inside the interval too. The first
length separating both neighbors therefore separates every lower
priority. Increasing length can never bring them back. The suffix
charge for a leaf already belongs to that column. This accounts
for every releasable cell once. A stack with increasing priorities
finds both neighbors in a single pass. A lower priority pops every
larger top and supplies its right neighbor. The surviving top is the
incoming item's left neighbor, since popped items have an intervening
item of still lower priority. An excluded item empties the stack and
becomes the next left barrier. Each push and pop costs constant time.

Count occurrences by column and `l(x)`. Two prefix sums per column
give all depth charges. Likewise a prefix sum of the splitting lengths
of adjacent codes plus the number of rows gives all unmodified prefix
counts. Compare depths in A50's order. At positive depth require the
strictly profitable relaxed columns to form an upper set by priority.
The set then moves every descendant of each paid prefix. It attains
the relaxed optimum and includes exactly its mandatory columns.
Consequently applying the owned charges also yields the same rounded
physical proposal as A50. Depth zero has no shared prefixes. If the
check fails before the remaining depths can be pruned, discard these
histograms and run A50, retaining the original inventory. This
sufficient condition can fail even if A50 needs no flow.

For `n` incidences, alphabet `σ`, `K` eligible columns, largest PS row
`r` and `D≤32`, computing the inventory and bounds takes
`O(n + σ + KD)` work and `O(σ + KD + r)` auxiliary words. The current
exact repricer visits at most `D+1` depths and costs `O(KD+D)` per
visited depth, plus a single `O(D log D)` sort. Rejection adds the
A50 work and space bounds. Output bytes, pricing assumptions and
the A49 distinction between smoothed and rounded optima are unchanged.

An exhaustive check compares the stack with explicit prefix owners
for all 120 strict orders and one complete frequency tie, 32 choices
of eligible codes and 31 nonempty row subsets of five irregularly
spaced codes. Another 475 settings compare the bounds, relaxed sets,
proved prices and final decisions with the grant graph and direct
cuts. Both acceptance and fallback are exercised.

### When the graph-free proof is cheaper

The [A57 build panel](../bench/vldb/unified/succinct/results/stack-a57/)
at `6a39997ae` compares A47's ternary hierarchy with the same A56
policy under A50 `both` and A57 `stack`. Real pilots force movement at
64 bytes. Regular and collision use the size guard at 64. The other
five synthetic cases use the guard at zero. One instrumented primer
per arm records grants, depth, price, selected columns and image hash.
Three cyclic permutations followed individually by their reverses
give six uninstrumented builds per arm. The replay checks arm identity
and every hash, including prior A56 hashes on real and regular or
collision graphs. The panel checks image equivalence only. It issues
no SPARQL and uses no held-out data.

| Graph | Stack result | Grants in A50 | A47 ms | A50 ms | A57 ms | RSS A50 / A57 MB |
|---|---|---:|---:|---:|---:|---:|
| Ontology | proved | 362 | 7.13 | 9.07 | 9.02 | 8.35 / 8.35 |
| Citations | fallback | 79,735 | 34.94 | 47.48 | 50.62 | 31.24 / 31.24 |
| Regular | proved | 234,111 | 114.65 | 124.14 | 113.72 | 80.40 / 79.59 |
| Collision | proved | 234,111 | 115.62 | 124.35 | 113.73 | 81.36 / 81.18 |
| Uniform | proved | 658,054 | 85.98 | 130.82 | 108.61 | 90.98 / 61.36 |
| Skew | fallback | 501,008 | 114.22 | 166.75 | 181.10 | 92.08 / 91.28 |
| Sparse | no candidate | 0 | 340.60 | 370.21 | 367.48 | 96.56 / 95.85 |
| Repeated | fallback | 1,025 | 71.65 | 100.28 | 110.76 | 50.62 / 49.87 |
| Tagged | proved | 0 | 247.62 | 268.04 | 267.41 | 70.36 / 69.95 |

Values are medians of internal build time and process peak RSS in
decimal MB on a shared machine. A57 saved planning time on regular
and uniform. The differences from A47 on the regular graph are too
small for a throughput claim. On skew A50 directly certifies a
non-prefix set but A57 pays for a failed attempt first. Repeated
already compresses nearly a million events into 1,025 vertices, so
even a small linear pass costs extra. No control changes defaults.

Audit with `python3 -B stack_panel.py --graph regular` and substitute
the graph name. Replay with `--builder <main> --data <pilot-root>
--output <new-dir>`. Supply `--reference <vertical-a56>` for a separate
set of earlier receipts.

## A58. Intersect near-functional lanes via piecewise translations

Swapping two incidences can leave every row degree and every column
frequency unchanged and still invalidate A53's whole assignment. A58
stores the displacement caused by this swap in the affected lanes.
It represents each column completely in a single stream. The ordinary
ordered posting path, direct membership tests and bulk carries share
this same representation.

```text
A56   all positions are owners             any collision → independent masks
A58   concatenate sorted owner slices      owner ↔ slot via sparse breakpoints
        left piece + displacement  ─┐
                                     ∧ → common owners in ascending order
        right piece + displacement ─┘    merge at changed owners separately
```

**Candidate and layout.** Set `TL_SUCCINCT_AXIS=closure-shift-λ` or
`detach-shift-λ`. A58 first tries A56. When the prior planner leaves
independent masks on a domain of size `d`, try `g = max(1,⌊t/d+½⌋)`
for `t` direct occurrences. Keep the cyclic assignment of the `k`
labels. In each lane concatenate the digits of each owner in ascending
order. Let `f(r)` be the number of digits at owners below `r`. Store
`(r,f(r+1))` only when `f(r+1)−f(r)≠1`. A shifted image requires a
change, `g≤32`, each lane alphabet in `[2,4096]` and at most 65,535
occurrences per label. Each candidate must beat the exact cost of the
direct masks in that same coordinate space. The outer size guard,
when requested, still compares the final proposal with A47. This
search can reject a better regrouping of labels or a better support.

`TLSUCC18` retains the packed keys and support of A56. Each lane now
has a header with its symbol count and number of changes in two
little-endian u32 fields. Next come the pairs above, two u32 fields
per change, then A56's tiles and checkpoints with the lane's own
symbol count replacing `d`. Thus the charged replacement is
`8⌈k/2⌉ + 8g + 8E + Σᵢ vertical(mᵢ,qᵢ)` bytes for `E` total changes,
lane lengths `mᵢ` and lane alphabets `qᵢ`. Building the displacement
tables takes `O(gd + t)` work and `O(d + E)` auxiliary words beyond
the existing column batches, then the usual vertical encoding cost.
The builder rejects the proposal as soon as this overhead erases its
saving. Opening checks ordered, nonredundant changes, valid lengths,
strictly ordered digits within repeated rows and all vertical checks.
A row absent in every lane requires a global domain and a live residual.

**Address proof.** Use the virtual pair `(−1,0)` when no predecessor
exists. Given `r` and the last pair `(s,e)` with `s<r`, all intervening
rows have degree one, so `f(r)=e+r−s−1`. For physical slot `p` take
the last pair with `e≤p`, including ties caused by consecutive holes.
The owner is the smaller of `s+1+p−e` and the next changed row, or
just the former when there is no next change. Before the next change
the inverse has slope one. Overshoot must land in that next row's
long slice, since its end exceeds `p`. Both directions use a single
binary search. Rank composes `f` with lane rank, select composes lane
select with this inverse. Strict digit order ensures no duplicate
label within an owner.

**Join proof.** Clip partial terminal intervals as in A55. Between two
consecutive changed coordinates in the union of the lanes' breakpoints,
each lane has exactly one digit per owner. Extract equality words of
up to 64 consecutive slots from each lane, starting at that lane's own
`f(r)`. At most two physical tiles per side are needed. Bit `j` on both
sides now names owner `r+j`, so AND followed by popcount or ordered bit
extraction is exact. At each changed owner test membership in the two
sorted slices. For different labels in a single lane only the changed
owners can match. Equal labels in one lane keep A53's intersection of
terminal spans. For `z` clipped owners, `e` relevant changes, total
alphabet width `b` and `a` digits inspected at changed owners, the work
after clipping is `O(log(E+1) + b(⌈z/64⌉+e+a))` plus output. The
intra-lane case skips all ordinary words. No posting list is decoded.

An SP meet merges the two digit slices in each lane. A row range weighs
`Σᵢ(fᵢ(end)−fᵢ(start))` direct edges. Bulk carry uses that exact weight
and A56's cursor directory. Restoration starts with `g` reserved slots
per active owner and corrects each changed degree, then reuses the
newly built delimiter to locate the direct portions requiring sorting.
The explicit scratch grant is unchanged.

The 149-test run includes an exhaustive check over 87,380 degree vectors
of lengths one to eight with degrees zero through three. Independent
masked intersections cover partial words, mixed shifts, repeated and
missing rows, same-lane witnesses and interrupted output. Tests also
exercise truncation, corrupted counts and order below the outer checksum,
every support format, exact scratch cutoffs, all six orders and both
signed and unsigned envelopes. Five additional configurations each
passed the external 262-case validator.

## A59. Wide owner tags and an explicit scale refusal

A full OPS or OSP traversal can exceed a 32-bit combined SP code long
before the number of nonempty SP rows exceeds 32 bits. The older tile
operator can already process wide codes in bounded tiles in flat
indexes. It cannot consume overlapping projections and can reject an
oversized OSP tie. A59 adds a wide route to full stable carries. The
image is unchanged.

```text
flat or projected Y
    PS ordinals → stable carries to object runs
                     ├─ OPS → ordinal order
                     └─ OSP → sort by (subject, ordinal) only within ties
    pair dictionary (S:u32,P:u16) → resolve tags → translate RDF IDs
SOP
    restored object codes → subject-local (O:u32,P:u32) sort → translate
```

Enable `TL_SUCCINCT_WIDE=ordinal` with the existing sweep and projection
controls. The number of predicates must be at most 65,536. For each of
`m` nonempty PS rows store a u32 subject and a u16 predicate temporarily
and carry the u32 row number. Each object occurs at most once in one PS
row. Hence stable carries already give strictly increasing ordinals in
each object run, which is OPS order. For OSP sort on subject and then
ordinal. Ordinals of one subject increase with predicate. The original
32-bit routes still serve narrow domains. SOP expands each local sort
key to two u32 words only when required. It charges the largest subject
before emitting anything, counting the admission pass even if declined.

`TL_SUCCINCT_SWEEP_MIB` sets a process-wide per-operation scratch grant
in MiB, default 64. As before 64 KiB is reserved for short paths and
stack. Invalid, zero and overflowing declarations grant zero slots.
This cap covers explicit temporary sweep arrays. It excludes the
immutable index, result consumer, binary and allocator. A low cap can
still cause the ordinary scalar fallback. Work charges each temporary
owner and ordinal write, every sort submission and all immutable index
accesses using the prior counter convention. Temporary array reads
during sorting are outside the nominal index read counter.

**Space proof.** Let `n` be distinct edges and `V(n)` the byte count of
one rank vector with 512-bit samples. Units of the following inequalities
are u32 words. A wide full carry reserves `n+m+⌈m/2⌉` words and reuses
`t≤n` more between support expansion and the object pass. It requires
`t≥⌊n/2⌋` plus the existing direct-column admission check if needed.
The source-order route on unsigned supports occupies at most
`n+m+P+2L` words for `P` predicates and maximum subject degree `L`,
or the earlier peak for the initial inversions, whichever is larger.
Restoring the projection has a separate peak of
`n+⌊n/2⌋+2V(n)/4` words. One marker of size `V(n)/4` can remain live
during source emission, plus an optional object map of at most `n/4`
words. The dense POS optimization can use `n` words for the restored
objects and at most `3n+⌈n/32⌉` more for support, offsets, live flags
and the largest predicate, plus the same marker and map.

**Scope.** [The preflight calculator](../bench/vldb/unified/succinct/scale_budget.py)
models the ordinary fused A47 builder on a 64-bit host with the
single-pass scatter and default stable projection construction.
Leave forest, chain, terminal, quotient and cut-selection alternatives
unset. Set `TL_SUCCINCT_BUILD=fused`, `TL_SUCCINCT_ASSEMBLY=emit` and
`TL_SUCCINCT_AXIS=ternary-price`. The object projection is at most
`(1+⌈log₂ n⌉)V(n)` bytes because the unprojected candidate participates.
The SP section is at most `(1+⌈log₂ P⌉)V(n)`. An alphabet of length `u`
can always use a list. Its Elias–Fano alternative has at most `2u`
high bits and at most `u(64−⌊log₂ u⌋)` low bits. Maximize the latter
at the domain bound and just below powers of two. The calculator
includes rounding, smaller special encodings and header slack.
Build estimates use the capacity of live large arrays under the
tested Rust doubling convention, including overlap on reallocation,
plus the 24-byte-per-row raw input. These are planning bounds on
array contents. RSS, address-space reservation by the allocator and
timings require actual measurements. They exclude the external RDF
dictionary and other programs.

For 100,000,000 rows, at most 92,498,623 subjects and 8,604 predicates,
the [preflight](../bench/vldb/unified/succinct/results/scale-a59/admit.json)
allows a 1,792 MiB sweep grant inside a 24 GiB process cap. The largest
modeled sweep needs 1,726,628,040 bytes including the stack allowance.
[At 1,253,567,798 rows](../bench/vldb/unified/succinct/results/scale-a59/refuse.json)
the input vector alone requests 30,085,627,152 bytes, exceeding the
25,769,803,776-byte cap before any index construction. This is a
reproducible preflight refusal. No allocation failure was induced.

Run `python3 -B scale_budget.py --rows 100000000` and repeat with
`--rows 1253567798`, which exits 2. Audit with `python3 -B -m unittest
test_scale_budget`. The 153 combined tests include exact-grant and
one-word-short admission, interrupted output, 33-bit SP and OP
domains, sparse IDs and both projected and flat carries. Repeat
the `transport::scale` subset with `TL_SUCCINCT_SWEEP=all`,
`TL_SUCCINCT_FORK_SCAN=all`, `TL_SUCCINCT_WIDE=ordinal` and
`TL_SUCCINCT_SWEEP_MIB` set first to 0 and then to 1792. These
checks use small data to force the same width transitions.

## A60 · Stable scatter from two ordered feeds

The [stream builder](../bench/vldb/unified/succinct/feed.rs) targets the
same unsigned ternary-priced image as A47. It removes the raw triple tape,
unpacked group offsets and concurrent SP and object matrices from
construction. It requires two readings of the same graph in different
orders. Charge both producer passes and any sort or staging needed to
obtain them. A relation sorted only in SPO order does not provide free POS.

```text
A59  resident SPO triples -> sorted alphabets -> SP + PSO offsets -> both matrices -> bytes
A60  POS -> predicate ends + O keys
          + SPO -> packed SP stream + marked PSO codes -> quote projection
                                                        -> write maps
                                                        -> write SP, drop
                                                        -> write object hierarchy
```

**Contract.** Every record is three little-endian u64 IDs. The first feed
is physical `[P,O,S]` in POS order. The optional final `--canonical-pos`
changes its record layout to `[S,P,O]` and preserves POS sort priority.
The second is always `[S,P,O]` in SPO order. Each may contain repetitions
of adjacent records, which collapse independently. Declare the exact number
`n` of distinct triples after collapse and an upper bound `s` on distinct
subjects. The supported envelope is a 64-bit host, `0 ≤ n ≤ 2³¹`, at most
32,768 predicates and any u64 IDs including 0 and `u64::MAX`. A zero graph
accepts empty feeds and a zero subject bound. Nonempty input requires a
positive bound. A larger bound than `n` is tightened to `n`. Missing or
partial rows, decreasing order, excess declarations, exhausted subject
space and inconsistent term inventories are errors.

**Correctness.** On the first pass, adjacent distinct objects within each
predicate suffice to form the union of the object alphabet. Sorting and
deduplicating that union gives the same ordinals as the in-memory builder.
The cumulative edge counts partition `[0,n)` into disjoint intervals
in predicate order. SPO visits all occurrences of a fixed predicate
in increasing `(S,O)` order. Stable successive writes to the predicate
interval therefore reconstruct PSO. The high bit of each object code
marks the first edge in an SP group. A second stream in SPO order stores
one 15-bit predicate per group, with its high bit marking a new subject.
Extracting these two bitplanes yields the same PS and S boundaries as
the old vector of offsets. The first matrix uses the same stable LSD
partitions. Before emitting the first header, the priced object
projection is determined from the marked PSO stream. Delaying the
partitions until after the first matrix is dropped changes neither the
decision nor the image.

The builder checks that predicate counts match, every object is used
and a commutative 64-bit sum agrees across orders. This sum can collide.
The construction proof assumes the same distinct graph in both feeds.
Use native producer SHA-256 receipts and independent answer verification.
No checksum in this format authenticates untrusted inputs. Bind the sample
before sorting. Independently sampling the two orders by position does
not in general select the same graph.

**Space bound.** Write `V(n) = 8(⌈n/64⌉ + ⌈n/512⌉)`. The implementation
checks the maximum of three simultaneous bulk array bounds before opening
either reader. Each includes another 8 MiB for predicate tables, framing,
the fragmented tape reader and small metadata.

| Phase | Bytes before allowance | Reason |
|---|---:|---|
| Scatter and map emission | `14n + 8s + 5V(n)` | Up to `n` u64 object keys, `s` subject keys, `n` u32 object codes and `n` u16 predicate codes. |
| SP | `12n + 16V(n)` | Marked PSO and at most two u32 SP arrays, one PS boundary vector and at most 15 predicate layers. |
| Object projection | `8n + 38V(n)` | Two u32 arrays, retained prefix planes and the active split. |

The temporary rank maps split the ordered alphabet by its four high
bits. Contiguous intervals need no bitmaps. For spans at most twice
their population, the bitmaps collectively occupy at most `2V(n)`
plus rounding per tag. Sparse parts search the sorted keys directly.
A coverage bitmap fits `V(n)`. These arrays die before map emission,
when the PS marks and at most one bitmap of span `4n` coexist. For
Elias–Fano the high plane is built first and the low plane is packed
into the original allocation. At width below 64 the writer cannot
overwrite an unread symbol. In the final phase the unprojected image
is a candidate of at most `32V(n)` bytes. Each retained level is part of
the chosen image. Six further vectors cover both versions of the start
plane and an active pair of child planes and their ternary replacement.
Construction here fixes the ordinary split builder, excluding the
optional path counters.

These estimates address live array capacities. The writer, allocator,
binary, producer and OS are separate. At `s = 92,498,623` the 100M and
1,253,567,798-row planning peaks are 2,218,690,112 and 19,179,741,644
bytes respectively. Both admit a 22,528 MiB array grant within a separate
24 GiB process cap. A 16,384 MiB grant refuses the larger input before
any FIFO is opened. These are preflight decisions, with no claim of
observed full-scale completion, RSS or throughput.

Run in `bench/vldb/unified/succinct`. Supply two paths, or use `-` for
one stdin source. The first reader is drained and closed before opening
the second. `build` requires a new image path and syncs the completed
file. Keep partial files from failed attempts separate from valid images.
`compare` checks bytes against an existing image including exact EOF.

```sh
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 stream.rs -o stream
./stream preflight 100000000 92498623 22528
./stream preflight 1253567798 92498623 22528
./stream preflight 1253567798 92498623 16384  # expected refusal
./stream build "$N" "$S" 22528 "$POS" "$SPO" "$NEW_IMAGE"
./stream compare "$N" "$S" 22528 "$POS" "$SPO" "$A47_IMAGE"
```

**Small independent controls.** Build the resident harness from
`74f198b83`, then run the following command from this revision for
each ascending distinct SPO dump. The
[checker](../bench/vldb/unified/succinct/feed_check.py) materializes
and sorts the two orders independently in Python. It uses two FIFOs with
fragmented writes, then a second pass with canonical POS over stdin. It
also checks cardinalities, accounting, image identity and both large
preflight cases. This is a correctness experiment with no timing claim.

```sh
python3 -B feed_check.py --stream ./stream --builder "$A59_MAIN" --rows "$SPO"
```

| Input | Distinct | SP rows | Bytes | A59 identity |
|---|---:|---:|---:|---|
| [Ontology](../bench/vldb/unified/succinct/results/feed-a60/ontology.json) | 71,496 | 51,694 | 192,968 | Exact |
| [Citations](../bench/vldb/unified/succinct/results/feed-a60/citations.json) | 352,807 | 25,059 | 598,960 | Exact |

Both selected a projected image. The combined 158-test suite also checks
empty and flat images, all six sorted orders, all 16 tag regions, rank
holes, Elias–Fano boundaries, asymmetric duplicates, mismatched feeds
with equal marginals, the exact 32,768-predicate limit, short reads and
interrupted reads. Both readers remain unopened on grant refusal.

## A61 · Single-pass reader for the bounded image

A60 avoids the raw relation at build time. The ordinary `Index::open`
caller still has the full encoded file in memory when the restored index
is ready. The [bounded parser](../bench/vldb/unified/succinct/image/input.rs)
reads one copy directly into the final arrays. The public entry point
`Relation::open_reader(input: &mut dyn Read, bytes: usize, grant: u64)`
requires the exact file length and a caller-selected byte grant. It
supports the unsigned `TLSUCC03` and `TLSUCC13` variants within the A60
dimensions. Other layouts continue to use the slice API. Both paths use
the same field parsers and configuration.

```text
Before   file -> raw image -> validate checksum -> parse resident vectors
A61      file -> bounded reader -> parse vectors and accumulate checksum
                                  -> require exact trailer and EOF -> serve
```

The grant must cover file length plus 1 MiB before the first allocation
or read. Length arithmetic is checked, and the reader compares vector
sizes with the remaining payload before reserving. It preflights complete
rank directories, matrices and Elias–Fano planes. Every resident payload
word occupies one position in the source image. Sample directories are
recomputed into the final vectors and compared word by word. Metadata
uses a fixed number of structures per level, at most 15 predicate and
31 object levels, one 64 KiB input buffer and an 8 KiB conversion buffer.
The allowance is for these structures. As before, external resources,
runtime and allocator costs need separate measurement. Verify trusted
producer identities. Neither checksum nor structural checks establish
that an adversarially regenerated image denotes the intended relation.

Compile `stream.rs` as in A60. Run `./stream verify "$IMAGE" 22528` to
check structural reopening, total bytes and cardinality. Add `--verify`
to the A60 checker to exercise both exact fit and refusal at MiB
granularity. The [ontology](../bench/vldb/unified/succinct/results/reader-a61/ontology.json)
and [citations](../bench/vldb/unified/succinct/results/reader-a61/citations.json)
controls both admit a 2 MiB grant and refuse 1 MiB. The 162 combined
tests include exact-byte and one-byte-short grant checks, fragmented
reads, invalid declared lengths, directory tampering with recomputed
checksums, a terminal I/O error, every single-byte truncation, altered
bytes and appended tails on a projected fixture. One [failed hand-built
fixture](../bench/vldb/unified/succinct/results/reader-a61/fixture-correction.json)
initially assumed zero rank subprefixes in a one-row image. The last
three subprefixes all include its set bit. The corrected fixture also
checks rejection of the original zero field. The reader did not change
for that correction.

## A62 · Owner pages for wide OPS and OSP

The A59 ordinal carry solves over-wide pair keys. It retains a temporary
PS dictionary of one u32 subject and one u16 predicate per SP row.
`TL_SUCCINCT_WIDE=pages` enables a [page
directory](../bench/vldb/unified/succinct/transport/scale/pages.rs)
for this scratch data. It leaves the image unchanged. Trigger conditions
remain a full object-first carry and joint SP width above 32. On the
unsigned image the temporary routing plane is now limited to half
the edge count. Use `ordinal` as the independent control.

```text
Before   carried PS rank -> subject[rank] + predicate[rank]
A62      carried PS rank -> low16[rank] + header[rank / 64]
                                            | direct high key
                                            | mixed -> local change mask -> high key
```

**Bound and invariant.** Define the ordered high key of each PS row
as `(P, S >> 16)` using dense role ordinals. Each predicate has strictly
increasing subject codes. Thus for `m` SP rows, `P` predicates and `S`
subjects there are at most `R = min(m, P⌈S/65536⌉)` distinct high runs.
A header for each group of 64 rows stores the common high key directly
if all rows agree. Otherwise it points to a 64-bit change mask, the first
key and the key after each change. The population count through the
requested slot identifies that row's key. Restoring the low half gives
exactly the original subject and predicate. OPS already has the right
order. OSP orders a tied run by `(S, PS rank)`, which also preserves
predicate order at each subject.

For `m>0` write `B=⌈m/64⌉` and `C=R−1`. There are at most `min(C,B)`
mixed pages. The bound in u32 slots is
`⌈m/2⌉ + B + C + 3 min(C,B)`. A plan with no saving, an unsupported
key width or an oversized displacement retains the dense representation.
Expansion allocates the u32 owner array first and releases it before
allocating the carried tag array. Since `m≤n` it never increases the
peak. The page writer charges the low fields, headers and every scratch
word written, including overwrites of the reserved masks. Random reads
of these temporary arrays remain outside the nominal immutable-index
byte counter, as in the ordinal control.

At the full WDBench bounds with unknown `m≤n=1,253,567,798`, the
largest directory uses 694,966,284 u32 slots. Together with `n` tags,
`⌊n/2⌋` routing slots and 64 KiB of metadata this gives 10,301,337,460
bytes. The combined 164 tests exercise the exact grant and a one-word
shortfall, all 63 changes in a page, a transition across a 16-bit
subject boundary, real 33-bit joint domain widths, detached controls,
prefix stops and unbounded output. These are capacity and correctness
results. The extra lookup and tighter routing plane may add latency.

## A63 · Bounded source scans and six-order envelope

Under `TL_SUCCINCT_SOURCE=bounded`, the unsigned source scan inverts
the predicate matrix directly into u16 labels. The [new
traversal](../bench/vldb/unified/succinct/transport/source/bounded.rs)
supports SPO, SOP and PSO. Pair it with A62 for the wide object orders.
POS uses the direct carry and skips a speculative restoration of PSO.

```text
Before   restore objects + SP u32 labels -> gather an entire S star -> sort
A63      restore objects + SP u16 labels -> advance one list per P -> merge
                                         -> scatter S low halves + counts -> PSO
```

**Invariants.** Let `r` index the next ordered PSO run for each predicate.
In SPO order, advancing `r[p]` once per SP row consumes each run once.
SOP has the same row traversal. At a subject with multiple predicates
it merges the sorted runs with a heap holding at most one candidate per
predicate. The tuple `(object, predicate, end)` orders candidates by the
two remaining keys. Each pop advances only the winning predicate. A
large degree does not imply large scratch memory. The heap can add CPU
cost on short runs and uses `O(log P)` work per emitted value.

For PSO, scatter just the low u16 of the subject into the PS ordinal and
increment a counter for `(predicate, high subject half)`. Within each
predicate, strictly increasing subject ordinals visit each high half in
one contiguous run, allowing reconstruction from counts alone. Missing
high halves have zero counts. Ties on one PS row retain the existing
sorted object stream.

**Capacity.** In units of u32 slots let `D = V(n)/4`, `H = ⌈m/2⌉` and
`K = ⌈S/65536⌉`. The projected restore uses at most
`n + ⌈n/2⌉ + 2D` including both live delimiter arrays. The following
source phase has `n+D` slots for objects and one delimiter. Add `2H`
for the two short label planes, then drop the auxiliary plane. The final
phase adds `H+P` for SPO, `H+4P` for SOP or `2H+P(K+1)` for PSO to the
same `n+D`. The maximum of these phases is sufficient. A single predicate
needs no heap. POS uses at most `2n` slots, as do narrow object orders.
Use A62's bound for wider pairs. The bound grows monotonically in `m`.
The [calculator](../bench/vldb/unified/succinct/stream_budget.py) uses
`m=n` when no SP census is available and includes a 64 KiB allowance.

Run the exact controls and install the runtime profile in a shell with
no other `TL_SUCCINCT_*` settings. `carry` enables bulk scans above the
existing 32,768-row threshold. `merge` enables projected source recovery
without the optional object map. No fast-path guarantee is made for a
bound prefix, an interrupted scan, or a graph outside these conditions.

```sh
python3 -B -m unittest test_scale_budget test_stream_budget
python3 -B stream_budget.py --rows 100000000 --sweep-mib 1792
python3 -B stream_budget.py --rows 1253567798
python3 -B stream_budget.py --rows 1253567798 --sweep-mib 1792  # refusal
export TL_SUCCINCT_SWEEP=carry TL_SUCCINCT_SWEEP_MIB=9984
export TL_SUCCINCT_WIDE=pages TL_SUCCINCT_SOURCE=bounded
export TL_SUCCINCT_FORK_SCAN=merge TL_SUCCINCT_ROUTE=fan
export TL_SUCCINCT_SPILL=pair TL_SUCCINCT_SELECT=table
export TL_SUCCINCT_SEEK=pair TL_SUCCINCT_ALIGN=fork-merge
```

[100M](../bench/vldb/unified/succinct/results/stream-a63/sample.json)
admits the 1,792 MiB sweep grant. The [full
graph](../bench/vldb/unified/succinct/results/stream-a63/full.json)
requires at most 9,825 MiB of sweep arrays rounded up. A 9,984 MiB grant
and the 14,430,974,168-byte image ceiling leave 869,846,824 bytes in
the 24 GiB address space. The smaller [1,792 MiB
grant](../bench/vldb/unified/succinct/results/stream-a63/reject.json)
is insufficient for complete coverage. This is a planning exercise.
It assumes no other concurrent query in the process. Allocator slack,
runtime reservation, producer and dictionary memory, output materialization
and throughput need measurement. Build via A60 and reopen via A61 to
avoid the two larger raw copies in the resident control.

## A58 experiment registration · degree-preserving exchanges

Freeze the following near-function stress test before recording the
A58 panel. Use the Rust drivers at `708487b3a` with the [exchange
generator](../bench/vldb/unified/succinct/shift_packets.py) and
[panel](../bench/vldb/unified/succinct/shift_panel.py). The two real
training dumps repeat the forced A56 proposal `detach-planes-64` and
`detach-shift-64`. The synthetic runs fix the automatic support and
`closure-planes-64` versus `closure-shift-64`.

Use the one-million-edge regular source of A53. Pair owner `i` with
`i+50,000` in ascending order. Skip pairs having the same bucket.
Exchange owner `i`'s lane-zero label and its partner's lane-one label
for the first `e` eligible pairs. The two new incidences were absent
because the buckets differ. Every row degree and every object frequency
is unchanged. Exactly two lanes at two owners deviate per exchange.
The doses are `0, 1, 8, 64, 512, 2048, 2875, 2876, 4096`. Relative to
A56, assume A52 retains the same 256 labels and 100,000 live owners.
For positive `e` the predicted saving is then
`max(0, 92056−32−32e)` bytes. This predicts the last 24-byte gain at
2,875 exchanges and a rejection at 2,876. Preserve an unexpected choice
or a failed prediction. The zero dose must reproduce A56 exactly.

Rebuild the four arms in ABBA order per dose. Retain all four probe
traces, including first cycles, and use the last three cycles of each
for descriptive latency. Independently generate point references and
six full ordered digests in Python. Each candidate performs all six
full proof scans once and timed scans twice. Compare every changed
position directly against the old mask. The shared host is uncontrolled.
No throughput inference follows from two repetitions. Check the pilot
builds and every new source via `python3 -B shift_panel.py --replay`.

```sh
python3 -B -m unittest test_shift_packets
python3 -B shift_panel.py --data "$DATA" --builder "$MAIN58" \
  --driver "$PROBES58" --sweep "$SWEEP58" --output "$EMPTY"
```

## Delayed split replication for A51–A57

The executable pins and SHA-256 values are in the [driver
ledger](../bench/vldb/unified/succinct/results/split-drivers.json).
The A52 runner receives the corrected reverse driver. Split runs
only its construction and scan workloads. The directional executable
is used on the two training dumps. This screen uses one low-priority
worker, unpinned with uncontrolled cache on the same shared host.
Timings are diagnostic. Do not pool observations across binaries.

Use the exact split dump documented with A28. The ten-case ordered
packet consists of six complete permutations and four POS scans
restricted to predicates 500001, 500002, 500003 and 500008. They emit
67,760,000 rows in total. The separately priced scalar prefix emits
the first 16,384 rows of SPO. A prefix cost includes all setup work,
so an algorithm that reconstructs the whole input may lose even
when it wins on a complete output. Only the complete packet contributes
to the ten-case totals in the [joined audit](../bench/vldb/unified/succinct/split_audit.py).


### A51 full-order ablation

[Reopened images](../bench/vldb/unified/succinct/results/moved-a51/)
used exactly the earlier controls. The ontology comparison intentionally
forces A49's rejected 64-byte proposal against unsigned A47. Citations
uses the signed 64-byte choice, split the signed 512-byte choice.
Separate SHA-256 proofs in fresh processes and two timed ABBA observations
per cell use the same verifier. Every run is a low-priority, unpinned,
single-worker diagnostic with uncontrolled cache state. The median of
two samples here is only descriptive. The Python replay independently
sorts the original pilot predicates. On split the full digests are
the frozen ten-case transport packet. Its additional SPO prefix has
16,384 positions, fixed before measurement, with a separate digest
of the source prefix. It does not prove a complete scalar SPO scan.

| Graph and order | A47 scalar | A49 scalar | A47 bulk | A49 bulk |
|---|---:|---:|---:|---:|
| Ontology SPO | 50.23 | 105.30 | 3.05 | 5.96 |
| Ontology POS | 133.33 | 109.02 | 3.68 | 6.13 |
| Ontology single-valued predicate POS | 4.32 | 5.47 | 0.56 | 0.63 |
| Citations SPO | 221.67 | 427.29 | 22.72 | 29.74 |
| Citations PSO | 204.36 | 422.65 | 23.25 | 30.56 |
| Citations POS | 1,052.23 | 888.23 | 53.80 | 54.26 |
| Citations OSP | 1,074.16 | 903.74 | 47.31 | 40.91 |
| Citations OPS | 1,011.27 | 886.36 | 40.42 | 40.44 |

Values are elapsed milliseconds including the ordered fold. Full POS
with carry alone takes 44.20 and 40.61 ms on citations. The restored
source wins neither case. In the 2,820-row ontology predicate each
subject occurs exactly once. Citations has one predicate, so its
nominal minimum-degree slot repeats the maximum-degree one and adds
no independent evidence. The split 512-byte configuration's storage
savings do not imply the same performance ratios on these real data.


The split run overlapped a separate four-second low-priority build
during the A51 window. In particular the two scalar A47 POS times
were 44.40 s and 27.61 s. Retain both. The following medians are
elapsed milliseconds over the two timed runs per condition.

| Split order and setting | A47 | A49 |
|---|---:|---:|
| SPO first 16,384 scalar | 19.85 | 911.68 |
| SPO first 16,384 bulk | 463.70 | 652.63 |
| POS scalar | 36,004.85 | 18,407.34 |
| POS carry | 804.74 | 929.17 |
| POS bulk | 692.61 | 812.45 |
| POS 500001 scalar | 14,217.38 | 3,923.17 |
| POS 500001 bulk | 107.56 | 89.63 |
| Ten complete bulk cases | 3,699.49 | 4,255.91 |

Moving the columns shrinks the 26,877,072-byte signed hierarchy to
25,639,800 bytes. It can save large amounts of scalar POS work.
The cost of consulting 1,560 columns for subject-first output is
severe, with a 45.9× scalar prefix slowdown. The A46 bulk route can
avoid repeated column probes and still lose on a short prefix due to
initial reconstruction. The A47 control's prefix itself is 23.4×
slower with bulk. The predicate 500001 gain persists in bulk, whereas
the full POS result reverses direction.

### A52 coordinate reduction

The [A52 ledger](../bench/vldb/unified/succinct/results/local-a52/split.jsonl)
records a contiguous domain of 500,000 PS rows instead of 4,000,000,
with eight new directory bytes and a net reduction of 750,776 bytes.
The two timed ten-case packet medians within this executable are
3,722.27 ms for moved and 4,032.84 ms for local, with full POS rising
from 724.14 to 784.41 ms. This is a space result with a time loss.
The scalar controls in A52 are proof executions only.

### A53 to A55 single-copy lanes

The [three-image A53
panel](../bench/vldb/unified/succinct/results/lanes-a53/) accepted
`g=4`, `k=1,560` on `d=500,000` active rows. Decoding the functions
reproduces all 2,000,000 incidences. The moved encoding including its
conditional support decreases from 2,742,568 to 2,537,768 bytes.
The complete image saves only 204,800 bytes relative to A52. Its only
timed ten-case packet took 22.20 s versus 3.35 s for A47 and 3.93 s
for A52. Every ordered proof passed. The high scan cost prompted a
separate comparison of bulk propagation of the same functions.

[A54](../bench/vldb/unified/succinct/results/lane-sweep-a54/split.jsonl)
uses A46 in all four arms. Both lane propagation directions together
cut the ten-case median from 17.73 s to 4.97 s. Full SPO falls from
3.21 s to 1.00 s and POS on 500001 from 1.30 s to 0.10 s. Work counters
on the other three fixed predicates are identical, as expected where
the selected columns do not participate. Each independent direction
has a digest and counter check. Only jointly enabled and jointly
disabled arms have timed observations.

[A55](../bench/vldb/unified/succinct/results/lane-meet-a55/)
measures reverse joins across two functions. Median elapsed microseconds
of the two per-run medians over cycles 1–3 are shown below.

| Representation and operator | Cross COUNT | Cross enumeration |
|---|---:|---:|
| A52 masks | 25.2 | 24.7 |
| A53 ordinary inverse | 1,056.2 | 1,060.0 |
| A55 stream | 1,331.3 | 1,329.3 |
| A55 byte slices | 1,315.9 | 1,292.4 |

Even the faster synchronization variant loses on both operations
against the ordinary inverse. Per-call work remains in the traces.

### A56 to A57 layout and construction

[A56](../bench/vldb/unified/succinct/results/vertical-a56/) compares
four independent physical choices within one executable. Use the same
units as for A55 except for the last column, in seconds. The lanes
arm uses the synchronized stream operator. A56's owner-aligned planes
give up a factor of roughly three to A52 on cross-function enumeration.
They win on active counts and within-function joins and save another
87,936 bytes of navigation over A53's layout. Payload bytes are equal
to A53. Neither change beats A47 on the whole ordered packet.

| Layout | Image bytes | Active COUNT | Frequent seek | Within join | Cross join | Ten cases |
|---|---:|---:|---:|---:|---:|---:|
| Signed hierarchy | 26,877,072 | 3.17 | 12.27 | 5,131.37 | 5,097.70 | 4.30 |
| Conditional masks | 24,889,024 | 197.95 | 0.87 | 30.39 | 30.42 | 4.80 |
| Functions | 24,684,224 | 5.91 | 3.23 | 2.60 | 1,469.33 | 5.17 |
| Owner-aligned planes | 24,596,288 | 0.52 | 1.69 | 0.65 | 90.50 | 4.64 |

[A57](../bench/vldb/unified/succinct/results/stack-a57/split.jsonl)
proved the same selected columns without materializing 1,410,945 grants
or 1,487,616 events. Neither arm used a flow solve. Six fresh builds
per arm gave medians of 2,249 ms with the A50 bounds, 2,190 ms with
the stack and 1,993 ms with the signed A47 baseline. Corresponding peak
RSS medians were 838.1, 837.9 and 809.6 decimal MB including input.
The time saving over the graph procedure does not establish faster
end-to-end ingestion. Repeating these choices on other distributions
is essential given the rejections and overhead already seen on the
smaller pilots.

**Replay.** Compile the applicable drivers per release as in the preceding
sections at the commits recorded by `results/split-drivers.json`. For
a fresh trial use separate output directories. Pass `--graph split
--data "$DATA"` on every command and supply the corresponding binaries.
Use `--reference` pointing to the new A53 directory for A54, A55 and
A56, and to A56 for A57. Run the scripts below without these extra
arguments to audit the committed results without reading the dump.
The joined audit checks image identity and byte components between
releases as well as the individual proof and work signatures.

```sh
python3 -B moved_panel.py
python3 -B local_panel.py --graph split
python3 -B lanes_panel.py --graph split
python3 -B lane_sweep.py --graph split
python3 -B lane_meet.py --graph split
python3 -B vertical_panel.py --graph split
python3 -B stack_panel.py --graph split
python3 -B split_audit.py
```

## A63 supplementary bound from the stored-role census

A tighter ceiling applies to the immutable WD graph identified by the
[Wave 48 manifest](../bench/results/vldb-wave48/import.json).
The [second release check](../bench/results/vldb-wave49/release-check.json)
confirms 825,288,511 source SP groups. The derivation changes only
objects. Each distinct SP group after import has at least one source
SP group, so `m ≤ 825,288,511`. Both the [HDT
census](../bench/results/crj-closed/oversize-hdt.json) and [stored
order census](../bench/results/crj-closed/oversize-rust.json)
give `o = 305,877,616` objects and `s = 92,498,623` subjects. Their
source, variant, mapping and manifest identities are checked by
[the arithmetic replay](../bench/vldb/unified/succinct/stream_census.py).
The 8,604 predicate source codes bound the number of distinct predicates.

The prescribed A60 representation stores the subject boundary and
fourteen predicate bits over at most `m` entries, costing `15V(m)`.
The unprojected Y stream needs one boundary and at most 29 object
bits over `n` edges. A47 prices the projected version against this
candidate including level and prefix framing, so Y cannot exceed
`30V(n)` plus the fixed image header. Applying the A59 alphabet
bounds independently to each role gives the following byte envelope.

| Part | Bytes at most |
|---|---:|
| Subject boundary and predicate matrix | 1,740,843,000 |
| Object boundary and matrix or projected replacement | 5,288,489,280 |
| Three maps including role framing | 1,927,918,464 |
| Remaining framing allowance | 4,096 |
| Complete immutable image | 8,957,254,840 |

With only the object cap the image ceiling is 9,860,656,480 bytes.
The recorded bound with both caps amounts to 7.145 bytes per triple.
Adding the archived 3,086,177,252-byte lexical dictionary and allowing
170 bytes for its old manifest gives 12,043,432,262 bytes, or 9.607
bytes per triple. This arithmetic is 54.47% below the archived
26,451,598,094-byte store. It assumes unchanged term IDs and metadata
allowance. A new production manifest, optional query state, allocator
slack, ingestion streams and temporary files are outside this comparison.
There is no measured billion-row A60 result in this calculation.

The A63 sweep bound becomes 9,565 MiB. Retaining the wider grant of
9,984 MiB gives 6,343,566,152 bytes of planned address-space headroom.
The original startup guard and unconditioned planning files remain
unchanged. Check the selected feed's graph, row count, SP count and
alphabet dimensions before applying this tighter bound to a run.

```sh
python3 -B stream_census.py
python3 -B -m unittest test_stream_census
```

## A64 · Invert only a bound predicate's source rows

A63 covers complete PSO. With P fixed it falls back to scalar source
recovery. `TL_SUCCINCT_PREFIX=window` adds a separate opt-in PSO
operator to the existing fork sweep. It accepts a single P value and
an unbounded S interval. Use `TL_SUCCINCT_SWEEP=carry` and
`TL_SUCCINCT_FORK_SCAN=merge` for the A63 controls. A missing predicate
needs no allocation. A nonprojected or detached image, a smaller
predicate than the sweep threshold, a role with over `2³¹` objects or
an oversized workspace falls back before any output.

```text
Previous   P -> increasing owners -> repeated single-group searches
Window     P -> contiguous PS interval -> overlapping projected subintervals
                                          -> inverse low symbols, mark starts
                              owners + ordered packet merge -> PSO
```

**Why two arrays suffice.** Child projections preserve the increasing
order of their active PS rows. At a complete leaf, one marked code
stands for each row. With a low suffix, expand only the selected packet
interval and mark its first edge per active row. The object ordinal
fits in 31 bits. Bit 31 marks packet starts in scratch, even when the
RDF ID is `u64::MAX`. For a parent receiving both children, concatenate
the left packet before the right packet and clear the second start.
All left labels precede all right labels by the split bit. With only
one child, retain its marks. This reconstructs each sorted PS packet
and its boundary by induction. At the root, pairing with the increasing
S owners gives exactly the fixed-P PSO stream. The fill index for each
subtree advances by the actual number of reconstructed edges. A
pending right subtree uses disjoint suffixes of both scratch planes.

For `q` edges, `r` groups and support-selection cost `H` in u32 slots,
admit `max(2q, q+r+H)` slots. The recursion uses two `q`-slot planes.
After inversion the alternate plane is reused as owner storage or
released before a masked support is expanded. Overlapping projected
rows pay for both copies on their way down and for the parent copy
on the way up. The work counters count all writes of decoded symbols,
markers and merged positions, each immutable read and each emitted
triple. No query-time sort is required. The upper time cost is
`O(q·w(o))` plus owner selection and rank/select overhead. The
initial edge-mass pass and full prefix reconstruction still precede
the first callback. This leaves a potentially severe latency penalty
for an interrupted prefix.

The first refusal test used `Orientation::Binary` as a flat image.
That layout is a valid two-plane projection and emitted rows as it
should. The corrected test includes it in the positive set and uses
`Orientation::Rows` for the flat decline. Tests cover exact and one
word short budgets, early termination, sparse and extreme IDs, mixed
trits, constant planes, full branches, residual labels and both
signed and unsigned owners. These are correctness controls. A speed
benefit requires separate measurements.

One forced `closure-planes-0` run of the broader window test set
also found a pre-existing test-only assumption. An older matrix test
called `windowed` directly on a configured nonflat index. The preceding
public dispatch returned the correct six ordered answers, then the
private matrix kernel panicked at `columns/windows.rs:264`. The
corrected fixture verifies public dispatch first and reconstructs a
separate unsigned flat image for matrix-only calls. This changes no
query routing. The two initial failures are preserved in the
[diagnostic logs](../bench/vldb/unified/succinct/results/window-a64/).

## Compatibility with the shared reader

This branch restores the source and evidence of the independent
succinct experiments to the shared reader. The previous release
included A26–36 at `103f27da2` over the A17 reader. The first stage
recovers A18–25 and keeps that later traversal work. Each source
pin below identifies the isolated tree, including that stage's
historical records. The delayed 10M
panels use the separate evidence commit
`bbe6216a8f464525766378e6f66f60488e2d5da7`. The timings in this document belong to those
original drivers. Replaying an evidence check on the combined branch
does not remeasure them. A successful combined conformance check
does not by itself support a speed claim.

```text
Earlier  shared fibers -> flat edge labels, reverse positions
                                ↑
                         role maps with optional gap cuts

Combined shared fibers -> position cursor when supported, else ordered seek
                                   ↓
                  single relation -> physical PS row projection
                                   -> per-role maps with optional gap cuts
```

Forward cursors consume ordinary label positions only when each
position denotes one edge. Other forward routes resume by ordered
successor. Reverse terminal positions identify one edge even with
a weighted high digit, so they can retain their direct inversion.
If independent extracted postings can add answers, both directions
use general successor. The exclusion mask of a ranked fiber build
is borrowed throughout the core build.

`TL_SUCCINCT_CUTS=span` still chooses a shorter role encoding after
the selected physical plan. A20 prices the eligible terminal prefixes
using uncut alphabets. For a reduced map, its two decoded endpoints
recover the original span. Re-applying the original irregular map rule
and subtracting the actual encoded bytes recovers the reduction in
map bytes without expanding the map. The writer checks its original
quote after adding back these savings. The combined plan has no claim
of optimality over the joint space of gap choices and terminal prefixes.

A first forced span test
[expected the uncut 1,088-byte estimate](../bench/vldb/unified/succinct/results/compat-stages/a25-span-unadjusted.txt)
to match the 992-byte image after gap removal. The 96-byte difference
is exactly the saved map space. The test now uses the same adjustment
as the writer and still requires byte equality. To verify the restored
pricing evidence run `python3 -B band_score.py`, `python3 -B
joint_check.py` and `python3 -B phase_score.py` from the succinct
directory.

Run `bash bench/vldb/unified/succinct/check.sh`. The hybrid adapter has
a separate test and an independent answer verifier. From the
`bench/vldb/unified` directory with Rust 1.100.0 run

```sh
rustc --edition=2021 -Dwarnings --cfg 'feature="fiber"' --test -Copt-level=1 hybrid/check.rs -o "$TMP/test"
"$TMP/test" --test-threads=1
TL_SUCCINCT_CUTS=span "$TMP/test" --test-threads=1 alphabet::cuts terminals::joint hybrid::
rustc --edition=2021 -Dwarnings --cfg 'feature="fiber"' -Copt-level=1 hybrid/check.rs -o "$TMP/check"
TL_SUCCINCT_CUTS=span "$TMP/check"
```

| Stage | Isolated tree | Scope |
|---|---|---|
| A18–25 | `de347149df8d531df6464129045ddc461bd24b8b` | Weighted transposition chain, extraction and quotient controls |
| A37–40 | `0ead4d64858ed1278e29973c3233d8d458549eeb` | Signed support forest, owner expansion and common-rank matching |
| A41–48 | `9f42408670539f0b5cfbf1ae5fa367e9513fe6b8` | Physical axes, overlapping projections, ordered carry and restoration |
| A49–57 | `a7f6e1a51e18f93ffca4506bb65b7898eb46a1a7` | Closure, support alignment and independent construction controls |
| A58–64 | `28dac956270fbb4260a2af13aa13eef199f34ba1` | Translated lanes, bounded construction and reopening, owner pages and fixed-P windows |

### Replaying bounded and resident span builds

In the combined release the opt-in `TL_SUCCINCT_CUTS=span` can also
apply before writing an A60 alphabet. The same gap list is used on
both writers. After removing gaps the feed reuses the ID allocation
for any packed low plane. The 256-candidate limit bounds temporary
gap bookkeeping within the existing metadata allowance. Encoding
still compares the body plus every restoration field to an uncut
irregular map, so the uncut size bound remains sufficient. The
earlier A60 standalone experiments ran with cuts disabled.

Run `feed_check.py` on a small sorted distinct SPO tape with `--rows
"$TAPE" --builder "$MAIN" --stream "$STREAM" --verify`. Repeat
with `--cuts span`. The checker sets the mode explicitly for both
constructors and compares FIFO output to the corresponding resident
image byte for byte. Every physical image remains self-describing.
Selection of a new gap set at read time is unnecessary.

For the six-order and pricing controls on the final branch
run `python3 -B split_audit.py`, `python3 -B dispatch_audit.py` and
`python3 -B -m unittest test_scale_budget test_stream_budget
test_stream_census test_shift_packets`. The supplied data include
original positive and negative observations. This compatibility
step introduces no new performance sample.

## A65 · Sparse continuation of single-copy object columns

The A51 signed SPO first-page regression remains the motivating negative
result. A49's stored object columns support fast membership, but an
ordered PS row probes all `k` columns. For a short response, entire
image inversion can waste work too. `TL_SUCCINCT_CONTINUATION=frontier`
gives each active predicate its first PS group by ordinary lookup and
opens a merge only if a second group is requested. `eager` buys the
same merge on the first group. Both modes are opt-in. They precede
the bulk sweep for SPO without a fixed subject and for PSO with zero
or one fixed ID, including half-open ranges on the next coordinate.
Both require A49 or A52 masks, at most `2³²−1` edges and no terminal
extraction. Other cases retain their previous dispatch. There are no
format, build or seek changes.

```text
A49 source    S,P -> row r -> each moved mask at r + residual row -> sorted O
A65 source    S,P -> row r -> predicate state
                                first row -> ordinary merge
                                next row  -> rank remaining slice once
                                            -> minimum (owner, column)
                                            -> merge heads with residual O
                                            -> advance accepted heads only
```

**Continuation invariant.** Restrict either order to a fixed predicate
`p`. Its PS ordinals form a contiguous interval and arrive in increasing
order even when SPO interleaves predicates. At initialization the direct
support map sends the remaining interval `[r,end)` into local ordinals.
Rank on each column gives exactly its incidence subrange, possibly empty.
The minimum queue holds the next unreported owner and its column for
every nonempty subrange. Owner inversion on local support is monotone.
Within an owner the column index orders the original object codes.
Merging those heads with the retained row therefore yields each distinct
edge exactly once. Advancing a head only after an accepted callback
restores the invariant. No state survives the visit. A refused queue
switches to ordinary lookup before any output from its first row.
Retained, excluded and mixed rows obey the same proof.

**Costs.** For `t` started predicates, `a` maximum active columns for
one predicate and `z` moved heads consumed after initialization,
the additional merge takes at most `k·t` interval probes and
`O(k·t + z log(a+1))` queue operations and comparisons, plus owner
inversions, the initial scalar groups, retained-row traversal, source
selection and output. A predicate with empty local support needs no
mask probes. Refused slots can still pay scalar `O(k)` per group.
Untouched predicates buy no moved-column rank or select. Signed SPO
candidate discovery can still read a program for every predicate at
each subject. The controls charge this separately from mask probes
through total immutable bytes. Full traversals can lose against bulk
inversion and a sparse response starting many predicates can pay
substantial initial probe costs.

PSO reuses a single slot. SPO reserves one slot per predicate, with
a limit of 65,536. The same `TL_SUCCINCT_SWEEP_MIB` grant covers the
directory, the 16-byte heads and both arrays during growth. The
fixed stack allowance is unchanged. A heap starts empty and doubles
up to `k` slots. Empty heaps release their backing array immediately.
The receipt reports peak requested array bytes, excluding allocator
metadata and stack. `buffered` charges one position per slot, head,
growth copy or replacement. `sorted` charges every head submitted
to heap construction or reordering. `decoded` charges each complete
triple. No speculative full triples or replay are required.

Compile `transport_bench.rs` with `--cfg 'feature="frontier_trace"'`
to append counts for touched predicates, ordinary groups, starts,
mask intervals probed, queue seeds, emitted direct heads, denied
queues and peak requested bytes. Untaken paths produce zero counters.
A delayed one-row stop has one touched predicate and zero starts.
The counters accompany the original independent ordered digest and
the cumulative work counters. No timing claim follows from the tests.

The [A65 work receipts](../bench/vldb/unified/succinct/results/frontier-a65/)
compare the original A49 images on both real training tapes. The independent
reference sorts the canonical SPO ground truth, verifies the PSO result,
and checks ordered digests and folds for every finite stop. For each graph
the same driver binary serves all three modes. Times are intentionally
discarded in this structural screen. These are logical bytes inspected,
including repeated access to cached words.

| Graph | Order and accepted rows | Ordinary | Eager | After first group |
|---|---|---:|---:|---:|
| Ontology | SPO 1 | 1,256 | 2,272 | 1,240 |
| Ontology | SPO 31 | 43,448 | 21,992 | 26,136 |
| Ontology | SPO 16,384 | 27,862,080 | 9,879,760 | 9,886,776 |
| Ontology | PSO 16,384 | 27,215,536 | 9,645,632 | 9,646,960 |
| Citations | SPO 1 | 1,456 | 10,504 | 1,456 |
| Citations | SPO 31 | 20,224 | 21,448 | 31,608 |
| Citations | SPO 16,384 | 16,738,344 | 8,386,648 | 8,396,808 |
| Citations | PSO 16,384 | 16,738,368 | 8,386,672 | 8,396,832 |

For citations the eager single result costs 7.21× ordinary reads. At
31 rows both policies regress, particularly the delayed policy at 1.56×.
The delayed policy caps the first-group penalty, yet repeats a scalar
probe and the later interval probe when the next group arrives. The
16,384-row SPO response saves 64.5% of nominal reads for ontology and
49.8% for citations. Some savings come from reusing translated IDs.
Both continuation paths share that translator. Peak charged queue and
directory storage is 760 bytes on ontology and 2,856 bytes on citations.
All outputs satisfy `decoded == accepted` and neither fixture exhausts
the grant. There is no timing or full-query claim.

```sh
# From bench/vldb/unified/succinct. Supply sha2 as in the existing sweep driver.
rustc +1.100.0 --edition=2021 -O -Ccodegen-units=1 main.rs -o "$OUT/build"
rustc +1.100.0 --edition=2021 -O -Ccodegen-units=1 --cfg 'feature="frontier_trace"' \
  -L dependency="$DEPS" --extern sha2="$SHA2" transport_bench.rs -o "$OUT/probe"
python3 -B frontier_check.py
python3 -B frontier_check.py --data "$DATA" --builder "$OUT/build" \
  --driver "$OUT/probe" --output "$OUT/replayed"
```

## A66 · Incremental signed support in both source orders

The signed fallback of A65 can inspect every predicate program at
every subject. The older bulk transpose first restores the whole
residual label sequence. `TL_SUCCINCT_FRONTIER_SOURCE=stream` uses
the signed programs without requiring either a full restoration or
a separate predicate-by-subject search. `staged` gives SPO its
first subject by the previous traversal and then starts the streamed
source. Fixed and unbound PSO share the streamed generator under
both switches. An omitted switch retains scalar support navigation.
The three independent object policies are `ordinary` (the scalar
object row through the same ID translator), `eager` and `frontier`.
Use `TL_SUCCINCT_CONTINUATION` to select one of them.

```text
Prior SPO     each subject -> p independent program ranges -> PS rows
Stream SPO    64 S -> core words XOR only the selected atom incidences
                   -> transpose -> lazily positioned PS row counters
Prior PSO     each PS ordinal -> invert its signed program
Stream PSO    P -> clipped progression XOR monotone atom cursor -> S
Both          (S,P,PS ordinal) -> same A65 object access and ID translation
```

**Why the stream is exact.** A positive atom is disjoint from its
progression and a negative atom is a subset. XOR therefore reconstructs
both signs. For SPO, start each progression at its first selected term.
Each subject run has one delimiter. Removing that marker and the markers
of earlier subjects gives the contiguous residual interval. Route each
residual symbol once into the local atom word. The transpose produces
increasing predicate IDs for each subject. The first actual membership
for a predicate buys its PS rank. Further memberships increment that
ordinal exactly once. For PSO, the same signed rank at the lower
boundary gives the first ordinal. Merge the clipped progression with
the increasing residual owners, cancelling equal heads. Inverse
selection occurs only for the residual elements that reach that merge.
The pull cursor looks ahead by at most one residual element. A long
run of holes may still be expensive to cross.

With `P` predicates, `A` residual classes and `L` bytes per progression
lane, SPO charges `P + 2(round64(P) + A + 1) + P·L/4` extra u32
slots for row counters, predicate words, atom words and arithmetic
state. This is also charged against the sweep grant. There are at
most 63 speculative subject positions per interrupted stream, each
of which may have many incidences. The board reads all program
descriptors when first activated, including programs for untouched
predicates. They buy no moved-mask probes. Staging avoids this
initialization on a first-subject stop. PSO uses only bounded cursor
state in the existing stack reservation. A streamed SPO membership
costs one transposed position in `sorted`. The slot arrays,
transpose stages, residual words, rank-cursor positions and owner
advances count towards `buffered`. The trace adds reached groups,
support reads, prepared subjects, routed or inverted residuals and
board workspace. Support reads include the continuation's end cuts.
The initial external prefix and range lookups stay in total reads.

**Structural ablation.** The [signed receipts](../bench/vldb/unified/succinct/results/support-a66/)
cover 257 subjects and 70 predicates across two predicate words. Each
fixture has three object policies, three support methods and seven
query stops. The independent generator orders distinct input IDs and
verifies the digest and fold of every result. For a fixed object
policy every corresponding run must agree on the read count outside
support navigation. All 189 cells passed. These are nominal index
bytes with A65 `frontier`, with no elapsed-time comparison.

| Shape and order | Actual triples | Scalar support | Stream support | Staged support | Scalar total | Staged total |
|---|---:|---:|---:|---:|---:|---:|
| Pure SPO | 16,981 | 433,440 | 5,040 | 6,720 | 5,448,928 | 5,022,208 |
| Pure PSO | 16,981 | 97,368 | 3,360 | 3,360 | 5,206,144 | 5,112,136 |
| Holes SPO | 50,832 | 3,274,544 | 15,424 | 22,904 | 27,789,976 | 24,538,336 |
| Holes PSO | 50,832 | 5,777,408 | 35,736 | 35,736 | 30,725,000 | 24,983,328 |
| Shared SPO | 23,598 | 3,305,224 | 23,624 | 33,192 | 13,338,760 | 10,066,728 |
| Shared PSO | 23,598 | 346,280 | 52,608 | 52,608 | 10,584,600 | 10,290,928 |

Strong support gains coexist with large residual-row costs. For
one shared SPO result, immediate streaming reads 6,336 B against 544 B
for ordinary and staged support, a factor of 11.65. Complete shared
SPO also increases transient position writes from 16,264 to 28,030
with staging. The maximum charged array total of the staged cells is
13,760 B. These controls do not establish a winning default.

```sh
# Reuse the two A65 compile commands at this source revision.
python3 -B support_check.py
python3 -B support_check.py --builder "$OUT/build" --driver "$OUT/probe" \
  --output "$OUT/signed"
```

## A67 · Prefix credits for interleaved retained packets

A65 saves direct probes and A66 removes repeated signed support
lookups. Both leave a scalar read per surviving PS row.
`TL_SUCCINCT_FRONTIER_WINDOW=credit` batches retained rows after
a prefix has been observed. `fixed` admits the same maximum
65,536-label window even without earlier results. Both require
a live A65 continuation and at most `2³¹` object codes. They
share the existing scratch grant with the mask queues and A66
support arrays. The default continues to read retained rows
individually.

```text
A65 continuation    current PS row -> scalar residual labels + queued heads
A67 continuation    current PS row -> per-predicate retained cursor
                                       if empty, price a complete PS prefix
                                       if admitted, reconstruct marked labels
                                       otherwise, visit the ordinary row
                                    -> interleave with queued direct heads
                                    -> charge actual retained deliveries
```

**Admission.** Let `d_p` be the number of retained objects delivered
since predicate `p` activated its merge. At a refill, limit the payload
to `min(d_p, 65536, floor(free_bytes/8))` labels. Two equally sized
u32 planes must coexist during reconstruction. Release the second
before callbacks and release the first once its last group has been
served. Runs smaller than 64 labels stay scalar. A flat residual matrix
can price the largest fitting prefix exactly by rank at the allowed
edge boundary. For a projection try a consecutive interval, halving
its group count on refusal. Price it recursively without decoding
labels. Before pricing the left child reserve one edge per active
right row. Nonempty child packets have at least one edge each, so
this pruning cannot reject an interval that fits. Recursion at a leaf
counts either its rows or its low-suffix interval. The admitted length
is exact. Halving need not find the largest admissible prefix.

**Prefix guarantee.** At every stop, let `D` count retained callbacks
inside activated cursors, `L` count retained labels decoded into
packet planes and `C` count those packet labels actually delivered.
Then `L − C ≤ D` and `L ≤ 2D` in credit mode. Every predicate
has at most one unfinished packet. All earlier packets have been
fully consumed. The unfinished packet for `p` contains at most the
value of `d_p` at its refill, hence at most its current value. Sum
over predicates and use `C ≤ D`. This holds even if a lower direct
head stops the caller before a prepared retained object is sent.
A grant refusal invokes the exact row method before any output from
that row. By A64's packet invariant and A65's merge invariant, neither
activation nor refusal requires a replayed full triple.

This guarantee concerns speculative retained labels. It does not
bound rank inspections, writes at successive levels, signed support
lookahead, speculative moved-column heads or elapsed time. Rejected
mass probes and narrow prefixes can cost more than scalar access.
Each planning read and temporary label write is charged. The trace
reports plans, planning reads, windows, loaded labels, consumed packet
labels, total retained callbacks, largest packet and denied grants.
Bit 31 in the scratch code marks the start of one retained row and
does not constrain external RDF IDs.

The underlying [compact binary relation operations](https://barbay.cl/Publications/2013-IC-CompactBinaryRelationRepresentationsWithRichFunctionality-BarbayClaudeNavarro.pdf)
and [vectorized batch processing](https://db.cs.cmu.edu/papers/2021/ngom-damon2021.pdf)
are established techniques. The candidate contribution here is
a measurable prefix guarantee across interleaved PS streams whose
retained callbacks can be preempted by direct columns. This is no
claim of first priority for batching, rank or priority queues.

**Results.** The [A67 ledger](../bench/vldb/unified/succinct/results/credit-a67/)
contains 198 independent checks on the two real training graphs and
four synthetic inputs. All three modes use A65 `frontier` and A66
`staged`. Replaying with the input tapes recomputes each reference by
canonical sorting, including the last predicate's complete PSO answer.
A complete scan must finish with `L = C`. Every credit stop satisfies
the prefix guarantee. No call exceeds the grant.

| SPO graph | Rows | Off, bytes | Fixed, bytes | Credit, bytes | Credit planning reads | Credit window labels |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 46,205,128 | 17,071,016 | 19,223,200 | 39,592 | 67,327 |
| Citations | 352,807 | 173,318,344 | 31,437,616 | 33,633,416 | 615,808 | 306,775 |
| Pure | 16,981 | 5,022,208 | 21,392,248 | 8,252,104 | 3,830,896 | 1,088 |
| Holes | 50,832 | 24,538,336 | 23,617,216 | 23,994,400 | 7,056,384 | 12,386 |
| Shared | 23,598 | 10,066,728 | 10,819,656 | 51,129,064 | 41,173,360 | 192 |
| Burst | 87,180 | 24,689,576 | 2,743,275,312 | 29,455,920 | 7,542,368 | 1,534 |

For 31 ontology rows the fixed control decodes 62,745 unused packet
labels and reads 1,838,584 B. Credit decodes zero unused labels and
reads 26,176 B, compared with 26,136 B without packets. At 16,384
ontology results, credit decodes 4,459 unused labels and reads
4,696,536 B compared with 9,886,776 B without packets. On citations
the corresponding costs are 4,538 unused labels and 3,407,488 B
compared with 8,374,584 B.

Two failures of the cost model are material. For shared supports,
3,082 planning calls produced two useful windows. A short remaining
support can pay for its own mass repeatedly before each scalar row.
For burst, one row has over 80,000 retained edges. The fixed operator
repeatedly prices a huge subtree, spends 2,721,571,824 B on planning
alone and increases total reads over 111-fold. Credit still regresses
on both graphs. The prefix theorem is consistent with both failures.
An independent bound on planning work is necessary. No setting is
promoted on these observations.

```sh
python3 -B credit_check.py
python3 -B credit_check.py --data "$DATA" --builder "$OUT/build" \
  --driver "$OUT/probe" --output "$OUT/retained"
```

## A68 · Bounding the cost of deciding to batch

Two opt-in controls isolate the A67 failure modes. With
`TL_SUCCINCT_FRONTIER_WINDOW=cached`, remember the end of a short
successfully priced interval. If it contains fewer than 64 labels,
read those groups individually. This replaces repeated pricing with
one observation and keeps the A67 credit rule. It can delay a later
batch that would have fit after credit grew. `ranked` additionally
limits planning bytes using an explicit lower bound on the scalar
traversal. Neither adds persistent storage.

```text
A67  row -> insufficient packet -> scalar -> retry at next row
A68  row -> short packet certificate -> scalar until certificate end
         -> no outstanding certificate -> bounded rank and cut probes
                                            -> packet or scalar
```

**Planning bound.** A retained object's ordinary path uses `b` low
matrix layers, including all object bits in a flat residual. At each
layer `Bits::forward` inspects a payload word and a sample, hence
at least 16 nominal bytes. A fully projected tree gives `b = 0` and
earns no credit from this argument. For `d_p` observed retained
objects of a predicate, allow `16·b·d_p / 4` cumulative planning bytes.
Debit successful and rejected probes, including retry work. Resets
at later predicates also reset the local output count. Thus aggregate
planning reads stay below one quarter of the compulsory scalar suffix
reads on the same delivered positions. The charge concerns planning
alone. It excludes packet reconstruction, cached labels,
queue setup, logical support conversion and allocator overhead.

The probe guard permits a new structural read group only with at
least 512 bytes unspent. Under the existing u32 edge bound, a rank
reads at most three words. A ternary cut uses at most two ranks,
so four child boundaries cost at most 192 bytes. Packed select has
at most `2²³` directory samples. It reads at most two guessed samples,
23 binary-search samples, one extra first sample and two neighboring
payload words. Two selects and an owner rank therefore need at
most `(2·28 + 3)·8 = 472` bytes. These bounds cover both a terminal
pair of cuts and the flat packet estimate. The guard is checked
before descending into another priced child. Tests vary the initial
counter, available bytes on either side of the guard, projection
height, grant, interruption point, and an oversized star. Changing
the rank or select implementation requires revisiting this bound.

**Structural counterexample.** The [A68 panel](../bench/vldb/unified/succinct/results/credit-a68/)
reuses all 66 A67 queries. It requires the old off and credit
work traces, the input, image and answer digests, and the new
planning bound. Extra cursor state adds 16 bytes per allocated
slot on this host. All 264 comparisons passed. Complete SPO
nominal bytes are shown below.

| Graph | Off | Credit | Cached | Ranked | Ranked planning | Scalar suffix floor |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 46,205,128 | 19,223,200 | 19,405,208 | 19,405,208 | 15,152 | 15,168,608 |
| Citations | 173,318,344 | 33,633,416 | 33,499,384 | 183,137,800 | 9,819,400 | 39,280,000 |
| Pure | 5,022,208 | 8,252,104 | 4,992,600 | 5,022,208 | 0 | 0 |
| Holes | 24,538,336 | 23,994,400 | 23,994,400 | 24,538,336 | 0 | 0 |
| Shared | 10,066,728 | 51,129,064 | 11,800,232 | 10,066,728 | 0 | 0 |
| Burst | 24,689,576 | 29,455,920 | 23,129,656 | 24,689,576 | 0 | 0 |

Short certificates remove 3,011 of the shared fixture's 3,082
pricing calls. For burst, planning reads fall from 7,542,368 B to
1,216,104 B. Fully projected inputs earn zero from the low-suffix
argument. Ranked therefore performs no packet reads on all four
synthetic controls. On citations, repeated admission attempts use
9,819,400 of 9,820,000 permissible planning bytes and reconstruct
zero packets. The 24,910 attempts keep spending the newly earned
credit without saving enough for the next successful estimate.
Reads rise 5.67% against off. A hard planning cap alone fails
to retain the real gains.

```sh
python3 -B credit_check.py --panel a68
python3 -B credit_check.py --panel a68 --data "$DATA" --builder "$OUT/build" \
  --driver "$OUT/probe" --output "$OUT/ranked"
```

## A69 · A deterministic bound on all speculative reads

On the same detached image, compare two prefix readers with
`TL_SUCCINCT_CONTINUATION=frontier` and
`TL_SUCCINCT_FRONTIER_SOURCE=staged`. The control sets
`TL_SUCCINCT_FRONTIER_WINDOW=off`. The `prepaid` and `refund`
readers both limit speculation to a fraction of the compulsory
scalar suffix reads earned by actual output. The second also
recovers credit on delivery of a decoded label. All remain opt-in.
The file and query result are unchanged.

```text
A68   spend up to one quarter of scalar suffix floor on price probes
      -> decode without a byte reservation -> serve packet

A69   reserve all future head growth before admitting windows
      -> debit actual planning, including failures and support cuts
      -> quote a complete reconstruction -> admit only if covered
      -> debit actual reconstruction -> merge and serve
      -> refund only delivered packet labels (refund arm)
```

**Domain and comparison.** The program applies to lane-free
detached layouts with a flat or projected retained component,
at most 2³²−1 edges and at most 2³¹ object symbols. A predicate
scan reuses a single slot. A subject scan requires at most 65,536
predicate slots. Both paths use the same grant and the same source
and translation policy. The guarantee concerns `Work.read_bytes`,
the nominal bytes charged for immutable index accesses. It places
no bound on elapsed time, heap traffic, temporary-array touches,
OS reads or CPU cycles. It compares to the matching scalar
continuation, which can be slower than other query algorithms.

**Protecting the comparison.** For `s` slots and `k` moved columns,
each admitted allocation for speculative paths must leave
`16·(s+1)·k` bytes free. This covers one 16-byte head per column
per slot and an extra array during growth. Insufficient space
disables the speculative path without changing head admission.
Thus the heap, support and source work do not increase. Converting
the end of a logical interval to a retained boundary is charged
as planning. It waits for 64 retained deliveries and a nonempty
low suffix, sufficient to cover the 256-byte maximum of a dense
rank or 32 packed omission probes. A lower direct object can
stop the sink before delivery of a waiting retained label. It
earns that label no credit. A delivered retained label earns
credit even when its callback asks to stop.

**Pricing a packet.** A projection walk that succeeds in pricing
the packet uses the same child cuts and terminal delimiter selects
as gathering it. Reserve this measured work again, plus a merge
allowance for each projection node with two nonempty children.
Per 64 intersecting groups, the `Both`, `Choice`, `Branch` and
`Ternary` cases require at most 0, 16, 32 and 56 bytes respectively.
A flat interval prices both cuts and can include an extra owner
rank. A68's guard applies at every planning step.

For a low matrix slice containing `n` labels and `b` layers the
additional allowance in bytes is

```text
8·(1+ceil(n/64)) + Σ[0≤d<b] min(24n, 192·2^d + floor(n/8)).
```

The first term covers intersecting marker words. At depth `d`
there are at most `2^d` active nodes, including a virtual
continuation of each small scalar tail. A node of size at most
eight spends at most 24 bytes per item per layer, hence at most
192. Larger nodes use at most two ranks of 24 bytes each plus
overlapping payload words, at most `16 + floor(n_node/8)` bytes.
These costs are bounded by both summands inside the minimum,
after summing across the disjoint node positions. Fully projected
leaves can omit the marker reads. Arity, rank sample layout
or decoder changes require repricing these bounds.

**Theorem.** At every interruption and at completion, let `R₀`
denote scalar continuation reads. For each active predicate
epoch `p` let `d_p` count delivered retained labels and `c_p`
count the subset delivered from packets. Set `β=16b`,
`F=Σβd_p` and `W=Σβc_p`. Every scalar route must inspect the
payload word and rank sample at each low layer, so `F≤R₀`.
The guard debits all price attempts and actual reconstruction,
including labels left unused. A packet must fit before its
reconstruction starts. Remaining balances stay nonnegative
and resets discard credit. Summing the balances gives
`spent ≤ F/4 + W` in the refund arm and `spent ≤ F/4` in
the prepaid arm. Only the unbatched part of scalar work remains,
and every delivered packet label skips at least `β` scalar
reads. Therefore

```text
R ≤ R₀ − W + spent ≤ R₀ + F/4 ≤ 1.25 R₀.
```

No probabilistic assumption about future consumption is needed.
The ratio is a uniform baseline guarantee for this instrumented
algorithm. Related concerns include protecting an online baseline
in [Conservative Bandits](https://proceedings.mlr.press/v48/wu16.html)
and limited exploration during joins in
[SkinnerDB](https://www.vldb.org/pvldb/vol11/p2074-trummer.pdf).
The specific mechanism here prices compressed packet inversion
from measured projection cuts and per-layer bounds. No priority
claim follows from these comparisons.

**Experiment.** The [A69 ledger](../bench/vldb/unified/succinct/results/credit-a69/)
checks 330 traces across the original six A67 inputs. Among
132 guarded comparisons to off, 20 use fewer nominal bytes,
12 use more and 100 tie. The largest increase is from 502,456
to 510,904 bytes on citations at SPO 1,024. On the four fully
projected synthetic fixtures, the guarded arms never activate
and match the scalar read count, including burst. Full SPO
results are below. The last four columns describe refund alone.

| Graph | Off | Prepaid | Refund | Plan | Decode | Decode bound | Credit recovered |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 46,205,128 | 39,607,384 | 21,362,664 | 18,512 | 4,694,128 | 9,459,174 | 14,244,384 |
| Citations | 173,318,344 | 129,964,136 | 58,307,792 | 1,119,136 | 12,948,776 | 23,417,602 | 34,143,616 |

Refund decodes 63,591 and 266,747 labels, with peak tracked
temporary storage of 129,748 and 371,772 bytes respectively.
It preserves fewer of the full-scan savings than unguarded
A68 cached, especially on citations. Cost underestimation is
tested over both flat and mixed projections, small and high
degrees, irregular starts, 1 to 31-bit domains and partial
consumption. Cardinality and density hints influence how large
an interval to ask for, never admission safety.

```sh
python3 -B credit_check.py --panel a69
python3 -B credit_check.py --panel a69 --data "$DATA" --builder "$OUT/build" \
  --driver "$OUT/probe" --output "$OUT/prepaid"
```

## A70 · Prefix comparison on a single unsigned image

A60's flat and projected unsigned images can use the A69 bound
directly. Opt in with `TL_SUCCINCT_CONTINUATION=root`,
`TL_SUCCINCT_FRONTIER_SOURCE=scalar|stream` and
`TL_SUCCINCT_FRONTIER_WINDOW=off|prepaid|refund`. No new
bits are serialized. Signed programs, detached or terminal
encodings, non-source orders, and ineligible query shapes retain
their old dispatch. Ordinary SPO and PSO ranges and one-key
PSO prefixes are eligible. The benchmark's explicit probe
returns a refusal for unsupported shapes.

```text
Unsigned object bands       A63 whole sweep
                            or ordinary row-at-a-time

A70 optional scan           ordinary or streaming SP/PS navigation
                              -> first 64 deliveries without windows
                              -> isolated lazy predicate pages
                              -> A69 packet certificate
                              -> ordered u64 translation and checked sink
```

The scalar source obtains subject ownership by ordinary
select and rank. The streaming source visits SP ordinals in
order for SPO, retaining the previous subject word. For PSO
it carries one inverse selector per predicate-matrix layer
plus that owner word. A changed polarity, backward jump
or large gap anchors an ordinary select. Both sources preserve
the same increasing PS ordinal subsequence for every predicate.
The `off` window setting isolates these navigation changes.
Source choice itself carries no 1.25× guarantee across sources.

A prefix ending within the first 64 deliveries uses no dynamic
directory storage. At the next group, slots are allocated only
on reached pages of 64 predicates. A denied page remains on
the scalar route. PSO reuses one slot and discards its credit
at every predicate transition. The initial deliveries earn no
credit. Fully projected roots bypass the directory since `b=0`.
The object width, edge bound and SPO slot cap are unchanged
from A69. When a predicate's first credit can pay 608 bytes
and 64 locally tracked labels have been delivered, acquire
its exclusive PS boundary. In SPO this costs at most 28 packed
select words and 16 three-word ranks, hence `8·(28+3·16)` bytes.
In PSO the source already has the endpoint. Charge actual
bytes to the same planning balance. All further speculation
uses the A69 rule without a moved-column queue. Thus the
prefix theorem holds relative to `off` with the same source,
including queries with no room for even the first page.

### Reproduce the independent comparator

Build from the repository root. No Cargo dependencies are needed.
The process clock binding in the standalone driver targets
64-bit Linux or macOS. Use the same root image across all
arms and an independently ordered reference. The default
`proof` run takes no timing samples. `measure` records process
CPU and wall time for loading, reading the oracle, each visit
and the comparator overall. It rotates arm order per limit
then immediately mirrors it and requires identical logical
work. Repeated probes reuse the open image. They do not model
cold storage latency.

```sh
src=bench/vldb/unified/succinct/prefix_compare.rs
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' "$src" -o "$OUT/prefix-compare"
rustc +1.100.0 --edition=2021 -Dwarnings --test -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' "$src" -o "$OUT/prefix-tests"
"$OUT/prefix-tests" --test-threads=1
"$OUT/prefix-compare" spo "$IMAGE" "$N" "$GRANT_BYTES" '*' \
  1,31,64,1024,16384,65536 full proof <"$SPO"
"$OUT/prefix-compare" pso "$IMAGE" "$N" "$GRANT_BYTES" "$P" \
  1,31,64,1024,16384 page measure <"$PSO_P_PAGE"
```

`N` is the distinct triple count of the entire image. The
calculator checks it against the restored relation and accounts
for all serialized bytes. The standard input consists of exactly
24 bytes per key in **physical** u64 little-endian field order.
For `spo` this means S,P,O and for `pso` it means P,S,O.
The scope `'*'` selects all predicates. A decimal u64 predicate
is supported in PSO. Use one to 64 strictly increasing limits in
1 through 1,048,576. The full mode drains all `N` keys, verifies
strict ordering, EOF, and scope cardinality, and retains only
the requested prefix. A short scope must exhaust the query.
The page mode accepts exactly the largest limit of in-scope
keys followed by EOF. Establish page provenance separately by
capturing the first matching keys of an independent ordered
producer, recording its revision, exit status, and file digest.
Page validation cannot establish completeness of the suffix.
A prefix mismatch, duplicate, length error, changed counter
under reversed arm order, or accounting violation fails the run.
Require a successful exit and final `verified` record.

The admitted grant reserves image length plus one MiB for
opening, one MiB for feed buffering, one MiB of driver allowance
and 32 bytes per retained reference position, including the
independent predicate census. The rest is the window ceiling.
The driver rejects optional live or routing structures outside
this accounting. Process RSS and address-space caps remain
separate external measurements. The verified record reports
physical input bytes separately from total nominal index reads
summed over all visits. Sink equality checks are inside the
per-visit measurement. The oracle read, census and serialization
are outside it. The clock covers the comparator process and
excludes any independent upstream producer.

### A70 pilot evidence

The [raw ledger](../bench/vldb/unified/succinct/results/root-a70/)
uses comparator and streaming construction sources at
`ad406b6952b7a02d88385ac955f0266ee8b5a662`. The 64 MiB
controls are two original training inputs plus four A69 adversarial
inputs. Each image was built from POS and SPO. A separate physical
oracle was sorted in Python. Every run in this panel used proof
mode. Full references include 118 unique graph, order, scope and
limit combinations, tested in six arms each. Another 540 checks
use exact short reference pages, giving 1,248 comparisons.

| Graph | Order | Scalar off | Stream off | Scalar refund | Stream refund |
|---|---|---:|---:|---:|---:|
| Ontology | SPO | 45,782,800 | 41,155,472 | 19,103,600 | 14,476,272 |
| Ontology | PSO | 46,669,960 | 38,359,360 | 19,981,904 | 11,671,304 |
| Citations | SPO | 189,608,392 | 189,608,392 | 55,809,464 | 55,809,464 |
| Citations | PSO | 190,106,312 | 189,608,392 | 56,307,384 | 55,809,464 |

Numbers are nominal index bytes for exhausting the whole scope.
On the 118 full-reference limits, stream with refund has
101 lower, 11 higher and 6 identical observations relative to
scalar off. The largest increase is 600 to 648 bytes on the first
PSO row in pure. Within a source, the largest guarded increase
is 550,240 to 561,616 bytes for citations SPO at 1,024. Fully
projected synthetic inputs again buy no windows. An early page
can expose the cost of anchoring a selector even when a whole
PSO sweep is cheaper.

The initial audit made a further mistake, preserved in the
[incident](../bench/vldb/unified/succinct/results/root-a70/audit-incident.json).
It required identical nominal reads for a callback that stops on
the final key and a callback that asks the source to prove the
scope exhausted. For pure's last predicate the page stopped at
640 keys and 404,864 bytes. Proving exhaustion cost 405,096 bytes.
Projection may still inspect an empty sibling after the last hit.
The repaired audit requires exact counter equality before the
scope boundary. At the boundary it permits the page to omit
reads, checking all other work fields exactly. Among 540
comparisons, 18 boundary cases omit up to 264 bytes. The first
three graph ledgers replay byte-for-byte. Their hashes and the
failed check are retained.

```sh
cd bench/vldb/unified/succinct
python3 -B root_check.py
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  stream.rs -o "$OUT/stream"
python3 -B root_check.py --data "$DATA" --builder "$OUT/stream" \
  --driver "$OUT/prefix-compare" --output "$OUT/a70"
```

## A71 · Prefix dominance through a monotone source cursor

The A70 streaming source can pay more than scalar navigation on a
short page. Some first probes load the selected payload word twice.
A new opt-in `TL_SUCCINCT_FRONTIER_SOURCE=rank` on the unsigned
`root` path retains bits already bought by a scalar operation.
It makes the read guarantee relative to scalar source and
scalar object lookup together. This is a nominal immutable-index
traffic result. Dynamic packet storage, CPU and controller memory
are accounted separately. A71 changes no stored bytes.

```text
SPO scalar   two cuts per subject -> predicate route -> PS row
SPO rank     reuse preceding cut -> low-prefix cursors -> same PS row
PSO scalar   PS row -> inverse selects -> subject rank
PSO rank     PS row -> retained word suffixes -> guarded owner rank
Both         PS row -> independent scalar or A69 object controller
```

**Forward direction.** A stable partition preserves the consecutive
ranks of a parent's visits to either of its children. At level `d`,
SPO navigation knows the first `d` low predicate bits. A bank
indexed by those bits modulo 16 holds the expected next physical
position, cumulative number of ones up to that position and the
unconsumed suffix of its payload word. A matching position within
the same word needs no index read. At the next word boundary
only the new payload word is read. At any other position the
operation uses the scalar forward rank directly and replaces
the cell. The initial position zero has known rank zero.
Cells belong to a single matrix layer. A matching position
uniquely determines the required state even after a collision.

For the first five layers there are at most 16 distinct low
prefixes per layer. Consequently each visited prefix visits a
contiguous interval without collisions. With `g` consecutive
source groups and `b ≤ 5` layers, predicate navigation costs
at most `8bg/64 + 32·(2^b−1)` nominal bytes. Each prefix
starts with at most a 24-byte rank and needs at most the
length divided by 64 plus one additional word. Later layers
can lose this stronger bound to collisions. They retain the
pointwise scalar bound. The bank reserves 256 cells of 16 bytes
on the query stack. Subject cuts reuse the preceding end when
there is one. The final subject cut is never bought in advance.

**Inverse direction.** The ordinary select returns its final
word along with the hit. The cursor saves its unused suffix.
A hit of the same polarity with a rank known to be present
in the suffix needs no extra word. A polarity switch, backward
jump or unrepresented rank goes back to the ordinary select
without sampling the next word. The same rule handles subject
cuts. PSO's owner rank can reuse the current subject word or
carry its population to the next word. A terminal rank or
exact word boundary uses ordinary rank, since it can cost less
than fetching the payload. The 32 inverse selectors occupy
1,024 bytes on this 64-bit target. Both cursor arrays fit the
existing fixed stack allowance.

**Guarantee.** Denote scalar/off traffic by `R₀`. Every new
source request either uses part of an already read word,
performs at most its ordinary rank or select, or omits a
redundant cut. All group ordinals and externally visible
IDs agree. For any interruption, source traffic cannot exceed
that of the corresponding scalar source request sequence.
Packet grants and retained label credit are independent of
source choice. Thus rank/off costs at most `R₀`, and rank
with either guarded packet policy costs at most `1.25 R₀`.
The proof applies separately to each fixed image. It gives
no bound across changes to the physical rank directory.

The underlying stable-partition technique is established in
[the wavelet matrix](https://www.sciencedirect.com/science/article/pii/S0306437914000945).
The experiment isolates the interaction of bounded cursor reuse,
strict interruption and speculative reconstruction for the two
RDF source orders. The comparator adds three arms when compiled
with `--cfg 'feature="rank_trace"'` alongside the A70 flags.
The A70 six-arm build remains available independently.

### A71 replay and the cost of refusing extra probes

The [A71 pilot](../bench/vldb/unified/succinct/results/root-a71/)
uses the A70 images and `a6bd208a0108f093dfa2239cfe6295a40c83c890`
comparator. Its independent Python auditor requires the original
1,248 A70 work records unchanged, apart from position in the
rotated schedule. It adds 624 checks of the rank source.
The original A70 audit incident references the checker text at
`40f0e12d33b628f775cf7bb9411bac35df65276e`.

Across 118 full-reference limits, rank/off uses fewer nominal
bytes than scalar/off in 111 cases and ties in seven. For the
pure fixture's first PSO row, costs are 600 bytes for scalar/off,
648 for stream/off and 592 for rank/off. With refund, rank
wins in 111 cases, ties in four and loses in three against
scalar/off. The three losses reach 2.07% on citations at
1,024 positions.

The broader comparison is mixed. Against A70 stream/refund,
rank/refund wins 54, loses 43 and ties 21. On ontology the
full SPO sweep falls from 14,476,272 to 11,436,584 bytes, while
the full PSO sweep rises from 11,671,304 to 11,957,880.
For the last ontology predicate's 2,820 hits it rises from
877,744 to 944,352 bytes. The pointwise rule sacrifices cheap
successful probes beyond the current word. No CPU or deployment
recommendation follows from this structural test.

```sh
cd bench/vldb/unified/succinct
python3 -B root_check.py --panel a71
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' --cfg 'feature="rank_trace"' \
  prefix_compare.rs -o "$OUT/rank-compare"
python3 -B root_check.py --panel a71 --data "$DATA" --builder "$OUT/stream" \
  --driver "$OUT/rank-compare" --output "$OUT/a71"
```

## A72 selective sampling on the source relation

The previous two probes fix the source workload more tightly than
a random-rank benchmark. Only source samples change in this
experiment. The object matrix, role maps and payload bits stay
unchanged. The reader still supports all six RDF orders.

```text
A71   SP boundaries and predicate layers -> 512-bit rank samples
A72   same bits -> source mask -> 512-bit samples on unselected layers
                                -> 2,048-bit samples on selected layers
Both  source navigation -> same PS row -> unchanged object matrix
```

The layout uses the superblocks of
[Zhou, Andersen and Kaminsky's Poppy](https://www.cs.cmu.edu/~dongz/papers/poppy.pdf).
The design question here is which navigation directories can afford
lower sample density under interruption and how to price the extra
probes. Poppy and stable wavelet routing are established techniques.

Set `TL_SUCCINCT_RANK` at **construction**. Both the index builder
and A60 stream writer recognize the following arms on ordinary
unsigned and projected relations with no forest, terminals or
quotients. Other constructions retain their existing layouts.

| Value | Selected vectors of length `m` (distinct SP groups) |
|---|---|
| `off`, absent or unknown | None |
| `subject` | SP subject boundaries only |
| `front5` | First five low-first predicate layers, or all if fewer |
| `predicate` | Every predicate layer |
| `support` | Boundaries and every predicate layer |

For `m ≤ 2³²−1` and predicate width `b ≤ 32`, the reader can
identify any subset via a little-endian word. Bit zero selects
the boundaries and bit `d+1` selects predicate layer `d`.
If the requested mask has `k` bits set, the exact savings in bytes
after adding that word are

```text
8 k (ceil(m / 512) − ceil(m / 2048)) − 8.
```

Only strictly positive savings are accepted. Otherwise the writer
retains the original bytes. On admission `TLSUCC19` and the mask
replace `TLSUCC03`. An outer `TLSUCC13` header still means projection.
The dense directory has one 64-bit sample per 512 bits. The new one
uses one word per 2,048 bits. Its high 32 bits hold the population
strictly before the region. Fields starting at bits 0, 10 and 20
store the populations of the first three 512-bit lanes, with the
last lane implicit. Partial tails have zero padding and bits 30–31
are zero. The reader recomputes every sample from payload words,
rejecting invalid headers, masks, padding, populations, checksums,
lengths, over-budget stream reads and trailing bytes. This detects
accidental corruption within the existing trusted-image model.
Earlier readers reject the new magic.

**Correctness and work.** Successive dense prefixes give the exact
lane populations by subtraction. The build overwrites already
consumed samples with their packed result. A rank adds the global
prefix, completed lanes, up to seven local words and a partial word.
A select locates the predecessor sample with at most two linear-guess
checks followed by at most 21 binary-search steps, one possible
initial sample read and up to eight payload words. For zeros use
the complementary lane populations. The wanted occurrence lies in
the true data, so a padded final lane cannot move it into a later
lane. This gives the same rank and select as dense sampling.
It also bounds a rank by 72 bytes and a select by 256 bytes.

A70's SPO end allowance of 608 bytes increases by 32 if boundaries
are sparse and 48 per sparse predicate layer, to at most 1,408 bytes
for the 16-layer SPO limit. PSO already has the cut. No object
suffix changes, so the A69–71 credit proofs apply to each fixed
image with those revised allowances. In the A71 forward bound
the term `32·(2^b−1)` can rise to `80·(2^b−1)` for `b ≤ 5`.
No pointwise guarantee relates two different images.

Build-time truncation retains the old allocation. The A60 array
bound remains unchanged. Reopening reads the compact directory
directly. Each in-memory bit vector now carries a flag, covered by
the stream metadata allowance. Serialized savings imply neither
a matching RSS reduction nor a CPU improvement.

**Conditional ceiling.** At the A63 census bounds of 825,288,511
groups and fourteen predicate layers there would be 1,611,892 dense
or 402,973 compact samples per vector. The distances between
the corresponding image ceilings are 9,671,344 bytes for subject,
48,356,752 for front5, 135,398,920 for predicate and 145,070,272
for support. For support, the minimum of the original size and
the fully compact size plus the mask is nondecreasing in both
group count and layer count. The resulting complete image ceiling
is 8,812,184,568 bytes, or 11,898,361,990 bytes including the same
lexical dictionary and manifest allowance as A63. These are upper
bounds. The actual savings depend on the observed dimensions.

### A72 directory and interruption controls

The [A72 ledgers](../bench/vldb/unified/succinct/results/sparse-a72/)
use source `3341c408b67f340d9cfcafc45e6d45342b53b5be`. The Python
checker reconstructs the selected directories from unmodified
payload words, copies every unaffected region of the dense image,
recomputes its successor checksum and compares all emitted bytes.
Rust then reopens the emitted image. The independent SPO and PSO
feeds cover whole orders and the last fixed PSO predicate, with
early prefixes and full exhaustion in every scope. Each visit
record uses the immediately preceding `columns` list. All
six A71 controls have identical dense images and complete-feed
work records. The seventh fixture exercises fourteen predicate
layers, 8,604 subjects, 8,604 predicates and 86,019 singleton
SP groups. Its shape is synthetic.

| Graph | Dense image B | Support B | Dense rank/refund SPO B | Support SPO B | Dense PSO B | Support PSO B |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 192,968 | 190,576 | 11,436,584 | 11,436,968 | 11,957,880 | 12,007,792 |
| Citations | 598,960 | 598,680 | 55,809,464 | 55,809,464 | 55,809,464 | 55,809,464 |
| Pure | 52,088 | 51,712 | 11,202,072 | 11,336,728 | 11,409,968 | 11,575,640 |
| Holes | 209,208 | 207,616 | 48,657,864 | 49,397,120 | 49,672,968 | 50,515,016 |
| Shared | 96,296 | 95,536 | 19,988,968 | 20,323,288 | 20,457,200 | 20,893,296 |
| Burst | 540,992 | 540,952 | 26,348,992 | 26,349,304 | 26,382,080 | 26,383,296 |
| Wide | 499,424 | 484,312 | 128,693,256 | 142,037,616 | 160,511,304 | 168,839,592 |

The four scan columns are nominal immutable reads for complete
scans. The two image columns charge framing and all directories.
The 6,210 ordered visits include 138 reference limits times nine
query arms times five build policies. Identical masks are retained
as duplicate controls. For example citations has one predicate
and no predicate layers. These observations share prefixes and
images, so they are dependent.

For rank/refund, subject wins in six limits, ties in 69 and loses
in 63 against dense. Front5 and predicate each win in nine,
tie in 33 and lose in 96. Support wins in thirteen, ties in 25
and loses in 100. The wide first PSO row rises by 35% from 960
to 1,296 bytes. Front5 keeps wide full SPO within 560 bytes of
dense while saving 5,032 bytes, yet its pure first PSO row still
rises from 592 to 720 bytes. Repeated sparse inverse lookups
can erase forward gains and cheap short-page reads. These
structural controls alone do not justify a default change.

```sh
cd bench/vldb/unified/succinct
python3 -B -m unittest test_sparse_check.py
python3 -B sparse_check.py
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  stream.rs -o "$OUT/stream"
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' --cfg 'feature="rank_trace"' \
  prefix_compare.rs -o "$OUT/rank-compare"
python3 -B sparse_check.py --data "$DATA" --builder "$OUT/stream" \
  --driver "$OUT/rank-compare" --output "$OUT/a72"
```

## A73 constructing the object alphabet without a full comparison sort

The POS pass retains one object occurrence per distinct PO pair.
Let `D` be the number of such labels, `K` the object alphabet size
and `N` the distinct triple count. Thus `K ≤ D ≤ N`. The A60
inventory sorted and deduplicated these `D` labels even on a
single-predicate tape. A73 changes only their preparation.
The SPO scatter, role encodings, projected object choice, rank
policy and image checks remain independent.

```text
A60   POS -> per-predicate distinct object runs -> sort all -> unique
A73   POS -> same runs -> compare run boundaries
                     |-> strict -> already unique
                     |-> ordered ties -> adjacent deduplication
                     |-> inversion -> bounded tag windows -> bitset labels
                                      |-> uncovered labels -> sort and unique
                                      |-> reverse merge into original array
Both  same ascending object alphabet -> checked SPO scatter -> same image
```

`TL_SUCCINCT_INVENTORY` chooses a construction ablation in the
two-tape writer. Omitting it or passing an unknown value keeps
the original sort and receipt. The following explicit policies
include a POS-phase `inventory` record in the stream CLI.

| Policy | Decision |
|---|---|
| `sort` | Sort and deduplicate all PO labels |
| `ordered` | Elide the sort on globally ordered labels |
| `bitmap` | Also admit a complete bounded cover on inversions |
| `mixed` | If the complete cover fails, admit affordable individual tags |

Within each predicate the retained labels strictly increase because
the input reader validates POS order and removes repeated triples.
A test at each run boundary suffices to detect global strict order,
equality without decrease, or a genuine inversion. Only the last
case calls for the cover on an enabled policy.

For each high nibble `t` of an opaque 64-bit object ID, compute the
minimum, maximum and number `Dₜ` of retained labels. The bitmap for
an occupied tag needs `Wₜ = 1 + floor((maxₜ−minₜ)/64)` words.
The tag split bounds every span by `2^60` and the aggregate word
count by `2^58` even with endpoints zero and `u64::MAX`. Allocate
all windows when `ΣWₜ ≤ floor(3D/4)`. In mixed mode, if that
test fails, take each tag satisfying `Wₜ ≤ floor(3Dₜ/4)`. A failed
reservation or empty selection keeps the entire sort. These checks
use bounded word counts before any bitmap allocation.

**Invariant.** Compact the uncovered labels into the original array,
marking covered entries and counting newly set bits. Sort and
deduplicate the residual. Its distinct length plus the number of
occupied bits is exactly `K` and cannot exceed the original capacity.
Fill the array backwards in descending tag order. Each selected tag
enumerates occupied words and set bits from high to low. For every
other tag copy its residual slice with overlap permitted. Initially
the write cursor exceeds the read cursor by the number of marked
IDs. Each mark consumes one of that difference and a residual copy
changes both cursors equally. Therefore the procedure cannot overwrite
an unconsumed ID. It ends at zero and yields every label once in
ascending order. Consequently the remainder of the build sees
exactly the old ranks and emits bit-identical bytes under either
A72 sampling profile.

**Work and space.** With `R` uncovered labels and `W` allocated
words, the inventory after the input scan costs
`O(D + W + R log(1+R))`. A complete admitted cover costs linear
work, though random marks can be slower than a sort on tiny inputs.
The fully sparse case pays the profile pass plus the old sort.
The unselected labels use the original array. The only added
length-dependent reservation has `8W ≤ 6D` bytes. The input chunk
of 393,216 bytes has already been dropped before this reservation.
The POS vector capacity charge on a 64-bit target is

```text
8N + 16 min(N, 32768) + max(393216, 8W).
```

This fits the original first phase of A60. At the WD2 row bound
even the maximum admitted temporary bitmap of 7,521,406,784 bytes
gives a POS-phase array peak of 17,550,473,456 bytes, below the
unchanged 19,179,741,644-byte overall planning ceiling. The receipt
counts vector capacities, includes the two predicate arrays and
separates the bitmap request before admission from its actual charge.
Fixed metadata, allocator rounding, runtime memory, external streams,
the output buffer and page cache are separate. No new scratch files
are needed. The reserve check can handle reported allocation failure.
It cannot protect against an overcommitting operating system killing
the process when touched pages become resident. No bounded-time
or throughput gain follows merely from eliminating comparisons.

### A73 byte comparison and sparse controls

The [A73 receipts](../bench/vldb/unified/succinct/results/inventory-a73/)
use `5deedcf86fe0dd092286578a078c66d7c22bd005`. The reference
executable built each image using A72 at
`3341c408b67f340d9cfcafc45e6d45342b53b5be`. The candidate
`compare` command checked every emitted byte through EOF against
that image. The seven previous controls also matched the archived
A72 image digests. The fourteen inputs include seven more synthetic
controls with repeated triples where nonempty. Two input layouts
(physical POS and canonical triples in POS order), two rank profiles
(off and support) and five construction choices (unset plus the four
explicit settings) yield 280 matched comparisons. A Python census
from sets of PO pairs checked tag counts, actual selected spans and
prices. The table shows the mixed construction. Other settings
remain in the ledger.

| Graph | Distinct PO labels | Sent to sort | Bitmap B | Peak POS arrays B |
|---|---:|---:|---:|---:|
| Ontology | 24,252 | 0 | 4,768 | 1,489,472 |
| Citations | 23,180 | 0 | 0 | 3,739,960 |
| Pure | 4,477 | 0 | 2,384 | 800,760 |
| Holes | 17,496 | 0 | 2,384 | 1,324,160 |
| Shared | 8,382 | 0 | 2,384 | 959,568 |
| Burst | 81,724 | 0 | 11,264 | 1,614,944 |
| Wide | 86,019 | 0 | 8,192 | 1,605,656 |
| Empty | 0 | 0 | 0 | 393,216 |
| Strict | 4,112 | 0 | 0 | 491,904 |
| Adjacent | 4,112 | 0 | 0 | 491,904 |
| Sparse | 96 | 96 | 0 | 395,520 |
| Mixed | 8,206 | 14 | 1,024 | 688,128 |
| Exact | 65,540 | 0 | 393,240 | 1,441,848 |
| Overflow | 65,540 | 65,540 | 0 | 1,441,824 |

Citations skips both sort and deduplication. The sparse case
asks for `2^58` words before admission. Sorting its 96 labels
avoids a proportional allocation. In mixed, the complete cover
fails and two cheap tags leave fourteen labels to sort. The
sharpest failure is overflow. Increasing the last object ID by
48 costs one additional word, sending all 65,540 labels to sort.
The limit is a sufficient storage guard. It is discontinuous
in data spread and does not predict elapsed time.

A pre-pin validator compilation rejected the unused audit field
under `-Dwarnings`. The corrected fragmented-reader test compares
both input formats' audit records as well as their images.
The pinned source passed 201 release checks, eight combinations
of 17 feed and image checks, and twelve debug feed checks.
The exhaustive small test compares every length-zero-through-six
sequence over five extremal IDs against an ordered set. The
allocation refusal is exercised with an injected failed reservation.
No hardware performance comparison is claimed here.

```sh
cd bench/vldb/unified/succinct
python3 -B -m unittest test_inventory_check.py
python3 -B inventory_check.py
# Compile once from each source pin above and keep the executables apart.
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  stream.rs -o "$OUT/stream-$REV"
python3 -B inventory_check.py --data "$DATA" --reference "$OUT/stream-a72" \
  --builder "$OUT/stream-a73" --output "$OUT/a73"
```

## Preregistered A69 follow-up on the 10M synthetic split graph

This panel tests whether the A65–69 signed interruption controls
repair the A51 first-page regression without surrendering complete
scan efficiency. The immutable builder and query source pin is
`62423a863ad77ea7a67fdc8d74451e5c9bb33fa6`. A72 and A73 are
absent from this experiment. The generated SPO stream is the A28
10M fixture. The Python [oracle](../bench/vldb/unified/succinct/signed_packet.py)
validates strict canonical order, groups the full tape by predicate
and concatenates the stable buckets in key order. This recovers PSO
because within each fixed predicate the original triples are already
in (S,O) order. Independent folds, ordered SHA-256, distinct groups,
touched predicates and predicates with two or more reached groups
are recorded. Full SPO and PSO must also reproduce the archived A28
digests. The first 16,384 SPO rows must reproduce the A51 digest.

```text
Raw SPO -> strict Python order checks -> full SPO and strict pages
        -> stable buckets by predicate -> PSO and fixed-PSO pages
        -> pinned A47 builder -> hierarchy image -> scalar, bulk, window
        -> pinned A49 builder -> detached image -> scalar, bulk
                                                 -> ordinary, eager, frontier
                                                 -> streamed, staged
                                                 -> cached, prepaid, refund
```

The [schedule](../bench/vldb/unified/succinct/signed_scan.py)
freezes 13 arms on two byte-identified images, using the historical
64 MiB grant and counting process peak RSS separately. Cases include
strict limits of 1, 31, 1,024 and 16,384 below the scope cardinality,
complete unbound SPO and PSO, predicates 500001, 500008 and 500099
with 4M, 260k and 10k hits, and a miss. Fixed PSO uses the hierarchy
window when testing bulk dispatch. The original detached bulk path
cannot handle this order with P fixed. Legacy scalar and scalar-source
continuations stop at 16,384 rows or earlier. No full scalar sweep is
scheduled. The unchanged bulk arms cover unbound orders. Streamed
and staged source continuation add the complete and fixed scopes.

Each arm gets a proof process. Eligible arms with a valid ordered
proof then run two matched fold-only processes in complementary arm
and argument order. This gives 260 ordered proofs and at most 520
timed observations. Logical counters must equal the proof counters.
The signed heap meters sorted heads and replacements. A preliminary
checker incorrectly expected zero sorted positions and was corrected
against old A69 receipts before running this experiment. Refund
and prepaid must satisfy A69's read bound against staged/off for
every scope. All failures and skipped cells remain in the output.
A failed arm has no paired latency result. The CPU and RSS readings
cover entire query processes. Individual times cover only visits
with an already opened image. Local cache state and co-tenancy are
uncontrolled. Two passes are diagnostics, unsuitable for tail-latency
or causal performance claims.

Compile from the frozen revision with the SHA-256 dependency used
by A28 and `feature="frontier_trace"`. Run the launcher and audit
from the revision containing this protocol.

```sh
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  "$A69/main.rs" -o "$OUT/main-a69"
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' -L dependency="$DEPS" --extern sha2="$SHA2" \
  "$A69/transport_bench.rs" -o "$OUT/transport-a69"
cd bench/vldb/unified/succinct
python3 -B -m unittest test_signed_scan.py
python3 -B signed_run.py --data "$DATA" --out "$OUT/signed-a69.jsonl" \
  --builder "$OUT/main-a69" --driver "$OUT/transport-a69"
python3 -B signed_scan.py --result "$OUT/signed-a69.jsonl" --data "$DATA"
```

## A74 continuous PSO and prepaid inverse probes

A72's savings cost as much as 35% extra nominal read traffic for a
first PSO hit. Two independent changes address that failure. One
removes an ordered traversal of the predicate partition. The other
uses guaranteed avoided reads to fund short forward probes in
the inverse selectors. The family derives navigation from the
existing order of the PSO rows and adds zero stored bytes.

```text
A71  map each predicate's two endpoints
     -> inverse select per layer -> owner rank -> predicate-local object packets
A74  enumerate every PS row by its physical ordinal
     -> inverse select returns predicate and SP ordinal -> owner rank
     -> one uninterrupted object packet stream across predicate boundaries
Both scalar lookup <- insufficient credit or missed neighbor <- paid selector
```

On an unsigned flat or projected index choose
`TL_SUCCINCT_CONTINUATION=root`. The values below select
`TL_SUCCINCT_FRONTIER_SOURCE`. The object ablation remains
`TL_SUCCINCT_FRONTIER_WINDOW=off|prepaid|refund`.

| Source | Continuous PSO | Reuse funds later probes | Charge omitted first endpoint |
|---|---|---|---|
| `rank` | no | no | no |
| `ordinal` | yes | no | no |
| `probe` | no | yes | no |
| `combined` | yes | yes | no |
| `seeded` | yes | yes | yes |

**Why the ordinal walk is exact.** Stable low-bit-first partition
of the source predicate codes produces predicate order with
subject order as the tie break. The inverse wavelet walk returns
both the predicate and the original SP ordinal. The latter
determines the subject by rank. Thus for a complete PSO scope
the two endpoint maps per predicate are redundant. Iterate all
`m` physical PS rows once. The object axis has precisely these
row ordinals in the same order. An object packet can cross a
predicate boundary because its delimiter still identifies the
next logical row. No query needs to infer the next predicate
before serving the current row. The exclusive bound on a packet
is always `m`. Its cursor and budget can survive the transition
to the next predicate. The consumer can still stop at any
callback. Clipped ranges and bound predicates retain the separate
intervals and endpoints. SPO keeps a separate cursor per predicate.

**Inverse probe invariant.** Each selector keeps the remaining
matching bits from its latest inspected payload word, along with
the rank of the next occurrence. For a later query of the same
polarity use the remainder directly when it contains the hit.
Otherwise subtract the population skipped and scan a bounded
number of following words. Stop before any probe whose remaining
capacity cannot contain the requested occurrence. Polarity changes,
backward jumps and unsuccessful probes use the ordinary exact
selector, which replaces the saved state. Every skipped match
is accounted for by population and every returned ordinal is
the select of the original rank. Zero padding at the final word
cannot precede a valid occurrence. Valid requests remain in the
true bit domain.

On these images a packed scalar select reads at least one
directory sample and one payload word. Each skipped scalar
select therefore earns two words. A subsequent probe must
already have a word of credit before inspecting the next word.
Both successful and failed inspections spend credit. Deposit
only after a successful lookup. A credit counter saturates at
eight words in the existing 32-byte selector. SPO also applies
this rule to its nontrivial subject cuts. Counts at endpoints
that need no scalar select earn nothing. With `H` same-word
hits, `J` successful cross-word probes, `Q` probe words and
`I` initially funded words, every interruption satisfies

```text
Q ≤ 2(H + J) + I.
```

**Initial credit.** The first nonempty unbound PSO scope starts
at predicate code zero. Let `b` be the matrix width. After `d ≥ 1`
low bits, the all-zero prefix includes at least code zero and
excludes at least code one whenever `b ≥ 2`. Both codes occur
because the alphabet is the exact set of predicates. Hence the
first predicate's ordinary upper endpoint is strictly interior
at every layer after the first. Each such rank reads at least
one sample, including aligned positions. On the continuous walk
`seeded` can use one word per such layer before the first hit,
for `I = max(0,b−1)`. Other walks set `I=0`. This argument depends
on the canonical role alphabets and the measured scalar kernel.
A different scalar map exploiting known endpoints would require
repricing the initial credit.

**Bound.** Saved selects contribute at least `16(H+J)` bytes and
the omitted endpoint contributes at least `8I`. Thus the extra
`8Q` bytes cannot exceed avoided source reads for any prefix.
The A71 pointwise source guarantee becomes a cumulative prefix
guarantee. A single step may cost more when a funded probe fails.
Object continuation now has one contiguous scope for full PSO
but still buys every speculative read before issuing it. A69's
proof on that scope gives the same `1.25 R₀` bound against the
scalar source and scalar object traversal on the **same** image.
It gives no dominance over the A71 packet controller or over a
denser image. The source selector array and counters fit the
existing fixed stack allowance. Packet and directory allocations
remain charged separately.

Add `--cfg 'feature="ordinal_trace"'` to the A72 comparator.
The 21 arms include the original nine. The four new sources
report same-word hits, charged probes, successful probes, initial
credit, whether spans were joined and how many shared controllers
became active. `tracked_predicates` still counts reached predicates
after activation, even if only one slot carries their streams.

### A74 ordered controls and a missed-probe counterexample

The [A74 ledgers](../bench/vldb/unified/succinct/results/ordinal-a74/)
pair query source `0c5c02d82748157f15ff42c66483c5894fd77229`
with the A73 stream builder. The original dense and compact
source images reproduce A72's digests, answers and all nine
baseline work traces. Each case checks 21 policies on two images.
The initial panel contains the seven A72 fixtures, a 128-predicate
stream with only 64 objects per predicate, and a synthetic stream
with long gaps. These account for 7,266 ordered visits. Two
adversaries added after reviewing that first panel bring the
total to 8,568. The ledgers use the latest `columns` declaration
to encode each visit without repeating its field names.

Here are the complete PSO nominal reads under A72 support and
refund, holding storage constant.

| Graph | Rank | Ordinal | Probe | Combined | Seeded |
|---|---:|---:|---:|---:|---:|
| Ontology | 12,007,792 | 9,868,704 | 11,707,312 | 9,568,224 | 9,568,192 |
| Citations | 55,809,464 | 55,809,464 | 55,809,464 | 55,809,464 | 55,809,464 |
| Pure | 11,575,640 | 11,542,664 | 11,355,368 | 11,322,392 | 11,322,296 |
| Holes | 50,515,016 | 50,486,456 | 48,997,784 | 48,969,224 | 48,969,128 |
| Shared | 20,893,296 | 20,863,824 | 20,168,544 | 20,139,072 | 20,138,928 |
| Burst | 26,383,296 | 26,383,296 | 26,381,488 | 26,381,488 | 26,381,488 |
| Wide | 168,839,592 | 159,895,576 | 159,464,648 | 150,520,632 | 150,520,424 |

Across A72's 138 limits on either fixed image, seeded/refund
uses fewer bytes in 82 cases, ties in 56 and never loses to
rank/refund. The wide first PSO hit falls from 1,296 to 480 bytes.
Thirteen prepaid first-word probes all succeed. Ontology uses
17 object windows in place of 58 and covers five predicates with
one active controller. Its packet allocation peak increases
from 127,000 to 182,264 bytes. Citations has no predicate layer
and gains nothing from these choices.

Crossing between images, compact seeded/refund versus dense
rank/refund wins 68 times, ties 25 and loses 45. The first hit
of pure's final fixed predicate rises from 1,440 to 1,904 bytes,
a 32.2% penalty. Fixed scopes cannot omit the endpoint map.
The short fixture's stream writer fully projects its objects and
cannot fund any packets. The supplemental scatter fixture with
eight groups of eight objects per predicate also has zero active
windows. The targeted unit test forces the flat object encoding
to demonstrate the cross-predicate packet mechanism independently.

**Counterexample.** The supplemental late fixture has predicate
zero on all 4,097 subjects. Predicate one is present on the first
ten and the last subject. The first ten adjacent matches fund
eight probes. All eight miss. Exhausting that fixed PSO scope
increases nominal source reads from 56 to 120 bytes and total
reads from 9,384 to 9,448. The prefix bound still holds against
scalar/off. Dominance over cached rank is false. This panel records
structural counters with no CPU inference. All switches remain off
by default.

```sh
cd bench/vldb/unified/succinct
python3 -B -m unittest test_ordinal_check.py
python3 -B ordinal_check.py
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' --cfg 'feature="rank_trace"' \
  --cfg 'feature="ordinal_trace"' prefix_compare.rs -o "$OUT/ordinal"
python3 -B ordinal_check.py --data "$DATA" --builder "$OUT/stream-a73" \
  --driver "$OUT/ordinal" --output "$OUT/a74"
```

## A75 one clipped predicate level

Stable low-bit partitions have a useful property for the first matrix X.
Before the last bit, rows are grouped in numeric order by their low digits.
A gap in the code space can therefore make two long exterior regions of
the last level both predictable and stationary.

```text
A72/74   SP rows -> b stable levels, each over m rows -> PS rows
A75      SP rows -> b−1 levels over m rows -> before | center | after
                                                |      0/1       |
                                             unchanged   |    unchanged
                                                       PS rows
```

The subject starts and the entire object representation Y are unchanged.
Only the middle subarray visits the last stable partition. Its inverse
starts by testing the same two physical cuts. Thus a forward or reverse
walk needs neither a terminal permutation nor a per-label translation
table. Both the ordinary and the two-feed streaming builder support
`TL_SUCCINCT_PIVOT=first|last|adaptive`. All other values retain the
original behavior. The mode is opt-in, restricted to unsigned flat
or projected shapes selected directly, 3 to 32,768 predicates,
and `m ≤ 2^32−1` SP groups. Forest, terminal, quotient, chained,
object-first, paired and detached plans cannot use this encoder.

### Construction and proof

Number the `P` observed predicates from zero in ascending RDF ID order.
For a non-power of two let `b=ceil(log₂ P)`, `K=2^(b−1)` and `R=P−K`.
Choose `0 ≤ t ≤ K−R`. Insert a gap of `K−R` codewords just before
predicate `t+R`. Equivalently, map `p<t+R` to `c=p` and map all
others to `c=p+K−R`. This is a strictly increasing injection.
After `b−1` stable binary partitions the terminal key is `q=c mod K`.

| Key q | Predicates in the group | Final digit |
|---|---|---|
| `q<t` | q | Always 0 |
| `t≤q<t+R` | q, q+R | 0, 1 respectively |
| `q≥t+R` | q+R | Always 1 |

Write `A` for the count of SP rows with `p<t` and `H` for the
count with `t≤p<t+2R`. The conceptual final digit vector is
`0^A · T · 1^(m−A−H)`. A stable split by that digit preserves
the first `A` positions and the last `m−A−H` positions exactly.
It splits `T` inside its original interval. For a point inside the
interval subtract `A`, perform a conventional forward or inverse step
on `T` and add `A` back. Outside it, use the implied digit with the
same position. The inverse label is `p=q+R·digit`. The same argument
applies to half-open intervals of positions and to empty cuts.
Numeric PS order follows from monotonicity of `c` and stability
within ties. Within a fixed lower group the two labels are already
sorted by subject within each digit. In particular a compressed mask
can be pulled through the clipped level without materializing any
exterior bits.

`first` and `last` place the gap at the two endpoints.
`adaptive` counts **distinct SP rows**, then minimizes the weight of
a consecutive window of `2R` labels by a sliding sum. The first
minimizer wins. Every legal `t` is examined exactly once, so the choice
minimizes the byte cost in this family. Rounding to whole words and
samples preserves this ordering. The `floor(P/(2R))` disjoint windows
beginning at multiples of `2R` have total weight at most `m`. Hence

```text
H ≤ floor(m / floor(P/(2R))).
```

The histogram costs `8P` bytes on 64-bit hosts, at most 256 KiB.
It is dropped before constructing the first compressed level.
There is one additional pass over the SP labels for the injective
relabeling. The two original scratch columns and the old array grant
suffice. No comparison sort or extra input scan is required. A stream
reader checks all `K` group ends and both polarities of every paired
group in `O(Kb)` rank operations and constant extra space. The upper
bound of 16,384 lower groups applies even to a corrupt declaration.
The matrix descriptor adds one optional pointer and only X owns a
16-byte fold descriptor. Temporary decode columns are unchanged in
size. Inverse bulk scans pay an extra pass to remove the code gap.

### Accounting and limitations

`TLSUCC20` adds two little-endian words to the old dense header.
The first packs the A72 mask in its low 32 bits and `t` above it.
The second packs `A` in its low 32 bits and `H` above it. The
optional `TLSUCC13` projected wrapper remains outside. The
subject boundary and `b−1` full-width levels may use A72 sparse
directories. The last `H` bits always use dense samples.
Let `V(x)=8(ceil(x/64)+ceil(x/512))` and
`S(x)=8(ceil(x/64)+ceil(x/2048))`. With `d` selected sparse layers
including the subject boundary, the new support cost above the base
header is

```text
16 + (b−d)V(m) + dS(m) + V(H).
```

The encoder compares this cost with the ordinary support at its own
selected mask, including the old eight-byte mask header when present.
A tie emits the earlier image. This check is exact for the requested
policy because all other bytes, apart from the fixed-size checksum,
are identical. There is no corresponding query-time guarantee across
images. A75 buys a scalar operation on every active last-level visit.
A74 can only fund initial probes from mandatory ranks on the lower
levels, at most `b−2` words. The first-five-level cursor bound of
A71 applies to the lower levels alone. Changes in predicate order,
SP skew and the resulting low-prefix collisions can all move the
first-answer cost independently of image size.

For the A63 WD census envelope with `M=825,288,511` groups,
`8193≤P≤8604` gives at least ten disjoint windows, thus
`H≤82,528,851`. Smaller alphabets need at most thirteen full
predicate levels even without the pivot. With A72 support sampling
and adaptive placement the cost is bounded by
`16 + 14S(M) + V(floor(M/10)) = 1,500,993,520` bytes.
For `m≤1024` the unsampled support is far smaller than this
bound. Above that size the full mask is profitable for any
nontrivial predicate alphabet, and the encoder selects the cheaper
representation. Substituting for the A63 support gives the following
**conditional upper bounds**.

| Policy | Immutable image | With archived dictionary and 170-byte allowance |
|---|---:|---:|
| A63 dense | 8,957,254,840 | 12,043,432,262 |
| A72 support | 8,812,184,568 | 11,898,361,990 |
| A75 adaptive dense | 8,852,804,288 | 11,938,981,710 |
| A75 adaptive support | 8,717,405,360 | 11,803,582,782 |

The difference of 94,779,208 bytes between the last two sampled ceilings
does not predict savings on the actual graph. A full-store comparison
still needs actual image, vocabulary, framing, open, construction,
temporary storage and query measurements on the same IDs.

Variable-depth wavelet codes and ordering reversed codewords have prior
art. See the [prefix-free code paper](https://users.dcc.uchile.cl/~gnavarro/ps/tcs21.pdf)
and its discussion of wavelet matrices. A75 studies a particular
constrained family in which one gap yields a provably stationary exterior
of a stable RDF order transformation. The claim here is the derivation,
implementation and measured tradeoff of that family. Generic variable
length coding and stable binary partitioning are established techniques.

### A75 structural controls

The [receipts](../bench/vldb/unified/succinct/results/pivot-a75/)
pin source `7f61a4e93785df01bee4b58162297cfac97006a6`. Each graph
uses the four pivot settings crossed with ordinary and A72 support
sampling. Independent Python code reconstructs every predicate plane
by sorting on the already processed suffix of each code. It rebuilds
the directory populations and checksum and compares every byte to
the Rust image. All 64 builds matched. Identical images reuse a checked
trace with an explicit reference within that graph, leaving 48 distinct
images and 19,698 ordered visits across 21 source and window settings.
No wall time is measured here.

The table uses support sampling. Lengths include the index header,
all role maps, directories and the complete object representation.
`H` counts explicit bits in the final clipped layer. The last two
columns show nominal immutable reads for a complete seeded/refund
PSO. Only ontology and citations are real slices.

| Graph | m | H | Old B | First B | Last B | Adaptive B | Old PSO B | Adaptive PSO B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 51,694 | 5,294 | 190,576 | 189,624 | 184,664 | 184,664 | 9,568,192 | 9,706,272 |
| Citations | 25,059 | – | 598,680 | 598,680 | 598,680 | 598,680 | 55,809,464 | 55,809,464 |
| Wide | 86,019 | 5,767 | 484,312 | 476,448 | 475,248 | 474,040 | 150,520,424 | 154,107,568 |
| Gapped | 98,331 | 5,676 | 335,888 | 328,584 | 328,224 | 324,016 | 132,614,008 | 132,773,048 |
| Flat three | 12,289 | 8,192 | 25,952 | 25,528 | 25,512 | 25,512 | 11,730,000 | 11,952,696 |
| Near | 6,147 | – | 20,560 | 20,560 | 20,560 | 20,560 | 7,757,744 | 7,757,744 |
| Bookends | 49,148 | 995 | 215,112 | 211,232 | 211,232 | 208,928 | 73,085,664 | 74,306,672 |
| Multiplicity | 13,940 | 1,640 | 34,168 | 33,544 | 33,072 | 32,616 | 15,086,352 | 15,133,072 |

The 1,023-label near-power input cannot pay the descriptor. The
single-predicate citations graph has no predicate bits. The other
six graphs all save bytes and **all six regress on complete PSO**.
Across 153 dependent limits, adaptive support wins 85, ties 35 and
loses 33 versus support with the original coding. Dense wins 82,
ties 36 and loses 35. On bookends a complete support SPO improves
from 77,025,720 to 69,630,648 bytes. But the first fixed PSO answer
for predicate 8,448 rises from 2,576 to 3,064 bytes (+18.94%).
Source reads alone rise from 1,640 to 2,128 bytes. There are zero
speculative probes and the exterior high bit is implicit. Lower
predicate codes and hence inverse rank locations have changed.
This counterexample cannot be fixed by caching the clipped digit.
Multiplicity chooses `t=2` with 1,640 active groups. Weighting by
edge multiplicity instead would select a different gap.

Regenerate from `bench/vldb/unified/succinct`. A fresh directory
preserves existing runs and every partial failure. `DATA` holds the
A71 ontology and citations training dumps.

```sh
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  stream.rs -o "$TMP/stream"
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' --cfg 'feature="rank_trace"' \
  --cfg 'feature="ordinal_trace"' prefix_compare.rs -o "$TMP/prefix"
for g in ontology citations wide gapped flat-three near bookends multiplicity
do
  python3 -B pivot_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/ledgers"
done
python3 -B pivot_check.py
python3 -B -m unittest test_pivot_check
```

The source checks include all six orders, early termination, seeks,
reverse intersections, both mask pullbacks, cursor traversal, sparse
and dense directories, overwritten checksums, group cuts, malformed
headers, both builders and exact open-time grants. The structural
results establish neither CPU speed nor a production default.

## A76 carry inside the clipped digit

A75 always purchases a scalar operation on the explicit last level.
This is particularly costly at high occupancy. An existing A71
forward cursor bank and A74 inverse cursor are idle at that depth.
Reuse them at **local positions**, after translating by the fold
offset. Unpaired keys never touch them.

```text
A75    lower cursors -> [A,A+H) -> scalar final step -> PS
A76    lower cursors -> [A,A+H) -> last cursor bank -> PS
inverse PS candidate -> [A,A+H) -> last selector    -> lower selectors
```

`TL_SUCCINCT_FOLD_CARRY=forward|inverse|both` selects the new
path only within the existing strict root cursors on a folded image.
An unset or unrecognized value preserves A75. No serialized fields
or additional banks are needed. The first endpoint's rank credits
remain restricted to the lower planes. Successful local selects
may fund further probes only in that same selector.

A forward hit at the next local position reuses its suffix and rank.
A miss performs the original A75 forward step. If `R≤16`, the active
lower codes form a contiguous subinterval of length at most sixteen.
Modulo sixteen is then injective on the active codes, so no other
active branch evicts a branch's cursor on the last plane, even with
a wider predicate alphabet. In the inverse direction all clipped
accesses are in the same coordinate system. A saved select pays for
at most two probe words, while a failed probe consumes its credit.
No lower-layer credit changes. This bounds cumulative clipped
source reads by the corresponding A75 scalar cost for every prefix.
It cannot undo changes in the lower-level permutation relative to
an unfolded image. Elapsed time and processor effects remain open.

### A76 four-way controls

The [A76 receipts](../bench/vldb/unified/succinct/results/carry-a76/)
use the A75 stream writer with mixed inventory, adaptive pivot and
support sampling. Every emitted image is identical to its A75
control. The reader pin is `c6ffc40ff88354d00832fce11c14e2f4f4e0f444`.
Every query runs once in each of the four cursor configurations.
Across 12,852 ordered visits the two directions are independent.
All work fields of the unaffected direction match the disabled
control. The two-way arm reproduces the active direction, and the
change in total nominal reads equals the change in source bytes.

| Graph | A72 PSO B | A75 PSO B | A76 PSO B | A72 SPO B | A76 SPO B |
|---|---:|---:|---:|---:|---:|
| Ontology | 9,568,192 | 9,706,272 | 9,554,336 | 11,401,496 | 11,393,528 |
| Citations | 55,809,464 | 55,809,464 | 55,809,464 | 55,809,464 | 55,809,464 |
| Wide | 150,520,424 | 154,107,568 | 153,948,480 | 141,978,496 | 139,651,928 |
| Gapped | 132,614,008 | 132,773,048 | 132,616,104 | 129,755,240 | 127,890,728 |
| Flat three | 11,730,000 | 11,952,696 | 11,729,496 | 11,725,856 | 11,725,320 |
| Near | 7,757,744 | 7,757,744 | 7,757,744 | 7,658,048 | 7,658,048 |
| Bookends | 73,085,664 | 74,306,672 | 74,283,080 | 77,025,720 | 69,630,648 |
| Multiplicity | 15,086,352 | 15,133,072 | 15,083,616 | 15,060,720 | 15,059,080 |

The A72 column names refer to the unfolded support images read by the
same seeded/refund controller. These are complete scans. Across all
153 dependent limits, A76 saves reads in 39 against A75 and ties 114.
Against the unfolded support control it wins 108, ties 35 and loses
10. Of six admitted graph shapes, complete PSO now beats the unfolded
baseline on three and still loses on three. Wide incurs 2.28% extra
reads. The first fixed bookends PSO regression is unchanged. All these
comparisons are structural. They omit processor time and cache hits.

Use the previous stream executable, build `prefix_compare.rs` at
the A76 pin with the same flags as A75 and replay as follows.

```sh
for g in ontology citations wide gapped flat-three near bookends multiplicity
do
  python3 -B carry_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix76" --data "$DATA" --output "$TMP/carry"
done
python3 -B carry_check.py
python3 -B -m unittest test_carry_check test_pivot_check
```

## A77 several refinements of one SP interval

A single omitted digit saves at most one level. A different use
of the same clipped interval can give common predicates much
shorter paths while paying more for rare predicates. The new
family always includes the A75 adaptive option.

```text
A75    (b−1) global levels -> 1 local level in a fixed span
A77    j global levels     -> d local levels in the same fixed span
          low key q           s0, s1, …, s(d−1)
        untouched left    | consecutive refinements | untouched right
```

### A rectangular local order

Use `j≥1` lower digits with `K=2^j<P`, `L=P−K` and `d≥1`
higher digits. For a width `T≤K` and starting column `t≤K−T`,
pick `W=L+T` consecutive predicates beginning at `t`. They must
fit into `T` columns and at most `2^d` rows. Assign two keys.

| Predicate p | Lower key q | Local key h |
|---|---|---|
| `p<t` | p | Omitted |
| `t≤p<t+W` | `t + (p−t) mod T` | `floor((p−t)/T)` |
| `p≥t+W` | `p−L` | Omitted |

The global stable low-bit passes place exactly the middle labels
together in `[A,A+H)`, with `A` and `H` determined by their SP
counts. The `d` subsequent stable passes operate only on this
physical interval. Its position and length cannot change. Its
terminal key order is lexicographic `(h,q)`. The corresponding
predicate is `p=q+hT`. The two exterior groups have strictly
ordered single preimages. Concatenating the three orders gives
the exact PS permutation and preserves subject order in ties.
The row-major filling of the middle rectangle is essential.
Unused cells, if any, occur only at the end of its last row.

This construction orders labels by a stable local sort after a
global one. Sorting the integer `q+Kh` globally would put some
right exterior labels ahead of interior ones. Storing zero in the
unused high digits of the builder codes allows a low-pass popcount
to predict the first local pass exactly. The exterior is then
ignored. Neither an alphabet permutation nor a second materialized
PS stream is required.

### Exact pricing in the rectangular family

A legal shape obeys `T≥ceil(L/(2^d−1))`. Fix `j,d`. Decreasing
`T` to this lower bound shrinks the interval of labels while keeping
its start legal. Hence `H` cannot increase. Any now-unused leading
high digit can be dropped, leaving a feasible shorter code at no
greater cost. It suffices to examine the minimum width and the
lightest contiguous window at each pair of depths. Pricing includes
both headers, body bits, whole-word rounding, exact sample counts
and optional sparse sampling on the lower levels.

```text
16 + (1+j−a)V(m) + aS(m) + dV(H)
```

Here `a` counts the sparse lower vectors including the subject
boundary if selected. An ordinary image wins a tie. Among folding
candidates ties prefer more global digits, then fewer local digits,
then the earliest window. With a maximum physical depth `B`,
the histogram and all window minima take `O(m+PB²)` time and
`8(P+1)` temporary bytes on 64-bit hosts. The cost optimum is
restricted to this family and this sampling policy. It does not
optimize point-read work, bucket locality or entropy.

`TL_SUCCINCT_PIVOT=balanced` sets `B=ceil(log₂ P)`. This caps
point traversal at the conventional number of layers. Position
changes can still raise the actual word count. `multi` allows
up to eight levels for a one-byte label and fifteen otherwise.
The cap protects A75's builder memory and the query-side byte
kernel. Both arms compare against the ordinary representation,
retain the old A75 WD envelope and can also consider a power-of-two
alphabet where an extra local level is sometimes profitable.

One local digit emits the A75 wire format. Several emit `TLSUCC21`
with the same two-word overhead. Bits 0–31 encode the lower rank
mask, 32–47 the pivot, 48–55 the global depth and 56–63 the local
depth. The second word retains `A,H`. A reader checks the declared
depths before any shift, verifies the two physical group cuts, then
checks that every legal predicate has a positive terminal interval
and the final local interval reaches its declared end. This last
test rejects payloads using an unassigned tail cell even when rank
samples have been fully recomputed. Verification uses `O(PB)` rank
operations and constant additional scratch. All bulk inverses reuse
the original temporary columns, merging the clipped levels first.
Mask projection applies the local coordinate offset exactly once.
A76 carry cursors are available at every active upper layer under
the same independent switches.

Frequency-based [alphabet partitioning](https://users.dcc.uchile.cl/~gnavarro/ps/isaac10.1.pdf)
and [wavelet matrix code assignments](https://www.sciencedirect.com/science/article/pii/S0306437914000945)
are prior work. The experimental question here concerns a particular
one-interval family for the exact low-first RDF permutation. The
space optimum above applies to the charged rectangular layouts.
No general coding optimum or novelty of variable-depth routing is
claimed.

### A77 byte reconstruction, improvements and costs

The [A77 controls](../bench/vldb/unified/succinct/results/multi-a77/)
pin `4d3f584eedcdc6f7ed5d279424c97b959dc916a4`. Each of twelve
graphs uses dense and sparse support crossed with no clipping,
A75 adaptive, balanced and multi. Python reconstructs all 96 images,
sorting each local level afresh by the high residue and low column.
The sparse support images exercise 21 query arms with A76 carry
enabled in both directions. A repeated byte-identical image reuses
a prior trace for that graph. The 10,437 visits match independently
ordered sources. The common A75 images and A76 work ledgers are
reproduced exactly.

The last four fixtures use 1,024 predicates with one cyclic label
per subject. They add a constant predicate at either end, both
ends or neither. All four are synthetic. Only the first two rows
are real training slices. The table reports complete index bytes
with sparse sampling. The final column counts global and local levels
under the multi policy.

| Graph | Off | A75 | Balanced | Multi | j + d |
|---|---:|---:|---:|---:|---:|
| Ontology | 190,576 | 184,664 | 181,080 | 181,080 | 1 + 2 |
| Citations | 598,680 | 598,680 | 598,680 | 598,680 | 0 + 0 |
| Wide | 484,312 | 474,040 | 455,368 | 455,368 | 3 + 11 |
| Gapped | 335,888 | 324,016 | 311,224 | 311,224 | 5 + 3 |
| Flat three | 25,952 | 25,512 | 25,512 | 25,512 | 1 + 1 |
| Near | 20,560 | 20,560 | 20,560 | 20,560 | 10 + 0 |
| Bookends | 215,112 | 208,928 | 170,768 | 169,040 | 2 + 13 |
| Multiplicity | 34,168 | 32,616 | 32,616 | 32,616 | 2 + 1 |
| Hot first | 83,472 | 83,472 | 83,472 | 72,248 | 1 + 10 |
| Hot last | 83,472 | 83,472 | 83,472 | 72,248 | 1 + 10 |
| Hot pair | 125,088 | 125,088 | 125,088 | 102,632 | 2 + 9 |
| Uniform | 42,256 | 42,256 | 42,256 | 42,256 | 10 + 0 |

For seeded/refund over 223 dependent limits, balanced against
the unfolded support saves reads in 117, ties 105 and loses one.
Complete gapped PSO rises from 132,614,008 to 132,630,056 bytes.
Wide SPO falls from 141,978,496 to 127,231,512 bytes and wide PSO
from 150,520,424 to 140,521,160. For ontology the two counts fall
from 11,401,496 and 9,568,192 to 11,383,584 and 9,547,912.

Multi wins 170, ties 49 and loses four against unfolded support.
Bookends SPO and PSO fall from 77,025,720 and 73,085,664 to
66,524,368 and 69,775,320 bytes. The adverse hot-last case raises
first SPO from 328 to 336 bytes, first PSO from 328 to 496 bytes
and PSO at 31 rows from 38,632 to 38,920 bytes. There are nine
initial prepaid words in the original first PSO and zero after
folding, since there is only one global level. The extra local
levels are a promising recovery target. Against A75 with A76 carry,
multi wins 127, ties 87 and loses nine. No processor or ingestion
speed inference follows from the nominal reads.

Build both executables at the A77 source pin as in A75.

```sh
for g in ontology citations wide gapped flat-three near bookends multiplicity \
         hot-first hot-last hot-pair uniform
do
  python3 -B multi_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/multi"
done
python3 -B multi_check.py
python3 -B -m unittest test_multi_check
```

## A78 funding a cold clipped inverse

The A77 hot-last first PSO spends 272 source bytes compared with
104 on the unfolded support image. Both execute the same object work.
All nine word credits available in the original first inverse have
vanished. On that fixture there is one global level and ten clipped
levels. A78 recovers the local credits that can be proved, then
separately tests whether they can pay for neighboring levels.

```text
A77  omitted endpoint -> mandatory global ranks -> per-selector words
A78  omitted endpoint -> mandatory global and local ranks
                       -> successful first probe -> one adjacent word
```

Set `TL_SUCCINCT_FOLD_CREDIT=interior|relay|both` with inverse A76
carry on a folded image. Only the A74 seeded all-predicate PSO can
obtain the new credits. Unset and unrecognized values keep A77.
No persistent layout or cursor capacity changes.

### Which first ranks are guaranteed?

For label zero, all visited digits are zero. The omitted interval of
the first predicate begins at zero in the lower matrix. At least one
group has low label zero and at least one group has low label one.
The first rank at the right endpoint is free at `m`. All subsequent
lower rank endpoints are strictly interior, so `j−1` words are safe.

Only `t=0` admits predicate zero into the clipped interval. In that
case `A=0` as well. After the lower levels, the zero-column right
endpoint is strictly below `H` if and only if `T>1`. For `T=1`
the first local rank is free. Both `p=0` and `p=T` occur in column
zero. Their first high digits differ, so every later upper rank
endpoint on the zero path is positive and strictly less than `H`.
Consequently the precise number of mandatory interior rank samples
on an omitted first endpoint is

```text
j − 1 + [t=0] · (d − [T=1]).
```

Sparse and ordinary samples each require at least one word at an
interior rank. The interior arm grants one word per such layer.
The relay arm can transfer one word to an unfunded selector from its
immediate higher neighbor after a successful first probe. It debits
the donor, requires at least two available words there and admits
only a target rank below 64. The transfer is disabled after the
first inverse. It does not change the aggregate credit balance.

### A first-output miss bound

On the cold first inverse, the sought zero-based occurrence rank
starts at zero. At each visited level `select₀(i)≥i`. No clipped
offset changes this inequality for label zero, since either the
interval starts at zero or its levels are skipped. Every cursor begins
empty. It can test only word zero, possibly with a transferred word.
If a probe misses, the actual occurrence is at position at least
64. Every remaining inverse rank is then at least 64 and no further
cold word can be tried. **At most one first-output probe can miss
across the entire matrix.** The bound is tight with 64 or more
leading high-half entries before the first zero in the last plane.
This argument does not cover later outputs, bound predicates or
other initial cursor states.

The cumulative A74 inequality still holds. The spent speculative
words are at most the initial grants plus twice the sum of suffix
hits and successful probes. Each such hit avoids an ordinary select
worth at least two words. Relay transfers rearrange these credits,
so the proof goes through without a per-layer bound. The guarantee
compares against ordinary scalar work on the same image.

### Cold credit ablation

Use the A77 `stream` worker and A78 `prefix` from
`2fb1ab25da12e0ab152900b96cc41b49ce51ddab`. The receipts in
`results/initial-a78` include all 21 source and window arms for
each of four credit modes, with A77 multi, sparse support and
A76 carry throughout. The checker re-derives grants by counting
residue-zero prefix spans. It checks identical images and identical
off-mode rows on the twelve A77 graphs, including the two real
training graphs. The two new synthetic graphs stress a delayed
first zero and a hot suffix. All 21,840 visits passed.

| First unbound PSO nominal bytes | Off | Interior | Relay | Both |
|---|---:|---:|---:|---:|
| Ontology | 464 | 464 | 464 | 464 |
| Citations | 1,000 | 1,000 | 1,000 | 1,000 |
| Wide | 392 | 392 | 376 | 376 |
| Bookends | 320 | 320 | 304 | 304 |
| Hot last | 496 | 352 | 496 | 320 |
| Lagged | 696 | 704 | 696 | 704 |
| Suffix | 328 | 248 | 312 | 232 |

In the hot-last case nine grants plus two transfers cover all
eleven levels. At 31 answers PSO drops from 38,920 to 38,040
bytes, below the unfolded 38,632. The combined mode beats off in 54
of 260 dependent seeded/refund limits, ties 205 and loses one.
The lagged first-byte regression of eight bytes realizes the
one-miss bound. Against unfolded sparse support across the original
223 limits, both wins 172, ties 49 and loses two. First hot-last
SPO still costs 336 instead of 328 and complete gapped PSO still
regresses by 16,048 bytes. The real graphs have unchanged first-row
costs. These are structural comparisons without a latency claim.

```sh
for g in ontology citations wide gapped flat-three near bookends multiplicity \
         hot-first hot-last hot-pair uniform lagged suffix
do
  python3 -B initial_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/initial"
done
python3 -B initial_check.py
python3 -B -m unittest test_initial_check
```

## A79 invert the rank already purchased by a fixed predicate

A bound predicate changes the opportunities. To enumerate PSO on
a subject range, the support matrix must map that range down to the
requested predicate's terminal span, even if the caller will take
only one answer. A79 uses this pass to initialize the inverse on
each plane. Activate `TL_SUCCINCT_PREFIX_BIND=left|affine|both`
with a ranked source under `TL_SUCCINCT_CONTINUATION=root`.
An unset or unrecognized policy keeps A78. A76 inverse carry is
needed to reuse local layers on a folded image.

```text
Before    map ranks -> terminal span -> fresh select per plane
After     map ranks -> terminal span -> inverse in the same planes
             |                            ^
             +---- left word or shift ----+
```

For one stable partition let the parent positions be `[a,b)`.
Let `z` count the prior positions of the requested polarity,
and `h` count matches in the parent. The partition maps matches
to `[z,z+h)` in polarity-relative coordinates. For a nonempty
child, two consequences hold.

* If the cut `a` is inside a word, rank has already inspected
  that entire word. Masking positions below `a` leaves the exact
  prefix of the selected positions from occurrence `z` onward
  within that word. For a word boundary or an endpoint this
  method keeps nothing. Padding in a final word is harmless since
  only existing occurrences are sought.
* If `h=b−a`, every position matches. Inversion in that range
  is `i ↦ a+(i−z)`. An affine cursor tests polarity and interval
  before use, then clears its state on a miss. It grants no probe
  credits for these arithmetic results.

Composing these inverses in reverse order recovers the exact
position, including the translation between global and clipped
coordinates. The left-word method grants no credit for initialization.
Each actual suffix hit can still pay for two probes by the A74
argument. At every prefix, total source reads stay bounded by the
same-image scalar method. An extra funded probe can miss, so the
argument does not order two speculative policies. Affine-only
cannot spend more than off on a fixed span. It changes only planes
where every subsequent call will use arithmetic, with no relay
between cursors. A flag fits the existing 32-byte inverse on the
64-bit test target. There are 32 slots, no added heap allocation,
and no change to persisted bytes.

### Benefits and a counterexample

`results/bind-a79` pairs the A77 builder with the A79 prefix
driver at `565231cdd3f5b9e20f3296bf6804e9ded386ba55`. Reuse the
A78 images and select the lowest, highest, median, most frequent
and least frequent predicates, coalescing duplicates. Break
frequency ties by smallest ID. All inputs are exhaustive PSO
references from a separate Python sort. The original 52 bound
predicates give 210 dependent limits. The checker verifies exact
A78 disabled rows for each shared last predicate.

With seeded/refund both methods together reduce nominal bytes in
79 limits and tie 131. On ontology the reduction is 64 bytes in
12 of 25 limits. One first row goes from 688 to 624 bytes.
Citations has one predicate and ties on all seven limits. Near,
predicate 511, improves from 1,624 to 1,128 bytes for the first
answer. The affine method alone improves only ten limits overall.
Extra grants from the left method are not universally beneficial.

Two subsequent adversarial controls use ordinary dense samples,
eight predicate IDs, subject equal to source position and object
zero. Prefix 3 requests all five or two rows, including early
stops. The external comparator verified a combined 18,228 visits
on all sixteen graphs. The predicate sequences are

```text
trap    0 2 4 6  3×4  7×504  1×123  5 3
bridge  0 2 4 6  3    7×59   3 1×123  5
```

On the second plane of trap the first match is at position four
of word zero. Four desired hits accumulate eight credits with
binding and six without. The next desired hit must skip 448 matching
bits **after** the current word's suffix. Six words cannot suffice
so the original selector goes straight to ordinary select. Eight
credits permit probing seven full words followed by a word with
no hit. Both pay the same final select. Saving 24 bytes at the first
row loses to 64 additional speculative bytes at the fifth. Seeded
reads rise from 216 to 256. In bridge a successful additional probe
helps cut second-answer reads from 120 to 88. Both traces retain
the bound versus scalar. Neither supports a guarantee that allowing
more probes cannot hurt.

```sh
for g in ontology citations wide gapped flat-three near bookends multiplicity \
         hot-first hot-last hot-pair uniform lagged suffix trap bridge
do
  python3 -B bind_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/bind"
done
python3 -B bind_check.py
python3 -B -m unittest test_bind_check
```

## A79b couple the speculative selector to its predecessor

To make binding robust against the A79 trap, simulate the exact
unbound A78 probe policy inside the bound selector. There is no
second walk. Active non-affine cursors already end every successful
step with the same position, polarity, next rank and residual word
as their unbound counterpart. Only credit needs to be separated.

```text
A79     rank-bound hit -> ordinary word balance -> probe
A79b    rank-bound hit -> separate reserve -------+
                          ordinary probe -> stop +-> optional extension
```

Set `TL_SUCCINCT_PREFIX_BIND=guarded` for arithmetic and left-word
reuse with no rebate on the first rank-bound hit. The `reserve`
arm banks up to two extra words for this hit. A normal window
still uses exactly the unbound balance. When a normal probe would
stop and call scalar select, it can instead use its private reserve
to continue from that same word. A hit on this path replenishes
only the reserve. A miss pays scalar select. When normal probes
earn credit, they have priority. Their balance plus the reserve
never exceeds eight words. Both the reserve and the first-rebate
selector fit in padding of the same 32-byte cursor.

### Dominance for every fixed-prefix output limit

Fix the matrix image, ordered output request and source/window
policies. Compare with `PREFIX_BIND=off` on the same fixed
predicate. An affine plane requires no selects. Every other plane
couples as follows. Its first inverse either reproduces ordinary
select, or gets the same residual mask and next occurrence from
the left rank. In the latter case the unbound policy would always
perform an ordinary select, since no initial credits exist on bound
predicates. The bound policy keeps exactly the original ordinary
balance, banking at most the two words saved. For any later inverse,
both selectors start with identical ordinary state. They consume
the same suffix and perform every ordinary probe in lockstep.
They stop at the same capacity test. Only now can speculative
work continue. Its maximum charge is the saved reserve, leaving
the ordinary balance unchanged. A new hit avoids the original
select, worth at least two words. Clearing extra credit can only
strengthen the invariant. Induction at every output gives

```text
reserve source bytes + 8 × unspent private words ≤ off source bytes.
```

Ordinary fallback always returns the same position and word as a
successful probe. The argument applies to packed select on the
current ordinary and sparse layouts, including clipped layers.
The A78 cross-plane transfer is confined to unbound first inverses.
The object stream on a fixed span depends on output positions and
its own budget, independently of these probes. Total nominal bytes
therefore also weakly improve against off. This does not establish
dominance over the previous unrestricted binding, guarded binding,
other images, other output orders or elapsed time.

### Paired counterexamples and the cost of the guarantee

The A79b driver at `f7b6a18f51f5f2e3187e732773980e0d6d3c472d`
repeats every off visit from A79. The new `guarded` and `reserve`
rows are in `results/bind-a79b`. All 13,671 visits on the original
sixteen graphs passed. The off rows match exactly. An initial
reporting error referred to a missing counter for scalar visits.
The checker now treats scalar and stream visits as immutable
controls and checks speculative counters only on the probe paths.
No measurement was rerun for that correction.

| Bound predicate 3, seeded/refund | Off | Both | Guarded | Reserve |
|---|---:|---:|---:|---:|
| Trap, five answers | 216 | 256 | 192 | 192 |
| Bridge, two answers | 120 | 88 | 104 | 88 |
| Drain, two answers | 136 | 136 | 120 | 136 |

On the original 217 dependent seeded/refund limits both new
policies win 86 and tie 131 against off. Reserve improves on guarded
at 28 limits with no losses on those graphs. The supplemental drain
graph is an explicit refutation of any stronger ordering. It changes
bridge to `0 2 4 6 3 7×59 1×187 5 3`. Only one initial rebate is
available and two probes miss, losing the full 16-byte advantage
over off. The reserve bound is tight, and guarded wins against
reserve by 16 bytes. For this case alone the A79 and A79b drivers
verified 168 and 126 extra visits.

Use the A79 loop with `--panel reserve`, the new prefix driver,
and a fresh output directory. Record drain with the old prefix
driver and `--panel binding --graph drain` first. The two immutable
default archives are audited separately from the extra case.

```sh
python3 -B bind_check.py --panel reserve
python3 -B bind_check.py --panel binding --graph drain
python3 -B bind_check.py --panel reserve --graph drain
python3 -B -m unittest test_bind_check
```

## A80 shorten the final object digit in physical order

A77 clips a predicate matrix that is partitioned from the least
significant digit. In the object matrix the most significant digit
comes first, so numeric intervals in a prefix alphabet can be
scattered across the final plane. A80 chooses pairs whose **reversed
prefix residues** are consecutive. This permits one compact final
plane and preserves numeric traversal without an object-sized map.

```text
Before   PS rows -> b stable full MSD planes -> terminal ordinal

After    PS rows -> b−1 stable full MSD planes -> prefix ordinal
                                                |         |
                                           singleton    pair
                                                |         |
                                                |   local final digit
                                                +-----> terminal ordinal
```

Let `O` be the object alphabet, `b=ceil(log₂ O)`, `K=2^(b−1)`
and `C=min(K,64)`. The candidate requires `O≥3` and
`R=ceil((O−K)/(K/C))<C`. For each block of `C+R` adjacent labels,
emit `C` ordered prefixes. A prefix with local number `i` receives
two consecutive labels exactly when the reversal of its `log₂ C`
bits falls in `[t,t+R)`. The others receive one. The last block can
end early. At most `K` high prefixes are needed. Store transformed
digits `(q,bit)` with the first of a pair or a singleton receiving
bit zero. Lexicographic order is preserved and every label maps to
one distinct code. For direct translation, a 128-bit mask of
first-label positions maps a local ordinal to its prefix by popcount.
A 64-bit mask of paired prefixes maps a prefix back to the first
local ordinal. Both are derived from `O,t`.

### Why just one interval works

After the high planes have been stably partitioned, the leading
sort key is the reversal of the low `log₂ C` prefix bits. All
positions with the optional digit therefore lie in one contiguous
interval. The two bounding positions are recoverable from at most
six rank operations each. Start at coordinate zero and follow the
corresponding low-bit residue through the last `log₂ C` high
planes. Skipping the earlier planes is valid because all their
positions are still present before those final partitions.

Partition only this interval by the optional digit. Outside the
interval every terminal position is fixed. Within it, ordinary
rank and select in local coordinates give both directions. For
ordered expansion apply the original high-digit traversal and split
each paired leaf by one local rank interval. Intersection now
retains the full high-prefix spans on both sides. Each prefix
contributes one or two possible matches, found by intersecting the
presence of each digit. This also handles two adjacent objects in
one PS row. Reverse ownership inverts the optional local partition
first. No query constructs another relation.

### Exact minimization in this family

A histogram of edge frequencies modulo `C+R` suffices to price
every `t`. Let `H_t` be the weight of the paired residues. Including
the PS row bitmap, new magic and a word for `t`, the exact object
charge is `b V(n) + V(H_t) + 16` with the A63 vector cost.
Minimizing `H_t` minimizes bytes by monotonicity. The price policy
uses an existing ternary or flat candidate on ties. Work is
`O(n+C²)` beyond ordinary construction for pricing, remapping,
and shifting the final payload in place. The last plane is built
in full before trimming, so construction admission remains based on
the original full cost. At most 128 histogram counters and a few
machine words of resident codebook state fit the previous metadata
allowance. Reopening reads only the compact final plane. The standard
framing and sample checks also reject an unsupported tag, invalid
last prefix, set padding or a nonexistent final member.

`TL_SUCCINCT_TERMINAL=price` activates the candidate on the stream
builder or on an ordinary unsigned `TL_SUCCINCT_AXIS=ternary-price`
build without a forest. `force` chooses the lightest legal interval
even on a byte loss. `first` and `last` are fixed-placement controls.
Unsupported shapes leave the prior construction in place. The image
magic is `TLSUCC22`, followed by the existing support descriptor and
data. The object body stores `t`, row starts, high matrix and final
plane. In this revision clipped images support all six orders and
the direct A79 source cursors. Object-window gathering and bulk
transport decline the new shape. Their fallback costs matter.

### A finite worst-case certificate

For `2²⁸<O≤305,877,616` the period is 64 and `1≤R≤9`. For each R
enumerate the legal windows. Count how many times each local label
in the block belongs to a pair, using the position of the label
**after** inserting the extra members. For R=9, the maximum is
18 among 56 windows. For each smaller R the fraction is no larger.
This finite arithmetic check runs in the Rust tests. Every edge
therefore participates in at most `9/28` of the windows. By summing
over edges and averaging, the lightest interval contains at most
`floor(9n/28)` edges under any frequency distribution.

For `n=1,253,567,798` this bounds the final plane at 402,932,506
positions. Relative to `30V(n)` the object ceiling falls by at least
119,620,568 bytes including the extra header. At `O≤2²⁸` the prior
flat shape already saves one entire plane. Under the A75 support
and census assumptions the **conditional image ceiling** becomes
8,597,784,792 bytes, or 11,683,962,214 with the same dictionary and
manifest allowance. The actual graph can have much cheaper ternary
projections. This arithmetic does not imply that a measured image
will shrink at all.

Reversed wavelet codes, alphabetic variable lengths and rank/select
navigation are established. See the prior-work discussion at A75.
The narrower experimental question is how much capacity a repeated
alphabetic block can recover subject to a single addressable terminal
interval, constant-size translation and a distribution-free bound.

### A80 structural results and a window regression

Source `58eb8346ac72402ede15d461729099ef6447b929` builds both
workers. The independent checker constructs sorted PSO, counts
occupied high prefixes and right children for the A47 alternative,
and re-encodes every clipped body from the block mapping, alongside
the unchanged SP section and checksum. Forty image receipts include
first, last, force, price and disabled settings on eight graphs.
Identical images reuse the first visit trace. The checker validated
11,088 prefix visits. The source uses A77 multi with sampled support,
A76 carry, A78 both, and A79b reserve. All amounts are bytes.

| Graph | Prior image | Force | Price | Active under force |
|---|---:|---:|---:|---:|
| Ontology | 181,080 | 174,216 | 174,216 | 3,707 |
| Citations | 598,680 | 784,344 | 598,680 | 204,576 |
| Thin | 43,464 | 42,856 | 42,856 | 5,050 |
| Pairs | 41,624 | 42,552 | 41,624 | 5,050 |
| Skew | 114,736 | 114,008 | 114,008 | 5,050 |
| Dense | 3,864 | 54,440 | 3,864 | 10,112 |
| Tiny | 168 | 184 | 168 | 2 |
| Power | 16,264 | unavailable | 16,264 | — |

Thin and pairs have the same object frequencies and identical
clipped plane sizes. Their PS row groupings change the A47 cost
and reverse the choice. A fixed first interval on skew needs
116,352 bytes. Choosing the lightest interval turns this increase
into a 728-byte saving.

Of 147 dependent seeded limits with object windows off, price
reduces nominal reads in 60 and ties the rest. For example on thin,
full PSO drops from 23,027,808 to 6,317,616 bytes. This comparison
also changes from A47 projected navigation to direct navigation.
With refund windows enabled, price wins 54, ties 87 and loses six,
all on ontology. First-principles diagnosis points to the absent
gather path. Full PSO with windows off falls from 38,374,520 to
32,175,024. Against the windowed control, the same 32,175,024 is
a **3.37× regression** from 9,547,912. A smaller image does not
justify enabling the new format. Forced clipping on the dense
fixture pays 3.80× at the 128-row SPO prefix even with windows off.

Use the A75 worker build instructions at the source pin above.
Receipts are in `results/terminal-a80`. Only ontology and citations
are real training graphs. No cold/warm timing is inferred.

```sh
for g in ontology citations thin pairs skew dense tiny power
do
  python3 -B terminal_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/terminal"
done
python3 -B terminal_check.py
python3 -B -m unittest test_terminal_check
```

## A81 complete the last object bit before inverting a window

The A80 ontology loss arises even though direct ordinal navigation
is cheaper. The clipped shape was ineligible for the packet kernel.
A81 supplies the missing terminal operation at the precise point
where high-prefix inversion has both the prefix and its local
position available. This removes any need for a second rank walk
or a permutation buffer.

```text
A80  one row -> one high-label walk per edge -> conditional digit
A81  packet -> restricted stable branches -> terminal completion
                                          -> merge to source order
```

`TL_SUCCINCT_TERMINAL_GATHER=direct` inspects a bit only on a
paired prefix. The `carry` arm retains the last terminal word and
its index for the life of that packet. All other settings use the
A80 path. For a fixed packet, each high-symbol terminal address
is already known. Carry reads at most the words direct would
inspect, with no speculative read. Every completed label is merged
back through the original high partitions using the same two packet
buffers. The carry is two machine words on the stack and is covered
by existing stack allowances.

For `b` object bits the direct scalar walk buys a data word and
directory word on each of `b−1` planes. Singleton prefixes buy no
extra word. Use `16(b−1)` bytes as the only guaranteed scalar saving.
The upper bound for a packet of `a` edges is A68's ordinary
`low_bound(a,b−1) + 8a` plus the existing two group cuts. A
nonempty high-prefix leaf or small direct subproblem inspects
at most one optional word per edge. High packets obey the existing
proof on ordinary dense rank. The consumed and speculative balances
are otherwise unchanged. The same-image quarter-overhead guarantee
follows. An earlier packet that saves work can allow a later packet
to be admitted, so packetwise dominance need not imply prefixwise
dominance over direct gathering.

### Recovery and independent flat control

The `results/gather-a81` archive pins the same A80 stream builder
and A81 prefix comparator `82aceb51fe95772c1d8a5cde606c5f4f721d8220`.
The clipped builder hashes are checked against A80 force. For each
of the seven clippable graphs a separate Python writer replaces
the complete object section with ordinary unprojected MSD planes
and recomputes the checksum. That image is a read control, with no
ingestion comparison. The checker validates 10,836 visits including
all off rows against A80.

| Full seeded/refund reads | A47 prior | A80 clipped | A81 direct | A81 carry | Plain MSD |
|---|---:|---:|---:|---:|---:|
| Ontology SPO | 11,383,584 | 31,864,464 | 10,575,856 | 10,560,656 | 10,707,584 |
| Ontology PSO | 9,547,912 | 32,175,024 | 9,162,432 | 9,145,136 | 8,992,920 |
| Citations PSO | 55,809,464 | 123,215,576 | 28,417,376 | 27,097,656 | 28,555,440 |
| Thin PSO | 23,027,808 | 6,317,616 | 1,167,712 | 1,148,400 | 1,415,144 |
| Skew PSO | 47,336,664 | 14,029,144 | 2,667,360 | 2,647,664 | 2,917,000 |

On ontology, both complete orders now save nominal reads against
the previous space-selected layout. Plain MSD still wins full PSO
by 152,216 bytes. At the 1,024-answer ontology PSO stop, carry
spends 402,960 compared with 395,208 for A80. Counting all 129
dependent seeded/refund limits, carry wins 41 and loses six
against A80, wins 42 and ties 87 against direct, and wins 118 and
loses eleven against plain MSD. The largest loss to plain MSD is
5.76% at 16,384 ontology SPO. Forced clipping improves full
citations PSO reads but expands its object storage. Keeping the
byte gate would select the original layout for citations. Applying
the gate to the archived carry results across this panel gives
60 wins, 69 ties and zero losses against A47 at these limits.
This is a replay of the deterministic size rule over trained
fixtures, without a claim about unseen graphs, latency or throughput.

```sh
for g in ontology citations thin pairs skew dense tiny
do
  python3 -B gather_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/gather"
done
python3 -B gather_check.py
python3 -B -m unittest test_gather_check
```

## A82. Projected source rows with a clipped object suffix

A80 makes one global choice between projecting sorted PS rows
and clipping a low plane of the object matrix. Citations has
many multi-object rows. Its preferred shape projects several
levels, making the extra bits of forced unprojected labels
too expensive. The next question is whether both savings
can hold on one image.

```text
A80  choose one  ┌─ projected rows ─ ordinary low matrix
                 └─ flat rows ────── clipped low matrix

A82  PS rows ─ projected active rows ─ clipped low matrix
           exact high groups             one shared terminal interval
```

### Separation of prices and reconstruction

Let a clipping book of period `C=64` and `R` paired prefixes
use `C+R` labels per block. Restrict the high row projection to
`1 ≤ d ≤ b−7`, where `b` is the object width. Each high bucket
then has capacity `U=(64+R)·2^(b−7−d)` labels. For raw label `x`
the high projected code is `floor(x/U)` for **every** interval
offset `t`. Indeed each bucket contains an integral number of
complete blocks, except for a possible final partial block,
and the encoding of each complete block spans 128 digit slots.
The low code equals the same book applied to `x mod U`.
The partial bucket requires no extra table. Every low label
occurs at least in the first bucket since `U≤2^(b−1)<O`.

Projection preserves one active row per occupied high bucket
of an original PS row. Stable high partitions permute whole
packets while keeping their contents in order. The low matrix
therefore inverts into the original ordered lists with the
ordinary projected row merge and an additive bucket base.
In a reverse lookup, resolve the low occurrence to its packet
and reverse the projected row ranks exactly once. Low clipped
intersection and range traversal use bucket-local raw bounds,
with the bucket base added on output. Every edge still
has one terminal occurrence. All six orders share the same
PS incidence and the same object packet collection.

Changing `t` affects low pair membership only. Each eligible depth
retains the same terminal mass `H(t)` because no edge is removed.
Every terminal interval is contiguous in low matrix order since
the six residue bits remain present. If `T(d)` is A47's ternary
projection charge on the monotone encoded digits, then the mixed
charge is

```text
T(d) − V(n) + V(H(t)) + 8.
```

This replaces the ordinary last plane and adds a single word
for `t`. The format `TLSUCC23` replaces the prior outer tag.
The minimization separates exactly into an independent high
depth choice and a histogram scan of legal intervals. Two
projection profiles and the clipping histogram suffice. The
builder transforms input digits in place after the decision,
uses ordinary stable high splits and clips only after the last
split scratch has gone out of scope. The direct reader recovers
`U`, validates the clipped body, and checks the truncated final
bucket for any ordinal outside the global alphabet before
acceptance. The two temporary packet columns and A81 upper
bound apply at every projected leaf with width `b−d`. Legacy
all-order bulk kernels for power-of-two bucket bases decline
this image. Scalar traversal remains available.

`TL_SUCCINCT_TERMINAL=project` forces this family where legal,
otherwise retaining A47. `compose` admits it only on a strict
whole-image byte win over the A80 byte policy. Controls and
defaults retain the previous images. This minimum applies to
the enumerated code family and depth range.

### Construction bound including forced projection

The A60 array grant still suffices even for `project`. At depth
one the projected high level costs at most two full planes,
and the remaining clipped low section at most `b` full planes
including its delimiter. Thus the forced minimum uses at most
`(b+2)V(n)≤33V(n)` in planes, since every permitted depth costs
at least as many header words as depth one. The final low section
uses at least seven full planes. Before reaching it, the retained
high levels occupy at most `26V(n)`, leaving ample space for
A60's six transient split vectors. During low construction
at most one further complete plane is live before clipping.
Its old samples are freed before computing the smaller directory,
and A80 reuses the existing word allocation. The original
`8n + 38V(n)` object array cap and metadata allowance cover
both paths. The width count assumes 31 object bits or fewer
as required by the packed stream builder.

### Independent tied and losing controls

The A82 source `ac10ec34b36422870084f6e675951f28e6f5699a`
is paired with `results/compose-a82`. The Python reference
writer reconstructs the entire modified section from explicit
high packets, bitmaps and stable low-digit partitions. It
prices the high prefix from the leftmost interval and
reconstructs using the weighted best interval. All eight
earlier graphs retain their A80 control digests. Three new
synthetics use `(x mod a, 0, x)` for `0 ≤ x < 65·256`, with
`a=65,64,67` for aligned, binary and drift. The fixed object
alphabet has 256 complete 65-label blocks. The aligned
schedule makes all high projections split to both children.

| Graph | A80 priced B | Forced A82 B | A82 selected B | A80 reads | Forced A82 reads |
|---|---:|---:|---:|---:|---:|
| Aligned | 16,280 | 16,696 | 16,280 | 9,618,432 | 2,036,096 |
| Binary | 14,976 | 16,688 | 14,976 | 8,282,848 | 2,968,424 |
| Drift | 16,400 | 17,976 | 16,400 | 9,673,056 | 3,368,808 |
| Ontology | 174,216 | 174,808 | 174,216 | 9,145,136 | 9,528,432 |
| Citations | 598,680 | 596,464 | 596,464 | 55,809,464 | 87,327,296 |
| Dense | 3,864 | 38,608 | 3,864 | 2,043,136 | 1,507,136 |

Reads count the full PSO seeded/refund traversal with A81
carry and the earlier predicate controls. These are nominal
encoded accesses. The 44 builds give 9,576 checked visits
after identical-image reuse. Across 210 dependent seeded/refund
stops, forced projection wins 84, ties 32 and loses 94. With
the strict space decision, 189 stops tie and 21 lose. The only
strict space selection is citations, where a 2,216-byte saving
costs 56.47% more nominal PSO reads. Both the extra work and
the missing wins on aligned synthetic data count against the
byte-only admission policy.

On citations the high cut at seven leaves seven ordinary
suffix planes and a clipped terminal. The scalar full-order
control spends 204,522,456 versus 189,608,392 bytes. The
retained packet count falls from 307,517 to 245,794 edges,
with seven refused plans versus six. The scalar floor
credits only 112 bytes per object, far below the observed
cost on these projected rows. On aligned data every projected
packet already has one label, yet the forced layout still
pays for an entire packet boundary vector. These are separate
opportunities in query scheduling and representation.

```sh
for g in aligned binary drift ontology citations thin pairs skew dense tiny power
do
  python3 -B compose_check.py --graph "$g" --builder "$TMP/stream" \
    --driver "$TMP/prefix" --data "$DATA" --output "$TMP/compose"
done
python3 -B compose_check.py
python3 -B -m unittest test_compose_check
```

## A83. Credit for observed scalar row costs

The A82 citations result exposes a limit of assigning every
retained edge the same scalar lower bound. Direct row projection
buys child ranks and two delimiter selects, which a suffix-only
floor omits. A selective head may pay that penalty repeatedly
before the controller dares to gather a packet.

```text
A69  direct or packet delivery -> suffix floor -> read allowance
A83  completed direct row -> exact charged row reads ─┐
     delivered packet item -> suffix floor ──────────┴─> allowance
                          └─> refund for avoided inverse labels
```

Enable `TL_SUCCINCT_ROOT_CREDIT=observe` on the root refund
controller. Each scalar row checkpoints the encoded-read counter
after planning but before the group boundary and object walk.
Subtract every callback's change to that counter, including
dictionary and owner translation. This gives a certificate of
the exact charged scalar object work over the visited prefix
of the row. Only root streams qualify. Each producer reaches
exactly the same PS ordinals and row boundaries as its no-window
control. Their scalar row walks are stateless, so earlier packet
admissions cannot alter this charge. A stop inside the final row
uses only reads already performed. No replacement scalar walk
or empirical prediction enters admission.

### Proof under arbitrary interruption

Let `P` be planning and packet read costs, `D` the sum of the
observed direct object charges on credited rows, and `R` the
sum of the earlier scalar unit lower bounds over consumed packet
outputs. Put `L=D+R`. Let `B` denote the nominal read count of the
same source mode with windows disabled, at the same stop. The
direct rows and the skipped packet items are disjoint. Every
consumed loaded item would buy at least its unit bound. This
gives `R≤L≤B`, including all stops that leave a partially consumed
packet resident. The only omissions from `D` are conservative,
such as initial direct rows before controller activation.

For each scalar row, the old reservation credits a quarter
of its delivered units. Add only a quarter of the excess direct
charge, rounded down. The old refund is still issued only for
actually consumed packet outputs. Guard and worst-case gather
bounds are unchanged. Within each cursor this maintains
`P ≤ R+L/4` over all planning, loading, consumption and resets.
Adding over interleaved cursors preserves the inequality. Actual
work `A` satisfies `A+R ≤ B+P` because a loaded packet replaces
at least those scalar reads. Thus `4A ≤ 5B`. The proof measures
nominal accesses to stored words, excluding caches, CPU and
allocation. It gives no ratio to a different physical layout.

No per-cursor memory is added. The slot accumulates the new
quarter-excess with the already available reimbursements.
The public counters still separate total lower bound `L` and
refund `R`. Early page and tail acquisition still use their
original conservative checks.

### A83 paired ablation

Builder `ac10ec34b36422870084f6e675951f28e6f5699a` and comparator
`72f64dc2794d19275703220d1915e312ddb2ed66` checked all 9,576
visits against the same A82 image digests. Off and prepaid rows
must equal their earlier receipts in every field. The independent
audit constrains `D` by the non-source, non-planning and non-loading
spending and requires `R` to equal the old scalar floor times the
consumed item count. The first aligned audit incorrectly required
a rank-specific field on scalar arms. Its traceback is preserved
with the private checkout prefix removed. The corrected audit
matches optional rank fields against their exact earlier presence
and values, using the original unchanged aligned receipt.

| Citations full PSO | A69 refund | A83 observed | A69 loaded items | A83 loaded items |
|---|---:|---:|---:|---:|
| Prior projected | 55,809,464 | 48,483,800 | 307,517 | 319,774 |
| Projected and clipped | 87,327,296 | 41,583,144 | 245,794 | 332,069 |

A83 recovers the A82 full-order loss on citations. The 596,464-byte
layout now uses 14.2% fewer nominal reads than the 598,680-byte
layout under the same controller. At 1,024 answers the new
combination spends 644,160 against 561,616 for the original pair.
On ontology's selected clipped image full PSO improves from
9,145,136 to 9,015,888. Full SPO improves from 10,560,656 to
10,182,496. At 1,024 ontology SPO answers, the same image goes
from 404,432 to 406,344.

Over the same 210 dependent seeded/refund stops, observation on
the A82 space-selected image wins 27, ties 179 and loses four,
with a 6.36% largest regression. Comparing the new combination
to the A80 byte gate with A81 carry gives 27 wins, 167 ties and
16 losses. The largest is 14.70% on citations. On forced mixed
images, observation gives 55 wins, 139 ties and 16 losses.
Extra credit can admit a packet just before interruption.
The A83 proof applies relative to the same-image, same-source
scalar control. These observations alone do not support turning
on either switch by default.

```sh
for g in aligned binary drift ontology citations thin pairs skew dense tiny power
do
  python3 -B observed_check.py --graph "$g" --builder "$TMP/stream-a82" \
    --driver "$TMP/prefix-a83" --data "$DATA" --output "$TMP/observed"
done
python3 -B observed_check.py
python3 -B -m unittest test_observed_check test_compose_check test_gather_check
```

## A84. Derive packet boundaries from projection counts

A clipped suffix ordinarily uses a bit vector marking the
first edge of each surviving high packet. On aligned A82 every
packet contains a single label. Neither build nor open needs
to materialize a boundary vector in that case.

```text
A82  d high projections -> m active rows -> start bitmap -> low labels
A84  d high projections -> n active rows ─ identity ──────> low labels
```

For `n` distinct edges and `m(d)` active rows after depth `d`,
every active row contains at least one edge and row lengths
sum to `n`. Thus `m(d)=n` certifies that every length is one.
Counts already computed by the projection profile decide this
exactly. If the criterion holds at one depth, it holds at every
deeper split because each singleton has exactly one nonempty
child. At every such split the next projected level stores
one routing plane and one header, replacing a single ordinary
low plane. The book's final clipped mass is independent of `d`
by A82. Therefore among eligible depths of the marker-free
family the first one is optimal, and each extra depth costs
eight bytes. At depth zero the sole additional word records
the empty projection. At positive depth the saved charge is
exactly `V(n)` compared with A82 at that depth.

`TL_SUCCINCT_TERMINAL=singleton` prices this option on top of
the A82 candidate family. `TLSUCC24` represents the marker-free
shape, including an optional empty high projection. The reader
derives the packet count by validating every high level, and
rejects any disagreement with the edge count. Forward cut and
reverse owner are identity maps. Packet inversion marks every
decoded label as a new group. The A82 reserve bound still applies
because the new arm removes delimiter work. The A60 construction
grant still covers the transient high split vectors. The count
certificate avoids retaining, writing, reading and decoding the
final boundary vector. A positive-depth builder still creates
the last transient start vector as part of the standard split.

### Marker-free controls and limits

The A84 source `5e14ef0f6ca9b5448285d428799557eee8774249`
has 14,868 checked visits on the eleven A82 graphs plus
three controls. Identity gives every object its own subject
on an 18,689-label alphabet. Straddle identifies the first and
last subjects of that relation. Offset drops the last three
labels from aligned. The controller uses the original A69 refund
to isolate layout effects. Existing graphs must match the
entire corresponding A82 trace on all previous arms.

| Graph | A82 selected B | Forced projected B | A84 B | A82 reads | Forced projected reads | A84 reads |
|---|---:|---:|---:|---:|---:|---:|
| Aligned | 16,280 | 16,696 | 14,352 | 9,618,432 | 2,036,096 | 2,000,896 |
| Drift | 16,400 | 17,976 | 15,632 | 9,673,056 | 3,368,808 | 3,364,552 |
| Pairs | 41,624 | 43,544 | 40,904 | 22,102,240 | 1,150,056 | 1,148,200 |
| Identity | 42,272 | 42,880 | 40,232 | 22,285,440 | 1,149,880 | 1,114,792 |
| Offset | 16,280 | 17,872 | 15,528 | 9,620,672 | 2,708,520 | 2,696,048 |
| Straddle | 42,592 | 44,176 | 41,536 | 22,376,992 | 1,156,216 | 1,153,560 |

All reads are full seeded PSO nominal accesses. Most of the
gain against A82 selected comes from making a previously
rejected shape competitive on bytes. On aligned, drift and
offset the forced projected control differs only in delimiter
representation at the same depth. The exact 2,344-byte saving
includes rank rounding. Identity alone uses depth zero.
The six winning synthetic graphs account for 123 wins across
273 dependent seeded/refund limits, with 150 ties and no losses
against A82 selected. Neither real graph chooses this shape.
The result says little about the prevalence of singleton
certificates in independent workloads.

An initial Rust test assumed stride 64 would also succeed for
65 labels per bucket. It failed. One repeated subject per
bucket makes that impossible. The original failed assertion is
retained and the binary case now explicitly checks unchanged
layout. All later tests include that denial.

```sh
for g in aligned binary drift ontology citations thin pairs skew dense tiny power identity offset straddle
do
  python3 -B singleton_check.py --graph "$g" --builder "$TMP/stream-a84" \
    --driver "$TMP/prefix-a84" --data "$DATA" --output "$TMP/singleton"
done
python3 -B singleton_check.py
python3 -B -m unittest test_singleton_check test_observed_check test_compose_check
```

## A58R. Corrective exchange protocol

**Registration failure.** The A58 preregistration identifies
the A53 regular relation as its source. On the initial replay,
the zero-dose source instead produced digest
`43764cc6cc1ea39e3695a9a735493a5137f4a5495b6ec5aaba30945300071e3f`.
The A53 digest is
`2f6bb6c364a1152acd084d4a9e5ed4702a5da77fee0900eb3ae9b80386015c9f`.
Inspection found that `shift_packets.generate` drew one
random bucket per owner and reused it for four lanes.
`lane_packets.generate` draws four independent buckets per
owner after the initial two fixed owners. The first replay
also reached a PSO no-sort path whose layout label failed
the inherited A56 cost check. Neither error can be resolved
by treating these data as the registered experiment.
Retain that run as a correlated negative with a separate
answer audit. Preserve its original tracebacks, digest,
timings, explicit zero savings and uncorrected assertions.

**New prediction and frozen procedure.** A58R keeps the
original numerical prediction, executables, policy, dose
order and ABBA schedule. This is a corrective repetition
after inspecting a failed source, so it cannot serve as
independent confirmation. Start by generating the *exact*
A53 source and verify its SHA-256 before any exchange.
Inspect candidate pairs `(i, i+50,000)` in increasing `i`.
Choose the lane-zero incidence of the first owner and
the lane-one incidence of the second. Skip a pair if either
owner already has the incoming label. This checks the two
destination lanes independently. Unrelated lane equalities
are harmless. Swap the eligible labels and sort only the four
frequent object words within each affected subject. The first
`e` eligible pairs are disjoint and cannot have been modified
before inspection. Both subject and predicate remain unchanged
in every record. The six private edges stay byte-identical.
Every changed row has lane multiplicities `0,1,1,2` in some
order. Thus there are exactly `4e` lane defects, with all row
degrees and label frequencies preserved. Retain the digest of
the selected left owner ordinals in each receipt.

As before, condition on the planner retaining all 256 labels
and the same 100,000 active owners. At positive dose the
predicted gain relative to A56 is `max(0,92024−32e)`.
The final positive prediction at 2,875 is 24 bytes. At 2,876
we predict no image change. Zero must reproduce A56's regular
image exactly. Every different choice, discrepancy, failed
query and refusal remains in its own raw ledger. Run the
original real controls once and the corrected synthetic suite
separately. Use `shift_repeat.py` for the corrected panel.
The registration at `shift_panel.py` remains available with
its original source by default.

### A58 and A58R exchange outcomes

The [original experiment](../bench/vldb/unified/succinct/results/shift-a58-correlated/)
uses registration `ef5a27ee256368a6bf48b0bb44be225972a45b56`.
All nine synthetic runs failed the registration audit. In
all nine, neither layout assigned the intended lanes and
their images were identical. Regenerating their correlated
sources independently confirmed each point answer and all six
ordered digests. This is evidence of design sensitivity,
excluded from the registered exchange curve. The original real
controls were unaffected. Both rejected the chart. On ontology
its component cost 388,744 B against 5,368 B, and on citations
280,536 B against 40,768 B. Their full relation images stayed
at 197,336 and 575,112 B respectively.

The [correction](../bench/vldb/unified/succinct/results/shift-a58r/)
follows `4964f4479bdcbb921606bb4dcffbfe2572a87566` with the
same A58 executables. Every source, six-order digest and point
reference was also regenerated from scratch after measurement.
Each nine-graph suite has 184,320 point calls, 108 ordered
proof visits and 216 timed full scans. The proof checks ordered
SHA-256 and a rolling fold. Timed scans check the fold and the
same nominal work. For point requests the reference checks
output cardinality and fold (cardinality only for COUNT).
All graph ledgers preserve the first probe cycle. The logs
replace absolute temporary paths by `DATA` and `RUNS`.

| Exchanges | Edits | A56 B | A58 B | Saving B | Active join B, old → new | Across lanes B, old → new |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0 | 1,465,760 | 1,465,760 | 0 | 110,448 → 110,448 | 19,385,056 → 19,385,056 |
| 1 | 4 | 1,557,816 | 1,465,824 | 91,992 | 2,425,904 → 124,768 | 3,689,792 → 31,408,912 |
| 8 | 32 | 1,557,816 | 1,466,048 | 91,768 | 2,425,880 → 137,168 | 3,689,792 → 31,496,928 |
| 64 | 256 | 1,557,816 | 1,467,840 | 89,976 | 2,425,808 → 149,456 | 3,689,792 → 34,521,088 |
| 512 | 2,048 | 1,557,816 | 1,482,176 | 75,640 | 2,425,112 → 161,808 | 3,689,392 → 39,468,320 |
| 2,048 | 8,192 | 1,557,816 | 1,531,328 | 26,488 | 2,423,816 → 169,920 | 3,688,312 → 57,094,904 |
| 2,875 | 11,500 | 1,557,816 | 1,557,792 | 24 | 2,421,408 → 174,256 | 3,687,752 → 66,454,744 |
| 2,876 | 11,504 | 1,557,816 | 1,557,816 | 0 | 2,421,368 → 2,421,368 | 3,687,752 → 3,687,752 |
| 4,096 | 16,384 | 1,557,816 | 1,557,816 | 0 | 2,423,528 → 2,423,528 | 3,686,712 → 3,686,712 |

The last two columns sum nominal immutable reads over the
128 active forward intersections and 128 cross-lane reverse
intersections of one probe cycle. Every repeat has identical
counters. The component above the existing 300,096 B payload
and 25,088 B samples costs 1,056 + 32e B against 418,264 B
for the independent alternative. Thus a single exchange
changes the zero-dose image by only 64 B under A58. The
counterfactual proposal at 2,876 costs eight bytes too much,
in agreement with the observed rejection. Each admitted
chart recovered all 400,000 lane entries.

The low forward work hides real reverse regressions. At 2,875
exchanges the median over the two within-run active-join
p50s goes from 25,896 ns to 604 ns. For cross-lane joins it
goes from 29,687 ns to 72,187 ns, with corresponding p99s
33,292 and 79,812 ns. Those summaries omit only the first
cycle of each build. At that dose the two-build median of
`build_ns` is 154.35 vs 152.05 ms, median process peak RSS
80,912,384 vs 82,698,240 B, and the six complete visits
cost 670,128,656 vs 763,961,104 nominal B. The corresponding
medians are 687.35 and 721.63 ms. Every admitted change
raised total full-scan reads by about 14%. At 4,096 even
the identical images gave full-scan observations of 698.19
vs 957.97 ms. Local elapsed time is diagnostic on this
shared host. A byte-only gate is insufficient for a mixed
workload.

```sh
python3 -B -m unittest test_shift_packets test_shift_regular
python3 -B shift_correlated.py --replay
python3 -B shift_repeat.py --replay
python3 -B shift_repeat.py --builder "$MAIN58" --driver "$PROBES58" \
  --sweep "$SWEEP58" --output "$EMPTY"
```

## A69 10M split follow-up. Pages and full scans

The [39 process jobs](../bench/vldb/unified/succinct/results/signed-a69.jsonl)
and [execution log](../bench/vldb/unified/succinct/results/signed-a69.log.txt)
use registration `4427bd1f4906feedfebc36288207a35a857f730a`
and source `62423a863ad77ea7a67fdc8d74451e5c9bb33fa6`.
All 260 ordered proofs and 520 timed folds matched. There
were no timeouts, skips or failed jobs. After measurement,
regenerating the oracle from the original 10M SPO stream
matched every case including the fixed predicates and miss.
The earlier A51 image digests reproduced exactly.

| Layout | Payload B | Navigation B | Framing B | Core B/triple | Build ms | Process peak B |
|---|---:|---:|---:|---:|---:|---:|
| Hierarchy | 23,827,240 | 3,049,664 | 168 | 2.6877072 | 1,546.82 | 814,825,472 |
| Moved | 23,015,864 | 2,611,312 | 12,624 | 2.5639800 | 1,785.81 | 843,644,928 |

The relation includes role alphabets over the input IDs.
Neither number includes an RDF string dictionary or server.
The build is one observed `build_ns` value per image. Time
columns below give the two-observation median per visit on
an open image. Cache state and local co-tenancy were
uncontrolled. All byte counts in the visit tables measure
nominal immutable reads, independent of elapsed observations.

### Page comparisons

| Reader | 16,384 SPO B | ms | 16,384 PSO B | ms |
|---|---:|---:|---:|---:|
| Hierarchy scalar | 16,975,736 | 17.89 | 6,456,152 | 4.84 |
| Moved scalar | 918,115,400 | 927.93 | 176,447,104 | 117.34 |
| Moved eager | 14,519,520 | 16.92 | 4,946,584 | 4.31 |
| Moved frontier | 15,700,512 | 20.41 | 5,106,096 | 4.30 |
| Moved staged | 12,723,584 | 15.55 | 5,056,944 | 4.50 |
| Moved cached | 7,858,328 | 11.89 | 1,488,064 | 2.49 |
| Moved prepaid | 10,998,816 | 14.51 | 1,670,856 | 2.45 |
| Moved refund | 9,738,456 | 10.71 | 1,652,272 | 2.56 |
| Moved bulk | 61,701,320 | 615.23 | 61,700,736 | 635.99 |

Refund reaches just eight predicates out of 128 on that
SPO page, plans 12,480 moved-column probes and seeds 1,560.
On PSO it reaches a single predicate. It reconstructs
9,617 and 10,128 labels in windows for 8,507 and 7,740
deliveries respectively. Unconsumed labels are paid for.
The worst isolated one-row fixed query is an important
negative. With predicate 500008, hierarchy scalar spends
1,256 B and 4.0 µs. Moved refund spends 118,656 B and
163.6 µs. Even without a window or a seeded heap, the first
group must establish ordered membership across the moved
columns. Across the twenty shared scalar cases, refund beats
hierarchy scalar on reads six times, ties once and loses
thirteen times. The improvement at 16,384 does not extend
uniformly to short limits.

### Complete comparisons

| Reader | 10M SPO B | ms | 10M PSO B | ms |
|---|---:|---:|---:|---:|
| Hierarchy bulk | 74,049,328 | 594.82 | 42,443,440 | 531.29 |
| Moved bulk | 94,587,344 | 716.73 | 62,981,456 | 668.69 |
| Moved staged | 5,881,176,512 | 8,044.43 | 5,889,524,608 | 5,629.28 |
| Moved cached | 1,617,239,240 | 2,235.84 | 1,625,587,336 | 2,041.15 |
| Moved refund | 2,759,532,008 | 4,051.45 | 2,767,880,104 | 3,440.13 |

Neither scalar nor eager was scheduled to exhaustion. The
two full refund visits reconstruct and deliver 7,398,845
labels in windows each. Their temporary peak counters are
861,076 and 549,368 B. Across the two 25-case timed refund
processes, peak RSS was 57,556,992 B. The moved bulk processes
had peak RSS 113,508,352 B for ten cases each. Their work and
process sizes differ, so comparing process CPU totals would
confound coverage with algorithm choice.

| Fixed PSO | Rows | Hierarchy window B | Moved cached B | Moved refund B |
|---|---:|---:|---:|---:|
| 500001 | 4,000,000 | 243,382,200 | 344,979,984 | 345,107,536 |
| 500008 | 260,000 | 28,975,400 | 50,691,616 | 124,414,200 |
| 500099 | 10,000 | 2,398,192 | 3,121,496 | 5,030,448 |

Across all 25 scopes with the same image, staged source and
continuation, refund saves reads on thirteen and ties on twelve
against windows disabled. It saves on eleven and ties on
fourteen against prepaid. Against unguarded cached it ties
on eleven and loses on fourteen, by as much as 2.45× at
500008. The 5/4 bound protects the staged comparison alone.
A method that continues to issue small inversions to exhaustion
misses a cheaper way to finish large scans. A future test must
price a transition to bulk reporting, including any replay
and the cost of abandoning a partially decoded window.

## A85. Paid completion with the source cursor still live

**Question.** Can an interrupted traversal move to bulk
reporting once the frontier has already paid a comparable
cost? A69's last 10M experiment motivates a direct comparison.
This first protocol buys the entire retained object component,
including previously delivered rows and unrelated predicates.
It reuses the live SP or PS source cursor and the moved-column
merge. It keeps a volatile PS-to-object map for the rest of
this one call. It never serializes a second order.

```text
Before     source cursor -> next PS group -> scalar or packet ---> output
                      moved-column heads ------------------ merge ^

After      source cursor -> next PS group -> same frontier until paid
                                            | invert retained O once
                                            | retain labels and cuts
                                            v
                      continued PS groups -> transient slice ---> output
                      original heads ---------------------- merge ^
```

The classical rent-or-buy threshold is well studied in
[online algorithms](https://nerva.cs.uni-bonn.de/lib/exe/fetch.php/teaching/ss20/vl-aau/lecturenotes01.pdf).
[Partial and full wavelet-tree decoding](https://www.sciencedirect.com/science/article/pii/S0166218X18303974)
are also prior work. The design issue here is how to estimate
a valid inverse for mixed projected, clipped and detached
relations while preserving source and direct-column progress,
memory admission, stopping semantics and observable accounting.

### Cost certificate

For `n` retained labels in `m` retained groups let
`P(a)=8 ceil(a/64)`. A full matrix layer uses at most
`P(n)` immutable bytes. For a clipped terminal interval of
length `h`, first scatter its `P(h)` bytes in terminal order
into zero-initialized label words. Undo the remaining stable
partitions in reverse order with their shifts increased by
one. A high projected level then merges whole row packets.
Convert from clipped codes only once, after the last merge.
This works across coarse buckets because every complete
period has the same paired-prefix mask and label stride.
An incomplete final bucket is a prefix of that period.

For a projected level with `r` parent groups, charge
`ceil(r/64)` times 0, 16, 32 or 56 B for both, choice,
branch or ternary routing, respectively. If the innermost
packet starts are stored, add `512+16(ceil(n/64)+2)` B
for one delimiter select and two possibly unaligned runs.
Higher delimiter sets are query-local. For a flat inverse
charge just `P(n)` B for the stored starts when `m<n`.
Every group is nonempty. Thus `m=n` implies unit offsets
and the offset array can be omitted. These terms sum to
the read quote `Q`. No estimate depends on the future stop.

Write `V=8(ceil(n/64)+ceil(n/512))` when high levels exist
and zero otherwise. The held arrays cost `H=4n+4(m+1)[m<n]`
bytes. The admitted peak is

```text
max(4(n+floor(n/2))+2V, H+V).
```

The merge scratch holds only the shorter child. At most two
successive start vectors overlap. Drop this scratch before
building the offsets. Reserve the entire peak alongside all
pending windows, directories, signed-program storage and
head growth protection. Refusal changes no frontier state and
is final for that visit. Even a successful transition keeps
prepaid packets charged until released, including unused
tails. These are dynamic array bounds. The process, image,
comparator oracle and bytes in the page cache have separate
costs.

### Interruption guarantee and exclusion

Fix a source, layout, query bounds, callbacks agreeing on the
stop position, window policy and grant. Let `F` be the nominal
immutable read count of this exact frontier through a stop.
At each retained group boundary let `T` count already paid
immutable reads for this object path. Exclude all callback
work, including any direct-column advancement and ID
translation. For β in {1,4}, buy only at the next retained
group when `T≥βQ`. Then the observed purchase costs `A≤Q`.

Until purchase all calls match. Afterward only the retained
object walk changes. The original source labels arrive in
exactly their original order. Each incoming PS group indexes
the same sorted list and the same moved-column queue, and a
stop inside either list terminates immediately. The map
requires no further immutable reads. Held storage cannot
change which signed heads fit, because their maximum future
allocation including overlap remains reserved. Thus, at any
interruption, including one during the first group after a
purchase,

```text
reads ≤ F + A ≤ F + T/β ≤ (1+1/β) F.
```

Without purchase the reads equal `F`. This guarantee is
against a matched frontier, including its speculative packet
cost. A 5/4 bound against a refund frontier does not imply
a 5/4 bound against that frontier's scalar predecessor.

For just the billed object work, suppose the purchase is
affordable whenever the threshold is reached. Let `Δ` be
the largest single group charge observed before the switch
or stop. The last paid group can overshoot the threshold
by at most `Δ`. Total object bills are therefore also at
most `(β+1)Q+Δ`. This statement compares to a quoted full
inverse, which may cost more than a specific measured
inverse. There is no factor-two conclusion against the best
of the two procedures. A single group of 1,025 labels in
the flat scalar test costs more than 16 times the quote,
and no second group exists at which to switch. A stricter
guarantee needs finer checkpoints. Neither bound applies
to CPU time, heap traffic or a different access order.

### Controls

Use `TL_SUCCINCT_REPORT=off|eager|match|quarter` with
`TL_SUCCINCT_CONTINUATION=root` or a detached continuation
with accounted windows. Match and quarter use β=1 and 4.
Eager forces the first eligible group to attempt purchase
without a read guarantee. Off remains the default. The
[comparator](../bench/vldb/unified/succinct/report_compare.rs)
calls the four policies on the same opened image. The
frontier cannot see the comparator's expected limits.
Use `seeded` for unsigned snapshots and `staged` for
detached ones. Staged uses the ordinary image reader with
extra room reserved for the serialized image. The detached
reader's heap metadata is outside the traversal grant.

```sh
cd bench/vldb/unified/succinct
rustc +1.100.0 --edition=2021 -Dwarnings -O -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' report_compare.rs -o "$OUT/report"
"$OUT/report" seeded spo "$IMAGE" "$N" 67108864 '*' 1,31,1024 full proof < "$SPO"
```

### A85 evidence and limits

[All 5,200 visits](../bench/vldb/unified/succinct/results/report-a85/)
matched independently ordered physical triples, including full
SPO and PSO, fixed predicates and strict stops. The driver
source is `836325c62c22cd868df5f991a8c11c2acbe0c96f`.
The A82 builder supplies unsigned images with the prior
multi-pivot support policy, with and without clipped object
composition. The A69 builder supplies detached images. All
overlapping real controls match the read counts in A83 or
A69 respectively. Four synthetic fixtures retain the A69
stress cases. Timing was disabled for these trials.

The following complete visits use the refund controller.
Each policy has the same image as its control. Units are
nominal immutable bytes. Eager here buys the object report
at the first eligible group. The older A69 eager arm instead
constructs moved-column heads at the first group.

| Graph and order | Layout | Off | Eager | Match | Quarter |
|---|---|---:|---:|---:|---:|
| Ontology SPO | Composed | 10,182,496 | 4,922,824 | 5,057,672 | 5,478,656 |
| Ontology PSO | Composed | 9,015,888 | 5,233,384 | 5,368,568 | 5,792,640 |
| Ontology PSO | Detached | 22,249,824 | 15,770,928 | 15,950,112 | 16,487,360 |
| Citations PSO | Unclipped | 48,483,800 | 18,748,976 | 19,742,088 | 22,723,616 |
| Citations PSO | Composed | 41,583,144 | 18,737,304 | 19,796,344 | 23,081,952 |
| Citations PSO | Detached | 58,307,744 | 24,758,064 | 25,652,888 | 28,327,760 |

Citations has one predicate, so a full SPO visit and a
full PSO visit have the same physical triple order.
On its composed image, the PSO match policy charges 1,059,040 B
over 102 groups, buys for 852,464 B against a quote of
1,046,224 B and delivers 350,888 labels after purchase.
The peak array reservation is 2,216,216 B including live
state. On detached, it buys 306,896 retained labels and
delivers 305,083 of them, with peak 1,929,640 B. On ontology
the fixed predicate ending in 5069 has 2,475 hits, but the
unclipped reader purchases 71,496 labels. A prior window
still contains 124 unconsumed labels at that switch.
Read savings alone cannot establish that reconstructing
unrelated predicates is worthwhile.

For the 71 dependent ontology limits and predicates on the
composed image, match saves reads on 33, ties on 28 and loses
on 10. At unbound PSO 512, 195,304 B becomes 301,048 B.
Quarter saves on 16, ties on 51 and loses on four. On the
39 analogous citations cases, match saves on 18, ties on
18 and loses on three. SPO 2,048 rises from 1,239,512 B to
2,012,424 B. Quarter saves on 12 and ties on 27. Eager can
charge 852,552 B against the one-row 1,032 B on this same
image. The middle pages around the threshold and the cost
of full inverse construction remain targets for follow-up.

Each `offer` stores the quote, paid reads, prior rent, largest
group rent, peak and held array requirements, total retained
edges, reported groups, delivered retained labels, denial
indicator, abandoned window labels and rented groups. The
accompanying `trace` retains the A69/A83 counters. After
purchase no further label is billed to a speculative window.

```sh
python3 -B report_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report"
python3 -B report_check.py --data "$DATA"
python3 -B -m unittest test_report_check
```

## A86. Reuse role ranks paid for by translation

On the citations A85 composed PSO traversal, a 19,796,344 B
visit rents 1,059,040 B and purchases 852,464 B. The source
meter is zero. Almost all remaining reads go through the role
alphabets after the report has already resolved object codes.
This observation suggests testing translation separately from
any change to the object walk.

```text
Prior   object ordinal i -> bitmap select(i) -> expose only its ID
A86     ordinal i -> last certified interval -> optional bucket lookup
                      miss -> same select(i) -> certify word and interval
                                                 -> recover ID
```

The ordinary 64-bit select procedure already obtains the
complete word `W` containing position `x=select(i)`. Let
`r=i−popcount(W below x mod 64)` and `c=popcount(W)`.
This word and its physical index certify all role ordinals
in `[r,r+c)`. Return the position of bit `j−r` in that
word, plus its physical base, for any such ordinal `j`.
Elias–Fano uses this operation on the upper vector and
retains its usual packed low lookup. An alphabet described
by omissions can instead keep the interval on which all
tested partition inequalities hold. The partition count is
constant there, even when several omissions coincide.
Uncompressed lists and arithmetic progressions use the
existing lookup. These are standard rank/select primitives.
See [Engineering Compact Data Structures for Rank and
Select](https://www.pasta-toolbox.org/assets/publications/spire_2022.pdf).

**Translation modes.** `TL_SUCCINCT_ROLE=last` keeps the
last interval for each role. A selector miss exposes the
same payload word used in the scalar procedure. The optional
`table` mode adds 256 sets of four entries for objects.
Each entry stores the payload, first rank and physical word
number in 16 bytes. Index by the last rank of a certificate,
`floor((r+c−1)/64) mod 256`. A hit for ordinal `j` implies

```text
floor(j/64) ≤ floor((r+c−1)/64) ≤ floor(j/64)+1.
```

Thus even across a boundary, probing two sets suffices,
without keeping duplicate entries. The exact rank interval
guards all collisions. Insert on miss, evict the oldest
of four entries in that set. A nonrepresentable coordinate
declines insertion. S and P keep one interval each.
`held` performs exactly the allocation of table but uses
only last. Off is the default.

**Claim.** Relative to the identical translator using only
one previous ID per role, last cannot increase immutable
reads at any stop. Every changed code takes either its
existing path or a certified shortcut. For table versus
held, the last intervals always coincide. A table hit
installs the identical interval that a select would have
returned. Induct on changed codes. Thus these two comparisons
cannot add immutable reads, although the cache adds work in
ordinary memory. This is conditional on the identical object
and source plan. Held and table both debit 16,384 B from the
traversal grant before any window or completion admission.
If the grant cannot support the table they both use last.
There is no read guarantee for a comparison with a different
effective traversal grant. The A85 trigger excludes translation
reads, so changing how IDs are recovered cannot give the
report an earlier payment on a fixed plan.

**Scope.** No image change, query result cache or scratch
survives a visit. A direct table test crosses the final
rank bucket and forces repeated aliasing. Additional tests
check denial at 4,095 slots, exact admission at 4,096 slots,
Elias–Fano and consecutive missing positions, and the same
source, purchase and continuation traces across all modes
on signed and unsigned fixtures. The fixed last intervals
are part of the local cursor. The optional heap reservation
is included in the reported peak. A nominal read bound
does not establish that two set probes and an in-word select
are faster than an ordinary lookup on a particular processor.

### A86 paired translation controls

The [15,600 new visits](../bench/vldb/unified/succinct/results/roles-a86/)
repeat A85 at `c68b84fa2ee056be8951380aea4ff5977a78e348`.
The checker verifies the independently ordered keys, graph and image
identities, identical A85 purchases and identical continuation work
apart from the table reservation. This compares last, held and table
against the previous A85 archive on six graphs. It includes every
previous stop, fixed-predicate scope, layout and purchase policy.
The last and held counts agree throughout. Table never charged more
immutable reads than held. Every visit was untimed.

Complete visits with the refund controller give the following
nominal immutable bytes. The first and last columns disable the paid
completion switch to separate the two contributions.

| Graph, order, layout | Both off | Match | Match and last | Match and table | Table only |
|---|---:|---:|---:|---:|---:|
| Ontology SPO composed | 10,182,496 | 5,057,672 | 3,808,888 | 332,056 | 5,456,880 |
| Ontology PSO composed | 9,015,888 | 5,368,568 | 3,681,776 | 424,056 | 4,071,376 |
| Ontology PSO detached | 22,249,824 | 15,950,112 | 14,263,320 | 11,005,600 | 17,305,312 |
| Citations PSO composed | 41,583,144 | 19,796,344 | 16,709,560 | 1,950,560 | 23,737,360 |
| Citations PSO detached | 58,307,744 | 25,652,888 | 22,566,104 | 7,807,104 | 40,461,960 |

At all ontology and citations stops, including both window policies
when present, match and table together save on 452, tie on 50 and
lose on 48 against both off. These 550 cases reuse inputs and stops.
The cost of premature completion remains visible. On the unclipped
citations SPO page ending at 2,048 with windows off, the combined
cost rises from 1,121,792 B to 1,872,144 B. On the unclipped ontology
PSO page ending at 512 with windows off, it rises from 230,160 B to
358,032 B. Against match alone, table saves on 500 of the same 550
cases and ties on 50. There is no evidence here for a default change.

The `roles` vector records heap bytes, S/P/O changes, S/P/O last
hits, additional table hits, installations, evictions, immutable low
reads and total immutable translation reads in bytes. In the composed
citations PSO visit, the 352,768 object changes include 44,860 last
hits, 307,466 extra table hits, 442 installations and nine evictions.
At two sets of four 16-byte entries per probe, the 307,908 probes
could inspect up to 39,412,224 B of reused scratch, in addition to
initialization and moves at installation. These bytes are outside
the immutable read metric. Processor, cache and latency effects
require separate evidence.

Build the driver from the A86 source in the succinct directory,
with the same two earlier builders as A85. Use an empty output
directory when regenerating. The third command validates the
committed archives.

```sh
rustc +1.100.0 --edition=2021 -Ccodegen-units=1 -O -Dwarnings \
  --cfg 'feature="frontier_trace"' report_compare.rs -o "$OUT/report-a86"
python3 -B role_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report-a86"
python3 -B role_check.py --data "$DATA"
python3 -B -m unittest test_role_check test_report_check
```

## A87. Read a sparse subtree in physical order

A85 can buy the retained component but sometimes reconstructs
unrelated predicates. A69 can buy a short packet yet applies
many independent ranks as source positions diverge. This
experiment starts with a complete consecutive group window
admitted by A69. It changes how the low object layers inside
each projected leaf are visited. No new stored bits are needed.

```text
A69  consecutive slice -> rank endpoints -> recurse separately
                                            -> merge child labels
A87  consecutive slice -> increasing selected positions per layer
                      -> carry or sample at each gap -> stable split
                      -> read the active terminal words
                      -> undo decisions from low to high
```

The [wavelet matrix](https://www.sciencedirect.com/science/article/pii/S0306437914000945)
already encodes stable binary partitions. Left-to-right
level-wise batched queries already appear in
[Made of Bits](https://archive.yuri.is/made-of-bits/).
The narrower question tested here is whether a minimum-cost
gap schedule under the exact packed directory tariff and a
reversible decision stream can reduce the cost of partial
object reporting. We do not claim priority for the traversal.

**Routing invariant.** Suppose the current selected positions
are strictly increasing. For each position `i`, let `a` be the
number of ones before it, and `z` the number of zeros in the
whole level. A selected zero maps to `i−a` and a selected one
maps to `z+a`. Within each digit the images increase strictly.
Write zero children forward and one children backward, then
reverse just the latter run. The next positions are again
increasing. Save the selected decisions in this level's input
order and the split point. The terminal digit, if clipped, is
available at exactly the positions inside its paired interval.
Read each relevant final word once, leaving absent digits zero.
Walk the levels backward. At each decision take the next label
of the indicated child, add the corresponding bit and restore
the parent position. Induction in reverse depth gives the
original pointwise labels, including repeated labels. A clipped
book converts the resulting codes before any high base is added.

**Exact tariff for a layer.** This claim is restricted to the
two prefix operations in the reader. One operation counts
payload words forward from the previous touch. The other uses
an absolute directory sample plus the preceding even payload
for an unaligned two-word lane. A sample covers eight words
and remains available through its block. Either operation must
read the touched payload. No backward counting, deductions
from special data values or simultaneous purchases of unrelated
blocks are permitted in this comparison.

Let `j` range over increasing distinct touched word indices.
Let `g(j)` count the skipped words after the previous touch,
starting at zero for the initial position, and `e(j)=j mod 2`.
The exact minimum number of inspected 64-bit words is

```text
#touched + Σ [g(j)>0] e(j)
         + #blocks containing a j with g(j)>e(j).
```

For a positive gap before an odd word, both operations pay
for the immediately preceding even payload. The mandatory
even payloads of different gaps are disjoint. Whenever a gap
exceeds that unavoidable charge, at least one additional word
is needed, either a skipped payload or the block's sample.
A skipped payload is local to a single gap and a sample
serves only its own block. The implementation carries across
a free or mandatory gap, buying the sample at the first
larger gap in each block. This reaches the bound online.
The two-state offline dynamic program in `bits/packet.rs`
checks all 65,536 subsets of 16 words spanning two blocks.

**A priori admission.** A layer of length `N` inspecting `k`
positions pays at most `8 ceil(N/64)` bytes, by comparison
with uninterrupted forward counting, and at most `24k` bytes
by independent ranks. At depth `d`, a consecutive initial
slice maps to at most `2^d` intervals. Each interval of
length `t` touches at most `floor(t/64)+2` words. Positive
gaps occur only at interval starts and add at most two words
each. Thus a third bound in bytes is `32·2^d+floor(k/8)`.
A clipped final plane of length `H` costs at most
`8 min(k,ceil(H/64))`. Packet markers, projection boards
and cut reads keep their earlier charges.

For an identical low slice this tariff never exceeds that of
the recursive reader. Each of its nonempty large intervals
reads every overlapping word and ranks its start, except
that rank at zero is free. A scalar subproblem reads the
payload and pre-rank at every selected position. Charge each
new touched word to an old touch there. A positive gap begins
a new old interval or a scalar route, each paying the required
pre-rank. The terminal sweep touches a subset of the previous
multiset of clipped words. High-level reassembly is unchanged.
There is **no end-to-end dominance claim**. Cheaper slices
can pay for larger future windows and can delay an A85 switch.

**Accounting and controls.** For `k` labels and `b` low
layers the reservation is `8k+8b ceil(k/64)` bytes. Two u32
arrays carry positions, then labels. The decisions are reused
across leaf projections and released before the next packet.
A fixed 31-entry split array is on the stack. For `W` grant
words of eight bytes, capped at the prior 512 KiB, the largest
fitting `k` is
`64 floor(W/(64+b))+max(0,W mod (64+b)−b)`.
After decoding only `4k` bytes remain until consumption.
A packet with low layers charges all its positions to
`sorted` once for the stable radix permutation. `buffered`
charges routing writes, reversal, temporary decisions,
terminal and inverse writes, code conversion and the prior
group assembly. These counters make additional work visible
even when fewer immutable bytes are inspected.

`TL_SUCCINCT_PACKET=held` reserves the same space and runs
the recursive reader. `sweep` uses the new reader with the
old admission bound. `priced` additionally takes the minimum
of the three bounds above. Other settings preserve recursive
decoding and the old grant. The guards from A69 remain,
including dense low ranks, at most `2^32−1` edges and at
most `2^31` object IDs. A72 sparsification applies to
source support only. The clipped reader still requires
`TL_SUCCINCT_TERMINAL_GATHER`. The initial
[failed control](../bench/vldb/unified/succinct/results/packet-a87/first-failure.txt)
set both direct and carry to sweep, eliminating their expected
difference. The revised test compares recursive direct and
recursive carry explicitly, then checks held, sweep and priced
on each identical slice. It requires a strict saving for
carry and a distinct strict saving for sweep.

A second [failed check](../bench/vldb/unified/succinct/results/packet-a87/failed-root-tests.txt)
found three unsigned root tests requiring zero sorted positions.
The inspected traces contained exactly 7,734, 64 and 248 stable
radix placements. The oracle now requires precisely the loaded
position count when the selected low layers are swept, otherwise
zero. The older prefix comparator still requires zero sorted
positions and rejects an explicit packet override up front.
Use `report_compare.rs` for these experiments.

### A87 paired packet controls

The [three new arms](../bench/vldb/unified/succinct/results/packet-a87/)
contain 15,600 untimed visits from `5e7c95c92636535d4cb34ccc9291bb6403b970ff`.
The unchanged control is the A86 table archive. All physical
keys matched their independent tapes. Every visit retained
the same translation ledger. A verifier rejects uncharged
packet sorts, false refunds and altered role counts.
The default independent suite passed 244 checks. Five
forced projection configurations passed 131 checks each.

With paid completion off and refund windows on, the following
PSO requests charged these nominal immutable bytes. The
recursive and held arms differ only in the admitted scratch
reservation. The threshold at which a short window fits can
thus change even when both readers perform the same operations.

| Graph, layout | Limit | Recursive | Held | Sweep | Priced |
|---|---:|---:|---:|---:|---:|
| Ontology composed | 2,048 | 445,664 | 445,664 | 323,824 | 323,824 |
| Ontology composed | 16,384 | 1,491,384 | 1,491,384 | 564,024 | 564,024 |
| Ontology composed | 71,496 | 4,071,376 | 4,071,376 | 897,336 | 897,336 |
| Ontology detached | 71,496 | 17,305,312 | 17,305,312 | 13,738,464 | 13,738,464 |
| Citations composed | 2,048 | 1,154,728 | 1,154,728 | 1,150,896 | 1,150,896 |
| Citations composed | 16,384 | 5,707,248 | 5,707,248 | 4,715,480 | 5,199,632 |
| Citations composed | 352,807 | 23,737,360 | 24,189,144 | 10,456,136 | 10,930,312 |
| Citations detached | 352,807 | 40,461,960 | 40,451,376 | 22,405,472 | 22,405,472 |

On complete composed PSO, ontology's packet loads alone fall
from 3,691,232 B to 517,688 B against held. Under sweep its
70,794 stable placements, 2,757,887 buffered units and
220,888 B peak compare with zero, 987,250 and 225,784 B.
Citations' load reads fall from 11,353,720 B to 5,878,592 B.
Its 347,202 placements, 10,252,463 buffered units and 474,448 B
peak compare with zero, 5,234,432 and 401,936 B. The increase
in local work is substantial. We have no CPU or I/O latency
result for these policies.

Across the two real fixtures' 330 dependent refund stops with
completion disabled, sweep saves against held on 168, ties on
159 and loses on three. Unclipped citations SPO 16,384 rises
from 5,468,592 B to 5,666,688 B. Load reads decrease from
1,459,664 B to 965,568 B, yet only 8,042 of 12,342 selected
labels are consumed, down from 9,523 of 9,625. On the four
synthetic fixtures all 450 such comparisons tie. The real
cases expose behavior invisible in these controls.

Purchasing the complete inverse can dominate both. With A85
match, composed PSO on ontology stays at 424,056 B because
no packet is loaded before completion. Citations moves from
1,950,560 B to 1,946,728 B. Across all 330 real match cases,
sweep saves on 56, ties on 264 and loses on ten against held.
The worst ontology regression is from 286,808 B to 292,728 B
on composed predicate 1152921504606885071 at 512. The old
controller loads 64 labels before the sale, the new one 161.
The tighter tariff also has counterexamples. On composed
citations at 8,192 with quarter, priced spends 5,061,216 B
against sweep's 3,673,528 B. It crosses `4Q` and buys an
852,464 B inverse to deliver only 53 remaining labels. These
outcomes argue for separating physical decoding from changes
to the payment schedule.

Use the A86 command with A87 sources and `report-a87` as
the output executable name, then run the following.

```sh
python3 -B packet_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report-a87"
python3 -B packet_check.py --data "$DATA"
python3 -B -m unittest test_packet_check test_role_check test_report_check
```

## A88. Resume inside an interrupted group

A85 can finish an entire costly row before considering
payment. A88 makes the debit visible at each retained
callback. The source order, upper owner, low packet and
detached merge are all at their original positions. Only
the active group needs a suffix offset, even when it is
interleaved with lower direct objects.

```text
A85  row -> account all retained work -> consider next row
A88  row -> expose retained label -> forward lower heads, then label
          -> stop requested externally                 -> return
          -> unpaid or denied                          -> continue
          -> paid and scratch available                -> unwind once
             -> buy the retained inverse -> skip accepted prefix
             -> resume through the same ordered merge
```

`TL_SUCCINCT_REPORT=callback` uses one quote of payment.
`callback-quarter` uses four. These alternatives are
independent of the translation and packet settings. In
`report_compare.rs` set `TL_SUCCINCT_CHECKPOINT=callback`
to replace the two threshold arms, preserving the off and
eager controls. The switch remains opt-in. It buys the
same complete retained inverse as A85, so all replayed
labels and untouched predicates remain charged.

**Invariant.** Within a group let `h` count retained labels
already delivered. The current detached head is always
the smallest still-unreported direct label, if one exists.
Before sending retained label `x`, send exactly those
direct labels smaller than `x`. If the receiver stops
there, no payment is attempted. If it accepts `x` and
continues, increment `h` and test payment using immutable
reads outside this callback. The source cursor, translation
and detached merge work contribute no funds. A successful
test first checks capacity after all live reservations and
protected future head growth. It interrupts the retained
reader without further reads. Unwinding can release a packet,
and cannot increase the reservation. The corresponding
purchase therefore fits. Restoring group `r` from the inverse
and continuing at offset `h` presents exactly the next
retained label to the unchanged merge. If `h` already equals
the group length, drain only the remaining direct heads.
A failed memory test leaves the scalar or packet visit
uninterrupted and disables later payment.

**Guarantee.** For the matched reader let `F` be the
retained rental cost through the requested stop, `Q` the
quote, `A≤Q` the measured inverse cost and `β∈{1,4}` the
threshold multiplier. Include group boundaries and accepted
retained callbacks as checkpoints. Write `Δ` for the largest
increment of charged rental between consecutive checkpoints
through purchase. When a purchase occurs, its rent `R` has

```text
βQ ≤ R ≤ βQ + Δ,   R ≤ F
R + A ≤ min((1 + 1/β) F, (1 + β) Q + Δ).
```

The proof uses the first checkpoint that can interrupt the
scan. Its predecessor had rent below the threshold. An
external stop suppresses interruption even at equality. If
there is no purchase the reader pays exactly `F`. The
frontier-relative bound extends to total immutable reads
because the other contributions follow the same trajectory
through the switch and cannot increase afterward. The second
term compares with the quote. An immediate buyer may cost
less than its quote. A single packet load or sparse first
seek can still be expensive, and peak memory failure can
prevent a purchase. There is no constant CPU bound here.

The callback receipt's `offer` keeps A85's fields, with
the largest checkpoint increment replacing the largest
group. The split group is counted only in reported groups.
Its delivered count excludes the prefix. `events` records
attempted retained callbacks before purchase, actual retained
deliveries before purchase, skipped labels in the split group
and largest whole or partial group rental. A lower direct
label can stop before a retained callback is delivered. A
purchase just after the last accepted ordinal can leave the
entire inverse unused.

**Boundary witness.** The [one-group test](../bench/vldb/unified/succinct/results/callback-a88/long.txt)
has 1,025 distinct objects. A85 pays 225,456 B and gets
no second group. With `Q=1,632` B, the new reader crosses
at ordinal count 10 and pays 1,760 B plus 1,632 B, or
at 37 and pays 6,680 B plus 1,632 B under quarter.
The largest increments are 176 B and 184 B. The test stops
exactly at and immediately before and after each checkpoint.
At a grant of 6,144 B it preserves every control read.
At 6,148 B the purchase fits exactly. Another test bisects
the first purchase on a signed detached image and checks
45 adjacent stops per source order.

```sh
rustc +1.100.0 --edition=2021 -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="frontier_trace"' --test main.rs -o "$OUT/test-a88"
"$OUT/test-a88" --test-threads=1 --nocapture tests::report
```

### A88 translation and continuation replay

[All 15,600 untimed visits](../bench/vldb/unified/succinct/results/callback-a88/)
from `47f372197b289bdb02629f87c835b3c6b06c07eb` matched the
strict physical tapes. They use table translation and the
three packet settings off, sweep and priced. The unchanged
group arms are in A86 for off and A87 for sweep and priced.
Each comparison retains the same translation work. Off and
eager purchase controls still match every original counter.
The independent harness passed 246 default checks and five
forced 133-test runs. The receipt suite passed ten checks.

With recursive packets and A85 match, the 550 dependent
real stops give 232 read reductions and 318 ties, including
both window settings whenever available. Quarter gives
115 reductions and 435 ties. There are no read losses in
these two panels. Complete PSO with refund windows shows why
the benefit is often small.

| Graph | Layout | Group B | Callback B | Prefix skipped | Largest group B | Largest gap B |
|---|---|---:|---:|---:|---:|---:|
| Ontology | Composed | 424,056 | 423,768 | 1 | 1,136 | 440 |
| Ontology | Detached | 11,005,600 | 11,005,552 | 2 | 1,856 | 448 |
| Citations | Composed | 1,950,560 | 1,938,048 | 12 | 88,016 | 88,016 |
| Citations | Detached | 7,807,104 | 7,803,280 | 21 | 25,168 | 12,376 |

For composed citations, a single retained callback can
still purchase a packet costing most of the largest group's
charge. With sweep the analogous complete visit falls from
1,946,728 B to 1,937,952 B. Under quarter the same sweep
visit ties at 5,155,912 B. The large single-group effect
does not generalize to these two complete real scans.

A separate [negative witness](../bench/vldb/unified/succinct/results/callback-a88/last.txt)
selects ten objects of one predicate beside 1,025 objects of
another. An exhaustive consumer returns true after ordinal
ten. Callback buys 1,632 B and uses zero labels, increasing
the visit from 1,808 B to 3,440 B. An explicit stop at the
same ordinal suppresses the purchase and preserves 1,808 B.
The test `complete_small_predicate_can_pay_after_its_final_output`
finds the first such population by sweeping sizes 1 through
127. It was added after the replay pin. Conservative treatment
of the last group and unqueried predicates remains important.

```sh
rustc +1.100.0 --edition=2021 -Ccodegen-units=1 -O -Dwarnings \
  --cfg 'feature="frontier_trace"' report_compare.rs -o "$OUT/report-a88"
python3 -B callback_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report-a88"
python3 -B callback_check.py --data "$DATA"
python3 -B -m unittest test_callback_check test_packet_check test_role_check test_report_check
```

## A89. A purchased inverse for the remaining interval

This arm keeps the A88 payment rule and changes which object
labels are purchased. An unsigned continuous PSO cursor, or
one clipped to a single predicate, supplies an exact remaining
interval of group ordinals `[a,b)`. The lower-level walk begins
at the current group, even if its first few labels have already
been emitted. The reader can skip that prefix in memory. No
previous group and no group after `b` enters the interval.

```text
A88    threshold -> full inverse -> random group lookup -> suffix
A89    threshold -> compare metadata bounds -> full inverse if inconclusive
                              |
                              -> selected position inverse -> marked groups
                                                          -> forward-only suffix
```

**Admission.** Let `n` be the total number of retained labels
and `m` the number of nonempty groups. Then `g=b−a` groups
contain at most `k=n−m+g` labels, since every unrequested
group consumes at least one. This upper bound requires no
payload access. The first implementation accepts flat or
clipped suffixes with no high projected levels, and requires
the clipped gather option where applicable. For an eligible
matrix the mandatory charge of the whole reader is

```text
D = 8 ceil(n/64) · (number of layers containing a one + [m<n])
  + 8 ceil(clipped final length / 64).
```

Every low layer containing a one scans its whole payload in
the full inverse. The whole clipped terminal must be read.
Unless every group is a singleton, the stored delimiter
payload is scanned to build cuts. These counts come from
existing shape and population metadata. The interval reader
charges the A87 sweep bound at `k`, plus 1,024 B for two
endpoint pairs used for exact sizing and marked gathering.
Call this bound `U`. Each layer term, marker term, clip
term and decision reservation is monotone in the number
of selected labels. The interval is eligible only if

```text
U ≤ D,  8k + 8·depth·ceil(k/64) ≤ full peak,  4k ≤ full held.
```

Here the packet is a purchased completion, funded by the
full inverse grant. It can exceed the separate 512 KiB
speculation cap. The output packet retains just one marked
u32 per selected label. The next group must equal the next
expected PS ordinal before any marker is consumed. A89
uses the same admission requirement as the whole reader
before it considers a smaller reservation.

**Read guarantee.** A88 and A89 take identical steps up to
purchase. If admitted, interval reads are at most `U≤D≤A`,
where `A` is what the full reader would actually pay on
this image. No future retained navigation is needed. The
source and role translation continue untouched. Therefore
A89 cannot increase nominal immutable reads at any matched
stop, including one just after the purchase. It inherits the
A88 payment bound. This claim excludes processor cycles,
local decision traffic and sorting work. The selected
positions pay the A87 radix charge even if the consumer
stops immediately.

A final-group guard uses the group length only when already
known from a physical cut pair or a decoded packet. If the
threshold is reached on the last label of this final group,
it suppresses the unnecessary purchase. A logical projected
ordinal alone does not imply a known physical degree. The
guard restores the 1,808 B charge of the A88 negative
witness. [Small sparse-predicate controls](../bench/vldb/unified/succinct/results/remaining-a89/controls.txt)
also check the strict same-stop comparison with an unrelated
predicate. The 8,193 and 16,387
subject fixtures save up to 13,792 B and 30,976 B respectively.

**Exclusions and fields.** SPO with interleaved predicates,
signed detached cursors and unproved intervals keep A88.
The initial scope telemetry uses a nine-element `range`
array. Zero indicates no change. One records the first and
exclusive final group, maximum and actual selected counts,
read upper bound, whole-inverse lower bound, actual array
peak and actual held bytes. The allocation ledger debits the
upper reservation before sizing. The existing `offer` fields
still describe the full control quote. Two indicates that
the final label avoided a purchase.

Use `TL_SUCCINCT_REPORT=remaining` or `remaining-quarter`.
In the matched driver `TL_SUCCINCT_CHECKPOINT=remaining`
replaces both threshold arms. Run the A88 unit command with
`TL_SUCCINCT_TERMINAL_GATHER=carry` for the clipped checks.

### A89 same-image remainder audit

The [15,600 visits](../bench/vldb/unified/succinct/results/remaining-a89/)
use `df2bb6dfb99575da9a615fd604bbb68f1e604ac0` and the
same off, sweep and priced packet images and controls as A88.
All ordered tapes matched. The [first verifier failure](../bench/vldb/unified/succinct/results/remaining-a89/first-check.txt)
on ontology preserved an old condition requiring the
threshold purchase to cost exactly as much as the eager
whole inverse. The corrected checker retains this equality
on all whole purchases. On an interval it instead checks
`measured ≤ U ≤ D ≤ eager measured`, unchanged rental,
identical translation, non-increasing reservation, exact
additional radix placements and the full charged read
difference against A88. The recorded executions were
checked again without replacing any row.

Across all three packet settings the interval wins 135
visits and changes only fixed-predicate PSO on composed
ontology. These are dependent stops. Each packet setting
contributes 34 match wins and 11 quarter wins. All other
visits tie. With match the reduction is 26.1–30.1% among
the changed cases, with quarter 4.2–13.1%. No new arm is
eligible on citations or the four synthetic graphs. Full
unbound scans, interleaved SPO and signed controls remain
unchanged. These inequalities refer to nominal immutable
reads and are silent on elapsed time.

On ontology predicate 1152921504606885069 stopped at 512,
with refund windows and recursive packets, the complete
bill falls from 292,776 to 206,736 B. The inverse targets
groups `[38390,40561)`. Its upper count is 21,973 labels,
actual count 2,174. Reads are 48,584 B against an upper
bound of 88,040 B and mandatory whole reads of 134,624 B.
Peak debit falls from 509,532 to 231,080 B. The selected
inverse itself uses 21,200 B of arrays including the final
8,696 B packet. Buffered units fall from 1,675,666 to
87,870, with 2,174 extra radix placements. The gap between
reserved and actual peak illustrates the cost of avoiding
any speculative count probe.

The independent suite passed 248 default checks and five
forced 135-test runs. The receipt suite passed 12 checks.
Compile the driver as in A88 from the A89 source.

```sh
python3 -B remaining_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report-a89"
python3 -B remaining_check.py --data "$DATA"
python3 -B -m unittest test_remaining_check test_callback_check test_packet_check \
  test_role_check test_report_check
```

## A90. A suffix that fits when the whole inverse cannot

A89 uses the full inverse's array ceiling for admission.
It can reject an interval whose complete proof already fits.
A90 adds two explicit `TL_SUCCINCT_REPORT` choices `fit`
and `fit-quarter`. The probe driver maps `TL_SUCCINCT_CHECKPOINT=fit`
to these two policies. The prior policies keep their admission rule.

```text
A89   paid threshold -> whole peak fits? -> choose whole or suffix
                           | no
                           v
                     retain scalar reader

A90   paid threshold -> choose whole or certified suffix -> chosen peak fits?
                                                          | yes         | no
                                                          v             v
                                              pause after callback    stay scalar
                                                  -> restore         (sticky)
                                                  -> resume
```

Let `Q` be the price of the full inverse and `β` equal one
or four. At the first continuing checkpoint after the
retained reader has paid `βQ`, use A89's interval bound
only if its immutable upper bound is no larger than the
mandatory whole-inverse reads and its array upper bound
fits. Recheck the same dimensions after unwinding the
reader. No eligible row can discover a larger reservation
during that unwind. Outstanding buffers remain charged,
head growth is protected separately, and only released
scratch can increase the allowance. Rejecting a proposal
is final for this scan.

The proof is against the same no-purchase reader at the
same allowance. If `F` is its total immutable bill and
`I` our additional purchase, the scalar prefix implies
`βQ ≤ F` and the chosen certificate implies `I ≤ Q`.
The target therefore pays at most `(1 + 1/β)F`. If no
purchase occurs, its immutable bill equals `F`. External
stops retain priority. This guarantee permits regressions
against A89 whenever A89 would have declined to switch.

The synthetic grant test has one small predicate under
321 subjects and a second under all 8,193 subjects. The
first successful reservation costs 2,872 B, one four-byte
slot below it is rejected, and the ordinary whole peak
is 68,192 B. Reads fall from 123,464 to 32,000 B for the
complete first predicate. Every stop was checked for both
thresholds, including the first row.

The fixed study in `results/fit-a90` pairs A89 and A90
at 128, 256 and 512 KiB on ontology and citations, plus
256 KiB on the four synthetic controls. These are limits
on query array scratch. The immutable image, opener and
independent reference tape retain their outer allowances.
The cap cannot enlarge those allowances. Each case uses
priced packets, the table role reader, the same final image
as A89, and its own capped no-purchase and eager controls.
The independent verifier checks every newly admitted
interval's mandatory bound against the uncapped eager bill.

Across 19,200 visits, 35 A90 outcomes differ from A89.
All differences are on fixed-predicate ontology PSO with
composed labels. The 128 KiB tier admitted no new interval.

| Allowance | Threshold β | Fewer reads | More reads | A89 B | A90 B |
|---:|---:|---:|---:|---:|---:|
| 256 KiB | 1 | 21 | 3 | 10,634,480 | 5,206,240 |
| 256 KiB | 4 | 9 | 0 | 10,704,496 | 5,603,504 |
| 512 KiB | 4 | 1 | 1 | 1,529,336 | 1,519,120 |

These sums are restricted to the changed visits. Without
packet windows, predicate 1152921504606885069 at all 2,475
rows improves from 1,077,984 to 227,344 B. With refund
windows at 512 rows, three new purchases lose. The worst
is predicate 1152921504606885071 at 170,208 to 206,432 B.
Its 48,328 B purchase helps only 128 remaining outputs.
A fourth loss occurs at 512 KiB, threshold four and stop
32,768, from 727,824 to 749,608 B. This finding is about
logical reads only. Neither a latency claim nor a change
to any default follows.

Source `fa9fc39c9ddad0aeaf8c57e2fb0845c7501d405f` passed
249 default tests and five forced runs of 136 tests.
Compile the driver as in A88 from that source.

```sh
python3 -B fit_check.py --data "$DATA" --output "$EMPTY" \
  --unsigned "$OUT/stream-a82" --moved "$OUT/main-a69" --driver "$OUT/report-a90"
python3 -B fit_check.py --data "$DATA"
python3 -B -m unittest test_fit_check test_remaining_check test_callback_check
```

## A91. A streaming inverse for a bound predicate and object

A small number of very long reverse lists can dominate a
workload whose other probes are cheap. For a fixed `(p,o)`
the inverse in this section emits equal-length *logical*
answers despite the different lengths of the two physical
matrices. It stores no additional bits in the image.

The component techniques have prior art.
[HDT's technical specification](https://www.rdfhdt.org/technical-specification/)
uses bit sequences for adjacency boundaries.
[The Ring](https://aidanhogan.com/docs/wco-ring.pdf)
uses succinct sequences to navigate RDF permutations.
[Bit-parallel wavelet tree construction](https://www.kurpicz.org/assets/publications/dcc_2023.pdf)
and [selection pushdown in column stores](https://www.microsoft.com/en-us/research/wp-content/uploads/2023/06/parquet-select-sigmod23.pdf)
use word-level routing and compact selections in related
settings. Earlier sections here already cover materialized
reverse membership and a recursive projection of one label.
The candidate contribution worth testing is the composition
below, with a bounded, resumable transfer through two owner
boundaries and a charged switch. No priority claim is made.

```text
scalar   one terminal y -> invert O -> edge -> owner
                         -> invert P -> SP group -> owner -> subject

flow     P path across SP groups -> allowed group bits ----+
                                                           |
         O path within P edges -> delimiters -> PS flags   |
                                   -> 127-bit queue -------+
                                   -> deposit into SP positions
                                   -> delimiters -> subject flags
                                   -> ascending set bits -> callback
```

**Correctness.** Let `X` mark SP groups with predicate
`p` in the requested subject interval. Stable routing in the
first matrix means the selected groups are contiguous when
viewed in PS order. Expand those PS cuts into edges. The
second matrix produces one acceptance bit per edge for `o`.
A selected path at any level pushes an eligible parent word
to its child in increasing rank order. Returning the next
`popcount(word)` child flags to those positions is the exact
inverse by induction on height. This applies to both the
low-bit-first predicate matrix and high-bit-first object
matrix, including shifted predicate planes.

For a complete sequence of groups, let `D` be the bitmap of
last positions and `H` the accepted positions. If each group
has at most one hit, a subtraction `D − H` clears the end
bit of exactly each hit group. The borrow ends there, even
when the group crosses many machine words. Extracting
`D & ~(D − H)` at the delimiters gives its owner flags.
Distinct triples supply the required uniqueness for a fixed
`(s,p)`. Take one PS flag per set bit of `X` and deposit them
in SP order. At most one SP group of a subject has the fixed
predicate, so the same subtraction applies again. The final
set bits are the requested distinct S values in order.
Boolean transfer alone cannot express a projection that
keeps several objects of one group.

A parent request needs at most 64 PS flags. Refill only
when fewer are available. An edge word contributes at most
64 flags, so a queue of 127 bits suffices regardless of
degree. A long row can force many zero-output refills.
The measured type on this 64-bit build is 1,712 B, including
the fixed path arrays. This excludes compiler stack frames,
the benchmark tape and opener. No heap-backed hit vector or
intermediate permutation is allocated by this access method.
The meter charges one buffered position per enqueued flag
plus initialized path and delimiter cursors.

**Payment.** The control uses a fresh scalar inverse per
ordinal, retaining any dense-interval certificates.
`TL_SUCCINCT_REVERSE_PIPE=carry` reuses the previous
per-level selectors and owner cursors. `pull` projects
immediately. `paid` and `quarter` retain the dense path and
use the following rule on direct scalar lists. All settings
are optional. The absent setting is `off`.

Let `R` be cumulative reads inside the ordinary endpoint
probe. Exclude lookups and any reads performed by the
callback. Set `β` to one or four. Only after `R ≥ β·16384`
and a successful continuing callback may a demand open
one stream for the suffix starting at the next subject.
The first result is always priced as an ordinary endpoint.
For graphs of at most `2^32−1` edges, each of at most 64
planes needs at most two ranks of nine words each and
one initial word. Four packed selects need at most 36
words each and two delimiter cursors need at most one
initial word apiece. Their combined opening cost `L` is
less than 16 KiB. For a plane interval `[a,b)` exactly

```text
ceil(b/64) − ceil(a/64)
```

future words remain after seeding a non-aligned first
word. The sum over the two paths and actual delimiters,
multiplied by eight and increased by `L`, is the complete
price `Q`. No residual charge is assigned to implicit
delimiters. The scalar probe continues until `R ≥ βQ`.
Its post-open prefix is discarded on the compressed stream
and every replayed word is counted. An external stop always
wins. If the stream remains dormant it paid only `L`.

For a fixed stop, all term output and boundary charges
are identical. The retained probe reads are an exact prefix
of the original direct reader. Thus for original immutable
bill `F`, extra work is at most `R/β ≤ F/β` and the
combined bill is at most `(1 + 1/β)F`. This does not
bound processor time or compare against the separate
cursor control. One counterexample to eager projection
has 65,537 distinct subjects and one predicate. Only
the last subject has the requested object. The scalar
reader needs 80 B and unguarded projection needs 8,200 B.

**Evidence.** Source `914f85c42092ab02fde31918dde2fa9b4dc9aa9f`.
The 2,140 visits in `results/pipe-a91` include both builder
recipes and each fallback. The first attempt used the
projected A82 streaming image for all nine graphs. All
1,070 visits followed the unchanged path because the A91
reader supports only flat object matrices. We then ran a
separate flat build on the same input. Both recipes include
ordinary ranks and an independently selected folded-P
plus compact-rank arm. Every reference is the complete,
strictly ascending subject tape formed from the input.
The sink is the only component told the stop. An additional
ordinary public `Index::visit` checks every baseline bill.

The generated 250,000-row distributed input fixes one
predicate at 19,097 edges and one of its object postings
at 7,438 rows. Only these two fractions approximate the
large diagnostic. It is a generated control with different
degrees and IDs. The other controls change concentration,
support size and degree. Here are nominal bytes for the
complete first posting with ordinary ranks.

| Input | Original | Carry | Pull | Paid | Quarter |
|---|---:|---:|---:|---:|---:|
| Ontology | 480,312 | 80,640 | 99,496 | 150,896 | 273,568 |
| Citations | 3,379,920 | 327,936 | 342,344 | 482,968 | 894,816 |
| Distributed | 17,587,896 | 535,248 | 535,840 | 655,728 | 1,009,448 |
| Dispersed | 346,632 | 244,440 | 124,928 | 222,112 | 348,000 |
| Rare | 2,688 | 2,944 | 106,600 | 2,688 | 2,688 |

The two real inputs give 112 flat comparison points.
Eager pull uses fewer bytes than carry at 51 points,
yet loses on both most-frequent complete plain lists.
Its worst real case rises from 1,984 to 128,344 B for
one citation hit. The paid and quarter rules limit their
largest observed increases to 12.14% and 1.06% respectively.
Carry often wins on total bytes. These one-thread checks
measure structural counters only. No speed result or
billion-scale extrapolation is implied.

Run from `bench/vldb/unified/succinct` with the A82
stream worker and the following workers built from A91.
The reverse worker accepts the image path, distinct edge
count, grant in bytes, object, predicate, hit count,
increasing stops ending at that count, then `proof` or
`measure`. Standard input is the complete u64 little-endian
subject tape. Budget at least the exact image length,
eight bytes per expected answer, and two MiB. The reader
checks the grant before allocating the image or the tape.
Two positive and 18 malformed or over-budget smoke cases,
254 default and five forced 141-test suites passed.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 main.rs -o "$OUT/main-a91"
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="reverse_trace"' reverse_pipe.rs -o "$OUT/pipe-a91"
python3 -B pipe_check.py --data "$DATA" --output "$EMPTY" \
  --stream "$OUT/stream-a82" --flat "$OUT/main-a91" --driver "$OUT/pipe-a91"
python3 -B pipe_check.py --data "$DATA"
python3 -B -m unittest test_pipe_check
```

## A92. Pull through projected rows and clipped final digits

A91 rejected every streamed image in that study. This reader
adds no persistent data and uses the same opt-in methods.
The ordinary reader and original flat query costs stay
fixed. For a projected image the carry comparator uses the
ordinary object inverse with the existing P and S cursors.

```text
A91   SP groups -> P filter -> PS groups   -> edges -> O filter
A92   SP groups -> P filter -> PS groups   -> surviving packets
                                          -> edges -> low O -> final digit
      S flags   <- owner    <- restored PS <- scatter <- edge owner
```

**Transfer rule.** A particular object chooses one branch
per projected level. A row with both children contributes
one position on that branch. Compute child endpoints by
the existing two rank cuts. Equal lengths certify a local
identity and the next interval can have a different origin.
Otherwise stream the selected digit on choice levels or
the selected presence bits on two-plane levels. A ternary
level with exception mask `X` has two cases. A direct
choice uses `X` itself. For the other choices every
nonexception survives. Read `popcount(X)` residual digits
at the rank of the first exception and scatter the
omissions back onto `X`. The polarity follows the level's
stored default. Each mask below this one is requested only
for surviving positions. This is stable projection by
induction on depth.

The low matrix applies to edges inside those packets.
A clipped final plane consumes only hits on a paired
label, beginning at the high matrix's terminal cut minus
the plane's global base. Its output cut includes this
base again. Each surviving packet contains at most one
hit for the requested object. The ordinary borrow through
the next delimiter therefore still works across arbitrarily
long packets. Singleton packets and a projection reaching
the last digit need no marker stream. Returning through
the masks in reverse restores one flag per PS group,
so A91's SP expansion and final borrow remain unchanged.

The first charge is still bounded by 16 KiB under the
admission test. At most 32 predicate levels each need
two possibly sparse ranks of up to nine words each
and one initial word. A projected object level needs
at most six dense ranks of up to three words each and two
initial words, including repeated exception ranks.
The high projection, suffix and possible clipped digit
together occupy at most 32 levels. Four selects of at
most 36 words each plus two initial delimiter words give
`8(32·19 + 32·20 + 4·36 + 2) = 11,152 B`. Subsequent
reads account separately for the exception and residual
ranges. A91's price and external-stop proof then apply
to each unchanged comparator. On the tested 64-bit ABI
the puller occupies 3,840 B and uses a local 256 B mask
array. This is live state, excluding compiler stack
temporaries, translated IDs and the verifier's answer tape.

**Evidence.** Source `1fc9c995fd34a421023709cddd97a791e6026130`.
The same graph bytes, per-build image digests, reference
tapes and stops are verified against A91 for all nine inputs.
The checker also requires identical work on all 1,070 flat
visits and all projected scalar controls. The table gives
nominal immutable bytes for the first complete projected
posting with ordinary ranks. It excludes CPU cost.

| Input | Scalar | Carry | Pull | Paid | Quarter |
|---|---:|---:|---:|---:|---:|
| Ontology | 604,360 | 554,648 | 97,144 | 146,928 | 266,592 |
| Citations | 6,684,520 | 6,636,472 | 220,928 | 242,560 | 301,304 |
| Distributed | 17,440,248 | 8,963,160 | 526,240 | 636,776 | 961,872 |
| Last | 17,273,408 | 8,693,160 | 526,240 | 449,336 | 498,688 |
| Rare | 2,688 | 2,800 | 99,416 | 2,688 | 2,688 |
| Dispersed | 343,232 | 324,832 | 117,744 | 208,416 | 417,120 |
| Wide | 27,997,904 | 19,134,040 | 792,880 | 27,997,904 | 27,997,904 |

Across 38 projected completions the paid arm improves
26 with 12 ties. It improves 88 of 176 intermediate
stops but regresses on 18. The worst paid increase there
is 6,440 B at stop 64 on Dispersed. Quarter loses two
completions. The unguarded puller loses six completions,
including the 37× rare example. The existing dense
bisection exclusion discards the large opportunity on
Wide. On Last the rented prefix avoids reading the
earliest, largely inactive blocks. This ordering benefit
cannot be assumed on arbitrary graphs. All 2,140 visits
are archived under `results/pipe-a92`. There were 255
default and five forced 142-test passes. Preserve the
A91 and A82 builders for replay.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="reverse_trace"' reverse_pipe.rs -o "$OUT/pipe-a92"
python3 -B projection_pipe.py --data "$DATA" --output "$EMPTY" \
  --stream "$OUT/stream-a82" --flat "$OUT/main-a91" --driver "$OUT/pipe-a92"
python3 -B projection_pipe.py --data "$DATA"
python3 -B -m unittest test_pipe_check test_projection_pipe
```

## A93. Compressed sibling queues for ordered reporting

Two scans put pressure on different parts of the image. OPS
must cross all predicates before returning the same object.
POS restricted to one predicate already knows the predicate
but may span millions of distinct objects. Both preserve the
order of PS owners **within** each object. The old dense
transport carries 32-bit tags and a temporary partition
plane. The new traversal keeps an implicit root range, passes
monotone subsequences to the children, and stores only the
current path and its pending right siblings. This changes
temporary representation only. No image bytes change.

```text
Before    PS ordinals -> edge-sized tags + partition plane -> O runs
After     PS ordinals -> compressed left and right queues
                              |                  |
                     process left now      retain on stack
                              |
                    bounded dense suffix or final O run
                              |
                 resolve PS ordinals -> emit canonical SPO
```

**Prior art.** [Vigna's quasi-succinct indices](https://arxiv.org/abs/1206.4300)
describe monotone integer sequences, unary high differences
and fixed low digits. [Partitioned Elias–Fano](https://pages.di.unipi.it/rossano/assets/pdf/papers/SIGIR14.pdf)
exploits locality inside inverted lists. Other relevant work
includes [binary relation wavelet trees](https://journals.sagepub.com/doi/abs/10.1089/cmb.2019.0324)
and [external-memory wavelet construction](https://kurpicz.org/publications/parallel-external-memory-wavelet-tree-and-wavelet-matrix-construction-SPIRE-2019/).
The encoding, stable radix traversal and reporting by value
are established techniques. The specific idea examined here
is applying an output-disjointness bound to temporary owner
lists even when **source rows are shared**. We do not
claim priority for succinct queues or a lower bound.

**Ordering argument.** Number the PS groups within the
selected predicate interval from zero. The initial list is
an implicit increasing range. At each projected level a
group goes left, right, or to both. Appending the parent
ordinal to each selected child in input order preserves
monotonicity, including when sibling lists overlap. At
the cut, repeat each group ordinal by the number of
remaining edges in its packet. The suffix has one child
per edge at each level. Append in the same stable order.
The terminal run is thus sorted by PS ordinal, with no
repetition for a particular O by RDF distinctness. Visit
left before right. A clipped pair requires one forward
pass per residual digit, retaining ordinal order. A dense
suffix may use the same stable split and pass its exact
terminal position to that step. Every emitted row belongs
to one terminal, and every terminal row is emitted once
unless the caller stops. No tie list has to fit in a
fixed-size local batch.

**Space argument.** Let `n` be this query's edge count,
`m ≤ n` its number of groups and `d ≤ 32` the object
digit width. A list of `k` owners uses

```text
b = max(0, floor(log₂(m/k)))
k·b low bits and k + floor((m−1)/2ᵇ) high bits
high marker i at i + floor(owner[i]/2ᵇ).
```

When `k ≤ m`, set `x = m/(k·2ᵇ)`. On `1 ≤ x ≤ 2`
the chord of the concave logarithm gives `x−1 ≤ log₂ x`.
Total payload is at most `k(2 + log₂(m/k))` bits.
For `k > m` duplication increases the list length but
its unary vector uses at most `2k` bits. In both cases
`k(2 + log₂(n/k))` suffices, plus at most 126 bits to
round the two bitstreams to whole words.

Every position of a pending sibling stands for at least
one unreported output edge. Distinct siblings have
disjoint object intervals. Their chosen edges, including
the active child, are distinct, hence the sum `t` of
their lengths is at most `n`. There are at most `d+1`
such lists. Concavity gives an aggregate of at most
`t(2 + log₂((d+1)n/t))` bits before rounding, an
increasing expression up to `t=n`. While splitting, the
old parent coexists with the two new children, contributing
at most another `2n` bits by the same argument for one
list. A packet expansion also retains at most one old
parent and adds no sibling. We reserve

```text
8 · (ceil(n·(4 + ceil(log₂(d+1)))/64) + 2·(d+2)) bytes
```

for the queues. At most `10n` bits plus rounding are
required under the 32-bit ordinal limit. The check in the
reader measures the actual simultaneous queue capacities
including the temporarily retained parent. A count of
input groups alone would be unsafe. One shared high-level
row can produce many descendants.

**Whole-query accounting.** One dense suffix arena adds
`4(a + floor(a/2))` bytes for `a = min(n, cap)`. The
caller reserves a further 64 KiB for the bounded stack
and control records. All arrays use the requested capacities.
Allocator overhead, the opened image, parser allowance
and independent comparator memory are separate. Denote
the combined queue and dense allowance in u32 slots by `F`.
An OPS owner pass reorders one subject per PS group, then
discards its temporary plane before building an array of
64-group pages. A page stores its first P in 16 bits and
a one-based reference to the mask of internal P changes
in another 16 bits. Empty masks need no storage. With
nonempty predicates in ascending order each change
increments P by one. A masked popcount therefore returns
the exact P. A directory construction that finds missing
or out-of-order predicate spans declines before output.
For `P ≤ 65,536` and `J = ceil(m/64)` the grant in
bytes including owners is

```text
live = m + J + 2 min(J, P−1)
OPS  = 65536 + 4 max(m + floor(m/2), live + F).
```

A bound predicate needs at most `m` subject ordinals
and none when every subject participates. The table
selector streams positions directly. With this selector
`65536 + 4(m+F)` bytes suffice. Alternative selectors
charge their transient masks, guard words and cut array
before reserving the frontier. No bulk allocation or output
is needed to reject an insufficient grant.
Computing the exact predicate mass can still read the
projected tree on rejection. These reads are charged.

At 100,000,000 distinct triples with at most 8,604
predicates and `cap=131072`, even using `m=n` and
`d=32` gives at most 600,065,536 B for the unbound
OPS grant. A selected predicate of 20,134,879 triples
needs at most 106,560,628 B with the table selector.
At 1,253,567,798 triples the OPS bound is 7,521,472,324 B
under the same assumptions. The owner phase dominates
the worst case. These are analytical grants. They say
nothing about elapsed time or availability of physical
memory on a particular machine.

**Controls and limitations.** `TL_SUCCINCT_MONOTONE`
is unset by default. A decimal u32 enables this path
only on OPS without bindings or POS with a fixed P
and an unrestricted next component. Zero keeps the
entire frontier compressed. Positive values bound the
number of edges that may switch to the dense **suffix**
kernel. In A93 a full-depth projected tree never reaches
that kernel, even when the grant includes its arena.
The existing `TL_SUCCINCT_SWEEP` threshold and
`TL_SUCCINCT_SWEEP_MIB` still govern eligibility.
Forests, detached rows, transposed and signed images,
and unpriced shapes retain their earlier paths.
The method is unsuitable for first-answer latency on
arbitrarily large scans. A first-row request may buy
the full owner pass and every partition above that row.
A long projected path can rewrite owner queues at each
level. Their total traffic is not bounded by peak space.

The earlier one-predicate SOP test assumed a run had
to be materialized. An integrated forced run with
`TL_SUCCINCT_SOURCE=bounded` exposed a valid direct
stream at the same grant. The repaired test requires
the old materialization refusal, checks every bounded
row and verifies refusal at one slot less. An initial
negative fixture also tried to open a transposed image
through the unsigned stream-only reader. Its rejection
is now tested separately before checking ordinary
image admission.

**Signed results.** The structural probe source is
`5ed580a119ee347df2f6eea3d0c85d6f1dfaad2d`.
The panel in `results/monotone-a93` has 17 images,
34 complete queries and 68 externally stopped prefixes.
The verifier checks every triple against a full independent
OPS tape, every direct grant at one byte below and exactly
at admission, and public dispatch against direct probes
at `cap=131072`. Counts include 612 visits across these
repeated controls. The flat and streamed builders use
ordinary suffixes and the same multi-pivot and source-rank
request. The clipped arm explicitly requests singleton
elision, with eligibility decided by the builder.

The table reports minimum **admitted** bytes. These are
computed bounds including the 64 KiB reserve. The control
uses the earlier unblocked carry admission, with wide
ordinals and compact pages on demand. For a table selector
its narrow charge is `65536 + 4(n + floor(n/2))`.
A wide OPS additionally reserves an owner directory. For
Ladder this is `150000 + 4688 + 57083` u32 slots.
Clipped controls did not have the bulk path, so they
are omitted from this comparison.

| Input | Query | Earlier | Compressed | Cap 131,072 |
|---|---|---:|---:|---:|
| Ontology | OPS | 494,512 | 375,700 | 776,320 |
| Citations | OPS | 2,182,376 | 520,420 | 1,306,852 |
| Citations | Fixed POS | 2,182,376 | 418,616 | 1,205,048 |
| Distributed | OPS | 1,565,536 | 1,565,536 | 2,180,428 |
| Ladder | OPS | 2,712,620 | 1,865,536 | 2,446,048 |
| Ladder | Fixed POS | 427,964 | 375,436 | 737,864 |
| Tie | Fixed POS | 1,865,536 | 215,568 | 1,002,000 |
| Grid | OPS | 1,389,568 | 289,880 | 1,076,312 |

Among 28 nonclipped completions, the zero-cap bound
improves 24 and ties four. Cap 8,192 improves 20 and
regresses on four. Cap 131,072 improves ten but
regresses on 18. For the streamed Distributed OPS case,
the latter reserves a 786,432 B arena and never uses
it. It appends 4,484,999 compressed ordinals for 250,000
outputs. This is an adverse example for any inference
from peak bytes to total traffic.

With cap 131,072, nominal immutable reads over all 34
completions improve ten times, tie 18 times and regress
six times. The largest increase is 17,792 B on flat
Citations POS. The clipped Citations OPS case goes from
1,090,276,640 B on scalar dispatch to 16,939,544 B.
The clearest risk is an early stop. On clipped Ladder
OPS, returning **one** row rises from 2,088 B to
4,887,752 B. A first-result budget needs separate
treatment. None of the counters measures elapsed time.

The archive also keeps the two initial test failures
described above. After their fixes, default and five
forced standalone suites passed 259 and 146 tests
respectively. All 294 tests passed separately in each
of three integrated hybrid configurations with forced
role cuts. The driver rejects 24 malformed cases across
both orders. Timing mode is explicit, and structural
mode reads neither clock.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="monotone_trace"' monotone_compare.rs -o "$OUT/mono-a93"
python3 -B monotone_check.py --data "$DATA" --output "$EMPTY" \
  --flat "$OUT/main-a91" --stream "$OUT/stream-a82" \
  --clip "$OUT/stream-a84" --driver "$OUT/mono-a93"
python3 -B monotone_check.py --data "$DATA"
python3 -B -m unittest test_monotone_check
```

**Independent old-image test.** `legacy_03.sh` exports the
recorded `a44025e88490064349b08208b640163865b54dde`
writer and a selected later reader. It generates two
65,536-triple images with duplicates in the input and
external IDs at both u64 limits. A gap of almost the
entire u64 domain forces a real subject map with alphabet
tag 6 under span cuts. The other image uses tag 5.
Ordinary and bounded opens must each reserialize the
same bytes. Independently sorted input rows check all
six whole orders plus fixed PSO, POS and the two
directions of the same bound `(P,O)` key.

The integrated A93 reader passed all ten orders or
prefixes in five configurations on each image. The
span image is 274,336 B, the plain image 583,216 B.
The generated span posting contains 2,341 hits. Paid
projection changes its nominal accesses from 4,393,600
to 294,856 B. The generated 49,152-row span POS query
regresses slightly from 5,094,192 B under dense carry
to 5,094,264 B under the compressed frontier.
This checks version compatibility on generated data
only. Keep both the image digest and a full answer
oracle when replaying any earlier large image.

```sh
bash legacy_03.sh "$INTEGRATED_READER" > "$OUT/legacy_03.txt"
cmp "$OUT/legacy_03.txt" results/monotone-a93/legacy_03.txt
```

## A94. A bounded switch from ordered lists to dense subtrees

A93's suffix arena can sit idle for an entire projected
tree. For a prefix with one very popular predicate,
sorting owners at every lower wavelet split can also
consume more traffic than the resident array would
suggest. Can the execution kernel switch **before**
reaching the ordinary matrix without a new index or a
scratch overrun?

`TL_SUCCINCT_MONOTONE_SUBTREE=bound` permits an early
switch inside an ordinary projected tree.
`TL_SUCCINCT_MONOTONE_SUBTREE=once` additionally permits
one exact mass query along a root-to-leaf path.
Both require an explicit `TL_SUCCINCT_MONOTONE` budget.
A clipped projected tree keeps its A93 route because
its terminal label mapping is different.

```mermaid
flowchart TD
    A["A93 high split"] --> B["ordered child lists"]
    B --> C["low matrix or individual leaf"]
    C --> D["optional dense matrix suffix"]
    E["A94 high split"] --> F["test both mass bounds"]
    F -->|uncertain| G["optional exact mass once on this path"]
    G -->|too large| H["ordered child lists"]
    H --> F
    G -->|fits| I["reuse ordinary dense subtree"]
    F -->|fits| I
    F -->|too many rows| H
    I --> J["resume pending sibling"]
```

**Safe handoff.** At a nonempty node let `r` be its
number of projected rows, `m` its hidden number of
edges, `b` the number of possible remaining labels,
and `U` an upper bound on `m`. The root knows its
exact mass. The two children have disjoint edges.
Every row in the opposite child accounts for at
least one edge, even for a row present in both
children. Thus one may subtract that child's row
count from the parent bound. A distinct RDF triple
set also implies at most one occurrence of each
remaining object label per PS row. Tightening to
`min(U,r*b)` is safe. Neither bound presumes
disjoint row sets or a uniform degree distribution.

If `U + floor(U/2)` ordinal slots fit, unpack the
current list into an array with room for `U`
ordinals. A dense split of `l` left and `r'` right
rows reserves the upper `r'` slots for the right
sibling. At least the true left mass remains free.
The auxiliary slice of `floor(U/2)` slots holds the
smaller child since `l+r' <= m <= U`. Move the right
sibling to the beginning only after the left subtree
has completed. The usual packet expansion and stable
low digits then preserve PS tie order. Every fork or
expansion charges the increase in row count. Adding
the entering row count telescopes to the mass on a
completed handoff. An interrupted handoff charges
only the expansions actually performed, which can
include many deferred right siblings.

With `once`, a probe occurs only if the **row count**
fits and its edge upper bound still fails. A probed
node forbids another probe in each descendant.
The probed nodes therefore form an antichain, and
the sum of their probed masses is at most the input
edge count. This does **not** imply linear nominal
bytes. Counting may traverse many narrow projected
ranges and repeat ranks before the actual output
visit. A losing probe can also forfeit useful
information lower on that path.

**Separate admission control.** `TL_SUCCINCT_MONOTONE_ARENA=fit`
limits the requested arena to slots left after
paying for the owner map and the full compressed
frontier. For `a` remaining u32 slots the largest
whole mass is `floor((2a+1)/3)`. This follows by
checking all three residues of `a` modulo three.
For owner-construction peak `H`, live owner plus
frontier charge `L` and query mass `n`, the combined
grant in u32 slots is at most
`max(H,L,n+floor(n/2))` plus the unchanged 64 KiB
reserve. Large live owner tables can still dominate.
This cap does not inspect the distribution or the
number of rows the caller will request.

**Signed structural panel.** Source
`b4d120acb1505bdcf69bd5cb08bffef321bc14d5` reuses
all 17 A93 images byte for byte. The independent tapes,
unmodified public controls and direct runs at caps
8,192 and 131,072 are bound to the prior receipts.
There are 34 complete queries, 34 first rows and 34
pages of 16,384 rows per policy. For each stop the
driver runs three visits with the configured frontier
disabled at dispatch, then two visits checking public
dispatch against the explicit cap 131,072. The four
policies thus contribute 2,040 visits with repeated
controls. Every refusal is also checked at grant zero
and exactly one byte below admission. No clocks run
during these visits.

The following counts compare cap 131,072 against the
same A93 cap over **all 34 complete queries**. Entries
give decreases, ties and increases. Queue appends count
compressed ordinals. Buffered slots include the writes
in the dense kernel as well.

| Policy | Admitted bytes | Queue appends | Buffered slots | Immutable reads |
|---|---:|---:|---:|---:|
| Fitted arena | 24 / 10 / 0 | 0 / 19 / 15 | 15 / 19 / 0 | 0 / 23 / 11 |
| Upper bound | 0 / 34 / 0 | 10 / 24 / 0 | 0 / 24 / 10 | 0 / 32 / 2 |
| Bound plus one census | 0 / 34 / 0 | 12 / 22 / 0 | 0 / 22 / 12 | 0 / 30 / 4 |
| Fitted arena plus one census | 24 / 10 / 0 | 10 / 9 / 15 | 15 / 9 / 10 | 0 / 19 / 15 |

Relative to the earlier dense admission floor on
the 28 nonclipped queries, fitting improves 12 grants
and ties 16. The strongest result here is memory
admission. Neither fewer compressed appends nor fewer
live bytes establish faster execution.

* Distributed streamed OPS drops from 2,180,428 to
  1,565,536 admitted bytes with both switches. Queue
  appends fall from 4,484,999 to 986,813 across 15
  handoffs. Buffered slots rise from 12,804,538 to
  16,441,836 at equal nominal reads of 67,714,096 B.
* Citations streamed OPS probes two subtrees for
  22,800 B. One fits, reducing queue appends from
  1,169,846 to 810,109. Ontology's fitted grant has
  the opposite effect, with appends rising from
  123,712 to 265,006.
* Wide streamed OPS is an adverse case for exact
  counting. Two probes cover 250,000 edges for
  18,946,176 B. Full reads grow from 76,326,896 to
  95,273,064 B. A single first-row probe reads
  10,236,976 B, raising the total from 8,483,240 to
  18,720,216 B. At cap 8,192 the same completion
  performs 34 smaller probes, still 18,943,200 B.
  With only the upper bound at cap 131,072, the
  largest full read increase in this panel is 1,096 B.
  The census remains a separate research control.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="monotone_trace"' monotone_compare.rs -o "$OUT/mono-a94"
python3 -B handoff_check.py --data "$DATA" --output "$EMPTY" \
  --flat "$OUT/main-a91" --stream "$OUT/stream-a82" \
  --clip "$OUT/stream-a84" --driver "$OUT/mono-a94"
python3 -B handoff_check.py --data "$DATA"
python3 -B -m unittest test_monotone_check test_handoff_check
```

The old and new workers both reject the same 24
malformed controls with an error return and no stdout.
The standalone suite passed 261 tests plus five forced
runs of 148 tests. The integrated hybrid driver passed
296 tests in each of three role-cut configurations.

```sh
python3 -B monotone_failures.py --stream "$OUT/stream-a82" \
  --driver "$OUT/mono-a93" > "$OUT/rejections-a93"
python3 -B monotone_failures.py --stream "$OUT/stream-a82" \
  --driver "$OUT/mono-a94" --joint > "$OUT/rejections-a94"
cmp "$OUT/rejections-a93" results/monotone-a93/cli.txt
cmp "$OUT/rejections-a94" results/handoff-a94/cli.txt
```

## A95. Fund projection from dense reverse certificates

A92's `paid` and `quarter` retain ordinary bisection
whenever support is at least 16 and spans at least a
quarter of the subject band. This is an effective
safeguard for a contiguous dense interval. It can
be expensive for a high-frequency key whose subjects
alternate or recur in many disconnected clusters.

`TL_SUCCINCT_REVERSE_PIPE=tree` and `tree-quarter`
continue ordinary bisection on a dense posting until
the same one-time residual offer as A92 is affordable.
They preserve the cheap direct certificate when every
subject in the band is present. Sparse walks have the
same endpoints, quotes and work as `paid` and `quarter`
respectively. The two new methods are independent
of both the on-disk representation and the A93 scan
switch. The default remains unchanged.

```mermaid
flowchart TD
    O["A92 dense branch"] --> B["subject bisection to completion or stop"]
    S["A95 subject bisection"] --> H["emit proved hit"]
    H -->|stop| E["return immediately"]
    H -->|more| R["meter only ranks and selections"]
    R -->|below credit| S
    R -->|first opening| Q["price remaining subject interval once"]
    Q -->|unfunded| S
    Q -->|paid| F["retire bisection and drain projection"]
    R -->|later acceptance| F
    F --> K["suppress paid prefix, emit in order"]
```

**Correctness and cost.** Fix one `(P,O)` key over
a subject interval. Its posting is an increasing
sequence of distinct subject ordinals. Ordinary
bisection proves each hit by rank, a whole-interval
certificate or an endpoint lookup. After emitting
the `j`th hit `s`, the interval strictly above `s`
maps to exactly the terminal suffix beginning at
`posting.start + j`. This identity holds even when
bisection still has pending right siblings. Check
it when seeding projection. If the projected stream
is eventually used, suppress the prefix served
since seeding. Every such row is still charged.
A callback that stops gets no subsequent offer.

Let `F` be the nominal immutable bytes of the
ordinary traversal through the same requested stop.
Let `R` count only the ranks and selections through
the hits served by the ordinary prefix. Reset the
counter after each callback and offer so that term
lookups, the cost of the offer and arbitrary caller
activity cannot fund projection. Then `R <= F`.
For credit factor `b` equal to 1 or 4, require
`R >= b * 16384` before opening. If the quote is
never accepted, its opening costs at most `R/b`.
If accepted, the complete quote including opening
must fit `R/b`. Reading any prefix of the purchased
stream, even one with replay, costs at most that
quote. The total is bounded by `(1 + 1/b) F`.
There is no claim of competitiveness with the
faster of bisection and unconditional projection.
The bound concerns charged immutable bytes. It
does not cover instructions, wall time or cache
residency.

**Frozen controls and adversaries.** Retain all
36 A92 images across nine graphs, both layouts
and plain versus folded builds. Replay all five
prior methods before comparing the two additions.
The new seven graphs each have 32,768 subjects,
an unrelated background edge per subject and an
independently generated test posting. Two cases
straddle the quarter threshold with a difference
of just two hits. Other controls contain one hole,
the left or right half, an alternating support, or
a fragmented combination of full blocks and rare
hits. No graph is a substitute for a WD2 run.

The combined panel has 104 completions and 580
interrupted visits per method, including repeated
builds and distinct stop lengths. The only newly
eligible cases are synthetic. All 224 visits per
method on the two training datasets keep their
previous work. Counts below give decreases, ties
and increases in nominal immutable reads.

| Comparison | Completions | Interrupted |
|---|---:|---:|
| Tree vs A92 paid | 20 / 84 / 0 | 69 / 504 / 7 |
| Tree quarter vs A92 quarter | 16 / 88 / 0 | 56 / 516 / 8 |
| Tree vs ordinary | 76 / 28 / 0 | 246 / 276 / 58 |
| Tree quarter vs ordinary | 68 / 32 / 4 | 184 / 342 / 54 |
| Tree vs unconditional projection | 27 / 8 / 69 | 144 / 2 / 434 |

For the 28 newly eligible completions, `tree` reduces
reads on 20 and ties eight. All 96 one-hit requests
match ordinary reads. The projected plain Wide case
with 7,438 hits goes from 27,997,904 to 890,696 B.
The first 27 scalar hits cost 100,688 B. The
97,560 B quote includes the opening and the cost
of replaying 24 of those hits. Unconditional
projection still wins at 792,880 B. For the
contiguous left half the tree consumes 1,902,536 B
against 1,941,928 B for unconditional projection.
Only 600 B of the tree work can finance a switch.

With 16 hits requested on the alternating flat
plain case the offer remains dormant. Reads rise
from 33,592 to 34,808 B. This is the largest
relative increase against A92 `paid`, about 3.62%.
Against ordinary dispatch the worst relative
increase is an inherited 58,320 to 65,400 B on
the 64-hit prefix of an Ontology posting. All
failures to improve are retained alongside the
completions. This motivates a separate startup
analysis for all-order scans.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="reverse_trace"' reverse_pipe.rs -o "$OUT/pipe-a95"
python3 -B tree_pipe.py --data "$DATA" --output "$EMPTY" \
  --flat "$OUT/main-a91" --stream "$OUT/stream-a82" --driver "$OUT/pipe-a95"
python3 -B tree_pipe.py --data "$DATA"
python3 -B -m unittest test_pipe_check test_projection_pipe test_tree_pipe
```

The structural worker pin is
`6204b6c26d57cbc69f2db6085b2dea8396e4bcbf`.
`proof-tree` verifies all seven methods.
`measure-tree` additionally records both launch
orders. The archived results use `proof-tree`.
All clocks are disabled in proof mode.

The standalone tests passed 262 cases by default
and 149 in each of five forced configurations.
The integrated hybrid tests passed all 297 cases
for each of `owners`, `aliases` and `bounded` with
span cuts, the A94 joint control and `tree` enabled.
Ten Python tests check the ledgers, including
one-hit stops, the retained page loss and corrupted
cost records.

## A96. Charge the simultaneous split, then remove the owner table

Two independent controls target the storage used by
one wide OPS scan or one fixed predicate in POS order.
`TL_SUCCINCT_MONOTONE_FRONTIER=split` changes only
the admission formula when the arena size is held
fixed. `TL_SUCCINCT_MONOTONE_OWNERS=direct` resolves
the emitted PS ordinal against the predicate matrix
and subject delimiter. It skips all preparation of a
resident owner table. Both controls are explicit
additions to `TL_SUCCINCT_MONOTONE`. No image or
persistent directory changes.

```mermaid
flowchart TD
    A["A93 independent bounds"] --> B["sum sibling and full parent charges"]
    C["A96 simultaneous split"] --> D["one row price for siblings and parent with children"]
    D --> E["take the smaller certified bound"]
    E --> F["admit before output"]
    B --> F
    F --> G["resident owner table"]
    F --> H["direct inverse lookup on each emitted PS ordinal"]
    G --> I["same sorted output"]
    H --> I
```

**Proof.** Write `m` for the number of owner rows in
the requested range, `n` for its distinct edges and
`D` for the number of bits of the object domain.
Let `u = m - 1`. For a list of `k > 0` owners the
unrounded bit charge at any integer low width `j` is

```text
f(k,j) = k(1+j) + floor(u / 2^j).
```

The actual list uses the minimizing width
`floor(log2(max(1,floor(m/k))))`. Increasing `j`
changes the cost by
`k - ceil(floor(u / 2^j) / 2)`. Before the chosen
width the difference is nonpositive. From that
width on it is nonnegative. Thus any fixed width
gives an upper bound even when `k > m`, as can
happen after packet expansion. Rounding the high
and low fields separately adds at most 126 bits
per list. An implicit root needs no data.

During a split let `c` be the two child counts
together. A packet expansion uses one child and
an empty second child. Each parent row occurs
in at least one child, hence the parent count is
at most `c`. All pending sibling lists together
contain at most `n-c` entries. Their outputs are
disjoint from these children, and each entry has
a nonempty output. There are at most `D` pending
siblings because each fork consumes a label bit.
For nonnegative integers `a,b` choose widths
`a` for the children, `b` for the parent and
`1+a+b` for the siblings. The coefficients of
`c` and `n-c` are now equal. The peak charge is
bounded in bits by

```text
n (2+a+b) + D floor(u / 2^(1+a+b))
 + 2 floor(u / 2^a) + floor(u / 2^b) + 126(D+3).
```

One may minimize over any set of witness pairs.
This implementation tries `0..=6` on each side,
rounds the first four terms to whole words and
allows two extra words per list. It also retains
the smaller A93 bound. The queue encoding and
allocation schedule are unchanged. An exhaustive
small-frontier check maximizes simultaneous
occupancy over arbitrarily partitioned children,
all possible parent counts and every composition
of pending list lengths.

**Direct lookup.** A queue owner `r` at a terminal
identifies global PS position `rows.start + r`.
The inverse of the stable predicate route gives
the predicate and SP group. The subject delimiter
locates its subject. This stays valid across ties,
clipped labels and an early stop. It requires no
prepared subject vector, predicate pages or
selection masks. It does incur one inverse walk
for every emitted row. The worker records those
walks and their immutable bytes separately.

**Scale arithmetic.** These are preflight bounds,
not measurements. Set `n=1,253,567,798`,
`P=8,604` and `S=92,498,623`. Use the worst
feasible object depth 31, the same cap 131,072
and 64 KiB fixed reserve. No census of distinct
PS groups is assumed beyond `S <= m <= n`. All
figures below are query scratch bytes for OPS.
The input image, the process, result storage and
the verification tape are outside this grant.

| PS rows | A93 | Split | Direct | Both |
|---:|---:|---:|---:|---:|
| 92,498,623 | 1,786,960,752 | 903,992,008 | 1,411,116,272 | 528,147,528 |
| 200,000,000 | 2,223,685,096 | 1,527,259,256 | 1,411,116,272 | 714,690,432 |
| 300,000,000 | 2,629,935,096 | 2,048,017,736 | 1,411,116,272 | 829,198,912 |
| 500,000,000 | 3,442,435,096 | 3,000,065,536 | 1,411,116,272 | 963,573,912 |
| 1,253,567,798 | 7,521,472,324 | 7,521,472,324 | 1,411,116,272 | 1,210,349,568 |

Under this model a 1,792 MiB query grant covers
the resident split plan up to `m=266,610,922`.
Adding one PS row costs four bytes beyond that
grant. Each constituent bound is monotone in `m`,
so the minimum is also monotone. Direct lookup
fits at all values, with or without the tighter
bound. That is a feasibility result only.
The ordinary proof worker's `24n`-byte reference
tape would itself exceed 22 GiB at this scale.
Full-scale answer verification requires an
independent streaming comparator.

**A96 evidence.** `e80f43c6423c12ff84571432d5912eaf6807db59`
replays each A93 stop on each A93 image with a cap
of 131,072. This isolates the two additions and
their combination with A94 disabled. Each of the
three policies has 34 completions and 68 interrupted
requests. Repeated controls and dispatch checks
bring the total to 1,224 verified visits.

The tighter bound alone reduces **minimum admitted**
bytes on 30 of 34 completions, with four ties.
Every allocation actually observed in the route
and every work counter is identical. The benefit
is an earlier admission decision on a tight grant.
With direct recovery the combined bound improves
32 grants and ties two. Direct lookup also reduces
live scratch on 24 completions while increasing
immutable reads on **every** completion and
**every** 16,384-row prefix. It is a poor general
substitute for preparing owners.

| Streamed case | A93 grant | Split grant | Direct and split | A93 reads | Direct reads |
|---|---:|---:|---:|---:|---:|
| Ontology OPS | 776,320 | 762,048 | 552,008 | 3,615,376 | 12,052,704 |
| Citations OPS | 1,306,852 | 1,075,156 | 973,352 | 17,044,096 | 32,512,224 |
| Distributed OPS | 2,180,428 | 2,121,844 | 1,074,960 | 67,714,096 | 356,474,064 |
| Ladder fixed POS | 737,864 | 723,720 | 482,100 | 10,246,984 | 21,556,656 |
| Grid fixed POS | 838,048 | 755,696 | 755,696 | 0 | 8,818,688 |

A first-result stop has the opposite result on
24 of 34 cases. Flat Distributed OPS falls from
8,781,336 to 81,464 nominal bytes. The other ten
cases regress, by at most 104 B. In particular,
when the predicate covers every subject the direct
lookup gives up the identity shortcut. Preparation
and per-result recovery need distinct prices.

An initial wide-predicate test incorrectly expected
the bounded streaming reader to accept 65,537
predicates. Its existing ceiling is 32,768. The
corrected test verifies that rejection, then opens
the same bytes through the ordinary reader to test
the seventeenth predicate bit. The streaming
limits have not changed. The archive records the
initial failure and a second attempt to generate
an existing Ontology receipt. The exclusive writer
refused the latter. Independent replay verified
the original file without overwriting it.

```sh
rustc +1.100.0 --edition=2021 -O -Dwarnings -Ccodegen-units=1 \
  --cfg 'feature="monotone_trace"' monotone_compare.rs -o "$OUT/mono-a96"
python3 -B split_check.py --data "$DATA" --output "$EMPTY" \
  --flat "$OUT/main-a91" --stream "$OUT/stream-a82" \
  --clip "$OUT/stream-a84" --driver "$OUT/mono-a96"
python3 -B split_check.py --data "$DATA"
python3 -B -m unittest test_monotone_check test_split_check
python3 -B monotone_failures.py --stream "$OUT/stream-a82" \
  --driver "$OUT/mono-a96" --joint --direct > "$OUT/rejections-a96"
cmp "$OUT/rejections-a96" results/split-a96/cli.txt
```

The corrected suite passed 264 default tests,
151 in each of five forced configurations and
299 in each integrated hybrid configuration with
direct lookup and the tighter bound both enabled.
The Python checks include a separate occupancy
maximization, the precise 1,792 MiB crossover,
tampered receipts and the oversized refusal.

## A97. Route subject ordinals through the predicate matrix

A96 identified the read cost of recovering every
owner individually. A97 keeps the same final u32
owner array and predicate pages as A93. It replaces
the **construction** of that array with an ordered
list traversal over the predicate matrix X.
`TL_SUCCINCT_MONOTONE_OWNERS=stream` selects this
route on OPS. Fixed POS deliberately keeps the
old selector as a negative control.

```mermaid
flowchart TD
    A["ordinary SP subject tags"] --> B["dense stable sweeps with half an array of scratch"]
    C["ordered S identifiers with repeats"] --> D["ordered split over one X plane"]
    D --> E["folded high planes only inside pivot interval"]
    E --> F["PS addresses at this leaf"]
    F --> G["resident S array and P pages"]
    B --> G
    G --> H["Y traversal in object order"]
    H --> I["constant-time owner lookup"]
```

**Order invariant.** Subject ordinals in SP order
are nondecreasing, including repeated owners of
several predicates. Stable partitioning one digit
of X retains that invariant on both sides. For
a group arriving at level `d`, the rank cuts on
that plane give the next position interval. The
traversal processes low predicate bits first.
Its **leaf visitation order** can therefore differ
from predicate order. Each leaf writes at its own
terminal PS positions. When an upper plane covers
only a local pivot interval, a whole low-prefix
group lies inside or outside that interval. The
outside case is terminal. Inside, subtract the
pivot origin before reading the plane and add it
back to both child intervals. This also covers
multiple local levels. No inversion or search is
needed per final owner.

A source with one predicate per subject has an
implicit root `0..m`. Otherwise its initial list
is a run of identical subject codes for each
nonempty SP row. The root and every projected
list use the same unary and packed storage as
the object frontier. A source split has exactly
as many child entries as parent entries. Apply
the A96 split witness with `m` entries, universe
`S` and depth equal to the actual number of X
planes, including any folded planes. With source
scratch bound `Qx`, resident map bytes `L` and Y
route bytes `Qy`, the admission cost is

```text
65536 + max(4m + Qx, L + Qy).
```

Every source list is released before the predicate
page directory is assembled. All of those pages
and the resident owner vector are charged during
the Y traversal. The number of appended X entries
can reach `m * (depth + 1)` even though peak memory
is much smaller. The checks include this traffic
separately from the Y lists.

**Controlled replay.** The same 17 A93 images give
17 OPS and 17 POS requests at three stops each. Both
`stream` and `stream` plus `split` succeed at the exact
grant, refuse one byte short without output, and agree
with the strict external tape and public route. The 816
visited prefixes include duplicate comparisons under
the ordinary public entry point. All fixed-predicate
POS traces retain the original lookup method. X costs
below are computed from the A96 direct run by subtracting
its inverse lookup cost from that run's reads to obtain
the common Y and translation reads. Delta columns are
stream minus A93. The same X deltas hold at every stop
and on all tested layouts of a given graph.

| Graph | X peak B | X reads B | Δ reads B | Δ buffered entries | Prior stage B | Stream stage B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ontology | 26,544 | 17,568 | +1,136 | −13,605 | 310,164 | 239,352 |
| citations | 0 | 0 | −3,136 | 0 | 150,352 | 101,804 |
| distributed | 151,512 | 9,770,864 | +1,069,792 | −4,781,308 | 1,500,000 | 1,215,120 |
| wide | 43,272 | 9,284,760 | +961,856 | −2,538,945 | 858,216 | 633,176 |
| ladder | 188,744 | 5,442,320 | +776,872 | −5,187,945 | 1,800,000 | 1,458,088 |
| tie | 0 | 0 | −37,504 | 0 | 1,800,000 | 1,218,752 |
| grid | 392 | 224 | 0 | +431 | 5,172 | 3,920 |

There is **no reduction in total admitted bytes**
from replacing the X construction alone on any of
the 34 requests. The live resident table plus the Y
route determines the peak throughout. Adding the
split witness lowers 30 grants and ties four, exactly
as in A96. On OPS, ten of 17 read more immutable bytes,
five fewer and two the same. The separate count of
buffered entries falls in ten, is unchanged in five
and rises in two. Reading fewer bytes or buffering
fewer entries does not establish lower elapsed time.
The reduced X scratch matters if a consumer can use
the generated subject runs directly, avoiding the
resident array of `m` full-width subjects.

For reproduction, compile `monotone_compare.rs` with
`--cfg 'feature="monotone_trace"'` at isolated revision
`9e9481539efe825bec8d9c7765c7a06041a3c19e`. Run from
`bench/vldb/unified/succinct` with the A93 builders.

```sh
python3 -B source_check.py --data "$D" --flat "$FLAT" \
  --stream "$STREAM" --clip "$CLIP" --driver "$DRIVER" --output "$NEW"
python3 -B source_check.py --data "$D"
python3 -B -m unittest test_source_check test_split_check
```

The second command checks retained receipts in
`results/source-a97`. Omitting `--data` checks saved
real input identities, including the original tapes,
and regenerates synthetic cases. The source tuple is
X depth, X allocation bound, observed peak X queue
bytes and entries appended. `cli.txt` preserves 24
refusals alongside two accepted probes. All counters
are structural diagnostics under the A93 conventions.

### A98 random access to ranked subjects during a broad OPS scan

`TL_SUCCINCT_MONOTONE_OWNERS=packed` builds a temporary
compressed PS owner map. The option is restricted to
broad OPS. A fixed predicate retains the A93 selector.
It composes with the separate A96 `split` bound. No
persistent data or default behavior changes.

```mermaid
flowchart LR
    A["A97 X source"] --> B["one u32 per PS group"]
    C["A98 interval census"] --> D["exact packed grant"]
    D --> E["A97 X source"]
    E --> F["store ranked gaps at final PS addresses"]
    F --> G["temporary low, unary high and select samples"]
    G --> H{"owner found within eight high words?"}
    H -->|yes| I["ordered output"]
    H -->|no| J["original X inverse for one PS rank"]
    J --> I
    B --> I
```

**What is reused.** A33 already exploits monotonicity
of slack within a predicate for a forward-only tiled
sweep. Its cumulative high buckets track increasing
visits with at most 256 predicates. A98 needs random
PS ordinals in object order. It combines the A97
source, the existing A93 predicate pages and ordinary
Elias–Fano select with a single-lookup escape to X.
The claim here is a change to the layout and execution
of this temporary map. Subtracting the rank, sampling
select and Elias–Fano coding are existing techniques.

**Encoding and proof.** A predicate has `g` distinct
subjects from `0..S`, with zero-based ranks
`s_0 < ... < s_(g−1)`. Thus `δ_i = s_i − i` lies in
`[0,S−g]` and is nondecreasing. At width

```text
b = floor(log2(max(1, floor((S−g+1)/g))))
h = floor((S−g) / 2^b)
```

the first field stores `g b` low bits. If `h > 0`
the second field uses `g+h` bits with ones at
`i + floor(δ_i / 2^b)`. These positions are strictly
increasing and below `g+h`. If `h = 0` all high
digits vanish, so the second field is absent. When
`g = S` neither field exists.

The A97 leaf order can permute whole postings. Its
emitter writes each posting at its own assigned offset
in ascending local rank, checking continuity, subject
order and slack range. Store the high position of every
64th one when high digits are present. To recover a
subject, take the sampled predecessor, mask bits
preceding it and count set bits in increasing word
order. When the remaining rank lies in the next word,
select restores the exact position. Subtracting the
ordinal recovers the high digit. Joining the two fields
and adding the ordinal recovers the subject rank.
Eight high words bound this walk. If they are
insufficient, the original inverse of X and the
subject delimiter recover exactly that one PS
address. The next address can still use the table.
A 131,072-subject test with an 8,192-member posting
and a large central gap incurs 63 such misses. All
8,192 subjects are checked again in descending order.

**Memory.** Let `m` be the sum of group counts `g`.
Let `W` be the sum of low and high field sizes in whole
64-bit words, rounding each field separately. Let `A`
count the 32-bit select samples. Each of the `P`
postings has a 24-byte header. Including predicate
pages and their reserved mask capacity, the live
map and admitted query bytes are

```text
J = ceil(m/64)
L = 24P + 4J + 8 min(J,P−1) + 8W + 4A
grant = 65536 + L + max(Qx,Qy).
```

The map lives throughout both phases. `Qx` bounds the
X stream and `Qy` includes the Y queues and dense arena.
The census prices all postings before declaring
admission. Building the map repeats the predicate
interval lookups. Both passes are included in the
immutable read counter, even if the first externally
visible row stops the scan.

On the 64-bit worker the 32-bit offsets cover `m` up
to `2^32−1` and `P` up to 65,536. Each shift is at most
31, `g+h < 3g`, `W ≤ 34m/64 + 2P` and `A ≤ m/64 + P`.
Every high position fits since `g+h ≤ S`. Legacy
stream reader and builder restrictions still apply.

An independent size bound requires no degree census.
The width proof in A96 applies with list length `g`
and universe `S−g+1`. For any common low width `k`
the unrounded size of every posting is at most
`(1+k)g + floor((S−g)/2^k)`. Omitted high fields
can only reduce that size. Summing the bounds, adding
at most 126 padding bits per posting and minimizing,

```text
64W ≤ 64 ceil((126P + min_k ((1+k)m + floor((PS−m)/2^k))) / 64)
A ≤ floor((m+63P)/64).
```

For fixed `P,S` this bound on `L` is nondecreasing
in `m`. Incrementing `m` adds at least one bit to each
linear part and removes at most one bit from its
floored term. Both queue bounds are also nondecreasing.
This permits integer binary search for a sufficient
admission boundary. For 1,253,567,798 edges at the
subject and predicate bounds of 92,498,623 and 8,604,
use 31 object bits, up to 15 predicate planes, a
131,072-row dense arena and `split`. A query grant of
1,792 MiB suffices through **534,057,572** PS groups.
The bound there is 1,879,048,188 bytes and increases
to 1,879,048,196 at the next group. Exact postings
may still fit above this sufficient boundary. At one
group per edge the conservative upper bound is
3,128,445,268 bytes. These are query allocation bounds,
excluding the image and application, with no claim
about the actual population or runtime of the full
dataset.

**Same-image results.** Replaying the 17 prior
images at the same three stops gives 816 checked
visits with and without `split`, including the public
route. The table reports the streaming builder's OPS
requests. All byte columns are per traversal. Delta
columns use A97 with the same split witness as the
control. The extra read column includes the repeated
census and any fallback. A buffered entry can denote
one packed-word update or an ordinary array assignment.

| Graph | A97 grant B | A98 grant B | A98 live B | Extra reads B | Δ buffered | Inverse calls |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ontology | 762,048 | 565,028 | 13,020 | 35,680 | −24,022 | 167 |
| citations | 1,075,156 | 974,944 | 1,592 | 0 | −25,058 | 0 |
| distributed | 2,121,844 | 1,858,884 | 783,924 | 8,260,720 | +311,118 | 0 |
| wide | 1,643,316 | 1,591,076 | 546,724 | 8,071,096 | +158,651 | 0 |
| ladder | 2,375,752 | 1,932,284 | 812,788 | 4,193,512 | +361,166 | 0 |
| tie | 2,220,752 | 1,020,776 | 18,776 | 0 | −299,999 | 0 |
| grid | 911,584 | 908,184 | 112 | 0 | −860 | 0 |

All 17 OPS live maps and grants shrink relative to
A97. Ten full requests read more immutable bytes and
seven tie. Buffered counts rise in seven and fall in
ten. Fixed-predicate POS is unchanged. In ontology,
the 167 individual inversions add 35,584 bytes and
the census adds 96. In distributed, the extra census
alone costs over eight million bytes before serving
even a one-row request. The image bytes read exclude
temporary-table lookups, which are additional work
even when immutable reads tie. A graph with 65,536
singleton postings and the same number of subjects
makes the packed map larger than the original. The
per-posting headers alone occupy 1,572,864 bytes.
These costs preclude a universal speed or memory
claim.

**Replay.** Use the A93 builders and compile the
A98 `monotone_compare.rs` at isolated source
`60209fd429572f5d4b3c4eefa1f7cc1e4ff72536`.

```sh
rustc +1.100.0 --edition=2021 -Ccodegen-units=1 -O -Dwarnings \
  --cfg 'feature="monotone_trace"' monotone_compare.rs -o "$DRIVER"
python3 -B packed_check.py --data "$D" --flat "$FLAT" \
  --stream "$STREAM" --clip "$CLIP" --driver "$DRIVER" --output "$NEW"
python3 -B packed_check.py --data "$D"
python3 -B monotone_failures.py --stream "$STREAM" --driver "$DRIVER" --joint --packed
python3 -B packed_cost.py
python3 -B -m unittest test_packed_check test_source_check test_split_check
```

The checker sorts uncompressed distinct triples
independently and predicts every sample, high-word
read, low-word read and fallback from the answer
order. `results/packed-a98` also retains per-predicate
counts and the contact totals at each stop. Omitting
`--data` relies on these saved counts for real graphs.
The `packed` tuple contains census read bytes, payload
words, sample count, sample lookups, high words read,
low words read, fallbacks, inverse bytes and construction
assignments. These counters exclude operations on stack
variables and allocator overhead. Construction and
query charges are separate from file size.

### A99 share the predicate census and the X leaf addresses

A98 pays two full predicate censuses. The first
establishes the grant. The second lays out the
postings. With thousands of predicates, many
lookups traverse identical low-bit prefixes in X.

The opt-in `TL_SUCCINCT_MONOTONE_CENSUS=leaves`
under `TL_SUCCINCT_MONOTONE_OWNERS=packed` counts each
occupied low-bit prefix once. The recursion visits
the same split intervals as the later A97 stream.
For this first pass only the lengths matter. In the
second pass X is already transporting subjects, so
each leaf reserves its posting from its known span
and writes its address to the numeric predicate's
slot. After releasing X queues, the page headers
are constructed from the slots without re-reading X.
A slot with the sentinel `u32::MAX` represents an
unvisited predicate. Even at the maximum supported
group count no nonempty posting can start there.
The trace charges one additional initialization
per predicate. The admission formula remains
unchanged to separate access cost from capacity.

```mermaid
flowchart TD
    P["A98 P independent paths"] --> Q["price fields"]
    Q --> R["P independent paths again"]
    R --> S["header array"]
    S --> T["fill at known PS addresses"]
    A["A99 one traversal of occupied X prefixes"] --> B["sum field sizes in leaf order"]
    B --> C["check grant"]
    C --> D["X emits subjects at its leaves"]
    D --> E["write postings and retain numeric predicate addresses"]
    E --> F["derive headers from postings"]
    F --> G["same packed select"]
    T --> G
```

**Correctness and read cost.** Ordered stable
partitioning yields one terminal interval for each
predicate, even if the physical traversal permutes
their visitation order. A local pivot level changes
only the origin for coordinates in its interval.
A99 carries the actual low digit word through the
occupied prefix tree and applies the existing
inverse label mapping at a leaf. The posting
length, low width, sample count and number of words
do not depend on the visitation order. The
directory construction verifies contiguous PS
addresses in numeric order before any output.
Consequently every temporary address lookup
recovers the same subject and predicate as A98.

For one occupied prefix `v` let `c(v)` denote the
number of image bytes inspected by its two rank
cuts, and `k(v)` the number of distinct predicate
leaves beneath it. The A98 one-pass census costs
`C = sum_v k(v)c(v)`. A99 costs
`H = sum_v c(v) ≤ C`. Both use the same prefix
splits during X transport. No predicate path is
looked up after that transport in A99. For any
nonempty prefix of one accepted OPS visit,

```text
read_A99 = read_A98 − 2C + H.
```

This is an exact accounting identity for the image
read counter, including leaves with only one child
and folded levels. It covers one preflight and one
successful execution. The explicit zero and
one-byte-short refusal probes are separate visits.
Temporary memory writes, CPU and allocator effects
are outside this identity. A99 also pays for label
reconstruction at each leaf. Fixed-predicate POS
retains the original path.

**Measured structural costs.** The table gives the
streaming-builder OPS request. C and H are one-pass
census bytes. Each other numeric column is a total
image read counter at completion. Held identical
between A98 and A99 are all answer stops, grants,
fallback reads and payload sizes.

| Graph | C | H | A93 | A98 | A99 |
| --- | ---: | ---: | ---: | ---: | ---: |
| ontology | 96 | 48 | 3,615,376 | 3,652,192 | 3,652,048 |
| citations | 0 | 0 | 17,044,096 | 17,040,960 | 17,040,960 |
| distributed | 8,260,720 | 733,808 | 67,714,096 | 77,044,608 | 61,256,976 |
| wide | 8,071,096 | 734,416 | 76,326,896 | 85,359,848 | 69,952,072 |
| ladder | 4,193,512 | 482,336 | 34,973,744 | 39,944,128 | 32,039,440 |
| tie | 0 | 0 | 37,504 | 0 | 0 |
| grid | 0 | 0 | 224 | 224 | 224 |

This is 816 prefix checks over the original 17
images, including the public route, separate and
joint with the A96 split bound. All 17 OPS grants
and buffered counts decline relative to A93.
Twelve completions read fewer bytes, two tie and
the three ontology layouts regress. Against A98,
ten read fewer and seven tie, but all 17 incur the
additional bin initialization. The 167 full
ontology inversions remain. Fixed-predicate POS
does not use this census. This evidence supports
a cheaper way of computing the packed layout,
with no latency or production-default claim.

```sh
# Compile the A98 driver command at 7e9ff65b4dcee45e0b9b6caed17d392b9ab88473.
python3 -B census_check.py --data "$D" --flat "$FLAT" \
  --stream "$STREAM" --clip "$CLIP" --driver "$DRIVER" --output "$NEW"
python3 -B census_check.py --data "$D"
python3 -B monotone_failures.py --stream "$STREAM" --driver "$DRIVER" --joint --leaves
python3 -B -m unittest test_census_check test_packed_check
```

The checker uses `results/census-a99` and the A98
control archives. It verifies the census identity
at each stop, the extra bin initialization and all
prior position, memory and response checks. The
retained CLI run includes the 24 malformed requests.
For sensitivity to domain size, if the object domain
has at most 305,877,616 entries, its width is 29 bits.
Holding the other A98 bounds fixed raises the
sufficient 1,792 MiB group boundary from 534,057,572
to 539,039,880. This conditional calculation is
independent of the sampled input and does not
establish that either pilot or full image satisfies
the preconditions.

### A100 exact packed select with sparse samples on both axes

The 167 inversions in the ontology pilot expose a real
limit of an eight-word walk. A skewed gap can separate
adjacent subjects by many high words. With
`TL_SUCCINCT_MONOTONE_DIRECTORY=slab` on the packed
owner route, two sparse arrays replace the A98 sample
array. A100 uses the same unary and low fields. This
option is independent of the A99 leaf census.

```mermaid
flowchart LR
    A["A98 each 64th one"] --> B["scan up to eight high words"]
    B --> C["escape to X on a large gap"]
    D["A100 each 256th rank"] --> E["bracket the owning slab"]
    F["first rank at or beyond each 256-bit boundary"] --> G["predecessor inside brackets"]
    E --> G --> H["select in at most four high words"]
    H --> I["join with the unchanged low field"]
```

**Construction.** A posting with `g` subjects and
`h > 0` high gaps has `u = g+h` high bits. Write
`x_i` for the bit position of the i-th one. For each
positive multiple `256k < g` store `floor(x_(256k)/256)`.
For each positive multiple `256j < u` store the number
of ones strictly before that bit. Both arrays have
32-bit entries. The second array can contain repeated
ranks. A one arriving at position `x_i` closes every
unfilled boundary at or before that position with
rank `i`. Any boundaries after the final one receive
`g`. This writes both directories in one pass. A
posting with no high bits needs neither array.

**Selection.** The predecessor and successor ordinal
samples, or the outer endpoints, bracket the 256-bit
slab containing `x_i`. The last slab start with count
at most `i` is the correct slab. The count at its
start removes all preceding ones. At most four high
words contain the requested residual rank. For any
representable posting this costs at most two ordinal
samples, one initial rank and 24 rank comparisons,
plus those four words and at most two low words.
Empty runs of slabs are skipped by the predecessor
search even when every count on the run is equal.
The construction needs no further access to X when
decoding the owner. The instrumented tests verify all
ranks in reverse order on postings with both leading
and trailing gaps and on full-width subject domains.

**Space.** The total sample count is

```text
floor((g−1)/256) + floor((g+h−1)/256)
    ≤ floor((4g−3)/256) = floor((g−1)/64).
```

Here `h < 2g` follows from the low-width choice. This
uses at least one fewer sample than `ceil(g/64)` on
every posting with high bits. Posting headers have
the same size. The result bounds worst-case select
without introducing another image or requiring an
offline distribution model. The extra binary search
can increase the number of temporary-array reads.
This is a query scratch design using established
rank and select techniques.

**Same-image evidence.** At the A93 requests and
stops, replay both A98 with the new directory alone
and A99 with the new directory plus the split bound.
The comparison below uses the latter and the same
A99 controls. Grants include the whole controller
reservation. Field access bytes count four bytes
per directory entry and eight per unary or low
word touched on a lookup. This excludes bin headers,
predicate pages and write traffic. The counters
describe requested fields without modeling cache
residency, physical transfer or elapsed time.

| Graph | A99 grant B | A100 grant B | Δ immutable B | A99 lookup fields B | A100 lookup fields B |
| --- | ---: | ---: | ---: | ---: | ---: |
| ontology | 565,028 | 564,916 | −35,584 | 418,784 | 652,188 |
| citations | 974,944 | 974,944 | 0 | 0 | 0 |
| distributed | 1,858,884 | 1,824,320 | 0 | 5,463,440 | 4,946,000 |
| wide | 1,591,076 | 1,556,076 | 0 | 4,136,088 | 4,519,560 |
| ladder | 1,932,284 | 1,897,848 | 0 | 6,980,952 | 7,072,356 |
| tie | 1,020,776 | 1,020,776 | 0 | 0 | 0 |
| grid | 908,184 | 908,184 | 0 | 0 | 0 |

The table reports complete streaming-builder OPS
visits. Of the 17 OPS images, ten have lower grants
and seven tie. All 167 full ontology inversions
disappear. Lookup field traffic rises by 233,404
bytes there and rises on wide and ladder. The
additional field accesses on ontology exceed the
immutable read saving. Distributed's many short
lists often fit in a single slab without samples.
The 17 fixed-predicate POS comparisons retain the
prior route. Thus the new directory helps bound
fallback costs and storage, with substantial
remaining risks for short lists and latency.

Compile the usual comparator at isolated source
`2a1a953b507e411a8f1e6695aa41422f64c2e503` and use

```sh
python3 -B slab_check.py --data "$D" --flat "$FLAT" \
  --stream "$STREAM" --clip "$CLIP" --driver "$DRIVER" --output "$NEW"
python3 -B slab_check.py --data "$D"
python3 -B monotone_failures.py --stream "$STREAM" --driver "$DRIVER" --joint --slab
python3 -B -m unittest test_slab_check test_census_check
```

`results/slab-a100` preserves the 816 visited
prefixes and 24 malformed CLI rejections. The checker
computes the owning slab from direct uncompressed
positions, then verifies each predecessor step, high
and low word count. It also checks exact reductions
of both construction stores and capacity. In the
`packed` tuple, the directory count and access fields
now include both axes.
