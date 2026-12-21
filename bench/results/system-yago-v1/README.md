# YAGO 4.5.0.2 subset results and directional bounds

Four of the five two-factor counts have a single direction that attains
the exact logical optimum. On these four, the paired scheduler spent twice
that optimum. A smaller-side heuristic chose the expensive direction twice.
The duplicate `VALUES` case favored a mixed allocation. This is evidence
about the certificate model on these subsets. It does not measure native
latency, HTTP latency, throughput, physical edge reads or disk space.

See [reproduction, provenance and licensing](../../vldb/yago/) and
[the source and graph manifest](manifest.json). The data come from the
[YAGO team, Télécom Paris](https://yago-knowledge.org/downloads/yago-4-5),
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/),
[Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

## Identical edges, different RDF terms

| Subset | Distinct triples | N-Triples bytes | IRI objects | Tagged literals | Language tags | AnyURI literals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Compact](compact/manifest.json) | 299,694 | 48,295,893 | 224,061 | 41,972 | 4 | 7,905 |
| [Expanded](expanded/manifest.json) | 1,001,790 | 154,664,225 | 224,061 | 474,038 | 482 | 277,935 |

The expanded file starts with the exact compact bytes. It adds 432,066
multilingual statements and 270,030 page links. Both subsets include 7,165
decimal, 4,231 dateTime, 2,789 WKT, 31 integer, 4 boolean and 11,536 string
objects. Counts refer to occurrences. There are no blank nodes. The samples
contain the same schema and taxonomy, including 166,360 subclass edges.
Only nine of the 38 answer digests change between sizes. The five logical
profiles below therefore use the compact subset once.

We kept complete schema and taxonomy members plus a leading prefix of the
facts. We discarded 153,623 comment occurrences from 1,348,610 prefix facts
and removed 360,601 duplicate fact occurrences and 39 duplicate taxonomy
occurrences. This is a deterministic, biased sample. The expanded size mainly
stresses term handling and I/O. It does not establish scaling to a larger
reachability graph.

## External checks and retained discrepancies

[Queries](compact/queries.json) are byte-identical across sizes. We tested
all 76 assignments on Jena ARQ 5.4.0 and PyOxigraph 0.5.13. The
[compact ARQ](compact/arq.jsonl), [expanded ARQ](expanded/arq.jsonl),
[compact Oxigraph](compact/ox.jsonl) and [expanded Oxigraph](expanded/ox.jsonl)
journals include failed attempts. Both external stores matched the direct
graph equations on 69 assignments. The remaining seven each had one exact
external match. Of 152 external assignments, 145 matched, five completed
with different typed digests and two timed out.

| Probe | Scope | Observations |
| --- | --- | --- |
| `typed-targets` | Both | ARQ exceeded 8 s. The direct count and Oxigraph both give 34,862. |
| `population` | Both | ARQ preserved the explicit plus sign in the decimal lexical form. Oxigraph omitted it. Numeric normalization agrees. |
| `labels` | Expanded | ARQ used 23 mixed-case language tags among 314 bindings. Lowercasing tags reconciles the full bag with the direct result and Oxigraph. |
| `literal-identity` | Both | ARQ emitted five identities. The graph equations and Oxigraph returned three on compact and four on expanded. |

[Compact](compact/diagnostic.jsonl) and [expanded](expanded/diagnostic.jsonl)
diagnostics repeated three labels on both stores. All twelve primary digests
recurred. The lexical checks explain the observed differences while retaining
the exact digests. For `literal-identity` the path has **two variable endpoints**
joined to a `VALUES` table. The [SPARQL 1.1 zero-or-more evaluation rule](https://www.w3.org/TR/sparql11-query/#defn_evalZeroOrMorePath)
ranges over graph nodes in this case. Literal nodes have no outgoing edges,
so each matching input occurrence contributes one identity. The French
literal in positions 1 and 2 contributes twice, position 3 joins only in
expanded and position 4 is absent in both, with zero-based positions.
A syntactic constant endpoint follows a different evaluation rule.

[Direct equations](../../vldb/yago/yago_oracle.py) traverse sets of graph
vertices, admitting the seed under `+` only on a nonempty cycle. For each
type edge they retain each matching literal, with a separate count per
language or nationality witness. Distinct paths to an endpoint induce one
reachability match. Independent witnesses outside the path retain bag
multiplicities. Decimal comparisons use decimal arithmetic. The offset
query has a fixed October 1830 UTC instant and compares timestamps after
timezone conversion in that month. This code evaluates only these probes.

The direct equations use the PyOxigraph **parser**. Their evaluation and
digest construction are independent of its query engine. ARQ adds an
independent parser. A query receives a target only when its direct digest
matches at least one external digest. Consult the `exceptions` fields of
both manifests before combining results. A strict three-way sensitivity
analysis should report the 69 unanimous assignments separately.

## Logical cost and sparse independent baselines

[The raw profiles](rectangles.jsonl) use the [existing rectangle scheduler](../../vldb/crj/oracle/rectangle.py)
and [exact cut](../../vldb/crj/oracle/rectangle_cut.py) with retained
root-role prefixes. Normalize inverse paths to forward arrows and sort both
factors and adjacency by IRI scalar value. Charge one event per directed edge
and one for every completed adjacency list, even empty. Each side has its
own cursor per distinct endpoint. The rectangle operator tracks witnesses
by integer weights. The matching variant probes a disjoint pairing of fresh
roots before the regular schedule. The labelled variant can meet on the
first common exterior label. All five cuts coincide with or without this
label facility. No labelled group discharged bulk output here.

| Probe | Factors | Distinct pairs | Witness pairs | Reachable pairs | Output count |
| --- | ---: | ---: | ---: | ---: | ---: |
| `typed-targets` | 2,724 × 465 | 1,266,660 | 5,066,640 | 8,316 | 34,862 |
| `located-count` | 2,136 × 297 | 634,392 | 684,474 | 549 | 561 |
| `duplicates-count` | 5 × 5 | 25 | 36 | 6 | 12 |
| `capital-pairs` | 297 × 297 | 88,209 | 90,601 | 257 | 257 |
| `capital-points` | 297 × 2,789 | 828,333 | 839,489 | 289 | 289 |

| Probe | Forward | Reverse | Smaller side | Independent | Paired | Labelled | Matching | OPT |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `typed-targets` | 59,656 | 775,132 | 775,132 | 20,018,228 | 119,312 | 119,312 | 119,312 | 59,656 |
| `located-count` | 12,719 | 1,947 | 1,947 | 2,621,456 | 3,894 | 3,894 | 3,894 | 1,947 |
| `duplicates-count` | 75 | 32 | 75 | 72 | 34 | 34 | 28 | 17 |
| `capital-pairs` | 4,838 | 862 | 4,838 | 429,522 | 1,724 | 1,724 | 1,724 | 862 |
| `capital-points` | 4,838 | 6,791 | 4,838 | 3,439,672 | 9,676 | 9,676 | 9,676 | 4,838 |

Forward and reverse share a root until it exhausts or discovers every
required endpoint. Smaller side chooses fewer distinct roots with ties
forward. Independent starts two fresh searches per **distinct pair**, with
one event on each side per round and no interior meetings. The logs also
give the cost for starting afresh per **witness**. For `typed-targets` this
rises to 76,787,432 events. Paired inspects 3,219 cells for that probe.
Matching inspects 2,856 plus 465 initial probes. Comparing only inspected
cells would obscure this overhead.

To compute independent costs without materializing a product, let
$f_i,r_j$ be full tape lengths and $a_i,b_j$ witness multiplicities.
For a negative pair the two private searches take $2\min(f_i,r_j)$
events. Sum this price provisionally on all pairs using

$$
 2\sum_{k\ge1}\biggl(\sum_{i:f_i\ge k} a_i\biggr)
                \biggl(\sum_{j:r_j\ge k} b_j\biggr).
$$

The identity follows by counting common integer levels. Sweep sorted tape
lengths, updating the two live masses at each change. For each reachable
pair replace the provisional minimum by the smaller of the two first
arrival ranks. This correction uses only positive pairs. Unit weights give
the distinct-pair cost. The formula charges both events even if one side
arrives first within a round.

## A sparse certificate for directional optimality

The [margin ledger](margins.jsonl) explains why mixing directions often
fails to help on these examples. The argument is a weighted bipartite
cover bound related to [Hall's theorem](https://doi.org/10.1112/jlms/s1-10.37.26).
Its use here is to certify a directional optimum from sparse positives,
including the cost of deviating from that direction. We make no priority
claim for the underlying matching argument.

Fix a full Cartesian demand of positive-length reachability questions.
Require each negative to have an exhausted endpoint. Charge each
root-role independently for its retained prefix. Let $f_i$ be the full
price of a row, $r_j$ any lower bound on full column price and
$F=\sum_i f_i$, $R=\sum_j r_j$. Let $P_i$ contain every reachable
target of row $i$. Extra possible targets only weaken the bound.
With $\max\emptyset=0$, define

$$
 C_j=\sum_{i:j\in P_i} f_i,\qquad
 B_i=\sum_{j\in P_i}r_j+\max_{j\in P_i} C_j,\qquad
 \Delta_i=R-\max(F,B_i).
$$

**Claim.** Any feasible allocation leaving row $i$ unexhausted costs at
least $F+\Delta_i$, even if every positive proof is free. Thus a positive
margin forces that row to exhaust in every optimum. If all margins are
nonnegative, exhausting every row is optimal.

**Proof.** Let $I,J$ be unexhausted rows and columns, with $i\in I$.
Every pair in $I\times J$ must be positive. Otherwise a negative would
have no exhausted endpoint. If $J$ is empty the cost is at least $R$.
Otherwise $J\subseteq P_i$, and for each $j\in J$ the rows of $I$ are
among those counted by $C_j$. Hence $f(I)+r(J)\le B_i$. The exhausted
endpoints alone cost at least $F+R-f(I)-r(J)\ge F+R-B_i$. Combining
the cases gives the claim. Full forward cost $F$ is feasible. The proof
also holds after transposing the rectangle.

After obtaining the possible positives, two passes compute every margin
in $O(|L|+|R_\mathrm{keys}|+\sum_i |P_i|)$ time, with linear extra space
in the endpoints. No negative table is needed. In this experiment the
positives and full chosen-side costs come from complete BFS. For each
opposite root at depth $d$ charge edges of vertices strictly before $d$
plus a mandatory end marker for every distinct discovered vertex through
$d$, including the root. Every full walk pays these costs. The sequence is
monotone and depth zero costs one per root.

| Probe | Chosen side | First certifying depth tested | Opposite lower bound | Minimum excess if any chosen root stays unfinished |
| --- | --- | ---: | ---: | ---: |
| `typed-targets` | Forward | 3 | 128,644 | 14,638 |
| `located-count` | Reverse | 0 | 2,136 | 189 |
| `capital-pairs` | Reverse | 1 | 3,091 | 2,229 |
| `capital-points` | Forward | 2 | 6,085 | 1,247 |

The last column bounds the penalty over the chosen full cost. On
`duplicates-count` neither direction passes even with complete opposite
prices. Two reverse roots are forced by depth one, yet the mixed optimum
is 17 and the best single direction costs 32. An inconclusive certificate
alone never proves a mixed optimum. For example, unit prices and possible
sets $\{0,1\},\{1\},\{2\}$ give a negative margin on row zero, yet three
disjoint negative pairs force cost three.

These are retrospective bounds. Computing an opposite search for a proof
is extra work. An online policy would need affordable bounds on reachability
and prices. The proof does not transfer to shared posting prices, eviction,
arbitrary nonrectangular demands or negative certificates that avoid
exhaustion. Offline tests check the margin for all seven nonempty unfinished
row sets in 2,048 weighted three-by-three matrices. They compare the private
race formula against event-by-event cursors on all 512 three-vertex directed
graphs including loops.
