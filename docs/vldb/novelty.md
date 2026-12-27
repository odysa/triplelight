# What the TripleLight evidence can distinguish

[Unified manuscript](paper.md) · [Earlier CRJ literature notes](../crj-related-work.md) ·
[Research-track call](https://www.vldb.org/2027/call-for-research-track.html)

The claim under test is that **one ordered RDF relation can support three kinds
of reuse without losing SPARQL multiplicities**. A POS scan may borrow rows
from OSP. A consumer may shrink repeated joins into endpoint weights. A
reachability join may decide a group of endpoint pairs once and apply the
weights. Which costs each transition removes is an empirical question.
The [running example](example/README.md) records actual native execution.
The supplied-factor class measurements still require a common upstream
producer before making a full-query comparison with that reader.

This matrix uses source revision `e2057861` and the later study
archives linked below. The
[earlier demonstration](../paper/main.tex) describes a different configuration
and supplies no measurements for this argument. Papers below are primary
articles or author copies of published work. The search on 21 December 2026
covered compressed RDF permutations, direct execution over packed arrays,
factorized aggregation, multi-pair graph search, dynamic hitting sets, online
covering, set-request paging, positive body chasing, succinct binary
and ternary relations, graph grammars, tensor indexes and cell probes.
It is a focused prior-art review. Priority remains open.

## 1. Storage and construction

| Closest precedent | Overlap a reviewer should credit | Distinction to test in TripleLight | What would weaken the claim |
|---|---|---|---|
| [RDF-3X, PVLDB 2008, §3](https://www.vldb.org/pvldb/vol1/1453927.pdf) and [Hexastore, PVLDB 2008, pp. 1011–1012](https://www.vldb.org/pvldb/vol1/1453965.pdf) | Compressed ordered indexes, merge joins and shared terminal lists all predate this work. | Build POS by stable scatter from OSP with predicate ranges from PSO. Preserve the logical order when a frame references a physical interval. | If scatter alone gives the gain, attribute it to construction. Keep ordinary sort, scatter-only and shared variants separate. |
| [HDT-FoQ, ESWC 2012](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf) and [Perego, Pibiri and Venturini, TKDE 2021, §3.2](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=7) | **Closest permutation precedent.** The latter compress POS using OSP subtrees. A subject becomes its rank among the children of the same object. The authors [report about a threefold slowdown for `?PO`](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=10) from resolving each match through OSP. | A checked descriptor can replace the whole logical POS payload when it equals a contiguous interval in one or two OSP frames. Charge both donors and any rereads on fallback. | Compare per-subject rank translation under identical term IDs, headers and checksums. A win over independent permutations alone leaves this comparison open. |
| [WebGraph, WWW 2004, pp. 597–598](https://vigna.di.unimi.it/ftp/papers/WebGraphI.pdf#page=3) and [Pibiri, On Slicing Sorted Integer Sequences, §3.1](https://pages.di.unipi.it/pibiri/papers/Slicing.pdf#page=5) | Copy blocks from earlier lists and implicit full or empty chunks in fixed universe intervals are established techniques. | Distinguish a verified donor suffix, adjacent raw bytes and decoded endpoints retained from range lookup. For implicit consecutive IDs require a common prefix, strict order, matching fences and cardinality in the same immutable image. | Separate bytes avoided, decoding avoided, calls grouped and validation cost. Replaying a verified interval gives no general claim about new list encodings. A longest feasible group can minimize group count under fixed caps while reading extra bytes. |
| [The Ring, TODS 2024](https://doi.org/10.1145/3644824), [CompactLTJ, VLDB Journal 2025, §3.3](https://link.springer.com/article/10.1007/s00778-025-00945-5) and [compressed multijoins, Information Systems 2026](https://users.dcc.uchile.cl/~gnavarro/ps/infsys25.pdf) | Cyclic navigation, partial tries and compressed suffix arrays support several access orders without storing six independent tries. See the [authors’ restriction on Ring Theorem 7.9](https://users.dcc.uchile.cl/~gnavarro/fixes/tods24.html). | Keep the ordered prefix interface of an external builder and disk reader. Measure full-file overhead, donor amplification, cold seeks and end-to-end term delivery. | Compare both index-only and full-store bytes at equal dictionary and duplicate policy. Withhold relative efficiency claims without an equivalent kernel run. |
| [COTTAS, ISWC 2025](https://sferrada.com/publication/2025-iswc-arenas-guerrero-cottas/2025-iswc-arenas-guerrero-cottas.pdf) and [FastLanes, PVLDB 2025](https://www.vldb.org/pvldb/vol18/p4629-afroozeh.pdf) | Columnar RDF, dictionary and run encodings, vectorized decoding and multi-column compression are established. | Charge exact payload bytes after candidate screening. Separate byte-compatible packing from new codecs, new codecs from sharing and source translation from sorting. | Sampling can skip useful encodings. Report full builds, external scratch, startup and random probe costs even when sampled index bytes improve. |
| [CliffGuard, SIGMOD 2015](https://doi.org/10.1145/2723372.2749454), [Bertsimas and Sim, Mathematical Programming 2003, Theorem 3](https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/Robust%20Discrete%20optimization%20and%20Network%20Flows.pdf#page=8) and [Wu et al., INFORMS Journal on Computing 2022](https://pubsonline.informs.org/doi/10.1287/ijoc.2022.1189) | Robust physical design, converting budgeted uncertainty to nominal choices and dual substitutions for regret all have precedents. | [Price an informed comparator](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-regret.md) in a menu with zero, one or two additional calls per frame. Check the error bound against integer allocations. | A lower modeled loss on a sampled set of frame options gives no bound for the complete store, observed cache misses or wall time. |

[The Ring, Lemma 3.5](https://aidanhogan.com/docs/ring-graph-wco.pdf#page=11)
already proves that stably promoting any one attribute to the front
preserves the order of the others. This covers SPO to PSO or OSP and
OSP to POS. Attribute any distinction to the physical implementation,
including bounds on temporary storage and lookup amplification.

Evidence so far includes [one billion-scale import](../perf-vldb-wave48.md),
[adaptive lane checks](../adaptive-frames-v1/README.md) and a
[17-layout experiment](../shared-layout-study.md). On a BSBM-like fixture,
contiguous sharing saved 7,969,786 bytes relative to the same executable
with local adaptive POS. Cold HTTP process reads rose from 70.15 to
84.29 MiB. A separate [capped layout study](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-call-study.md)
kept the writer fixed while changing the call allowance. On a LUBM-like
fixture, fewer modeled calls increased both stored and full-pass bytes
yet improved both first-request HTTP totals. Neither storage nor the
pass model predicts observed latency alone.

The [paired lane study](https://github.com/odysa/triplelight/blob/30d35014708f367a066fbeed1bfe5ff7d19f16fa/docs/paired-lane-savings.md)
also measures how much two local policies save on the **same** bytes.
The overlap on generated LUBM-like data was 80,926 bytes out of
22,230,925 saved by dictionaries alone. On WatDiv-like data it was
1,126 out of 1,228. A general statement about complementarity would
discard the second case.

**Value order and aggregate order require separate checks.** A
[lossless term encoding](architecture.md#term-identity-grouping-and-path-evidence)
can change the order in which an aggregate receives its inputs. In the
[eight-workload study](../../bench/results/value-ids-local-01/README.md)
the final panel retained 72 strict disagreements among 6,264 calls.
The stratified source arm matched all 3,024 of its calls.
On a [separate stress panel](../../bench/results/value-folds-local-01/README.md)
V10 matched the historical main build on 120 of 120 fixed folds
and Jena on 40. Floating-point order and integer overflow both mattered.
Five more paired-layout disagreements remained on filtered or wrapped
stars. Preserve the typed inputs and compare fold order, intermediate
types and overflow before attributing a difference to encoding.

### Level 4 and the single-payload claim

The [registration](roadmap.md) separates candidate designs from
measurements. Six logical orders, bidirectional navigation and direct
execution over a compressed representation all have precedents.
Distinguish a **logical view**, one **self-sufficient encoding** and
**small redundancy in bits**. The first need not imply either of the
others. These are independent checks of published work against the
research question, with no design or performance assumptions about
the competing prototypes.

| Primary source | What already exists | Discriminating comparison |
|---|---|---|
| [HDT](https://aic.ai.wu.ac.at/~polleres/publications/fern-etal-2013-HDT-JWS.pdf#page=10) and [HDT-FoQ](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf) | Compact dictionary and triple components, bitmap-delimited lists and additional structures for reverse access. | Match dictionary and IDs or charge translation, all reverse structures, missing-pattern scans, checksum and reopen costs. |
| [The Ring](https://aidanhogan.com/docs/ring-graph-wco.pdf) and [compressed multijoins, §§4–5](https://users.dcc.uchile.cl/~gnavarro/ps/infsys25.pdf#page=18) | **One bidirectional Ring already handles all six orders needed by Leapfrog Triejoin.** Cyclic navigation over a compressed relation is the closest precedent for this access claim. | Match six ordered streams and leap operations, showing both directions, prefix lengths, first row, complete scans, preparation, bytes and cold locality. A four-index ablation cannot answer this comparison. |
| [RDFCSA](https://link.springer.com/article/10.1007/s11227-022-04890-w), [LTJ extension, §4](https://users.dcc.uchile.cl/~gnavarro/ps/infsys25.pdf#page=14) and [xCompactLTJ, §3.3](https://link.springer.com/article/10.1007/s00778-025-00945-5) | Circular SPO suffix sorting serves triple patterns and binary joins. The LTJ extension adds an OPS compressed suffix array to leap in the other direction. Partial trie switching represents 12 of 18 trie levels in xCompactLTJ. | Distinguish triple-pattern coverage from order-preserving next and seek. Count both CSAs or every partial trie, and charge switching and restart work. |
| [Barbay, Claude and Navarro, §§5–6](https://users.dcc.uchile.cl/~jbarbay/Publications/2013-IC-CompactBinaryRelationRepresentationsWithRichFunctionality-BarbayClaudeNavarro.pdf#page=10) and [K²-triples](https://arxiv.org/pdf/1310.4954#page=18) | Wavelet-based binary relations support rich range operations. Compressed predicate matrices handle both axes and joins within and across axes. | Price all predicate lookup structures, wildcard predicates, unequal endpoint alphabets, random probes and long scans. Compare compressed work at fixed answer order and degree. |
| [Interleaved K²-tree, §§3–4](https://arxiv.org/pdf/1707.02759#page=6) and [BMatrix](https://arxiv.org/pdf/2002.11622#page=2) | Ternary indexing can interleave per-partition matrices. BMatrix uses two endpoint incidence matrices with an auxiliary structure. Both address limitations of many separate predicate partitions. | Vary predicate count and skew independently of graph size. Include shared subtree dictionaries, tile padding, remaps and every link between incidence structures. |
| [HDT predicate families in RDF-TR](https://research.wu.ac.at/ws/files/18758092/HDTpp_journal_Submission_2019%20%288%29.pdf#page=18), [Tentris](https://link.springer.com/chapter/10.1007/978-3-030-62419-4_4) and [Hashing the Hypertrie, §§3–4](https://link.springer.com/chapter/10.1007/978-3-031-19433-7_4) | Shared subject signatures, type-enriched predicate families, tensor slices and deduplication of equal nodes have direct RDF precedents. | Disentangle repeated predicate sets, equal neighborhoods, repeated subrelations and identical query answers. Test collision-safe reconstruction, ordering, updates where claimed, and the irregular case with almost no sharing. |
| [Qdags, §3.2](https://drops.dagstuhl.de/storage/00lipics/lipics-vol155-icdt2020/LIPIcs.ICDT.2020.21/LIPIcs.ICDT.2020.21.pdf#page=6), [Maneth and Peternek](https://doi.org/10.1016/j.is.2018.03.002) and [gRDF, §3](https://www.mdpi.com/1424-8220/22/7/2545) | Quadtree completion supports compact joins. Graph grammars compress repeated substructures and can directly answer reachability. RDF compression combining grammar replacement and K² structures exists. | Show what is shared across repeated blocks and what must expand for six sorted views. Measure the cost of an exact weighted path count, a bag-producing query, negative endpoints and certificate reuse. A grammar-size reduction alone cannot establish a query gain. |

**Endpoint classes.** The [experimental class reader](https://github.com/odysa/triplelight/blob/25713c313c421dc709da0d4cd40041a4547f4b97/bench/vldb/unified/hybrid/README.md)
replaces both endpoint alphabets by classes. Separate equal-row
and equal-column partitions are established in
[two-mode blockmodeling](https://www.analytictech.com/borgatti/papers/2modeconcepts.pdf#page=17).
[Equivalent data vertices](https://www.vldb.org/pvldb/vol8/p617-ren.pdf#page=5)
and [factorized RDF stars](https://arxiv.org/pdf/2003.05238#page=11)
are direct precedents. Hashing the Hypertrie above covers equality
of entire tensor slices. A bitmap and wavelet matrix for the
nonminimum members specialize known binary relation methods. Compare
the costs of ordered expansion and exact shared-term joins against
one-sided and joint classes. Even with a diagonal quotient and fixed
class sizes, [the assignment of labels](role-classes.md#exact-original-id-lookup)
can cost nearly as much as both unindexed class streams.

For a fixed seek bound $l$ the gap-repair test uses the
**minimum** member of each [class](role-classes.md). If a
qualifying alias precedes the next admissible representative, its
owner must be below $l$. Check the gap by aliases or earlier
owners. The member directory, gather cost and startup checks
must all count. An arbitrary representative would invalidate
the seek argument. When partitioning the other endpoint,
[retaining just the first side's minima](role-components.md)
still distinguishes every different tagged neighborhood.
The 40 matched builds establish stability of these controls.
The 32-bit rank method already reduces peak memory without this
second filtering step.

**Attribution test.** On expanded YAGO, at ordinary term encoding,
moving from native to a plain succinct relation saved 8,255,690
bytes. Alphabet gap cuts saved a further 4,477,856, separate
roles 756,656 and the dictionary change 1,348,239. This ordering
explains the reported component sum. In compact YAGO, joint
classes without cuts increased the plain relation by 325,696
bytes. Comparing only native to a final package would obscure
the loss. A complementary [ten-million-row experiment](https://github.com/odysa/triplelight/blob/36c5312c6440bf9d7d14c88726c1491b5e4d47bb/docs/unified-adaptive.md)
found far fewer bytes on two-key probes but more on exact hits
after strip reordering. That experiment excludes term storage.

**Lower bounds.** [Golynski, SODA 2009](https://epubs.siam.org/doi/10.1137/1.9781611973068.69)
studies succinct cell-probe bounds including access to a permutation
and its inverse. [Garg et al., CCC 2026](https://doi.org/10.4230/LIPIcs.CCC.2026.41)
develop a general framework for systematic structures with a sketch.
The [directory argument](navigation.md) specializes to full reverse
lists and a guaranteed fraction of fast answers on every graph.
The no-probe case is a counting exercise. A modal bin is a repetition
code. The additional argument allows the identity of fast queries to
depend on probe results while some coordinates finish cheaply on every
graph with the same directory. Its tight regime optimizes directory
states alone. A payload-dependent answer need not obey a bound for
promised fast coordinates. Neither case establishes a total-space
limit for a particular RDF graph or a lower bound on cache misses.

The [directory rate](directory-rate.md) uses a covering with two
allowed set sizes. The standard [greedy covering by translates](https://arxiv.org/pdf/0910.3815#page=4)
and [finite-blocklength lossy compression](https://arxiv.org/abs/1102.3944)
already supply the covering and counting ideas. Here every answer
must be exact, including after a miss. The directory can determine
which alphabet a payload field represents. A payload supporting all
six orders independently would impose additional constraints.
Fixed fields plus exceptions have strong precedents including
[PFOR](https://ir.cwi.nl/pub/15564/15564B.pdf#page=6) and
[FastPFOR](https://arxiv.org/pdf/1209.2137#page=15). The
[fixed-rotation controls](directory-shifts.md) illustrate a failure
case for extrapolating from a directory saving to savings over a
packed store. The two strongest skew controls were added after the
initial results.

### What the directory proof adds

| Prior technique | Existing scope | Narrow distinction to challenge |
|---|---|---|
| [Makhdoumi et al.](https://arxiv.org/pdf/1308.5239) and [Pananjady and Courtade, IEEE TIT 2018](https://people.eecs.berkeley.edu/~courtade/pdfs/PananjadyCourtade_LocalDecodableTIT2018.pdf) | Local decoding, adaptive probes, sparse binary inputs and variable-length compression have existing lower bounds. | A [joint rate bound](directory-joint.md) permits slow queries but requires a minimum fraction to finish cheaply on each input. Check the argument on pairs of trees that may share only one deep bit address. |
| [Vatedka and Tchamkerten](https://arxiv.org/pdf/1909.06444) | Expected single-symbol access near entropy for memoryless sources is possible. | The query budget here is a per-word threshold, with a graph-specific directory paid once. For one-bit probes the proof prices an address shared by arbitrarily many queries, obtaining a curve as the directory budget grows. |
| [Cover, IEEE TIT 1973](https://isl.stanford.edu/~cover/papers/transIT/0073cove.pdf#page=2) and [modular matchings](https://www.math.emory.edu/~dwight/papers/5-DKS-Factors.pdf#page=2), extended by [Diwan, §2](https://www.cse.iitb.ac.in/~aad/postscript/levels.pdf#page=3) | Ranking constrained words and assigning labels using a sum of positions and a rank are established. | For $m=C(t-1)+1$ at exactly $C$ directory states, the [finite construction](directory-modal.md) may suppress true hits to allocate overflow without a graph-sized table. The modulus follows the outgoing degree. Repeated labels on entry are handled by telescoping integer interval lengths. |

The 82-target example needs exactly 134 payload bits even with
[four directory states](directory-four.md). Standard
[covering constraints](https://arxiv.org/pdf/2504.01932#page=2)
can ensure a close prediction for every word. A one-bit decoder
must also fit the words assigned to each exact mask into the
remaining bits, even when several queries share one address.
This proof is specific to the ternary block. There is no priority
claim for a general method of compressing integer lists or for the
matching and coding primitives. No result here bounds CPU cache
misses or certifies a candidate layout's total bits.

## 2. Compressed access and intermediate multiplicity

| Closest precedent | Overlap a reviewer should credit | Distinction to test in TripleLight | What would weaken the claim |
|---|---|---|---|
| [BitMat, WWW 2010](https://cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf), [TripleBit, PVLDB 2013](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf) and [EmptyHeaded, SIGMOD 2016](https://ppl.stanford.edu/papers/emptyheaded.pdf) | Compressed RDF joins, compact incidence representations and representation-specific set intersections including SIMD kernels are established. | Separate skipped packed IDs, decoded boundaries and construction of reusable projections. Measure common operator code over both local and borrowed intervals. | If the gain requires a warmed bitmap constructed from a full scan, report amortization and the first-use loss. An ID-only intersection gives no result serialization bound. |
| [Bakibayev et al., PVLDB 2013](https://www.vldb.org/pvldb/vol6/p1990-zavodny.pdf) and [Kùzu, CIDR 2023](https://www.vldb.org/cidrdb/papers/2023/p48-jin.pdf) | Independent products, partial aggregates and factorized graph intermediates predate TripleLight. | Push distinct endpoint IDs and multiplicities through Boolean closure. A group proof may settle overlapping path witnesses without enumerating each positive pair. | Compare a factorized count with explicit deduplicated demands at identical traversal settings. Enumeration of the Cartesian product after compression still costs one test per cell. |
| [Groß, ten Wolde and Boncz, CIDR 2025](https://www.vldb.org/cidrdb/2025/adaptive-factorization-using-linear-chained-hash-tables.html) and [Mulder, Fletcher and Yakovets, VLDB Journal 2025](https://link.springer.com/article/10.1007/s00778-024-00892-7) | Adaptive factorization and plan selection for seeded graph navigation already exist. | Test whether observable frame coverage, degree skew, multiplicity and budget predict *incremental* cost over the best available fallback. | Freeze on training fixtures. Compare every forced strategy, the default, the all-off build and a hindsight best arm on held-out queries. If most time precedes the closure, restrict the claim to the producer. |
| [SPARQL 1.1, §§9 and 18](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns) | The algebra dictates duplicate handling, identities, active graphs, scope and aggregate semantics. | Preserve witnesses even if several rows use one Boolean decision. Test zero hops, nonempty cycles, unbound slots, independent and correlated OPTIONALs, DISTINCT, overflow and error propagation. | A row count or an unordered digest for an ordered answer can hide a wrong result. Force fallback when a rewrite cannot establish independence. |

The [packed fixture](../packed-joint-gcp.md) crosses layouts and join
strategies. Its combined policy also changes the set of admitted codecs.
The [endpoint-mask experiment](../crj-endpoint-domains.md) reduced tests
from 655,360 to 2,172 on 18 active large synthetic queries, with exactly
1,300 traversal events both ways. Fewer calls, fewer materialized bindings
and fewer edges are different claims. [Mask reuse](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/crj-fan-gcp.md)
gave no hits on a held-out panel of 54 queries. On a separate V5 graph
the [physical probe comparison](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/crj-frames-gcp.md) held the
search fixed across seven arms. Retaining decoded positions improved
both geometric means. Forcing packed access lost at both interfaces.
Any claim for adaptive or shared frames needs evidence on those formats.

The [integrated study](attribution.md#the-integrated-held-out-comparison)
includes a negative control for the attribution. The candidate
default with compact storage has a warm HTTP ratio of 0.996 against
main on the larger held-out weighted count. On the same input the
product with cursor access already gives 679.785. The candidate
factorial contrast for packed access changes sign with size.
These results support the specific end-to-end composition on this
family. They do not establish the same effect for an arbitrary
path join, a different activated plan or a new graph distribution.

### Isolating the cost of a second ranking

The [grouped comparison](../../bench/vldb/sp2/group_counts.md) changes
the projection of SP²Bench Q4. On the larger graph, grouping by the
lower name, `replay` ranked 166,456 occurrences and `mirror` ranked
83,228 after the same single read. Both produced 78,350 groups.
The relevant control holds the binary and the shared read fixed.

The [serial replay](../../bench/vldb/sp2/ordered/README.md) links all
4,192 calls in 524 processes to typed reference summaries for eight
derived queries. Across two scales, Rust IDs, owned Rust terms, HTTP
and two sweeps, the 12 ratios of summed request time for `replay`
over `mirror` ranged from 1.147 to 1.577. Mirror lost nine of 480
individual slots despite winning every four-query block sum in that
comparison. The fixed baseline changes binaries. These runs predate
the spill and empty-prefix checks. Test admission and fallback costs
again before extrapolating to another workload or to concurrent use.

## 3. Competitive reachability joins

### From a graph quotient to an interrupted proof

| Precedent | What the comparison must preserve | Falsifying control |
|---|---|---|
| [Fan et al., SIGMOD 2012](https://doi.org/10.1145/2213836.2213855), [DAG reduction](https://gwern.net/doc/cs/algorithm/2017-zhou.pdf#page=3) and [modular decomposition](https://link.springer.com/article/10.1007/s41019-019-00099-9) compress for reachability. | Compare all ordered search prefixes, including interrupted lists, preserving direct arrivals, genuine positive self-return and the existence of an actual-ID meeting at each pair of mapped cuts. The [transfer](role-prefixes.md) permits a role in only one direction to be shared. | A quotient preserving all completed reachability answers can still reorder an early witness. Even exact twins lose their first literal meeting when the two lists enumerate them in opposite orders. |
| [Cluster BFS](https://www.cs.ucr.edu/~ygu/papers/ALENEX25/cbfs.pdf#page=2) exploits source proximity and [Orionet](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf) shares pairwise shortest-path searches. | A raw-to-class transfer uses exact tagged lists, independently of distances among roots. Under a common order, the least common neighbor survives the [two role marks](role-masks.md). The objective counts retained event prefixes. | An exterior-only proof needs extra marks. Missing one eligible ID can cost an unbounded factor. A lower offline minimum can coexist with almost doubled paired work in [the same pivot order](role-refinement.md). |
| [Volcano](https://15799.courses.cs.cmu.edu/spring2025/papers/04-volcano/graefe-icde1994.pdf#page=5) already closes iterator state. [Heap merging](https://people.mpi-inf.mpg.de/~mehlhorn/ftp/Mehlhorn-Sanders-Toolbox.pdf#page=130) already keeps one next candidate per stream. | Predict the [instantaneous alias charge](role-exposure.md), including suppression and one transient refill. Under [retirement](role-retirement.md) a retained row profile determines all four combinations of early checks and release. | Fewer starts need not lower a peak. If each source has an outgoing edge on the tested predicate, checking reverse before opening forward gives no additional peak improvement after retirement. Without that promise it can save one record. Record counts exclude map capacity, mask preparation, RSS and wall time. |

The reachability proofs concern an ordered scalar product or
fixed demands. They do not validate arbitrary repeated-variable
joins by class counts alone. The [worked graph](example/aliases.py)
keeps 23 positive bindings over four class demands despite only
24 representative triples in a 39-triple input. Running its
supplied factors on a compressed trial reader bypasses factor
production, term resolution and optimizer choice.

**Ordered service.** A lower prefix optimum cannot guarantee that the
next paired schedule uses fewer events. On the
[registered product](https://github.com/odysa/triplelight/blob/2572a3d0386668da9d79388d2c21f46e546a9f22/docs/vldb/role-guard-forecast.md),
immediate class evidence saves work at the first pivot but deprives
both later pivots of useful prefixes. Delaying direct credit to the
[selected literal cut](https://github.com/odysa/triplelight/blob/2572a3d0386668da9d79388d2c21f46e546a9f22/docs/vldb/role-guard.md)
restores the schedule guarantee. Its proof requires an exact lift of
the decision at either cursor's pause. The fixed-order and
merged-clock debt argument is shared work within this project.
The contribution to test is the concrete lift for compressed lists
and the choice of a product subsequence that pays every weighted
cell once, including collisions on the star diagonal. A role class
need not be a contiguous interval of IDs.

The [reverse-order correction](https://github.com/odysa/triplelight/blob/2572a3d0386668da9d79388d2c21f46e546a9f22/docs/vldb/role-guard-order.md)
supplies a separate falsifier. Grouping by selected target term
instead of reverse class can change which request starts a cursor.
Final answers and aggregate advances alone missed the discrepancy.
Require per-cursor order and count tests answered without any
advance. A delay guarantee on resumable logical work gives no
guarantee on an atomic compressed read.

The [minimum-witness result](role-reuse.md) is stronger than
final answer equivalence. Independent monotone lists can pause
after different numbers of events. Each search can keep only the
smallest arrival per expansion class across its entire prefix.
If the two prefixes meet, the smallest common ID survives in both
maps. This requires updating minima after expansion. The
[positive-return controls](role-seed-alias.md) also require a
positive arrival in the seed class even when it arrives through
a different member. A class already enqueued is insufficient.
These claims rely on common original-ID order. Arbitrary local
permutations invalidate them.

The [table organization](role-vector.md) uses standard sorted
insertion and geometric growth. Its comparison is the exact
accounting of variable entry widths, fixed direct credits and
simultaneous table lifetimes on the same traversal. A reduction in
the number of records does not establish a reduction in occupied
bytes, allocation pressure or dynamic lookup cost.

### When fewer events cost more

The relation worker counts weighted endpoint pairs connected by a
positive-length path. It takes supplied products. Count time includes
demand preparation and search. Image opening, reader preparation,
SPARQL factor production and response delivery lie outside this clock.
The studies reuse development inputs. Compare arms within each study
and keep ordinary products separate from synthetic fixtures and controls.

| Test | What the comparison isolates |
|---|---|
| [Guard and stream, #732](../../bench/results/role-clock-01/README.md) | Raw counting won every scored ordinary block against both guarded policies on both layouts in the guard trial. On the role layout, the median guarded/streaming ratio was 0.9906 for count alone and 8.3469 including reader preparation once per product. |
| [Bounded learning, #733](../../bench/results/role-memo-01/README.md) | Of 13 ordinary products per layout, only citations activated the table. It contributed about 85% of raw count time. Report activation and product weights before interpreting the aggregate. |
| [Traversal, #734](../../bench/results/role-gap-01/README.md) | Skipping aliases on the role layout and delivering heads directly on joint change physical work at fixed logical event counts. In a post hoc check excluding citations, the combined traversal and learning policy beat raw in zero of ten role blocks and nine of ten joint blocks. |
| [First arrival, #735](../../bench/results/role-first-01/README.md) | Hold the indexed witness table and reciprocal learning fixed. First saved events but decoded more postings. It won ten of ten ordinary blocks against Indexed on role and three on joint. |
| [One-hop coverage, #736](../../bench/results/role-first-01/cover/README.md) | With learning enabled on both arms, Cover reduced aggregate events yet took roughly three times as long as First on ordinary products. Lookahead reads and peak records rose. First won by median paired count time on all 55 individual products. |

**Do position hits predict savings?** The [paired-position experiment](../../bench/results/role-first-01/links/README.md)
(#738) kept the table budget fixed. Installing the inverse mapping too
won the median comparison on eight of 13 ordinary role products
and ten of 13 joint products. It lost all ten pooled blocks on each
layout. On role, 756 inverse hits came with a drop in total hits from
76,746 to 29,238 per ordinary block.

The [page experiment](../../bench/results/role-first-01/pages/README.md)
(#739) used those same products to tune the policy. The 10-bit `fill` rule
beat single-entry `local` on all ten ordinary block sums per layout. It lost 76 of
130 individual role slots and 73 of 130 joint slots. Removing citations
reversed both median ratios. The joint advantage survived removal
of any single block, including [block four](../../bench/results/role-first-01/pages/README.md#joint-citations-in-block-4)
with the largest differences between wall and child CPU times.
Compare [pin, replace and fill](experiments.md#positive-path-count-replays)
at fixed width to isolate admission. Comparing with `local` also
changes the encoding.

A repeated block tests timing variation on these products. To test a
selector, freeze its admission rule and vary alias locality and skew
on new graphs. Charge lookahead and table construction even when they
eliminate later deliveries.

### Scheduling and charging

**One cutoff for both prices.** In the [common-goal replay](../../bench/results/crj-composite-release-01/README.md)
(#721), the minimum delivery and distinct-key costs required different
opposite cutoffs in 36 of 432 jobs. Minimize the combined bill over
one feasible cutoff. The completed jobs stayed within twice this
optimum. Interrupting just after an opposite delivery exceeded twice
the partial optimum at 144 of 252 unresolved strict crossings. Pricing
each ambiguous preview at one extra unit on the online side broke the
unchanged bound on 32 jobs.

The [packed pending marks](../../bench/results/crj-packed-01/README.md)
(#725) saved eight charged bytes on 180 of 432 requests and tied on
252 with recording off and the tie rule fixed. The maximum stayed
at 2,184 bytes. Peak process memory and latency remain separate tests.

| Closest precedent | Overlap a reviewer should credit | Distinction to test in TripleLight | What would weaken the claim |
|---|---|---|---|
| [Wang, Johnson and Sokol, Transportation Science 2005](https://doi.org/10.1287/trsc.1050.0124) and [Orionet, SPAA 2025, §§4.2–4.4](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf) | A directed query graph can separate source and target roles, select roots by bipartite vertex cover, and share bidirectional work in a batch. | Price partial deterministic traversals with reusable verdicts and an oracle for the same Boolean certificate family. | Include minimum-cardinality cover, both tie orientations, forward, reverse, degree, independent and shared bidirectional policies. Label Boolean adaptations and reference simulations. A smaller root set may read more edges. |
| [Multi Reachability Query Processing, DASFAA 2007](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/dasfaa07multijoins.pdf), [PrefixSolve, WWW 2013](https://archives.iw3c2.org/www2013/proceedings/p423.pdf) and [Distributed Set Reachability, SIGMOD 2016](https://sairamgv.github.io/data/mod954-gurajada.pdf) | Reachability plans, shared RDF suffixes and reachability between two sets have direct predecessors. | Preserve streaming multiplicities on explicit demand. On an independent product, settle a weighted residual set per row from dynamic partial witnesses. | Use a converging interior with distinct endpoints and measure actual repeated deliveries to each root. Suffix sharing can outperform reuse restricted to common roots. |
| [Cohen et al., SIAM J. Comput. 2003](https://epubs.siam.org/doi/10.1137/S0097539702403098) and [Sparqling Kleene, GRADES 2013](https://event.cwi.nl/grades/2013/14-gubichev.pdf) | Two-hop labels and persistent per-predicate reachability support can discharge a query by lookup. | Build incomplete labels during this query. Intersection proves a positive. Disjointness means more work is needed. Count each column once even under overlapping witnesses. | Compare build and reuse over repeated predicates. A persistent index changes the access model and can beat the prefix optimum. |
| [Ring RPQs, VLDB Journal 2024](https://aidanhogan.com/docs/ring-rpqs.pdf), [sparse Boolean matrices, VLDB Journal 2025](https://link.springer.com/article/10.1007/s00778-024-00885-6) and [acyclic CRPQs, ICDT 2026](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICDT.2026.18) | Compressed graph navigation and output-sensitive path evaluation address more general expressions. | Compare equivalent bound endpoint tests and unrestricted bag delivery, stating whether candidate generation is charged. | Avoid general RPQ complexity claims. A scalar count can still have large traversal cost. A limit on emitted pairs changes the problem. |
| [Koufogiannakis and Young, Algorithmica 2013, Algorithms 1–2 and Corollary 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf) and [Chen et al., IJCAI 2017](https://ijcai.org/Proceedings/2017/0069.pdf) | The two-competitive retained-prefix argument specializes sparse monotone covering. Bidirectional heuristic search also has a factor-two expansion result against a different cover. | Measure the work of exact role-specific events and prove correct accounting for an implicit weighted demand set. | A stale pivot, a conditional second step or overshooting with a block can invalidate the argument. Do not turn event ratios into latency guarantees. |
| [Directed power vertex cover, DMTCS 2018, §1](https://dmtcs.episciences.org/articles/4256/download) and [Picard, Management Science 1976](https://pubsonline.informs.org/doi/10.1287/mnsc.22.11.1268) | One-sided certificates give endpoint thresholds. A monotone staircase expands to parallel clauses. Prefix closure and minimum cuts are classical. | Independently reconstruct thresholds from purchased prefixes and tighten optimistic and witnessed cuts until their costs agree. | Report an interval on budget exhaustion. A cut built from the executor's unchecked verdicts would only certify self-consistency. |
| [Bannach et al., Algorithmica 2022, §4.2](https://link.springer.com/article/10.1007/s00453-022-00986-0) | Small hitting-set kernels give the forced-label idea behind disjointness search. | The residual column index needs an actual unresolved representative or the exact mass of *all* surviving columns. Maintain both through label changes, retirements and matching probes. | Show the operation bound as well as the event bound. Private decoys can hide every useful common witness from a fixed-length summary. |
| [Epstein, van Stee and Tamir, Theory Comput. Syst. 2009, §5](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf), [Chiplunkar and Vishwanathan, Algorithmica 2015](https://link.springer.com/article/10.1007/s00453-014-9903-7) and [Bhattacharya et al., FOCS 2023, Theorem 1.1](https://arxiv.org/pdf/2304.01889) | Any one of two explicit pages can satisfy a request. More generally, a fractional covering trajectory can move competitively with packing slack. | A failed prefix test exposes a necessary pair of next tokens. The oracle can move between integral prefix-closed states. Account for every replay, the information accessible online and the live records required to prove an answer. | A fractional solution need not be a legal cursor state. Conversely, rounding or paging may explain a proposed bound. Compare those reductions explicitly. Separate a root cap, an event cap, metadata, allocator charges and RSS. |

**A stronger prior-art test.** The [positive-body reduction](chasing.md)
shows how a rounded fractional trajectory can serve hidden prefix
requests under an exact live cap. It gives a constant for every fixed
positive augmentation. The published theorem supplies the fractional
trajectory. Our comparison also needs predecessor clauses, sorting,
an integer rounding band and a threshold scan that controls movement.
A direct integer rule should be compared on its dependence on the
slack, its metadata and the information it requests. Existence of a
constant at fixed slack alone is too weak a distinction. The direct
integer controller in §5.5 avoids the logarithm of the fractional bound,
updates only the two frontier heights on ordinary steps and uses a
global decrement to reverse direction. It still leaves a factor linear
in inverse slack between the lower and upper bounds.

For the integer sweep itself, [a fixed stream](sweep.md) forces
quadratic inverse slack even when every demand uses two empty lists.
The controller reloads while the same anchors cover the repeated
passes. A matching certifies the offline cost independently. This
obstruction relies on the controller's coupled height increments,
threshold order and restart rule. A different update rule, a retained
verdict cache or a graph-wide absence index needs its own comparison.

The [native minimum-cover comparison](https://github.com/odysa/triplelight/blob/503eb525fe9353748fd944963ac4947a74a6c5a1/docs/crj-native-cover.md)
uses directed source and target roles, a standard bipartite matching
and early termination. It adapts one control from the literature.
Other parts of Orionet such as weighted shortest paths remain outside
this experiment. A loopless clique with an isolated loop separates
the minimum number of roots from the minimum event cost by a quadratic
factor. On 48 eligible replay queries, the cover used fewer events on
24 but spent over 100 times the aggregate of paired meeting. The
clique case dominates that sum. Label the split as reused even though
the archive designates it as held.

The [independent trace checker](../crj-prefix-inspection.md) obtained
exact optima for both families on the ten observed batches after increasing
the trace allowance for one query. The [mirrored timing study](../crj-corpus-mirror-results.md)
found forward-only slightly cheaper in aggregate than shared meeting on
the nine common completions. A robust choice under skew is a different
objective from winning every mean.

For a fixed choice of witnesses over time, one can price the gaps
between mandatory uses. [A temporal cut](https://github.com/odysa/triplelight/blob/7cd65a828c2577dd4ac209207ecb8582bbe90cfa/docs/crj-eviction.md)
optimizes a relaxed price over those choices. A five-request example
at capacity two still has cost six while every such pricing bound is
at most five. On 9,150 feasible instances, eight passes certified 8,957
exact values. Branching raised this to 9,103. Preserve all 47 remaining
intervals when reporting this algorithm. The dynamic program and
calendar enumeration used for the small exact comparison remain
separate checks.

The [ordered prefix study](https://github.com/odysa/triplelight/blob/44e509f319fba01cfd56dd35ea0681dfe647f6f9/docs/crj-fan-prefix-proof.md)
reduced producer calls on WDBench `c2rpqs/143` without changing the
first-occurrence order of distinct pairs. The resulting traversal
counts support a producer claim only. Returning 709,993 rows still
exceeds the historical 100,000-row answer cap.

### Peak memory with fixed partner orders

The [interleaving result](https://github.com/odysa/triplelight/blob/e68e708594c001a6c09bab9b8bf9fae10b4eff36/docs/crj-lifetime-balance.md)
in §5.4 compares the peak of a fixed set of visits. This objective
is distinct from retained event purchases and from finding a good
order of partners. Only independent visits can change places.

| Prior model | What carries over | What still needs a separate proof |
|---|---|---|
| [Minimum open stacks](https://users.monash.edu/~mbanda/papers/informsjoc.pdf) and [weighted pathwidth](https://www.univ-orleans.fr/lifo/Members/todinca/PS/pwdhard.pdf#page=3) | With a fixed fee from first through last use and no retention, a schedule induces intersecting row and column intervals. | A search can grow at every partner and leave paid witness data when it closes. |
| [Gottschau et al., §4.2](https://arxiv.org/pdf/1905.13740#page=16) and [Jin et al., Definition 2.1 and Lemma 4.3](https://arxiv.org/pdf/2312.13526#page=7) | The realized objective is a peak of cumulative signed jobs. Immediate refunds are safe. The convex reduction below places even polynomial offline solvability within existing work. | Without advance costs a policy cannot pick its next step from a solved cost profile. |
| [Blelloch, Gibbons and Matias, JACM 1999](https://www.cs.cmu.edu/~guyb/papers/jacm99.pdf#page=21) | Online scheduling already considers dynamically disclosed computations, allocation and deallocation. | Their nested parallel scheduler compares with a sequential baseline with processor and depth overhead. Here the comparison ranges over all sequential interleavings preserving both partner orders. |
| [Babcock et al., VLDB Journal](https://vldb.org/vldb_journal/index.php/component/article_manager/article/905) | Query operators can be scheduled to limit peak memory as data arrive. | The chain analysis addresses stream queues under bursty arrivals. Here a full product is given in advance, but committing a pair can reveal two unknown capacity increments. |

**Exact offline reduction.** Give each cell $(i,j)$ one job of cost
equal to the sum of its two increments. A row closes on its last
partner. Its released amount is a negative job $R_k$ with all cells
in rows $i\le k$ as prerequisites. Similarly $C_l$ requires every
cell in columns $j\le l$. Omit zero refunds. The successors of an
acquisition form an interval in $R_1,\ldots,R_m,C_n,\ldots,C_1$,
even after these deletions. Thus the instance is convex on the
negative shore in the sense of Definition 26 of Gottschau et al.
Their Corollary 30 applies.

A legal product schedule places each acquisition before the refunds
it enables. Conversely, follow any budget schedule's refund order.
For each requested refund, serve only its remaining prerequisites,
in a topological order of the grid, applying every refund immediately
upon eligibility. Each required rectangle contains all predecessors
of its cells. Acquisition costs paid through this stage come from a
subset of those preceding that refund in the budget order, and all
earlier refunds have already been received. The peak cannot grow.
The remaining cells at the end have no further refunds, so their
peak is bounded by the common final balance. This establishes
equality of the optima without assuming that a budget solver
respects the two partner orders.

**Information available online.** Consider the first unfinished row
and column. Serve their common cell if still outstanding. Once it
has run, compare the retained fees of earlier rows plus the live
fees of later columns against the same sum with roles exchanged.
Extend the row if its sum is smaller or equal, otherwise the column.
The two current cursors' own growth is excluded from this comparison
and included in the peak. The sharp deterministic factor of two
uses monotone reservations until last use and charges both increments
before releasing either cursor. The two-by-two lower bound hides
which direction will force overlap until the first discretionary
visit. Even on a known graph, a cost predictor or an extra probe
might reveal that direction. The lower bound assumes neither.
The proof does not cover general transient allocations, a sparse
request relation, changed partner orders or an access sequence
that affects the next charge through a shared cache.

## 4. Tests that would change the paper

1. **Remove a physical dependency.** Within one binary and one graph, hold
   codecs fixed, cross local and shared layouts with decoded and direct
   operations, then add factors and compare explicit demand with the same
   CRJ policy. Remove CRJ once while retaining the same endpoint producer.
   Report unsupported combinations. If all gains survive removing the
   boundary, the paper should attribute them to the remaining component.
2. **Expose the workload denominator.** Run the frozen [WDBench
   protocol](../../bench/vldb/wdbench/README.md), separating all scheduled
   cases, static candidates, dispatched batches, abandoned attempts,
   completed typed bags and independent matches. Keep the original and
   mapped graph separate. [The benchmark paper](https://iswc2022.semanticweb.org/wp-content/uploads/2022/11/978-3-031-19433-7_41.pdf)
   establishes provenance. The recorded corpus and SELECT wrapper define
   this experiment.
3. **Try to invalidate the labels.** Include one-, two- and three-decoy
   graphs, common hubs, two overlapping hubs, inverses, empty adjacency,
   nonempty cycles and output-heavy SELECTs. Inspect candidate generation,
   scheduler time and edges separately. Measure physical requests after
   replay or cache sharing. Neither metric determines the other.
4. **Hold inference to the measurement.** Do not pool a single coverage
   pass with mirrored trials. Preserve mismatches and all unsuccessful
   launches. Use independent process blocks for uncertainty, with launch
   order, cache probes and cgroup scope in the record. Compare competing
   systems under the same answer contract, including a cache-cleared
   QLever and separately labeled ID kernels.
5. **Check whether an automatic policy generalizes.** Seal policy and
   training inputs before opening a held-out workload. A previously
   inspected WDBench subset is development evidence for a policy inspired
   by those observations. Repeating it on a fresh process does not restore
   independence.

The defensible contribution is a specific representation and checking
method with measured wins and losses. A broad performance ranking, a
priority claim and a single configuration meeting all resource targets
remain unsupported.
