# Where competitive reachability joins fit

The research question is whether a SPARQL evaluator can decide many bound
endpoint pairs from short, reusable pieces of ordered traversals. A second
question is whether it can count a product of two independent factors without
even visiting every positive pair. The proposed contribution combines query-local
certificates, factorized execution and an exact comparator for the same searches.
Priority for this combination remains open. The following are direct precedents
and experimental controls, with a literature cutoff of 20 December 2026.

## Prior guarantees and their limits

**Online covering.** Koufogiannakis and Young's [greedy covering algorithm,
Algorithmica 66, 113–152 (2013), Algorithms 1 and 2, Lemma 1 and Corollary 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
already handles “arbitrary (closed upwards) covering constraints”. A CRJ
constraint tests whether a forward prefix and a reverse prefix decide one
demand, including a proved negative. With linear unit cost and two variables,
their $\Delta$ bound specializes to two. Even with hidden arrival thresholds,
an uncertified integral state needs at least one more paid unit. Algorithm 2
therefore admits a unit step. A paired round buys that step on both roots.
An algorithm can recheck the predicate without predicting either threshold.

**Offline allocation.** The one-sided condition $x_s\ge a_{st}$ or
$y_t\ge b_{st}$ is directed power vertex cover on a bipartite graph. Each
endpoint buys one power level shared across incident edges. See Angel, Bampis,
Chau and Kononov, [Min-Power Covering Problems, ISAAC 2015](https://doi.org/10.1007/978-3-662-48971-0_32)
and Angel, Bampis, Escoffier and Lampis, [Parameterized Power Vertex Cover,
DMTCS 20(2), 10 (2018), §1](https://dmtcs.episciences.org/articles/4256/download)
for the asymmetric variant and bipartite tractability. A general monotone
staircase gives one parallel threshold clause per maximal false corner. After
complementing the reverse purchase bits, the clauses and prefix chains become
implications. The exact cut uses classical [maximum closure, Picard, report
EP-R-74-02 (1974)](https://publications.polymtl.ca/6051/). The practical questions
are how to recover the right thresholds and how much of that graph one can omit.

**Search guarantees.** Chen, Holte, Zilles and Sturtevant's [NBS, IJCAI 2017](https://ijcai.org/Proceedings/2017/0069.pdf)
already bounds node expansions by twice a vertex-cover lower bound on
must-expand state pairs in heuristic search. Haeupler et al. study single-pair
shortest paths and edge examinations in [Bidirectional Dijkstra, corrected
v4, 17 September 2026](https://arxiv.org/pdf/2410.14638v4). Their unweighted
bound depends on maximum degree. Access assumptions matter even on simple
graphs, as [Bertram et al., 2026](https://arxiv.org/abs/2608.24380) and
[Požar, v3, 2026](https://arxiv.org/abs/2608.26952v3) illustrate. CRJ compares
Boolean queries with fixed orders and a specified certificate family. This
gives no instance-optimality claim against a store with arbitrary seeks,
other traversal orders or a reachability index.

## Closest graph and database operators

| Precedent | Consequence for a comparison |
|---|---|
| Wang, Johnson and Sokol, [A Multiple Pairs Shortest Path Algorithm, Transportation Science 39(4), 465–476 (2005), p. 465](https://ilin.iim.ncku.edu.tw/ilin/research_notes/publication/paper/A%20Multiple%20Pairs%20Shortest%20Path%20Algorithm%2005.pdf). Their discussion uses “two copies of each node” to minimize the number of single-source calls. Dong, Li, Gu and Sun, [Orionet, SPAA 2025, §§4.2–4.4](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf) share bidirectional work across arbitrary batches and describe the directed bipartite case. | Include a static minimum-cardinality cover and shared bidirectional expansion. Separate roots opened, events within roots and physical reads. These papers predate the endpoint graph and shared bidirectionality. |
| Cheng, Yu and Ding, [Multi Reachability Query Processing, DASFAA 2007](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/dasfaa07multijoins.pdf) optimize plans across reachability joins. Gurajada and Theobald, [Distributed Set Reachability, SIGMOD 2016](https://sairamgv.github.io/data/mod954-gurajada.pdf) return reachable pairs between two sets. | Distinguish plan changes from progress within one operator. Show how many actual queries supply two independent factors, a sparse demand relation or neither. |
| Gao and Anyanwu, [PrefixSolve, WWW 2013, 423–434](https://archives.iw3c2.org/www2013/proceedings/p423.pdf) share RDF path suffix computations across different prefixes. Zhou et al., [C-Graph, ICPP 2018](https://lzhou-arch.github.io/publication/zhou_icpp18/zhou_icpp18.pdf) share subgraphs for concurrent bounded-hop queries. | Two roots can scan a common interior region independently in CRJ. Include a merging-frontier graph with distinct roots and few repeated endpoints. Count unique blocks alongside logical work. |
| Yakovets, Godfrey and Gryz, [Waveguide, 2015](https://arxiv.org/abs/1504.08262), and Mulder, Fletcher and Yakovets, [Optimizing navigational graph queries, VLDB Journal 34, 16 (2025), §3](https://link.springer.com/article/10.1007/s00778-024-00892-7) study path planning and seeded closures. García et al., [PathDB, v3, 2026](https://arxiv.org/abs/2507.01755v3) use an algebra over multisets of paths. | Preserve existing selective plans. Report the rows delivered to the closure before and after any rewrite. Under [SPARQL 1.1](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns), many walks can witness one closure pair while repeated input bindings still contribute multiplicity. |

**Counting.** Partial aggregation and ordered enumeration over succinct products
are established in Bakibayev et al., [Aggregation and Ordering in Factorised
Databases, PVLDB 2013](https://arxiv.org/abs/1307.0441). Cohen et al., [SIAM
J. Comput. 32, 1338–1355 (2003)](https://epubs.siam.org/doi/10.1137/S0097539702403098),
answer queries via precomputed two-hop labels. Gubichev et al. use per-label
FERRARI indexes in [RDF-3X, GRADES 2013](https://event.cwi.nl/grades/2013/14-gubichev.pdf).
CRJ can use incomplete positive witnesses discovered during a query. Disjoint
labels leave the answer open. The algorithm must account for the remaining cells,
for duplicates and for targets with multiple shared witnesses.

**Complexity.** Abo Khamis et al., [ICDT 2026, article 18](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICDT.2026.18),
bound acyclic conjunctive regular path query evaluation in terms of graph,
query structure and output. Kogan and Parter, [preprint, June 2026](https://arxiv.org/abs/2606.25612),
use rectangular matrix multiplication bounds for multi-source reachability.
CRJ's work starts with the demands or their factors. Even a scalar count can
require large traversal work. For memory claims also distinguish cursor
residency from solution representation. Gómez-Brandón and Navarro, [Tunnels,
v2, November 2026](https://arxiv.org/abs/2611.10736v2), reconstruct regions of
a path solution subgraph with bounded re-expansion. A CRJ residency bound
charges repeated work conditional on the actual cursor admissions.

## Compressed storage and execution

* **Permutation sharing.** [Hexastore, Weiss et al., PVLDB 2008, p. 1011](https://www.vldb.org/pvldb/vol1/1453965.pdf#page=4)
  already shares terminal lists. [HDT-FoQ, Martínez-Prieto et al., ESWC 2012](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf#page=9)
  uses reverse references. Most directly, [Perego, Pibiri and Venturini, v3,
  2020, Fig. 4](https://arxiv.org/pdf/1904.07619#page=7) cross-compress POS
  subjects using local ranks among OSP children. TripleLight's experiment
  references an entire POS block when its rows occupy one contiguous interval
  in OSP. Test stable transposition alone, then reuse. Count inline blocks,
  one-frame and two-frame references, bytes read per seek and CRC work.
* **Compressed joins.** [RDF-3X, Neumann and Weikum, PVLDB 2008](https://www.vldb.org/pvldb/vol1/1453927.pdf#page=4)
  compresses sorted indexes with byte deltas. [BitMat, Atre et al., WWW 2010](https://cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf)
  explicitly “works directly on the compressed data”. [Roaring, Lemire,
  Ssi-Yan-Kai and Kaser, v4, 2018](https://arxiv.org/abs/1603.06549v4)
  combines dense bitmaps, packed arrays and runs. Separate compressed sparse
  seeks, bitmap intersections, decoded boundary work and reuse of a resident
  projection. A bitmap built by expanding an entire posting has a construction
  cost even when its later intersections are fast.
* **Direct alternatives.** Arroyuelo et al.'s [Ring, TODS 49(2), 5 (2024)](https://users.dcc.uchile.cl/~gnavarro/ps/tods24.pdf)
  supports all triple orders cyclically. The [authors' correction](https://users.dcc.uchile.cl/~gnavarro/fixes/tods24.html)
  limits Theorem 7.9 to cycles. [CompactLTJ, VLDB Journal 34, 67 (2025), §3.3](https://users.dcc.uchile.cl/~gnavarro/ps/vldbj25.pdf#page=9)
  switches among partial tries. [New Compressed Indices, Information Systems
  137, 102647 (2026)](https://users.dcc.uchile.cl/~gnavarro/ps/infsys25.pdf)
  applies leapfrog triejoin to RDFCSA and adapts variable order. For regular
  paths, compare the [Ring traversal, VLDB Journal 33 (2024)](https://aidanhogan.com/docs/ring-rpqs.pdf)
  and [compressed matrix algebra, VLDB Journal 34 (2025)](https://arxiv.org/abs/2307.14930).
  Compare equivalent kernels on identical IDs and completion limits. Separate
  index payload from dictionary, durable files and a full SPARQL endpoint.

## Experiments that could change the conclusion

1. On each batch remove free pairs, find a maximum matching and extract a
   minimum vertex cover. Assign ties to the forward role and rerun with reverse
   ties. Stop each selected traversal at its last required discovery or exhaustion.
   Compare to an eager shared search that advances one event per still-needed root
   per sweep, testing direct discoveries and meetings. Charge graph construction
   and planning separately. Label these Boolean adaptations of prior ideas.
2. Repeat with a direct-edge membership probe before traversal and with an
   adversarial ordering of adjacency IDs. Publish bypasses and probe costs.
   Recompute the oracle if the certificate family or event prices change.
3. Cross storage layout and encoding with execution mode. Include cold first
   access and warmed reuse, persistent and peak temporary bytes, build throughput,
   peak memory and completion alongside matching typed answers. Separate results
   restricted to common completions from all scheduled requests. A first-1,000
   benchmark, an unrestricted count and full HTTP delivery answer different
   questions.

The search covered exact terminology and citation trails for directed power
vertex cover, expanding search, multiple-pair shortest paths, set reachability,
suffix sharing, factorized aggregation, dynamic hitting sets and RDF
cross-compression. It used primary articles and author manuscripts. Preprints
and version-specific corrections above are identified explicitly. A literature
search alone cannot establish priority or a performance ranking.
