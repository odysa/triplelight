# Counting a triangle over anchored rectangle partitions

**The orientation-independent bound holds.** Leave one RDF variable in the graph, contract the other two and apply a typed, weighted four-cycle count. For M input incidences the deterministic bound is $O(M^{3/2})$ time and $O(M)$ words, given the partitions. A direct upper bound on the retained work after contraction is half of $m^{3/2}$ for m nonzero ring edges, with linear preparation under fixed-width radix grouping.

**A stronger design to test** lets each support edge choose its direction separately. This choice can create directed cycles. An explicit two-term exclusion makes the count exact even then. The chosen directions give a tight factor-two guarantee for structural wedge work among arbitrary orientations. A family with every edge on a cycle requires $\Omega(m^{4/3})$ accepted wedges under every static vertex order. Independent edge directions need $\Theta(m)$ there. A different family with strict local choices approaches the factor-two loss. Neither result predicts elapsed time.

* [Proof and implementation invariants](PROOF.md) cover admission, exact weights, both counting algorithms and space.
* [A matching oracle, charge certificates and adversaries](EXAMPLES.md) establish the objective and the limits of the score.
* [Deterministic results](expected.json) include positive and negative controls. This packet contains proof models only. It makes no performance or production claim.

## Reproduce

Standard-library CPython 3.12 and 3.14 are sufficient. Run inside this directory.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror check.py
python3.14 -IBS -Werror check.py
python3.12 -IBS -Werror check.py --generate | cmp - expected.json
```

[The checker](check.py) performs these deterministic checks.

| Domain | Scope | Independent check |
|---|---:|---|
| Three labelled RDF relations on two IDs, including 0 and the u64 maximum | 4,096 graphs × 8 anchor choices | Raw set join compared with both counting models |
| Four-part supports with sizes 1,2,1,2 and positive edge weights | 256 supports, 6,561 orientations, four root choices and both directed-cycle owners | Direct four-way product and exact bipartite matching |
| Fully supported core family | d from 2 through 8 at five selected sizes | Weighted products, charge certificates and exact incidence lift. The three smallest also test raw triangles relative to all anchor choices |
| Strict counterexamples | Three small layer rings | Direct multiplication and cost prediction, including an improving-sweep ablation |

Across 32,768 labelled RDF and anchor assignments the local rule retained fewer wedges than degree priority in 12,696, more in 4,376, and the same number in 15,696. The comparison uses accepted wedges, excluding any extra priority scan work. These cases heavily overlap and have no statistical interpretation as deployment frequencies. Local choices were optimal on every support of sizes 1,2,1,2, which is why the separate negative tests matter.

| Support | Count | Degree priority, accepted | Local | Certified optimum |
|---|---:|---:|---:|---:|
| Core d=2 | 80 | 152 | 112 | 112 |
| Core d=4 | 1,280 | 1,536 | 832 | 832 |
| Core d=8 | 20,480 | 18,176 | 6,400 | 6,400 |
| Strict layer ring K=8, n=12 | 1,936 | 23,538 | 26,502 | At most 16,664 |

The degree order breaks ties by part then local ID. The local rule directs ties outward from the even part. The larger d values under `symbolic_only` are formula evaluations, with no graph generation. All work counts refer to [the model](cycle.py).

### Optional small raw fixtures

Generate one new file at a time. The output is strictly sorted LE u64 (subject, predicate, object) with P=1, Q=2, R=3. The output path must not exist.

```sh
python3.12 -IBS -Werror fixture.py core 4 "$CORE"
python3.12 -IBS -Werror fixture.py hub 8 "$HUB"
```

Core 4 emits 1,953 triples and has 1,280 answers. Hub 8 has eight answers. To observe the predicted support via maximal equal neighborhoods, anchor P on objects, Q and R on subjects. Retain X, discard keys absent from their opposite incident relation and measure the coalesced support. Other layouts or pivots should agree on cardinality and can have different work counts. Degree tie IDs can also change after relabelling. The expected fixture SHA-256 entries cover raw core sizes 2, 3 and 4.

### Engineering checks

Record raw incidences, per-axis product sums, retained membership counts, chosen pivot, contracted mass, nonzero support sizes, predicted charges, actual second-edge inspections, accepted wedges and peak scratch. Use a fresh role tag for each occurrence. Include the cost of constructing incoming and outgoing sublists. Validate weighted counts apart from profiling. Reuse only immutable and predicate-pair-local summaries. Compare the local proposal with static degree, both diagonal orders and two strict-improvement sweeps. An O(m) selection pass can use exact wedge counts. Its wall-time cost still needs measurement.

## Related work and scope

The kernel builds on established methods. This targeted literature check does not establish priority.

* Grouped representations and avoiding product expansion are part of [factorised database research](https://fdbresearch.github.io/principles.html). Eliminating variables in a sum-product expression is central to [FAQ and InsideOut](https://arxiv.org/abs/1504.04044). The admission bound here uses a specific functional incidence guarantee.
* Quadrangle processing with linear space goes back to [Chiba and Nishizeki](https://doi.org/10.1137/0214017). [Wang et al.](https://www.vldb.org/pvldb/vol12/p1139-wang.pdf) use vertex priority in butterfly counting. [Burkhardt and Harris](https://arxiv.org/abs/2303.06090) give a deterministic array-based method. The degree-priority argument is an adaptation with four role tags and weights.
* [ESCAPE, Theorem 6](https://www.cs.cornell.edu/courses/cs6241/2019sp/readings/Pinar-2017-ESCAPE.pdf#page=6) explicitly decomposes four-cycle counting into wedge types under an acyclic order. [Seshadhri](https://doi.org/10.4230/LIPIcs.ICDT.2023.3) surveys orientation methods. A closer prior-art review should compare arbitrary cyclic arrows, the weighted correction, the precise objective and its asymptotic separation.
* [PANDA](https://theoretics.episciences.org/15028) studies query evaluation through submodular width. The present result addresses a specified representation and scalar count. It establishes no unconditional time lower bound or best known exponent among general algorithms. The certificate uses the classical [bipartite matching and vertex-cover equality](https://math.mit.edu/~goemans/18433S07/matching-notes.pdf).
