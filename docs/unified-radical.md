# Shared stars over ordered subjects

This isolated experiment asks whether the logical union of repeating RDF
stars can serve as both an index and a factorized intermediate. It handles
an immutable set of triples represented by opaque unsigned 64-bit IDs.
All six permutations use the same grammar. The [prototype](../bench/vldb/unified/radical/)
is separate from the production storage format. The image has one canonical
incidence stream and a separately charged transpose of rule memberships.
That transpose is redundant information. A strict single-copy claim would
require eliminating or reducing it.

The [paired search proof](../bench/vldb/unified/radical/study/fixtures/prefix_debt/README.md)
identifies which earlier contacts an ordered graph representation
must preserve. It compares cumulative rounds under independent fixed
tapes. A reduction preserving only shortest walks can cost arbitrarily
more rounds even on a single positive pair.

## Closest work and the question left open

| Primary work | Established technique relevant to this experiment |
|---|---|
| [RDF-3X](https://www.vldb.org/pvldb/vol1/1453927.pdf) and [Hexastore](https://people.csail.mit.edu/tdanford/6830papers/weiss-hexastore.pdf) | Six ordered access paths, with compressed keys in RDF-3X and shared value lists between paired indexes in Hexastore. |
| [HDT](https://aic.ai.wu.ac.at/~polleres/publications/fern-etal-2013-HDT-JWS.pdf) and [HDT-FoQ](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf) | Separate dictionary and adjacency components, with additional predicate and object navigation for queries. |
| [BitMat](https://cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf), [TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf) and [BMatrix](https://arxiv.org/abs/2002.11622) | Direct matrix filtering, compact triple incidence and hierarchical bitmap encodings. |
| [Compact binary relations](https://arxiv.org/abs/1201.3602) and [compressed RDF tries](https://pages.di.unipi.it/pibiri/papers/RDF19.pdf) | Rich navigation over one relation, and compressed monotone sequences for trie levels. |
| [RDFCSA](https://arxiv.org/abs/2009.10045), [The Ring](https://aidanhogan.com/docs/ring-graph-wco.pdf) and [New Compressed Indices for Multijoins](https://arxiv.org/abs/2408.00558) | Circular suffix search, FM-style reordering via wavelet trees and bidirectional extensions for worst-case-optimal joins. |
| [CompactLTJ](https://link.springer.com/article/10.1007/s00778-025-00945-5) and [joins on compressed quadtrees](https://arxiv.org/abs/1908.01812) | Partial trie switching and direct multiway query processing over compact representations. Our index has no worst-case-optimal join theorem. |
| [Compacting Frequent Star Patterns in RDF Graphs](https://arxiv.org/abs/2003.05238) and [virtual nodes for compressed graphs](https://www.internetmathematicsjournal.com/article/1489-speeding-up-algorithms-on-compressed-web-graphs/attachment/4433.pdf) | Factor common sets of neighbors, including repeated RDF predicate–object stars, through surrogate structures. |
| [Grammar-Based Graph Compression](https://arxiv.org/abs/1704.05254) and [Incidence-Type-RePair](https://arxiv.org/abs/2306.01028) | Replace frequent subgraphs or incidence pairs by grammar rules and answer some queries without expansion. |
| [Segment trees](https://www.itseng.org/research/papers/topics/VLSI_Physical_Design_Automation/Physical_Verification/DRC/Geometric_Intersection_Problems/1980-Bentley.pdf) | Canonical interval decomposition and point stabbing along a root-to-leaf path. |

Each ingredient has close precedents. The question here is whether a
single ordered hierarchy optimized for *all* predicates can reduce both
token count and work for intersections and bag aggregates enough to pay
for ordered navigation. The experiments do not establish priority for
the grammar, recurrence or aggregate identity.

## Representation

Let N be the number of distinct triples, S the number of distinct subjects,
and D the number of distinct pairs (p,o). Input is in SPO order, possibly
with adjacent duplicate triples. Collapse duplicates and assign each
distinct subject its zero-based rank in unsigned ID order. Subjects need
not have consecutive IDs. A leaf i has the set A_i of all its (p,o)
labels, including every value of a multivalued predicate.

Choose any full binary tree whose leaves in order are these S ranks.
Every node v spans a half-open interval I_v of ranks. Define

    common(v) = intersection of A_i over i in I_v
    owned(v)  = common(v) minus common(parent(v))

with the parent's set empty at the root. Store a production only if
owned(v) is nonempty. It denotes I_v times owned(v). A production
identifier is internal and never becomes an RDF term. Active productions
are sorted by first rank ascending and end rank descending. Every active
production records its nearest active ancestor.

**Unique ownership.** Fix one subject rank and one label. Following the
path from the root to this leaf, the common sets only gain labels. Each
present label has exactly one first occurrence and an absent label has
none. Thus the productions partition the distinct input triples. For each
label its owners form an antichain, so their rank intervals are disjoint
and ordered by production ID. A subject query uses precisely the owners
on one active ancestor chain. An empty graph has no production or label.

**Construction.** At an internal node merge two sorted lists, return
their intersection upward and finalize the two sorted residuals as child
productions. The root finalizes the last intersection. This construction
never introduces a blank node or orders subjects by popularity.
Let H be the number of active productions and C the total number of
production–label incidences. Each shared label replaces two entries by
one. It saves one entry independently of whether a later merge absorbs
it again. Therefore

    C = N − sum over internal v of |common(v)|.

The final residuals and the promotions account for exactly N labels.
The merge phase touches O(N) entries since the total size of all internal
common sets is N−C. D ≤ C ≤ N, and H ≤ min(C,2S−1) for S positive.
The balanced version splits each interval at its midpoint. It sorts
H productions, C incidence records and D label IDs. Total comparison
work is O(N + H log H + C log C + D log D) after input ordering, with
O(N) worst-case auxiliary words. The implementation is in memory.
A streaming stack could finalize residuals after each sibling merge,
but external sorting and inversion of C incidences remain necessary
for this encoder. These costs can approach a second full edge sort.

**Lower bounds.** In a fixed subject order a label with r separated runs
of present subjects needs at least r interval tokens in any such grammar.
If adjacent stars are disjoint, C = N for every ordered tree, even if
there are just two distinct stars alternating through the whole data.
Changing the tree cannot fix this adversary. For a fixed known universe
of S by D possible incidences, a representation covering all N-element
relations needs at least log₂ binomial(S D,N) bits in the worst case.
The bound concerns arbitrary incidence sets on known catalogs. It does
not constrain an individual highly structured instance. Catalogs and
RDF term dictionaries are additional costs.

## Physical image and layers

The production baseline uses compressed triple orders and can derive
some orders at access time. In early prototype a2b46c6d the grammar
constructor also assembled the packed image. A separate structure check
found a cycle between the grammar and index. The revised emitter supplies
an ordered stream of productions without seeing the query layout.

```mermaid
flowchart LR
  subgraph Before
    Raw[Sorted triples] --> Orders[Compressed triple orders]
    Orders --> Probe[Stored or derived access]
    First[First experimental index] --> Mix[Factor and encode]
    Mix --> First
  end
  subgraph After
    Input[Sorted triples] --> Merge[Sorted sibling intersections]
    Merge --> Rules[Ordered interval productions]
    Rules --> Encode[Packed image builder]
    Encode --> Grammar[Subject ranks and owner intervals]
    Encode --> Labels[Label catalog and canonical owners]
    Encode --> Aux[Ancestor and OP navigation]
    Encode --> Replica[Charged owner to label transpose]
    Grammar --> Query[Ordered relation interface]
    Labels --> Query
    Aux --> Query
    Replica --> Query
    Query --> Fold[Interval intersection and weighted COUNT]
  end
```

Image version TLRAD001 begins with eight magic bytes and N as a
little-endian u64. Each of eleven columns stores a u64 length, u64 base,
one-byte bit width and tightly packed low bits of offsets from the base
in little-endian u64 words. Constant columns have no data words.
Strictly increasing subject IDs and CSR boundaries first subtract the
element ordinal. Decoding adds it back. Every array is restored from
the image. No access path is reconstructed from a hidden copy of the
input. Opening validates ordering, offsets, nesting, parent links,
disjoint label runs, matching incidences and expanded mass. These are
experimental same-version files from trusted builders. There is no
corruption checksum, hostile-input hardening or transaction support.

| Class | Column contents in wire order |
|---|---|
| Payload | S subject IDs, H interval starts, H lengths, D predicates, D objects, D+1 label boundaries, C owner IDs |
| Navigation | H parent distances, D label ordinals in OP order |
| Replicas | H+1 production boundaries and C label ordinals in production order |

When every active interval is a singleton, starts, lengths and parent
distances are implicit and these three columns have length zero.
For column j with encoded width w_j and length n_j the exact image
length is

    203 + sum_j 8 ceil(n_j w_j / 64) bytes.

All eleven column headers are charged as framing, including their bases.
The transpose duplicates the compressed incidence relation by address.
Counting it separately prevents conflating shared term payload with
elimination of information redundancy. The external RDF term dictionary
is not present in ID-only experiments.

## Access and operation costs

Let h be tree height including the leaf and d_s the degree of subject s.
Binary searches on empty ranges use constant time. Write c_t for a
label's number of owners.

| Operation | Implementation and cost |
|---|---|
| Membership | Find subject rank and label, then the first owner ending after the rank. O(log S + log D + log c_t). |
| Reverse neighbors and reverse seek | Concatenate disjoint intervals for one (p,o) and expand through the subject map. A lower bound additionally searches subject ranks and interval ends. Reporting k answers costs O(log D + log S + log c_t + k). |
| Forward neighbors | Locate the subject by rank. Stab its innermost active production by predecessor and parent links. For each ancestor search the PO label interval in its ordered transpose. With k matches the bound is O(log S + log H + h log D + k log(k+1)), including the local sort when needed. |
| Predicates at a fixed pair | Filter the active chain by object, costing O(log S + log H + h + d_s + k log(k+1)). There is no per-production OP replica. |
| SPO and SOP | Visit subjects in rank order. With several active productions sort the gathered label positions per subject. SOP also reorders a single production. Worst transient buffer O(max d_s). |
| POS and OPS | PO catalog order or one OP permutation followed by interval expansion. A full scan costs O(D+C+N). |
| PSO and OSP | For each outer key, merge one subject stream per matching label. For g such labels and k results the group costs O(log D + g log(g+1) + k log(g+1)) plus interval searches for nonzero subject lower bounds. The heap can require Θ(g) positions even for the first result. |
| Counts | Empty prefix uses N. Subject-only sums the active chain lengths. Predicate-only or object-only sums owner lengths in matching groups. Two-key subject-last counts sum interval lengths, object-last counts use local rank differences and predicate-last counts filter labels. |

Every range applies to the first unfixed coordinate. An exact three-key
prefix has no free coordinate. A false callback ends emission immediately.
Local sorting and heap preparation already done to find the first row
are charged to that request.

The logical meter charges eight bytes for each loaded column base and
eight per packed word touched, including rereads and straddles. Scalar
lengths, widths and the resident total are metadata outside this traffic
counter. Full output triples count as decoded. Counts and intersections
can project only keys and positions. A buffered element is a transient
position, label, degree or heap entry. Sorted elements include every heap
insertion and every element submitted to a local comparison sort. These
are logical work units. They do not measure CPU cache misses or physical
device I/O.

## Direct execution

For two reverse-neighbor probes, merge their two disjoint interval lists.
Advance whichever ends first, advancing both on ties. Every rank in the
intersection belongs to exactly one overlapping pair. Count the overlap
lengths without expanding subjects, or report matching IDs in rank order.
Work after label lookup is O(c_a+c_b) plus output cost, with constant
auxiliary memory. Other orientations buffer one sorted ID stream and
merge it with the other, charging all local sorting and projection.

For star aggregation take k mandatory predicate arms sharing a subject
variable and with distinct private object variables. Repeated predicates
are allowed. Let d_j(v) be the number of labels of predicate j along the
active ancestor path through v, and F(v) the product of these k degrees.
Set F above a root to zero. The exact bag cardinality is

    sum over active v of |I_v| ( F(v) − F(parent(v)) ).

Each subject belongs to a chain. Its summands telescope to its product
of final degrees, which counts every combination of private witnesses.
Summing across subjects gives the formula. The implementation obtains
local degrees by bisection, keeps a depth-first stack of inherited
degrees and checks u128 arithmetic. Cost is O(k log D + H k log D)
with O(k h) live scratch. This can skip all N logical rows. Overflow
and an empty specification yield no result. No claim is made for
DISTINCT, shared variables, OPTIONAL, filters, named graphs, entailment
or datatype semantics. Those depend on the rest of the engine.

The interval intersection can restrict candidate endpoint sets for CRJ.
A shared one-hop adjacency fact alone does not certify reachability at
arbitrary depth. This experiment gives no new CRJ competitive ratio.

## Verification and reproduction

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -D warnings -O --test main.rs -o "$OUT/tests"
"$OUT/tests"
rustc +1.100.0 --edition=2021 -D warnings -O main.rs -o "$OUT/grammar"
"$OUT/grammar" build "$INPUT" "$IMAGE"
"$OUT/grammar" verify "$INPUT" "$IMAGE"
"$OUT/grammar" count "$IMAGE" 1 2
```

Input consists of consecutive little-endian u64 triples sorted SPO.
The local oracle checks all 256 relations on two IDs including zero and
the largest u64, repeated triples, mixed-width sparse IDs, callback stop,
range boundaries, all six orders, intersections, join counts, bad framing
and arithmetic overflow. It compares reconstructed answers to independent
row sets. The shared verifier at b8429a0d additionally ran 262 cases.
The repository structure gate indexes the Cargo workspace. For a separate
structure check, copy contract.rs and the radical folder into a temporary
Cargo package with binary path radical/main.rs, then run deslop-please
without an allow file.

## Diagnostic study design

The [process driver](../bench/vldb/unified/radical/study/ledger.py) records
individual samples, metered work and every failed attempt. Each process
uses one relation on one graph. The independent three- and six-order
compressed controls come from b8429a0d. The primary intervention is
subject order. Compare groups of 250 consecutive subjects with a stripe
permutation that retains the same degree sequences and shared target
frequencies. Each subject has sixteen labels, fourteen shared and two
private. At exactly one million edges, the 62,500 subjects form a
250 by 250 grid, so swapping the two grid coordinates converts one
assignment into the other, modulo private target renaming.

Other deterministic controls use globally identical stars, groups of
five identical stars, two global hubs with periodic and private labels,
an injective mixed permutation of object IDs and the same last graph
with alternating high bits. The multiplier is odd modulo a power of two.
The graph named random therefore has a deterministic scattering of
unique objects, with no statistical claim of independence. Each graph
has four predicates. Fresh process starts use an initial order and its
reverse. This is a shared-host diagnostic, with uncontrolled CPU
frequency and OS pages. No process claims a cold OS cache.

Benchmarks separate in-memory build on sorted IDs, serialization to a
byte vector and reopening from that vector. There is no temporary disk
or external sort in this stage. The time tool measures CPU and peak
resident memory over the whole process, including generation, query
execution and the independent verification pass. It cannot isolate
ingestion CPU or peak memory. Build times exclude initial sorting, term
assignment, storage writes and dictionary construction.

Each layout serves the same 127 deterministic subject and label probes.
The fixed reverse intersection compares one sampled triple with the
first triple for its subject. Membership alternates original predicates
and their complements. Report p95 and p99 only for at least 100 samples.
Full scans, three evaluations of a two-arm aggregate per process, and
build metrics have descriptive medians. The aggregate uses the two
most frequent predicates with ties broken by ID, repeating the sole
predicate on a one-predicate graph. The control scans SPO and accumulates
per-subject counts. The grammar uses the weighted formula. An independent
scan of the input gives the expected multiplicity. Each of six complete
ordered scans of every reopened index is then checked row for row
against a separately sorted input copy. A schedule or sum disagreement
invalidates the comparison.

The optional real inputs are approved training subsets only. The driver
checks their dump hashes and preserves the corresponding native summary
including dictionary size. It withholds timing, CPU and RSS from these
structural observations. The native baseline is the reported production
store size including its own framing. A hypothetical grammar total adds
the exact source dictionary to the grammar image. The grammar has no
production manifest, HTTP service or integrated SPARQL evaluator.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/experiment.rs -o "$OUT/study"
python3 -B study/ledger.py "$OUT/study.gz" --exe "$OUT/study" --sources "$SOURCE"
python3 -B study/ledger.py "$OUT/study.gz" > "$OUT/study.json"
```

Omit the sources flag for synthetic-only runs. A small run with
`--rows 1600` exercises the driver and both reference encodings.

## Intervention on grammar shape

The first [balanced-tree study](../bench/vldb/unified/radical/results/README.md)
found little actual factoring on the two non-synthetic inputs. To isolate
this effect the second study changes only the grammar, preserving subject
order, catalog rules, packing, navigation, complete build accounting and
all query paths. The flat version stores one production per live subject
with C = N. The balanced version uses midpoint splits. The local version
fixes the balanced splits above windows of at most 32 subjects and chooses
an optimal alphabetic tree independently within each window. No window
may reorder IDs. All grouping, scoring and incidence sorts run inside
the measured build call.

**Objective.** Minimize the lexicographically ordered triple (C,H,A),
where A is the sum of the lengths of active intervals. A is exactly the
number of active production visits across one ancestor-chain enumeration
per subject, excluding predecessor search. H and A are tie breakers.
C determines the number of canonical and transposed incidence positions.
These criteria do not optimize encoded bytes, CPU time or cache misses.
A tree with fewer positions can widen another packed column.

**Interval statistics.** For a closed interval [i,j], let W(i,j) be
the number of labels present at every leaf from i through j. Merge
successive sorted leaf lists once, carrying each label's consecutive
run start from the previous leaf. At j, collect a histogram of those
starts. Its cumulative count through i gives W(i,j). This requires
O(M+b²) time for M input rows and b subjects in one window. Duplicate
triples are collapsed before counting. Comparing run starts uses only
the previous and current leaf. If every adjacent intersection has
the same size as the full-window intersection, they must all equal it
by inclusion, so the midpoint tree is already optimal.

**Recurrence and exactness.** Each subproblem stores its maximum savings
and, conditional on those savings, its minimum number of active descendants
and minimum descendant coverage. The node itself is excluded from those
last two quantities. A leaf has three zeroes. For a split of I into L,R,
write a(X) = 1 if W(X) > W(I), else zero. Common sets only grow toward a
child. Thus a(X) determines exactly whether the child has any owned labels,
independently of deeper splits. The candidate tuple is

    savings = W(I) + savings(L) + savings(R)
    heads   = heads(L) + heads(R) + a(L) + a(R)
    area    = area(L) + area(R) + |L| a(L) + |R| a(R).

Select the smallest tuple (−savings,heads,area) over every split,
breaking remaining ties by imbalance and then the left split position.
Common sets depend only on the interval. The child optimum for a fixed
interval cannot change any ancestor's statistics. Induction gives the
optimum for each interval and hence for all trees respecting the fixed
upper hierarchy. It also establishes that the local result cannot lose
to the midpoint tree under this objective. The optimum among unrestricted
trees can be better. Dynamic programming costs O(b³) time and O(b²)
cells per window, giving O(N + S b²) additional work before encoding,
with b bounded by 32. The path height can increase by up to b−1 levels
inside one window.

An independent enumeration over all five ordered trees and all 7⁴
sequences of four nonempty stars on a three-label alphabet agreed with
the recurrence. Of these, 834 used fewer tokens than midpoint splits and
another 108 used fewer active productions at the same token count. The
five leaf masks (1,1,3,7,6) have optima with C = 5 and H = 4 at either
A = 7 or A = 8. The final tie breaker on area selected seven.

The second protocol repeats the original synthetic controls and real
structural observations, restricting layouts to flat, balanced and local.
Use `--layouts flat balanced local` with the experiment command. The
matched image removes any advantage due solely to the front-coded
reference format. Keep all cases even where fewer tokens cost more bytes.
The standalone build commands are `flat`, `build` and `local`, respectively.
Production and shared-harness defaults remain unchanged.

## A single mapping between two incidence orders

The matched shape study exposes a second source of redundancy. Even if
two subjects share every label, the first prototype gives each stored
token a head number and a transposed label number. This intervention
keeps the grammar fixed, stores a single permutation of incidence slots
and measures the navigation paid for dropping one posting list.

```mermaid
flowchart LR
  subgraph Mirrored
    T[Label offset] --> H[Head ID array]
    R[Head offset] --> P[Label ID array]
  end
  subgraph Single
    A[Head offset] --> I[Local slot]
    I --> M[One slot permutation]
    M --> B[Posting slot]
    B --> L[Label predecessor]
    B --> J[Sampled cycle walk]
    J --> I
    I --> Q[Head predecessor]
  end
```

**Numbering.** Number all C tokens by (head, label) to give local slots,
and by (label, head) to give posting slots. Each token appears exactly
once under both numberings, so the map π from local to posting slots
is bijective. Consecutive slots within a head visit strictly increasing
labels. Consecutive postings within a label visit strictly increasing,
disjoint subject intervals. Head and label boundary columns are strictly
increasing, both starting at zero and ending at C. For a slot, predecessor
of the slot among its group offsets gives the group ID. When every
group has one token the ID equals the slot. Hence the map and the two
boundary columns recover both incidence lists without a second full
map. All previous order, range, intersection and aggregate proofs apply
with these lookups in place of direct loads.

**Existing technique.** The inverse uses [Munro, Raman, Raman and Rao,
section 3.1](https://arxiv.org/pdf/1108.1983). [Barbay and
Navarro](https://arxiv.org/pdf/0902.1038) also study exploiting regularity
in permutations. This experiment uses a fixed-width permutation and
charges all of its bits. The shortcut technique is established. The
question here is how much direct interval and star execution survives
when one physical orientation of a grammar is removed.

Set L = 16. Scan cycles beginning with the least unseen slot. A cycle
of length at most L gets no marks. In a longer cycle, mark positions
0,L,2L,… in traversal order and associate each mark with the preceding
mark, circularly. A bit mask and exclusive prefix population per 64 slots
translate a mark into its dense array index with one masked population
count. To invert a slot x, walk until reaching a mark or an edge back
to x. On reaching a mark, jump back to the previous mark and resume
walking until the next edge would reach x. Report the tail of that edge.
At most one jump is allowed. If x itself is marked, the walk traces the
preceding gap. Otherwise the walk to the next mark and the walk from
the preceding mark to x partition the same gap. Thus there are at most
L direct map probes and L mask probes in either case, including short
cycles. Forward mode stores π. Reverse mode stores π inverse.

**Wire and charges.** TLRAD002 stores forward mode and TLRAD003 stores
reverse mode. Relative to TLRAD001, the seventh column now contains the
permutation. Columns 1 through 6 and 8 through 10 retain their meanings.
The final transpose is replaced by three columns for masks, exclusive
population prefixes and preceding marks. Framing grows to 237 bytes.
Payload includes the permutation. The head boundaries, masks and prefixes
are charged as navigation. The preceding mark pointers are conservatively
charged as replicas. The reverse ordering of the distinct label catalog
also remains charged as navigation. D near C can make this catalog
index as large as another posting column. A single incidence payload
does not eliminate navigation redundancy.

Let d(x) = ceil(log₂ max(1,x)), D the distinct label count, H the number
of active rules and M the number of marks. Replacing both maps removes
C(d(H) + d(D)) logical bits for C > 0, since every group ID occurs.
The replacement costs C d(C) plus at most

    ceil(C / 64) (64 + d(M + 1)) + M d(C)

bits for shortcuts, before padding and the extra 34 bytes of framing.
Every marked cycle of length q has ceil(q/L) marks, so M < 2C/L for
C > 0. Sparse incidence can leave headroom for savings. Close to
C = HD, d(C) alone can consume nearly the entire previous budget.
This bound concerns this encoding. It is not an entropy lower bound on
all possible representations of the incidence relation.

**Work.** Filling the map uses the existing token sort, scattering each
posting to the next slot of its owner. A visited bit vector identifies
cycles while assigning marks. A second traversal of each marked gap
writes its predecessor pointer in mask-rank order. These passes take
O(C) time, O(C) bits for masks and visited slots and O(C/64 + M)
machine words for prefixes and pointers. They never build a full inverse.
The measured open call reconstructs the shortcuts transiently to check
bijectivity and exact agreement, then validates both directions and
interval disjointness. A mapped owner lookup adds O(log H) predecessor
probes, and a mapped label lookup adds O(log D). The orientation without
a direct map incurs another O(L) probes. Validation can therefore take
O(C (L + log(H+1) + log(D+1)) + S + H + D) time. Every compressed
word and base inspected during execution counts toward logical reads.
Cycle order can have poor locality.

**Third protocol.** Repeat the matched experiment with
`--layouts balanced balanced-forward balanced-reverse flat flat-forward flat-reverse`.
The binary accepts the same suffixes for `build`, `flat` and `local`.
Keep both orientations and failed cases. Test first on all permutations
through eight slots, cycles crossing word boundaries, malformed pointers
and all combinations of the three grouping methods and three orientations
on the exhaustive tiny RDF universe. No shared default changes.

## Removing the common-tree restriction

The ordered tree makes a strong assumption about labels across predicates.
If their neighborhoods overlap without inclusion, some labels must split.
The fourth experiment allows crossing runs while keeping exactly one
owner for each distinct triple. It keeps every orientation of the slot
map available, including the slower inverse walks.

```mermaid
flowchart LR
  subgraph Nested
    T[Common binary tree] --> P[Production parent links]
    P --> A[Ancestor degree product]
  end
  subgraph General
    S[Adjacent sorted stars] --> C[Close maximal label runs]
    C --> E[Group equal spans in start order]
    E --> D{Any crossing}
    D -- No --> P
    D -- Yes --> I[Implicit interval tree]
    I --> Q[Subject point probes]
    E --> J[Start and expiry sweep]
    J --> W[Weighted degree product]
    E --> R[Disjoint intervals per label]
    R --> X[Reverse scan and intersection]
  end
```

**Prior art.** Encoding consecutive graph neighbors as intervals is
established in [WebGraph](https://vigna.di.unimi.it/ftp/papers/p595-boldi.pdf).
The [relational interval tree](https://www.vldb.org/conf/2000/P407.pdf)
assigns an interval to a canonical fork. [HINT](https://giorgoschristodoulou.github.io/George_Christodoulou_SIGMOD22.pdf)
explores hierarchical interval decomposition in memory. Fork order was
considered here because disjoint intervals have ordered forks. It would
require restoring start order for the weighted sweep. The implementation
instead uses the sorted array and subtree endpoint maxima of an
[implicit interval tree](https://pmc.ncbi.nlm.nih.gov/articles/PMC8189672/).
[In-memory interval joins](https://link.springer.com/article/10.1007/s00778-020-00639-0)
study sweep-based execution. None of these general techniques is a
novelty claim. The specific question is how the restriction to shared
nested ownership changes the space and query work of an RDF grammar.

### Exact minimum for contiguous interval tokens

For each (p,o) label, store one token per maximal consecutive run of
subject ranks having that label. Group tokens with identical endpoints
into a single rule. With A_i denoting the distinct labels for rank i and
A_{−1} empty, the exact token count is

    R = sum_i |A_i minus A_{i−1}|
      = N − sum_{i>0} |A_i intersect A_{i−1}|.

A token denotes one positive contiguous interval for exactly one label.
No token can bridge a missing subject, so each nonempty maximal run needs
at least one token. The construction attains that bound. This argument
does not apply to formats allowing negation, noncontiguous subject sets,
ID reordering, or multi-label operations priced as a single token.

**A logarithmic separation.** For S subjects, at every internal cut
j in 1 through S−1 introduce two private labels. One covers ranks [0,j)
and the other [j,S). There are S(S−1) triples and R = 2(S−1). For any
full ordered binary tree let v_j be the internal node whose child
boundary is cut j. Exactly its two children and one off-path sibling
per strict ancestor of v_j own these two labels. The two children have
different labels, so the parent cannot own either, and no strict
ancestor can own either. Descendants of an owner cannot add another copy.
Consequently the minimum number of tokens for this tree is

    C = sum_j (2 + depth(v_j))
      = sum over leaves i of depth(i)
      ≥ S log₂ S.

The identity follows by induction on the two subtrees, or by summing
the depth of both children of each internal node. The inequality follows
from the binary Kraft equality and convexity. At S = 2^m the complete
tree attains m S. Thus every common ordered tree can require a factor
growing as log S over unrestricted contiguous interval ownership. This
comparison also applies to any laminar family of intervals. Complete
the laminar family with the full domain and all singleton leaves and
refine nodes with many children into ordered binary trees. The original
intervals remain available.

Tests verify the construction at each power of two through S = 1,024,
including 10,240 tree tokens and 2,046 maximal runs at that size. The
transition count also agrees with the builder on all 2,401 sequences
of four nonempty subject stars drawn from three labels. These counts
do not by themselves predict a byte or latency advantage.

### Construction and point access

Merge each sorted deduplicated star with its predecessor. For each
still-active label, keep the initial rank. When a label disappears,
emit (start, end, label), and close remaining labels after the last
rank. Sort by increasing start, decreasing end and increasing label.
A single pass now groups identical spans. This extracts runs in O(N)
time and O(Δ) active state, where Δ is the largest distinct subject
degree. It additionally takes O(R log R) time and O(R) memory to sort
the run records. The token sort by label and the reverse catalog sort
remain. All three are charged inside the measured build. The current
implementation keeps the sorted input and intermediate arrays in RAM.

Nearest-parent links are used exactly when the grouped spans are
laminar. A stack detects the first crossing when an overlapping new
interval extends beyond the current parent's end. In the presence of
any crossing, replace parent links with an implicit binary tree over
the start-ordered heads. For a recursive half-open array range [i,j),
its root is floor((i+j)/2) and the two remaining subranges are its
children. At each head store the maximum end of the subtree minus that
head's end. This takes O(H) construction work for H grouped spans and
no additional column. Wire versions TLRAD004 through TLRAD006 correspond
to TLRAD001 through TLRAD003 with the replacement links. Opening checks
coverage, span order, crossing mode and exact link values in O(H) time
and O(H) scratch in addition to the incidence checks. Older versions
retain their meanings.

For a subject rank x, prune every subtree with maximum end at most x.
If the root starts after x, only its left subtree can still match.
Otherwise report the root when its end exceeds x and visit both children.
Every relevant interval is reported once. In a subtree all of whose
starts are at most x, an unpruned node has a matching descendant or
matches itself. Only O(log(H+1)) nodes straddle the start threshold,
so k matching spans take O((k+1) log(H+1)) probes. The same local
membership and output sort costs apply as for nested rules. For any
fixed label the runs remain disjoint and sorted, so all reverse scans,
exact membership and reverse interval intersections remain unchanged.

### Bag count on crossing runs

For each rule h let m_i(h) be the number of its labels matching predicate
i. While scanning heads by start, maintain one active degree per arm and
a heap of (exclusive end, head) for the active spans. Before a start,
expire all spans ending at or before it. Between distinct consecutive
event coordinates a and b the active degrees are constant. Add

    (b − a) times product over arms i of sum over active h of m_i(h).

There is one owner per label at each subject rank. Each factor therefore
equals the true degree, including repeated predicates with independent
private witnesses. Coincident events contribute no interval. The
implementation skips their product entirely to avoid false overflow.
Expiration re-reads the same weights as activation. Each heap insertion
counts as one sorted and one buffered position. For K arms the active
degrees and arm ranges add 2K buffered positions. At most Δ heads can
cover any rank since their nonempty label sets are disjoint. The heap
therefore uses O(Δ) entries, and total heap work is O(H log(Δ+1)).
Degree products take O(HK) arithmetic operations plus two local
range-count lookups per arm per head. No full triples are reconstructed.

### Fourth protocol

The original seven synthetic families and the real structural inputs
are supplemented by two adversarial synthetic families. In `shift`
each of sixteen labels changes every seventeen subjects, with a
different phase per label. In `cuts` the row count must be a perfect
square. For S = 1,000 use the paired prefix and suffix labels plus one
global label to reach exactly a million triples. Its extra global label
adds one token to either grouped representation. Compare all paired
layouts and both single-map directions for maximal runs, using

```sh
python3 -B study/ledger.py "$OUT/runs.gz" --exe "$OUT/study" --sources "$SOURCE" \
  --graphs identical cluster stripe five hub random wide shift cuts \
  --layouts flat balanced local runs runs-forward runs-reverse
```

No ordering, shape or orientation is chosen from a query outcome.
The prior timing limitations still apply. The standalone form accepts
`runs`, `runs-forward` and `runs-reverse` as build modes.

## Weighted positive reachability over the grammar

The index accepts a fixed predicate p and two independent lists of
(term ID, unsigned weight). It evaluates

    sum over s,t of L(s) R(t) [there is a nonempty directed p path from s to t].

Duplicate endpoint IDs add weight. Duplicate RDF triples collapse.
The number of paths never multiplies the answer. An empty or all-zero
arm returns zero without probing the index. A missing predicate, no
matching target labels or no possible subjects also permits a zero
answer before reading the posting lists. Negation, `p*`, correlated
endpoint pairs, arbitrary path expressions and a binding-producing
interface are outside this adapter.

```mermaid
flowchart LR
    subgraph Conventional
      A[Source terms] --> B[Repeated adjacency searches]
      B --> C[Visited term sets]
    end
    subgraph Grammar
      X[Predicate postings] --> Y[Receiver classes]
      X --> Z[Subject span boundaries]
      Z --> U[Subject slabs]
      U --> T[Upward segment tree]
      T --> H[Active grammar heads]
      H --> V[Object classes]
      Y --> V
      V -->|same actual term| U
    end
    H --> D[Strongly connected components]
    D --> G[Keep paths from sources to targets]
    G --> M[Propagate up to 64 component bits]
    M --> W[Checked weighted sum]
```

### Relation to earlier work

Factoring bipartite subgraphs is established in [Feder and
Motwani](https://web.eecs.umich.edu/~pettie/matching/Feder-Motwani-clique-partitions-graph-compression.pdf).
[Speeding Up Algorithms on Compressed Web
Graphs](https://www.internetmathematicsjournal.com/article/1489-speeding-up-algorithms-on-compressed-web-graphs/attachment/4433.pdf)
uses virtual vertices to replace many edges.
[Query Preserving Graph Compression](https://www.pure.ed.ac.uk/ws/files/17753436/Fan_Li_ET_AL_2012_Query_Preserving_Graph_Compression.pdf)
studies equivalence classes for reachability.
[Then et al.](https://www.vldb.org/pvldb/vol8/p449-then.pdf) share
work across searches with bit-parallel traversal. Interval decomposition,
strong component contraction and mask propagation are established
techniques. The experiment asks whether the grammar's stored ownership
can directly generate a small exact positive-path instance without
materializing RDF adjacencies or a table of all endpoint pairs.

### Construction and proof

Separate the outgoing and incoming roles of every term. Let H be the
number of heads owning a p label, C the number of p tokens, and D the
number of distinct (p,o) labels.

1. Collect and sort the endpoints of the H head intervals. Consecutive
   distinct boundaries define U ≤ 2H−1 subject slabs. All ranks within
   a slab are covered by exactly the same p heads. Empty gaps are
   harmless. Subjects outside the boundaries have no outgoing p edge.
2. Scan p labels in increasing object order. Consecutive objects with
   exactly the same ordered list of owner IDs form one receiver class.
   Equality compares the entire list. This gives V ≤ D classes. A class
   can include terms with entirely different outgoing neighborhoods.
3. Put slabs at leaves of a complete binary tree, with edges from each
   node to its parent. For each head, partition its slab range into
   canonical tree nodes. Add an arc from each such node to the head.
   Each slab reaches exactly the heads that cover it before any object
   class is visited. Add one arc from each head to every receiver class
   listing it as an owner.
4. For each object that is also an actual subject, add a bridge from
   its class to its subject slab, if in bounds. Deduplicate equal bridges.
   Only this last transition changes from the receiving role to the
   sending role. It requires an identical term ID on both sides.

A single step from a slab through an owner to a receiver class witnesses
a complete Cartesian product of RDF edges. Conversely every RDF edge
chooses one owner, hence such a step. Every positive RDF path therefore
lifts into this graph. To project a walk back, choose an actual shared
term for every bridge. Completeness of each Cartesian product permits
these choices independently, including the specified original source
and target. A sending vertex and a receiving vertex are always distinct
before condensation. Thus a path from a source slab to a receiver
requires at least one RDF edge, even if both belong to the same strongly
connected component. A self-pair counts exactly when a positive cycle
exists. No empty path is introduced.

Compute components by two iterative depth-first passes, then keep
the directed acyclic graph of components, including parallel arcs.
Aggregate the endpoint weights onto their respective components. A
forward and reverse scan marks exactly the components both reachable
from a positive source and leading to a positive target. If none exist
the algorithm spends zero mask work after setup. It still paid for the
predicate graph and its components.

Choose the side with fewer weighted live components as seeds, preferring
sources at ties. Assign one bit to each seed in batches of at most 64.
Forward OR in topological order, or pull from successors in reverse
order for target seeds. Induction on this order gives precisely the
reachable seed set for each component. Repeated edges are idempotent.
For each opposite endpoint component multiply its total weight by the
sum of seed weights at its set bits and add once. A full mask uses the
batch total. All products and totals are checked in u128. The two
input weight sums separately fit u128 because each element is u64 and
the slice length fits usize on this 64-bit platform.

### Space, work and limitations

Writing B for the next power of two at least U, the graph allocates
n = 2B + H + V positions including padding and an unused index zero.
There are m = O(U + H log(U+1) + C + D) arcs. No H by U table is
constructed. An object class stores its owner list once after consecutive
coalescing. The implementation still inspects all C postings, sorts
their retained owner IDs for dense numbering and sorts 2H boundaries.
It looks up each of D object IDs and each positive source in the sorted
subject column. Target weights are sorted by term before the merge.
Add the slot navigation cost of the selected orientation. In the
worst case C is the entire p relation and H can be large. This method
has a setup penalty even if a selective frontier would have stopped at
one edge.

Component discovery and liveness take O(n+m) time. Let a and b count
nonzero source and target components in the live subgraph. There are
ceil(min(a,b)/64) propagation rounds, each scanning O(n+m) positions
plus at most 64 additions per opposite-side component. Only one mask
per component is retained. `mask_arcs` counts only applied live-edge
ORs. The SCC, liveness and graph construction costs are additional and
included in end-to-end timing. Logical `read_bytes` records index loads,
not temporary array traffic. `buffered` includes target copies, incidence
and boundary positions, bridge candidates, graph and transpose CSR
offsets and edges, traversal positions, weights and masks. `sorted`
charges the target copy, retained owners and boundary inputs. No full
RDF rows are reconstructed by the direct kernel.

For T target rows the first admission bound in bytes is

    A = 48C + 64D + 16T + 256.

The posting array, retained ID copy, ranges and boundaries fit 48C.
The receiver offsets, weights and bridges fit 64D plus framing. After
counting graph arcs, the total admission bound is A + 128n + 24m + 256.
Three CSR graphs cost at most 24(n + m + 1). Iterative traversals,
assignment, endpoint masses, liveness, seeds and masks together fit
90n even counting non-overlapping lifetimes. The bound covers requested
array storage on a 64-bit machine. The loaded index, borrowed inputs,
allocator overhead and process stack are outside it. This is a scratch
estimate and admission policy, not an RSS guarantee.

The standalone `reach IMAGE P LEFT.tsv RIGHT.tsv` mode reads one
unsigned term ID and one weight per line. The Rust `reach_count`
adapter returns `Option<Reach>` with a 256 MiB default admission limit.
`reach_bounded` accepts an explicit limit and returns a typed budget or
overflow failure. An unsupported call must never become a negative
witness. Nothing is cached across calls.

The independent adjacency oracle covers every directed graph on three
vertices under all twelve layout combinations. Additional cases cover
coalesced receivers with different successors, isolated roots, self
cycles, duplicate endpoints, three batches, reversed propagation,
budget refusal and overflow. A complete 1,024 by 1,024 product with
one shared neighborhood reads 1,024 tokens and uses one slab, one
head, one receiver class, one bridge and three graph arcs. That
extreme sanity check is separate from timing evidence.

### Reachability comparison protocol

Use the immutable sorted-row source with a separate DFS oracle over
the original set of edges. It checks each query from every supplied
positive source, including duplicated seeds. In the timed search
control, combine equal endpoints, choose the smaller distinct side and
run BFS over the reopened index, stopping each search when all requested
targets have been reached. The root must be reached by an actual edge
before it counts. The competing direct call builds the predicate
projection, SCCs and weighted masks from scratch each time. Both methods
use the same layout, ID space, immutable index, weights and positive-path
semantics. Each process rebuilds, serializes and reopens the index before
the queries. Those actions and the independent oracle are outside
query timing. The process peak includes the oracle.

Six synthetic graphs are fixed before measurement. Complete contains
1,024² edges. Layers gives 128 transitions of 64-by-64 edges, with no
returns. Shift gives every term on a 4,096-node ring its next 64
successors. Islands gives 64 disjoint complete groups of 64 terms.
Chain is a 65,536-edge directed path. Sparse is a 16,384-node cycle with
three additional deterministic affine successors per node before
deduplication. For the two real training sets, use the most frequent
predicate and break ties by ascending ID. Preserve logical counters
and answers only for these structural observations.

Each query uses one of three endpoint products.

* One uses one actual edge from the median subject to its first object,
  with source weight three and target weight four.
* Both samples 32 evenly spaced ordered positions on each side.
  Weights cycle through one to five. Add a repeat of the first ID with
  weight two and one zero-weight sentinel.
* Right keeps the same source list and a single maximum-ID object of
  weight four.

Islands adds disjoint 32-element slices from the first and last groups.
The first synthetic process executes indexed search before the quotient
for each query. The second reverses layout and method order. Real graphs
only use one start. Compare flat, balanced, runs and both single-map
variants of runs. Use descriptive medians only. Each time is based on
two calls in a shared-host experiment. Keep refusals, failed processes
and negative findings in the raw ledger. A refusal or answer mismatch
blocks the complete comparison.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/paths.rs -o "$OUT/paths"
python3 -B study/paths.py "$OUT/paths.gz" --exe "$OUT/paths" --sources "$SOURCE"
python3 -B study/paths.py "$OUT/paths.gz" > "$OUT/paths.json"
```

### Supplied citation endpoint product

The additional citation control fixes the principal investigator's
`weighted` and `closure` queries. The checker reads their two independent
VALUES lists and checks that the demands and fixed predicate agree.
It verifies the simple IRI fixture by assigning the lexicographic
zero-based ordinal of every angle-bracketed IRI plus 2⁶⁰ and comparing
every reconstructed, deduplicated SPO record against the supplied binary
dump. This dictionary rule is specific to the supplied graph. The
missing term is outside its dictionary and receives the test value
u64::MAX. A separate Python traversal computes the weighted bag from
the N-Triples file. The two Rust methods and the independent Rust oracle
are checked against that answer. Only the aggregate and work counters
are exported from the Rust kernel. The closure rows in the report
come from Python. No real timing is reported.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/paths.rs -o "$OUT/paths"
python3 -B study/paired.py "$SOURCE" "$OUT/paths" > "$OUT/citations-demand.json"
```

## One external label sort with exact boundary stitching

The monolithic builder holds all input rows and sorts maximal runs by
their start before sorting tokens by label. The stream interface
`Relation::streamed(input, scratch, cap, stitch)` consumes a fallible
iterator of sorted SPO triples. It keeps the existing reverse-oriented
wire and opener. It rejects decreasing input, a zero cap or a nonempty
caller-provided scratch file. Duplicate triples are discarded before
block accounting. The caller owns the file, including any partial spill
after an error.

```mermaid
flowchart LR
    subgraph Monolithic
      A[All SPO] --> B[All run records]
      B --> C[Sort by span]
      C --> D[Sort by label]
      D --> E[Sort catalog by object]
    end
    subgraph Streamed
      R[Next star] --> F[One block of stars]
      F --> G[Local runs]
      G --> H[Active boundary labels]
      H --> G
      G --> I[Provisional local slots]
      H --> J[Sparse endpoint updates]
      I --> K[Sorted runs on disk]
      J --> L[Final intervals and slot translation]
      K --> M[One merge by label and provisional slot]
      L --> M
      M --> P[Packed incidence and catalog]
      P --> O[Merge ordered predicate streams]
    end
```

Let b be the input block cap in distinct triples. Keep one pending
star and one block of complete stars, each bounded by b. If adding the
next star would exceed b, finish the current block first. A star larger
than b is emitted as an isolated singleton head, streaming the remaining
labels directly. No block contains part of a star. Such a star prevents
sharing across both neighboring boundaries. Its triples remain exact.
The output need not match the globally optimal run image in this case.

**Provisional slots.** Compute maximal runs independently in each
ordinary block. A label run starting after the first rank is new.
For a label present at the first rank consult the sorted list of labels
active at the previous block's last rank. On a match, extend the old
token's end and keep its original local slot. Otherwise allocate the
next local slot and append (p,o,slot) to the external sort. For a
continuation through multiple blocks keep the same original slot.
Only labels active at the final rank of a block enter the next boundary
list. Consecutive local records for the same span form a provisional
head after excluding continuations. The no-stitch control empties the
boundary list at every cut.

With no oversize star this creates exactly one slot for every global
maximal run. Indeed a new slot is created exactly when a previously
absent label becomes present. The saving over independent blocks equals
the sum of adjacent-star intersection sizes at the ordinary block cuts.
A cut adjacent to a giant can lose at most the smaller of the two
endpoint degrees. These statements concern token count, with all head
and directory bytes separately charged.

**Restoring the exact ordering.** Only provisional heads reaching
the end of their block can extend. For a fixed start this head was
already the longest, so all extended subgroups remain before the other
heads with the same start. For each changed slot keep only the largest
new end. Within the affected head place extended labels first, ordered
by decreasing final end then original slot. Put the unchanged labels
after these, preserving their order. An unchanged slot i shifts right
by exactly the number of extended slots originally after i in the
same head. Thus a sorted table with one entry per changed slot suffices.
Look up the first change at or after i. An equal slot has an explicit
replacement. A later change in the same head carries the number of
changes remaining there. Otherwise i keeps its original position.

Within an exact span, original local slot order equals label order.
Separate maximal runs for the same label have strictly different starts.
The slot correction therefore cannot change the order within any one
label's postings. Sort once externally by (p,o,provisional slot) and
apply the correction during the final merge. No second token reorder
is needed. The resulting head numbering, label order and incidence
permutation coincide with the monolithic maximal-run builder when
there are no giant cuts. Cycle shortcuts are deterministic. Tests
compare whole serialized images for all 2,401 four-subject fixtures at
four caps, plus a multi-boundary case where a shared head splits into
many end groups. Separate tests reopen both controls, externally split
a degree-4,097 star and reject input and scratch errors.

**Merge and accounting.** Buffer at most b provisional records, sort
and append one run per full buffer. At end flush the tail. Merge the
runs using one file descriptor with explicit offsets, a priority queue
and small readahead windows. Readahead totals at most 8 MiB plus one
record per run. The spill occupies exactly 24C bytes for C emitted
tokens, written and read once. This is logical file traffic. The
operating system can retain pages. Neither write caching nor cold I/O
is controlled. In the sorted catalog each predicate's object IDs
already increase. Merge the P sorted predicate groups to construct
the OP catalog order in O(D log(P+1)) time with O(P) heap positions,
instead of a second external catalog sort.

For N distinct rows, J boundary continuation events, K distinct
extended slots and f = ceil(C/b), local sorting and boundary search
cost O(N log(b+1)). The update and correction stages cost at most
O(J log(J+1) + C log(K+1)). External heap merging costs
O(C log(f+1)). Column packing and cycle construction add linear work.
The uncompressed input and local sort stages use O(b) records, with
O(f) spill descriptors. The implementation additionally keeps the
output resident, O(S + H + D + P + J) metadata positions, and linear
bits plus sampled cycle pointers for validating the permutation.
These last terms can still grow with the input. This bounds row
staging and external sort traffic without promising constant total
RAM or a billion-triple result.

The prior standalone structure check exposed a wide directory when
the streaming code was added. Each core mechanism now owns its own
module tree. Independent executable studies and their Python drivers
live in `radical/study/`. The index surface in `radical/mod.rs`
and the common contract are unchanged.

### Stream construction protocol

First measure one million rows per synthetic graph. Each ordered
subject contributes sixteen edges with the same four predicate groups
as the first study. Identical, cluster, stripe and shift retain their
earlier definitions. Unique and wide use the earlier affine object
mapping with modulus 2²⁴ for compatibility with ten million rows.
The multiplier is odd, making the mapping injective on this range.
Wide also sets the high bit for alternate offsets. Compare whole
input, independent blocks and boundary stitching, each with the
reverse slot map. The block size is 65,536 distinct rows. Use two
process starts in mirrored method order. The two real training sets
run once per layout with structural results only.

The measured interval includes generating sorted IDs or reading them,
deduplication, grouping, sorter spill and merge, building every packed
column and shortcut, writing the full output image and synchronizing
its data. It excludes parsing RDF syntax, term assignment, initial SPO
ordering and query service setup. Temporary file synchronization is not
forced. The driver retains the scratch file until after writing the
image, measures both logical length and allocated blocks, and removes
the private directory after readback. A resident peak covers only the
construction process. Each separate verification process opens its own
image. For every order on generated data verify strict monotonicity,
membership of each emitted triple using the generator formula, and
the exact distinct count N. Since the generator produces N distinct
triples, these three properties prove equality. On the real inputs
compare every emitted triple against a separately sorted source.
Readback latency is excluded.

Require a successful initial ledger and the same executable before the
ten million row phase. This phase measures one stitched build per
cluster, shift, unique and wide graph. It omits the monolithic method
whose memory scales with materialized source rows and sorting arrays.
Keep the temporary file plus image below 850 MiB per build. The larger
runs are single observations, so they describe feasibility only.
The synthetic ID generator supports up to 2²⁴ rows. The Rust iterator
itself has no such generator bound.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/ingest.rs -o "$OUT/ingest"
python3 -B study/ingest.py "$OUT/ingest-1m.gz" --exe "$OUT/ingest" --sources "$SOURCE"
python3 -B study/ingest.py "$OUT/ingest-1m.gz" > "$OUT/ingest-1m.json"
python3 -B study/ingest.py "$OUT/ingest-10m.gz" --exe "$OUT/ingest" \
  --large --prerequisite "$OUT/ingest-1m.gz"
python3 -B study/ingest.py "$OUT/ingest-10m.gz" > "$OUT/ingest-10m.json"
```

## Factoring both axes

The prior grammar groups consecutive subjects attached to one label.
It can still spend one token for each label that shares the same
neighborhood. Consider the binary matrix of the relation, with subjects
as rows and ordered predicate-object labels as columns. Both axes use
dictionary order restricted to the active catalog. No physical identifier
is reassigned. Every rectangle is a pair of contiguous rank intervals.
Its contribution is the Cartesian product of these intervals. Require
an exact partition of the ones. This lets a weighted count multiply
the interval lengths and a reverse probe enumerate each subject once.

```mermaid
flowchart LR
  subgraph Before
    A[Subject spans] --- B[One incidence per span and label] --- C[PO labels]
  end
  subgraph Proposed
    D[Subject spans] --- E[One incidence per rectangle] --- F[Label spans]
    F --- G[PO catalog]
    G --- H[OP order]
  end
```

### Receiver classes and their failure mode

A first approach groups consecutive columns with **equal complete
lists of maximal subject runs**. With the same list in every column of
a group, each incoming run can be stored only once. This permits a
binary search on the receiver boundaries. It also makes direct positive
reachability simpler because every target for a fixed predicate inside
one group has the same predecessors.

One flipping subject breaks this exact class rule. Put m isolated
persistent subjects in every column of a D-column block, plus an
isolated outlier in alternating columns. Keep the intervening rows in
the catalog by assigning them a shared filler label after the block.
Every adjacent pair of signatures differs. Whole classes cost at
least mD incidences on the block. Merging **individual** equal runs
across columns instead costs m + ceil(D/2) on the block. The filler
adds O(m) to each design. A signature test can miss an unbounded
factor even if only one subject changes at each boundary.

### Fixed-order geometric bound

Merging maximal runs of equal extent on adjacent lines is the established
generalized delta method for binary images. See
[Spiliotis and Mertzios](https://utopia.duth.gr/spiliot/papers/j5.pdf)
and [Suk et al., section 2](https://library.utia.cas.cz/separaty/2012/ZOI/suk-rectangular%20decomposition%20of%20binary%20images.pdf).
Minimum rectangular partition is also a classical problem, including
[matching-based methods for digitized regions](https://www.sciencedirect.com/science/article/pii/0734189X84901397).
The following argument gives a self-contained reason to consider both
directions for ordered RDF. No priority claim is made for either the
geometric algorithm or its approximation properties.

Let V merge identical maximal **vertical** intervals independently
across consecutive columns. Let H do the transposed operation. Write
Mᵥ and Mₕ for their rectangle counts and O for the minimum count among
all disjoint all-one rectangle partitions with these fixed orders.
Then

```text
max(Mᵥ, Mₕ) ≤ 3 O
Mᵥ + Mₕ ≤ 4 O
min(Mᵥ, Mₕ) ≤ 2 O.
```

These constants are tight as suprema. They concern rectangle counts.
They do not bound bytes, runtime, arbitrary reorderings, signed covers
or factorization into noncontiguous sets.

**Run accounting.** Pad the grid by zeros. Let N be the number of ones,
v and h the numbers of vertically and horizontally adjacent occupied
pairs and Q the number of occupied 2×2 squares. Put χ = N − v − h + Q.
At lattice vertices count C convex corners, one for exactly one occupied
quadrant and two for diagonal contacts of two occupied quadrants. Count R
reflex corners, one for exactly three occupied quadrants. Counting each
cell at four vertices and each adjacent pair at two gives 4χ = C − R.
This identity includes holes, point contacts and disconnected regions.

There are N − v vertical runs. For each pair of consecutive columns
consider the maximal segments of common ones. Each is the intersection
of one overlapping pair of runs. There are h − Q such segments in
total. At either endpoint, the two runs differ on the adjacent cell
just beyond the segment exactly when the endpoint is reflex. Every
reflex vertex occurs exactly once as such an endpoint. Let Aᵥ count
segments with both endpoints reflex. A pair of runs is identical if
neither endpoint is reflex, so precisely R − Aᵥ segments correspond to
nonidentical pairs. Subtracting the identical pairs from the total runs
gives Mᵥ = χ + R − Aᵥ. By transposition Mₕ = χ + R − Aₕ.

**Charging corners.** Every tiling needs at least C + R rectangle
corners. A reflex vertex requires at least one corner because a single
rectangle cannot cover all three incident ones. Thus 4O ≥ C + R,
O ≥ χ + R/2, O ≥ R/4 and χ + R ≤ 3O. This proves the first inequality.

Now draw internal seams, taken as maximal straight contiguous segments
of unit edges separating occupied cells in different rectangles. A seam
continues straight through a crossing or the top bar of a T junction.
Every reflex vertex is an endpoint of at least one seam. A seam ending
at reflex vertices on both ends is a maximal common segment counted in
A = Aᵥ + Aₕ. Both sides are occupied throughout and one side is absent
just beyond each endpoint. At least R − 2A endpoints are consequently
at nonreflex vertices. Each such endpoint requires two additional
rectangle corners. With two adjacent occupied quadrants it splits a
straight outer boundary. With four it is the stem of a T junction,
since turning a seam with no straight continuation would put three
quadrants in one rectangle. Diagonal contacts have no internal seams.
Hence 4O ≥ C + R + 2(R − 2A), or O ≥ χ + R − A.
Adding this to χ + R ≤ 3O gives Mᵥ + Mₕ ≤ 4O.

**Tight examples.** Use three rows and 2m + 1 successive columns with
bit patterns 101, 111, 101, 111, …, 101. Then Mᵥ = 3m + 2 and Mₕ = m + 2.
The latter gives two horizontal bars and m isolated bridges. For the
second bound put this block and its transpose diagonally, in disjoint
row and column intervals. Both orientations use 4m + 4 rectangles.
The separate bar partitions use 2m + 4. The ratios approach three
and two respectively. These examples need no gaps in the active
subject and label catalogs.

**Independent check.** [The solver](../bench/vldb/unified/radical/study/bounds.py)
chooses the first remaining one in column-major order. Any all-one
rectangle covering it must start at that cell. Enumerate all such
rectangles and recurse after removing one, retaining the minimum.
Every step strictly reduces the remaining population. Memoization
over 16-bit masks checks both run identities, both lower bounds on O
and both orientation guarantees on the complete 4×4 domain.
[The receipt](../bench/vldb/unified/radical/results/rect/partitions.json)
also records the first witnesses for the largest observed ratios and
the comb construction through 256 bridges.

### Rectangle image and query execution

The standalone Rust layout names are `classes`, `vertical`, `horizontal`
and `best`. Each takes the existing routing suffix. All four begin with
the same maximal vertical-run construction and pay for the sort of those
C runs by (label, head). The subject and PO catalogs retain their original
orders. Classes merges equal lists. Vertical keeps the latest rectangle
per subject span and extends it exactly when its label end equals the
new label rank.

Horizontal computes the transposed tiling **without expanding the runs**.
Create a set and a clear event per vertical run at its start and end
subject ranks. Sort by rank, removals before insertions. Maintain the
maximal active label intervals in an ordered map, storing each interval's
birth rank. A removal splits the containing interval and an insertion
merges its neighbors. Close the affected rectangles at each change,
dropping zero-height intervals formed within the same event boundary.
No label is both inserted and removed at one boundary because its input
runs are maximal. An interval active on both sides of the boundary and
unchanged in extent therefore has no interior or adjacent change event.
Exactly those intervals continue across the boundary. This proves
equivalence to merging maximal runs on a dense transpose. The Rust test
compares the complete rectangle sets on every 4×4 grid. The event sweep
costs O(C log(C+1)) time including its sort and O(C) space.
Best constructs both orientations, choosing vertical on a tie in counts.
All construction work is charged, including the discarded direction.

Intern the two axes independently. Order distinct spans by start,
breaking ties by decreasing end. Let H and G be their counts on the
subject and label axes, M the incidence count, and S and D the domain
sizes. Sort the M pairs by (g,h) and use a per-head running cursor to
assign the opposite (h,g) ordering. Time after run extraction is
O(C log(C+1) + M log(M+1) + D log(D+1)). The second term subsumes
both span sorts, their interning lookups and the incidence sort.
The current build retains the sorted input, both catalogs and
O(C + M) temporary records. The earlier bounded streaming construction
still produces only the one-axis image.

For singleton label spans retain TLRAD001–006 byte layouts. Otherwise
use TLRAX001–006 for nested or disjoint label spans and TLRAY001–006
for crossing label spans. The final digit still records routing and
subject-span mode. The PO and OP catalogs retain D entries. The reverse
incidence boundary column now has G + 1 entries. Append three packed
columns for the G receiver starts, lengths and links, in that order.
Their headers add 51 framing bytes. Starts and lengths count as payload.
Links count as navigation. The direct slot column has M entries.
The existing cycle shortcuts or mirrored transpose now index M slots.
Thus the previous byte formula applies with C replaced by M, the
posting boundary count changed to G + 1 and these three extra columns.
When the rectangle contains many labels, the PO and OP catalogs still
pay for every distinct terminal.

Each local cursor now covers a PO interval. A predicate query binary
searches for the first interval ending after its lower bound and the
first starting at or after its upper bound. Adjacent local intervals
are disjoint, hence both starts and ends are ordered. Counts sum the
lengths of clipped intervals. The private-witness degree product uses
the same lengths. For a fixed label, visit all containing receiver spans.
Membership can binary search each span's owner list independently.
Counting needs their lengths but no sort. Ordered subject emission and
reverse intersection can use an individual list directly when coverage
is known to be unique. Otherwise order its a owner IDs by head rank in
O(a log(a+1)) time with O(a) additional positions. Account for all
positions even if the caller stops on its first match. PSO and OSP use
a heap cursor per (label, covering receiver) within each first key. The
heap can be as large as the represented group. No subject-label pair is
ever emitted twice.

**Validation.** Check that the two catalogs are ordered, both span
systems cover their domains with canonical links, every opposite slot
agrees, and all owner lists are nonoverlapping. Sum all rectangle areas
with checked arithmetic and compare to the stored distinct edge count.
If all receiver spans are disjoint, the separate owner checks suffice.
Otherwise two different g lists might cover a common edge. Sweep heads
in start order, retiring expired rectangles by a min-heap. Active label
intervals are indexed by start. The greatest start strictly below the
new end is the only predecessor whose end needs inspection, since the
active set was previously disjoint. Reject any overlap. The extra stage
costs O(M log(Δ+1)) time plus M local lookups and O(Δ) positions for
maximum simultaneous occupancy Δ. The startup observer marks the start
of relation validation after column reads and cycle shortcut checks.
The complete open measurement includes all these steps. The standalone
image reader continues to assume a trusted, same-version artifact.

### Positive paths without expanding receiver classes

```mermaid
flowchart LR
  subgraph Before
    P[Subject slabs] --> Q[Upward segment tree] --> R[Heads]
    R --> T[Classes from full owner signatures]
    T -->|Identity bridges| P
  end
  subgraph Rectangle
    U[Subject slabs] --> A[Upward segment tree] --> B[Heads]
    B -->|One arc per rectangle| C[Receiver spans]
    C --> D[Downward segment tree] --> V[Label slabs]
    V -->|Witnessed ID equality| U
  end
```

For p+, clip every intersecting PO span to the contiguous catalog range
of p. Retrieve overlaps by stabbing the left boundary once and visiting
the spans whose starts lie strictly inside the range. Count the Mₚ
projected rectangles before reserving their workspace. Read each
incidence once and map its head into a dense query-local range. Cut
both axes at the projected interval endpoints. Each sending slab has a
constant set of outgoing objects. Each receiving slab has a constant set
of incoming subjects. Some sending slabs in interior gaps may have no
outgoing edges. Their presence cannot add paths.

In the upward segment tree a leaf can reach a head exactly when the
corresponding subject slab lies in that head's interval. In the mirrored
downward tree a receiver span can reach precisely its covered label
slabs. Therefore paths through a single incidence arc represent exactly
the original one-edge relation. Add a receiver-to-sender bridge if and
only if a common RDF ID occurs in both slabs. Every actual positive walk
maps to this graph. Conversely, pick an actual common ID independently
at each bridge of a graph walk. Every consecutive pair satisfies the
original edge relation because the corresponding incidence covers the
whole slab product. The source and target roles are distinct, so even a
positive self path must traverse an incidence. Add repeated endpoint
weights in the respective components. The earlier SCC and bit-mask
solver counts each reachable weighted pair exactly once.

A linear merge of the two ordered catalogs suffices for all bridges.
When IDs are equal, emit one bridge. Compare the maximum IDs of the
current slabs and jump to the end of the slab with smaller maximum,
advancing both on a tie. No later opposite slab can have a witness
for the skipped slab. The larger slab stays at its current match so
that a later witness is still visible. Both slab indices are monotone
and at least one advances per bridge. With U sending and V receiving
slabs there are at most U + V − 1 bridges. The traversal may still
inspect S + Dₚ IDs when matches are sparse. The projected graph has
O(Mₚ) vertices and O(Mₚ log(Mₚ+1)) arcs. Its input workspace is
bounded by 144Mₚ + 512 bytes for logical array capacities on a 64-bit
target, before the existing SCC budget. That covers a pair of ranks,
two spans, four boundary ranks and four bridges per incidence. The
separate solver admission includes its arc array, so total workspace
may be superlinear. A failed admission returns a budget refusal.

The storage module handles all physical slot and rank lookups. The
path module consumes interval lists and callbacks on sorted catalogs.
A standalone structure check caught the initial two-way dependency
between the graph and the reader. Separating these responsibilities
removed that cycle and kept the graph independent of the wire format.
The two-sided solver is selected only for explicit receiver spans.
A purely singleton receiving axis uses the earlier signature projection.

### Rectangle study protocol

Use one shared-host worker, reverse incidence routing for all layouts
and the earlier mirrored process ordering. Avoid selecting any policy
from local timings. The primary study compares runs, classes, vertical,
horizontal and best on ten one-million-row inputs and two structural
training sources. Include complete index size, reordering, auxiliary
workspace counters, construction, image serialization, open and the
nested relation-validation duration. Every synthetic build is reopened
and compared against all six independent sorts. Repeat the two real
inputs once per layout with timings removed. The full-process memory
measurement includes the sorted source, image and reference checks.

Retain the earlier identical, cluster, shift, hub, random and wide
controls. On flip, 999 persistent isolated subjects share 999 objects,
and one extra subject selects alternating objects. Each of the 999
intervening rows has one filler edge and the first 500 have another.
On comb use 99,999 bridges in each of the two transposed blocks and
finish with six singleton rows. On skew one subject has half the
edges. Each remaining subject has one. On singleton both sides have
unit degree and opposite orders. A separate 1,600-edge smoke run
verified all six scans on these four shapes and every measured layout.
In that run flip retained 1,600 slots under whole signatures and 98
under individual runs. Singleton used 1,600 throughout.

The separate positive path study uses the same five layouts and
the earlier method order and endpoint controls, with one million edges
in the complete square. Retain layers, shift, islands, chain and sparse.
Add flip with 262,144 edges and skew with 65,536. Require exact counts
against independent traversal and zero decoded triples on the direct
route. Keep the earlier 256 MiB workspace limit. The two real inputs
remain structural diagnostics.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/experiment.rs -o "$OUT/rect"
rustc +1.100.0 --edition=2021 -O -D warnings study/paths.rs -o "$OUT/rect-paths"
python3 -B study/ledger.py "$OUT/axis.gz" --exe "$OUT/rect" --sources "$SOURCE" \
  --compiler 'rustc 1.100.0 --edition=2021 -O -D warnings' \
  --graphs flip comb singleton skew identical cluster shift hub random wide \
  --layouts runs-reverse classes-reverse vertical-reverse horizontal-reverse best-reverse
python3 -B study/ledger.py "$OUT/axis.gz" > "$OUT/axis.json"
python3 -B study/paths.py "$OUT/paths.gz" --exe "$OUT/rect-paths" --sources "$SOURCE" --rectangles
python3 -B study/paths.py "$OUT/paths.gz" > "$OUT/paths.json"
```

## Exact fixed-order layouts for one direction of probes

A rectangle-count optimum can be useful for a compressed operator while
still losing bytes or increasing navigation. The next question is whether
one can optimize an actual access statistic directly, while retaining
exact order and the same bidirectional image.

Consider a subject lookup restricted to a contiguous PO key range. The
number of distinct rectangles contributing to that result is exactly the
number of maximal occupied runs in the clipped row plus one for each
vertical seam strictly inside the range on that row. A vertical seam
separates two present cells belonging to different rectangles. This
identity follows by counting the breaks between successive present
cells. The number of maximal runs depends only on the input. A repeated
probe adds its weight again. The transposed statement describes a fixed
PO pair and a contiguous interval of subjects.

Let α and the query weights w be nonnegative integers. For any one
direction optimize the following objective over **all** disjoint
fixed-order rectangular tilings.

```text
loss(T) = α · number of rectangles in T
          + Σ over queries q of w(q) · matching rectangles of q in T
```

The matching rectangle count includes only rectangles intersecting the
key and range. The score counts neither irrelevant search positions nor
payload bytes, sorting, open time, caching or early exit. It describes
a cursor or operator that consumes every matching incidence once.
Separate statistics report those other costs. The user-facing experiment
does not fit α to elapsed time.

```mermaid
flowchart LR
  subgraph Before
    R[Maximal runs] --> V[Vertical merges]
    R --> H[Horizontal merges]
    V --> S[Choose lower count]
    H --> S
  end
  subgraph After
    E[Sparse run events] --> C[Candidate cuts between reflex corners]
    W[One direction of weighted range probes] --> P[Price candidate cuts]
    C --> P
    P --> N[Range graph and minimum cut]
    N --> B[Selected barriers]
    B --> T[Merge maximal runs inside each barrier]
    T --> I[Ordinary rectangle image]
  end
```

### Why the search is exact

A **chord** is a maximal common segment between successive rows or
columns with reflex vertices at both ends. Use the earlier Aᵥ and Aₕ
for the numbers of vertical and horizontal chords. Two chords conflict
if they intersect, including a shared endpoint. Parallel chords cannot
conflict. Take any subset K of the vertical chords and forbid horizontal
runs from crossing those barriers. At each row, form maximal permitted
horizontal intervals. Merge identical intervals down the subject axis.

Write N(K) for all horizontal chords conflicting with a member of K.
The resulting tiling has exactly the following number of incidences.

```text
M(K) = χ + R − |K| − Aₕ + |N(K)|.
```

To see this, reuse the run identity for horizontal merging. A vertical
barrier spanning ℓ rows creates ℓ extra runs and ℓ − 1 extra common
segments between successive rows. Thus the term counting runs minus
common segments increases by one. At each endpoint of the barrier,
exactly one of the neighboring columns changes occupancy. Splitting the
longer horizontal run aligns that endpoint, removing one inequality.
Every interior split introduces only equal endpoints on its two rows.
There are R − 2|K| unequal endpoints left. A segment with two unequal
endpoints survives precisely when the corresponding horizontal chord
does not meet a barrier, including at an endpoint. This gives the
formula by subtracting identical overlaps. The vertical seams of the
tiling are exactly K, measured in their unit edges. Every other possible
horizontal adjacency inside an occupied run is joined.

**Dominance lemma.** For any competing tiling there is a K whose new
tiling has at most as many rectangles and whose vertical unit seams are
a subset of the competitor's. To prove it, retain maximal straight
internal seams through crossings. In the competing tiling let D be
the number of seams with two reflex endpoints, B the number of reflex
vertices at which two seams end, X the number of four-way crossings,
F the number of seams with no reflex endpoint and P the number with
one. Counting reflex endpoints gives R + B = 2D + P. The number of
seam endpoints away from reflex vertices is P + 2F. Count all rectangle
corners locally. Each doubly split reflex vertex adds two over its
usual one. A nonreflex seam endpoint adds two, and a crossing adds four.
Using C for the earlier count of convex corners gives

```text
4M = C + R + 2B + 2(P + 2F) + 4X
 M = χ + R − D + B + F + X.
```

All D two-reflex seams are chords. Conflicts among them occur only
at B or X vertices. Deleting at most one chord per conflict leaves
at least D − B − X compatible chords. Let K be the surviving vertical
ones. Every surviving horizontal chord lies outside N(K). Thus M(K)
is at most χ + R − (D − B − X), which is at most M. Its vertical
seams are a subset of the original ones by construction. This argument
does not require connected components to have simple boundaries.
A diagonal contact contributes two convex corners and no internal seam.

The lemma proves the reduction for **every** nonnegative penalty on
vertical unit seams. In particular each query contributes its weight
to the internal unit seams in its interval. Let β(v) be the sum of
these penalties along vertical chord v. Relative to the ordinary
horizontal tiling, the improvement from using barriers K is

```text
Σ over v in K of (α − β(v)) − α |N(K)|.
```

A nonpositive term can always be omitted. Give each vertical chord
weight max(0, α − β(v)) and each horizontal chord weight α. Maximizing
the improvement is maximum-weight independent set on the bipartite
conflict graph. Its complement is a minimum-weight vertex cover.
Connect a source to the vertical chords using their weights and the
horizontal chords to a sink using theirs. Direct conflict paths from
vertical to horizontal with capacity one greater than the smaller
total weight on either side. Deleting that whole side already gives a
cheaper cut. No minimum cut can sever such a path. The reachable vertical
chords after maximum flow give an optimal K. A chord with zero remaining
benefit receives zero source capacity and is omitted. Choosing α = 1
with no query penalty recovers the minimum incidence count.

The classical geometric ingredients include
[minimum rectangular partition by matching](https://www.sciencedirect.com/science/article/pii/0734189X84901397),
[implicit matching on orthogonal segments](https://epubs.siam.org/doi/10.1137/0215033)
and [geometric flow networks](https://drops.dagstuhl.de/storage/00lipics/lipics-vol293-socg2024/LIPIcs.SoCG.2024.31/LIPIcs.SoCG.2024.31.pdf).
Minimizing the total length of cuts in both directions is studied under
[minimum ink partition](https://arxiv.org/abs/2111.01970). The result
above concerns one-sided, query-weighted incidence visits on a digital
grid. The proof and implementation specialize these techniques to the
RDF catalogs. Novelty of the geometric special case has not been
established.

**A joint objective can fail.** Use four rows 1111, 1100, 1000, 1000.
There are no chords in either direction. Both strip partitions have
three rectangles. With unit cost per rectangle, each full-row visit
and each full-column visit, either strip choice costs 14. The 2×2
corner together with two dominoes costs 13 and is optimal by exact
enumeration. The one-sided search does not solve arbitrary simultaneous
workloads.

### Sparse construction and a checked counterexample for bytes

The Rust `minimum` layout extracts vertical chords by merging adjacent
columns' sorted subject-run lists. Between row removals and insertions,
the horizontal sweep's active set consists of exactly the common runs
of the two rows. A pair of successive changed columns encloses a
horizontal chord precisely when the whole nonempty gap is one common
run. The event stream has length 2C for C starting vertical runs.
Each chord family is O(C) because vertical merging visits each run
at most twice and horizontal detection examines only pairs of events
on the same row.

Compile each query's half-open physical key window to a pair of catalog
ranks [a,b). An internal cut at coordinate x is charged exactly when
a < x < b. Entering at a+1 and leaving at b supplies two events per
nonempty interior. The sweep keeps an additive Fenwick tree on the
sorted distinct queried keys. Each chord receives the sum over its
half-open span of incident keys. A missing key, empty result or
singleton window cannot influence a cut. Repeated queries contribute
separately. The compiler uses O(Q) transient positions for Q probes
and O(Q log(S+D+Q+1) + C log(Q+1)) time after catalog formation.
Weights and α are u32. Capacities are u128 with finite separator
bound α(Aᵥ + Aₕ) + 1. The public cost checker uses checked u128 addition.

**Implicit conflicts.** Sweep in x, maintaining the horizontal
chords active at x as leaves sorted by their y positions. At ties
process starts, vertical queries and ends in that order, accounting
for shared endpoints. A query uses O(log(C+1)) canonical tree nodes
to select all active y positions in a closed interval. Freeze each
requested subtree as a directed union with arcs to its two nonempty
children. An empty or unary subtree needs no new vertex. A leaf
update marks only its ancestor chain dirty. A future query can reuse
an unchanged frozen node. Its old arcs remain available after updates.
A conflict path exists exactly when the two chords intersect because
the frozen union represents the active leaves at that query's x.
A probe's canonical nodes are disjoint, so summing their population
also counts the explicit conflicts without enumerating them.

Over O(C) events this builds O(C log(C+1)) network vertices and arcs
even if there are quadratically many conflicts. Each refresh of a
dirty state charges an earlier leaf update. The maximum-flow solve
is additional. The implementation uses iterative blocking flow with
the general O(V²E) bound for V network vertices and E arcs. It makes
no near-linear worst-case construction claim. A test on 4,096 chords
in each direction forming a complete conflict grid represents
16,777,216 conflicts with 12,289 vertices and 20,478 forward arcs,
including the source and sink arcs.

**Sparse transpose.** In the subject direction enforce the selected
barriers in the original horizontal sweep. A chord endpoint lies next
to a changed cell, so closing or opening a barrier between removals and
insertions cannot split a surviving common run. In the reverse direction
exchange the two chord sets for optimization. Use the uncut horizontal
tiling to create two events per tile, each adding or removing its entire
subject interval at a label boundary. Such an event cannot straddle an
active barrier. A barrier's interior has both adjacent cells present on
both sides, and at an endpoint exactly one of them changes. The range
version of the sweep therefore performs one split or merge per event
even for the transpose. Transpose the resulting rectangles back into
the ordinary image. This costs O(C log(C+1)) extra work since the
horizontal tiling has at most 3C rectangles by the fixed-order bound.
No expanded dense transpose or change to the stored catalogs is needed.

**Image size counterexample.** Let D = 2ᵏ labels, k ≥ 6, one constant
predicate and distinct consecutive objects. Use subjects 0 through
D−2. Subject zero owns labels 0 and 1, and every later subject i owns
label i+1. Consider reverse incidence routing. The run image has D
slots. The unique minimum tiling has D−1, merging the initial label
pair. Both slot permutations and OP orders are identity. The unchanged
singletons omit subject spans. All cycle shortcut columns use zero
payload bits. The old subject boundary residuals use one bit each.
In the new image those residuals become constant, but receiver lengths
now need one bit each and starts need k bits each. For k less than 64
the word rounding of D−1 values at these widths reaches the same
payload bytes as D values. Including every header gives

```text
runs      237 + (3Dk + D)/8
minimum   288 + (4Dk + D)/8
increase   51 + Dk/8 bytes.
```

The test serializes and reopens the minimum image for k from 6 through
16 and checks both lengths. At D = 65,536 the extra 131,123 bytes come
from allowing a single exceptional width to activate a full directory.
This is a property of the present wire format. A different encoding
of disjoint spans can avoid it.

### Independent optimality checks

[Mixed-grid enumeration](../bench/vldb/unified/radical/study/mixed.py)
iterates every vertical chord subset, charges closed intersections,
reconstructs permitted runs independently and checks the exact partition
formula against an exponential tiling oracle. The
[Pareto verifier](../bench/vldb/unified/radical/study/pareto.py)
retains every undominated pair of incidence count and the bit mask of
vertical unit seams. Dominance requires no greater count and a subset
of occupied seam positions. The oracle removes a first rectangle and
recurses on the remaining cells. Adding back a given rectangle adds
the same boundary seams to every candidate of that remainder. Thus
pruning dominated states within each subproblem is sound. Compare the
complete frontier to all mixed vertical-barrier choices. By transposition
this also covers the other axis. These are independent checks on a finite
domain. The proof carries the result to arbitrary grids.

Rust separately checks the exact event algorithm against a bit-mask
tiler on all 4×4 grids. The weighted oracle compares every rectangle's
actual intersection with each probe, independently of the seam formula,
in both orientations with α = 0 and α = 4. Inputs cover absent terms,
repeats, clipped ranges and u64::MAX. A second check uses 600 segment
families and direct enumeration of all subsets of eight vertical chords.
The first structure check identified a dependency cycle between chord
selection and query pricing. Selection now takes only capacities and
geometry. The layout driver compiles prices before constructing the
network.

### Fixed-price structural protocol

Use reverse routing throughout. For each graph compare five images,
the two fixed orientations, the minimum count and the two independently
priced directions. Give each rectangle price three. Probe every active
subject over all PO labels and every active label over all subjects.
Give a key of zero-based rank i weight five if floor(i/4) mod 3 = 0,
otherwise one. The same formula is used on both axes. Each direction
pays the weighted sum of matching rectangles plus three per incidence.
The measured index byte counters perform the rank probes once per key,
multiplying the resulting visit counts by weight. This is a structural
experiment on the specified demands. It measures neither elapsed-time
prediction nor generalization to unseen queries.

Use the earlier comb, flip, shift and hub sources. Add two adversarial
controls. Steps repeats the 4×4 mask 15,996, alternating its orientation,
using disjoint diagonal blocks. Every block has ten cells. Grid uses a
998×998 solid interior with alternate occupied positions on each border,
empty outer corners and a separate predicate for 2,000 singleton rows.
Its two chord directions conflict densely. Each synthetic graph has one
million distinct edges. Include the two structural training inputs with
their unchanged dictionary IDs. A 1,600-row smoke trial first verifies
the generator and objectives on all synthetic shapes.

Each process serializes and reopens one image. Count visits through the
reader, verify all six full scans by independent sorting, record the
network size and check the flow certificates. In the subject direction
the savings plus achieved loss must equal the loss of the horizontal
base. In the label direction compare to the vertical base. Minimum count
must agree with both run identities and the unit-capacity flow. No
measured layout may beat the claimed optimum on its objective.
Neither delivery of row bindings nor physical directory accesses are
part of the mathematical objective. Peak process RSS includes input,
probe arrays, index and checking. Use one worker with a 2 GiB ceiling.
The receipt deliberately omits timers.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/tilings.rs -o "$OUT/tilings"
python3 -B study/tilings.py "$OUT/small.jsonl" --exe "$OUT/tilings" --n 1600
python3 -B study/tilings.py "$OUT/structural.jsonl" --exe "$OUT/tilings" --sources "$SOURCE"
python3 -B study/tilings.py "$OUT/structural.jsonl"
```

## Pricing both directions on the same image

The one-direction result motivates a harder question. If both subjects
and PO pairs receive demands, can a **single** image achieve the best
combined cost? For a partition T and nonnegative incidence cost α,
charge α|T| once and add the weighted matching visits from **both**
workloads. The earlier four-row witness already rules out restricting
the search to vertical or horizontal barriers. Unit weights on all full
keys and α = 0 give the number of internal unit seams, plus a fixed
constant. This relates the objective to the classical
[minimum ink problem](https://people.csail.mit.edu/rivest/pubs/LPRS82.pdf).
That paper distinguishes rectilinear polygons without holes from those
with holes. Its complexity result does not by itself establish hardness
for a particular succinct RDF input model. The solver here makes an
explicit width-dependent guarantee.

```mermaid
flowchart LR
  subgraph Before
    F[Subject probes] --> H[Optimal horizontal tiling with vertical cuts]
    R[Label probes] --> V[Optimal vertical tiling with horizontal cuts]
    H --> IH[Image A]
    V --> IV[Image B]
  end
  subgraph After
    Both[Both demands] --> E[Price occupied adjacencies]
    E --> C[Edge-connected regions]
    C --> S[One rectangle for a solid region]
    C --> P[Translate and check solved patches]
    P --> L[Geometric lower bound on a miss]
    L --> D[Row partition transfer if admitted]
    L --> B[Better strip orientation otherwise]
    P --> I[One ordinary rectangle image]
    D --> I
    B --> I
    S --> I
  end
```

### Sparse price compilation

`Relation::joint_rectangles` uses the physical subject and PO catalogs.
Read the distinct, already SPO-sorted triples as occupied rank pairs.
Only present cells and two occupied-rank orders are needed. The left
edge of a cell records the separating price from the preceding label.
Its top edge records the separating price from the preceding subject.
Absence of an adjacent cell is distinct from a zero price. Map each
range probe by two binary searches to a half-open slice [i,j) of
occupied positions with the same fixed key. Add its weight w times
j−i for a nonempty slice. Add a difference event of +w at i+1 and
−w at j. On sweeping successive positions, charge each physically
adjacent pair its active price and subtract this price from the fixed
sum. This computes the two clipped-run constants together. The
remaining variable loss is α|T| plus the price of every severed
adjacency. Exact duplicates in the input add no charge. Exact
duplicates in the demand have additive effect.

Join physically adjacent occupied pairs into components during those
sweeps. Every rectangle is edge-connected and every variable seam
cost lies inside one component. Component optima therefore sum even
with corner contacts, holes and disconnected inputs. A component
whose cells fill its bounding box has a single-rectangle optimum by
nonnegativity. These prices and the fixed cost use O(N) auxiliary
space and O((N+Q) log(N+1)) comparison work after reading the input,
for N occupied cells and Q probes. The implementation also reserves
the original input length before deduplication. Each emitted image
uses the existing interval catalogs, disjointness checks and incidence
routing.

### A lower bound for simultaneous prices

Write δ(r) for the smaller of the two unit seam prices incident to
reflex vertex r. Exactly one or both of those internal seam units
must be present. Let β(d) be the sum of unit prices along chord d
in either orientation. Give d weight

```text
w(d) = max(0, α + δ(r) + δ(s) − β(d))
```

where r and s are its reflex endpoints. Take I to be the maximum
weight of a compatible set of chords, again counting shared endpoints
as conflicts. Omitting the fixed cost, a lower bound is

```text
L = α(χ + R) + Σᵣ δ(r) − I.
```

For a proof, use the earlier seam decomposition of any competing tiling
with D double-ended seams, B doubly split reflex vertices, F seams with
no reflex endpoint and X crossing vertices. Its count is
χ + R − D + B + F + X. Charge every single-reflex seam at least the
δ of its endpoint. For a double-reflex seam charge both endpoint
obligations and replace their sum by the true β. This charges each
doubly split vertex an extra δ. After adding the count term the
result is at least

```text
α(χ + R) + Σᵣ δ(r) − Σ over the D chords of w(d)
  + Σ over the B vertices of (α + δ(r)) + αF + αX.
```

At an interior crossing each of the two chords includes distinct units
at its endpoints. Those units already pay at least the endpoint debts,
so deleting either chord loses at most α. At a shared endpoint r,
the unit at the other endpoint pays at least the other debt, even on
a chord of length one. Deleting either chord loses at most α + δ(r).
Delete at most one chord per conflict, using the corresponding X or B
allowance. The surviving weight is bounded by I. Dropping unused
nonnegative allowances proves the claim. With one free orientation all
δ vanish and the one-direction optimum attains the bound. For uniform
unit prices and α = 1 the four-row example attains the bound at 13.
On mask 32,766 the variable part has optimum eight and bound five.

Enumerate maximal consecutive occupied adjacency segments in both
directions. Their endpoint sets intersect precisely at reflex vertices,
since a common endpoint requires three occupied quadrants. This
also supplies both incident prices. Use the number of horizontal
runs minus the number of maximal common segments between adjacent
rows for χ. Segment prices and both endpoint costs then determine
all chord weights. The same implicit network accepts independent
capacities on both sides. This certificate needs O(N log(N+1)) space
in the worst case and the previous maximum-flow time bound. It
does not certify wall time, bytes or complete query execution cost.

### Exact transfer, reuse and refusal

In each row mark every adjacent occupied pair as either split or
joined. These choices partition the row into intervals. For a fixed
choice in two successive rows, every identical interval may continue
through the boundary, contributing zero. Any other lower interval
must start a new rectangle and pay α plus the prices of all top
adjacencies across that interval. It cannot continue through only
part of an upper interval. Continuing every possible equal interval
dominates restarting it, since joining equal adjacent rectangles
can only save nonnegative seam and opening charges. These joins
also have no effect on feasible interval matches with the next row.
The cost within each row is the sum of its chosen vertical cut prices.

A dynamic program stores the best accumulated cost for each partition
of the current row and a predecessor mask. Start with a single empty
partition. The local charges above represent every tiling after merging
equal consecutive intervals. Conversely, any sequence of partitions
produces a valid tiling by these vertical extensions. Minimum predecessor
selection and backtracking therefore give the optimum. Reconstruct
intervals sorted by start, end and row, then coalesce equal intervals
on consecutive rows. The implementation may transpose an entire
component and swap seam-price orientations without changing its loss.

Let nᵢ be row length in occupied cells, bᵢ the count of adjacent pairs
and sᵢ = 2^bᵢ. Set n₀ = 0 and s₀ = 1. The reconstruction sort is
O(N log(N+1)). The transition scan uses two sorted lists with at most
nᵢ and nᵢ₋₁ intervals. Its total work is bounded up to a constant by

```text
W = Σᵢ (nᵢ + nᵢ₋₁) sᵢ sᵢ₋₁.
```

The dynamic program uses O(Σ sᵢ + maxᵢ nᵢ sᵢ) memory, plus output
and input arrays. Estimate W in both directions with saturating
arithmetic. Choose the lesser, keeping subject rows on a tie. Reject
unrepresentable mask widths and charge W against a shared caller
allowance in component order, sorted by the deterministic union-find
representatives. The allowance bounds this transition work only.
It does not limit precomputation, allocation failures, reconstruction
or the flow network. Setting it very high can exhaust memory.

A component over budget retains the lower bound and chooses the cheaper
of the two ordinary strip solutions. Other components remain eligible.
A translation cache may store exact solved patches up to a total count
of occupied cells. The ordered key contains every local cell offset
from the component's bounding box and both adjacency prices, including
adjacency absence. The same α applies across a single call. Equal keys
give identical feasible tilings, losses and certificates after
translation, regardless of physical IDs. The fixed clipped-run term
was already included separately. Cache hits consume no additional
transfer work. Comparisons use complete ordered keys. Each cached
solution has at most one tile per occupied cell, so storage is linear
in the cache allowance. Exact misses that fit are inserted without
eviction. Budget left by an earlier hit can be spent on a different
component, so the two greedy admission sequences need separate scores.

The report gives a geometric certificate for the full input, a
tightened lower bound using the exact costs of solved components,
and a feasible cost recovered through the reopened image. An exact
claim requires equality of the tightened bound and the achieved cost.
The image is usable even if a gap remains. No additional per-query
index bits are charged for a discarded construction cache.

### Independent checks and fixed protocol for joint pricing

[The Python oracle](../bench/vldb/unified/radical/study/certificate.py)
compares the bound from explicit chord subsets against all first-cell
rectangle removals, charging seams on each removed rectangle's boundary
against the remaining occupied cells. For grid coordinates (x,y) with
x the label and y the subject, store bit 4x+y. Use all 65,536 masks.
In the unequal case the vertical unit price is (x+2y) mod 6, and the
horizontal price is (5x+3y+2) mod 8. Check unit prices with α = 1,
unequal prices with α = 3 and α = 0, and vertical prices only with α = 3.
A Rust test compares all four transfer costs, tile partitions and
implicit-flow bounds against its own rectangle removal oracle. Separate
reader tests check duplicate rows, duplicate demands, extreme IDs,
clipping, holes, corner contacts, refusal and translated shapes with
different prices.

Retain the five existing fixed-price controls and their exact ledger
hashes. Keep their source generators, one-million-row sizes, real
training dumps, α = 3, demands, reverse routing and verification.
Compare the combined score of each control with two additional
images for each graph. Limit transfer work to one million units
per image, first with zero cache and then with 65,536 cache cells.
Neither mode changes the shape or price of the probes. Verify that
the geometric bound is unchanged by reuse and that neither lower
bound exceeds **any** observed feasible cost. Reopen each image,
recover its claimed objective with zero emitted triples in both
probe passes, verify six independent sorted scans and keep every
process record. One worker on a shared machine remains subject to
the 2 GiB study ceiling. No elapsed-time selector is used.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/tilings.rs -o "$OUT/tilings"
python3 -B study/certificate.py > "$OUT/certificate.json"
python3 -B study/tilings.py "$OUT/small-joint.jsonl" --exe "$OUT/tilings" --controls results/rect/small.jsonl --n 1600
python3 -B study/tilings.py "$OUT/joint.jsonl" --exe "$OUT/tilings" --controls results/rect/structural.jsonl --sources "$SOURCE"
python3 -B study/tilings.py "$OUT/joint.jsonl" --controls results/rect/structural.jsonl
```

## Closing a gap by peeling degree-one cells

The first bounded transfer study left grid at 2,365,280 against a
40,619 geometric lower bound. This follow-up uses that observation.
Treat it as a redesign on training data. The original refusal and all
other observations remain in [the earlier ledger](../bench/vldb/unified/radical/results/rect/joint.jsonl).

### Why a strip fallback can be arbitrarily expensive

Take an even w ≥ 6. Start with a w by w occupied center indexed
from 1. Place one extra cell above and below each odd column, and to
the left and right of each odd row. The four outer corners are empty.
All w+2 ranks in either direction occur. Distinct subject and object
IDs with one fixed predicate realize this example directly in RDF.
With α = 1 and unit probes over all full keys in both directions, a
rectangle of height a and width b contributes 1 + a + b.

The maximal horizontal strips in successive interior rows have
alternating lengths w+2 and w. Border rows each have w/2 isolated
cells. No consecutive strip intervals agree. The horizontal solution
therefore has 2w rectangles of unit height covering w² + 2w cells.
The vertical solution is symmetric. Both cost w² + 6w. Taking a
single center rectangle and 2w singletons costs 8w + 1.

**Optimality certificate.** Assign three units to each extra cell and
(2w+1)/w² to each center cell. An a by b rectangle wholly inside the
center can pay its assignments since 1/(ab) + 1/a + 1/b is at least
1/w² + 2/w. Every rectangle containing an extra cell is a strip.
One extra cell plus k center cells costs 3+k and pays the assigned
3 + k(2w+1)/w². A strip containing two extra cells spans the whole
center. It costs w+3 and must pay 8 + 1/w, which it can for w ≥ 6.
No other case is possible. Summing over any disjoint tiling proves
the matching lower bound of 8w+1. Thus the worse-to-better ratio
between these strips and an optimum grows without bound despite
the earlier approximation bound for **incidence count**.

### Conditional optimization over a residual forest

```mermaid
flowchart LR
  subgraph Before
    A[Transfer refusal] --> S[Better of two strip directions]
    S --> G[Possibly open bound]
  end
  subgraph After
    B[Transfer refusal with open gap] --> P[Peel degree zero or one]
    P --> C[Surviving two-core]
    P --> T[Two strip states per removed cell]
    C --> H[Horizontal and vertical core alternatives]
    T --> H
    H --> E[Backtrack compatible extensions]
    E --> M[Minimum with original fallback]
    T --> L[Relax core orientations for a lower bound]
    L --> R[Maximum with geometric bound]
  end
```

Form a graph on occupied cells, adjacent horizontally or vertically
at unit distance. Repeatedly remove cells of current degree at most
one. The remaining induced graph is the 2-core. Any rectangle at
least two cells high and two cells wide has minimum induced degree
two. Its first removed cell could not have qualified. Thus **every
removed cell must belong to a strip** of height or width one in
every feasible tiling.

At deletion, record the sole remaining neighbor as parent, or make a
cell without a surviving neighbor a root. Removed vertices form trees.
A tree has at most one attachment into the core. Otherwise its path
between two attachments could not be removed. Between any two core
vertices all vertices along a simple connecting path also survive.
Consequently the core of a connected component, if present, remains
connected, and deleting fringe cells cannot split a core strip.

For a removed cell u, let Dᵤ(a) be the best cost of its removed subtree
with u in a strip oriented along axis a. Include the opening α for u
and exclude its edge to the parent. For each child v, let b be the
axis of the connecting edge and β its price. Accumulate

```text
split(v) = min(Dᵥ(horizontal), Dᵥ(vertical)) + β
join(v)  = Dᵥ(b) − α
Dᵤ(a)   = α + Σ children v of
           [ min(split(v), join(v)) if a = b, otherwise split(v) ].
```

A split pays a separating seam. Joining compatible strips saves one
opening and avoids the seam. A vertex has at most one neighbor in each
signed direction, so two compatible joins produce a straight strip.
Distinct child subtrees have no other shared boundary. Induction on
deletion order proves the recurrence. A detached tree achieves the
minimum of its two root values.

At a core cell incident to removed children compute the same two values,
subtracting the already charged α. A two-dimensional core tile forbids
all joins and pays the sum of the split terms. A one-dimensional tile
allows its own direction. A singleton takes the better of the two
directions. Every join extends a strip at an available endpoint.
Traverse reverse deletion order, keeping the owner's chosen direction
and extending its range exactly on chosen joins. These actions realize
the optimum **conditional on the specified core tiling**. The entire
procedure is exact on trees even when the transfer width is too large.

To bound the unrestricted optimum, take the geometric lower bound of
the core, each detached tree optimum, and the cheaper direction at
each attached core cell independently. Every global tiling restricts
to a core tiling, since a crossing strip intersects the core in one
interval. The independent choices relax any incompatibilities among
orientations. Maximize this lower bound with the original geometric
one. Try the ordinary two strip solutions on the core and optimize
their extensions, retaining the best feasible answer including the
earlier fallback. Stop early on a matching bound. This suffices for
a solid center with alternating tips. General cyclic cores can still
leave a gap.

Peeling, tree messages and reconstruction are linear given adjacency
and core-cell ownership. The implementation finds vertical neighbors
and core tile row starts by binary searches, using O(N log(N+1))
work and O(N) space outside the certificate and strip builders.
Memory also includes the input cells. The transfer allowance is
unchanged. The opt-in `JointGoal.peel` path runs only after an
over-budget transfer with a strictly positive gap.

### Independent verification and follow-up protocol

For each of the four existing cost schedules check all 11,506 connected
nonempty four-by-four shapes. Independently delete all current leaves
at once with bit masks. There are 3,568 trees, 382 shapes with no
removals and 7,556 with both core and removed cells. For every shape
with removals, compute two conditioned optima using exhaustive
first-cell rectangle removal. Each removed rectangle must intersect
the core in either no cells or precisely one whole prescribed core
tile. This oracle gives no directions to the fringe cells. Compare
the lesser conditional cost, the reconstructed disjoint occupied mask
and an independent internal-adjacency price with the tree solver.
Also check the relaxed lower bound against the unrestricted optimum.
A separate 40 by 40 weighted grid with no padding exercises all three
routing modes after reopen. It reaches 987, the geometric certificate,
without using any transfer units.

Keep the exact demand, budget, process ceiling, six synthetic shapes
and two real training inputs from the previous experiment. Add one
image per graph with peeling enabled and the same 65,536 cache cells.
Check both prior ledgers by hash. Require identical transfer and cache
work, the same geometric certificate, no lower bound decrease, and
no objective increase. Include a 1,600-row synthetic trial. This is
a structural experiment with one worker. It has no timing selector.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/tilings.rs -o "$OUT/tilings"
python3 -B study/tilings.py "$OUT/small-fringe.jsonl" --exe "$OUT/tilings" --n 1600 --controls results/rect/small.jsonl --pair results/rect/small-joint.jsonl
python3 -B study/tilings.py "$OUT/fringe.jsonl" --exe "$OUT/tilings" --sources "$SOURCE" --controls results/rect/structural.jsonl --pair results/rect/joint.jsonl
python3 -B study/tilings.py "$OUT/fringe.jsonl" --controls results/rect/structural.jsonl --pair results/rect/joint.jsonl
```

## Grouping consecutive equal-width spans without changing incidence

The one-exception counterexample charges an entire receiver catalog
for a single length-two span. A different representation can remove
that cost while preserving the exact incidence and query operators.
Both subject heads and PO receiver heads have the same structure.
Each has an interval, sorted first by its starting rank, then by
decreasing end rank. On either axis, group a maximal sequence of
equal-length logical intervals where each ends exactly at the start
of its successor. The group record stores their union. Separate head
boundaries identify the represented logical IDs. Only directory
records are grouped. Every logical head retains its own incidence list.

```mermaid
flowchart LR
  subgraph Before
    P[Start and length per logical head] --> A[One navigation record per head]
    A --> I[Incidence permutation]
    P --> S[Position-based byte accounting]
  end
  subgraph After
    M[Union interval per equal-width sequence] --> D[Group navigation]
    Q[Logical head boundaries] --> T[Translate one matching piece]
    D --> T
    R[Optional group-start rank] --> T
    T --> Z[Same incidence permutation]
    M --> B[Ordered columns with byte roles]
    Q --> B
    R --> B
    Z --> B
    B --> W[Shared writer and size computation]
  end
```

### Operations and proof

Let the group interval be [a,b) and its logical head interval [i,j).
Set d = (b−a)/(j−i), a positive integer. The logical head i+k
owns [a+kd, a+(k+1)d). At any rank r inside the group exactly one
logical head matches, namely i + floor((r−a)/d). Thus projecting each
matching group preserves **every** head and multiplicity including
coincident groups and overlaps. The underlying ordered pairs, ranges
and control flow for intersections, weighted counts and positive
reachability remain the same at the logical level.

Group starts retain increasing order with ties. At a common start
the group with the smaller physical end can now be first. Keep the
existing crossing-aware interval search even for these ties. A
previously nested logical catalog can require that search after
grouping. The reverse implication needed by the stack aggregate
is safe. If a later group overlaps an earlier one, its start is
at or beyond the start of the earlier group's **last** logical
piece by original sort order. If the groups nest, the later group
lies wholly within that last piece. A grouped catalog accepted as
stack-navigable cannot hide a logical crossing. A nonoverlapping
group catalog likewise certifies nonoverlapping logical intervals.

For a window, first report the logical pieces covering its left
endpoint. Enumerate all later logical starts before the right
endpoint. Among groups starting no later than the left endpoint
only the last of those groups can still contain such a later start,
again by logical order. Start there, computing the first eligible
piece by division. Clip the output to the window. This covers
intervals beginning within a long group even when the group starts
well before the query.

Let H be logical head count and G physical group count. Both variants
store G+1 strictly increasing logical boundaries, encoded after
subtracting the position, with residuals in [0,H−G]. `Search` finds
the owner by a predecessor search in O(log(G+1)) inspected words.
`Rank` additionally marks the first logical ID of each group in a
bit vector. A packed prefix population per 64-bit word and the
population through the target bit give the owning group in constant
time. This uses the established [bitvector rank technique](https://users.dcc.uchile.cl/~gnavarro/ps/wea05.pdf).
The two positions delimiting a group then need constant work. Point
queries in physical-rank space use the existing parent links or
subtree maximum search over G records, followed by constant work per
match. Explicit reconstruction of the H ungrouped records is unnecessary.

### Construction and wire

Form groups in one scan with O(G) stored records. Rebuild navigation
on the groups, including the existing fallback when an end crosses
a previous interval. The rank variant also visits H/64 words rounded
up. The prototype folds an existing index in memory, temporarily
retaining its old directory. The opt-in
`Relation::fold_spans(SpanIndex::Search)` or `SpanIndex::Rank`
keeps a group catalog only if its full serialized cost with navigation
and framing is **strictly smaller** on that axis. Otherwise retain
the original catalog. An implicit all-singleton catalog stays implicit.
An already grouped axis is left unchanged. CLI layout names accept
an optional `-search` or `-rank` suffix after routing.

In the eight-byte relation header, zero-based bytes five and six
select the subject and receiver directories independently. ASCII 0
keeps the previous layout, 1 appends the boundary column and 2 appends
that column, packed marks and prefix populations. These extensions
come after all existing columns, subject first. The old start,
length and link columns now contain group records on active axes.
Old readers requiring two zeros reject extensions. Existing images
remain accepted. The writer emits the previous bytes by default.
Neither the production format nor its APIs change.

Validation checks increasing canonical boundaries from zero to H,
a strict count reduction, exact rank columns when present, positive
piece width, divisibility and domain coverage. Logical order follows
by checking the last piece of each group against the first of the next.
Consecutive mergeable groups are rejected. Navigation is verified
on the group records before checking the logical incidence lists.
No marks or directory entries are reconstructed for subsequent
queries. Rank validation rebuilds a temporary reference bit vector.

A structure check identified external knowledge of three span fields
when accounting relied on serialized position. The span and incidence
modules now register their own ordered columns with byte roles. The
same registration drives serialization and all size totals. Group
offsets, marks and prefix populations count as navigation. Every
additional column contributes its own 17-byte framing charge. No
baseline exceptions were added.

**Revisiting the counterexample.** With D = 2ᵏ labels and one
exceptional merge, the receiver groups cover [0,2) and [2,D), with
logical boundaries 0, 1, D−1. For 10 ≤ k ≤ 21 the start, length
and boundary columns each need one data word. The disjoint group
links need none. The receiver extension including the four headers
costs 92 bytes independently of D in this range. The search image
costs 329 + 3Dk/8 versus 237 + (3Dk+D)/8 for the ungrouped run
control. The grouped difference is 92 − D/8. At D = 65,536 the
original 131,123-byte increase becomes an 8,100-byte reduction.
Tests check serialized sizes, reopen and scans at k = 10, 12 and 16.

### Verification and fixed structural study

Enumerate all subsets of the 15 intervals on five ranks in logical
order. Of 32,768 catalogs, 30,649 cover every rank and 11,839 admit
grouping. Evaluate both grouping methods on these candidate catalogs
even if tiny headers would cause rejection. In 488 cases the grouped
catalog requires crossing search despite a nested logical catalog.
Check each logical interval, point, certified unique result, early
termination and clipped window against independent enumeration.
Separate malformed cases exercise invalid widths, order, duplicated
logical spans, framing and index data. Reopen a relation with both
axes folded under all three incidence routes and verify six full
orders, prefix probes, mixed-order intersection, bag-preserving
witness counts and positive reachability. On the two structural
training dumps, the unchanged default, reverse run and reverse minimum
images were also compared byte by byte with the earlier frozen writer.

Keep the same six synthetic shapes, two structural training inputs
and previous fixed-price controls. Under reverse routing, build
the ordinary run and exact minimum-count layouts, each ungrouped
and with each of the two opt-in methods. Use one process per image
on a shared machine with a 2 GiB ceiling. Keep every result, including
when no axis accepts grouping. Check the old minimum image size and
query counters against the hashed earlier ledger. Verify six complete
scans by independent sorting after reopening. Probe all active
keys with the earlier demand weights. Check the two-arm witness
count for the first SPO predicate against the sum of squared degrees.
For each of six orders take 1,024 row positions spaced by integer
floor, seek the two-field prefix with its actual last ID and repeat
with last ID plus one when representable. Check the sorted successor
or exact absence. Metered inspections count repeated accesses and
exclude validation. Peak RSS includes construction, open and checking.
There is no elapsed-time objective.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/tilings.rs -o "$OUT/tilings"
python3 -B study/tilings.py "$OUT/small-spans.jsonl" --exe "$OUT/tilings" --spans --controls results/rect/small.jsonl --n 1600
python3 -B study/tilings.py "$OUT/spans.jsonl" --exe "$OUT/tilings" --spans --controls results/rect/structural.jsonl --sources "$SOURCE"
python3 -B study/tilings.py "$OUT/spans.jsonl" --spans --controls results/rect/structural.jsonl
```

## Periodic owners in original subject order

Swapping the two coordinates of the 250 × 250 subject grid destroyed
almost all shared runs in the stripe control. Reordering subjects globally
would restore one alignment while disrupting other predicates and
requiring external-order navigation. This extension changes which sets
can own one label. Subject IDs and all six output orders remain fixed.

**Before**

```text
subject dictionary → physical ranks → contiguous run heads → (P,O)
```

**After**

```text
                    ┌── ordinary heads ──┐
physical ranks ─────┼── residue heads ───┼── one incidence per run → (P,O)
                    └── suffix heads ────┘
                        optional splice

one positive source → one hub → active views → owners → receiving classes
                                      ↑                      │
                                      └── equal term IDs ────┘
```

[Makris and Plegas](https://www.scitepress.org/PublishedPapers/2013/43654/43654.pdf)
already exploit arithmetic progressions in inverted postings.
[Ullah and Pothen](https://arxiv.org/abs/2604.28096) describe graph
traversal directly over clique covers. This experiment concerns the
restricted choice of one global step across directed RDF postings,
joint optimization of a contiguous cut per label and exact execution
on the resulting shared rank intervals. No priority claim is attached
to progression coding, incidence graphs or compressed traversal.

### Allowed owners and their order

Let S be the number of distinct subjects. Fix one integer d with
2 ≤ d < S. The first S virtual addresses are ordinary subject ranks.
The next S addresses order ranks by residue modulo d, then by original
rank. Writing r = s mod d, the address of rank s in this view is

```text
S + r floor(S/d) + min(r, S mod d) + floor(s/d).
```

The first S mod d buckets are one larger than the others, giving
constant-time inversion by splitting at the end of these buckets.
A run in this view lies wholly within a single bucket. For a label
(P,O), the whole-posting variant chooses ordinary runs or this
periodic view for every owner, all of one residue. The splice variant
may take an ordinary prefix, a periodic middle of one residue and
an ordinary suffix. The suffix uses addresses [2S,3S), mapping rank
s to 2S+s. These are coordinate formulas. The single subject column
is stored once. Empty pieces are allowed.

Each piece breaks into maximal runs. Intern identical virtual spans
across labels, irrespective of predicate. A run's *physical hull*
goes from its first to its last physical subject rank inclusive.
Since a label's pieces are consecutive subsequences in rank order,
their hulls are disjoint and strictly ordered, including at both
seams. This gives ordered enumeration with no interleaving between
pieces of one posting. Conversely a valid head in a residue bucket
decodes one arithmetic progression. Disjoint hulls per label
exclude duplicate triples. Cover every physical subject at least
once, permitting holes in each virtual view.

### Exact selection of the step and cuts

The objective counts incidences, one per posting run. It ignores
encoded widths, navigation, query work and sharing of distinct heads.
For one sorted posting write gᵢ for its successive positive rank gaps.
Ordinary runs save one occurrence per unit gap. Whole-posting savings
require all gaps divisible by d and at least one gap equal to d.
Consequently the **only** possible beneficial d is the minimum gap
and the saving is its frequency. Reject unit minima and singletons.

For a splice, the interior gaps must be divisible by d. Its net
saving is the number of interior d gaps less the number of unit gaps
at the two outer seams. Fix a maximal block of d-divisible gaps.
Trim nonmatching multiples at either end. This cannot lose a matched
gap or expose a unit gap at a trimmed boundary. Extending the retained
piece to the first and last exact d gap of the block gains at least one
match on each changed side and can forfeit at most one unit seam on
that side. Hence the span from first to last match gives a weakly
optimal offer for this block. Only positive offers need consideration.

One scan finds those offers over **all** d. Keep open blocks that have
seen an exact gap, in order of first match. When gap g arrives, close
an open d if d does not divide g. Surviving earlier steps divide every
later step because each later step was itself a gap. Thus the open
steps form a strict divisibility chain. Invalid steps are a suffix
and are popped and priced once. If g > 1, either extend the equal
top step or push g. Flush at posting end. Save only the largest
offer per posting and step, then add these values across postings.
Distinct labels have independent cuts at fixed d. Maximizing the sum,
breaking ties by smaller step, therefore **minimizes incidences over
the stated family**. A second pass recovers one maximizing cut per
label. A forced step accepts only its own positive offers.

After sorting N deduplicated label-rank pairs, selection takes
O(N+S) time. Each gap causes at most one push and one eventual pop.
There are O(log S) live blocks, and O(S) score arrays with touched
indices reset only for observed offers. Construction also retains
the pairs, sorts emitted incidences and builds the usual dictionaries
and routing. Its current O(N log N) in-memory implementation does
not accept the streamed builder. One shared step limits expressivity.
For m labels choose m distinct steps dⱼ ≥ 2 and owners
0, dⱼ, …, (m−1)dⱼ. Add a universal label to fix the subject domain.
The best shared step needs m(m−1)+2 occurrences. Allowing independent
steps would need m+1, at the cost of additional step and lookup metadata.

### Access, count and closure

A subject point lookup probes two views, or three with a suffix.
A head unique in one view need not be the only answer. Sorted merge
uses the actual physical rank increment of each stream. Clipping a
posting to a window rounds up to its first valid rank. A nonempty
hull overlap can still contain no hits. Intersect two ordinary runs
normally, clip a periodic run against an ordinary one, or reject
incompatible residues when both are periodic. Each pair of current
runs needs O(1) arithmetic in addition to head access. Advancing the
earlier hull end loses no matches. A count visits at most the sum
of both posting lengths in runs, with no expanded subject stream.

For two independent witness arms, sweep the physical start and
one-past-last hull events of each contributing head, retiring before
opening at the same rank. Over an event slab of length n let A be the
ordinary active pair of predicate degrees and Bᵣ the periodic active
pair in residue r. At rank s the contribution is
(A₁+B₁ᵣ)(A₂+B₂ᵣ), with r = s mod d. Let Φ sum over those n ranks.
The exact slab total is

```text
n A₁ A₂ + A₁ Φ(B₂) + A₂ Φ(B₁) + Φ(B₁ B₂).
```

A Fenwick tree over occupied residues maintains the three moments
(B₁,B₂,B₁B₂). Each sum uses floor(n/d) full cycles and a possible
cyclic tail, at most two residue ranges. Sorting and evaluating H
heads takes O(H log(H+1)) time and O(H) scratch in addition to local
degree lookups. Every term is nonnegative and the answer is bounded
by N² for the u64 triple count, fitting u128. Higher arities use
checked products while visiting physical subjects. No two-arm
complexity bound is claimed for them.

In the positive-path projection, each receiving class now links to
every valid subject view of each equal object ID. Every weighted
source occurrence gets **one** hub with outgoing edges to its views.
Separate weighted starts per view could count the same reached
target repeatedly. Hubs have no incoming edges. A path from a hub
to a receiving class must take a real labeled step. Conversely every
original edge is reachable through one of the available views.
Contraction into strongly connected components and Boolean mask
propagation therefore preserve positive reachability and endpoint
multiplicity. With L views, Tₚ predicate terminals and M source
occurrences, the capture admission bound grows by 16(L−1)Tₚ + 24M
bytes for bridges and hubs. The solver also charges its resulting
vertices, edges and masks. Setup may grow even if incidences shrink.

### Wire, checks and fixed protocol

`stride` and `splice` select a shared step, or use `stride:17`
and `splice:17` to require that step. Routing and folding suffixes
remain available. No gain preserves the ordinary runs image. Otherwise
header byte four becomes ASCII P or Q and the extra little-endian u64
step after the triple count costs eight navigation bytes. Both variants
use implicit singleton receivers. The reader validates the allowed
domain and lane count, each head's bucket, the coverage of all physical
subjects and the ordered physical hulls of each posting. A sweep over
increasing span starts marks each covered virtual address at most once.
This adds O(LS+H) operations plus catalog lookup and O(S) temporary
space at open. The ordinary reader retains its previous coverage check.

Compare both exact selectors with ordinary runs, always reverse routing
without optional folding. The synthetic inputs have 16 outgoing labels
per subject. Keep cluster, stripe, random and shift from the earlier
driver. In four additional controls let m = N/16 and d = √m. Give
subject s and slot j predicate 1+floor(j/4) and object 16b+j.
Pure uses b = s mod d. Mix uses floor(s/d) for even j and s mod d
for odd j. Poly uses s mod (d+j). Scar uses the pure assignment in
the first fourteen slots except for the first and last d subjects
where the residue advances by one modulo d. Its final two slots
have private objects with b = s+m. Use N = 1,600 and N = 1,000,000,
adding both structural training inputs to the larger comparison.

Keep one worker, 2 GiB process cap and all failures. Check six sorted
orders, the same seek procedure as for folded directories, weighted
visits of all subjects and labels and repeated-arm counts. Also take
the first and last SPO predicates for a mixed two-arm count, comparing
to direct degree products. Sample 1,024 equally spaced SPO positions
by integer floor. Intersect each label with the following label of the
same subject, or itself at a subject boundary. Verify each answer
against independently sorted physical POS rows. For the first predicate
choose 16 equally spaced edges, repeat the first, weight the two ends
cyclically from one to three and one to five respectively, and take
the Cartesian product filtered by positive reachability. Compare to
a fresh physical walk per source. Preserve refusals under the 256 MiB
solver budget. Report image charges, metered logical work and process
peak including the oracles. No elapsed-time selection or claim.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/tilings.rs -o "$OUT/tilings"
python3 -B study/tilings.py "$OUT/small-periodic.jsonl" --exe "$OUT/tilings" --periodic --n 1600
python3 -B study/tilings.py "$OUT/periodic.jsonl" --exe "$OUT/tilings" --periodic --sources "$SOURCE"
python3 -B study/tilings.py "$OUT/periodic.jsonl" --periodic
```

## Ordered witnesses without a prebuilt path graph

The periodic study reduced graph size on regular inputs while increasing
setup on both real training inputs. The following optional search works
on the grammar itself and pays for only the explored head transitions.
It applies equally to ordinary, periodic and rectangular images. There
are no extra persistent columns.

**Before**

```text
all p incidences → query graph and transpose → SCCs → mask propagation → count
```

**After**

```text
sorted source demands → equal covering heads → queue of reached heads
                                                    ↑       │
                              first equal-ID bridge ┘       │
                                                            ↓
sorted target demands → equal owner heads → target classes by head
                                                            ↓
                         ordered positive rectangles with predecessor links
```

[Fan, Li, Wang and Wu](https://doi.org/10.1145/2213836.2213855)
study reachability-preserving compression and equivalence.
[Ullah and Pothen](https://arxiv.org/abs/2604.28096) also give
cover-based graph searches. The question here is whether an existing
directed, labeled grammar can supply deterministic concrete shortest
paths in *ordered rectangles of demand occurrences* while preserving
the bag count, including nonempty returns. No priority is claimed
for breadth-first search or structural equality of vertices.

### Exact semantics and constructive witness

Fix a predicate p. A subject head h has physical owners Uₕ and local
object set Vₕ, restricting its labels to p. The p edges form a disjoint
union of products Uₕ × Vₕ. A rectangle receiver can contribute a
whole interval to Vₕ. A periodic Uₕ is an arithmetic progression.
Define the signatures

```text
A(s) = { h | s ∈ Uₕ and Vₕ is nonempty }
B(o) = { h | o ∈ Vₕ }.
```

A(s) determines the entire outgoing p neighborhood and B(o) the
incoming p neighborhood. These are sufficient, possibly finer,
classes. Missing endpoints have empty signatures. Filter out zero
weights, sort each side by (ID, weight), keep repeats and coalesce
maximal adjacent equal signatures. Adjacent here means consecutive
in the sorted demand, even if unrelated IDs intervene in the graph.

A directed transition h → k exists exactly when Vₕ and Uₖ share a
term x. Store x when this transition first discovers k. Start all
h in A(s) at depth zero, ordered by head number. Search with a FIFO
queue, visiting each head at most once for this source class. Mark a
target class as soon as a head in its B(o) is discovered. Its owner
list is obtained through the active receiver groups of (p,o).
An inverted list of requested classes per head avoids searching all
targets at every visit. Empty target signatures can be ruled out
immediately. Other negatives require exhaustion. Early termination
after hitting all nonempty target signatures is safe.

**Lemma.** The shortest positive p distance from s to o is one plus
the minimum number of transitions from A(s) to B(o), or infinity
if none exist. A path of k ≥ 1 triples chooses an owning head per edge.
Every intermediate term supplies the required transition. Conversely
a chain of heads determines a concrete path by concatenating its
bridge terms between s and o. Each edge belongs to the associated
head product. A depth-zero hit is a real one-edge path. A repeated
endpoint on the diagonal needs a positive return, even when its two
roles have the same ID. Substitution of any source and target in the
corresponding two classes leaves the same head chain valid and the
minimum length unchanged. Therefore one FIFO discovery proves **every
pair in the rectangle with the same shortest interior chain**.

Sum the products of the two class masses once per hit with checked
u128 arithmetic. Each class mass fits u128 from u64 weights and a
slice length representable in usize on a 64-bit target. Occurrence
multiplicities add even when the physical RDF triples are distinct.
The contract is two independent weighted lists and one positive
predicate. Zero-length paths, paths over a union of predicates,
correlated input bags and arbitrary SPARQL evaluation are outside it.
In particular this search makes no assumption about the active domain
for a zero-length path.

### Deterministic traversal and interval jumps

Within a head, examine local (p,o) labels in ascending o. At a bridge
ID enumerate covering heads in reader order. A literal control visits
each candidate object until completion. The second mode can jump to
the next possible change of subject coverage. Let x be the current
object ID. If no subject has this ID, seek the next subject ID or stop.
Otherwise for an ordinary image let i be x's physical rank, and take b
to be the least of the first head start strictly greater than i, the
ends of the heads covering i and the end of the subject domain.
Every subject rank in [i,b) has exactly the same covering heads, since
none can start or end in its interior. After examining x, skip directly
to the first local object at least the subject ID at rank b. For
periodic images use b = i+1. Absence gaps can still be skipped.
All intervening objects either lack the subject role or lead only to
already discovered heads. Thus the jump preserves the entire FIFO
discovery sequence and concrete first bridges, including ties. This
assumes one fixed image and reader order. Different layouts can choose
different shortest paths.

When the last requested target is discovered, its concrete witness
needs no further expansion. This matters for dense direct queries.
With one complete rectangle and any nonempty valid demands, the first
head proves a single result cell and zero candidate bridges are read.
A negative control has 0 pointing to IDs 1 through 256, each pointing
to 500, which points to 501, plus the separate edge 777 → 778.
Demanding 778 from 0 forces exhaustion. One bridge in [1,257) suffices
for the entire range on both tested rectangular layouts. The proof
for 501 reuses the chain prefix retained for 500.

### Output and resource limits

A structure check exposed a cycle between the search and relation,
then a leak of eight raw columns into query logic. The relation now
owns predicate windows, signature lookups and bridge traversal.
The frontier receives a transition callback, with no relation handle.
Allocation accounting belongs to the budget object, including lazy
page creation. No structure exceptions were added.

```text
before   relation ↔ search mode → evaluator → queue → navigator → raw columns
after    search mode → evaluator → queue → transition callback
                         │                      │
                         └── signatures ────────┴── relation → raw columns
```

The Rust entry point `Advance::Certified.solve` returns a checked
`Proof` or an explicit budget or overflow error with no partial result.
`Advance::Every.solve` forces the literal control.
`Proof::sources` and `targets` are the sorted positive occurrences.
`witnesses` reports source and target index ranges in class order,
the final head ID and access to an interior chain. Every predecessor
on a retained path is saved at most once per source class. Its path
can be appended to a caller's vector for any pair of occurrence
indices in the rectangle. Out-of-range indices leave the vector alone.

Expanding one rectangle at a time can break lexicographic order across
target blocks for the same source class. `visit_pairs` instead replays
a whole equal-source strip for each of its source occurrences, then
visits target indices in ascending order. This emits ordered indices
with no row sort and supports immediate early stop. Pair weights remain
in the endpoint arrays. A grammar transition is a different unit of
work from a raw neighbor action. No competitive ratio for ordered raw
prefix traversal is inherited.

Let M count input occurrences, D distinct demanded IDs across the
two roles, J the total size of their signatures before coalescing,
B the number of class-head pairs on the target side and H the
number of subject heads. Sort the demands in O(M log(M+1)), with
O(D) point lookups plus coverage, predicate checks and O(J log(H+1))
time to order the collected signatures. Sort B target memberships in
O(B log(B+1)). Each source class costs one search. In each, a head
enters the queue at most once. Its target lookup uses O(log(B+1))
plus the matching list length. Each examined bridge pays for a local
label seek, a subject dictionary search, applicable head visits and
possible interval-end and next-start probes. The latter can require
O(log(H+1)) span lookups. Report all nominal index inspections.
Sorting k discovered cells adds O(k log(k+1)) per source class.

With N triples, the distinct p labels contributed across expanded heads
sum to at most N per search. Enumerating all successor head choices
can still cost much more. For one middle ID shared between r different
predecessor heads and r successor heads, up to r² transitions can be
offered. In fact let r = m². Give the seed edges to r separated
owners of one common object y. Put one off-predicate subject between
successive owners, including one final separator, so all r owners of
y require different singleton heads. Give y the r distinct overlapping
heads [y−a,y+b] for 0 ≤ a,b < m using consecutive subjects, each head
owning one private object with no subject role. Add one isolated edge
to the only demanded target. The input has m³+3r+1 triples. The
negative query schedules 2r+1 heads and offers r²+r transitions, growing
as Θ(N^(4/3)). Tests check these exact counts for m = 2, 3, 6 and 8.
Repeating this search for many distinct source classes can lose to
global condensation and shared masks. Neither cell count nor
the size of the proof is bounded by the scalar count's storage.

The visited directory has one pointer per 256 logical heads, allocating
pages of epochs only on demand. Allocation admission sums all requested
element capacities including obsolete growth buffers, transient
signatures, queue, proof and visited pages. The deliberately conservative
bound excludes allocator internals, stack, the index, input and
caller-owned path buffers. Query counters count appended positions,
including repeated queue use, and charge temporary sorts. They exclude
subsequent caller-requested path expansion. Process RSS in the study
includes the independent oracle and both concurrent returned proofs.

### Checks and fixed study

Check all 512 directed graphs on three nodes, including zero and the
largest u64. Use duplicated triples, off-predicate edges, repeated and
missing IDs, cycles and zero weights. On runs with reverse routing,
minimum with forward routing and spliced mirrored images, verify
each concrete edge and shortest length for every returned occurrence
pair, using independent physical breadth-first search. Check exact
negative coverage, ordered replay and early termination. Additional
tests include folded, nested and crossing covers, all three routing
modes, arithmetic overflow, insufficient budgets and exact-bound
retries. Compare literal and jumping paths including the final head.

Replay the exact earlier small and structural periodic manifests,
including all previous cases and both training inputs. Rebuild and
open the image before execution. Compare counts, physical image sizes,
row counts, stride, predicate size and limits against the frozen ledger.
Keep both traversal results and all refusals. Use fresh raw BFS on SPO
for each source, checking every path and shortest distance, even in
rectangles with duplicate weighted occurrences. Count and mask work
from the earlier SCC study excludes witness creation. Its comparison
with this stronger output is a comparison of whole strategies.
Use one worker with a 2 GiB peak ceiling and no elapsed-time selection.
A separate saved-image invocation accepts an existing reverse runs
file and its exact SPO dump, hashing both and recording all charges
without attributing a new ingestion measurement to it.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings main.rs -o "$OUT/grammar"
"$OUT/grammar" proof "$IMAGE" "$P" "$LEFT" "$RIGHT"
rustc +1.100.0 --edition=2021 -O -D warnings study/fixtures/witness.rs -o "$OUT/witness"
python3 -B study/fixtures/witness.py "$OUT/small-proof.jsonl" --exe "$OUT/witness" --baseline results/spans/small-periodic.jsonl
python3 -B study/fixtures/witness.py "$OUT/proof.jsonl" --exe "$OUT/witness" --baseline results/spans/periodic.jsonl --sources "$SOURCE"
python3 -B study/fixtures/witness.py "$OUT/proof-large.jsonl" --exe "$OUT/witness" --image "$RUNS" --rows "$INPUT"
```

## Retiring repeated terminals across head intervals

The first ordered trial had two distinct failure modes. A single
bridge could trigger a superlinear number of candidate transitions.
Many source classes could also re-read the same head links. Retain
the ordered witness contract and factor the transition through its
actual (p,o) terminal. This is a query-local structure with no new
image bytes or persistent closure table.

**Before**

```text
each expanded head → each label → object lookup → each covering head
```

**After**

```text
distinct expanded head → coalesced terminal intervals ──┐
                                                        ↓
FIFO source search → next unprocessed terminal in this epoch
                                                        ↓
distinct terminal → cached bridge term and ordered successor heads
```

On first expansion, capture the head's disjoint receiver spans clipped
to p. Coalesce touching spans. In ascending order, find the next
unprocessed terminal in each interval. On first demand for that
terminal anywhere in the query, store its object ID and ordered
covering heads. Empty successor sets are valid. Search-specific
state comprises the FIFO queue, visited heads and a terminal epoch.
A terminal processed in the current epoch points to a larger rank,
initially its successor. Every rank in the skipped interval has already
been processed. Following pointers and compressing traversed paths
preserves this invariant. A different epoch treats every old entry
as unprocessed while retaining the graph facts.

**Correctness and work.** In each source search, the first encounter
of a terminal offers all its successors in the literal sequence.
Every later encounter would only offer visited heads. If an encounter
stops early, all required nonempty target classes are already proved
or the query has failed. The next source class starts a new epoch.
Induction gives exactly the original queue and predecessor choices.
The cached list is completed before emission, so early termination
does not truncate a later source's successor list. The resulting
rectangles and paths retain their original order.

For N triples let Tₚ count distinct terminals of p, Cₚ the number
of grammar incidences intersecting p, and L the number of source
classes. The cache stores at most Cₚ outgoing intervals before
coalescing. Each terminal is looked up at most once for the query.
Each cached pair (object x, covering head h) can be charged to a
distinct triple by choosing the first label of h with subject x.
This injection uses disjointness of the head products, including
labels outside p. Thus **at most N successor IDs are cached and at
most N transitions are offered per source search**. At most LTₚ
terminal expansions are needed. Scanning the head intervals costs
at most LCₚ interval visits plus the successful terminal visits and
the measured successor pointer walks. Each pointer walk has at most
one additional pass for path compression. No constant-time assumption
about successor search is needed. Input signature lookups, proof
retention and endpoint arithmetic are still charged separately.

The query pays two additional page directories and 256-entry pages
on demand. It caches intervals and ordered lists in flat arrays.
The successor bound permits a linear-size expansion in a dense graph
with a small grammar. The shared mode can exceed an admission limit
that admits literal traversal. All costs and refusals are retained.

**Two controls.** The m = 8 common-bridge construction now offers
128 transitions versus 4,160. Tests check 2r versus r²+r throughout
the family. On a separate two-source negative query, 40 repeated
heads share a block of 600 labels. Later encounters skip 24,000
candidates while the second source still visits the necessary
terminals. Conversely a head owning n isolated labels interleaved
with those of another head can reach a target via its first label.
With n = 128 and 4,096 the shared mode captures all n intervals,
and needs more memory and index reads than the literal mode despite
the same one candidate probe.

**Fixed comparison.** Force `Advance::Shared` or the CLI `shared`.
Repeat every ordered trial on unchanged inputs with identical
budgets. Run the literal control and shared query in each process.
Verify the old control counters against the earlier hashed ledgers,
check independent shortest paths and require equal successful
rectangles, terminal heads and concrete chains. A saved image run
records SHA-256 of both the raw SPO and image. The
[registry](../bench/vldb/unified/radical/results/spans/registry/README.md)
additionally gives ordered endpoint lists and an independent reverse
distance matrix. The earlier proof and the new shared trial include
a separate physical forward oracle in each process.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/fixtures/witness.rs -o "$OUT/witness"
python3 -B study/fixtures/witness.py "$OUT/small-shared.jsonl" --exe "$OUT/witness" --baseline results/spans/small-periodic.jsonl --shared results/spans/small-proof.jsonl
python3 -B study/fixtures/witness.py "$OUT/shared.jsonl" --exe "$OUT/witness" --baseline results/spans/periodic.jsonl --shared results/spans/proof.jsonl --sources "$SOURCE"
python3 -B study/fixtures/witness.py "$OUT/shared-large.jsonl" --exe "$OUT/witness" --image "$RUNS" --rows "$INPUT" --shared results/spans/proof-large.jsonl
```

## A bounded crossing between head and posting slots

The stitched builder spills a token exactly once but the predecessor
samples for a global permutation can still send one lookup to sixteen
unrelated pages. The next control confines each cycle to a single
square-root block. It also makes the formerly direct direction pay for
one inverse and for crossing between blocks. We measure both directions.

**Before**

```text
posting j → one permutation → local i → head predecessor
local i → global cycle inversion → posting j → label predecessor
```

**After**

```text
one sorted token merge with final local positions
   ├── row residuals and separators, appended in posting order
   └── column residuals and separators, stable scatter by row
local i → invert one row block → cell and ordinal → one column residual → j
post  j → invert one column block → cell and ordinal → one row residual → i
```

[Bose, He, Maheshwari and Morin](https://patmorin.me/publications/ds/succortho-submitted.pdf)
develop succinct range search in rank space. The inverse cycles above
use [Munro et al.](https://arxiv.org/abs/1108.1983). Grid coordinates,
stable counting sort, unary partitions and cycle samples are established
tools. The question is whether the order already present at the grammar
merge can support bounded inversion without a second token sort. This
implementation makes no claim of a new range search bound.

**Invariant and construction.** For C slots set B to the smallest power
of two at least max(64,√C), and f = ⌈C/B⌉. A token connecting local i
to posting j belongs to cell (r,c) = (⌊i/B⌋,⌊j/B⌋). Let m(r,c) be the
cell population. Row r stores residues i mod B ordered by increasing j.
Column c stores residues j mod B ordered by (r,j). Each block is a
permutation of its local offsets, including the ragged final block.
In both traversals the kth occupant of any cell is the same token.

As the final merge emits j in order, append the residue of i to its row.
Accumulate the current column's row numbers and f counts. At its end
make one stable counting-sort scatter of posting offsets into the column.
Emit a separator after each cell in each orientation. Empty cells receive
separators too. Placement takes O(C+f²) time, at most B pending row IDs
and O(f) counters in addition to the stored columns. Build the inverse
shortcuts one block at a time. Their output vectors can grow during
assembly. This bound excludes those vectors, the rest of the image,
subject catalog, provisional heads, seam patches and merge buffers.
No second external sort or new temporary file is used. The ordinary
reverse path now packs the merge's permutation directly. It retains
the same wire bytes as the earlier raw-vector path.

**Transfer proof.** Write a cell as m zeros then one. Concatenate the
cells in row order for the first directory and column order for the
second. Select indices and positions are zero based. To find j from i,
invert the row block of i with the previous cycle algorithm to get
absolute token ordinal u. Its zero has exactly select₀(u)−u preceding
ones. Removing rf leaves its column c. The first token ordinal of cell c
in row r is rB if c=0 and select₁(k)−k for k=rf+c−1 otherwise. Subtract
this base from u, add the analogous base in column c at row r, and
read the posting residue at that position. Adding cB recovers j by
the shared occurrence order. Exchanging rows and columns proves the
reverse map. Existing predecessor, interval and multiplicity arguments
therefore apply unchanged.

Each select binary searches exclusive one counts at 512-bit boundaries
intersecting one block, then scans up to eight words and performs a
six-step selection within the word. A crossing needs at most three
selects, one inverse taking at most sixteen residual loads, and one
final residual load. The inversion's residual, mask and rank addresses
stay within the source block's sections of those arrays. The destination
residue, separator lookups, predecessor samples and group predecessor
search add their own accesses. Bounded cycle scope alone cannot prove
fewer cache misses. Opening recomputes each local permutation's cycle
samples. It also checks both sets of separator counts and padding, all
row totals and each transposed separator position with f column cursors.
A matrix with the right margins can still fail this last check.

**Space.** The final version character is 7 for laminar grid and 8 for
crossing grid. The original six routing versions retain their meaning.
For d(x) = ⌈log₂ max(1,x)⌉, W=⌈C/64⌉, Z=C+f² and M₁,M₂ the mark
counts, the routing-specific bit lengths are

| Component | Logical bits before separate word rounding |
| --- | ---: |
| Two residual permutations | 2 C d(min(B,C)) |
| Row and column separators | 2 Z |
| Exclusive separator counts | 2 ⌈Z/512⌉ d(f²+1) |
| Block masks and ranks | 2 W (64 + d(C+1)) |
| Marked predecessors | (M₁+M₂)d(B) |

Each column rounds up to complete 64-bit words and adds a 17-byte
header. For a cycle of length l>16 there are ⌈l/16⌉≤2l/17 marks.
Shorter cycles and length 16 have none. Thus each orientation has
at most 2C/17 marks. Both residual arrays count as payload, one
separator array as navigation, the transposed separators as replicas.
All rank samples and masks count as navigation. The predecessor
residues are replicas. Group directories and all other image
components remain charged as before.

**Fixed diagnostic protocol.** Use one worker and cap 65,536 on the
prior eight progression controls, GO terms and citations, and separately
the 10M split-skew SPO with its archived runs-reverse digest. Compare
the original reverse routing and grid routing. Each small or 1M
process builds, writes to memory, reopens and verifies six complete
scans against independently sorted physical rows. The 10M control
uses one separate uninstrumented process per construction, a fresh
scratch file and output, then a measured readback process with one
full SPO scan. Compare its reverse image digest to the archived
monolithic build. Compare both construction counters against the
[independent census](../bench/vldb/unified/radical/study/fixtures/census.md).
Exclude construction time from this shared-machine diagnostic.

Rebuild maximal runs independently by sorting (predicate,object,dense
subject rank). Sort runs by (first rank, descending last rank, label)
to recover local slots, then by (label,head) for postings. Probe the
expected label and head at 512 evenly spaced positions in each order
or all positions for smaller inputs. Independently select 512 evenly
spaced SPO triples and seek each active tail in all six orders. Record
sum, nearest-rank median, p95, p99 and maximum per probe family.

The feature records the same eight-byte base and packed word references
charged by the logical read counter. For each call independently, count
unique aligned 64-byte lines and 4 KiB pages intersecting those words,
including straddles. The wire model starts at an aligned serialized
image offset zero. The live model uses the process addresses of fields
and array words and discards addresses after counting. Inline fields
may reside on the stack. Neither model counts allocation, scratch,
CPU instructions or all object metadata. These are packed-data
footprints, with no claim about actual cache misses, prefetch, faults,
page size of the host, physical I/O or latency. The optional observer
has no place in timing runs.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings --cfg 'feature="footprint"' study/fixtures/locality.rs -o "$OUT/probe"
rustc +1.100.0 --edition=2021 -O -D warnings study/ingest.rs -o "$OUT/ingest"
rustc +1.100.0 --edition=2021 -O -D warnings study/fixtures/census.rs -o "$OUT/census"
python3 -B study/fixtures/locality.py "$OUT/small.jsonl" --exe "$OUT/probe" --baseline results/spans/small-periodic.jsonl --sources "$SOURCE"
python3 -B study/fixtures/locality.py "$OUT/panel.jsonl" --exe "$OUT/probe" --baseline results/spans/periodic.jsonl --sources "$SOURCE"
python3 -B study/fixtures/locality.py "$OUT/large.jsonl" --exe "$OUT/probe" --builder "$OUT/ingest" --census "$OUT/census" --rows "$INPUT" --image "$RUNS"
```

## Migrating a pair of existing ordered scans

A store with native SPO and POS can exchange a second ordered read for
the sort of C token records. The migration accepts two streams of
canonical [S,P,O] records ordered respectively by SPO and POS. Both
may have duplicates. All u64 identifiers remain valid, including 0
and the maximum. This implementation limits each distinct row count
to 2³²−1 and rejects the next distinct record. A nonzero cap controls
the largest ordinary subject neighborhood.

**Before**

```text
SPO → local grammar → provisional slots → C sorted disk records
                           ↓                     ↓
                     boundary patches → external merge → incidence
```

**After**

```text
SPO → adjacent-star merge → starts grouped at expiration
                                      ↓
                          one stack per first rank
                                      ↓
                      sorted heads and local capacities
                                      ↓
POS → consecutive subject ranks → exact head → consume next slot
       └──────────────────────────────────→ packed reverse permutation
```

Counting and ordered scatter have a long history in sparse matrices,
including [Gustavson's permuted
transposition](https://research.ibm.com/publications/two-fast-algorithms-for-sparse-matrices-multiplication-and-permuted-transposition)
and the [CSR-to-CSC conversion studied by Wang et
al.](https://synergy.cs.vt.edu/pubs/papers/wang-transposition-ics16.pdf).
This experiment asks whether the *same grouping of equal owner
intervals* can be recovered independently from the two available RDF
orders. The first pass does not construct or preserve a token list.
It computes the geometry needed to name every token in the second pass.
The final permutation is written in posting order with no scattered
writes to its payload words.

**Owner geometry.** At a transition to subject rank t, merge the sorted
(p,o) labels of the preceding and entering stars. A surviving label
retains its first rank a. Every departing label increments a counter at a.
Record a once on a touched list whenever its counter goes from zero to
one. For each touched a, push one (t,degree,older) record onto the stack
for a and reset the counter. At input end, transition to an empty star.
A subject of degree above the cap closes all old runs and contributes
a single isolated head of the full degree. It retains no active labels.
Only the first cap labels have to be buffered.

Every label starting at a and ending at t contributes to exactly one
counter at the transition to t. The counter gives precisely the number
of labels of interval [a,t). For fixed a the observed t values strictly
increase. Popping in ascending a therefore generates the required
(start, descending end) order without sorting even the expired labels.
Pack starts, lengths and cumulative local capacities on this traversal.
When every length is one the intervals are implicit. Compute parent
deltas or subtree maxima over the packed columns, once to learn the
link width and again to write directly into its packed column. This
saves the full intermediate array of navigation links.

**Incidence proof.** For each (p,o) in POS, map each s to its rank.
Group maximal consecutive ranks, separating any giant on both sides.
The resulting [a,t) intervals are exactly those registered for this
label by the first pass when both inputs are from the same graph.
A table for each first rank narrows the head search to those starting
there. A singleton, if present, is last. Other lengths use binary
search. Let L(h) be the first local ordinal of head h. Upon encountering
the qth run belonging to that head, starting q at zero, emit L(h)+q.
The outer POS key increases, so the local label order of each head
is strictly increasing. Within one label the runs are disjoint and in
increasing first rank. Hence the emitted ordinals equal the original
reverse permutation. Strict per-head capacity checks and a global total
of C prove all slots are used exactly once. The remaining packed
columns and deterministic cycle shortcuts match the stitched raw-SPO
builder, including the giant convention. A bitmap on the C posting
positions marks each first occurrence of a label. With D now known,
enumerating set positions i at rank j emits i−j and appending C−D
completes the standard packed label boundaries.

**Two different graphs.** POS is authoritative. On any accepted input,
every distinct POS record belongs to exactly one emitted interval whose
label is that of the record. Expanding those products gives exactly the
POS set because the rank map is injective, the runs contain no gaps and
every head has exactly its declared number of labels. Decreasing keys,
absent subjects, invalid spans, overfull heads, unmatched totals,
different label extrema, truncated records and I/O failures reject.
Geometry and extrema alone cannot prove equality of SPO and POS. For
example, at two subjects with different singleton labels, exchanging
the two objects preserves all those checks while changing the graph.
A unit test verifies that the result then contains the POS facts. Use
the same immutable source snapshot for both streams. To check equality
independently, `verify-spo` reopens the image and compares the complete
reconstructed SPO stream record by record against the original after
deduplication. Ordered stream equality plus the POS reconstruction
argument proves graph equality. That extra read and traversal are
separate work. If both supplied streams omit the same data, there is
no outside completeness oracle.

**Costs.** The first scan is linear in the input and the number of
heads H. A contiguous subject domain maps by subtraction. Domains
within sixteen IDs per subject use one membership bit per ID in range
and one 32-bit rank counter per word. Wider domains binary search the
packed IDs. The second scan costs at most O(N log(S+1) + N log(G+1)
+ C log(U+1)) with S subjects, G isolated giants and U the largest
number of heads beginning at a rank. Dense lookup removes the first
logarithm. Checking a singleton run directly removes its head search.
Label catalog reversal still merges P object lists in O(D log(P+1)).
Cycle construction, rank tables and link assembly are linear in their
sizes. This avoids external sorting of tokens. Any missing input order
must be produced and its full cost included.

During owner discovery the principal live arrays contain 8S bytes of
IDs, 8S of stack roots and pending counts, 12H of head records and
O(cap) labels and starts. The ID rank accelerator uses at most
12⌈16S/64⌉ bytes plus 4G for giant IDs. During posting emission the
head lookup uses 4(S+1) bytes and 4H cursor bytes. Label boundaries
use 8⌈C/64⌉ bytes until packed. These logical lengths exclude vector
slack, reallocation peaks, the resident output, cycle construction,
the opposite catalog heap and source-reader buffers. No scratch file
is opened by the conversion. The two scans together read 48N raw
bytes for distinct headerless input files. Their storage or the
producer's physical reads are additional to the destination.

**Commands.** From the radical directory, `native` consumes physical
[P,O,S] records and `pair` consumes canonical [S,P,O] records ordered
by POS. Either input alone may be `-` for a pipe. The first file is
always canonical SPO. The two build commands below are alternatives.
Each output path must be new.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings study/ingest.rs -o "$OUT/ingest"
"$OUT/ingest" native file "$SPO" 65536 "$PHYSICAL_POS" "$OUT/native.image"
"$OUT/ingest" pair file "$SPO" 65536 "$CANONICAL_POS" "$OUT/pair.image"
"$OUT/ingest" verify-spo file "$SPO" 65536 unused "$OUT/native.image"
```

**Fixed controls.** Repeat the six synthetic million-row sources, GO
and citations from the earlier ingest ledger, then the split-skew 10M
case from the routing ledger. The local controls have no native POS
reader. In a separate process, `prepare` therefore collects the entire
input, sorts physical [P,O,S] rows in memory and persists 24N bytes.
Record preparation, migration and independent validation peaks separately.
Require image SHA-256 and all disjoint size fields to match the archived
stitched reverse build. Verify all six orders through one million triples
and full streaming SPO equality on the ten-million-row case. No timing
selection or exclusion of failed cases.

```sh
python3 -B study/fixtures/migration.py "$OUT/panel.jsonl" --exe "$OUT/ingest" --sources "$SOURCE"
python3 -B study/fixtures/migration.py "$OUT/large.jsonl" --exe "$OUT/ingest" --large --rows "$SPO"
```

## A single sequential ordinal log from SPO alone

When the initial store lacks POS, each run already ends in a useful
order. Two different structures constrain the sequence of these ends.
For one head all its labels expire on the same transition, and their
prior star was ordered by label. For one label its successive disjoint
runs expire in increasing first-rank order. The log preserves both
subsequences without globally ordering tokens by either key.

**Before**

```text
SPO → provisional head and local slot
             ↓
      C sorted (p,o,slot) records → heap merge → corrected permutation
```

**After**

```text
SPO → descending adjacent-star merge → one pending chain per start
                             ├─→ head stacks → local slot ranges
                             ├─→ label tree → posting slot ranges
                             └─→ one sequential u32 label log
                                              ↓
          replay each head group → fill its labels' next posting slots
```

This route shares the owner geometry with the two-scan construction.
Each live label now receives a dense ticket when it first expires. An
ordered dictionary maps the label to this immutable ticket and its run
count. During the star merge take both stars in descending label order.
Push each departing ticket onto a chain for that label's first rank.
A chain contains only labels of a single final [first,end) head.
Drain each touched chain to disk at the time of head creation. Its
LIFO order is increasing in label. After all chains are drained, reuse
the bounded temporary array. If a star exceeds the cap, first flush all
prior heads. Its own incoming labels can then go directly to the log in
ascending order as one isolated singleton. Emit no head or slot number
to the log.

**Why one ordinal suffices.** Number head records by creation order.
While popping the per-start stacks in final head order, store the
half-open local slot range for each creation ordinal. Its length is the
number of tickets written together when that record was created.
Separately traverse the dictionary in label order. The accumulated
counts give a disjoint posting range for each immutable ticket. Consume
the log in head creation order, exactly one ticket for every local slot
i in the corresponding range. For a ticket, take the next unused
posting slot j and write i at j in the packed reverse permutation.

Every local range lists exactly the sorted labels of its head. Each
ticket's subsequence follows increasing expiration rank. Two distinct
runs of that label are disjoint, so their expiration order also equals
their first-rank order, including isolated giants. Therefore every
posting slot gets the same local ordinal as in the conventional
(label,head) sort. The ranges partition both slot spaces. Checking
posting capacities prevents double writes to a packed position. The
dictionary gives the same ordered label catalog and every remaining
index column retains its canonical construction.

The counting and scattering idea is related to the sparse transposition
techniques above. The property used here is that expiration processing
of a maximal-run grammar supplies *both* necessary subsequences
simultaneously. It would not follow for arbitrary overlapping rectangle
covers of a graph or for delivery of ungrouped labels in random order.

**Costs and limits.** Let b be the ordinary star cap. The first scan
performs O(N) adjacent-star operations, O(C log(D+1)) ordered dictionary
work and O(C) ticket pushes and writes. Only the D distinct (p,o)
labels need a persistent comparison order during the scan. The second
stage replays C ordinals, reading and writing 4C bytes each way, with
no k-way token merge. For headerless distinct SPO the logical file
traffic up through the completed image is 24N + 8C + image bytes,
excluding validation. Temporary log and image can coexist. The
alternative merge reads and writes 24C bytes each way. Both still
pay the catalog's O(D log(P+1)) final OP merge, geometry packing and
cycle inversion costs.

The SPO pass retains the owner geometry, O(b) temporary chains and
D dictionary entries. Each tree entry needs at least a 16-byte key
and an 8-byte ticket/count pair on this platform, before node overhead
and unused capacity. During head packing a table of 8H bytes records
the slot ranges in creation order. During dictionary consumption
an 8D-byte posting range table is filled. The ordered tree is drained
before the packed permutation scatter begins. Range tables can coexist
with packed output and allocator slack. The user-provided label limit
bounds entry count only. It is not a byte or RSS limit. Inputs with a
new label per triple are a natural adverse case.

The stream must be sorted. The two endpoint u64 IDs remain valid,
but the number of distinct triples must fit in a u32. The scratch file
must be empty, private and seekable. On insufficient label capacity or
I/O error the call fails and the caller owns any partial log. Replay
checks total length, ticket range and posting capacity. Arbitrary
permutations of valid ticket bytes by an external writer are outside
the private scratch assumption. Run `verify-spo` to check the entire
stored graph against the original independently.

**Replay diagnostics.** The footprint build observes each eight-byte
cursor pair and packed output word updated by scatter. It separately
models each vector at zero-based 64-byte alignment, with initially empty
eight-way LRU caches of 32 KiB and 2 MiB and no prefetch. Each miss is
one modeled line fill. No physical cache or I/O counters are implied.
A sequential lower reference is the number of distinct lines of a
complete vector. Both vectors are completely visited. The small and
large simulators together retain 532,480 tag bytes across both vectors
on a 64-bit host, included in the measured build peak.

For width w=⌈log₂ C⌉>0, the number of destination-word updates is

    C + floor((Cw−1)/64) − floor((C−1) gcd(w,64) / 64).

A word boundary strictly inside a token requires a second update. The
subtracted term counts coincidences with internal token boundaries.
At C≤1 no packed update is required. Replay logically reads 4C log
bytes, 8H head ranges, C cursor pairs, the D final cursor checks and
one destination word per packed update. It also writes one advancing
cursor per occurrence and every updated word. Dictionary comparisons,
other arrays and later cycle construction remain separate. Cache models
do not include those operations or interactions between the two arrays.

**Fixed comparison.** Repeat the previous six synthetic million-row
graphs, two public training graphs, then the split-skew 10M input.
Use a distinct-label cap of 2,000,000 for all. Compare complete image
hashes, disjoint size counters and all source rows, with all six orders
through 1M and one full streaming SPO comparison on 10M. Preserve
the coexisting scratch and image lengths as well as the build and
separate verifier process peaks. No clocks inform the design choice.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings --cfg 'feature="footprint"' study/ingest.rs -o "$OUT/log"
"$OUT/log" journal file "$SPO" 65536 "$OUT/spill" "$OUT/image" 2000000
python3 -B study/fixtures/journal.py "$OUT/panel.jsonl" --exe "$OUT/log" --sources "$SOURCE"
python3 -B study/fixtures/journal.py "$OUT/large.jsonl" --exe "$OUT/log" --large --rows "$SPO"
```

## Sequential posting construction by expiration pages

The previous journal removes the external comparison sort but pays for
a complete ordered dictionary and scattered packed writes. The audited
10M conversion moved the memory peak in the wrong direction. This
variant keeps a single raw SPO source and spends extra scratch when
needed to make the final posting stream sequential. The output format,
ordinary-star limit and giant isolation are unchanged.

```mermaid
flowchart LR
  subgraph Before
    A[SPO] --> B[Heads and global ticket dictionary]
    B --> C[Four bytes per token]
    C --> D[Random posting cursors and scatter]
  end
  subgraph After
    S[SPO] --> E[Heads in expiration order]
    E --> H[Head ranges in final order]
    H --> T[Piecewise translation]
    E --> P[Bounded sorted pages]
    P --> M[Merge labels and expiration positions]
    T --> M
    M --> W[Append catalog and posting slots]
  end
```

**Two coordinates.** Let e be a token's zero-based position among
expiring heads, with each head's tokens in ascending label order.
The journal proof above gives two separate ordering facts. First, all
tokens of a head form a contiguous sequence in e and remain in the
same order within the final grammar head. Second, for a fixed label,
increasing e is increasing first owner rank. Neither fact requires that
all heads expire in their final order.

Suppose a head occupies [a,a+k) at expiration and [b,b+k) in owner
order. Its local slot is i=e+(b−a). Sorting just (label,e) yields the
posting order. Appending i produces the exact reverse map. There is
no need to know b, or even how many heads will start at this rank,
when writing the temporary record. A run may start midway through
one head. It may end midway through a giant star. In either case
e remains globally unique, so the same rule applies.

The transformation is an interval permutation whose maximal pieces
are obtained by coalescing neighboring heads with the same translation.
With C tokens and L pieces there are at most H pieces and no more than
C distinct positions. Arithmetic uses displacements modulo 2³². Since
each source and target position is in [0,C) and C≤2³²−1, the unsigned
sum recovers the unique target. The head ranges are a partition in
both orders. Every posting is therefore written exactly once.

**Lookup.** Identity requires no table. Otherwise each group of 32
positions has one eight-byte word. A 32-bit mask marks changes strictly
inside the group. A zero mask stores the displacement in the high half.
With a nonzero mask, the high half indexes the group's first displacement
in a separate u32 vector. Count mask bits through the queried position
and add the count to the index. This selects the last change at or
before the query. A change on a group boundary begins a new direct
word. For m mixed groups and q interior changes the vector length is
m+q ≤ min(C,2(L−1)). Storage by length is
8⌈C/32⌉+4(m+q) bytes. If A positions fall in mixed groups, A≤min(C,32m),
logical reads are 8C+4A bytes across the two arrays. The footprint
build applies the previous independent cache models to these arrays.
The output writer touches packed words in nondecreasing order. Under
the same isolated assumptions its line count is ⌈C⌈log₂ C⌉/512⌉ for
C>1 and zero otherwise. This statement concerns posting append only.
The heap, sorted local buffers, page decoders, inverse-cycle walks and
other index components have their own costs.

**External order and scratch.** Partition expiration positions into
consecutive runs of at most M=524,288 tokens, with only the last run
possibly shorter. Sort each by (label,local position). A local position
is the offset in its run before sorting. The count and file extent of
each run stay in memory. Merge using (label,first e of run + local
position). This restores precisely the order proved above.

A run of n tokens uses k=⌈log₂ n⌉ ordinal bits. Each page of at most
128 sorted tokens begins with a 16-byte little-endian literal key
2⁶⁴p+o and one byte giving the bit width d of its largest internal
adjacent gap. A zero gap uses no bits when all keys agree. Store the
first local position, then each unsigned gap and local position, low
bits first, with zero padding up to a whole final byte. A page of t
tokens takes exactly 17+⌈(tk+(t−1)d)/8⌉ bytes. The largest such page
has 2,353 bytes. This ordinary gap coding and external merging are
established techniques. The relevant grammar property is that the
same expiration position supplies both the tie order and an affine
translation into the final head.

A full run has p=4,096 pages. For each page of width d, its largest
gap is at least g(d), where g(0)=0 and g(d)=2^(d−1) for d≥1.
The sum of the page maxima cannot exceed 2¹²⁸−1 because each is a
disjoint increment in the same sorted run. The discrete increments of
g are nondecreasing. Thus a sum of widths at least 117p would cost at
least p·g(117)=2¹²⁸ by balancing the widths, a contradiction. The
sum of widths is at most 117p−1. Including at most seven padding bits
per page gives at most

    floor((p·(136 + 128·19 + 127·117 + 7) − 127)/8) = 8,926,192 bytes.

For the final short run, use 16n+⌈n/128⌉+⌈nk/8⌉ bytes, from d≤128.
Every full page contributes an integral number of ordinal bytes. Only
the last page can add a rounding term. The uniform bound 20C also
covers tiny inputs. With a large label jump on each page this approach
can still be much larger than the four-byte journal.

**Work and locality.** Use O(N) neighboring-row processing, O(C log M)
local sorting, O(C log(R+1)) heap work for R=⌈C/M⌉ streams and constant
time per translation. Final OP and inverse-cycle construction are
unchanged. No global ordered map of raw labels is retained. The packed
output, including D distinct label values, remains memory resident.
Geometry uses the prior serial scan's subject and head records, O(b)
active labels and chains for ordinary-star limit b, and 8H bytes of
head extents. The run's input buffer grows to at most 24M bytes by
length on the measured target. Translation construction can overlap
the 8H extents. The merge releases those extents, retains translations,
and uses an 8⌈C/64⌉-byte mask for final label boundaries. Capacities,
reallocations, heap descriptors, packed output vectors and separate
validation can raise RSS beyond these component sizes.

Each nonempty stream gets a window w=min(65,536,⌊32 MiB/R⌋) capped
at its file length plus at most one decoded 128-entry page of 3,072
bytes. Each refill reads the next consecutive slice of its own extent
after one explicit seek. With C≤2³²−1, w≥4,096 before the length cap.
The page reads fit in the window. For run byte counts f_j, the number
of logical refills is Σ⌈f_j/w⌉ ≤ R−1+⌈Σf_j/w⌉. The earlier merge
uses a smaller 8 MiB aggregate window budget. Absolute seek changes
compare the complete designs and cannot isolate the cause.

| Token scenario | Runs | Window B before capping | Upper scratch B | Upper seeks |
| --- | ---: | ---: | ---: | ---: |
| 10M split-skew count | 16 | 65,536 | 138,099,956 | 2,123 |
| 100M, C=N | 191 | 65,536 | 1,703,059,010 | 26,177 |
| WD-size, C=N | 2,391 | 14,033 | 21,343,148,348 | 1,523,316 |

These are planning bounds. For existing compressed scans, let Z be the
physical bytes of the additional POS source beyond the SPO source.
With equal output writes, raw scratch read and written once at size F
costs 2F bytes. The page route reduces those bytes only when 2F<Z.
The journal threshold is 8C<Z. With two existing raw dumps use Z=24N.
For cache-resident scans or a shared donor index, device traffic can
be entirely different. POS production, verification, decoding and
total CPU remain separate. For native migration the two sources must
still meet the snapshot contract above.

**Validation and limits.** The original sorted-source and private
scratch assumptions apply. A decreasing (label,e), out-of-range
ordinal, key overflow, truncated page or inconsistent extent causes
failure. A syntactically valid private-file rewrite could change
labels. The end-to-end check compares against the original SPO.
This is an opt-in construction experiment. It does not change the
production reader or reduce the memory needed by every final image.

Use the prior six synthetic million-row and two public training graphs,
then the fixed 10M split-skew input. Compare all original image hashes
and component counts, all six orders through 1M, then full SPO on 10M.
The independent Python reader also reconstructs every temporary key
and ordinal, checking run order, permutation coverage, minimal widths,
padding, page and file lengths, refill counts and analytic bounds.
Retain both scratch and image during that audit. Preserve separate
build and final verifier peaks. Run on one shared-host worker without
timing selection.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings --cfg 'feature="footprint"' study/ingest.rs -o "$OUT/pages"
"$OUT/pages" pages file "$SPO" 65536 "$OUT/runs" "$OUT/image"
"$OUT/pages" verify-spo file "$SPO" 65536 unused "$OUT/image"
python3 -B study/fixtures/pages.py "$OUT/panel.jsonl" --exe "$OUT/pages" --sources "$SOURCE"
python3 -B study/fixtures/pages.py "$OUT/large.jsonl" --exe "$OUT/pages" --large --rows "$SPO"
```

## Ordered full scans using monotone posting lists

Reconstructing 10M rows in SPO from the 42,515,517-byte reverse
image inspected 9,844,353,112 nominal packed bytes. The point access
path inverted a posting permutation and located a label group for
individual local slots. For a complete scan, the image already
contains a collection of monotone event streams.

**Before**

```text
owner rank → covering heads → local slots → inverse cycles
                                          → label predecessor → SPO
packed columns → address diagnostics
construction → separate replay model
```

**After**

```text
reverse posting lists → one cursor per terminal → future owner blocks
                                              → current 4,096 slots
head ranges in start order ───────────────────→ active long labels
                                              + singleton merge → SPO
incidence owns cycle navigation and ordered posting traversal
packed columns, construction and scan arrays → independent diagnostics
```

**Scope.** The opt-in method accepts a validated reverse map, ordinary
subject order and implicit singleton receivers. It supports both raw
and folded head directories. The token and subject counts must fit
in u32 and the target must be 64-bit. All RDF IDs still use the full
u64 domain. The method declines incompatible or over-budget scans
before any callback. Its admitted loop stops on the first false
callback. The original point, prefix, arbitrary-order
paths remain available under their existing contracts.

**Why scheduling works.** Each label t owns a contiguous list in
posting order. The images of those postings under the stored reverse
permutation are strictly increasing local slots. Distinct runs of the
label occupy disjoint subject intervals. Their order therefore agrees
with head order and hence with local slot order. Together the lists
partition [0,C). Partition that target range into blocks of 4,096
positions. Each unfinished label places exactly one cursor on the
block of its next local slot.

Process the blocks in order. For every cursor on the current block,
place its label at each remaining local position in that block. At
the first later block, move the cursor there. Exhausted cursors drop
out. Monotonicity prevents a cursor from returning to a processed
block. Coverage and disjointness fill every slot once, including
every live offset of a short final block. The next block can overwrite
the same array without clearing it. The positions of the current block
are now directly readable in order, with no comparison of individual
posting keys.

Multiple-list future event scheduling appears in
[Brown's calendar queues](https://doi.org/10.1145/63039.63045).
Monotone integer keys also underlie
[Ahuja, Mehlhorn, Orlin and Tarjan's radix heaps](https://www.princeton.edu/~alaink/Orf467F11/AhujaRadixHeap.pdf).
Here the local slots are a dense exact permutation. There are no ties,
missing locations, dynamic bucket widths or priority distributions to
model. The bound follows from this property of the grammar's incidence
map. We make no claim to invent bucketed queues.

**Cursor word.** Let D be the number of distinct labels. A cursor
stores a next-label link of ⌈log₂(D+1)⌉ bits including a sentinel,
and a posting ordinal of ⌈log₂ C⌉ bits. When these leave at least 12
bits, also store the target residue modulo 4,096. Otherwise reread
the first local slot of each activated cursor. The remaining bits
encode the positive count of postings left including the current one
when it fits. Zero signals a reload of the end offset. The two reload
counts are reported separately. No overflow can create an ambiguous
cursor. The empty graph requires none.

For X nonempty (label,block) pairs, D≤X≤C. The schedule creates
exactly X entries over a complete scan. It reads C reverse slots
and D label boundaries, plus at most X reloads of each. The forced
scatter control instead allocates C label ranks, writes each directly
to its local slot, and consumes this full temporary transpose in order.
It reads C reverse slots and D label boundaries with no reloads.
The two methods apply the same owner sweep. These controls explicitly
charge the memory of transient redundant data.

**Ordered emission.** Heads arrive in increasing start order with
decreasing end at each tie. Retire expired labels. Collect new
nonsingleton labels with their end ranks, sort this incoming list
only if needed, and merge from the back into the current sorted list.
Per rank there is at most one singleton head, always last at that
start. Merge its already sorted labels directly with the active list.
Thus a giant singleton never enters the persistent active set. Distinct
active heads cannot share a label, by the disjoint owner invariant.
Induction on ranks shows that the output contains exactly the sorted
unique labels at each subject, including when one label expires and
another run of it begins at the same rank.

Let a_r be the number of newly active long labels at rank r. Each
inspection of a carried label can be charged to a current or preceding
row. The total work is O(C+D+H+N+Σ a_r log(a_r+1)) with a constant
cost per head on a raw directory. Charge folded-directory lookups
separately when selected. The merge buffer contains only long labels.
Any active set has size at most K=min(D,N−C), since a long label
contributes at least one incidence beyond its token. When a 4S-byte
difference array costs less than 16K bytes and fits the budget, a
prepass obtains the exact peak k. Add each long head's degree at
its start and subtract at the end. Modular u32 prefix sums give
the exact counts because all active counts fit. Otherwise set k=K.

**Admission and metering.** The difference array is released before
allocating the two 8k-byte active buffers. With B=4,096, the additional
requested vector storage is

| Forced method | Requested bytes beyond active buffers |
| --- | ---: |
| Blocks | 8D + 4⌈C/B⌉ + 4 min(B,C) |
| Scatter | 4C |

`Smaller` chooses the lesser expression, preferring scatter at a tie.
Compare the greater of preflight and scan allocations to the caller's
byte limit. Vector reservations use fallible exact requests. The limit
excludes the resident index, output sink, allocator slack, stack and
optional observation state. Rejections can leave metered preflight
reads. A first output may require substantial preparation under both
methods, so the operation stays opt-in for complete scans.

Packed reads use the common counter including rereads and base values.
Count every scheduled cursor and placed label as one buffered and one
ordered position. Also charge difference-array updates and active
buffer writes as buffered positions, and the inputs to any incoming
sort and explicit active-list merge as ordered positions. The final
singleton merge streams to the sink. Each emitted triple increments
the decode count. The first-result read count is captured inside the
scan. The earlier point path uses a separately charged one-row seek
for its first-result count on panel inputs.

**Locality protocol.** The footprint build streams each metered
eight-byte packed access into a cold eight-way 64-byte-line LRU model
at the serialized offset, with aligned image origin. Count a second
line when an eight-byte access straddles a boundary. Independently
model the slot buffer, bucket heads and cursor links with aligned
origins. Count each placement and consumption, each head replacement
and read, and each cursor store and reload. Initialization, active
buffers, preflight array traffic and interactions between modeled
arrays are excluded. Packed preflight reads are included. The 32 KiB
and 2 MiB simulations use 266,240 bytes of tags per modeled region on
this platform, plus temporary construction and instrumentation state.
This layer is shared with the streaming construction diagnostics.
The placement of cycle inversion within incidence and the separate
diagnostics layer leave packed columns responsible for data and address
registration.

**Fixed checks.** Compare all 4,096 subsets of a four-subject,
three-label universe with duplicate rows and extreme IDs, four grammar
shapes and three scan policies. Include touching, overlapping and
nested spans, a large singleton, crossing blocks, end-count overflow,
early stops, scratch refusals, incompatible formats and agreement
with cold distinct-line counting where arrays fit. Then compare the
six million-row synthetic and two public training inputs from the page
protocol. Rebuild byte-identical images and compare full streams to
the input with the old point path, scatter and blocks, one process per
method. On 10M use the immutable image and prior complete point-scan
counter. Verify both new methods on the full input. Report first
reads, full reads, scratch, work, process peaks and modeled traffic
without inferring latency. Each scan process opens and validates its
image before metering the query. The CLI permits 256 MiB of requested
scan vectors.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings --cfg 'feature="footprint"' study/ingest.rs -o "$OUT/scan"
"$OUT/scan" blocks-spo file "$SPO" 65536 unused "$IMAGE"
"$OUT/scan" scatter-spo file "$SPO" 65536 unused "$IMAGE"
python3 -B study/fixtures/scans/spo.py "$OUT/small.jsonl" --exe "$OUT/scan" --sources "$SOURCE"
python3 -B study/fixtures/scans/spo.py "$OUT/large.jsonl" --exe "$OUT/scan" --large --rows "$SPO" --image "$IMAGE"
```

## Certifying reverse incidence without inverse queries

The scan experiment excludes opening the index from its logical query
counter. Opening has its own cost. This alternative proves exactly the
same ordering and graph conditions as the existing reverse validator
using only the stored direction of the incidence permutation.

**Before**

```text
decoded columns → verify permutation and cycle samples
                → check common catalogs, boundaries and span directories
                → for every post, find its head and advance a local cursor
                → invert that cursor's slot through cycles to check its label
```

**After**

```text
same decoder, permutation, cycle and common metadata checks
  → accumulate exact area from head degrees and widths
  → read direct local positions in label order
       ├─ require the next available position of its head
       └─ repeated label only → check increasing disjoint spans
```

The opt-in route applies to ordinary subject order with reverse
incidence, implicit singleton receivers, 64-bit hosts and C≤2³²−1.
Other images use the original validator. Decoder checks are unchanged.
In particular, opening recomputes the permutation cycles, checks that
every cycle closes on its first unseen node and verifies all inverse
shortcuts. This establishes a bijection before either new certificate
runs. No method accepts partial input or substitutes a checksum for
an order or coverage proof.

**Equivalence.** Number posting slots j in label order. Their stored
images i are local owner slots. Each head owns a nonempty contiguous
range of i. At any fixed label, the old validator requires its owners'
subject intervals to be disjoint and increasing. This is automatic for
one posting. For two or more, both new methods enforce the same test
in the same posting order. In particular a head cannot occur twice at
one label.

Consider the subsequence of local slots reaching one head h. Every
slot in its range is used exactly once by bijectivity. The labels of
this subsequence are strictly increasing by posting order and the
disjointness condition. The original inverse-cursor test asks whether
the kth arrival's label equals the label stored at h's kth local slot.
Because labels here are unique, equality holds exactly when the kth
arrival *is* the kth local slot. This gives a direct comparison, with
no inverse traversal. Checking one area per head, its number of slots
times its subject width, gives the same checked total as summing the
width once per occurrence. Every receiver has width one.

**Two implementations.** `Heads` starts one u32 cursor at the beginning
of each local range. Find each arrival's head by predecessor, compare
the slot against its cursor and advance. The other implementation,
`Ready`, marks the first slot of every range in an initially empty
bitmap. Reject a slot whose bit is clear, otherwise set the next bit
if there is one. Bits need never be cleared. Within a head, position
i after its first slot can become available only by processing i−1.
Setting a bit at a head boundary is idempotent. By induction, passing
these tests is equivalent to strictly increasing local order. The
argument depends on the independent bijection check. Readiness alone
would not reject a repeated arrival at a marked position.

When any label repeats, a second, immutable bitmap holds head starts
and a u32 prefix count for each 64-bit word. Its inclusive rank at i
minus one gives the head ordinal in constant time. Compute it only
inside repeated labels. With D=C the rank structure is unnecessary.
With H=C each head has exactly one slot and both routes can use i
itself as the head with no auxiliary order state.

Let W=⌈C/64⌉, and J be the number of tokens belonging to labels with
at least two postings. When C>D, C−D+1≤J≤min(C,2(C−D)). With no
repeats J=0. The incidence phase has the following costs for H<C,
excluding heap slack, decoded image, cycle verification and common
metadata checks.

| Method | Temporary vector B | Core work with constant-time spans |
| --- | ---: | --- |
| Original on measured 64-bit host | 16H | C head predecessors, C bounded inverse walks and C label predecessors |
| Heads | 4H | H degrees, C head predecessors, J disjointness checks |
| Ready | 8W if D=C, else 20W | H degrees, C readiness probes, J ranks and disjointness checks |

Add a directory lookup for each requested span when using folded
catalogs. `Smaller` chooses the smaller certificate by these requested
lengths, with readiness at equality. At H=1 and C=D=8,192, one cursor
takes four bytes and the bitmap takes 1,024. A small head count can
therefore reverse the memory outcome even when the graph is compact.

**Checks.** Test all 720 permutation assignments to six slots in five
heads. Each permutation has valid recomputed shortcuts. An independent
enumeration accepts 38 by checking local labels, ordering, and actual
edge overlap. Also test duplicate collapse, all 512 subsets on three
subjects and three terminals, folded directories, 63/64/65 and
127/128/129 boundaries, truncated images, bad cardinality, corrupted
samples and fallback. All accepted images must reserialize identically.

**Protocol.** Use 8,192 unique labels in a single head, then repeat
those labels on a third subject after a disjoint middle subject,
then one unique label per subject. Compare all three validators and
independently recover the original rows. For the immutable 10M input
repeat the validator comparison using its archived image digest.
Run once per method in fixed order in separate shared-host processes.
Read the file before starting the diagnostic timer. Include decoding
and validation in that timer. Distinguish file length, packed reads
during decoding, packed reads during structural checks and the subset
due to incidence. These counters exclude unmetered temporary vector
accesses. The observer counts every packed get, including base values
and temporary columns. The experiment checks equal decoding work
and equal common validation work across methods before comparing the
incidence phases. No isolated speed claim follows from these starts.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings --cfg 'feature="footprint"' study/ingest.rs -o "$OUT/open"
"$OUT/open" open-original "$IMAGE"
"$OUT/open" open-heads "$IMAGE"
"$OUT/open" open-ready "$IMAGE"
"$OUT/open" open-smaller "$IMAGE"
python3 -B study/fixtures/scans/opening.py "$OUT/extremes.jsonl" --exe "$OUT/open"
python3 -B study/fixtures/scans/opening.py "$OUT/large.jsonl" --exe "$OUT/open" --large --image "$IMAGE"
```

**Combined verification.** A separate CLI opens with readiness once,
prints the opening counters, and passes the resident relation directly
to one of the full SPO comparators. It accepts a canonical raw SPO file
or `-` for standard input. `ready-verify-spo` retains the original point
traversal. The other modes accept an optional final scan-vector budget
in bytes, defaulting to 268,435,456. This budget covers only the
requested scan vectors. A declined scan or row mismatch causes
nonzero exit. The last line with `verified=1` is printed only after
exact stream exhaustion. Existing command signatures remain available.

```sh
"$OUT/open" ready-verify-spo "$SPO" "$IMAGE"
"$OUT/open" ready-scatter-spo "$SPO" "$IMAGE" 268435456
"$OUT/open" ready-blocks-spo "$SPO" "$IMAGE" 268435456
"$OUT/open" ready-smaller-spo "$SPO" "$IMAGE" 268435456
```

### One resident copy during opening

The validator works over packed columns. Its previous file driver also
held the original bytes until all checks finished. This overlap matters
as C grows. A file whose encoded image has B bytes can now be opened by
`Relation::open_reader` from a buffered reader and its length. The
existing in-memory API uses the same parser.

```text
Before    file → B contiguous bytes → packed columns → checks → queries
                      └──────────── retained through checks ────┘

After     file → 64 KiB input → packed columns → checks → queries
                      └─ 8 KiB scratch for little-endian batches
```

The parser keeps one remaining-length counter. Every read debits
its exact byte count using checked subtraction. A column with n
values and bit width b reserves ⌈nb/64⌉ words only after checking
the multiplication, width and remaining number of complete words.
Success requires exact exhaustion of the declared extent and observed
EOF, including for empty relations. A failing final read propagates.
Given a finite source, induction on these reads establishes that the
buffered decoder consumes the same ordered bytes as a slice through
each header and payload. All layout, incidence, order and count checks
run on those columns.

This removes the B-byte caller buffer when using the file route.
It retains the full packed relation, validation workspace and normal
allocator overhead. The caller should supply a length from a trusted
file handle. These checks do not enforce a heap or CPU budget on
arbitrarily large or untrusted images. Each caller is responsible for
a stable file during the read. EOF is required, so this API cannot
frame several bare images on one stream without an outer delimiter.

**Checks.** Alternate interrupted calls and successful reads of at most
three bytes. Compare exact validation receipts and reserialized bytes
for four routings, four grammar shapes, empty graphs, duplicate input,
forced residue and spliced orders, and folded catalogs. A first
64-subject test did not trigger either fold and was rejected by the
test's eligibility assertion. The corrected fixture uses 256 subjects
and verifies both directories explicitly. Other tests vary chunk sizes,
cross 8 KiB boundaries with high-bit values, test every premature EOF
and every short declared length independently, and reject trailing
data, a failed EOF probe and impossible column dimensions.

The command `stream-{original,heads,ready,smaller} IMAGE` selects the
buffered route. The four combined SPO commands above also accept
`stream-` in place of `ready-`. Their validation phase uses `Ready`.
`window` is the caller's requested input buffer size. `file_ns`
includes opening the file and releasing that buffer for both paths.
For compatibility `open_ns` starts after the preload in `open-`
and `ready-`, and before opening the file in `stream-`. Only
`file_ns` has the same boundaries. The packed access counters exclude
the original file bytes. Use `input_bytes` for that separate charge.
EOF and alignment effects can change physical system calls and disk
transfers.

### Verifying sampled inverses in the stored relation

Opening a globally sampled forward or reverse permutation originally
rebuilt a complete set of shortcuts and compared it to the decoded
columns. `CycleCheck::Walk` instead verifies the supplied marks and
their links during a single permutation walk. The default remains
`CycleCheck::Rebuild`. This is an alternative check on the same
cycle-sampling representation. Grid uses distinct blockwise checks
and mirrored layouts have no global table.

```text
before    direct → mark each cycle → walk marked gaps → pack duplicate
          stored marks, ranks, links ───────────────────→ equality

after     stored marks, ranks → check directory → expected mark count
          direct → walk each cycle → check links → same mark count
```

**Proof.** Write W=⌈C/64⌉ and M for the number of marked positions.
Scan the W mark words and their W rank samples. Require every rank to
equal the total population of preceding words, every mark below C
and exactly M link cells. A set bit now has a unique, in-bounds rank.
Visit slots from zero upward. From each unseen slot, follow the direct
mapping until returning to that slot. Reject an out-of-domain image
or arrival at any previously seen slot except this return. On completion
each component is a cycle, entered at its least slot. This independently
proves bijectivity.

In a cycle of length L the builder marks offsets 0,16,32,… strictly
below L only when L>16. On reaching a positive multiple of 16, its
cycle must be long. Check the bit there and require its link to equal
the last expected mark, initially the origin. On closing a long cycle
check the origin's link to the last such mark. All expected marks are
distinct by the traversal. If their count equals M, no additional
marks or links can remain, including inside short cycles. This also
rules out a rotation of the marks that would answer inverse queries
correctly while differing from the canonical builder.

The original equality check compares packed columns, so checking only
decoded values would weaken it. The directory scan observes the
extrema of the mark words and ranks. The links permute the marked
positions, since each cycle links every mark to its predecessor. Their
extrema must therefore be the least and greatest marked positions.
Require each column's base to equal its minimum and its width to be
the bit length of maximum minus minimum. Empty columns have zero
base and width. Require zero unused high bits in the last word. A
decoded value that wrapped on addition would be below the base, which
these checked minima exclude. These conditions force the same lengths,
metadata and bits as repacking all three arrays.

**Costs.** Let K count slots in cycles of length greater than 16 and
P be packed data bytes in the three sample columns, excluding headers.
The builder reads C+K direct entries, first for marking and then once
per long-cycle arc to create each link. It drops the visited vector
after marking. The raw mark words, prefixes and predecessors then
coexist with the three packed outputs and require 16W+8M+P temporary
vector bytes. The walk uses 8W visited bytes and constant additional
state. It reads C direct entries and 2W+3M packed sample entries. A
short-cycle permutation with M=K=0 therefore incurs 2W additional
packed accesses. For sparse samples the read direction depends on
cycle lengths and column widths. The packed counters omit raw vector
traffic, whole-vector equality and the constant header and final-word
padding checks. They do not predict elapsed time by themselves.

These workspace costs apply to the sample proof alone. It finishes
before the incidence proof, so their requested vector lengths should
be combined by maximum when assessing phase overlap. Other metadata
checks, the resident relation, allocation slack, the input window
and caller state remain additional charges. `Certificate::samples`
reports the selected check, M, P and requested workspace for these
global tables. `None` means a different decoder was used.

**Tests.** Enumerate all maps through five slots with an additional
out-of-domain destination. Compare the new and rebuilt tables on
interleaved cycles of lengths 1 through 130, including both sides
of the threshold. Flip every bit individually in four serialized
sample tables, including headers and padding. Also reject a valid
decoded mask in a wider encoding and a superfluous short-cycle mark.
Compare exact packed accesses to an independent enumeration of the
C+2W+3M expected entries. Round-trip all routings and both proof modes
with interrupted, short reads.

```sh
"$OUT/open" stream-ready "$IMAGE"
"$OUT/open" walk-ready "$IMAGE"
"$OUT/open" walk-smaller-spo "$SPO" "$IMAGE" 268435456
```

The `walk-` commands use the same buffered reader as `stream-`.
The suffix selects the incidence check or the combined SPO route.

A standalone structure check initially found a shallow packed module
after introducing the canonical-encoding predicate. The reader now
owns the entire column framing and allocation operation. A caller no
longer reads column headers through the packed value type.

```text
before    layout → Column::read → image header primitives and word arrays
after     layout → Image::column → checked header, size, input and allocation
                   Column       → value access and canonical range check
```

**Independent panel.** Reuse the exact three opening-control images
and one pinned scale image. Keep the incidence method fixed. Compare
preloaded rebuilding, buffered rebuilding, buffered walking and
buffered walking followed by exact blocked SPO replay. The last arm
also checks the prior scale replay counters. The Python verifier reads
column descriptors and the mark bitmap independently. Given n values
of width b>0, the number of crossings is the count of strict interior
64-bit boundaries minus the boundaries aligned to a value. Thus, for
n>0, one complete pass charges

    8 [ 2n + floor((nb−1)/64) − floor((n−1)/(64/gcd(b,64))) ].

A zero-width column costs 8n. Add the exact mark and rank reads at
each word index i weighted by its bit population. This predicts the
walk's packed read bytes without using the direct permutation values,
sampled predecessor values or Rust's traversal order. Cross-check the
boundary arithmetic for widths 0 through 64 by enumerating individual
reads at seven lengths.

```sh
python3 -B study/fixtures/scans/walk.py "$OUT/walk-panel.jsonl" --exe "$OUT/open"
python3 -B study/fixtures/scans/walk.py "$OUT/walk-large.jsonl" --exe "$OUT/open" --large --image "$IMAGE" --rows "$SPO"
```

## A native construction path without resident label columns

[The direct writer](../bench/vldb/unified/radical/study/fixtures/wire.md)
keeps the canonical reverse representation. One SPO scan supplies the
owner intervals. A same-snapshot POS scan provides already sorted object
runs. The writer stages packed object values in the final private file
and regenerates predicate IDs from run lengths. A bounded merge writes
the opposite order with one cursor per predicate.

```text
Before   paired streams → resident P, O, OP and posting map → image

After    paired streams → owner intervals and posting map
                      └→ object words in private output plus run starts
                             └→ relocate O, stream P, merge OP → same image
```

The new modes use declared input bounds and charge vector growth,
overlapping relocation and run-boundary reloads. They need no exact
label count. The [counted variant](../bench/vldb/unified/radical/study/fixtures/census.md)
remains useful for a machine that can retain all three columns.

## Shortest positive paths from two retained cursors

[The weighted paired operator](../bench/vldb/unified/radical/study/fixtures/paired.md)
runs over grammar heads in either direction. It keeps the stored
index unchanged and uses the terminal-to-owner order to enumerate
predecessors directly. Earlier one-way routes stay independently
available. Scalar and ordered-witness calls use the same admission
accounting and return errors on overflow.

```text
Before   signature → forward head traversal → selected target hits
After    two signatures → reusable forward and reverse head queues
                        → distance certificate → weighted rectangles
```

## Charging the two-ended search without cardinality estimates

[Measured service](../bench/vldb/unified/radical/study/fixtures/head_pairs/credit.md)
retains the unused packed-byte charge of a physical expansion across
subsequent requests. The shortest-path proof still applies if the
reader pauses before finishing a head. The complete expansion remains
an available baseline on the same image.

```text
Before    two whole heads → one shortest-path check
After     one paid step → check → retain unused charge on that cursor
                    ↳ full head or restartable part of a head
```

## An exact covering price at the packed-column boundary

The [funded reader](../bench/vldb/unified/radical/study/fixtures/head_pairs/funded.md)
can stop *before* loading a value. Its bit width and position give the
exact nominal price of 8, 16 or 24 bytes. Both waiting cursors receive
equal funding and a fully paid cursor takes one step. Any remainder
stays on the corresponding cursor across different partners.

```text
Before   a finished slice → known price → retain paid work
After    a pending lookup → known price → fund both active slots
                             └→ spend on one lookup → check again
```

For an admitted deterministic search, total expansion charges plus
remaining funds never exceed twice the least cost of a joint prefix
certificate. A five-triple graph attains equality. Exhaustive tests
over all 512 digraphs on three vertices confirmed the bound in each
case. This result excludes setup, memory and CPU overhead and needs
prices fixed by each individual tape. A [shared LRU counterexample](../bench/vldb/unified/radical/study/fixtures/head_pairs/cache_limit.md)
shows why replacing charge by cache misses needs a separate argument.

The [original endpoint study](../bench/vldb/unified/radical/results/spans/heads/README.md)
preserves its pre-funded revisions. A [separately registered transfer](../bench/vldb/unified/radical/study/fixtures/head_pairs/transfer.md)
changes both endpoint populations and, where available, the predicate.

## Compact first discoveries

Two reverse searches refused the original 256 MiB workspace. Their
completion under a higher allowance gives an independent witness
sequence for [the paged replay](../bench/vldb/unified/radical/study/fixtures/head_pairs/paged.md).
A bounded image head ordinal is sufficient for a queued head,
its transition depth and its predecessor. The raw crossing ID
retains all 64 bits. Page tails, directory growth and visited
positions remain chargeable. A single visited head can now cost more.

```text
Before   FIFO and predecessor arrays → replace both on growth
After    pointer directories → stable 256-record pages
                            ↳ depth and predecessor use head bounds
```

## Retiring independent endpoint searches

When the opposite endpoints stay passive, the other searches cannot
change a clock's input sequence. The [serial layout](../bench/vldb/unified/radical/study/fixtures/head_pairs/serial.md)
completes each active clock, copies just the ancestors of its winning
chains and clears the occupied keys before serving the next one. The
expired visited table doubles as a compact-rank dictionary.

```text
Earlier   independent endpoint banks → all predecessor records
Serial    one active clock + passive seeds → expired ranks → witness union
                    ↑_________________________reset___________|
```

Forward preserves packed address order. Reverse can change that order
and needs to sort returned rectangles. Both retain the same nominal
packed work and witness chains. A singleton return through an entire
cycle can pay more because the live trace and retained chain overlap.

### Scheduling the lifetimes of ordered searches

```text
Before    ordered product → fixed traversal → cumulative allocation allowance
After     ordered product → local partner orders → row and column prefixes
                                                → close clock at last partner
                                                → retain trace if requested
```

The [lifetime bounds](../bench/vldb/unified/radical/study/fixtures/head_pairs/clock-bounds.md)
compare the least possible peak across orders with an online
rule that uses only incurred charges. The [replay and checks](../bench/vldb/unified/radical/study/fixtures/head_pairs/clock-tests.md)
preserve same-clock partner order, shortest positive distances,
weighted hits and witnesses. The result applies to monotone private
reservations, measured before terminal refunds. It gives no such
guarantee about operating-system memory or cache traffic.

### Predicate catalog variant

```text
Before    PO label → one packed P and O
After     PO label → sampled run ordinal → one distinct P and the same O
```

The [run catalog](../bench/vldb/unified/radical/study/fixtures/predicates.md)
replaces only the P column. Its [checks](../bench/vldb/unified/radical/results/catalog/README.md)
include homogeneous and fully mixed blocks, checked opening, modeled
cache misses and the extra cost of reading arbitrary object ranges.
