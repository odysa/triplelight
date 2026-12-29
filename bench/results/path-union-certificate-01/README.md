# How many index seeks does a positive return need?

For the [SPARQL positive path](https://www.w3.org/TR/2013/REC-sparql11-query-20130321/#propertypaths) `?x (:p|:q)+ ?x`, with both occurrences of the variable unbound, a vertex must return to itself by a nonempty path. Every vertex on such a path occurs as both a subject and an object. Project onto that intersection and keep vertices in a nonsingleton strongly connected component or with a self-loop.

How much of each sorted posting list must a forward traversal inspect? We fix the ordered depth-first search (DFS) events it must reproduce, including exact merge targets and singleton loop decisions. **One probe per occupied gap in each physical list, plus one per productive hit still lacking a witness, is both necessary and sufficient.** Computing the final answer alone can be cheaper. This is a certificate for a specific traversal under a specified information model.

## A missed edge can prove a later hit

Take projected IDs 0 and 2. These are ordered example labels. The native store reserves zero. In row 0 the two predicate lists are $\{1,2\}$ and $\{2\}$. In row 2 they are $\{0\}$ and the empty set. ID 1 lies outside the projection.

| Subject | Lower bound | Union successor | Fixed-order calls | Effect |
| ---: | ---: | ---: | ---: | --- |
| 0 | 0 | 1 | 2 | Both arms exclude the loop. The second also reveals 2. |
| 0 | 2 | 2 | 1 | Discover 2. |
| 2 | 0 | 0 | 1 | Merge into the first segment. |

Both candidates survive. The table shows three union steps and four physical calls. Saving the second reply across steps reduces this to three physical calls. The certificate has $G=2$ occupied gaps and $H=1$ extra hit, for a minimum of $Q=G+H=3$.

## Results

[The model and proofs](PROOFS.md) assume independent rows and $k$ independent forward arms. A paid probe returns one inclusive successor. The projection stays fixed independently of the lists. No prior replies are free. Fix the input before a zero-error policy chooses its probe order.

| Input or policy | Best worst-case factor against the minimum certificate, in expectation for randomized policies |
| --- | ---: |
| Single-arm input ($k=1$) | 1 |
| Deterministic, any memory | $k$ |
| Randomized, [ordered steps without lookahead](PROOFS.md#literal-evidence), $b<k$ individual replies per unfinished row | $\max(k-b,(k+1)/2)$ |
| Randomized, one tagged group minimum per unfinished row | $(k+1)/2$ |

A loop hidden on one of two arms already forces an expected factor of at least $3/2$, regardless of memory. One fair bit for the whole traversal suffices for the randomized bounds. A biased choice can reduce the entropy needed for the factor alone. [Aggregate support](SUPPORT.md) changes the optimum. With at least two candidates and no prior replies, knowing the exact two union endpoint sets saves at most a factor $1+2/k$. Two loops attain it. The appendix gives the sharp finite-size formula and an [offline optimizer](support_dp.py).

### Where stronger claims fail

* The two-arm rows $(\{1,3\},\{3\})$ and $(\{1,3\},\{1\})$ have identical union steps from 0 and 2. Their certificates cost three and four probes.
* On candidates 0, 2, 3 with edges $0\to2,3$, $2\to0$, $3\to1,2$, hiding merge targets reduces the one-arm optimum from six to five. On candidates 0, 2 with $0\to1,2$ and $2\to0$, retrospectively erasing singleton loop events after a later merge reduces it from three to two.
* Even the exact filter can make quadratically many seeks. Order vertices as a root, $m$ subjects, then alternating fresh vertices and sinks. The root and subjects point to all sinks. After the root closes the sinks, each subject probes from the fresh ranks into those same closed sinks. Outside stubs can supply missing support.
* Consider two arms with lists $\{1\}$ and $\{2\}$ at parent 0 and empty lists at children 1 and 2. The first two probes reveal both children. Keeping the pending 2 through the first child costs two probes at the parent. Forgetting it raises the parent cost to four in forward arm order and three in reverse. The children cost four more. With $G=6,H=0$, the mean of eight and seven exceeds the finer bound $G+3H/2=6$ but stays below the coarser $3Q/2=9$.

## Relation to TripleLight

TripleLight’s sparse traversal for a union of single forward links skips missing predicates and deduplicates the others in expression order. It accepts up to eight resolved arms. With none the projection is empty. The [reference model](oracle.py) reports membership in rank order. The engine emits each survivor once by the first predicate with any outgoing edge, then by rank. Reordering probes must preserve this emission order even when that edge leaves the projection.

[Three ways to implement the filter](PROOFS.md#transferring-the-probe-count) illustrate what the bounds cover. A shortcut for consecutive ranks preserves every probe. Remembering exhausted lists can eliminate later probes but still costs 42 probes on an input with optimum 27, in either arm order. The randomized cache policies above are mathematical comparisons. The model excludes projection, output, finding eligible ranks, block decoding, failed traversals and wall time. The two models impose different information assumptions. Neither describes all evidence the implementation might gather while constructing the projection. A smaller count alone implies no latency gain.

### Precedents

[Tarjan and Zwick](https://arxiv.org/pdf/2201.07197#page=14) review early path-based component algorithms, including Dijkstra's. [Cheriyan and Mehlhorn (1996), §2.4, p. 531](https://web.eecs.umich.edu/~pettie/matching/Cheriyan-Mehlhorn-dense-bipartite-matching-on-RAM.pdf#page=11) already filter discoveries and merges using dense bit vectors. [Gabow (2000), §2](https://www.cs.princeton.edu/courses/archive/fall09/cos521/Handouts/pathbaseddepthfirst.pdf#page=3) gives the stack formulation used here. The least qualifying rank is an instance of [McCreight's three-sided range search (1985)](https://doi.org/10.1137/0214021). [Ring (2022), §IV.B](https://users.dcc.uchile.cl/~gnavarro/ps/icde22.pdf) prunes compressed RDF traversal by visited state. We study forward-successor evidence for one ordered trace and make no priority claim for filtering, DFS or range search.

## Reproduce offline

Use Bash, `cmp` and standard-library CPython 3.12 or 3.14. Each command checks the manifest, runs the verifier with assertions enabled and checks the complete output against the corresponding text file. The first command is the short CI check.

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.12 bash verify.sh --extended
```

The projection and each arm list must contain distinct IDs in increasing order. The offline certificate normalizes unordered or repeated requirements. Streaming policies reject nonincreasing coordinates as they arrive.

[The verifier](verify.py) enumerates alternative graphs on each finite alphabet and finds minimum separating probe sets independently by exact search. Arbitrary integer bounds induce the same partitions as the next possible object, or reveal nothing. It checks computed plans, all legal cache evictions on small rows and the counterexamples above. A [recursive model](transfer.py) checks both shortcuts on all 512 edge masks over three vertices with a fixed assignment to two arms, ties and outside interruptions. The extended run covers 25,416 inputs across overlapping certificate panels, plus all 65,536 labeled four-vertex graphs for traversal and positive-closure agreement. The tests model logical behavior. They cannot certify a native implementation.
