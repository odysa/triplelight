# Bidirectional storage through local edge ownership

**Status.** This is a standalone ID-relation experiment for the joint
TripleLight paper. It uses the [common contract](../bench/vldb/unified/contract.rs).
The production engine, files and defaults do not depend on it.

The question is whether choosing a storage direction separately for
each edge pays for the work needed to find that edge in the opposite
direction. Both directions share a physical directory and the same edge
slots. A tile can buy a copy of just the missing part of a frequently
requested neighborhood. The default experiment buys no copies.

## Structure before and after

```mermaid
flowchart LR
  A[Canonical term IDs] --> B[Independent sorted orders]
  B --> C[SPO]
  B --> D[PSO]
  B --> E[OSP]
  B --> F[POS or projected POS]
  C --> G[Prefix and range readers]
  D --> G
  E --> G
  F --> G
  A --> H[Group by predicate and rank each axis]
  H --> I{Occupied tiles dense enough}
  I -->|No| J[Packed edge slots]
  I -->|Yes| K[Pair tiles or disjoint owner masks]
  K --> L[Opposite probe groups or priced residual copies]
  J --> M[One slot directory with inverse addresses]
  L --> M
  M --> N[Two directions per predicate]
  N --> O[Merge only when a free coordinate precedes P]
  N --> P[Word intersection and multiplicity counts]
```

The first graph describes TripleLight's four common orders. The new
prototype accepts sorted `[S,P,O]` triples of opaque u64 IDs, including
zero and the maximum ID. It collapses adjacent duplicates. Ordering is
numeric, so the caller must use the same term IDs for every layout. A
predicate has at most 2³²−1 unique edges. This first implementation is
an in-memory builder for 64-bit hosts. It does not contain an RDF term
dictionary, a SPARQL parser, updates, named-graph support or an HTTP
server. It tests ordered ID access and the common conjunctive operations.
Index-only bytes must be augmented by the shared dictionary to obtain a
whole-store number.

## The physical relation

For each predicate p, let S and O be the distinct sorted subject and
object ID lists. Local coordinates i and j are ranks within S and O.
For either axis X, store its first value and the packed column
`X[i] − X[0] − i`. The residual is monotone and nonnegative. Consecutive
IDs need no payload words. Every packed column uses one fixed bit
width w, charges all final-word padding and has a four-byte length and
one-byte width. Its length in bytes is

```text
B(n,w) = 5 + 8 ceil(n w / 64).
```

The relation is a sorted array of predicate partitions. Each partition
uses one slot per edge in sparse mode or one slot per occupied 64×64
tile in tiled mode. In both modes, slots are ordered by local row then
column. For T slots and A active rows, let d(i) be the degree in slots.
Store a packed column of inclusive cumulative degrees minus i+1.
The column is monotone because every row is active. Repeat for the
other axis. The first sequence encodes which slots belong to a row.
The second partitions the inverse directory. Store the target column
of each canonical slot, and the packed sequence of canonical slot
ordinals in column-major order. Construct this sequence by stable
counting scatter. Equal columns retain increasing rows.

A reverse lookup reads an ordinal and finds its row by binary search
in the first cumulative-degree column. Unit row degree for the entire
relation eliminates that search. The inverse ordinals count as navigation.
They carry up to T ceil(log₂ T) bits before rounding, which can approach
another edge sequence for sparse relations. Reporting just the number
of physical edge slots would obscure this cost.

The initial automatic policy counts occupied tiles in one ordered pass.
It selects sparse slots below twelve edges per occupied tile on average.
A tiled partition stores local pairs in two-byte cells for up to 24 edges
per tile. The fixed owner header alone costs 48 bytes. Larger tiles use
the optimizer below. The thresholds are engineering controls. An exact
within-tile result gives no optimality guarantee for this outer choice.

### Masked tile invariant

Let E be the set of occupied coordinates in a tile. Each edge has
exactly one owner. For each row i and column j, let R[i] and C[j] be
64-bit words of their owned incident edges. A coordinate is present
precisely when one of bit j of R[i] and bit i of C[j] is set. They
can never both be set. Zero owner words are omitted.

The residual of a row is the set of its column-owned edges. For a
nonempty residual, store either one byte marking the nonempty groups
of eight column positions or one full word containing the residual.
A column has the symmetric choices. For probes, read the active owner
words in each marked group and extract the bit at the requested row.
The directory and bits are exact. Empty positions within a marked
group only cause extra reads. The output is the union of the owner's
word and its disjoint residual. Group bits skip no match, and a copied
residual contributes no second occurrence to the answer. The two
readers thus reconstruct transposes of the same relation.

Each tile has a one-byte kind. The masked body contains six 64-bit
presence masks for owner rows and columns, probing rows and columns,
and copied rows and columns. Rank in a presence mask locates the
corresponding packed array entry. Owner words precede copy words,
then probe bytes follow. For U nonempty owner masks, V nonempty
residuals and H copied residuals, the tile size is exactly

```text
49 + 8 U + V + 7 H bytes.
```

The disjoint accounts are one framing byte, 48 + V − H navigation
bytes, 8 U canonical payload bytes and 8 H replica bytes. Sparse pair
tiles charge one framing byte and two payload bytes per edge.
The tile directory stores one packed offset column of T+1 values plus
an eight-byte body length. The sparse partition needs neither.

The `TLTILE01` image has eight magic bytes, a four-byte predicate
count, an eight-byte edge count, the partitions and an eight-byte
FNV-1a checksum. Each partition stores eight bytes for p, four for
its count, two axes with eight-byte bases, a one-byte matrix kind and
the four packed slot columns above. All integers use little endian.
`size()` and `write()` use the same field enumeration. Opening checks
the version, checksum, framing, local dimensions, bounds and cumulative
degrees. It reads packed arrays directly without sorting or inferring
missing orders. The checksum detects accidental damage. The reader
assumes trusted same-version images and does not prove semantic
consistency under adversarial rewriting of the checksum.

## Choosing owners, opposite probes and residual copies

The [optimizer](../bench/vldb/unified/adaptive/tiles/plan.rs) solves a finite
pricing problem. Let b be the charge per stored byte, a the construction
charge per written record, r the charge per byte accessed, d the cost
of decoding a word and m the sum of the cache-line and page penalties.
All prices and the estimated number n of visits to a given endpoint
are nonnegative u16 integers, with b positive. The default prices are
(32, 8, 1, 4, 16, 0) for storage, construction, read, decode, line and
page. They are synthetic accounting units. A training callback can
supply a different n per predicate, direction and fixed endpoint.
The untrained default uses n = 1 for each active endpoint.

```text
A = 8 b + a + n (8 r + d + m)        owning or copying one mask
B =   b + a + n (  r     + m)        one residual group byte
G = n (8 (8 r + d) + 2 m)            probing one group
```

A queried group contains at most eight consecutive words. An unaligned
group spans at most two 64-byte lines and two pages of at least 64
bytes each. The model prices the entire group conservatively. Each
individual mask has one nominal miss charge. The objective adds A
for an owner and either B + kG for k probed groups or A for a copy.
Fixed header and directory work cancels for a given masked tile.
The model excludes solver time, allocator cost, reuse across calls and
cross-tile cache interactions. A and B are accounting conventions.
This is neither a physical miss counter nor a bound on elapsed time.

### Exact reduction

For an edge (i,j), define R and C as its row and column owner events.
Let X mean that row i's residual includes group floor(j/8), and Y that
column j's residual includes group floor(i/8). A residual group remains
a logical event when the residual is copied. The route condition is

```text
(R ∧ Y) ∨ (C ∧ X)
  = (R ∨ C) ∧ (R ∨ X) ∧ (Y ∨ C) ∧ (Y ∨ X).
```

Each clause has one positive event, R or Y, and one negative event,
C or X. A positive event occurs on the source side of the cut and a
negative event on the sink side. For a positive P and negative N, the
clause P ∨ N is a hard arc from N's node to P's node. Only the
assignment with N on the source side and P on the sink side cuts it.
Two clauses are local to endpoint groups and need appear just once
per occupied group. The other two are contributed by every edge.
There is no decision vertex per edge.

For each endpoint add an owner, an any-residual indicator, a copy
indicator and a node per occupied residual group. The latter three
have the same sign. Every active group and copy implies any-residual.
Charge A on owners, B on any-residual, A−B on copies and G for
each active group without a copy. For positive events the final cost
is the directed arc group → copy. Reverse the arc for negative events.
Disable copying by a hard unary charge. All finite fees are nonnegative.
The graph has at most 2 + 128(3+8) = 1,410 vertices. Its arc count
is linear in edges plus endpoints and occupied groups. Hard capacity
2⁶¹ exceeds all finite fees combined, even at the largest allowed
prices. For example, every finite fee is below 2⁴⁰ and there are
fewer than 2¹¹ of them.

**Optimality within this model.** Any concrete ownership and copy
assignment induces exactly its activated events and a feasible cut of
its cost. Conversely every finite cut permits at least one route for
every edge by the displayed identity. Choose the row route whenever
both work, assign the remaining edges to columns, and drop unused
events. Every actual probe group is active in the cut. Discarding
unused groups and empty residuals cannot increase any charge. The
resulting plan costs at most the cut. Applying both inequalities to
a minimum cut gives equality and proves optimality for these allowed
records, prices, training demands and tile boundaries. The proof uses
ordinary directed cuts. It offers no general optimum for a hard space
budget or arbitrary sharing across tiles.

## Logical access and costs

Within a fixed predicate, deleting P from any order leaves S,O or O,S.
Ascending endpoint ranks, ordered slot traversal and low-bit enumeration
already have that order. For several predicates the reader concatenates
partitions when P is the first free field or has a fixed value. Otherwise
it merges the sorted streams in a heap ordered by the requested triple
key. Every row belongs to exactly one partition. The heap therefore
emits every match once in strict order. Endpoints constrained by equality
use half-open bounds. Equality with u64::MAX has no upper bound. The
first unfixed coordinate accepts an additional half-open range.

Let K be the number of predicates, T the slots in a partition, X and Y
the axis cardinalities and z the matching slots actually inspected.

- Predicate selection is O(log K) for a fixed P. Without a fixed P
  the prototype can inspect every predicate. Enumerating predicates
  for (S,O) runs one membership test per candidate predicate.
- Converting ID ranges to ranks costs O(log X + log Y), with constant
  time for consecutive labels. Slot boundaries need two packed accesses.
  Binary search within d slots costs O(log(d+1)) target reads. A forward
  target needs one packed access. A reverse target may require an
  additional O(log T) row search. A complete exact lookup needs at most
  one tile after seeking.
- For a tile, a direction reads at most one own word and either one
  copied word or one byte and 64 opposite words. The sparse pair form
  scans at most 24 cells. A sparse edge slot yields one neighbor.
  Thus a bounded neighborhood costs O(z + output) after searching
  forwards, or O(z log(T+1) + output) in the reverse worst case.
  An empty row inside an occupied band can cause unnecessary tile reads.
  A full scan visits a tiled slot at most 64 times in either direction.
- A heap scan across k active predicates has O(k) transient cursors and
  O(log(k+1)) work per heap record. An early stop avoids the rest of
  the merge but may already have examined one record per candidate.
- A length-two prefix count can count bits without materializing IDs.
  Two final-coordinate streams over the same axis or consecutive axes
  with the same base can intersect by word AND and population count.
  Other axes merge global IDs in order. Equal ranks from different
  axes are never equated without the alignment proof. The predicate
  tail iterates membership tests. The common triangle join enumerates
  each witness x before intersecting y. Projection can repeat y and
  COUNT(*) sums every witness. This does not establish full SPARQL
  compliance or worst-case optimality of arbitrary multiway joins.

The `Work` meter charges the nominal encoded fields used in a lookup.
A packed extraction charges the width byte and each eight-byte word
read. Axis reconstruction also charges the base. Predicate comparisons,
counts, tile tags and body reads are charged explicitly. A masked
lookup includes all 49 header bytes and each inspected value. These
counts include repeated reads but exclude CPU-local handles, sizes of
Rust objects, loaded scalar loop state and hardware prefetch. They are
logical traffic, distinct from physical I/O. A complete triple assembled
for an output or a heap head increments `decoded`. Every heap insertion
increments both `sorted` and `buffered`. Every active merge cursor
adds a buffered position. Reassembling a heap key in SPO order does
not charge a second decode of the same record. Direct intersections
and counts use no ordered triple buffer.

### Construction boundary

For N unique rows the current builder groups sorted input by predicate
using a balanced map. This costs O(N log(K+1)) after the input scan.
The subjects of each partition are already ordered. For E rows of one
partition it sorts E object labels and uses binary search for local
ordinals. This costs O(E log(E+1)). Tiled records are reordered within
one subject band at a time. The directory uses counting scatter in
O(T + X + Y). For a tile with V cut vertices and M arcs the generic
Dinic bound is O(V²M) time and O(V+M) memory. V is bounded above
independently of the number of edges. This bound does not make the
constant small. The first builder retains all partitions' input and
can allocate O(N) additional memory. It creates no scratch files.
The caller's sorted input and a serialized image can coexist with the
index. This prototype has no demonstrated external-memory guarantee.
A streaming replacement must price partitioning, rank assignment,
spill and forward/reverse directory construction.

## Closest prior work and the claim to test

- [RDF-3X](https://www.vldb.org/pvldb/vol1/1453927.pdf#page=4) maintains
  all six compressed orders and additional aggregates.
  [Hexastore](https://www.vldb.org/pvldb/vol1/1453965.pdf#page=5)
  already shares sorted adjacency lists between indexes.
  [HDT and HDT-FoQ](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf#page=5)
  combine compact subject adjacency with extra query structures.
- [BitMat](https://www.cse.iitk.ac.in/users/atrem/papers/atre-ssws2009.pdf)
  and [TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf)
  already use RDF bit matrices and auxiliary access structures.
  [Compressed vertical partitioning](https://arxiv.org/abs/1310.4954)
  represents predicate relations with compact matrices.
  [Barbay, Claude and Navarro](https://arxiv.org/abs/1201.3602)
  study much richer compact binary-relation operations.
- A particularly close precedent is [Grabowski and Bieniecki](https://www.sciencedirect.com/science/article/pii/S0166218X13002576).
  Their web graph design stores nonempty boxes with pointers for both
  directions and allows transposition and filtering of decoded boxes.
  Blocking and cross-direction directories alone are established.
- [RDFCSA](https://arxiv.org/abs/2009.10045) uses circular strings and
  compressed suffix arrays. [The Ring](https://aidanhogan.com/docs/ring-graph-wco.pdf)
  navigates among orders with succinct representations.
  [CompactLTJ](https://link.springer.com/article/10.1007/s00778-025-00945-5)
  includes switching between tries to omit shared children.
  [Optimal Joins Using Compact Data Structures](https://drops.dagstuhl.de/storage/00lipics/lipics-vol155-icdt2020/LIPIcs.ICDT.2020.21/LIPIcs.ICDT.2020.21.pdf)
  uses hierarchical compressed relations. [New Compressed Indices
  for Multijoins](https://arxiv.org/pdf/2408.00558#page=11) extends
  RDFCSA with both directions for join navigation.
- Graph-representable binary energies and directed cut gadgets have
  extensive prior work, including [Kolmogorov and Zabih](https://www.robots.ox.ac.uk/~cvrg/trinity2005/kolmogorov_zabih_pami04.pdf).
  Projecting away an edge variable by elementary Boolean algebra and
  solving a bipartite cover are established techniques.

The narrow candidate contribution is a physical representation with
disjoint word owners, exact opposite-group probes and optional residual
copies whose joint conservative bill has the compact reduction above.
A useful result requires evidence that these choices improve the
frontier after paying for metadata, solving and real reads. This
literature comparison does not establish a priority claim.

## Reproduction and checks

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -D warnings -O "$d/main.rs" -o /tmp/tl-adaptive
/tmp/tl-adaptive
rustc +1.100.0 --edition=2021 -D warnings -O --test "$d/main.rs" -o /tmp/tl-adaptive-tests
/tmp/tl-adaptive-tests --test-threads=1
python3 -B "$d/audit.py"
ci/deslop.sh
```

The common row oracle covers 262 cases. An independent set oracle
enumerates all 256 binary-coordinate graphs with duplicate input,
three layouts, all six orders, prefixes, seeks and mixed-direction
tail pairs. Larger multi-tile cases include empty stripes, extreme IDs
and differently aligned axes. Every case checks a serialized reopen.
The price oracle considers all 512 graphs across three spaced rows
and three spaced columns under three demand profiles, both with and
without copies. For each assignment of edges to endpoints it prices
the cheaper allowed residual operation directly. All 3,072 optimum
costs match. The dense extreme test exercises the maximum prices.

The production structure gate does not index this standalone binary.
The separate temporary-package audit initially found a cycle between
the relation partition and query tail, plus two callers depending on
the inverse directory field. Tail construction now belongs to the
reader. The directory owns both forward and reverse targets. Both
structure checks pass without changing the allowlist.

## First training observations

The [real-input ledger](../bench/vldb/unified/adaptive/evidence/training-v1.jsonl)
and [generated ledger](../bench/vldb/unified/adaptive/evidence/generated-v1.jsonl)
use commit `4a6584f749b756b3785c1dd46895bd38684a0dc0`. Two independent
processes per cell ran in mirrored order on a shared ARM64 development
host, one worker per process. These are training diagnostics with no
controlled cold cache. All 32 real-input and 56 generated starts
finished. Digests and counts for all 17 operations matched across arms.
The rolling digest can collide. Exact small-graph checks remain the
independent correctness test.

The real inputs use the same sorted ID dumps and dictionary charges
as the native snapshots. The ledgers include the input and dictionary
hashes. Prototype totals below include the whole serialized image
and shared dictionary. The native total includes its own manifest.
The prototype has its own framing and checksum. Neither comparison
includes unrelated query-service files.

| Input | Rows | Native bytes | Dictionary bytes | Automatic index | Automatic total B/triple | Tiled index | Tiled total B/triple |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 1,101,370 | 219,531 | 454,363 | 9.426 | 425,289 | 9.019 |
| Citations | 352,807 | 3,612,279 | 155,204 | 1,689,367 | 5.228 | 1,314,544 | 4.166 |

**Failure of the initial policy.** Neither real graph activated a tile
in automatic mode. Ontology's five predicates have about 2.7 to 3.6
edges per occupied tile, citations 4.8. Even with forced tiling, most
edges used local pair lists. Compared with automatic, the smaller tiled
citation image incurred 1,097,641 versus 188,706 logical bytes across
96 forward lookups per start. Median reverse latency across starts and
queries was 21.35 µs for forced tiles, 5.33 µs for automatic and 1.96 µs
for the independent six-order control. The latter is a simple restarted
front coder. It is not a measurement of native TripleLight query time.
Its image occupied 13,898,509 bytes. The canonical sparse image still
needed 892,976 navigation bytes, more than its 796,328 payload bytes.

The training and copy arms both force tiles and derive demands from
4,096 seeded requests. The evaluation trace has a different seed and
shares eight hot endpoint choices by design. On citations, enabling
residual copies added 4,520 replica bytes before savings on group
markers and reduced logical reverse traffic from 3,254,106 to 3,253,995
bytes. This weak effect does not support enabling copies generally.

| Generated graph | Rows | Sparse bytes | Tiled bytes | Automatic bytes | Trained with copies bytes |
|---|---:|---:|---:|---:|---:|
| Complete matrix | 1,000,000 | 3,755,095 | 155,124 | 155,124 | 262,658 |
| Local hubs | 992,000 | 5,228,087 | 484,364 | 484,364 | 484,826 |
| Random offset groups | 1,000,000 | 5,702,344 | 8,509,965 | 5,702,344 | 8,509,965 |
| Repeated neighborhoods | 1,000,000 | 4,223,695 | 259,557 | 259,557 | 292,489 |

Generated numbers exclude dictionaries. The complete matrix and
repeated neighborhoods are intentionally favorable. On random groups,
forced tiles increased space and median reverse latency rose from
1.17 to 26.52 µs. Building automatic hub tiles took a median 256 ms
against 49.5 ms for the sparse layout. Solver cost is consequential.
Raw per-request timings, all six scan costs, nominal reads, ordered
materialization charges and process CPU, peak RSS and block counters
are in each ledger. The process figures include the input, writing,
opening and requests. Only wall time is split by build, write and
open. The index builds in memory without temporary files. The driver
log is outside that algorithm. No HTTP, held-out or billion-row
performance claim follows from these samples.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o /tmp/tl-panel
nice -n 15 python3 -B "$d/panel.py" "$new_real" --binary /tmp/tl-panel --input "$registered_dumps"
nice -n 15 python3 -B "$d/panel.py" "$new_generated" --binary /tmp/tl-panel \
  --cases dense hubs random repeated --arms cyclic six sparse auto tiled trained copy
python3 -B "$d/panel.py" "$d/evidence/training-v1.jsonl" --replay
python3 -B -m unittest discover -s "$d" -p test_panel.py
```

Use fresh output paths. Each registered training directory contains
`native.json` and headerless little-endian `rows.bin` with three u64
words per triple. The directory names are `l4-pilot-ontology` and
`l4-pilot-citations`. The driver checks each dump hash and ledger
replay needs no original data.

## Second design for sparse relations

The first sparse directory pointed at a canonical edge ordinal. For
a predicate with R rows and E edges its inverse addresses took up to
ceil(log₂ E) bits each and each address needed a prefix search to
recover the source row. The second design uses one cheaper membership
test to disambiguate a projected row pair.

```mermaid
flowchart LR
  A[Before, inverse edge ordinal] --> B[Search row ends for source]
  C[After, inverse row pair] --> D{Multiplicity in this column}
  D -->|Two| E[Both rows]
  D -->|One| F{Hot completion available}
  F -->|No| G[Probe cheaper canonical row]
  F -->|Yes| H[Read one bit]
  G --> I[Select one row]
  H --> I
  B --> J[Ascending global source IDs]
  E --> J
  I --> J
```

### Representation and probe objective

Keep the canonical sparse forward CSR and the degree columns. Partition
the sorted rows into blocks of eight and pad the final block with empty
rows. In each block choose four oriented pairs. A 24-bit permutation
maps the eight local paired positions back to their original ranks.
In column j store the pair ordinal of each incident row, repeated for
both members when both match. A counting scatter over the chosen
paired order writes these lists already sorted. The pair ordinal takes
at most ceil(log₂(4 ceil(R / 8))) bits, with zero-width packed columns
allowed. The decoder collects hits into a 64-bit word covering eight
consecutive blocks, so arbitrary pairing inside a block preserves
ordered output and alignment with the other word intersection paths.

Each repeated pair has exactly two members because the input was
deduplicated. A singleton selects exactly one member. The first member
is probed in the canonical CSR, and a negative answer proves the second
member is present. A padded row always fails this probe. The decoder
can skip even the probe for a column with a stored completion bit per
reference. This explicit low-bit copy is the only additional replica
stream. Most of the row identity remains exposed in the navigation
stream even when no low bits are copied.

For a row i with adjacency set Aᵢ let wᵢ be zero for padding, otherwise
two packed prefix accesses plus floor(log₂ |Aᵢ|)+1 binary-search
steps. This upper bound prices every packed access as one unit. Let
nⱼ be the forecast number of reverse requests to column j. For rows
a and b the cost of the cheaper orientation is exactly

```text
c(a,b) = min(wₐ,wᵦ) Σⱼ nⱼ [j ∈ Aₐ Δ Aᵦ].
```

The indicator is one exactly when a request needs a membership test.
Both orientations have the same set of such requests. For a set X of
unpaired local rows, fix the first a and minimize c(a,b) plus the
optimum on X without a and b over the possible partners b. Induction
on |X| proves the resulting matching minimizes the stated probe bill.
There are at most 256 subsets and 105 complete pairings. Computing the
pair costs by merging sorted row lists costs O(8 E) over all blocks.
The subset recurrence takes O(8² 2⁸) per block as a loose bound. The
algorithm does no global permutation sort. Pairing correctness and
price optimality were separately checked on 4,096 weighted blocks by
enumerating all 105 possibilities for every block.

The optional completion heuristic runs after choosing pairs. For a
column of degree d it prices d low bits and one eight-byte directory
record against the estimated avoided probes minus d accesses. The
sorted directory maps hot columns to bit offsets. It has a binary
search cost even on misses. Local pricing excludes this shared cost,
padding and tie effects. The matching theorem covers the probe bill
before completion. It gives no optimum for the combination.

Graph reordering for compression has extensive prior work, including
[Dhulipala et al.](https://www.kdd.org/kdd2016/papers/files/rpp0883-dhulipalaAemb.pdf).
[Web graph list merging](https://arxiv.org/abs/1006.0809) groups
neighbor lists and uses membership information. The distinction under
test is reconstructing the member from multiplicity and one opposite
membership probe, then minimizing precisely that probe bill. Symmetric
difference and minimum-cost matching by themselves are established.

### Second training panel

The [second ledger](../bench/vldb/unified/adaptive/evidence/pairs-v2.jsonl)
uses `561430479da4a0640770f24bce0743e94498eda2`. All 72 starts
finished with matching digests. No canonical payload or forward read
count changed between the sparse and paired arms for any graph.
Reverse bytes below cover the same 96 requests per start. Medians
pool the two starts. Training and timed request seeds differ. Both
use the same high-frequency choices and both are development data.

| Input | Arm | Image bytes | Explicit replica bytes | Reverse bytes | Reverse p50 µs | Reverse p99 µs | Build ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | Six control | 4,725,300 | 3,721,097 | 91,848 | 1.12 | 3.96 | 16.89 |
| Ontology | Sparse | 454,363 | 0 | 539,009 | 0.71 | 46.75 | 3.33 |
| Ontology | Adjacent | 464,880 | 0 | 247,505 | 0.42 | 15.29 | 4.31 |
| Ontology | Matched | 464,880 | 0 | 229,179 | 0.46 | 13.54 | 8.23 |
| Ontology | Trained pairs | 464,880 | 0 | 228,197 | 0.42 | 13.25 | 9.57 |
| Ontology | Complete hot columns | 473,143 | 2,352 | 204,125 | 0.46 | 8.62 | 10.16 |
| Citations | Six control | 13,898,509 | 12,343,061 | 94,108 | 1.40 | 17.04 | 63.31 |
| Citations | Sparse | 1,689,367 | 0 | 2,971,187 | 5.19 | 255.29 | 14.27 |
| Citations | Adjacent | 1,478,272 | 0 | 1,577,735 | 3.33 | 116.75 | 14.82 |
| Citations | Matched | 1,478,272 | 0 | 1,439,734 | 2.98 | 99.67 | 24.53 |
| Citations | Trained pairs | 1,478,272 | 0 | 1,355,804 | 3.46 | 87.58 | 25.97 |
| Citations | Complete hot columns | 1,513,349 | 17,248 | 967,791 | 2.19 | 41.92 | 27.47 |

Pairing reduced logical reads in these two real inputs. It added
10,517 bytes on ontology, cost more to construct than sparse slots,
and still trailed the six-order control for citation reverse latency.
On the generated random graph, completion increased logical reverse
traffic from 109,298 to 113,053 bytes. The lookup directory matters.
The arm with the fewest modeled probes need not have the lowest wall
time. These results do not select a new default.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_pairs" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations dense hubs random repeated \
  --arms six sparse adjacent matched trained_pairs complete
python3 -B "$d/panel.py" "$d/evidence/pairs-v2.jsonl" --replay
```

## Third design using two partial projections

Can we remove a bit from **both** directions while avoiding the cost
of a full inverse slot address? Matrix kind 3 divides each sorted axis
into consecutive pairs, padding the final one with an empty endpoint.
For an edge with local ranks (i,j), append j div 2 to row i and
i div 2 to column j. Keep the two degree columns. One counting scatter
still suffices. Repeated pair labels stay in place. The two lists now
supply the row and column sums of each binary 2×2 cell.

```mermaid
flowchart LR
  A[Before, full row and paired column] --> B[Direct or probe]
  D[After, two partial projections] --> E{Label multiplicity}
  E -->|Two| F[Emit both]
  E -->|One| G{Shared correction}
  G -->|Present| H[XOR with origin low bit]
  G -->|Absent| I[One probe in other projection]
  F --> J[Ordered local mask]
  H --> J
  I --> J
```

### Conditional uncertainty and one-probe decoding

Number cells by the four-bit mask whose bit 2a+b denotes local
position (a,b). Enumerating the sixteen possibilities gives fifteen
different signatures of row and column sums. Only 6 and 9 have the
same signature, two copies of (1,1). This is the classic binary
matrix interchange of [Ryser](https://www.cambridge.org/core/journals/canadian-journal-of-mathematics/article/combinatorial-properties-of-matrices-of-zeros-and-ones/4BE766CCFDF1704C196AA182C0C5EC88).
Given both projections and k such ambiguous cells, the choices are
independent. Each flip preserves both sorted projections, and every
other cell is forced. There are exactly 2ᵏ possible relations, so a
fixed-size supplementary code requires at least k bits. In a shared
canonical enumeration, one bit per ambiguous cell suffices. This
argument excludes the price of locating that bit during random access.

A singleton ordinarily tests for the origin's pair label in the
lower opposite endpoint list. A hit predicts the lower member and a
miss the upper. Exactly five shapes fail this rule for at least one
singleton direction. In 6 and 14 return the origin's low bit XOR 1.
In 9, 11 and 13 return the origin's low bit. The same correction works
in either direction. The
[exhaustive test](../bench/vldb/unified/adaptive/matrix/margins.rs)
checks every singleton in both directions in every cell. Recording
three additional shapes trades extra space for a single existence
probe on unrecorded singletons. If a pair label occurs twice, both
members match and no probe or correction is needed.

A two-list merge of each paired row creates the exceptional keys
in order in O(E) time. For R rows, C columns and K corrections, the
extra bytes for a nonempty table are

```text
B(K, width of largest flattened cell key)
+ B(K, width of largest flip)
+ 8 (ceil(R/128) + ceil(C/128)).
```

A cell key is (i div 2) ceil(C/2) + (j div 2). The final two bitsets
say which endpoint pairs have any exceptional cell. If either test
fails, skip the O(log(K+1)) key search. A zero-length table takes
only five bytes. The ordinary existence probe costs O(log(d+1)) for
opposite degree d. The ledger charges both partial projections and
their degree columns as payload because neither alone suffices in
general. Keys and bitsets are navigation, flips are payload. The two
streams overlap substantially in information. Zero explicit replicas
does **not** establish a single information-theoretic copy. Every
comparison below uses the full image price.

### Third training panel

The [third ledger](../bench/vldb/unified/adaptive/evidence/margins-v3.jsonl)
uses `19e17cf6e0adb320cdb5d6a9f05582aab1243780`. All 48 process starts
finished with matching operation counts and digests. Medians pool two
starts, and the logical byte charges cover 96 requests each per start.

| Input | Arm | Image bytes | Forward bytes | Reverse bytes | Forward p50 µs | Reverse p50 µs | Build ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | Matched | 464,880 | 65,057 | 229,179 | 0.21 | 0.54 | 8.32 |
| Ontology | Margins | 448,549 | 76,143 | 263,912 | 0.29 | 0.83 | 4.48 |
| Citations | Matched | 1,478,272 | 188,706 | 1,439,734 | 0.50 | 3.71 | 25.23 |
| Citations | Margins | 1,429,041 | 481,178 | 1,744,333 | 2.56 | 3.96 | 18.04 |

The two projections cost 9.344 and 4.490 bytes per triple including
the corresponding shared dictionaries. The improvement over pairing
was small. Forward traffic on citations rose 2.55 times, and both
directions slowed down. Low conditional uncertainty alone provided
little practical benefit here. The random case moved from 5,421,132
to 5,233,520 image bytes but its forward median rose from 0.17 to
0.83 µs. Complete, hub and repeated graphs had no corrections and
improved both directions over paired reverse. Their images still
occupied 2,255,100, 4,608,092 and 3,348,700 bytes respectively, much
larger than the first tiled images.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_margins" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six sparse matched margins
python3 -B "$d/panel.py" "$d/evidence/margins-v3.jsonl" --replay
```

## Fourth design using selected runs of exact labels

The third reader spent extra accesses on both exception lookup and
opposite probes. The fourth drops the exception map entirely. It keeps
both partial projections, then completes the low labels in chosen
consecutive runs of endpoint pairs. Each selected pair supplies every
missing low bit for its two endpoint lists. All selected bits count
as replicas, including the ones needed to disambiguate matchings.

```mermaid
flowchart LR
  A[Before, two projections] --> B[Search shared correction keys]
  B --> C[Otherwise probe projected endpoint]
  D[After, same projections] --> E{Endpoint selected}
  E -->|Yes| F[Read full targets directly]
  E -->|No| G{Singleton target pair}
  G -->|No| H[Emit both]
  G -->|Yes| I{Lower opposite endpoint selected}
  I -->|Yes| J[Probe exact original ID rank]
  I -->|No| K[Probe original pair rank]
```

### Exact coverage condition

An unselected singleton asks the lower candidate's list whether it
contains the origin. A selected opposite endpoint answers this
question on the exact rank. Otherwise it tests only the origin's pair.
Both hits and misses are decisive with an exact rank. When both
endpoints are unselected, the third design's sixteen-case proof
characterizes the five failure shapes. Consequently the new reader
is correct in both directions **if and only if** at least one of the
two endpoint pairs is selected in each occupied cell of shape 6, 9,
11, 13 or 14. The necessity concerns this particular one-probe rule.
A reader that probes both candidates has a different feasible set.

### Physical price and solver

Matrix kind 4 appends two arrays of runs. For each axis a four-byte
count precedes sorted records of three little-endian 32-bit integers.
A record gives the first selected pair, the exclusive end and a signed
byte displacement. A maximal selected interval whose edge ordinals
span [a,b) stores ceil(b/8) − floor(a/8) contiguous low bytes. For
ordinal k, read bit k mod 8 of byte floor(k/8) plus the displacement.
The displacement is the number of preceding low bytes minus floor(a/8).
Each interval adds at most two partially occupied bytes. With at most
ceil(E/4) runs per direction and E below 2³² the displacement fits
i32. Opening checks interval order and bounds, recomputes displacement
and reads exactly the required low bytes. It performs no replanning.
After the two fixed length fields, an interval costs exactly

```text
12 + ceil(b/8) − floor(a/8) bytes.
```

Let xᵢ indicate whether pair i is selected. Add a hard coverage clause
xᵣ ∨ x꜀ for each of the five exceptional shapes. Row decisions are
positive cut events, column decisions negative. Each hard clause is
one directed arc from the column vertex to the row vertex. Let [aᵢ,bᵢ)
be the edge span of pair i. With virtual unselected endpoints just
outside each axis, charge the following for stored-byte price B,
construction price A per emitted record and price Hᵢ for the forecast
work of leaving pair i unselected.

```text
B (floor(bᵢ/8) − floor(aᵢ/8)) xᵢ
+ (12B + A) xᵢ (1 − xᵢ₋₁)
+ B [bᵢ mod 8 ≠ 0] xᵢ (1 − xᵢ₊₁)
+ Hᵢ (1 − xᵢ).
```

The first term telescopes across each selected run. The second charges
the record once, and the third rounds up only its final byte. The last
term uses the sum, over singleton labels in that pair, of the training
visits to their fixed endpoints times 7r + d + m. It approximates the
saving from avoiding one opposite word and its decode and miss, less
reading one low byte. It omits variable search depth, amortization
across labels and the run-directory search. This is a forecast model.
The physical byte terms are exact.

Unary terms use terminal arcs. Adjacent choices have the same sign
so each transition takes one ordinary directed arc. Every feasible
selection therefore induces a cut of its price and every finite cut
induces a selection with exactly that price. Selecting all pairs is
always feasible and costs less than 2⁶¹ for the permitted dimensions
and u16 prices. Clipping any Hᵢ at 2⁶¹ preserves the optimum. With
A and all Hᵢ zero and positive B, the result minimizes the complete
image size for this fixed reader, ordering, pairing and record format.
It need not outperform the third layout or other pairing choices.

The [solver](../bench/vldb/unified/adaptive/matrix/cover.rs) builds
the graph with O(R+C) vertices and O(R+C+K) arcs in O(E+R+C) time,
then applies a general blocking-flow algorithm with the conservative
O(V² M) bound for V vertices and M arcs. Augmenting paths use a heap
stack. Scanning a selected endpoint requires O(log(L+1)) to find the
run in a directory of L runs followed by direct adjacency access.
An unselected singleton needs an opposite run search and an
O(log(d+1)) membership probe as well. Selected and unselected readers
still emit ordered masks to the same intersection and count paths.

Binary graph cut energies are established, as are partially materialized
adjacency views such as [A+ indexes](https://arxiv.org/pdf/2004.00130#page=6).
The specific result to examine is the necessary and sufficient
one-probe coverage condition together with exact joint pricing of
the physical completion runs. The
[oracle](../bench/vldb/unified/adaptive/matrix/cover_tests.rs)
evaluates unselected probes against the actual endpoint lists and
prices serialized records. It checks all 64 selections on each of
4,096 small matrices and compares the best feasible price to the cut.
A separate test sends an augmenting path through 65,536 vertices.

### Fourth training panel

The [fourth ledger](../bench/vldb/unified/adaptive/evidence/cover-v4.jsonl)
uses `ca7148fc5ec8c698ceeb7c7be0d79faee9630255`. All 72 starts finished
with matching answer digests. Cover minimizes bytes alone, trained
uses the forecast above, and dual selects every pair without running a
solver. Dual therefore stores both complete adjacency directions and
charges all low bytes. Its remaining high labels are still classified
as shared payload. Use the full image size for comparisons.

| Input | Arm | Image bytes | Run bytes | Low bytes | Forward p50 µs | Reverse p50 µs | Build ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | Cover | 443,181 | 1,848 | 4,810 | 0.33 | 0.38 | 216.12 |
| Ontology | Trained | 445,416 | 432 | 8,461 | 0.29 | 0.29 | 217.41 |
| Ontology | Dual | 454,521 | 120 | 17,878 | 0.21 | 0.29 | 5.22 |
| Citations | Cover | 1,430,170 | 2,940 | 2,463 | 2.50 | 4.25 | 48.20 |
| Citations | Trained | 1,483,224 | 14,724 | 43,733 | 1.00 | 1.56 | 56.14 |
| Citations | Dual | 1,512,993 | 24 | 88,202 | 0.54 | 0.77 | 17.97 |

Training halved the number of low bytes compared with dual on both
inputs but saved only about 2% of total image bytes. Citations still
required 735,384 logical bytes for 96 reverse requests against 607,244
for dual. Construction on ontology took over forty times as long as
dual. On random data the minimum-byte cover saved 249,849 bytes but
took 236 ms to build against 70 ms and its forward median was 0.83 µs
against 0.17 µs. A better solver alone cannot fix the small fraction
of total storage affected by low-bit completion.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_cover" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six matched margins cover trained_cover dual
python3 -B "$d/panel.py" "$d/evidence/cover-v4.jsonl" --replay
```

### Eliminating independent decisions before building the cut

The long chains were especially costly on ontology. Only pairs touching
a failed singleton probe need a graph vertex. Between these retained
pairs, fix the two endpoint decisions x and y and minimize every
interior decision by a forward pass. Put a virtual zero decision
outside each end of each axis. In a segment, include the right unary
price and exclude the left, so every real unary is charged once.

For each possible left boundary state keep the accumulated costs
(U,V) of reaching the previous position unselected or selected.
The starting cost is zero for the chosen state and infinity for the
other. At the next pair let D be the integer byte term times B,
P be B when its start has a partial preceding byte and zero otherwise,
T be 12B + A, and H the forecast cost of skipping it. Update by

```text
U' = H + min(U, V + P)
V' = D + min(U + T, V).
```

This recurrence enumerates the only two possible predecessors.
It stores four predecessor bits in one byte per pair, one for each
combination of left boundary state and ending state. The final
segment ends at a virtual zero pair. Prices H above T + D + B
can be clamped to T + D + B + 1 because selecting that pair costs
at most T + D + B extra and never violates a coverage constraint.
This also bounds accumulated costs under the u32 edge limit.

For a segment with retained endpoints, the four costs are a, b, c, d
in order 00, 01, 10, 11. Each transition table is submodular because
charging a change has nonnegative cost. Their sum is submodular.
Minimizing interior variables preserves this property. In particular,
take optimal interior assignments for boundaries 01 and 10. Their
coordinatewise minimum and maximum give feasible witnesses for 00
and 11, whose combined cost is at most b+c. Thus a+d ≤ b+c.
An equivalent graph charge for the segment is

```text
a + (c−a) x + (d−c) y + (b+c−a−d) y (1−x).
```

Negative unary differences become positive fees on the opposite
assignment plus a constant. The last coefficient is nonnegative.
One directed link and two unary charges therefore replace the entire
segment. A virtual boundary leaves at most one unary charge. After
solving the reduced cut, unwind each segment in reverse using its
two boundary states and the predecessor bits. This proves equal
optimum price. Tied choices can produce different images and reads.

For K exceptional cells the graph now has at most 2K+2 vertices and
O(K+1) arcs. The linear passes over E edges and R+C endpoints remain.
The builder still holds overlapping streams, degree arrays and pair
state. This change does not give an external-memory bound.

The [reduced solver ledger](../bench/vldb/unified/adaptive/evidence/transfer-v4.jsonl)
uses `406c2571c855f3ea6cae50b993b7e9587afc35a2`. All 48 starts finished,
and the small reader and price oracle still passed. The minimum-byte
image price matched the prior solver for every case. On ontology the
chosen solution moved 96 bytes from low labels to run records. The
trained citation solution used seven fewer bytes at its forecast
objective. The ledger does not directly measure the objective value.

| Input | Cover before ms | Cover after ms | Trained before ms | Trained after ms | Dual after ms |
|---|---:|---:|---:|---:|---:|
| Ontology | 216.12 | 13.31 | 217.41 | 12.25 | 4.51 |
| Citations | 48.20 | 25.18 | 56.14 | 26.46 | 25.96 |
| Random | 235.52 | 82.42 | 377.98 | 91.53 | 68.85 |
| Repeated | 50.78 | 49.56 | 54.55 | 48.46 | 44.77 |
| Complete | 33.68 | 32.75 | 53.11 | 43.22 | 46.51 |
| Hubs | 59.73 | 55.79 | 74.55 | 61.84 | 58.05 |

These medians come from two separate training panels on a shared
host. Even the unchanged dual citation control moved from 17.97 to
25.96 ms. Timing ratios here motivate further experiments. The
structural claim is the reduction in graph size and preservation of
the minimum objective.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_transfer" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six cover trained_cover dual
python3 -B "$d/panel.py" "$d/evidence/transfer-v4.jsonl" --replay
```

## Fifth design using shared target lists and segmented occurrences

The fourth design saved about 2% of total storage by optimizing the
last bit of otherwise overlapping coordinates. The fifth replaces
those projections. Each source band has one sorted dictionary of its
distinct targets. For each target, store a segment of increasing
local source numbers, one number per edge. This is a complete
canonical payload. An inverse route names the occupied bands per
target. A query can test two local subjects against the same occurrence
stream without decoding a target ID.

```mermaid
flowchart LR
  A[Before, row and column pair labels] --> B[Coverage cut and completed runs]
  C[After, sorted ranked pairs] --> D[Boundary histogram]
  D --> E[Choose a source band width]
  E --> F[Use consumed target slots as temporary column links]
  F --> G[Distinct targets and segmented local row bits]
  F --> H[Occupied source bands per target]
  G --> I[One-row equality or two-row intersection]
  H --> J[Locate target in each band]
  J --> G
  G --> K[Reverse local row extraction]
```

### Construction invariant

For a predicate of E distinct ranked pairs, put every 2ᵇ consecutive
rows in a band, with b chosen from zero through ten. For G bands,
C distinct targets and L distinct (band, target) pairs, store L target
ranks in band order, increasing within each band. Emit each target's
nonempty segment of local row ranks in order. Its final edge has a
terminal bit. Each consecutive 64 edges occupy one terminal word and
b bit planes of 64 bits. A chunk may cross several band boundaries.
Two cumulative columns locate band edge spans and target spans, and
one column holds cumulative terminal counts at chunk ends.

For each target, store its increasing list of occupied band ranks and
a cumulative column of list ends. All cumulative columns except chunk
terminal counts use the positive-degree subtraction described earlier.
The target rank and segment containing an edge determine its object,
and the band and b bit planes determine its subject. Every edge has
one such location. The inverse route contains real information, up to
L ceil(log₂ G) bits before padding. At b = 0 it exposes full source
IDs by rank, effectively duplicating the adjacency. We charge the
entire route even in that case and retain no hidden endpoint lists.

Once local ranking is complete, scan the consumed pairs backwards.
Prepend each pair's slot to its target's chain, replacing the slot's
target field with the old head. The head table identifies the target.
Because the input is sorted by source, traversing a chain gives strictly
increasing source ranks. Consecutive band changes identify exactly
the distinct (band, target) entries, so this same reverse pass also
counts the edges and distinct entries in each band. Prefix sums reserve
their output intervals. Traverse chains in increasing target order.
Append one local number per edge and mark a terminal on the last
entry in each band. At each terminal append the target to its band
and the band to the target's inverse route. The two orders follow
from traversal order alone. No second triple sort, edge-sized array
of next pointers or temporary file is needed here. Time after choosing
b is O(E (b+1) + R + C) for R rows. Temporary head and cursor arrays
cost O(C+G) words. Unpacked output lists, the consumed input and
predicate grouping still require linear memory. This timing does not
establish a streaming billion-triple build.

### Pricing all widths from the sorted input

For consecutive sources i and k of the same target, their band ranks
differ exactly when the highest set bit of i XOR k is at least b.
Add one histogram entry at that bit, saturating at the largest tested
b. Put each first occurrence at the largest b. The suffix sum at b is
then precisely L for that width. Weighting each update by the target's
training visits also counts every forecast reverse-band visit. This
takes O(E+C+number of widths) time with one previous rank per target.
The independent [census](../bench/vldb/unified/adaptive/band_census.py)
uses explicit set unions without this histogram.

Let F(n,m) = B(n, bit_length(m)), where zero has width zero.
For T = ceil(E/64) the entire matrix image in bytes is

```text
2 + F(G,E−G) + F(G,L−G) + F(C,L−C)
  + F(L,C−1) + F(L,G−1) + F(T,L) + 8 T (b+1).
```

The two bytes encode matrix kind 5 and b. The maxima of all six
columns are exact. Every axis endpoint is active, and cumulative
columns end at their totals. In addition to the two inverse columns,
the target-span column and chunk cumulative counts are charged as
navigation. Terminal bits and all bit-plane padding count as payload.
The minimum-byte policy minimizes this full expression over the
tested widths. Ties prefer fewer source bits.

The balanced policy adds a synthetic build fee per dictionary entry,
a forward scan estimate and a reverse search estimate. For a band
with edge interval [a,z) and total row demand n, the forward estimate
charges n (ceil(z/64) − floor(a/64)) chunks. Per chunk it charges
b+1 word reads and decodes plus a combined line and page penalty.
Let w denote integer bit length. Per forecast reverse-band visit it
charges 4 + w(ceil(L/G)) + 2w(T) words with decoding and a miss per
word. Row-demand and degree prefix sums allow all candidate forward
counts in O(R) total work across dyadic groups. The model ignores
early exit from equality tests, actual binary-search paths, reverse
local extraction and cache reuse. It has no wall-time optimality claim.

### Direct intersection inside an occurrence stream

A forward request forms an equality bit mask from each touched chunk
of local source planes. A match at position i points to the target
with ordinal equal to the number of terminal bits strictly before i.
The chunk prefix and a masked popcount give this ordinal. A bounded
request first binary searches the sorted targets in its own band and
selects terminal positions to trim its edge span. Reverse enumeration
finds the occupied bands of one target. In each band it binary searches
the target list, then selects the two bounding terminals by searching
chunk counts. Reading local row positions inside that range reconstructs
the ordered sources. Reverse enumeration therefore costs
O(h (log(L+1) + log(T+1)) + z (b+1)) for h touched bands and z
occurrences inspected after the initial axis searches. For a forward
span touching q chunks with z matches the cost is O(q (b+1) + z)
after locating the bounds. Repeated forward scans may inspect a whole
band once per active subject, up to 2ᵇ visits. The meter counts each.

Consider two rows of one band, lower first, with equality masks A
and D. Let T be the terminal mask, interpreted as one little-endian
bit string over the band. In each target segment A contains zero
or one bit. If no bit is present, subtracting A leaves that segment
unchanged. If the bit is at a and the segment ends at t, subtracting
2ᵃ from 2ᵗ changes exactly positions a through t. The borrow cannot
escape the segment. Therefore

```text
common = ((T − A) XOR T) AND D.
```

The D mark comes at or after the A mark whenever both exist because
the segment is sorted by source. The expression has exactly one bit
for each common target. A single borrow across 64-bit chunks implements
subtraction even if one segment covers many chunks. Population counts
give the intersection cardinality without target IDs, row buffers or
ordering work. For enumeration, rank only the surviving D marks.
Two tails from different bands or predicates use the existing ordered
word or ID merge. Every occurrence and propagation is on the query
path. The procedure needs no stored pairwise intersections.

[Banded list merging](https://arxiv.org/pdf/1006.0809#page=6),
[vertical bit scans](https://www.cs.albany.edu/~jhh/courses/readings/li.sigmod13.scan.pdf#page=5),
[bit-sliced arithmetic](https://www.cs.umb.edu/~poneil/SIGBSTMH.pdf)
and [carry propagation across bit streams](https://www2.cs.sfu.ca/~ashriram/papers/2012_HPCA_Parabix.pdf#page=5)
all have precedents. The narrower questions are whether an ordered
segmented incidence representation permits this direct join across
two endpoint tests, and whether the histogram can choose a useful
physical width after paying all navigation costs. The subtraction
identity alone is no priority claim.

### Fifth training panel

The [fifth ledger](../bench/vldb/unified/adaptive/evidence/bands-v5.jsonl)
uses `72ba9a87fa259f81b9da421b04426812bfda1c76`. All 84 process starts
finished. The two added operations compare counts for adjacent ranks
in the same predicate. Pair each sampled subject rank i with i XOR 1
when possible, otherwise its predecessor or itself. This is intentionally
favorable for the compressed operator. The materialized path collects
the first list, charges its buffer and merges with the second. All
digests agree. The earlier independent random tail pairs remain in
the ledger. The [census](../bench/vldb/unified/adaptive/evidence/band-census-v5.json)
reproduced all four real-input image prices, including the choices
of the weighted model.

| Input | Arm | Image bytes | Navigation bytes | Build ms | Forward µs | Reverse µs | Random count µs | Adjacent count µs | Materialized µs |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology | Dual | 454,521 | 120 | 3.76 | 0.21 | 0.33 | 0.29 | 0.29 | 0.54 |
| Ontology | Minimum | 316,506 | 64,264 | 7.74 | 0.62 | 0.83 | 0.75 | 0.62 | 1.21 |
| Ontology | Balanced | 323,154 | 80,536 | 9.88 | 0.42 | 0.83 | 0.54 | 0.46 | 0.90 |
| Ontology | b = 4 | 351,042 | 120,104 | 6.26 | 0.25 | 0.79 | 0.29 | 0.25 | 0.56 |
| Citations | Dual | 1,512,993 | 24 | 21.68 | 0.54 | 0.81 | 0.92 | 0.83 | 1.42 |
| Citations | Minimum | 928,674 | 137,808 | 37.83 | 4.79 | 4.62 | 7.75 | 4.65 | 9.85 |
| Citations | Balanced | 1,007,890 | 186,592 | 39.82 | 2.88 | 8.04 | 4.42 | 2.33 | 5.79 |
| Citations | b = 4 | 1,427,562 | 518,680 | 23.44 | 0.71 | 11.71 | 1.00 | 0.38 | 1.71 |

Query figures are pooled medians. Ontology's minimum image plus
dictionary occupied 536,037 bytes or 7.497 bytes per triple. Citations
used 1,083,878 bytes or 3.072 bytes per triple. These are 51.33% and
69.99% below the corresponding measured native training snapshots.
The citation minimum used b = 10 with 122,822 target entries over
352,807 edges. Its PSO and POS scans took median 99.3 and 38.4 ms,
against 7.8 and 5.4 ms for dual. Narrowing to b = 4 helped the forward
path but its reverse path inspected 5,259,117 logical bytes for 96
requests. The direct adjacent count for this narrow layout used
84,629 bytes against 350,191 for the materialized merge. The benefit
does not extend automatically to other row pairs.

The random minimum used 4,964,524 bytes compared with 5,452,472 for
dual. Its reverse median rose from 0.54 to 3.21 µs. Repeated, complete
and hub inputs used 910,938, 784,650 and 1,358,298 minimum bytes,
all larger than the first tiled images. On the complete graph the
direct adjacent count took 1.88 µs against 26.29 for the materialized
merge, while random-pair counts took 13.52 µs against 7.96 on dual.
These are uncontrolled shared-host training diagnostics. They provide
no evidence of native throughput, HTTP latency or cold storage I/O.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_bands" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six matched dual bands balanced band4 band7
python3 -B "$d/band_census.py" "$new_bands" "$new_census" --input "$registered_dumps"
python3 -B -m unittest discover -s "$d" -p test_panel.py
```

## Sixth design using partial addresses for reverse traversal

A reverse hit in the fifth design paid one binary search on targets
and two selects on terminal counts. Because the inverse route already
certifies membership, the sixth design can determine the first
occurrence by one search on a small sample. The canonical stream
and all forward operations remain unchanged at a fixed band width.

```mermaid
flowchart LR
  A[Before, inverse band ID] --> B[Search band target list]
  B --> C[Select two segment boundaries]
  D[After, band ID and low position bits] --> E[Search sampled target fences]
  E --> F[Reconstruct first occurrence]
  F --> G[Find next set terminal bit]
  C --> H[Extract local row ranks]
  G --> H
```

Number occurrence slots from zero. Fix h = 2ᵏ and store the target
rank of each slot h−1, 2h−1, and so on strictly before the final slot.
For each target j in band g let a be its segment's first occurrence.
Its inverse record is now (g, a mod h). If this band's global edge
interval is [s,t), search sample indices from floor(s/h) through
floor((t−1)/h) **exclusive**, taking the first sample at least j or
the exclusive end on miss. The answer is floor(a/h). Every sampled
edge under consideration lies inside this band. All earlier samples
precede the first j and thus are smaller. If the block containing a
is tested, its final target is at least j. The last block needs no
comparison because the inverse entry guarantees j occurs within
the band. The rule still holds when a block crosses two bands, the
band lies entirely in one block, or j spans several blocks.
Combine that block number with the low bits and scan forward to
the first terminal at or after a. A target occurs at most 2ᵇ times
within a band. For a band of e edges this costs O(log(2+e/h))
sample accesses plus at most 1 + ceil(2ᵇ/64) terminal words.

Matrix kind 6 replaces the previous inverse tag column by

```text
1 + B(L, bit_length(G−1) + k) + B(floor((E−1)/2ᵏ), bit_length(C−1)).
```

The additional byte encodes k. For each b, evaluate every k from
zero through bit_length(E−1), preferring a larger k on an exact tie.
The fifth histogram yields every required L. Apply the same byte
minimum over b, or force b to isolate the address effect. The
[implementation and tests](../bench/vldb/unified/adaptive/bands/inverse.rs)
check all sampling widths across 256 differently sized sets of five
unaligned bands. The construction fills each sample once when writing
a target segment. Sampling, binary search and split addresses are
established. Their use here depends on a certified positive in an
ordered occurrence stream with no inter-band padding.

The [sixth ledger](../bench/vldb/unified/adaptive/evidence/anchors-v6.jsonl)
uses `88ba1ee4a91e9fe938288059aec0a830c75f2f6a`. All 96 starts passed.
The fixed-width controls retained identical payload sizes and logical
forward traffic. Citation minimum-width addressing used b = 10 and
k = 5. It added 97,438 bytes. Reverse bytes cover 96 requests per
start. Latencies and whole scans are pooled medians.

| Input | Layout | Image bytes | Reverse bytes | Reverse µs | POS ms |
|---|---|---:|---:|---:|---:|
| Ontology | Minimum bands | 316,506 | 538,731 | 0.79 | 12.0 |
| Ontology | Minimum with addresses | 345,976 | 379,792 | 0.50 | 3.8 |
| Citations | Minimum bands | 928,674 | 2,124,892 | 4.50 | 35.9 |
| Citations | Minimum with addresses | 1,026,112 | 1,757,750 | 2.02 | 14.9 |
| Citations | b = 4 | 1,427,562 | 5,259,117 | 11.54 | 91.8 |
| Citations | b = 4 with addresses | 1,631,384 | 1,804,413 | 2.90 | 20.0 |
| Citations | Dual | 1,512,993 | 607,244 | 0.79 | 7.7 |
| Random | Minimum bands | 4,964,524 | 315,342 | 2.52 | 234.9 |
| Random | Minimum with addresses | 5,573,740 | 165,790 | 0.98 | 63.2 |

On random data the addressed image exceeded the 5,452,472-byte dual
control. Narrow b = 4 on citations also lost to dual in both size and
reverse latency. Wide bands retain the expensive forward scans. Neither
new design changes the experimental default.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_addresses" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six dual bands anchors band4 anchor4 band7 anchor7
```

## Seventh design using selective row masks

Wide source bands make forward access expensive. Matrix kind 7 keeps
the sixth design's inverse route and appends optional support masks for
individual source rows. While traversing each temporary target chain,
consume its next pointer and replace that dead field with the new
occurrence position divided by 64. The consumed input is still in
source order. The chunk numbers within any source row are monotone
because occurrences were placed in target order. One pass over that
array now supplies exact row support without any additional edge-sized
array or sort.

```mermaid
flowchart LR
  A[Before, visit every chunk in the band] --> B[Plane equality]
  C[After, consume one target chain link] --> D[Replace it by occurrence chunk number]
  D --> E[Price support summaries in source order]
  E --> F[Skip ranges with no candidate]
  F --> G[Check intervening terminals if a borrow is live]
  G --> B
```

For a band intersecting M occurrence chunks, a row can have no mask or
one bit per 2ᵈ consecutive chunks, anchored at the band's first chunk.
A bit is set precisely when some chunk in its range contains the row.
A mask occupies W(d) = ceil(M/(64·2ᵈ)) words. Consider every d from
zero through the first with W(d)=1. Further coarsening cannot improve
coverage or size. Adjacent selected rows at the same d share one
16-byte descriptor containing two u32 row bounds and one u64 combining
the shift and first word offset. Runs stop at band boundaries. Charge
four bytes for the record count even if every mask is absent. Opening
reconstructs expected offsets from the encoded band ends and validates
all run boundaries.

For a row with demand n let q(d) be the exact number of chunks remaining
after applying the mask. Set Q = 8r + decode and J = (b+1)Q + miss.
The modeled cost of skipping the mask is n M J. With a mask the local
price is n q(d) J + W(d) (8B + nQ), for storage price B. Opening a
run adds 16B plus the record construction charge. The model prices
one sequential mask read and full plane tests. Actual lookups may
reread mask words, search a directory and stop plane tests early.
The profiler charges those operations directly. The model covers
single-row scans and excludes pair-query demand.

The dynamic program retains the cheapest prefix cost per final state.
For the absent state use the cheapest predecessor. For a mask compare
the predecessor in that same state with the cheapest predecessor plus
the opening charge. These are all valid ways to continue a run or start
one. Induction gives the minimum modeled price. Precomputing the cheapest
predecessor once per row makes each transition constant-time. With D
candidate levels this takes O(D (E+R)) time including pricing and
O(2ᵇ D) temporary state for one band, beyond the final masks. The
[price oracle](../bench/vldb/unified/adaptive/bands/pruning.rs)
exhausts 256 state assignments on 512 small cases.

A direct two-row join can skip a chunk only if **both** row summaries
exclude it. Use the union of their surviving ranges, or scan all if
either lacks a mask. A previous subtraction borrow crosses a skipped
gap if and only if no terminal occurs in that gap. Both rows are
absent there, so no new borrow can originate, and the first terminal
would cancel an incoming one. Equality of the cumulative terminal
counts before and after the gap tests that condition. The cross-chunk
fixture has 1,024 sources and contains both a long shared segment and
a gap containing a terminal between unequal targets.

The [seventh panel](../bench/vldb/unified/adaptive/evidence/pruned-v7.jsonl)
uses `38c97b072096863a5d81bc50c80432795041dc4c`. All 96 starts passed.
The catalog arm assumes one visit per row. Pruned uses the training
trace. Both retain exactly the corresponding addressed arm's payload
size and measured reverse traffic. The 96 forward requests per start
expose a substantial difference between the two demand assumptions.

| Input | Arm | Image bytes | Forward bytes | Forward µs | Reverse µs | PSO ms | Build ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | Addresses | 345,976 | 194,226 | 0.67 | 0.50 | 21.8 | 7.19 |
| Ontology | Catalog | 737,820 | 87,770 | 0.29 | 0.52 | 4.9 | 8.74 |
| Ontology | Pruned | 410,212 | 165,642 | 0.62 | 0.54 | 21.3 | 11.02 |
| Citations | Addresses | 1,026,112 | 1,626,767 | 5.46 | 2.10 | 104.6 | 30.40 |
| Citations | Catalog | 1,808,244 | 482,143 | 1.52 | 2.06 | 16.3 | 35.66 |
| Citations | Pruned | 1,156,252 | 1,097,295 | 4.15 | 2.04 | 113.6 | 37.86 |
| Citations | Dual | 1,512,993 | 192,857 | 0.54 | 0.83 | 5.8 | 16.77 |

The catalog arm slowed the hub PSO scan from 25.6 to 29.1 ms while
adding 992,004 bytes. On the complete graph it chose no masks but
still paid four bytes of framing. Query-specific summaries have no
general space or latency advantage. These choices remain opt-in.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_masks" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six dual anchors catalog pruned anchor7 catalog7 pruned7
```

## Bounded input and source-ordered predicate fragments

The [streamed builder](../bench/vldb/unified/adaptive/streamed/mod.rs)
accepts a fallible iterator of **strictly** ascending SPO rows, an
optional scratch file, a positive row cap, a policy and its demand
function. It rejects duplicates, descending records and input errors
even across window boundaries. The ordinary slice builder retains
its set semantics by collapsing equal adjacent rows before invoking
this strict path. The file probe rejects incomplete 24-byte records.
Neither path writes to the supplied scratch file.

```mermaid
flowchart LR
  A[Before, full sorted source] --> B[Group every predicate at once]
  B --> C[One part per predicate]
  D[After, strict sorted row stream] --> E[At most cap rows per window]
  E --> F[Build compressed predicate fragments]
  F --> G[Sort fragment descriptors only]
  G --> H[Concatenate fixed source or fixed object tails]
  G --> I[Heap merge overlapping object orders]
```

Each window holds at most min(cap, 2³²−1) uncompressed rows. It groups
them by predicate and finishes each predicate with the requested
local representation. Retain the compressed output across windows.
Sort the completed fragment structures in place by predicate, first
subject, an indicator of multiple subjects and minimum object. For a
fixed predicate, subject ranges are nondecreasing. If several fragments
start at the same subject, all but possibly the last contain only that
subject. Their minimum objects are strictly increasing. A fragment with
additional subjects sorts after them even if its later subjects have
smaller objects. The key therefore recovers the exact predicate-local
stream order without storing a window ordinal or sorting edges again.

A fragmented image uses `TLTILE02` with the same byte accounts as
`TLTILE01`, allowing consecutive parts for one predicate. Opening
verifies that a repeated predicate has ordered disjoint source spans
or one shared boundary subject with strictly ordered object ranges.
The latter check may inspect that subject's occurrence stream.
A single-window build writes the original version and must match
the loaded control byte for byte.

For fixed (s,p), binary searches on fragment subject bounds restrict
the participating parts. Their objects concatenate in order. For fixed
(o,p), all candidate fragments may need testing. Their matches still
concatenate by ascending subject. Even when two fragments share a
boundary subject, the same object cannot occur there twice. This gives
ordered tails for both directions. Membership checks and intersections
that cross fragments use these actual global IDs. A single-part tail
retains its direct compressed operators. A full PSO scan can concatenate
all fragments. A full POS scan merges the object-ordered streams for
each repeated predicate. Other orders merge when a free field precedes
the predicate and a single predicate cannot be established. The reader
charges each heap insertion, buffered cursor and decoded head.

For N rows, window size W and F output fragments, temporary construction
space is O(W) beyond resident output for the tested addressed bands,
plus O(log F) stack for sorting the fragment descriptors in place.
A predicate occurring in f windows can have f separate local
dictionaries, and F can approach N on pathological input. Serialized
framing, duplicated local axes, in-memory vector capacity and all final
compressed fragments remain costs. The full output must fit memory.
This bounds the builder's input working set and eliminates its own
scratch spill. It does not bound total RSS by W or eliminate upstream
dictionary construction and initial source ordering.

The API and eighteen Rust tests are at
`b81422f31f9312ca9b5f1f378b59ef77becc1f77`. Tests include all 256
binary-coordinate relations in one-row windows, a source with over
4,100 objects, all six orders, seeks, ranges, mixed intersections,
malformed order, duplicate input and source errors.

### File and query training panels

The [file ledger](../bench/vldb/unified/adaptive/evidence/source-v8.jsonl)
and [query ledger](../bench/vldb/unified/adaptive/evidence/windows-v8.jsonl)
use `aaa59a09cb64136df89b65260bc5f29da1cff4b3`. All 24 file and 60
query processes completed. Each file process read a raw sorted u64
triple stream, timed building and writing separately, then compared
every SPO result of the in-memory index to a second pass over that
file. The loaded control first collected all triples. The streamed
arms used a 64 KiB reader. Each process used a fresh scratch file,
which stayed empty. Output files were measured and hashed separately.
The one-window streamed image equaled the loaded image for each case.
The query panel separately serialized and reopened each measured
layout before timed operations, with the input vector already resident.

| Input | Cap in rows | Parts | Image bytes | Build with reads ms | Peak process MiB |
|---|---:|---:|---:|---:|---:|
| Ontology | Loaded | 5 | 345,976 | 8.59 | 8.52 |
| Ontology | 65,536 | 10 | 345,076 | 7.55 | 5.76 |
| Ontology | 4,096 | 90 | 333,444 | 7.23 | 4.41 |
| Citations | Loaded | 1 | 1,026,112 | 35.02 | 26.47 |
| Citations | 65,536 | 6 | 1,101,292 | 29.64 | 6.80 |
| Citations | 4,096 | 87 | 1,253,976 | 27.24 | 4.85 |
| One subject, 1M edges | Loaded | 1 | 3,320,432 | 58.20 | 92.34 |
| One subject, 1M edges | 65,536 | 16 | 2,782,260 | 41.72 | 10.38 |
| One subject, 1M edges | 4,096 | 245 | 2,235,304 | 37.36 | 5.26 |

The million-edge fixture fixes both subject and predicate at u64::MAX
and uses consecutive objects starting at zero. Its local axes require
no gap payload. Smaller windows reduced its target widths. Citation
windows had the opposite storage effect. Medians pool two process
starts per case on a shared development host. The process peak includes
serialization and verification. The file ledger includes whole-process
CPU time and block I/O, without attributing those counts solely to
construction.

| Input | Cap | Forward µs | Reverse µs | PSO ms | POS ms |
|---|---|---:|---:|---:|---:|
| Citations | All | 5.48 | 2.08 | 102.6 | 17.1 |
| Citations | 65,536 | 5.44 | 3.38 | 99.0 | 23.7 |
| Citations | 4,096 | 2.00 | 17.02 | 32.7 | 37.8 |
| Random | All | 1.67 | 1.00 | 300.0 | 60.4 |
| Random | 65,536 | 1.75 | 6.04 | 296.4 | 127.6 |
| Random | 4,096 | 0.67 | 20.17 | 73.6 | 131.9 |

The expensive reverse probes and POS merge are direct counterexamples
to a general claim that smaller working windows improve query speed.
On citations every fragmented full POS scan submitted 352,807 records
to a heap. Both PSO and single-predicate SPO needed zero heap records.

```sh
nice -n 15 python3 -B "$d/stream_panel.py" "$new_source" --binary /tmp/tl-panel --input "$registered_dumps"
nice -n 15 python3 -B "$d/panel.py" "$new_windows" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six dual anchors window64 window4
python3 -B "$d/stream_panel.py" "$d/evidence/source-v8.jsonl" --replay
```

## Revision 9. Routing reverse probes across predicate fragments

The [fragment directory](../bench/vldb/unified/adaptive/routing/mod.rs)
is an optional independent layer above the local bidirectional matrix.
Each fragment already exposes its distinct object axis. A heap of
these axes for a predicate produces each target in increasing order,
together with the strictly increasing list of all fragments containing
it. This inspects no adjacency payload.

```mermaid
flowchart LR
  A[Before, fixed object and predicate] --> B[Probe every local object axis]
  C[After, local object axes] --> D[Merge distinct targets and fragment ranks]
  D --> E[Price groups of up to 256 targets]
  E --> F{Admit predicate}
  F -->|No| B
  F -->|Yes| G[Object fences and fragment intervals]
  G --> H[Probe selected local object axes]
  B --> I[Concatenate verified matches in subject order]
  H --> I
```

The relevant precedent goes beyond block min/max statistics.
[Correlation Maps](https://www.vldb.org/pvldb/vol2/vldb09-199.pdf)
groups values and maps a secondary attribute to a clustered key.
[Hippo](https://www.vldb.org/pvldb/vol10/p385-yu.pdf) uses partial
histograms over page groups. [Cortex §3.2](https://arxiv.org/pdf/2012.06683#page=4)
associates target buckets and host pages and separates exceptions.
Secondary routing, conservative filtering and bucketing are established.
The hypothesis here concerns how to price *two independent kinds of
approximation* on the same sorted fragment relation. Adjacent targets
may share a guide. Each guide may bridge unused fragment IDs. Every
edge remains in exactly one local relation. No novelty claim for
bucketing or the dynamic programming technique is implied.

### Target groups and interval choice

For a predicate with F fragments and U distinct object values, take
consecutive blocks of at most 256 distinct objects. Each block can
remain intact or split at its midpoint recursively. A node has target
support S, the union of the fragment lists of its objects. Its n
forecast visits sum the reverse demands of those objects. Use the same
prices b, a, r, d and m as the ownership model. A fragment rank needs
w = 1 byte for F ≤ 256, 2 for F ≤ 65,536 and 4 otherwise. Price one
probe as four eight-byte reads and decodes plus a nominal miss. Let g
range over the counts of absent fragments between consecutive members
of S.

```text
L = 16 b + a
I(n) = 2 w b + a + n (2 w r + d)
P = 4 (8 r + d) + m
Cover(S,n) = L + I(n) + n P |S| + Σ_g min(I(n), n P g)
Plan(node) = min(Cover(S,n), Plan(left) + Plan(right))
```

One nonempty interval is mandatory. Every member of S must be visited
on each probe of this guide. Extending an outer endpoint beyond S
cannot improve the price. For each internal gap, either bridge it
and pay g extra probes per visit or create another interval. These
choices affect distinct gaps and have additive nonnegative prices.
Their separate minima give the least-cost conservative cover. The two
subtrees partition the keys and visits, so induction gives the optimum
over the specified midpoint hierarchy. Ties bridge the gap or keep
the parent. This does not optimize arbitrary target partitions.

For N forecast visits, emit a predicate directory only if

```text
L + Σ_blocks Plan(root) + N (8r + d) (1 + floor(log₂ U)) < N P F.
```

The search term is a fixed upper estimate of the number of comparisons
on object fences. The model omits the outer directory search, reading
the two offsets, allocation, actual local search depth, cache reuse and
the two planning passes. Training demands cover positive endpoints
only. The optimum is for this proxy and carries no latency guarantee.

For D total entries in all F local object axes, the merge takes
O(D log F). Computing unions and covers costs O(D log 256) because
total support size per level is at most D. The temporary frontier is
O(256 F) in addition to resident compressed output. The builder prices
a predicate first, then repeats the merge to emit an admitted directory.
This assumes a stable training callback. At most one predicate is
planned at a time. Very large F can defeat a small input window.

### Wire format and exactness

`Policy.route_fragments` defaults to false. With repeated predicates
and this option enabled, `TLTILE03` appends a u32 directory count before
the checksum, even when zero. Each admitted predicate stores its u64
ID, a u64 leaf count, all pairs of inclusive maximum object ID and
cumulative interval-byte end as u64 values, then the interval data.
Each interval uses two w-byte inclusive endpoints in little endian.
For A admitted predicates, E leaves and Hₚ intervals per predicate
the cost is 4 framing bytes and 16 A + 16 E + Σₚ 2 wₚ Hₚ navigation
bytes. All fixed-source adjacency payloads are unchanged.

Find the first fence at least the requested object. Every positive
target is assigned to exactly one leaf, whose intervals include every
fragment containing that target. Probe each candidate's exact object
axis. A negative target between fences may select any conservative
superset and still yields nothing. Above the largest fence there are
no candidates. Disjoint increasing intervals preserve the source-order
concatenation argument of revision 8. A predicate without a guide takes
the complete candidate sequence. Full order scans still pay the
fragment merge cost. The structural reader checks bounds and ordering,
under the same trusted-image assumption as the other formats.

Tests compare the planner against all supersets of five-fragment
support and every allowed midpoint split on 2,048 weighted four-target
instances. Separate end-to-end checks exercise more than 256 fragments,
a repeated maximum object, absent objects, seeks and intersections.

### Measured effects

The [ledger](../bench/vldb/unified/adaptive/evidence/routes-v9.jsonl)
records 96 completed starts at
`f80f4397d400f22fcf67091e079c1023f3d65742`. All answer digests match.
The following rows use 4,096 input rows per window. The trained
policy builds a forecast from 4,096 requests with a separate random
seed. Uniform assumes one lookup per distinct object. Read bytes sum
96 reverse requests in one start. Timings pool the two mirrored starts
on a shared development machine.

| Input | Policy | Image bytes | Build ms | Reverse read bytes | Reverse p50 µs |
|---|---|---:|---:|---:|---:|
| Ontology | Off | 333,444 | 10.24 | 957,412 | 2.75 |
| Ontology | Uniform | 473,520 | 34.24 | 574,536 | 2.17 |
| Ontology | Trained | 357,472 | 36.03 | 706,700 | 2.71 |
| Citations | Off | 1,253,976 | 35.69 | 5,217,373 | 28.38 |
| Citations | Uniform | 1,710,724 | 148.35 | 3,148,783 | 13.56 |
| Citations | Trained | 1,346,110 | 105.01 | 4,014,691 | 21.88 |
| Random | Off | 4,999,940 | 114.16 | 8,670,187 | 27.96 |
| Random | Uniform | 9,877,010 | 631.33 | 336,625 | 7.67 |
| Random | Trained | 5,350,144 | 481.73 | 6,328,875 | 28.06 |
| Hubs | Off | 1,470,680 | 50.67 | 2,848,731 | 9.92 |
| Hubs | Uniform | 1,493,182 | 100.76 | 231,351 | 1.29 |
| Hubs | Trained | 1,479,736 | 104.60 | 232,749 | 1.25 |
| Repeated | Off | 852,320 | 37.18 | 1,313,442 | 5.48 |
| Repeated | Uniform | 857,294 | 41.63 | 720,638 | 3.08 |
| Dense | Off | 1,042,632 | 48.74 | 7,041,057 | 39.79 |
| Dense | Uniform | 1,042,636 | 65.13 | 7,042,209 | 37.00 |

Hub locality and repeated neighborhoods favor shared intervals.
Random support nearly doubled storage under the uniform forecast.
Training reduced the cost of storing routes, while missing most cold
random probes. Even on citations the whole single-part control used
1,026,112 bytes and 3.21 µs for median reverse lookup. At a 65,536-row
cap both real inputs rejected all routes yet paid for one planning
pass and the four-byte directory. Selective routing alone does not
settle the build and query tradeoff.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_routes" --binary /tmp/tl-panel \
  --input "$registered_dumps" --cases ontology citations random repeated dense hubs \
  --arms six anchors window64 route64 trained_route64 window4 route4 trained_route4
```

## Revision 10. A forward-only file of compressed windows

Revision 8 retained every compressed fragment while collecting the
output. The [file experiment](../bench/vldb/unified/adaptive/paged/mod.rs)
instead makes each window an independently readable bidirectional
index. An append-only tree can skip whole windows without retaining
the compressed graph even during construction.

```mermaid
flowchart LR
  A[Before, independent windows] --> B[All compressed fragments resident]
  B --> C[Sort descriptors by predicate]
  C --> D[Write complete relation]
  E[After, strict SPO input] --> F[One compressed relation per window]
  F --> G[Append leaf and release its memory]
  G --> H[Combine groups of 64 subtree summaries]
  H --> I[Append index blocks and final footer]
  I --> J[Filter subtrees and open one matching leaf at a time]
```

[Small Materialized Aggregates](https://www.vldb.org/conf/1998/p476.pdf)
established block-level aggregate pruning.
[Parquet page indexes](https://parquet.apache.org/docs/file-format/pageindex/)
support skipping pages based on column bounds. Ordered bulk loading,
bounding boxes and postorder trees are established tools. The design
question here is whether physical windows can carry independent
bidirectional relations while retaining strict RDF order, bounded
ingest memory and negligible extra navigation.

### Layout, construction and cost

Write each W-row leaf immediately as a complete `TLTILE01` image.
The last leaf may be shorter. Disallow zero, W ≥ 2³² and inter-window
route planning. A descriptor contains a u64 subtree byte count, three
u64 coordinate minima and three u64 maxima. Each internal block is
the descriptors of its children in source order followed by an
eight-byte checksum of the descriptors. Write it immediately after
the last child. All integers are little endian. The final 28 bytes
hold the eight-byte magic `TLPAGE01`, u64 row count, u32 W and a
checksum of those 20 bytes. The empty file consists of this footer
alone. Every checksum uses the same FNV-1a rule as the local image.

A level has at most 64 pending descriptors. Filling it appends one
internal block, unions the coordinate bounds, adds the subtree and
block byte lengths and carries one descriptor to the next level.
After input ends, flush the lowest incomplete group upwards until
only the top level remains. An incomplete group below that level may
have one child. Write the top block if it has multiple children.
The builder requires a writable stream starting at byte zero. Neither
seek nor a scratch destination is required. Input duplicates and
non-increasing order are errors, including at a leaf transition.
After an input or output error the caller must discard the partial
stream.

For N positive rows, put x₀ = ceil(N/W) and xᵢ₊₁ = ceil(xᵢ/64) until
xₕ = 1. Each level contributes exactly one descriptor per child and
one checksum per parent. A full group contributes one carry and a
nonempty remainder contributes exactly one more. By induction the
serialized length is

```text
Σ_leaves TLTILE01 bytes + 28 + Σᵢ₌₀..ₕ₋₁ (56 xᵢ + 8 xᵢ₊₁).
```

Charge descriptors to navigation and outer checksums and footer to
framing. The full leaf accounts, including each local 28-byte header
and checksum, are charged separately. Addressed bands use O(W)
temporary construction memory plus O(64 h) descriptors. This excludes
any caller-owned source, output buffering and demand table. The file
is written once. There is no global descriptor sort. Local axis
sorting and local index construction still occur within each leaf.

### Reading the file

The footer determines the height. For a node of height h > 0 each
child except possibly the last spans W·64^(h−1) rows. The number of
children is therefore known before reading the block. Its location
is the subtree end minus its block length. Prefix sums of the child
byte counts locate all children without storing absolute offsets.
Ordered traversal reads a block, skips each box disjoint from the
fixed coordinates or requested next-coordinate range and opens each
remaining leaf. No true match can be excluded because every
descendant value contributed to every bounding box above it.

When the unfixed coordinates in the requested order form an
increasing subsequence of S, P, O, matching rows already have the
required inter-window order. Each earlier leaf lies strictly before
every later leaf in SPO. Projecting out the fixed coordinates
preserves this comparison, even when a subject spans multiple leaves.
This includes all six two-field prefixes, forward and reverse
adjacency, predicate enumeration, exact lookup, all SPO scans and
certain single-field prefixes. This version explicitly returns
`Unsupported` for an order requiring a global merge. It makes no
claim of direct on-disk execution of arbitrary joins.

The reader can use O(W + 64 h) memory for the measured bands. A full
SPO scan requests every byte of the file once through the reader,
though it seeks to blocks out of sequential order. Point reads can
still load complete leaves. With uncorrelated objects or predicates,
a reverse lookup may open every leaf. The logical directory and leaf
byte counters are separate from local matrix accesses and from
operating-system block I/O. The process does not manipulate the page
cache. The trusted-image caveat for local checksums still applies.

### File checks and matched measurements

The executable and tests are at
`0fe08131f2bf59ce0a6ce7041077b4de31facd08`. The standalone structural
check first flagged the breadth of the experiment directory. The
in-memory reader now keeps shared prefix and predicate selection,
ordered scanning and tail intersection together under
[`query`](../bench/vldb/unified/adaptive/query/mod.rs). Its read-only
boundary remains the common index contract. The file reader calls
that same boundary for each leaf.

```mermaid
flowchart LR
  A[Before, relation] --> B[Prefix and predicate bounds]
  A --> C[Scan]
  A --> D[Tail]
  E[After, file and resident readers] --> F[Common index interface]
  F --> G[Query module with shared rank bounds]
  G --> H[Ordered scans]
  G --> I[Cardinality and intersection]
```

Tests force carries at 63, 64, 65, 4,095, 4,096 and 4,097 leaves,
including singleton groups at several heights. They flip every byte
and test every truncation of a three-leaf image. The initial file
reader passed a redundant range to a fully fixed local key when called
outside the common contract. One oracle case exposed an empty answer
for a fully specified hit with an empty extra range. The file query
constructor now discards the unused range for fully specified triples.

The [ledger](../bench/vldb/unified/adaptive/evidence/pages-v10.jsonl)
contains 56 completed starts. Each file was reopened, scanned in SPO
and compared row for row to the original source. A separate untimed
[Python reader](../bench/vldb/unified/adaptive/page_check.py) recomputed
every persisted bounding box from raw triples, checked every internal
block length and checksum and verified exact row coverage. The loaded
and resident-window controls verified their in-memory indexes. Their
verification times therefore exclude rereading the image. For all
matched windows the stored payload and number of local predicate
partitions agree. The extra bytes equal the outer directory plus
28 times the number of additional leaf headers and checksums.

| Source | Output | Input cap | Image bytes | Build and write ms | Peak process MiB |
|---|---|---:|---:|---:|---:|
| Ontology | Loaded | All | 345,976 | 16.01 | 7.97 |
| Ontology | Resident | 4,096 | 333,444 | 17.64 | 4.60 |
| Ontology | File | 4,096 | 334,964 | 12.42 | 4.34 |
| Citations | Loaded | All | 1,026,112 | 74.23 | 25.13 |
| Citations | Resident | 4,096 | 1,253,976 | 74.39 | 5.09 |
| Citations | File | 4,096 | 1,261,420 | 75.35 | 3.84 |
| Single subject | Loaded | All | 3,320,432 | 97.82 | 92.76 |
| Single subject | Resident | 4,096 | 2,235,304 | 66.41 | 5.38 |
| Single subject | File | 4,096 | 2,256,148 | 112.01 | 3.25 |
| Wide IDs | Loaded | All | 13,312,036 | 247.89 | 83.83 |
| Wide IDs | Resident | 4,096 | 11,240,164 | 170.79 | 14.41 |
| Wide IDs | File | 4,096 | 11,261,008 | 150.01 | 3.25 |
| Wide IDs | Resident | 256 | 10,906,420 | 174.18 | 19.62 |
| Wide IDs | File | 256 | 11,238,584 | 447.82 | 2.91 |

The additional one-million-row input has two predicates per subject,
each with four consecutive objects. The start of each group of four
uses an odd multiplicative permutation of 62-bit IDs. The fixture
tests a large output with wide coordinate gaps. It is synthetic.

Two mirrored starts contribute to each median. Combined times include
source reads, independent size accounting, construction and a flush
to the operating system. No durability sync is included. For the file
arm `build_ns` includes writing and `write_ns` is zero to avoid double
counting. The `build_write_ns` field covers the entire period for all
three arms. Reported RSS includes file verification. The scratch file
was empty in every process. Single-subject throughput regressed at
4,096 and wide-ID throughput regressed at 256. The host was shared,
so throughput differences need isolated repeats.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O --test "$d/panel.rs" -o /tmp/tl-panel-tests
/tmp/tl-panel-tests --test-threads=1
nice -n 15 python3 -B "$d/stream_panel.py" "$new_pages" --paged \
  --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/stream_panel.py" "$d/evidence/pages-v10.jsonl" --replay
```

## Revision 11. One compressed pass for a group of witnesses

The [aggregate operator](../bench/vldb/unified/adaptive/query/aggregate.rs)
uses the exact shared triangle query for subject s and predicates p,
q and r. Write Nₚ(s) for the set of outgoing p targets. The answer is

```text
sum over x in Nₚ(s) of |N_q(x) ∩ Nᵣ(s)|.
```

The graph is a set. Multiple intermediate values x reaching the same
endpoint y contribute separately to COUNT(*). There is no DISTINCT
on y. The largest possible count fits in u128 because two lists have
at most the relation's u64 edge count each.

[FAQ and InsideOut](https://arxiv.org/pdf/1504.04044) give the general
aggregate-query setting. [BitMat](https://www.cse.iitk.ac.in/users/atrem/papers/atre-ssws2009.pdf#page=6)
uses bitmap projection and pruning. [BitWeaving/V](https://quickstep.cs.wisc.edu/pubs/bitweaving-extended.pdf)
works on vertical bit planes. [Bryant](https://people.eecs.berkeley.edu/~russell/classes/cs289/f04/readings/Bryant%3A1986.pdf)
reduces Boolean function graphs by eliminating identical subgraphs
and redundant tests. The arithmetic propagation precedent is discussed
in revision 5. The candidate contribution here is a multiplicity rule
on ordered occurrences. A backward test within the current word
can settle all pending witnesses of an open segment, without knowing
their individual positions or the target ID.

```mermaid
flowchart LR
  A[Before, materialize roots x] --> B[One pair intersection per x]
  B --> C[Sum answers]
  D[After, stream roots x] --> E{In same segment stream as s}
  E -->|No| B
  E -->|Yes| F[Build Boolean selector of active local rows]
  F --> G[Read each compressed occurrence word once]
  G --> H[Forward suffix and backward prefix masks]
  H --> I[Count selected occurrences and settle deferred population]
  I --> C
```

The [first specialization](../bench/vldb/unified/adaptive/bands/stream.rs)
requires q = r and exactly one predicate fragment for q using bands.
Take the source band containing s. Its sorted global source bounds
classify each streamed x. A gap in the local axis denotes an absent
subject. A present local subject sets one bit of the selected set X.
Each other x takes the ordinary exact pairwise intersection. If the
specialization is unavailable, every x takes this path. If the anchor
s is absent under q = r, the answer is zero.

A single local witness can use the pairwise operator of revision 5.
For more than one, compile the
[selected row set](../bench/vldb/unified/adaptive/bands/selector.rs) as a
Boolean function of the b low row bits. Start with its truth table,
pair consecutive entries and replace each unequal pair by a node for
the current bit. Equal pairs collapse. Intern each ordered pair per
level. By induction each resulting node computes the restriction
represented by its corresponding subtable. The word computation
`a XOR ((a XOR b) AND plane)` selects between the two branches for
every occurrence independently. The resulting mask X gives all
selected witness occurrences in one 64-position chunk.

### Count proof

Within one target segment there is at most one occurrence of the
anchor s. Let A mark its occurrence wherever present and T mark final
occurrences of target segments. A subtraction propagates A through
the end of its own segment as proved earlier. With the borrow from
the preceding chunk this gives the suffix mask U. A segment start
mask F is T shifted left one position with the initial live position
set exactly when it begins a segment. Reversing the bit order and
propagating A through reversed F with a fresh zero borrow marks the
prefix from the segment start through the anchor, clipped to this
chunk. Reverse it back to obtain V.

Count `popcount(X AND (U OR V))`. The union counts an anchor that is
itself a witness exactly once. A forward borrow handles the suffix
of any previously seen anchor. A backward borrow arises precisely
when an anchor in the first open segment needs the preceding chunk's
prefix. In that case add the pending population of that segment.
After processing the chunk, retain only the selected population
after its last terminator or accumulate it if there is no terminator.
Any retained prefix whose anchor was already counted can never be
consumed again because an anchor occurs at most once per segment.
A segment with no anchor expires without contributing.

Inductively, each witness with an earlier anchor contributes through
U. Each witness with a later anchor in the same chunk contributes
through V. Each witness with a later anchor in a subsequent chunk
contributes once through the backward borrow there. Those cases and
the anchor itself exhaust the local result. No target label, reverse
navigation address or query-time sorted list is needed for the
shared part of the count.

Let K = 2ᵇ ≤ 1,024, M be the number of occurrence chunks touched by
the anchor's band and G ≤ K−1 be the number of decision nodes. The
ordered-map compiler takes O(K log K) time and O(K) temporary space.
Once local subjects are selected, the fold costs O(M (b + G + 1))
operations and exactly 8 M (b + 1) logical stream bytes. It caches
the b planes before evaluating both anchor and selector. The carry
state has a suffix borrow, a flag for whether the word starts a new
segment and a pending count. These bounds exclude locating x,
loading the root stream and pairwise work outside the band, all of
which are included in the timings and access counters. Each retained
witness position charges one buffered position. Gate instructions
and word registers are query computation, separate from buffered
positions. The storage format and index bytes do not change.

### Verification and observations

The [aggregate ledger](../bench/vldb/unified/adaptive/evidence/factors-v11.jsonl)
was generated at `16b5b7e382c6bc5d3ca7f6add484c94629b0a2ba`.
All 96 starts completed with equivalent answers. Rust tests compare
all 256 graphs over two IDs and every choice of s, p, q and r against
direct enumeration and the common operator. Other tests cover all
band widths, fragmented subjects, mixed predicates, 4,096 longer
word-boundary cases and all valid combinations of end bits, anchor
bits and witness subsets on eight positions. The selector checks all
256 Boolean functions of three bits.

Each process uses the same 32 deterministic requests with p = q = r
from actual graph edges. Timings are pooled medians in microseconds
over two mirrored starts. The pair control collects x IDs as in the
common contract. The stream control feeds each x directly from a
triple visitor to the same intersection. The fold uses the direct
tail cursor and selective joint counting. Both controls read exactly
the same logical index bytes. For the fold, local positions count all
retained x, including singletons. Shared calls count only requests
with at least two local witnesses. Each count column is per start.

| Input | Local positions / roots | Shared calls | Pair µs | Stream µs | Fold µs | Dual µs |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 18 / 58 | 4 | 4.10 | 3.27 | 4.08 | 1.38 |
| Citations | 106 / 900 | 15 | 257.06 | 215.42 | 195.96 | 36.81 |
| Random | 1 / 128 | 0 | 14.88 | 15.06 | 14.81 | 1.58 |
| Repeated | 32 / 1,024 | 1 | 32.38 | 32.50 | 33.46 | 14.69 |
| Hubs | 1,088 / 1,088 | 32 | 7.79 | 6.88 | 1.92 | 15.48 |
| Dense | 512 / 32,000 | 32 | 30,692 | 27,174 | 24,134 | 12,443 |
| Dense, b = 10 | 32,000 / 32,000 | 32 | 458,830 | 368,359 | 622 | 12,443 |

The first six rows use the storage-selected anchored band width.
The dual control physically retains two directional labels. The last
row forces b = 10 on the band layout only, expanding its dense image
from 849,544 to 1,397,704 bytes. Dense logical aggregate reads then
fell from 36,674,374,841 bytes for pairwise intersections to
77,318,934 for the fold. With the storage-selected width the dense
reduction was below one percent. On hubs the fold read 80,981 bytes
compared with 694,573 for either control on the same 1,486,776-byte
layout. The shared host makes timings diagnostic. In particular, the
two identically priced citation band settings had different measured
medians despite identical image sizes and logical traffic.

This evidence separates neighborhood repetition from subject locality.
The repeated-neighborhood fixture seldom put an intermediate ID
in the same source band as s. A shared count alone did little there.
The largest gains arose when the physical organization and the
query's witness distribution agreed.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_factors" --binary /tmp/tl-panel \
  --input "$registered_dumps" --queries 32 \
  --cases ontology citations random repeated hubs dense \
  --arms sum_six sum_dual sum_pair sum_stream sum_fold sum_10_pair sum_10_stream sum_10_fold
```

## Revision 12. Cross-band endpoint selection

The fixed-subject aggregate is also a rectangle of the binary q
relation. Let X consist of Nₚ(s) projected onto active source ranks of
q and Y consist of Nᵣ(s) projected onto active object ranks of q.
The answer counts the q edges in X × Y. Matrix methods for triangles
and sparse accumulation are well established, including
[Davis on GraphBLAS triangle counting](https://people.engr.tamu.edu/davis/publications_files/Davis_HPEC18.pdf#page=3)
and [Buluç and Gilbert on sparse matrix multiplication](https://people.eecs.berkeley.edu/~aydin/spgemm_sisc12.pdf#page=2).
The experiment targets an occurrence-order invariant specific to this
layout. A query selects disjoint, monotonically ordered intervals of
one compressed edge stream by reading the *opposite* directory. One
pending mask per active band suffices for the entire rectangle.

```mermaid
flowchart LR
  A[Before, out-of-band witness] --> B[Another pairwise intersection]
  C[After, local witnesses] --> D[Joint anchor fold]
  E[Other active source ranks] --> F[Row projection per active band]
  G[Sorted endpoint ranks] --> H[Inverse directory of occupied bands]
  H --> I[Match active bands and recover segment intervals]
  I --> J[One pending word mask per active band]
  F --> K[Count masked row occurrences]
  J --> K
  K --> L[Add to anchor count]
  D --> L
```

The [planner](../bench/vldb/unified/adaptive/query/aggregate.rs) handles
q = r with the revision 11 fold on the anchor band. It excludes those
rows from X before selecting other bands. For q ≠ r every selected row
belongs to X. Repeated q fragments and non-band matrices use the
earlier exact path. For a single band matrix with no remaining X,
there is no extra endpoint pass. Otherwise collect the remaining
source ranks and sorted target ranks. For q = r the target ranks come
directly from the matrix. Other predicates map through their shared
global IDs. Every surviving sequence is strictly increasing.

The [rectangle operator](../bench/vldb/unified/adaptive/bands/rectangle.rs)
partitions X by band. A complete band needs no row projection, one
selected source needs one equality test and other cases use the
decision diagram from revision 11. Iterate Y in order. A target's
inverse entries list its occupied bands in increasing order. Skip a
nonselected band without recovering its occurrence span. If the
next active band lies ahead and at least 16 entries remain, search
for it by lower bound. The threshold is a heuristic. The same
segment lookup serves the reverse reader and this operator.

For each hit, the target occupies one contiguous segment. Segments
for successive targets in a band are disjoint and in increasing
position order. Consequently the last 64-position word touched by a
range is the only word that can also receive any future range. OR the
selected bits into that word, evaluate the band's row projection
when a later word arrives and flush all pending words before returning.
Only selected bits of matching source ranks contribute. A complete
source band contributes the segment length immediately. When Y
covers the whole object axis, the entire band range is selected
without accessing any inverse entries. All tests use population
counts over disjoint positions. No repeated endpoint is collapsed
across distinct witnesses.

The first standalone audit found a dependency cycle from the pending
mask helper back to the storage matrix. Row projection construction
now needs only local width, selected ranks and row count. The shared
anchor fold reads its occurrence bounds and stream independently of
the inverse traversal. The revised structural check passes.

### Cost and limitations

Let A denote active non-anchor bands, T the number of inspected
inverse tags including lower-bound steps, H the number of selected
band-target pairs and C the sum over active bands of the number of
distinct selected words. Each nonempty band holds one pending word.
A physical word spanning a band boundary can be read once per
affected band. Recovering H intervals uses the anchor or ordinal
addresses described earlier, including repeated terminal reads.
The bound of one read per selected word per band applies to **row
planes**. The search cost is O(T log(A + 1)) plus resolving H
intervals. Evaluating projections costs O(Σ_g C_g (b + G_g + 1))
after compilation. Completely selected bands bypass this evaluation.

Temporary storage is O(|X| + |Y| + A + Σ_g G_g + 2ᵇ). The counter
charges each retained intermediate ID or rank, active band, selected
position inserted into a membership set and pending word position.
Nominal index traffic excludes accesses to temporary data. A direct
aggregate returning zero decoded triples can still use substantial
working memory and issue many index probes.

### Matched controls

The [ledger](../bench/vldb/unified/adaptive/evidence/rectangles-v12.jsonl)
at `26d13f322843c8c7051a3f86857d16da64c4c7b0` contains 108 successful
starts. The reverse control collects X as global IDs, reuses it for Y
when p = r and intersects it with each ordinary reverse neighborhood.
All four methods in the first four timing columns operate on the
same anchored image. The six-copy control uses the common independent
front-coded permutations. Values are pooled medians in µs over two
starts with 32 requests each.

| Input | Stream | Local fold | Reverse | Rectangle | Six copies | Dual |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 3.15 | 3.50 | 2.58 | 2.44 | 6.52 | 1.17 |
| Citations | 203.06 | 193.71 | 152.60 | 79.62 | 76.42 | 30.65 |
| Random | 13.92 | 24.50 | 6.88 | 4.69 | 12.88 | 1.73 |
| Repeated | 30.79 | 28.90 | 4.94 | 2.69 | 61.77 | 23.60 |
| Hubs | 6.27 | 1.38 | 10.12 | 1.58 | 50.96 | 15.52 |
| Dense | 20,951 | 20,415 | 42,338 | 35.29 | 25,306 | 11,270 |

The dense case benefits from both full-axis shortcuts. It should not
be extrapolated to irregular graphs. The hub case runs the local fold
alone, with identical logical traffic in both arms. In citations the
rectangle read 2,617,877 logical bytes compared with 15,497,574 for
reverse and 22,165,773 for streaming. It charged 7,190 temporary
positions, compared with 900 and zero respectively. Its p95 was
235.54 µs, behind the dual control's 161.38 µs. The anchored citation
image took 1,026,112 bytes, the dual image 1,512,993 and six copies
13,898,509. The dictionary is common and excluded from each figure.
Image size and aggregate speed still trade off.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_rectangles" --binary /tmp/tl-panel \
  --input "$registered_dumps" --queries 32 \
  --cases ontology citations random repeated hubs dense \
  --arms sum_six sum_dual sum_stream sum_fold sum_reverse sum_cross \
    sum_10_fold sum_10_reverse sum_10_cross
```

## Revision 13. Exact endpoint multiplicities

A fourth edge (y,t,z) extending the triangle makes each witness pair
(x,y) contribute |Nₜ(y)| solutions. More generally define

```text
W = Σ_{x in Nₚ(s), y in Nᵣ(s)} [(x,q,y) is present] w(y).
```

Each weight is an arbitrary nonnegative u64. W fits in u128 because
each participating q edge is counted at most once and the relation
has fewer than 2⁶⁴ edges. The `weighted_aggregate` callback receives
the endpoint and the caller's work counters. One example is

```rust
index.weighted_aggregate(s, [p, q, r], work, |y, w| {
    index.count(ORDERS[0], &[y, t], w)
})
```

This supports the stated join bag semantics. A general SPARQL numeric
expression can require signed types, errors, unbound values or
different overflow behavior, outside this experiment.

```mermaid
flowchart LR
  A[Before, one pending mask] --> B[Population count after source selection]
  C[After, first interval weight] --> D[Base contribution]
  E[Other interval weights] --> F[XOR differences from base]
  F --> G[Pending masks by changed bit]
  H[One source row projection] --> G
  H --> D
  G --> I[Add or subtract bit contributions]
  D --> I
```

The [query](../bench/vldb/unified/adaptive/query/aggregate.rs) collects
global roots and evaluates each endpoint weight at most once. It
drops zero weights. Each q fragment maps the relevant source and
target ranks, including boundary subjects in every fragment where
they occur. The disjoint q edge sets imply additivity across
fragments. Band matrices use the inverse rectangle path. Other
matrices enumerate each selected row in increasing local rank and
look up its targets in the weighted list.

For a pending word let B be the first interval's weight and R the
final matched occurrence mask. For each later disjoint mask U of
weight V, set the positions of U in plane k when bit k of V XOR B is
one. Write Dₖ for the combined plane. The
[weighted accumulator](../bench/vldb/unified/adaptive/bands/weights.rs)
computes

```text
B popcount(R) + Σₖ (1 − 2 bitₖ(B)) 2ᵏ popcount(R AND Dₖ).
```

At a matched position each changed bit of B toggles exactly once,
as the selected target segments are disjoint. The formula therefore
adds exactly the original weight of every matched edge. Subtraction
cannot underflow because each negative term removes only originally
set bits from matched positions. The count is performed with u128
arithmetic. Complete row selections can multiply the interval length
by its weight directly. Complete column selections can bypass the
inverse directory only if all weights are equal.

The extra state is a base value, changed-bit set and at most 64 word
masks for each active band. Plane storage grows through the highest
changed bit. Equal weights need no planes. Marking an interval takes
time proportional to one plus the population of the XOR. Finishing
a word uses one source projection and one population per changed
bit. This is the established bit-sliced summation identity applied
to a word of disjoint occurrence intervals. The question tested here
is whether one source projection per word compensates for maintaining
these query-local masks.

### Degree and irregular-weight controls

The [ledger](../bench/vldb/unified/adaptive/evidence/weights-v13.jsonl)
at `79a06c29e25f736bd8a39a1ce686d89943c0cbd4` retained 48 completed
starts. Each ran the same 32 requests twice, once with the deterministic
full-width `mix(y)` and once with |Nₚ(y)|, using p = q = r = t.
All controls compute each weight once per endpoint. The reverse
control reuses the global root list when p = r. It visits reverse
neighbors and tests global root membership. Six copies and dual
use this same control algorithm. Times are pooled medians in µs
from two starts.

| Input | Mix reverse | Mix masks | Degree reverse | Degree masks | Degree dual | Degree six |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 1.75 | 3.27 | 2.62 | 4.19 | 1.17 | 4.38 |
| Citations | 103.56 | 45.71 | 177.37 | 132.33 | 80.21 | 101.71 |
| Random | 4.94 | 4.52 | 8.56 | 8.25 | 2.21 | 9.10 |
| Repeated | 3.27 | 2.58 | 8.10 | 7.75 | 6.71 | 35.62 |
| Hubs | 7.40 | 4.27 | 11.06 | 6.04 | 9.10 | 43.15 |
| Dense | 28,740 | 2,881 | 30,638 | 1,923 | 30,418 | 32,986 |

In citations the irregular-weight path charged 32,278 buffered
positions compared with 900 for reverse. The degree-weighted path
charged 11,472 and read 13,926,240 logical bytes. The same queries
under reverse read 26,486,217 bytes. In ontology the reduction in
logical traffic accompanied a latency regression. The degree
callback itself can dominate because a requested endpoint need not
have any matching witness.

The Rust suite added 8,192 random and extreme word cases and a
four-edge graph check across fragments and matrix families, including
zero and maximum weights with sums larger than u64.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_weights" --binary /tmp/tl-panel \
  --input "$registered_dumps" --queries 32 \
  --cases ontology citations random repeated hubs dense \
  --arms weight_six weight_dual weight_reverse weight_cross
```

## Revision 14. Endpoint counts before weights

Revision 13 resolved weights before checking whether the endpoint
would contribute. Its plane storage was unnecessary for some queries.
The selected source projection is independent of the endpoint. The
[revised traversal](../bench/vldb/unified/adaptive/bands/rectangle.rs)
can compute a whole source-selection word the first time a target
touches it, then reuse that projected word for each later target
interval.

```mermaid
flowchart LR
  A[Before, lookup all weights] --> B[Pending weight masks]
  B --> C[Row projection and weighted sum]
  D[After, successive target intervals] --> E[Cache current projected row word per band]
  E --> F[Count selected positions of each endpoint]
  F --> G[Sum counts across fragments]
  G --> H[Lookup each positive endpoint's weight once]
  H --> I[Weighted sum]
```

Let Pᵦ be the source projection for a particular word of a particular
band. If Uᵧ are the bits occupied by a target y in that word, its
contribution is popcount(Pᵦ AND Uᵧ). Clipping by Uᵧ excludes any
positions outside the band or the final image. Inverse segments for
a given band remain strictly increasing across targets. A band
never returns to an earlier word, hence one projected word suffices.
A complete band uses the segment length immediately. Each contributing
edge is in exactly one fragment, band, word and target interval. Adding
the local counts therefore gives the exact witness frequency m(y).

`Relation::endpoint_counts` returns positive (y,m(y)) pairs in order,
regardless of whether a particular weight expression is applied.
It adds each fragment's counts to the sorted global endpoint slots.
The callback can stop emission. Computation of the frequency vector
precedes the first callback. If p = r the query uses one root vector.
The direct comparison computes the same delayed weights from ordinary
reverse traversal. Both evaluate a weight exactly once per positive
endpoint. This differs from skipping zero-weight endpoints before
the membership test. If many weights are known to be zero in advance,
early evaluation can be preferable.

This plan removes weight bitplanes at the cost of one u64 count per
candidate endpoint, plus global-to-local mappings in each fragment.
A predicate with many fragments can remap the same endpoint list many
times. The plan also loses the fast path for a full object axis with
equal weights because it first produces all individual frequencies.

### Observed activation and timing

The [ledger](../bench/vldb/unified/adaptive/evidence/endpoint-v14.jsonl)
at `e1e84d4e123205a7055b28ebadda95f0dd1761d3` contains 72 completed
starts. Each used 32 requests, with two starts per method and graph.
The new controls count actual weight callbacks. Both methods agree
on all positive endpoint counts and all weighted answer digests.
Degree times are pooled medians in µs.

| Input | Eager lookups | Delayed lookups | Reverse | Delayed reverse | Weight planes | Projected |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 58 | 0 | 2.69 | 1.50 | 2.88 | 1.21 |
| Citations | 900 | 776 | 176.77 | 166.21 | 128.81 | 108.48 |
| Random | 128 | 0 | 8.40 | 3.50 | 8.04 | 2.21 |
| Repeated | 1,024 | 64 | 8.38 | 3.17 | 7.81 | 1.83 |
| Hubs | 1,088 | 1,088 | 9.88 | 11.25 | 6.81 | 5.04 |
| Dense | 32,000 | 32,000 | 30,448 | 30,470 | 1,934 | 4,553 |

The ontology and random traces contain no positive triangle endpoints.
They measure rejection only. Mixed-predicate tests and small exhaustive
graphs remain necessary. In citations, projected irregular weights
charged 9,813 buffered positions compared with 32,278 for the weight
planes. The projected median was 38.67 µs compared with 43.65 µs.
For degree weights the projected path read 11,812,480 logical bytes
and still trailed the 80.90 µs dual control. The dense case was slower
because it could use the full-axis shortcut only in the earlier plan.
These results favor selective dispatch.

```sh
nice -n 15 python3 -B "$d/panel.py" "$new_endpoint" --binary /tmp/tl-panel \
  --input "$registered_dumps" --queries 32 \
  --cases ontology citations random repeated hubs dense \
  --arms weight_six weight_dual weight_reverse weight_delay weight_cross weight_lazy
```

## Revision 15. All six orders from the append-only tree

The [disk merge](../bench/vldb/unified/adaptive/paged/read/merge.rs)
uses the unchanged `TLPAGE01` file. The ordered suffixes supported
in revision 10 continue to concatenate windows directly. Other
orders now have an exact external traversal. Each call specifies
a positive suspension budget B in triples per leaf. The default B
is 64. Windows contain at most W input triples. Only the current
window is decoded into its local bidirectional index.

```mermaid
flowchart LR
  A[Before, ordered suffix] --> B[Direct tree walk]
  C[Before, globally interleaved suffix] --> D[Unsupported]
  E[After, ordered suffix] --> B
  F[After, interleaved suffix] --> G[Heap of subtree lower bounds and actual heads]
  G --> H[Open least subtree or resume its leaf]
  H --> I{Key no larger than next bound}
  I -->|Yes| J[Emit directly]
  I -->|No| K[Stage up to B rows]
  K --> G
```

Best-first traversal of a spatial directory is established by
[Hjaltason and Samet](https://www.cs.umd.edu/users/hjs/pubs/incnear2.pdf#page=11).
[Graefe](https://courses.cs.duke.edu/fall19/compsci516/Papers/graefe.pdf#page=14)
discusses merge fan-in and input buffering. The experiment concerns
how those methods interact with a *restartable compressed relation*
whose on-disk order stays fixed. Opening a leaf restores both local
directions. A bookmark consists of an order key rather than a second
physical traversal structure.

### Order, resumption and stopping

Every unopened subtree has a lexicographic lower bound from its
coordinate minima, tightened by the caller's fixed coordinates and
range. Independently taking minima can yield a tuple absent from the
graph. This remains a valid lower bound. A suspended leaf has an
exact next key from its pending rows. Pop the least bound and use the
least remaining bound as a threshold. An internal node expands into
its matching children. A leaf emits its pending rows up to the
threshold, then continues reading if they were exhausted. Newly
decoded keys no larger than the threshold go directly to the sink.
Stage up to B later keys, release the local index and reinsert the
leaf with its first staged key.

With the heap item removed, every other remaining row is at least
the threshold. The current row is first in its own stream. It is
therefore safe to emit when no larger than the threshold. The source
set contains no duplicate triple. If a lower bound equals the current
row, no actual row elsewhere can equal it. Each emitted row retires
one position and each internal expansion retires one tree node.
An underestimated bound can cause an early open and buffering. It
cannot change the output order. A false sink return ends the scan.

When the last visited key is K and d coordinates were fixed, visit
the disjoint suffix pieces for i = 2, 1, …, d. Piece i fixes
K[0..i], then requires coordinate i to exceed K[i]. For i = d it
retains the original exclusive upper bound. For i > d the old range
coordinate is fixed to a known legal value. Skip an overflowing
successor or an empty interval. These pieces partition all later
keys by their first differing coordinate and appear in increasing
lexicographic order. The bookmark follows the last staged row.
Resumption happens only after the pending rows are consumed.

### Bounds and independent metering

Let L leaves have counts nᵢ, serialized lengths cᵢ and D total tree
bytes including the footer. An unfinished read stages a full B rows.
When every source position of a leaf has been seen, it needs no
final empty resume. A complete sorted scan reads an application-level
byte count V satisfying

```text
D + Σ cᵢ ≤ V ≤ D + Σ cᵢ ceil(nᵢ / B).
```

There are at most L live heap heads and Σ min(B,nᵢ) pending triples.
Including the extra live window, the memory model is O(W + L B).
This bounds pending positions separately from heap capacity,
allocator behavior and the in-memory local decoder. The heap work
is O(H log(L+1)) for H insertions. Each local request can also merge
the leaf's own predicate streams. Their head insertions, buffers and
decoded rows are charged separately through the common counters.
There is no temporary run file.

For an unrestricted full scan, a leaf whose first-coordinate interval
is disjoint from every other leaf requires only one read. Any other
subtree whose first-coordinate minimum precedes it must already have
been expanded. A remaining bound cannot lie in the leaf's interval,
because the bound's first coordinate is a minimum of some actual
other leaf. All its rows can be drained. The Python predictor applies
this stronger bound independently using raw source windows. It also
sets a single-read bound on the direct SPO walk.

The [measurement wrapper](../bench/vldb/unified/adaptive/diagnostics/scan.rs)
counts actual file read calls, seek calls and returned bytes. The
tree separately accumulates descriptor bytes, whole-window bytes,
reopened bytes and prefix-range visits. The Python driver verifies
their agreement and checks every scan against both bounds. It records
the process peak, pending-row peak, queue allocation peak and child
block I/O. Queue allocation counts the heap's actual capacity and
the pending deques' capacities. This excludes allocator headers and
the temporary node being processed. When available, the Linux
`/proc/self/io` difference records storage read bytes for the
process. This counter is unavailable for the macOS observations.
Application reads can be served entirely from the page cache.

### Observations

The [ledger](../bench/vldb/unified/adaptive/evidence/disk-v15.jsonl)
at `7803ed4202ec90cc7d813dfa4dad4aa1718c7d69` includes three
builds, three independent raw sorting processes and 108 scan starts.
All scans checked strict lexicographic order during execution and
matched the count and ordered digest from the raw sort. Two process
starts contribute to each median. W = 4,096 throughout.

| Source | Order | B | Actual bytes | Interval upper | File reads | Peak queued rows | RSS MiB | Scan ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | SPO | 256 | 334,964 | 334,964 | 20 | 0 | 2.68 | 39.5 |
| Ontology | PSO | 256 | 1,068,916 | 5,276,564 | 59 | 4,597 | 2.88 | 35.2 |
| Ontology | OPS | 256 | 5,276,564 | 5,276,564 | 282 | 4,552 | 3.15 | 38.3 |
| Citations | SPO | 256 | 1,261,420 | 1,261,420 | 91 | 0 | 2.49 | 62.8 |
| Citations | OPS | 256 | 20,076,500 | 20,076,500 | 1,383 | 17,041 | 3.23 | 147.8 |
| Citations | OPS | 1,024 | 5,023,492 | 5,023,492 | 349 | 69,666 | 4.81 | 94.9 |
| Citations | OPS | 4,096 | 1,261,420 | 1,261,420 | 91 | 293,517 | 10.70 | 80.8 |
| Wide IDs | SOP | 256 | 11,261,008 | 11,261,008 | 251 | 0 | 2.62 | 163.8 |
| Wide IDs | OPS | 256 | 179,882,696 | 179,882,696 | 3,913 | 62,232 | 4.18 | 792.7 |
| Wide IDs | OPS | 1,024 | 44,982,784 | 44,982,784 | 983 | 249,940 | 8.86 | 334.3 |
| Wide IDs | OPS | 4,096 | 11,261,008 | 11,261,008 | 251 | 998,532 | 25.70 | 236.8 |

Full POS, OSP and OPS attained the upper byte bound on all three
inputs. The method supports all six orders, yet a small queue can
multiply traffic almost sixteenfold. The wide-ID SOP windows had
disjoint subject bounds and needed one read even at B = 256.
Increasing B to W can retain nearly all decoded triples in the worst
case. This motivates reducing the size of independently opened
units within source windows.

### Scale projection and commands

The [driver](../bench/vldb/unified/adaptive/disk_panel.py) computes
dimensions without constructing a graph. These are projected limits
for W = 65,536. Pending bytes use 24 bytes per triple and exclude the
other memory costs described above. All sizes are bytes.

| Rows | B | Windows | Directory | Max pending bytes | Max reads per window |
|---:|---:|---:|---:|---:|---:|
| 10,000,000 | 4,096 | 153 | 8,796 | 15,040,512 | 16 |
| 10,000,000 | 16,384 | 153 | 8,796 | 60,162,048 | 4 |
| 100,000,000 | 4,096 | 1,526 | 87,028 | 150,011,904 | 16 |
| 100,000,000 | 16,384 | 1,526 | 87,028 | 600,047,616 | 4 |

For a registered external input use `--cases raw --raw FILE --rows N
--sha256 HASH`, with a new ledger and a workspace on the desired
volume. The driver streams the raw-file checksum and independently
checks the directory against each source window. It runs the
memory-resident raw sort oracle only up to `--oracle-limit` rows,
default one million. Above this limit it checks SPO equality,
ordering, counts and agreement of repeated ordered digests. A skipped
independent oracle is recorded explicitly. These larger workloads
have not been measured here.

```sh
nice -n 15 python3 -B "$d/disk_panel.py" "$new_disk" --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/disk_panel.py" --plan 10000000 100000000 --cap 65536 --batches 4096 16384
```

## Revision 16. A single read per strip with bounded pending rows

### Question and precedents

Can we open each compressed strip at most once in every logical
order, with a smaller queue than a whole decoded relation? An
external merge is unnecessary if directory bounds and the way we cut
the input control the number of unfinished strips simultaneously.

[Leutenegger, Edgington and Lopez, §2](https://citeseerx.ist.psu.edu/document?doi=e680839472e7f5cab0f12fcc7c4aba6834a2e096&repid=rep1&type=pdf)
already describe recursive sorting into rank slices for R-tree packing.
[Lee and Wong](https://research.ibm.com/publications/worst-case-analysis-for-region-and-partial-region-searches-in-multidimensional-binary-search-trees-and-balanced-quad-trees)
analyze multidimensional region search, including the familiar
two-thirds exponent for three dimensions. [Qi et al.](https://www.vldb.org/pvldb/vol11/p621-qi.pdf)
use rank space to obtain worst-case guarantees for window queries.
[Thonangi et al.](https://www.vldb.org/pvldb/vol6/p721-thonangi.pdf)
study permutations on random-access block storage. Here the candidate
contribution is a tie-sensitive rule with a proof for all six sorted
output streams and a matching lower bound on undelivered records in
a restricted single-read model. The packing primitive and the
two-thirds exponent have clear precedents. Priority remains open.

### Construction and file

```text
Before (15)
strict SPO -> W consecutive rows -> local bidirectional image -> append tree
read       -> SPO walk or lower-bound merge -> reopen when a queue runs dry

After (16)
strict SPO -> W = K R² consecutive rows -> rank by POS
                -> R bands of K R rows -> rank each band by OPS
                    -> K-row strips -> local SPO -> same local image -> append tree
read       -> lower-bound merge for every order -> drain from one open per strip
```

Take power-of-two R ≥ 1 and strip capacity 1 ≤ K < 2³². Final
groups may be short. The [writer](../bench/vldb/unified/adaptive/paged/build.rs)
checks source order and uniqueness before local reordering, including
across windows. It uses in-place unstable sorting with the indicated
**total** keys. Every triple belongs to one strip. The page tree of
revision 10 uses capacity K and the eight-byte footer tag `TLGRID01`.
R only controls construction. The reader requires no copy of the
original order or of R. The 56-byte descriptors, checksums, radix-64
carry chain and local images are unchanged. Grid files always use
the merge for multiple strips, including SPO and fixed prefixes.

Additional packing work is O(N log(W+1)) comparisons, one window of
triples, one local image under construction and the carry chain.
There are no scratch runs. A full sorted scan with batch B ≥ K opens
every strip once. All directory blocks are read once. Application
read bytes equal file size, with one seek per strip, directory block
and footer. Reads may be nonsequential. The previous analysis of
smaller B and the cost of heap operations still applies.

### Upper bound with repeated IDs

A descriptor spans a **closed lexicographic interval** in any order.
Its left and right endpoints are the coordinate minima and maxima
put in that order. Neither corner has to occur. Every child interval
lies inside its parent. The sequence of popped heap keys is
nondecreasing. After a step with popped key x, every queued strip
holding rows has lower corner ≤ x and upper corner ≥ x. The lower
inequality follows from its earlier opening. Its pending head is at
least x and belongs to the strip. This argument also applies when a
prefix or range raises a lower bound. Exact rows already emitted need
no storage.

**Separation lemma.** For any sequence of nonempty, strictly
lexicographically separated sets in d coordinates, at most 2d−1
corner intervals can contain a given key x. For d = 1 the intervals
are disjoint. Among sets containing several primary values, at most
two can span x₁, one arriving at it and one leaving it. A set
straddling it strictly excludes both. Remaining candidates have only
primary x₁ and are separated in d−1 coordinates. Induction gives
the bound. Any subset of a set has a narrower corner interval.

Write F = ⌈N/(K R²)⌉. At a tree level with g = 64ʰ ≤ R strips per
subtree, each subtree falls inside one band by power-of-two alignment.
Set u = R/g, so there are at most Ru such subtrees per source window.
The following bounds count intervals containing a single key,
including the leaf case g = 1.

| Order | Bound | Reason |
|---|---:|---|
| SPO | 5Ru | At most five source windows by separation. |
| SOP | 2Ru + 3RF | Two mixed-S windows. In a pure-S window each band is ordered by OP. |
| PSO | 2Fu + 3Ru | Two mixed-P bands per window. For fixed P the source windows are separated by SO, so pure-P bands contribute from at most three windows. |
| POS | 2Fu + 3F | Two mixed-P bands per window. Pure-P bands of the requested predicate remain separated by OS throughout that window. |
| OSP | 2RF + 3Ru | Two mixed-O subtrees per band. For fixed O the source windows are separated by SP. |
| OPS | 5RF | At most five per band by separation. |

For PSO and OSP, project each source window onto the fixed label
**before** using separation. A pure-label descendant is a subset
of this projection. The projection may be empty. In each row of the
table it suffices to include every descendant of each mixed ancestor
that spans the primary threshold.

Thus at most min(N, 5K max(R², RF)) rows are queued. Count the
in-flight strip separately. For the unresolved heap, ancestors of
its entries have been expanded at keys ≤ x and have descendant
corners ≥ x. The set of these ancestors is connected at the root.
Each ancestor adds at most 63 positions to a frontier starting with
one. Sum the table over internal levels, limiting each by the actual
number of subtrees. Above g = R, use ⌈N/(Kg)⌉, a geometric tail.
The head bound is O((1+log₆₄ R) max(R², RF)), also capped by the
total strip count. Allocations, decoder memory and operating-system
caches have separate costs. For R within a constant factor of
(N/K)^(1/3), the pending count is O(K^(1/3) N^(2/3)).

### A lower bound in the same model

Consider N = q³ distinct triples in [0,q)³, partitioned arbitrarily
into whole strips of K ≥ 2 rows, K dividing N. Every requested row
requires opening its strip. Each strip is read in full once. We count
opened but undelivered records, including the current strip. This
models a reader that retains one pending position per such record.
It places **no information-theoretic lower bound on bytes** for a
reader able to retain compressed generators or reconstruct records
from other information.

For a strip with coordinate minima m, take a cut immediately before
primary coordinate value t in one leading order. If mᵢ < t, the
strip has been opened. Every row y of it with yᵢ ≥ t remains due.
Sum these compulsory residual counts over three leading coordinates
and all 3(q−1) cuts. Each row contributes its Manhattan distance to m.
The K displacement vectors are distinct and nonnegative. At most
C(j+2,3) can have distance below positive integer j, by counting
solutions of a three-coordinate sum with a slack variable. Hence some
scan and cut retain at least

```text
ceil[ (N/K) · Σ(j≥1) max(0, K − C(j+2,3)) / (3(q−1)) ]
```

records. The first Θ(K^(1/3)) terms are each Ω(K) for sufficiently
large K. The resulting Ω(K^(1/3) N^(2/3)) matches the order of the
pending bound for the rank slices, excluding bookkeeping. This is a
worst case over inputs and requested orders.

A separate **rank forecast** checks the implementation on the cube.
Order strip lower corners by the requested key. At corner (a,b,c)
let A be the total capacity in rows opened through this corner.
All keys below the corner have been delivered. At most one additional
key equal to it could also have been delivered. Before draining the
current strip the residual count is within one of A − (a q² + b q + c).
When corners coincide use the end of the tie group for the maximum.
Let H be the maximum forecast. The measured peak of queued rows is
between H−K−1 and H because one strip can be in flight. The
[tests](../bench/vldb/unified/adaptive/test_grid.py) also check the
lower bound against all 141 equal-size partitions of the 2³ cube
for K = 2, 4, 8 and 500 random larger partitions.

### Matched measurements

The [grid ledger](../bench/vldb/unified/adaptive/evidence/grid-v16.jsonl)
and [equal-strip control](../bench/vldb/unified/adaptive/evidence/grid-control-v16.jsonl)
use the same binary at `45ca11abe1ed69a22ed146312fcd58936030d5d6`,
K = B = 256, and R = 16 for the grid. Both use the anchors policy.
Every scan verified ordering and matched an independent raw sort.
The 96 scans used one file read per strip, internal node and footer,
zero reopenings and no scratch runs. The independent
[validator](../bench/vldb/unified/adaptive/page_check.py) regenerates
each strip from the raw input and checks every directory corner.
The [predictor](../bench/vldb/unified/adaptive/grid_model.py) sweeps
closed intervals and separately verifies the dimension bounds.

| Input | Control bytes | Grid bytes | Reads per scan | Build ms, control / grid | Build+check RSS MiB, control / grid |
|---|---:|---:|---:|---:|---:|
| Ontology | 418,696 | 343,864 | 287 | 36.6 / 22.9 | 4.00 / 6.91 |
| Citations | 1,601,444 | 1,286,404 | 1,403 | 82.7 / 109.8 | 3.53 / 6.86 |
| Wide IDs | 11,238,584 | 10,675,056 | 3,971 | 335.3 / 207.0 | 2.92 / 6.17 |
| Cube 96³ | 2,809,764 | 3,499,516 | 3,512 | 114.6 / 270.7 | 3.05 / 6.69 |

| Input | Order | Control queued | Grid queued | Grid sweep bound | Scan ms, control / grid |
|---|---|---:|---:|---:|---:|
| Ontology | SPO | 0 | 57,173 | 65,536 | 13.4 / 24.8 |
| Ontology | OPS | 63,951 | 1,721 | 2,304 | 24.3 / 9.2 |
| Citations | SPO | 0 | 59,500 | 65,536 | 23.4 / 113.9 |
| Citations | OPS | 257,568 | 1,580 | 2,048 | 115.9 / 40.0 |
| Wide IDs | SPO | 0 | 63,128 | 65,536 | 127.9 / 145.3 |
| Wide IDs | OPS | 973,636 | 7,792 | 8,448 | 237.4 / 185.2 |
| Cube 96³ | SPO | 0 | 57,251 | 65,536 | 68.9 / 153.5 |
| Cube 96³ | OPS | 875,712 | 46,599 | 58,880 | 535.7 / 130.6 |

The cube lower bound is 22,374 records for any admissible layout.
The six rank forecasts exceeded the corresponding observed queue
peaks by one to seven rows. Cube OSP and OPS still reached all 3,456
heap heads. On citations the single predicate leaves very little
reverse pressure but a large subject queue. On the cube the grid
produced 21,774 predicate parts versus 11,520, increasing framing
and total bytes. Against revision 15's larger 4,096-row strips,
wide-ID traffic fell to one read per byte at B = 256, while seek
count increased from 251 for its single-read mode to 3,971. These
are local training diagnostics, one build per layout and medians of
two scan processes with no controlled cold cache. Separate ledgers
do not imply randomized cross-layout timing.

### Dimensions only

K = B = 256. The bound below charges 24 bytes per pending triple.
It excludes heap heads, one strip being processed, file buffers and
the local index decoder. Large panels remain unmeasured.

| Rows | R | Source rows per window | Windows | Directory bytes | Seeks | Max pending bytes |
|---:|---:|---:|---:|---:|---:|---:|
| 10,000,000 | 32 | 262,144 | 39 | 2,227,308 | 39,686 | 38,338,560 |
| 100,000,000 | 64 | 1,048,576 | 96 | 22,271,964 | 396,829 | 188,743,680 |
| 1,250,000,000 | 128 | 4,194,304 | 299 | 278,397,948 | 4,960,321 | 1,175,715,840 |

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o /tmp/tl-panel
python3 -B -m unittest discover -s "$d" -p 'test_*.py'
python3 -B "$d/disk_panel.py" "$new_grid" --input "$registered_dumps" --binary /tmp/tl-panel --cap 256 --factor 16 --batches 256 --cases ontology citations wide cube
python3 -B "$d/disk_panel.py" "$new_control" --input "$registered_dumps" --binary /tmp/tl-panel --cap 256 --batches 256 --cases ontology citations wide cube
python3 -B "$d/disk_panel.py" --plan 100000000 --cap 256 --batches 256 --factor 64
```

## Revision 17. Predicate counts determine the number of rank cuts

### Why change the builder?

On citations, 1,580 queued rows for OPS went with 59,500 for SPO.
The fixed layout spends a full axis of cuts on a constant predicate.
The new [partitioner](../bench/vldb/unified/adaptive/paged/build/partition.rs)
stops after fewer source rows when the local predicate vocabulary
is small. Only the builder changes. The reader, full strip capacity,
checksums and persisted file format stay the same.

```text
Before     fixed W -> POS -> OPS inside bands -> K-row strips
After      declared N or doubling epochs -> bounded set of predicates
                 -> stop at a rank boundary by local cardinality
                    few predicates -> POS ------------------> K-row strips
                    many           -> POS -> OPS in bands --> K-row strips
```

### Stopping rule and proof

Let L = ⌈N/K⌉. Mode `auto` uses the input row count, checks it
and treats all L strips as one epoch. Mode `online` accepts a
strict stream of unknown length. It uses consecutive epochs of
1, 1, 2, 4, 8, … strips, stopping at source exhaustion. Within an
epoch of capacity E take the smallest power of two R with R³ ≥ E.
Extend a source window by R strips at a time, truncated at the end
of the epoch or input. Count distinct predicates t up to R+1.
Stop as soon as M² ≥ E min(t,R) for M strips in the window, or at
the epoch or source boundary. If t ≤ R, slice the POS ordering
directly into K-row strips. Otherwise use revision 16's OPS
subdivision in bands of R strips. This is always possible within
R² strips by the choice of R. The last strip alone may be short.
The online builder never needs the future length or a global
predicate dictionary.

For window i define gᵢ = min(Mᵢ,tᵢ,Rᵢ). Use hᵢ = 1 for a direct
POS window and hᵢ = gᵢ for a subdivided one. Set
U = max Mᵢ, G = Σ gᵢ, H = Σ hᵢ, C = G−H and F to the number of
windows. A direct window has at most tᵢ−1 strips crossing a
predicate boundary. Within a single predicate its remaining strips
are separated by OS. In a subdivided window use the previous
analysis with at most Rᵢ bands of up to Rᵢ strips each. A window
with fewer than Rᵢ strips can always be charged its actual Mᵢ.

| Order | Active strips, including corner ties |
|---|---:|
| SPO | 5U |
| SOP | 2U + 3G |
| PSO | 2H + 3U |
| POS | 2H + 3F |
| OSP | 2G + C + 3U |
| OPS | 5G |

For SOP the two mixed-S windows can each contribute U. In the
remaining windows a constant subject leaves only OP. The direct
packing has at most one active pure strip per predicate when S is
constant, plus the strips crossing predicate boundaries. For PSO
and POS a direct window has at most two mixed-P strips covering a
fixed P. For OSP each direct pure-P run contributes up to two
mixed-O strips. Charge its mixed-P strips separately through C.
Pure-O candidates belong to at most three windows after projecting
on O. For OPS a direct pure-P run contributes up to three strips
by separation in OS, plus the mixed-P strips. When gᵢ = Mᵢ < tᵢ
charge the whole window through gᵢ. At any internal level, count
nodes crossing window or band boundaries separately by F + G.
Those contained within one band or direct window obey the same
separation argument. The heap bound follows as in revision 16.

Let T be the global predicate count, used only for the analysis.
Within an epoch, Uₑ ≤ R ⌈√(E min(T,R))/R⌉. Each window reaching the
stopping condition satisfies gᵢ ≤ Mᵢ²/E. Summing gives Gₑ ≤ Uₑ
plus at most min(T,R) for the single boundary window. These two
bounds are O(min(E^(2/3), √(ET))). The geometric sum over the
doubling epochs has the same order at E = L. Consequently pending
rows and the source window are each bounded by

```text
O(min(K^(1/3) N^(2/3), √(K N T)))   for 1 ≤ K ≤ N.
```

Heap heads have a separate O((U+G) log(L+1)) bound. Counting
predicates adds O(N log(R+1)) work and O(R+1) labels within an
epoch. An allocated window vector may retain its largest capacity
between windows. The measured process peak includes subsequent
verification.

### Weighted threshold lower bound

For low predicate counts, give each predicate cut weight w and
each subject and object cut weight one. On the full box
[0,q) × [0,t) × [0,q), N = tq², the weighted count of cuts is
2(q−1)+w(t−1). The sum of compulsory residuals now counts weighted
distance from each strip minimum. At most

```text
Σ over 0 ≤ p < t and wp < j of C(j−wp+1,2)
```

displacement vectors have weighted distance below j. Substitute
this sum for C(j+2,3) in revision 16's lower bound and divide by
the weighted count of cuts. With w = ⌊√K⌋ and t√K ≤ q, the first
Θ(√K) terms permit only predicate displacement zero and each charge
Ω(K) rows. Thus some order retains Ω(N√K/q) = Ω(√(KNt)) records.
Together with the cube example for high cardinality, this witnesses
the two regimes on families of inputs within the indivisible-strip
model. Other representations can retain unresolved rows in more
compact form. There is no general lower bound here on resident
memory in bytes.

### Evidence and regressions

[Known-length observations](../bench/vldb/unified/adaptive/evidence/auto-v17.jsonl)
and [unknown-length observations](../bench/vldb/unified/adaptive/evidence/online-v17.jsonl)
at `bb341c35552a71e12b5b4adc5778eb137d3b355c` use the same binary,
K = B = 256. The thin graph has shape 640 × 2 × 640. It also has
[chronological](../bench/vldb/unified/adaptive/evidence/thin-0-v17.jsonl)
and [fixed R = 16](../bench/vldb/unified/adaptive/evidence/thin-16-v17.jsonl)
controls. All 144 scans agreed with independent raw sorting, each
reading exactly one image worth of application bytes. The separate
Python verifier reconstructed every stopping decision and checked
all corners. No file other than the index received construction data.

| Input | Known / online windows | Known / online OPS-sort rows | Known / online image bytes | Known / online max pending | Fixed R=16 max pending |
|---|---:|---:|---:|---:|---:|
| Ontology | 7 / 20 | 0 / 32,768 | 357,144 / 372,124 | 9,617 / 11,449 | 57,173 |
| Citations | 29 / 81 | 0 / 0 | 1,329,300 / 1,372,468 | 12,121 / 14,744 | 59,500 |
| Wide IDs | 41 / 105 | 0 / 512 | 10,847,504 / 10,908,912 | 23,108 / 47,412 | 63,128 |
| Cube | 15 / 49 | 884,736 / 884,736 | 3,724,828 / 5,700,652 | 53,327 / 96,993 | 57,251 |
| Thin | 40 / 93 | 0 / 0 | 1,180,836 / 1,273,268 | 19,230 / 45,082 | 64,266 |

The weighted lower bound on the thin graph is 8,829 records.
Its chronological control reached 327,040 queued rows. The
known-length plan performs well on these low-cardinality inputs.
Its wide-ID OPS queue grew from the fixed layout's 7,792 to 20,204
to reduce the worst queue across orders. Doubling retains an
asymptotic guarantee but increases the number of simultaneous
partially consumed windows. On the cube it incurred a severe space
and queue penalty. Known-length build times for the five rows of
the table were 12.6, 58.0, 128.4, 167.3 and 90.4 ms. Corresponding
online times were 14.0, 113.5, 148.8, 186.2 and 88.7 ms. Shared
machine timings from a single build each are diagnostic only.

| Rows | Plan | Worst pending bytes, any T | Pending bytes if T ≤ 2 | Source rows, any T |
|---:|---|---:|---:|---:|
| 10,000,000 | known | 60,162,048 | 11,833,344 | 409,600 |
| 10,000,000 | online | 73,543,680 | 21,964,800 | 262,144 |
| 100,000,000 | known | 266,600,448 | 33,067,008 | 1,835,008 |
| 100,000,000 | online | 319,887,360 | 67,584,000 | 1,048,576 |
| 1,250,000,000 | known | 1,316,487,168 | 122,720,256 | 9,109,504 |
| 1,250,000,000 | online | 1,681,735,680 | 236,912,640 | 8,388,608 |

These are conservative dimensions at 24 bytes per queued triple
and K = B = 256, excluding the heap and active decoder. The number
of reads and directory bytes match revision 16 for equal N and K.
The predicate cap is a planning sensitivity and never passed to
the builder.

```sh
python3 -B "$d/disk_panel.py" "$new_auto" --input "$registered_dumps" --binary /tmp/tl-panel --cap 256 --mode auto --batches 256 --cases ontology citations wide cube thin
python3 -B "$d/disk_panel.py" "$new_online" --input "$registered_dumps" --binary /tmp/tl-panel --cap 256 --mode online --batches 256 --cases ontology citations wide cube thin
python3 -B "$d/disk_panel.py" --plan 10000000 100000000 --cap 256 --mode auto --batches 256 --predicates 2
```

## Exact point and pair access in the packed page tree

### How many false-positive strips are possible?

The [reader](../bench/vldb/unified/adaptive/paged/read.rs)
rejects a child when a fixed coordinate falls outside its stored
interval. A full point must therefore lie in the three-dimensional
box of each opened strip. The following bounds permit equal subject,
predicate and object IDs across different rows. They concern a single
request on a valid tree, with enough staging capacity to avoid
reopening a strip.

**A point touches at most 41 strips.** In the source SPO sequence, at
most two windows spanning the requested subject can contain other
subjects too. Among windows containing only that subject, at most
two spanning the predicate contain other predicates. At most one
remaining window covers the object because its SP pair is constant.

In a window with multiple subjects, the POS split gives at most two
mixed-P bands covering the requested P. Each has at most five
candidate strips by OPS separation. Across the pure-P bands the
strips remain separated in OS, giving at most three more. This
gives 13. With S constant, the corresponding bounds are two bands
of three plus one, giving seven. When S and P are both constant,
the physical order is O throughout. Direct POS windows satisfy the
same bounds by separation. Summing gives 2·13 + 2·7 + 1 = 41.

**Directory depth.** Consider the disjoint consecutive intervals
of strips at one internal level. For those crossing a source window
boundary, enlarge each to complete windows. The first, third, fifth
and subsequent odd intervals are disjoint after enlargement. A
crossing interval in between must have passed a window boundary.
The even intervals have the same property. SPO separation limits
the total to ten point candidates. Within one window repeat this
argument for groups crossing POS band boundaries. This adds up to
ten for a mixed-S window and six for a pure-S window by separation
in PO. Remaining groups contained in a band obey the previous
13 and seven bounds. For an SP-constant window all the groups are
ordered O, including those crossing a band. Thus at most
10 + 2·(10+13) + 2·(6+7) + 1 = 83 nodes at any nonroot internal
level can require reading. There is one unconditional root, plus
the footer. With L strips the number of reads for a complete
membership probe is O(1+log₆₄ L). The original measurement check
at `0641a647` used the looser 5³ leaf bound and 185 per internal
level. The more precise argument uses the ordering of pure bands.

**Two fixed coordinates.** Let Z be the exact number of returned
triples. At most ⌈Z/K⌉ strips can consist solely of matching
triples, since only the last one can be short. For the remaining
candidates use U, G, F and C from revision 17.

| Fixed fields | Extra candidate strips | Argument |
|---|---:|---|
| SP | 4U | At most two mixed-S windows and two constant-S mixed-P windows. |
| SO | 2U + 2G + C | Charge mixed-S windows in full. For fixed S use the mixed-O analysis of the OSP scan. |
| PO | 10F | Per window at most two mixed-P bands. In each there are at most two mixed-O strips and two pure-O mixed-P strips. Across pure-P bands at most two strips mix O. |

A direct POS window satisfies the PO case with at most four
partially matching strips. These are worst-case upper bounds.
An interval on the third field can discard more candidates. For
a narrower interval the general pair bound uses Z for the entire
pair. A singleton interval on the third field has the point bound.

### Ten million triples

The [generator](../bench/vldb/unified/adaptive/seeded.py) at
`a7202e5c5ce75a1a4b0a77aea3da1c5c8172fe3b` produced one immutable
240,000,000-byte file, strict SPO u64 triples in little-endian
order. Seed `0x17a2b3c4d5e6f709` gave SHA-256
`6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d`.
A separate system checksum agreed. Each of 500,000 subjects has
20 outgoing edges. Objects occupy distinct residues modulo 20.
Four slots point within the local subject cluster, four into a
small hub population and twelve across the full subject domain.
The most common predicates have 40%, 20% and 15% of edges. The
first half uses eight predicates, the second 128. This synthetic
input has fixed degree on the subject side.

[The ledger](../bench/vldb/unified/adaptive/evidence/scale-v17-10m.jsonl)
records the four builds and their queries at
`0641a6477dc1d0ee08e9f574723b21f04a7450e3`, one worker. The
[driver](../bench/vldb/unified/adaptive/scale_panel.py) verifies
the raw SHA-256 before and after the run. It keeps one output image
at a time and requires at least 15 GiB free while polling children.
The peak sampled sum of named workspace file lengths was
412,202,289 bytes, including the raw input, largest index, manifest
and query trace. This excludes allocation granularity and temporary
process logs. Each construction streamed into the final file with
zero bytes of spill. The separate raw-sort oracle peaked at
482,197,504 bytes RSS. Timing here is a single local macOS
observation per layout and order, with no controlled cold cache or
randomized interleaving.

All use K = B = 256. The table counts complete files without an
external RDF term dictionary. Navigation includes the common
2,227,308-byte directory apart from its checks and footer, which are
in framing. The replica field is zero. Physical strip order changes
how many local predicate fragments pay for repeated axes and headers.

| Physical order | Parts | Payload | Navigation | Framing | File bytes | B/triple | Build + write s | Build + verify peak MiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Chronological | 1,464,844 | 73,470,928 | 21,460,248 | 77,270,656 | 172,201,832 | 17.22 | 3.288 | 4.22 |
| Fixed R = 32 | 113,668 | 39,730,616 | 7,842,872 | 7,009,504 | 54,582,992 | 5.46 | 2.456 | 18.23 |
| Known length | 137,705 | 40,986,528 | 8,201,576 | 8,259,428 | 57,447,532 | 5.74 | 1.766 | 23.52 |
| Online | 137,005 | 42,224,584 | 8,311,744 | 8,223,028 | 58,759,356 | 5.88 | 2.833 | 17.45 |

The known-length builder used 46 source windows, 13 requiring OPS
subdivision and a largest window of 1,600 strips. Online used 148
windows across 17 epochs, 41 subdivisions and a largest window of
1,024 strips. All four reopened images matched the complete source
row by row in SPO. Every one of 24 scans checked strict increase and
matched its order's count and rolling 64-bit digest from a separate
raw sort. Each issued 39,686 reads and as many seeks, including
39,063 strips, 622 internal nodes and one footer. Each returned
exactly the file size. These are application reads, subject to the
operating-system cache.

| Physical order | SPO s | SOP s | PSO s | POS s | OSP s | OPS s | Max queued triples | Max scan RSS bytes |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Chronological | 4.22 | 5.06 | 3.19 | 7.86 | 10.32 | 9.64 | 9,761,190 | 254,361,600 |
| Fixed R = 32 | 2.80 | 3.14 | 2.61 | 1.87 | 2.20 | 2.38 | 233,283 | 10,108,928 |
| Known length | 2.88 | 2.84 | 2.73 | 2.02 | 1.98 | 2.02 | 320,968 | 11,534,336 |
| Online | 3.60 | 3.76 | 3.29 | 2.40 | 3.30 | 4.01 | 263,512 | 19,595,264 |

The [probe](../bench/vldb/unified/adaptive/diagnostics/prefix.rs)
takes four registered rows covering local, hub, common and rare
targets. For each row in every order it requests a full point,
a guaranteed miss with a different object of the same residue,
a complete two-value prefix, a singleton interval on the free
coordinate and a seek under the first field. All 480 probes matched
the independent raw-sort oracle. Counts and rolling digests are
checked, with a separate strict-order assertion. The driver
recomputes the tree from raw strip coordinates and predicts the
number of matching nodes and strip bytes. Equality is required for
complete probes. A seek may stop earlier. The sample is deliberately
small, and several logical orders share the same lookup.

| Physical order | Hit bytes | Miss bytes | Pair bytes | Unit range bytes | Seek bytes | Largest pair in strips |
|---|---:|---:|---:|---:|---:|---:|
| Chronological | 303,144 | 303,144 | 1,278,245,928 | 303,144 | 36,516,800 | 39,063 |
| Fixed R = 32 | 333,216 | 327,936 | 5,197,192 | 333,216 | 736,424 | 208 |
| Known length | 347,760 | 347,808 | 5,076,032 | 347,760 | 856,200 | 322 |
| Online | 377,184 | 377,136 | 10,245,888 | 377,184 | 1,666,320 | 344 |

Each column of byte totals covers 24 calls. Pair probes returned
2,724 triples per layout. Exact hits needed at most two chronological
strips and three in the packed layouts. Thus the large savings on
pairs accompany *more* exact-point traffic. The chronological pair
median was 55.7 µs yet its maximum reached 1.65 s. Known-length
pair calls had a 572.2 µs median and 1.27 ms maximum. The expensive
chronological calls dominate total bytes even though most calls were
cheap. These controls isolate ordering within the experimental
architecture. Conclusions about production systems require their
separate common-input runs.

```sh
mkdir "$new_source"
python3 -B "$d/seeded.py" "$new_source/rows.bin" --rows 10000000 --seed 0x17a2b3c4d5e6f709 --reserve-gib 15 > "$new_source/manifest.json"
nice -n 15 python3 -B "$d/scale_panel.py" "$new_scale" --input "$new_source" --binary /tmp/tl-panel --cap 256 --factor 32 --reserve-gib 15 --scratch-mib 700
python3 -B "$d/scale_panel.py" --replay "$d/evidence/scale-v17-10m.jsonl"
```

The generator also accepts `-` for a binary stdout stream, in which
case its JSON receipt goes to stderr. A 100-million-row source would
take 2,400,000,000 bytes before indexing. It has not been generated
here. The listed 700 MiB envelope and raw-sort verification harness
were sized for ten million.

## Revision 18. A disk join with no repeated reads

### Query and prior work

For fixed s,p,q,r compute the sorted positive multiplicities

```text
X = { x | (s,p,x) }    Y = { y | (s,r,y) }
c(y) = |{ x in X | (x,q,y) }|   for y in Y.
```

Summing c(y) gives the shared triangle aggregate. The operator
emits a count per endpoint for use by later weighted queries.
False callbacks stop emission after evaluation. The current disk
path supports this fixed shape on a set of triples. It does not
implement a general SPARQL evaluator.

Early [spatial join work by Brinkhoff et al.](https://iapg.jade-hs.de/files/iapg/mitglieder/brinkhoff/paper/SIGMOD93.pdf)
already coordinates hierarchical traversal through bounding boxes
and page buffers. [Abadi et al.](https://web.stanford.edu/class/cs245/spr2019/readings/c-store-compression.pdf)
integrate compression and execution, including aggregation.
[Zhu et al.](https://www.vldb.org/pvldb/vol10/p889-zhu.pdf) use
filters to propagate constraints between joins. The new question
here is whether an operator can read the *exact union* of both
anchor covers and an endpoint-filtered middle cover on one tree
when those endpoints are unknown at the start.

### Operator and proof

```text
Before     two sorted anchor neighborhoods
              -> one complete forward q probe per x -> count hits in Y

After      traverse both anchor covers together
              -> save opened q candidates -> collect and sort X and Y
              -> defer unopened q subtrees   |
                                             v
           apply exact endpoint sets to both collections
              -> local compressed rectangle -> accumulate into c(y)
```

The [operator](../bench/vldb/unified/adaptive/paged/read/join.rs)
uses the reader's selection and leaf interfaces. The reader has no
dependency on the join. A subtree is an anchor candidate A when its
S interval contains s and its P interval contains p or r. Traverse
such children, collecting the two endpoint sets from local scans.
If p = r, collect the common neighborhood only once. Save a visited
leaf when its P interval also contains q. When a child outside A
can contain q, defer its descriptor and leave the subtree unopened.
All other children can be discarded.

After extraction, sort the endpoint vectors. Each is distinct
because the source is a set. Apply the middle condition M to saved
leaves and deferred roots. It requires q in the P interval and at
least one member of X and of Y in the respective S and O intervals.
Sorted-vector lower bounds decide the latter tests exactly. Enter
only qualifying deferred subtrees, testing M again at each child.
Project the clipped X and Y onto the local axes through the
[same rectangle view](../bench/vldb/unified/adaptive/query/aggregate.rs)
as revision 14. Every middle triple has one owner. A matching
triple therefore increments the correct y counter exactly once,
even with equal predicates, self-loops or multiple x reaching y.

A and M are ancestor-closed because child intervals shrink. For a
nonempty file, let V include the footer and unconditional root.
Every nonroot block read by the operator belongs to A ∪ M. Every
block in A is visited in the first phase. For a block in M outside
A, its first ancestor outside A, possibly itself, was deferred.
The remaining path passes M. A leaf in both was saved. Thus the
read blocks are exactly V ∪ A ∪ M. Saved leaves and deferred
subtrees are disjoint, and no deferred subtree contains another.
No byte is read twice. Empty files require the footer alone.

Compare with a specified baseline using one open, reading both
full anchor neighborhoods once (one when p=r) and, for nonempty
X and Y, probing all rows (x,q,*) separately for each x. Let U
be its union of distinct blocks. Each M-block contains q and
spans at least one such x, so it belongs to U. Thus

```text
bytes(V ∪ A ∪ M) ≤ bytes(U) ≤ bytes of complete repeated probes.
```

This claim depends on complete forward probes. It makes no
dominance claim for seek-based intersections or early termination.
The [independent model](../bench/vldb/unified/adaptive/join_model.py)
computes all three quantities from raw neighborhoods and rebuilt
descriptors. It separately counts endpoint multiplicities by
streaming the raw relation. The [byte guard](../bench/vldb/unified/adaptive/paged/tests/join.rs)
checks every read position and fails on a second read, across all
256 relations over two identifiers and larger split-root fixtures.

The first phase uses the two endpoint vectors, saved local
relations and a frontier of deferred descriptors. A deferred root
has a traversed parent. There are at most 64 such children per
visited internal node. M tests take logarithmic searches in X and
Y. Projected indices, anchor sorting and any local decoding are
charged separately. The reported saved bytes sum the original
serialized lengths. Opened structures and allocator overhead are
reflected separately in process RSS.

### Diagnostics

The [ledger](../bench/vldb/unified/adaptive/evidence/forest-v18.jsonl)
at `30c6ae46c07d9780983df2e5925bdfdb1cfdb218` compares 54
requests with two plans in each direction of a mirrored schedule,
216 executions total. All counts, endpoint digests, read bytes,
seek counts and projected anchor decode counts agreed with the
independent model. Images use known-length packing and K = 256.
Columns report totals for one trace. The time columns use means
of two starts per plan on the local machine.

| Input | Nonempty | Witnesses | Repeated bytes | Union U | Actual bytes | Full triples decoded, repeated / actual | ms, repeated / actual |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 0/10 | 0 | 775,152 | 470,084 | 355,916 | 30 / 14 | 3.78 / 1.84 |
| Citations | 10/10 | 3,453 | 23,704,576 | 5,597,144 | 2,926,264 | 13,259 / 481 | 135.08 / 20.06 |
| Seeded 1M | 5/12 | 68 | 4,674,808 | 1,615,864 | 842,680 | 558 / 102 | 21.86 / 4.52 |
| Complete | 8/10 | 131,072 | 6,632,472 | 314,424 | 314,424 | 133,120 / 2,048 | 37.28 / 2.69 |
| Hub | 10/12 | 27,044 | 10,322,344 | 130,472 | 124,576 | 31,444 / 3,216 | 45.09 / 1.55 |

On the complete graph the extra Y test saved zero bytes. On
citations it removed 2,670,880 bytes beyond eliminating duplicate
page reads. On ontology every answer was empty. The seeded graph
is the small version of the ten-million-row generator. The complete
fixture uses 128 subjects, four predicates and 128 objects. The hub
has 512 subjects with two predicates. Subject zero reaches all
objects through each predicate, all other neighborhoods have size
12. Real-data subjects come from ten predetermined source
positions per input. This small sample supports correctness and
work attribution. Production query latency remains unmeasured.

Retained candidate bytes peaked at 45,576 on citations, where the
process high-water mark rose from 2,850,816 to 3,227,648 bytes.
In general the number of retained leaves can grow with the anchor
degree. This motivates exploiting predicate equality when a
middle witness is the anchor itself.

```sh
python3 -B "$d/join_panel.py" "$new_join" --input "$registered_dumps" --binary /tmp/tl-panel
python3 -B "$d/join_panel.py" --replay "$d/evidence/forest-v18.jsonl"
```

## Revision 19. Separate the starting subject as a witness

### Invariant

When q=p or q=r, the anchor extraction already gives the entire q
row of s. The [join](../bench/vldb/unified/adaptive/paged/read/join.rs)
can determine its contribution without reopening or retaining that
row's owner. For s outside X it contributes zero. For s in X and
q=r, increment every counter of Y by one. For s in X and q=p≠r,
increment exactly the counters in X ∩ Y by merging the sorted
vectors. A rank omission excludes x=s from subsequent local
projections, retaining the original endpoint positions.

```text
Before   save every opened q candidate -> sort endpoints -> project X × Y
After    release pure-s strips when q=p or q=r
             -> sort endpoints -> count the x=s contribution if applicable
             -> project remaining source ranks × Y
```

The resulting witnesses partition the original ones into x=s and
x≠s. For equal anchor predicates the first part is handled from the
anchor sets. With three different predicates the old plan applies.
Every q descriptor containing s when q=p or q=r is an anchor
candidate. Excluding s can only alter work inside blocks already
covered by the anchor traversal. The two plans read identical file
regions. The byte guard compares their complete position sets,
including early output stops.

### Bound independent of anchor degree

Let U again denote the largest number of strips in one source
window. Set b = 2 when q=p or q=r, otherwise b = 4. With a shared
predicate we retain only strips spanning s and containing another
subject. At most two mixed-S source windows qualify. For q different
from both anchor predicates, an additional candidate in a pure-S
window must span q and at least one other predicate. Among the
pure-S windows at most two mixed-P windows can span q. Thus at
most bU saved strips suffice. A single undivided root meets the
bound trivially. No degree assumption enters this count.

A deferred child's parent contains an anchor and spans q. For a
shared predicate the child lacks s, so the parent is mixed in S.
Otherwise a pure-S parent must be mixed in P. At height h above
the leaves a qualifying parent wholly inside a source window
is one of at most ⌊bU/64ʰ⌋ + 1, including the possible partial
subtree. For parents crossing windows, enlarge to complete windows
and apply the odd/even argument from exact lookup. Each parity
class contributes at most b candidates. The extra term for mixed P
only applies when the enlarged group has constant S. With H the
root height, an upper bound on deferred descriptors for H ≥ 1 is

```text
64 · [1 + Σ(1 ≤ h < H) (⌊bU/64ʰ⌋ + 1 + 2b)] = O(U + H).
```

This bounds saved strips and subtree descriptors. The endpoint
lists and counters are still O(|X|+|Y|) words. A high-degree
subject can make that term linear.

### Check and limitations

The [ledger](../bench/vldb/unified/adaptive/evidence/isolate-v19.jsonl)
at `cb0a65767af79af6e6a5d24dda8964f5845a7f34` adds a single-subject
graph with neighborhoods of 131,072, 65,536 and 32,768 targets.
The 59 requests across six inputs, two plans and two mirrored
starts gave 236 matching executions. Independent predictions cover
the retained leaf lengths, reused leaves, deferred root count, file
bytes and endpoint results.

| Input | Peak saved bytes before / after | Projections before / after | Self contributions | Witnesses |
|---|---:|---:|---:|---:|
| Single subject | 278,528 / 0 | 2,048 / 512 | 327,680 | 393,216 |
| Complete | 2,496 / 2,496 | 512 / 512 | 512 | 131,072 |
| Hub | 3,460 / 2,916 | 145 / 135 | 1,584 | 27,044 |
| Ontology | 39,828 / 39,828 | 32 / 32 | 0 | 0 |
| Citations | 45,576 / 45,576 | 2,431 / 2,431 | 0 | 3,453 |
| Seeded 1M | 63,064 / 63,064 | 107 / 107 | 24 | 68 |

On the single-subject graph the peak went from 512 retained
strips to none and process RSS from 6,750,208 to 5,914,624 bytes.
The complete graph saved no strip and sometimes required two local
source ranges around the omitted rank. Citations had no exploitable
self witness in these requests. Concurrent machine load made this
panel unsuitable for throughput comparisons.

```sh
python3 -B "$d/join_panel.py" "$new_isolation" --binary /tmp/tl-panel --input "$registered_dumps" --cases star complete hub ontology citations seeded --peel
```

## Revision 20. Share blocks and complete witness rows across requests

### Batch semantics and related work

The [operator](../bench/vldb/unified/adaptive/paged/read/batch.rs)
takes up to 64 fixed-subject endpoint requests. Position is the
request identity, including for duplicates. For each position it
emits positive endpoint multiplicities in ascending ID order.
These are independent triangle requests. CRJ reachability and
dynamic frontier certificates remain separate research questions.

Shared operators and tuple-to-query bitmaps are established
[database techniques](https://www.vldb.org/pvldb/vol6/p637-psaroudakis.pdf#page=4).
Bit fields for simultaneous independent graph searches also have
direct [precedent in MS-BFS](https://db.in.tum.de/~kaufmann/papers/msbfs.pdf#page=4).
Here the specific observation is that an extracted anchor row
provides *all* middle witnesses for that row in any other request.
This gives an exact union-of-reads proof even after removing the
overlapping computations.

```text
Before    each request -> traverse its own covers -> local counts
After     register distinct (subject,predicate) anchors
              -> one traversal -> sorted neighborhoods
              -> count all known middle rows from those neighborhoods
              -> project only remaining rows on saved and deferred blocks
              -> emit independently by request position
```

The [shared traversal](../bench/vldb/unified/adaptive/paged/read/deferred.rs)
owns archive reads and consumes its pending state once. Single and
batched join plans supply anchor and middle tests. A registry
interns the at most 2B distinct anchors of B requests. For request
i the known middle rows are exactly x ∈ Xᵢ with (x,qᵢ) in the
registry. For each such x, intersect that registered neighborhood
with Yᵢ and increment its matching counters. Remove x from the
local matrix requests. Each original witness is counted either in
this intersection or in one compressed owner strip. Position
indices prevent pairs from different requests combining.

Every descriptor covering a removed middle row also spans its
registered anchor. Removing the row can only affect blocks already
read by the first phase. Hence the full read set equals the union
of the individual read sets. Each block is opened once in the
batch. A single-subject strip can be discarded after extraction
when all its possible q rows for that subject are registered.
Otherwise a retained strip can be charged to an anchor (s,p) in
its box. It either lies in one of two mixed-S windows covering s,
or its source window has constant s and mixes p with at least one
unregistered q, so lies in one of two mixed-P windows covering p.
There are at most 4U saved strips per distinct anchor. This
bound can exceed the whole archive and is separately capped by L.
Endpoint vectors, output counters, filtered source vectors and
the registry itself still require memory.

### Independent read and result checks

The [ledger](../bench/vldb/unified/adaptive/evidence/shared-v20.jsonl)
at `999b7fffe9399d8f6587d6e9af07600045cee078` compares independent
revision 19 requests on a shared open file, batched page access
without known-row elimination, and the batch reusing complete
anchor rows. The [model](../bench/vldb/unified/adaptive/batch_model.py)
checks the exact block union and the counts contributed by other
queries' anchor rows. The Rust byte guard checks the union of
individual *positions* for batches of size 1, 5 and 64, including
early output stops. All 118 requests matched across the three plans
and two process starts per plan.

| Input | Requests | Witnesses | Single bytes | Batch bytes | Full triples decoded, single / batch | Contributions from other subjects | Remaining projections |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 10 | 0 | 355,664 | 267,692 | 14 / 14 | 0 | 32 |
| Citations | 10 | 3,453 | 2,926,012 | 1,269,988 | 481 / 481 | 0 | 2,431 |
| Seeded | 12 | 68 | 842,372 | 405,972 | 102 / 45 | 0 | 107 |
| Complete | 10 | 131,072 | 314,172 | 64,548 | 2,048 / 1,024 | 1,024 | 512 |
| Hub | 12 | 27,044 | 124,268 | 27,148 | 3,216 / 1,072 | 108 | 134 |
| Overlapping roots | 64 | 241,292 | 1,718,956 | 41,728 | 13,376 / 13,376 | 0 | 2,816 |

The final case uses 64 roots. Each selects the same first 64
sources, 16 sources shared with seven other requests and one
private source. All select the same 128 targets. A modular predicate
defines the middle edges. No requested middle row is a registered
anchor, so eliminating known rows gives no improvement. In the
complete case additional projection work can even outweigh sharing
when a previously contiguous set becomes fragmented. On citations
all ten queries had distinct anchors and gained only from sharing
file access. The three resource dimensions need separate accounting.

```sh
python3 -B "$d/batch_panel.py" "$new_batch" --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/batch_panel.py" --replay "$d/evidence/shared-v20.jsonl"
```

## Revision 21. Choose shared witnesses per strip

[Matrix common subexpression elimination](https://www.sciencedirect.com/science/article/pii/S0021999113002209)
and [closure optimization by a cut](https://publications.polymtl.ca/6083/1/EP-R-75-60_Picard.pdf#page=7)
have direct precedent. This experiment concerns a narrower choice
that follows from the residual rows of revision 20. Which disjoint
row sets of a compressed predicate strip should be projected once
for multiple requests, when each separate request only has to
submit its target vector once? The design changes no stored bytes.

```text
Before    strip -> clipped per-request (X,Y) -> counts

After     strip -> clipped requests -> row owners and column owners
                  -> select complete groups or independent leftovers
                  -> one compressed projection per selected group
                      -> scatter by intersecting the two owner sets
                  -> one residual projection per activated request
                  -> add into the same per-request endpoint counters
```

### A restricted optimum

Fix a predicate and a strip. Let Xᵢ and Yᵢ be the clipped lists for
each request, omitting empty pairs. Group the distinct x by the
nonempty set m of requests whose Xᵢ contains x. For group Gₘ let
Uₘ be the union of Yᵢ for i in m. Sharing the entire group computes
the count of rows of Gₘ reaching y for each y in Uₘ. A contribution
goes to precisely the intersection of m with the requests selecting
y. Group membership is constant for every x of the group, so no
edge from a different request can enter that count. Each unshared
group contributes via its own requests. The source groups partition
the remaining rows, and revision 20 already removed all witnesses
counted directly at the anchors. These disjoint contributions add
to the requested endpoint frequencies.

Let J equal the number of projection calls plus the number of
submitted row and target labels. Sharing costs Sₘ = 1 + |Gₘ| + |Uₘ|.
Rejecting a group costs Rₘ = |m| |Gₘ| in submitted rows. Each
request i incident to any rejected group costs Dᵢ = 1 + |Yᵢ|
once, since all its residual rows can be submitted together in
sorted order. The [selector](../bench/vldb/unified/adaptive/paged/read/batch/signatures.rs)
places a rejected group and every activated request on the source
side of a cut. Source-to-group capacity Sₘ charges for sharing,
group-to-sink Rₘ charges for rejection, request-to-sink Dᵢ charges
for activation. Hard group-to-owner arcs enforce the incidence
condition. With the independent cost below 2⁶¹ the hard capacity
2⁶¹ exceeds a feasible cut. Above or at that bound the code uses
the independent plan. A single request can also go directly to
the rectangle operator.

Every plan induces a cut with the same J. Conversely an optimal
cut has exactly the required activated requests, as extraneous
ones would cost a positive Dᵢ. Thus the computed optimum is at
most either endpoint policy's J under this model. Equal cost to
the independent plan takes the independent path. This result
excludes partial group sharing and more general factorizations.
J omits the cost of the selector, result scatter, compressed
rank operations and cache behavior.

The [independent checker](../bench/vldb/unified/adaptive/signature_model.py)
rebuilds the clipped requests from raw input and the strip
schedule. It starts with ∑ min(Sₘ,Rₘ), then allocates each
positive Sₘ − Rₘ across the group's owners subject to each Dᵢ.
Any feasible allocation lower-bounds the extra cost. A shared
group pays the full difference, while the allocations of all
rejected groups fit within the activated owner charges. The
checker reroutes allocations on alternating paths. Attaining
the resulting lower bound with the recorded projection counts
certifies optimality independently of the Rust graph code.

With B ≤ 64 requests, H submitted labels before sharing, A
distinct rows, Z distinct targets, C row groups and T different
target owner sets, ordered maps require O(H log(1+H)) setup.
Group widths take O(CT) mask checks. The cut uses V = C+B+2
vertices and E = B+2C+∑|m| arcs before residual edges, with the
general O(V²E) blocking-flow bound. Sharing can scan Z targets
per selected group. Each routed positive count uses a binary
search in the destination vector. The workspace is O(H+V+E)
beyond the retained strips and counters. Graph counters charge
both residual directions in buffered positions. These counters
omit allocator metadata and internal graph search stacks.
Separate process RSS measurements include them.


### Small fixtures and failures

The [ledger](../bench/vldb/unified/adaptive/evidence/signatures-v21.jsonl)
at `897dc43b79a0c6692dd990985a0e14d5a036e277` checks 126 requests.
Each plan ran twice in opposite order against the same images.
All ordered digests and multiplicities matched. The independently
derived file bytes and seeks stayed unchanged for every plan.
The three entries in each cell correspond to direct submission,
sharing every class and the cut, respectively. Local bytes are
nominal index inspections including repeated accesses within an
opened strip. The final column reports means of the two process
starts on a contended workstation for diagnosis only.

| Fixture | J | Local bytes | Mean ms |
|---|---:|---:|---:|
| Ontology | 110 / 110 / 110 | 87,121 / 87,121 / 87,121 | 1.28 / 2.68 / 1.30 |
| Citations | 23,232 / 24,965 / 23,232 | 3,767,191 / 3,878,672 / 3,767,191 | 10.40 / 14.02 / 26.51 |
| Seeded 1M | 637 / 601 / 601 | 159,791 / 155,560 / 155,560 | 2.70 / 3.69 / 3.03 |
| Complete | 16,768 / 4,192 / 4,192 | 669,152 / 200,480 / 200,480 | 1.23 / 1.20 / 1.28 |
| Hub | 17,995 / 12,550 / 10,706 | 1,178,749 / 666,404 / 642,122 | 1.04 / 2.24 / 1.32 |
| Overlapping roots | 117,184 / 23,787 / 23,770 | 6,539,770 / 2,078,983 / 2,092,524 | 6.63 / 6.55 / 6.63 |
| Mixed groups | 1,146 / 351 / 283 | 121,142 / 53,488 / 48,064 | 0.16 / 0.18 / 0.21 |

The new mixed fixture uses eight requests, a common set of 64
middle rows, one pairwise row and one private row per request.
All 702 witnesses agreed. Two local optima strictly improved on
both endpoint policies. This is evidence that mixed plans exist.
On the overlapping roots, J decreased further than sharing every
class yet local bytes rose by 13,541. On citations the cut built
5,581 vertices and 8,390 arcs and shared zero classes. Buffered
positions increased from 20,614 to 79,050, with peak RSS of
4,521,984 and 4,751,360 bytes respectively. The cost model misses
real expenses even when it predicts its own objective exactly.

```sh
python3 -B "$d/batch_panel.py" "$new_cut" --binary /tmp/tl-panel --input "$registered_dumps" --cut
python3 -B "$d/batch_panel.py" --replay "$d/evidence/signatures-v21.jsonl"
```

## Revision 22. Share a physical source word across requests

The cut in revision 21 can pay to optimize a plan that performs
no sharing. The next experiment instead registers a mask for each
source and target label once per predicate. It evaluates all
requests on a single forward pass through the selected strips.
Relevant precedents include [vertical bit-parallel scans](https://quickstep.cs.wisc.edu/pubs/bitweaving-extended.pdf#page=13),
[multi-terminal decision diagrams](https://ris.utwente.nl/ws/portalfiles/portal/268939356/Baier1999multi_terminal.pdf#page=1)
and [matrix operations on compressed graphs](https://link.springer.com/article/10.1007/s42979-022-01084-2).
Here the test concerns adapting the decision to the endpoint masks
in one occurrence word while handling two independent boundaries.

```text
Before    each selected strip -> clip each request
               -> build row classes, target classes and flow network
               -> many projections -> endpoint counters

After     predicate -> register residual source and endpoint masks once
               -> translate onto local ranks for each strip
             /    -> project classes on the inverse directory
            /     -> split each occurrence word by active source masks
                         -> endpoint segments -> request counters
```

### Representation and proof

The [registry](../bench/vldb/unified/adaptive/query/aggregate/registered.rs)
maps each residual source x to its request bitset M(x), and each
target y to N(y). Positions remain unique even for identical
requests. A part need not be projected if the union of its source
masks and the union of its target masks are disjoint. The rank
control groups sources by M(x) restricted to the local target
union. It uses revision 14's compressed column counting per group.

The [word traversal](../bench/vldb/unified/adaptive/bands/owners.rs)
instead consumes occurrences in (source band, target, source)
order. Each physical word holds 64 occurrence positions, one
terminal marker per position and b source-coordinate planes.
The final word may have unused positions. Fill a local table of
target ranks in segment order. An incomplete segment carries
one rank into the following word. Let A be the bitwise union of
N(y) over this word's target ranks.

Within each source band overlapping the word, split the occupied
positions recursively on descending source bits. Stop whenever
all local ranks in the dyadic interval have the same M(x) ∩ A.
A missing high half in the final band requires no bit test. Each
actual split reads a plane at most once per word, since the word
owns the plane cache even across a band boundary. The source
groups partition the occupied positions exactly. For each group's
first remaining position, the number of preceding terminal bits
selects its target rank, and the next terminal bounds the segment.
A missing next terminal means the segment continues through the
end of the word. The group's population within this segment is
added to every counter in M(x) ∩ A ∩ N(y). Since N(y) ⊆ A the
restricted mask is exact. Repeated pieces of one segment or one
target in multiple bands simply add.

With n edges the selected part loads exactly ⌈n/64⌉ terminal
words and at most b⌈n/64⌉ source words regardless of request
overlap. This bound excludes axis lookups, occurrence boundaries,
packed target labels and scatter. A part with h source and t
target labels takes O(h+t) extra local positions. Registering H
residual labels takes O(H log(1+H)) time and O(H) space. For each
word-band intersection the interval tests inspect at most the
band height times b+1 entries. There are at most n nonempty
position-segment contributions per part. A contribution writes
to at most 64 counters with a binary search for the target in
each request. This last term can dominate even when plane traffic
is low. The existing rank operator covers non-band parts.

### Results and limits

The [independent oracle](../bench/vldb/unified/adaptive/planes_model.py)
recomputes the serialized size for each band width from raw
triples, sorts the occurrences and predicts which planes
distinguish owners on occupied dyadic intervals. It also predicts
the exact number of routed partial counter writes. All predictions,
ordered answers and file reads matched the [ledger](../bench/vldb/unified/adaptive/evidence/planes-v22.jsonl)
at `1ae36a9f6b3661c7a06c578f12480c7b8428a7c6`. The 126 requests
ran twice per method. A separate Rust test exercised all eleven
widths from 0 through 10, 64 lanes, the slot fallback and targets
with 257 incoming edges spanning several words.

| Input | Direct local bytes | Cut | Rank control | Word pass | Source words used / available | Routed writes, ranks / words |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 87,121 | 87,121 | 90,584 | 98,045 | 56 / 224 | 0 / 0 |
| Citations | 3,767,191 | 3,767,191 | 4,813,199 | 5,555,219 | 19,345 / 33,468 | 1,939 / 3,420 |
| Seeded 1M | 159,791 | 155,560 | 200,429 | 211,580 | 104 / 428 | 15 / 24 |
| Complete | 669,152 | 200,480 | 113,888 | 78,944 | 512 / 2,048 | 8,192 / 14,336 |
| Hub | 1,178,749 | 642,122 | 194,645 | 76,573 | 292 / 1,320 | 3,738 / 6,929 |
| Overlapping roots | 6,539,770 | 2,092,524 | 1,555,568 | 552,515 | 297 / 745 | 20,412 / 52,484 |
| Mixed groups | 121,142 | 48,064 | 38,520 | 24,005 | 16 / 26 | 112 / 149 |

These are total nominal local index reads including anchor
extraction. The disk byte sets remain identical. On citations
the word pass buffered 561,718 positions against 20,614 direct.
The sample means were 9.05 and 7.61 ms with peak RSS of 4,751,360
and 4,603,904 bytes respectively. On overlapping roots the
corresponding times were 1.26 and 4.03 ms and RSS 3,424,256
and 2,899,968 bytes. This shared workstation diagnostic cannot
establish throughput. All three sparse fixtures show a local
byte regression. Reducing source plane accesses alone leaves
the local axes and scatter as potentially expensive operations.

```sh
python3 -B "$d/batch_panel.py" "$new_words" --binary /tmp/tl-panel --input "$registered_dumps" --planes
python3 -B "$d/batch_panel.py" --replay "$d/evidence/planes-v22.jsonl"
```

## Revision 23. A safe bound on local index reads

The [sequential reader](../bench/vldb/unified/adaptive/packed/mod.rs)
consumes each packed word at most once. A reservoir of 128 bits
handles every width through 64, including codes that cross word
boundaries. The iterator charges the whole field up front, even
when the rest of an axis is irrelevant. Apply this reader to
the local axes, band ends and target ranks. Together with the
preceding word traversal this visits only disjoint fields and a
subset of the occurrence planes. It charges at most the size C
of the entire strip for one such predicate projection. The
shared predicate lookup precedes the comparison on both routes.

```text
Before    chosen predicate -> project ranks or scan physical words

After     pure strip bounds and request lists -> lower bound L
                  L >= C -> sequential fields, selective source planes
                  L <  C -> original direct projection per request
              mixed strip -> original direct projection per request
```

For the [decision](../bench/vldb/unified/adaptive/paged/read/batch.rs)
restrict attention to a strip with one predicate, one part and
the band representation. Its bounding box gives the exact
minima and maxima of each axis. For a clipped nonempty request
the direct implementation first reads a four-byte length and
two endpoint IDs, charging at least 4 + 2×9 = 22 nominal bytes.
Every clipped source then incurs a lower-bound lookup of 13
bytes and an ID comparison costing at least 9. Even an absent
label has a successor because it lies inside the bounds. If a
clipped source equals either extreme, the source lookup must
succeed and the direct method also probes every clipped target.

Write aᵢ = 1 when a source at one of the bounds is present.
For the nonempty clipped requests let L = 22∑(1+|Xᵢ|+aᵢ|Yᵢ|).
Admit the sweep only if L≥C. The measured sweep charge must then
be at most C, and the direct charge at least L. Other strips
keep the direct plan. Lazy registration of the per-predicate
owner maps adds memory and sorting but reads no index bytes.
Hence total local index bytes cannot exceed the direct method
under the current metering definitions. This guarantee depends
on the concrete lookup implementation and requires rechecking
if it changes. It gives no guarantee on CPU, allocator traffic,
cache misses or latency.

The [independent model](../bench/vldb/unified/adaptive/sweep_model.py)
recomputes eligibility from raw edges, descriptor lengths and
requests. It also predicts the exact charged sweep fields,
including partial final words. The proof control runs the
original algorithm on the same eligible strips and records
its actual charge. The [ledger](../bench/vldb/unified/adaptive/evidence/sweep-v23.jsonl)
at `9e7906a79e4e89665def0e2c9ef717ae9aff78f8` verifies per-run
that the overall savings equal the difference on these strips.
All ordered answers and file reads matched for 126 requests,
four plans and two process starts each.

| Input | Admitted / considered | Direct | Unrestricted sweep | Certified plan |
|---|---:|---:|---:|---:|
| Ontology | 0 / 18 | 87,121 | 90,667 | 87,121 |
| Citations | 0 / 1,263 | 3,767,191 | 983,691 | 3,767,191 |
| Seeded 1M | 0 / 73 | 159,791 | 127,563 | 159,791 |
| Complete | 128 / 128 | 669,152 | 59,360 | 59,360 |
| Hub | 48 / 48 | 1,178,749 | 45,991 | 287,445 |
| Overlapping roots | 46 / 46 | 6,539,770 | 525,850 | 781,606 |
| Mixed groups | 0 / 0 | 121,142 | 22,435 | 121,142 |

The unrestricted sweep inspected fewer local bytes on citations
yet buffered 561,718 positions versus 20,614 direct. Its two
starts averaged 15.33 ms versus 7.53 ms direct. The bound rejected
every citation strip and missed clear savings in the mixed
fixture. On overlapping roots the certified plan buffered
43,200 positions versus 149,126 direct and averaged 1.47 versus
4.09 ms. Peak RSS rose from 2,899,968 to 3,424,256 bytes.
These local timings are diagnostic.

```sh
python3 -B "$d/batch_panel.py" "$new_sweep" --binary /tmp/tl-panel --input "$registered_dumps" --sweep
python3 -B "$d/batch_panel.py" --replay "$d/evidence/sweep-v23.jsonl"
```

## Revision 24. Shared probes with a bound on mixed strips

The [adaptive rank operator](../bench/vldb/unified/adaptive/query/aggregate/registered/bounded.rs)
runs wherever revision 23 declined a complete sweep. It reuses
the per-predicate owner maps. The operator collects only matched
local ranks until a further full matrix pass qualifies.

```text
Before   declined strips -> repeat axis and matrix probes per request

After    declined strips -> share clipped source probes
                         -> use only surviving requests on the target axis
                         -> retain sparse rank-owner pairs
                         -> direct matrix probes on those ranks
                            or one sweep paid by the axial savings
```

For each predicate part, clip the requests to the strip box
and pay once for the same part source bounds previously read per
request. Each distinct clipped source label x has a mask
of interested requests. Probe the actual part axis once per label
or scan the entire packed field. Let m be the population of
the mask. An individual probe with actual charge d replaces
m identical probes costing md. If a sweep is cheaper than the
sum of the following lower bounds on all original probes, the
operator charges the whole field instead. The base, length and
gap width used to decide between them are already covered by the
header charged in either case.

A contiguous axis has an arithmetic rank calculation and an
exact known comparison cost. Otherwise a probe of a value above
the minimum incurs the 13-byte header plus at least
⌊log₂(h+1)⌋ comparisons on h labels. The smaller subproblem
after one comparison has ⌊(h−1)/2⌋ entries, giving the bound by
induction. Each comparison costs at least 17 nominal bytes,
with a possible additional word for a split code. A known
in-range source also needs the final comparison. Values at or
below the first label take the first-label comparison directly.
The [axis implementation](../bench/vldb/unified/adaptive/packed/axis.rs)
tests these bounds on both contiguous and sparse axes with
lengths 1 through 2,048.

Only requests that matched a source proceed to the target axis.
The same calculation applies there, omitting the final comparison
whenever membership in the part's bounds is uncertain. Let D be
the resulting lower bound on the original combined axis charge
and A the charge actually incurred. The probes above give A ≤ D.
The coalesced control always submits the exact original matrix
rank lists reconstructed by filtering the rank-owner pairs.
Hence it saves at least D−A. If D−A also covers the entire strip
size, the hybrid can instead sweep the band's matrix fields for
charge M at most that size. Even ignoring the original matrix
probe cost, D−A−M remains a valid savings bound. This is a
per-part decision using only the current part's savings. All
unaffected and previously admitted sweeps retain their old costs.

The [oracle](../bench/vldb/unified/adaptive/rank_model.py) independently
reconstructs every binary search, including unsuccessful lookups and
split-word comparisons. It predicts the exact coalesced savings and
checks the hybrid bound on [known length](../bench/vldb/unified/adaptive/evidence/axis-auto-v24.jsonl)
and [online](../bench/vldb/unified/adaptive/evidence/axis-online-v24.jsonl)
construction at `561e7cbdb8991a0d862cd6338d7097bc1682760c`.
The same 126 requests and both process starts passed on all
three plans for both construction schedules. Each cell below
gives total nominal local bytes for revision 23 admission, then
coalesced, then hybrid. File byte sets were unchanged.

| Input | Known length | Online |
|---|---:|---:|
| Ontology | 87,121 / 86,342 / 86,342 | 43,820 / 43,173 / 43,173 |
| Citations | 3,767,191 / 1,148,259 / 1,019,579 | 3,796,606 / 1,092,917 / 868,720 |
| Seeded 1M | 159,791 / 126,357 / 126,221 | 117,891 / 86,863 / 86,665 |
| Complete | 59,360 / 59,360 / 59,360 | 367,892 / 274,676 / 46,100 |
| Hub | 287,445 / 62,960 / 46,081 | 478,136 / 86,432 / 39,989 |
| Overlapping roots | 781,606 / 559,451 / 525,926 | 745,499 / 628,379 / 536,387 |
| Mixed groups | 121,142 / 36,815 / 22,503 | 21,993 / 21,993 / 21,993 |

The direct guarantee still only concerns nominal local reads.
On citations the known-length hybrid made 822 further matrix
sweeps. Buffered positions rose from 20,614 to 397,900,
versus 29,711 for coalesced ranks. Times averaged 9.74, 10.63
and 9.99 ms in column order, with peak RSS 4,440,064, 4,571,136
and 4,833,280 bytes. The growth in buffers remains substantial
and the tests do not establish a speedup.

```sh
python3 -B "$d/batch_panel.py" "$new_known" --binary /tmp/tl-panel --input "$registered_dumps" --ranks
python3 -B "$d/batch_panel.py" "$new_online" --binary /tmp/tl-panel --input "$registered_dumps" --ranks --mode online
```

## Revision 25. Two search directions on one occurrence stream

### Question and scope

Can one query on the existing strip archive both advance several
pending searches and share the underlying coordinate words across
directions? The [search](../bench/vldb/unified/adaptive/paged/read/reach.rs)
accepts an ordered list of fully bound ID pairs on one directed
predicate. It answers existence under positive or reflexive
transitive closure. A source and target can have the same ID. Each
role has its own space of up to 64 distinct roots. Overflow returns
an input error. Positions may repeat without limit within memory.
The [driver](../bench/vldb/unified/adaptive/diagnostics/reach.rs)
replays successful positions in order and sums their supplied
unsigned weights in 128 bits. This covers the two bound-variable
ID cases for a single predicate on this graph. General path syntax,
unbound variables and SPARQL expression evaluation remain outside
the experiment.

```text
Before
  directory → matching strips → forward or reverse adjacency
                             → shared anchored join counts
After
  ordered requests → root masks → matched root layers
                                     ↓
                       directory union over both axes
                                     ↓
                    predicate axes → one occurrence stream
                                     ↓
               source spans ↔ target masks, both directions
                                     ↓
              positive meetings and exhaustion → replay positions
```

The archive is unchanged. Several components have direct precedents.
[MS-BFS](https://db.in.tum.de/~kaufmann/papers/msbfs.pdf#page=4)
uses masks of simultaneous searches.
[Orionet](https://www.cs.ucr.edu/~yihans/papers/2025/SPAA25/ppsp.pdf#page=8)
shares progress over a batch of source-target demands.
[Compressed sparse blocks](https://people.csail.mit.edu/jfineman/csb.pdf#page=1)
support transpose operations, and
[joint matrix products](https://onlinelibrary.wiley.com/doi/10.1002/cpe.6236)
reuse matrix data across directions. Direct products on compressed
graphs also have [earlier implementations](https://link.springer.com/article/10.1007/s42979-022-01084-2).
This experiment asks specifically what two Boolean products can
certify using the terminal counts, ordered source ranks and
nonempty band axes already present in revision 17.

### Compressed expansion

For each matching strip, the [operator](../bench/vldb/unified/adaptive/query/reach.rs)
maps the current forward and reverse masks to local labels. For
every edge (x,y), the required forward output at y includes F(x)
and the reverse output at x includes R(y). The combination is
bitwise OR. This is independent of duplicates in the request list.
When both frontiers miss the local labels the matrix is skipped.

In one band, a target occurrence span holds strictly increasing
source ranks. The [transfer](../bench/vldb/unified/adaptive/bands/transfer.rs)
maintains a binary tree over 2ᵇ source slots, where b is the stored
band width. A node covers h actual rows after excluding padding.
It stores the union U and intersection I of F over those rows and
a reverse mask V already guaranteed on all of them. Empty children
contribute zero to OR and all ones to AND. Every source label has
an occurrence in its band. Thus the intersection of R over the
band's target labels is valid at its root, even with holes in the
matrix.

For one target y, a node receives its d occurrences restricted to
that span. A binary search on the next coordinate plane splits the
span exactly, since its higher bits are fixed. A zero span has no
effect. At d=h all rows participate, so OR U into y and delay a
reverse update of R(y) at that node. At 0<d<h the forward output
must include I, and R(y) bits in V need no further work. If U is
already covered and no reverse work remains, skip the entire
span. Otherwise descend, then OR into V the intersection of the
children's reverse masks. A final pass propagates all delayed
reverse updates to the leaves. Induction on this partition proves
both output vectors. The split control disables these shortcuts
until singleton coordinates.

The density variant augments each node with bit-sliced population
counts of all 64 forward lanes. If a lane occurs on c rows with
c>h−d, at least one of the d occupied ranks must supply that lane.
The strict inequality matters when the occupied rows could be
exactly the complement. Arithmetic uses ripple carries and a
comparison on at most b+1 count bits. This adds initialization and
scratch even when no shortcut succeeds.

Each nonempty target span has at most 2ᵇ entries. It intersects at
most 1+⌈2ᵇ/64⌉ consecutive occurrence words. A ring of this size
keeps each touched coordinate plane resident for the span.
Successive spans are disjoint and ordered, so a shared boundary
word is still present on entry to the next span. Hence each
(word, plane) is copied into the ring at most once, even when
adjacent bands straddle a word. For n occurrences the charge is
⌈n/64⌉ terminal words plus at most b⌈n/64⌉ source words, in
addition to axis labels, target and boundary fields. This counts
nominal field accesses. Tree probes and comparisons on the ring
remain real CPU work.

A segment of d entries visits at most 1+bd nonempty nodes.
Splitting one node takes at most O(1+log(d+1)) comparisons and
density testing takes O(b+1) word operations. Tree setup and
finalization across a band take O(2ᵇ) nodes, with up to 11
population words per node in the current implementation. The
additional per-strip buffers hold both axes, their masks and
outputs, one band of target labels and this tree. Root state
uses ordered maps over reached and pending IDs per side. Extracting
a matched frontier scans pending entries. Updates and lookups cost
logarithmic time per ID. The diagnostic retains one receipt per
round, including its selected root pairs. These costs can dominate
a reduction in coordinate words.

### Demand scheduling and the precise comparator

Each direction starts with all its seeds reached and pending.
Reflexive requests accept equal IDs immediately. The search
chooses a greedy maximal matching of still undecided pairs in
input order, or one pair for the serial control. Each chosen
endpoint advances exactly one whole breadth-first layer. All
roots in a direction share their frontier map, with a separate
bit for each. A directory child is eligible if its predicate
interval includes the predicate and either relevant axis interval
intersects its frontier. The root is always visited on a nonempty
archive. Each eligible span is read once during that round.
Every productive edge is inside such a child at every ancestor.
Even an empty filtered leaf is fully charged if visited.

An arrival certifies a positive path against any opposite lane
that has reached the same ID, including its seed. Publish this
meeting before masking out visited IDs so that a cycle returning
to its own seed still proves a positive diagonal. Commit the two
sides sequentially so simultaneous arrivals meet too. Only fresh
IDs enter the following frontier. A lane with none is exhausted.
Thus every root follows an independent deterministic breadth-first
search prefix even if scheduled at different rounds.

For a positive shortest distance d, depths i and j certify the
pair exactly when i+j≥d. Split a shortest path into two pieces
within the depths for sufficiency. Any meeting supplies a path
of length at most i+j for necessity. This includes a shortest
positive cycle. A negative pair is decided precisely when either
root exhausts, at its number of nonempty layers including the
seed. The [oracle](../bench/vldb/unified/adaptive/reach_oracle.py)
computes both directions independently from the raw graph.

One unit here means one completed root layer. Fix any optimum
feasible prefix vector and sum its remaining positive depth
deficits. Each selected unresolved pair must have a deficit on
at least one side by monotonicity. Selected endpoints are disjoint,
so buying two layers per pair reduces that sum by at least the
number of pairs. Total layers are at most twice optimum.
This instantiates the project's CRJ charging argument and the
general [two-variable covering bound](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf#page=1).
[Parallel matching charges](https://people.idsia.ch/~grandoni/Pubblicazioni/GKP05cocoon.pdf#page=5)
also have a long history. CRJ's event comparator counts finer
cursor steps. A layer may expose arbitrarily many edges, and
these bounds give no guarantee on events, bytes, CPU time or
alternative reachability indexes.

For the exact layer optimum, create one vertex per purchasable
layer. A forward layer costs one on the sink side, a reverse
layer one on the source side. Hard arcs enforce prefix closure
in each chain. For a distance d add forward-to-reverse hard arcs
between layers k and d+1−k for 1≤k≤d. A cut avoids all these
arcs precisely when the two depths sum to at least d. For a
negative request connect only the two exhaustion layers.
A hard arc costs one more than buying every layer. Hence an
ordinary minimum cut gives the optimum. Tests enumerate all
depth allocations for all 2×2 distance matrices with values
0 through 3 and uniform stop depth 3.

### Measurements and negative controls

[Receipts](../bench/vldb/unified/adaptive/evidence/reach-v25.jsonl)
use source `8b79ca9867199422d5e9f22baf4452ae42b9dece`, a 256-row
strip limit and the known-length builder. The oracle recreates
the ordered 17×17 positive packets defined at
`d823003afe86f379b7a2e7a8157925687cff6ada`. Both training packets
match the canonical JSON hashes of the complete objects at
`ab8daeed4030ae26b731ad18ab4969fb4e31109f`, including every distance,
ID, duplicate and weight. Ontology accepts 20 positions of total
weight 97 and citations 245 of weight 1,306 from 289 positions
and total weight 1,504. The [model](../bench/vldb/unified/adaptive/reach_model.py)
predicts each matching, frontier size, insertion count, exhaustion
mask, directory and leaf read from the raw data, in addition to
total decoded neighbors and covered occurrence volume.
All 60 fresh child processes agreed. Each plan was run twice,
once in each arm order. Times below are local diagnostic means,
including archive open and weighted replay. The archive and trace
were identical across all arms on a case. File bytes are bytes
returned to the reader, including the footer once per query.
The OS page cache may supply those bytes.

| Input | Optimal layers | Matching layers / rounds | Serial layers / rounds | Matching bytes | Separate axes at same rounds | Serial bytes |
|---|---:|---:|---:|---:|---:|---:|
| Chain | 751 | 1,058 / 50 | 1,132 / 566 | 17,628 | 35,228 | 199,260 |
| Complete | 1 | 2 / 1 | 2 / 1 | 8,300 | 12,204 | 8,300 |
| Four fifths | 6 | 10 / 2 | 10 / 5 | 30,236 | 39,516 | 64,220 |
| Hub | 250 | 278 / 22 | 350 / 175 | 300,820 | 493,512 | 1,767,476 |
| Ontology | 56 | 112 / 8 | 112 / 56 | 1,866,988 | 2,814,964 | 6,851,036 |
| Citations | 132 | 180 / 13 | 224 / 112 | 15,011,036 | 21,241,764 | 109,400,412 |

The separate-axis column is an exact counterfactual with the
same frontier sets, two separate directory visits per round and
one common footer. Serial buys one pair per round and retains
shared progress. It can choose different layer prefixes. The
complete case has only one distinct target under this packet's
stride, so the layer bound is tight there as well as on ontology.

| Input | Neighbor local bytes | Exact local bytes | Split / exact / density source words | Neighbor / split / exact / density ms |
|---|---:|---:|---:|---:|
| Chain | 60,309 | 7,900 | 0 / 0 / 0 | 0.55 / 0.78 / 0.82 / 0.80 |
| Complete | 10,779 | 1,530 | 240 / 0 / 0 | 0.23 / 0.59 / 0.20 / 0.21 |
| Four fifths | 630,984 | 13,088 | 846 / 580 / 580 | 0.89 / 1.01 / 0.67 / 0.71 |
| Hub | 2,685,672 | 164,633 | 12,032 / 11,390 / 11,390 | 4.87 / 15.88 / 11.11 / 12.15 |
| Ontology | 2,347,449 | 998,791 | 15,942 / 6,527 / 6,527 | 9.83 / 38.75 / 18.75 / 19.84 |
| Citations | 528,394,098 | 10,908,152 | 442,042 / 396,870 / 396,859 | 405.44 / 1,028.71 / 690.61 / 731.31 |

The neighbor control merges masks for each ID and shares the
same file cover. It decodes 1,046,042 neighbor entries on
citations. The exact product touches spans for 3,560,148
occurrences, resolves 896,918 at singleton ranks, handles
71,662 by complete spans and prunes 2,591,568. Zero reconstructed
triples in this path therefore still entails substantial coordinate
work. Buffered positions rise from 304,511 to 20,917,348,
and peak RSS from 5,308,416 to 5,914,624 bytes. Population tests
certify 4,283 additional lane bits but save just 11 more plane
words and increase buffered positions to 27,919,012. On both
training graphs the direct neighbor control is faster despite
much higher nominal local read charges. Reducing archive
traffic through shared matching and reducing local work through
the compressed product are separate hypotheses.

[Expansion tests](../bench/vldb/unified/adaptive/query/reach/tests.rs)
check all 512 directed graphs on three IDs, all 64 pairs of
frontier subsets in independent lanes, and four forced widths.
Long unaligned segments cover widths zero through ten.
[Search tests](../bench/vldb/unified/adaptive/paged/tests/paths.rs)
compare the four expansion modes and serial control to Floyd
distances on all 512 graphs for both closures, including duplicate
positions. All 4⁶ possible depth vectors supply a brute-force
optimum per graph and closure. The extreme IDs zero and
2⁶⁴−1 are ordinary labels.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o /tmp/tl-panel
python3 -B "$d/reach_panel.py" "$new_receipts" --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$d/evidence/reach-v25.jsonl" --replay
```

## Revision 26. A physical byte comparator for shared searches

### The problem changes when a block can serve both directions

Revision 25 charged a whole layer as one unit and reopened blocks
across rounds. Here the [reader](../bench/vldb/unified/adaptive/paged/read/reach/cache.rs)
keeps every opened directory and parsed strip for this query.
The footer costs 28 bytes once. Remaining block prices are their
exact serialized lengths. A node ends after all its children in
the file, so the exclusive end offset identifies its directory
or leaf image uniquely. A directory can be priced from the row
count and tree height before it is fetched. Each child becomes
visible when its parent has been paid for and checked. No
persistent index fields are added.

```text
Before
  choose root matching → union of two axis covers → fetch → advance
                             ↑                             |
                             └────── next round ────────────┘
After
  unresolved pairs → needed blocks by root and direction
                   ↙                                   ↘
      fully resident layers                    missing directory or strip
                  ↓                                     ↓
          simultaneous products ← retained nodes ← block credits
                  ↓
       meetings and exhaustion → remaining requests
```

For every root r let P(r,k) be the union of all directory and
leaf blocks required by the first k deterministic layers. Use
exactly the revision 25 descriptor rule, including false hits and
the unconditionally consulted root. Set P(r,0)=∅. A layer remains
atomic for discovery. A partial layer cannot publish meetings.
Define B* as the minimum weight of the union of all P(r,k) over
feasible prefix allocations. A page used by a thousand roots
in both directions has one price. Both the reader and this oracle
may retain every block without eviction.

The Boolean feasibility problem has a useful exact reduction.
Each forbidden cell (i,j) of a demand yields a clause

```text
P(s,i+1) ⊆ purchased   OR   P(t,j+1) ⊆ purchased.
```

The maximal forbidden cells suffice by monotonicity. For shortest
positive distance d they have i+j=d−1. For absence use the two
exhaustion depths minus one. Distribute the two conjunctions in
this clause. For every a in the first set and b in the second,
the reader must buy a or b. Conversely if all those pairwise
constraints hold, a missing a implies every b was bought.
With prefix closure, the maximum supported depth per root then
certifies every demand. Thus B* is exactly a weighted vertex
cover cost on **physical archive blocks**. When a=b the block is
mandatory. The same physical identifier can occur on either
side and must be charged once. Duplicating it into two vertices
would change the objective.

The general weighted-cover method is established.
[Bar-Yehuda and Even](https://csaws.cs.technion.ac.il/~reuven/PDF/vc_lr.pdf#page=2)
give a two-approximation using local ratio, and the
[primal-dual formulation](https://csaws.cs.technion.ac.il/~reuven/PDF/Bar98a.pdf#page=10)
raises prices against vertex capacities.
[Chen et al.](https://www.cs.du.edu/~sturtevant/papers/chen2017nbs.pdf#page=3)
use a vertex cover of necessary state expansions in heuristic
bidirectional search. The issue here is how to expose valid
weighted constraints on demand when directories, frontier layers
and the answer distances are still unknown. The physical
identification of blocks across directions, the rule for revealing
their conflicts and their consequences for this archive are the
specific hypotheses.

### Online rule and proof

A survey passes two masks of root lanes down each already
available directory. For a child, intersect the parent mask with
the set of roots whose pending labels meet the corresponding
axis interval. Stop at the first missing node on each branch.
A missing directory counts as its own block, with no speculation
about its children. If any unresolved root's whole next layer
is available, execute all such layers together and publish the
new certificates. Otherwise each unresolved endpoint has at
least one visible miss.

Take any unresolved pair at its present depths i,j. Any feasible
optimum must advance at least one of the two prefixes beyond
these depths. Thus **any** currently missing block of the next
source layer and **any** currently missing block of the next target
layer form a valid weighted-cover edge. This conclusion uses
neither endpoint's future discoveries. It stays true after the
reader changes its depths. Multiple conflicts can therefore be
priced before publishing another layer.

The [credit rule](../bench/vldb/unified/adaptive/paged/read/reach/cache/cover.rs)
uses residual block capacities. Increase the price of a conflict
by the lesser residual and charge both endpoints that amount.
On a self-loop, charge just once. Open every newly saturated
block. Keep partially paid credits even if their paying root
has since finished. One control visits pairs in packet order and
misses in file order. The shared variant first saturates every
currently visible self-loop, identified by intersecting the
missing block's masks with the unresolved demand relation. Each
positive price increase saturates at least one block. Each
advance finishes a finite layer. Therefore the process
terminates and preserves the same acceptance semantics.

Let D be cumulative increases, F the portion on self-loops,
R the unspent credits and B the bytes read after the footer.
Each dual constraint must be covered by some block of an
optimum, and no block is charged above its price. Thus D≤B*.
Conservation gives B+R=2D−F, so B≤2B*. The footer, when
included on both sides, preserves that factor. No claim about
the number of layers, CRJ cursor events, physical device
transfers, or a different reachability index follows from this
byte guarantee. Query-wide retention is necessary for this
proof. A cache cap, eviction or partial publication would need
a new analysis.

The survey stores one temporary record per visited leaf hit or
visible miss. With at most 64 roots per side, filtering a child
costs two ordered-map range lookups plus scanning pending IDs
until all requested lanes have been found or the interval ends.
The simple implementation scans up to all visible offers for
each unresolved pair in a payment round. The self-loop pass
uses up to 64 mask tests per offer. A block may be inspected in
many surveys but read only once. Memory includes the retained
parsed block objects, ordered cache and residual-credit maps,
root search state and receipts. Parsed structures and allocator
overheads can far exceed serialized size.

### Checks and results

The independent [oracle](../bench/vldb/unified/adaptive/block_model.py)
rebuilds the postorder layout from raw membership, forms complete
layer sets by direct interval tests and simulates only the visible
subset for each epoch. It checks the order-sensitive digest of
every credit update, every ready and active mask, total credits,
file bytes, counts of visited and executed nodes and neighbor
or coordinate work. For the exact optimum, first buy the union
of all self-loops across all maximal false cells. Recursively
try both entire sides of each remaining unsatisfied clause,
discarding branches no cheaper than a known feasible union.
This is exponential in general and runs outside the reader.
The [Rust tests](../bench/vldb/unified/adaptive/paged/tests/paths/blocks.rs)
also enumerate every block subset directly on 512 three-node
graphs under both path closures and four different request
lists. They check answers, nonzero residuals on some inputs,
strict suboptimality on others and the dual inequality against
the true optimum.

[Known length](../bench/vldb/unified/adaptive/evidence/blocks-auto-v26.jsonl)
and [online construction](../bench/vldb/unified/adaptive/evidence/blocks-online-v26.jsonl)
use source `c999fa2e8ca813522906e75e9e39938d110136f4`.
All 144 fresh query processes agreed with the oracle. The
revision 25 packets are unchanged. Three extra adversarial
graphs have 16 disjoint groups of 4,096 edges each. One source
reaches m targets and 4,096−m additional sources reach its first
target. Subject and object IDs are disjoint. Take m=2,048,
m=3,584 or m=256 times the group number cycling from 1 to 15.
These groups expose disjoint alternatives that survive after
forcing common pages.

Each cell lists the exact optimum, the revision 25 matching
with cache retention alone, paired credit, then self-loop
priority. All numbers include the 28-byte footer. Ledgers store
B* without the footer. The compressed-product control shared
all file charges with self-loop priority.

| Input | Known length bytes | Online bytes |
|---|---:|---:|
| Chain | 380 / 380 / 380 / 380 | 380 / 380 / 380 / 380 |
| Complete | 6,116 / 8,300 / 8,300 / 6,116 | 8,468 / 8,468 / 11,596 / 9,412 |
| Four fifths | 13,772 / 20,620 / 17,900 / 13,772 | 15,340 / 20,812 / 18,092 / 16,716 |
| Hub | 15,588 / 15,588 / 15,588 / 15,588 | 17,164 / 17,164 / 17,164 / 17,164 |
| Ontology | 267,916 / 277,884 / 277,884 / 267,916 | 291,156 / 300,956 / 300,956 / 300,956 |
| Citations | 1,318,804 / 1,329,300 / 1,329,300 / 1,320,492 | 1,370,796 / 1,372,468 / 1,372,468 / 1,372,468 |
| Equal | 62,884 / 123,812 / 108,580 / 96,612 | 62,564 / 123,492 / 109,892 / 99,012 |
| Unequal | 33,700 / 146,852 / 51,108 / 38,052 | 33,380 / 146,532 / 51,332 / 40,452 |
| Varying | 65,012 / 122,132 / 97,652 / 100,916 | 64,932 / 122,052 / 99,204 / 101,380 |

On known-length citations, caching alone cuts revision 25's
15,011,036 bytes to 1,329,300. The forced lower bound already
requires 1,318,804 bytes. This leaves little opportunity to
improve the physical read set through scheduling. Self-loop
priority reads 8,808 fewer bytes than caching alone, but
performs 341 layers versus 180. The revision 25 layer optimum
is 132. The byte policy therefore exceeds twice the layer
optimum. Mean time rises from 223.52 to 278.91 ms in this
pair of diagnostic runs. Keeping the archive raises peak RSS
to 9,879,552 bytes for cached matching versus 5,308,416 in the
earlier nonretaining run. Online construction changes self-loop
priority to 165 layers and 201.96 ms versus 180 layers and
290.09 ms for cached matching, with identical file bytes.

On the unequal groups caching alone exceeds four times the
physical optimum. Self-loop priority cuts known-length peak RSS
from 8,011,776 to 3,522,560 bytes and mean time from 19.23 to
2.56 ms. The varying groups show a failure of that priority
relative to ordinary paired credit. Even when the lower bound
is exact the reader may buy too much. On the equal groups the
dual reaches B*=62,856 but 96,584 bytes are read after the
footer. Saturation permits a purchase without guaranteeing it
will be necessary.

```sh
python3 -B "$d/reach_panel.py" "$new_known" --blocks --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$new_online" --blocks --mode online --binary /tmp/tl-panel --input "$registered_dumps"
```

## Revision 27. Leave funded blocks unread

### A certificate for deferral

The dual proof in revision 26 only requires that each opened
block is fully funded. A fully funded block can wait until
it is useful. Delayed spending resembles the deletion phase of
[primal-dual algorithms](https://davidpwilliamson.net/work/publication/goemans-w-96/goemans-w-96.pdf#page=12).
Here a deletion concerns a currently visible block and its
credit persists across future search depths.

```text
Before
  price conflicts → open every saturated block → advance available roots
After
  price conflicts → find roots covered by saturated blocks
                 → remove blocks while retaining coverage
                 → open remaining subset → advance available roots
                             ↓
                credits on deferred blocks survive
```

At a payment step all currently unresolved endpoints have
visible misses. A root is eligible when every one of its visible
misses is saturated. After pricing, each unresolved pair has
at least one eligible endpoint. This follows because the
pairing loop stops only when one side has no remaining capacity.
Subsequent price increases preserve eligibility.

To test removals, maintain masks of ineligible sources and
targets. Considering a block for deferral adds every one of
its users to the corresponding mask. Accept this change if
the two resulting masks contain no unresolved pair. Testing a
candidate needs at most 64 intersections with the unresolved
demand rows. Try saturated blocks in decreasing byte cost with
ties in file order. At completion every remaining block is
necessary for this local choice. A failed deletion cannot
become legal after further deletions, since the masks only grow.
The result is inclusion-minimal. It need not have minimum cost.
For example, the alternatives of one 9-byte block or two
5-byte blocks can leave both 5-byte blocks.

The second rule also considers all eligible sources plus any
targets required by ineligible sources, and symmetrically for
targets. Choose the cheapest actual union of the three candidates.
The third rule first opens only common mandatory blocks whenever
at least one is visible. It then repeats the survey. If none are
visible it uses the second rule. The first two rules preserve
a covered endpoint per pair. The third may make only partial
progress through directories. All three open at least one new
block on a payment step. Unread credits, including full ones,
stay in R. No block can be charged twice and B+R=2D−F still
holds.

The [independent check](../bench/vldb/unified/adaptive/block_model.py)
tries literal block-set deletions against all demand clauses.
It verifies local minimality before the two directional
alternatives and incorporates every selected end offset into
the order-sensitive receipt. The existing three-node exhaustive
subset test now exercises the three schedules, including an
exact compressed transfer on the comparison policy.

### Where delay matters

[Known length](../bench/vldb/unified/adaptive/evidence/delay-auto-v27.jsonl)
and [online](../bench/vldb/unified/adaptive/evidence/delay-online-v27.jsonl)
use `59d7f6003f0b552b54d439f75515d530e5c45b40`. All 180 queries
passed independent replay. The table gives total archive bytes
including the footer. Each cell lists immediate shared credit,
deletion, then mandatory-only priority. The two directional
alternatives did not improve on deletion for these packets, and
changing that policy to the compressed transfer left its file
and layer charges unchanged.

| Input | Known length | Online |
|---|---:|---:|
| Chain | 380 / 380 / 380 | 380 / 380 / 380 |
| Complete | 6,116 / 6,116 / 6,116 | 9,412 / 8,468 / 8,468 |
| Four fifths | 13,772 / 13,772 / 13,772 | 16,716 / 15,340 / 15,340 |
| Hub | 15,588 / 15,588 / 15,588 | 17,164 / 17,164 / 17,164 |
| Ontology | 267,916 / 267,916 / 267,916 | 300,956 / 295,764 / 300,956 |
| Citations | 1,320,492 / 1,320,492 / 1,319,628 | 1,372,468 / 1,372,468 / 1,372,468 |
| Equal | 96,612 / 62,884 / 62,884 | 99,012 / 62,564 / 62,564 |
| Unequal | 38,052 / 33,700 / 33,700 | 40,452 / 33,380 / 33,380 |
| Varying | 100,916 / 65,012 / 65,012 | 101,380 / 64,932 / 64,932 |

Deletion achieves the physical optimum on eight of nine
known-length and seven of nine online cases, including all
three adverse groups. On known-length equal groups, 34,048
bytes remain credited and unopened. Peak RSS falls from
6,782,976 to 5,521,408 bytes. The mandatory-only rule helps
known-length citations by 864 bytes while costing 5,192 more
bytes on online ontology than deletion. Known-length citations
still uses 336 layers with that rule, more than twice the 132
layer optimum. Local timings remain diagnostic. The direct
mandatory-only reader took 388.21 ms there whereas cached
matching in revision 26 took 223.52 ms in a separate run.

```sh
python3 -B "$d/reach_panel.py" "$new_known" --delayed --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$new_online" --delayed --mode online --binary /tmp/tl-panel --input "$registered_dumps"
```

## Revision 28. Price a whole search prefix, including its shared blocks

### Objective and online algorithm

The layer and byte counterexamples motivate a combined metric

```text
J(x) = bytes of the union of all P(r,xᵣ)
     + sum of c(r,k) over all roots r and 1 ≤ k ≤ xᵣ.
```

Let J* be its minimum over feasible prefix vectors. Omit the
common footer. Require positive deterministic action prices
known before advancing their layers. Three sensitivity settings
use 4,096 per layer, 8 per frontier position or 64 per frontier
position. A position is an ID in one root's frontier even if
several roots share that ID. The 8-unit case counts one
unsigned ID, and 64 gives that work eight times the weight.
The numbers are comparisons in chosen units. They do not
estimate clock time, device reads or actual cache misses.

```text
Before
  current directory misses → block credits → execute available layers
After
  current directory misses ──┐
                             ├→ common credit rule → fetch selected blocks
  private root-layer actions ┘                    → or execute priced layers
```

Add a private object of weight c(r,k) to every next layer.
For any unresolved pair, advancing at least one endpoint is
necessary. That endpoint requires both its missing physical
blocks and its next private object. The revision 26 conflict
argument therefore applies to arbitrary combinations of
these objects. At most 128 private slots are live. Their keys
are disjoint from file offsets. A slot is reused only after
consuming its action. Unfinished credits cannot move to a later
layer. The [implementation](../bench/vldb/unified/adaptive/paged/read/reach/cache/cover.rs)
prices visible blocks in file order followed by private objects
in root order. It uses the three-way selection of revision 27.
If any selected file blocks remain, open only those and survey
again. Otherwise consume the selected actions and advance those
fully resident layers together. An unresolved pair cannot
stall, since the chosen cover contains all current obligations
on at least one side. A payment step opens a new block or
executes a layer. With D, F and R as before, J+R=2D−F and
D≤J*. Thus J≤2J*. In particular the guarantee applies to
one chosen price metric at a time. It makes no simultaneous
claim at other price settings.

Recounting each pending lane is linear in total pending root
positions per survey. The first implementation also does this
for flat pricing. Each lane expands each ID at most once,
and a graph of n triples has at most 2n endpoint IDs plus the
lane seed. The implementation conservatively rejects zero rates
and any rate for which the archive plus 128(2n+1) actions at
that rate could overflow a 64-bit total.

### An exact oracle parameterized by direction overlap

The [oracle](../bench/vldb/unified/adaptive/joint_model.py)
uses graph cuts with binary costs and hard implications, an
established [optimization method](https://www.robots.ox.ac.uk/~cvrg/trinity2005/kolmogorov_zabih_pami04.pdf#page=4).
The question here is which *physical* block prices can be added
directly to the prefix cut. A physical block can have opposite
purchase polarities when it appears on both axes.

1. Restrict a root to the largest threshold of any incident
   demand. A positive demand uses its distance as the threshold
   for either side. A negative demand uses the corresponding
   exhaustion depth. Removing later layers cannot invalidate
   any certificate.
2. Pay the union of all forced blocks from the maximal false
   cells. For each other block, record the first required layer
   on every root within the thresholds. Blocks with identical
   lists are needed by exactly the same prefix vectors, so
   merge them and sum their costs.
3. Construct the revision 25 prefix network with the private
   action costs as finite capacities. For a group appearing
   only forward, charge its price on the sink side and add hard
   arcs from that group to each first-use layer. Buying a
   forward layer on the sink side then requires the group on
   the sink side. For a reverse-only group reverse these arcs
   and charge on the source side. The finite capacity of a cut
   is exactly the work plus the selected groups. Every
   feasible prefix vector induces such a cut at its actual cost.
4. For a mixed group of price w, use two independent copies at
   prices ⌊w/2⌋ and ⌈w/2⌉ with opposite polarities. A feasible
   physical purchase can always buy both copies, hence this
   gives a lower bound. Evaluate the resulting prefixes with
   actual union prices for an upper bound. If a gap remains,
   some mixed group has disagreeing purchase decisions. Branch
   on paying the whole group unconditionally or forbidding
   both copies. These cases exhaust all physical solutions.
   Prune when the lower bound reaches the best feasible cost.
   Hard capacities exceed the sum of every file and work cost.

With g mixed support groups, the full binary tree has at most
2^(g+1)−1 min-cut nodes. This concerns the untimed oracle.
The network has one vertex per layer plus at most two per
group. In addition to prefix and false-cell arcs it needs one
implication per group and affected root. The two construction
schedules and nine packets give 18 cases. After forcing, 16
have g=0. Only the four-fifths graph has remaining overlap.
Its 20 and 16 mixed blocks collapse to 4 and 6 groups.
At flat price the oracle visited 9 and 13 cuts respectively.
The two position prices required just one cut apiece. Price
zero independently reproduced all 18 earlier file optima.
Direct enumeration checks the cut and branching on 162 small
distance and demand combinations. The Rust search additionally
checks all 512 three-ID graphs with both closures, two demand
lists and all three rates against brute-force prefix vectors.

### Diagnostics

[Known length](../bench/vldb/unified/adaptive/evidence/joint-auto-v28.jsonl)
and [online](../bench/vldb/unified/adaptive/evidence/joint-online-v28.jsonl)
use `f271ca639fb2276a77904db56c7be47d4ab66b86`. All 216 query
processes agreed with independent replay, including every
private charge and credit update. Across all 18 cases the
largest measured J/J* was 1.654 or less at flat price, 1.301
or less at 8 per position and 1.878 or less at 64 per
position. All controls were also evaluated under all three
metrics. The table gives known-length citations with identical
packet and archive. Timing and RSS are local diagnostics.

| Policy | File bytes with footer | Layers | Positions | J/J* at 8 | Mean ms | Peak RSS bytes |
|---|---:|---:|---:|---:|---:|---:|
| Cached matching | 1,329,300 | 180 | 105,740 | 1.355 | 298.21 | 10,027,008 |
| Delayed block cover | 1,320,492 | 339 | 219,981 | 1.919 | 368.21 | 9,158,656 |
| 4,096 per layer | 1,329,300 | 159 | 71,160 | 1.183 | 195.61 | 9,568,256 |
| 8 per position | 1,329,300 | 145 | 39,521 | 1.025 | 128.88 | 9,289,728 |
| 64 per position | 1,329,300 | 149 | 45,741 | 1.056 | 137.48 | 9,338,880 |
| 64 with exact transfer | 1,329,300 | 149 | 45,741 | 1.056 | 332.57 | 9,961,472 |

At 8 per position on this input J*=1,329,272+275,800.
The online algorithm spends 1,329,272+316,168. The alternative
online construction uses 45,584 positions and 150 layers at
the same rate, with 133.38 ms versus 272.97 for cached
matching. Both policies there read 1,372,468 bytes. On
known-length ontology the 8-unit reader also finds the
optimal combined cost of 278,680, but takes 2.92 ms versus
2.70 for cached matching. On equal groups it reads 123,812
bytes versus 62,884 for delayed cover and takes 28.56 ms
versus 15.02. Flat or position pricing can spend on the wrong
direction before an easy exhaustion. The compressed transfer
still costs time on both real inputs. These comparisons do
not establish a general execution speedup or an event bound.

```sh
python3 -B "$d/reach_panel.py" "$new_known" --joint --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$new_online" --joint --mode online --binary /tmp/tl-panel --input "$registered_dumps"
```

## Revision 29. Give loaded endpoints query-local handles

### Reuse across strips

Repeatedly searching the local label axes and then updating a
global map for every neighbor remained costly. The
[registry](../bench/vldb/unified/adaptive/query/reach/registry.rs)
interns each loaded predicate endpoint once across both roles
and all strips in this query. This draws on established ideas
of indexing nonempty axes in
[hypersparse matrices](https://cs.ucsb.edu/sites/default/files/documents/2010-10.pdf#page=1)
and combining vertex contributions across partitions in
[PowerGraph](https://jegonzal.github.io/assets/papers/osdi-powergraph-final.pdf#page=7).
The particular test here is whether the paid archive cover
also closes the set of active occurrences in a growing
query-local dictionary.

```text
Before
  selected strips → local rank probes → global ID per neighbor → map updates
After
  selected strips → move predicate matrices, intern both label axes
  active IDs → handles → local incidence or axis scan
                     → OR into destination handles → one update per ID and role
```

Each group is the matching predicate part of one loaded strip.
Move the existing matrix to the query context and replace each
axis by a sequence of 32-bit handles in local rank order.
Original term IDs retain their complete 64-bit domain. There
is one stored edge payload. In the scan variant each eligible
group inspects the active masks of its handles in rank order.
In the linked variant each distinct handle has a head per axis.
Each axis slot carries a pair of 32-bit values giving its group
number and previous slot of that handle and role. Its local rank
equals its own slot position minus the start of that group's
axis. Heads and links use the maximum 32-bit slot value as
the terminator. The registry returns an error before exceeding
its supported handle, group or link range.

Only loaded groups are registered. Once a layer can legally
advance, every strip containing an active endpoint of its
predicate is loaded, since its ancestors' descriptors must
intersect that frontier. Conversely, every corresponding
registered incidence must occur in the selected strips by
the same argument. Thus traversing *all* links of the active
handles reaches exactly the required local ranks. This would
be unsound for a partially loaded layer. The implementation
retains the survey and charges every selected strip even
when links bypass local axis probes. Earlier layers do not
need retroactive updates when another group is loaded.

Both direct variants enumerate opposite local ranks from the
unchanged matrix. They OR root masks into shared destination
slots and send each nonempty result to the search map once per
role. Outgoing masks are frozen before merging arrivals.
A dirty list resets the touched accumulators. A fourth variant
feeds the same handles to revision 25's exact two-sided
transfer. The common decoded counter is zero on the handle
paths, since they avoid reconstructing full triples. The
separate rank counter reports every individually enumerated
neighbor in the two direct variants.

For n resident predicate edges, H labels on all local axes,
V distinct IDs and G groups, V≤H≤2n. The handle sequences use
4H bytes. Term IDs and four 64-bit directional masks add 40V.
Links add 8H+8V bytes. This excludes the lookup table, active
and dirty lists, group ranges, vector spare capacity, allocators,
retained compressed matrices and ordinary search state. RSS
includes these costs. Registration scans H labels and performs
H expected constant-time hash operations. For each layer the
scan variant examines the axes of every selected group.
Linked traversal takes one lookup per distinct active ID per
role and visits one slot per matching incidence. Both still
pay the actual stripe probes. Nominal local reads count original
field accesses, four-byte handle or head loads and eight-byte
link reads. Hash and accumulation traffic are separate from
this index metric.

### Diagnostics

[Known length](../bench/vldb/unified/adaptive/evidence/routes-auto-v29.jsonl)
and [online](../bench/vldb/unified/adaptive/evidence/routes-online-v29.jsonl)
use `649fceea479e72dbe128eded6dfd0fda75dacf80`. The
[oracle](../bench/vldb/unified/adaptive/route_model.py) derives
each loaded group's labels, their union, all frontier hits,
counts of emitted masks and per-layer slot and rank counts
from the raw strips. All 144 child queries agreed, including
identical file charges and layer schedules under revision 28's
8-per-position policy. Tests also add groups in reverse order
while alternating frontiers and empty resets, and exercise
all four variants on the exhaustive three-node graphs.

| Input | Direct local ms | Handles ms | Links ms | Exact transfer ms |
|---|---:|---:|---:|---:|
| Ontology, known | 3.66 | 7.74 | 7.41 | 11.18 |
| Ontology, online | 4.59 | 10.88 | 8.11 | 12.24 |
| Citations, known | 141.73 | 89.89 | 87.63 | 264.83 |
| Citations, online | 195.16 | 105.89 | 109.88 | 312.36 |

Known-length citations holds 27,770 IDs and 375,610 slots.
Handles reduce 343,141 rank results to 67,674 emitted ID
updates. Links replace 3,194,298 axis-slot tests by 164,511
actual hits. Peak RSS goes from 9,191,424 bytes for local
probes to 11,321,344 with handles and 17,661,952 with links.
On online citations, links reduce nominal local reads from
65,992,641 to 53,560,301 relative to handles, with little
runtime benefit. Known-length ontology pays to intern 36,944
IDs and 76,479 slots for only 746 hits and 1,674 rank
results. Its linked reader uses 9,961,472 peak bytes versus
3,833,856 locally. The large cost of registering cold axes
and the continuing regression of the exact product rule out
a blanket switch.

```sh
python3 -B "$d/reach_panel.py" "$new_known" --route --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$new_online" --route --mode online --binary /tmp/tl-panel --input "$registered_dumps"
```

## Revision 30. The current layer can pay for selective links

Eager registration in revision 29 spent more memory than the
compressed reader on both training traces. Could we decide on
each loaded strip **after** observing its actual probes, with no
assumption about later layers? The new
[admission rule](../bench/vldb/unified/adaptive/query/reach/registry/admit.rs)
uses the same immutable file, query and layer scheduler.

```text
Before     read strip → register every matching axis → follow handles
After      read strip → keep compressed → inspect current frontier ranges
                               ↑                ├─ insufficient → ordinary probes
                               └────────────────┘
                                                └─ enough → transfer matrix once
                                                           → follow links
Both paths merge into one frontier before advancing the search.
```

### Local index reads

The comparison fixes revision 28's plan at eight units per frontier
position. One eligible strip is one independent relation with one
matching part. Skip all other predicates. If presented with an
internally fragmented relation, expand it by the original method
without registering it. For either axis let n be its number of
distinct IDs and b the bit width of its packed gaps. Evaluate these
charges after identifying the part and reading the same endpoint
bounds as ordinary probes.

* A complete sweep costs 13 + 8⌈nb/64⌉ nominal bytes.
  Add the two sweep charges and eight bytes per predicate header
  rescanned while moving the part. Call this setup cost C.
* For each active ID in the closed axis interval, a contiguous
  axis costs at least 22 bytes in the ordinary rank operation.
  On a gapped axis the minimum ID costs at least 30 bytes.
  Each other candidate costs at least
  13 + 17(⌊log₂(n+1)⌋ + 1). Binary search takes at least
  ⌊log₂(n+1)⌋ comparisons and an in-range candidate always
  has a successor or exact match to check, including on a miss.
* Subtract 12 from each of those probe bounds, reserving four
  bytes for a linked head and eight for an incidence. Sum the
  remainder over both axes to obtain D. Two binary searches
  per axis on sorted frontier keys suffice. Extracting these
  temporary key vectors costs linear work and storage per step.

With H slots, register once when D ≥ C + λH. Previously declined
steps proceed unchanged and earn no credit. Accepted groups
participate immediately. A role bit prevents even a head read
for an ID with no occurrence on that side. For each active
role, charge the head to any one matching incidence. All other
links cost eight bytes. Every incidence was a candidate in a
selected strip by the completed-layer property in revision 29.
This covers link traversals even when some strips remain local.

Every matrix probe remains identical. An output rank needs
four bytes to fetch its destination handle instead of at least
nine to recover its ID. In later layers the linked group incurs
no more setup and its direct probes would each have covered the
same 12-byte reserve. Summing over the entire trace gives

```text
selective local reads + Σ(D − C) ≤ ordinary local reads
                              Σ(D − C) ≥ λ ΣH
```

Sums are over first admissions. The inequality is for nominal
index field reads. Hash lookups, list pushes, masks, temporary
frontier searches, memory allocator behavior and processor cache
misses do not enter it. Every call still contributes to measured
time and process peak. λ = 12 charges just the slot and link.
λ = 80 also provides an allowance for distinct terms, heads and
map entries. λ = 256 tests a higher threshold. These are prices,
without any hard limit on resident bytes. The method cannot
charge a long series of individually small probes toward an
investment. On a 96-edge chain all three declined every time,
using 61,804 local bytes against 41,072 with eager links.

### Verification and diagnostics

[Known length](../bench/vldb/unified/adaptive/evidence/select-auto-v30.jsonl)
and [online](../bench/vldb/unified/adaptive/evidence/select-online-v30.jsonl)
come from `fa61153393b58320c776647025571b5af1240283`.
The [independent model](../bench/vldb/unified/adaptive/route_model.py)
repartitions raw triples and derives the two axis ranges and
widths from their distinct ID sets. It checks each policy's
admission totals, setup, allowance, unique labels, visited
incidences, neighbors, emitted IDs and remaining decoded work.
All 216 child queries agreed. Replay also checks both local
inequalities against the ordinary reader and the complete
physical and layer certificates. The packet and comparator
remain those of revisions 25 and 28. There is no claim about
competition against arbitrary event schedules.

| Input | Method | Slots | Local bytes | Mean ms | Peak bytes |
|---|---|---:|---:|---:|---:|
| Ontology, known | Ordinary | 0 | 1,768,128 | 3.31 | 3,719,168 |
| | Eager links | 76,479 | 294,413 | 6.36 | 9,879,552 |
| | λ = 12 | 10,677 | 1,329,708 | 3.78 | 5,472,256 |
| | λ = 80 | 0 | 1,768,128 | 3.22 | 3,784,704 |
| Ontology, online | Ordinary | 0 | 1,469,251 | 3.28 | 3,899,392 |
| | λ = 80 | 915 | 1,375,418 | 3.46 | 4,030,464 |
| Citations, known | Ordinary | 0 | 204,894,264 | 114.17 | 9,093,120 |
| | Eager handles | 375,610 | 57,942,490 | 76.34 | 11,190,272 |
| | Eager links | 375,610 | 46,575,354 | 72.86 | 16,580,608 |
| | λ = 12 | 302,272 | 53,810,999 | 74.56 | 19,415,040 |
| | λ = 80 | 102,948 | 87,981,829 | 87.91 | 13,778,944 |
| | λ = 256 | 22,532 | 133,855,064 | 100.96 | 11,255,808 |
| Citations, online | Ordinary | 0 | 322,822,690 | 124.39 | 9,240,576 |
| | Eager links | 367,130 | 53,538,857 | 71.33 | 17,186,816 |
| | λ = 80 | 201,770 | 94,283,277 | 80.16 | 16,154,624 |

On known citations λ = 12 registered fewer slots than eager
links but had higher RSS. Waiting strips and vector growth
coexist with the transferred groups. On online ontology λ = 80
admitted 915 slots for one true hit. Many holes made ordinary
probes expensive enough to pay the nominal fee. These cases
explain why a guaranteed local read reduction still leaves
both memory and time uncertain. The table uses two reversed
local runs per cell and is diagnostic only.

The optimized Rust suites passed 38 relation and 43 panel tests,
including all directed graphs on three labeled vertices, mixed
predicate holes, disappearing roles and extreme IDs. All 48
Python tests, the standalone structure audit and the repository
structure check passed.

```sh
python3 -B "$d/reach_panel.py" "$new_known" --selective --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$new_online" --selective --mode online --binary /tmp/tl-panel --input "$registered_dumps"
python3 -B "$d/reach_panel.py" "$d/evidence/select-auto-v30.jsonl" --replay
```

## Revision 31. Choose where to transpose without enlarging the scan queue bound

### Motivation and precedents

A mixed strip can cost much more than a pure one. The anchored
format pays 52 framing bytes per local predicate part and 24
data bytes for its predicate and two axis bases before accounting
for any packed arrays. It also spends 28 framing bytes per strip,
eight per directory node and 28 for the footer. For a fixed row
count and strip capacity, optimizing part count controls a genuine
component of the persisted file.

[Achakeev and Seeger, §3.1](https://wcl.cs.rpi.edu/pilots/library/papers/ACM-SIGSPATIAL-GIS02/cleanpdfs/p0103_Achakeev.pdf#page=3)
describe optimizing contiguous partitions of sorted data in
R-tree loading. The weighted subsequence formulation and Monge
inequality are established techniques in
[Hirschberg and Larmore](https://doi.org/10.1137/0216043).
[Aggarwal, Schieber and Tokuyama](https://doi.org/10.1007/BF02574380)
study minimum-weight paths with a prescribed number of links in
Monge graphs. Our specific question concerns the predicate parts
created **after** a local change of order and which cuts preserve
the storage reader's simultaneous bounds.

```text
Before     source window → POS → R-strip bands → OPS → K-row strips
After      same window   → POS → first and last predicate ranks per strip
                                   → choose up to R contiguous bands
                                   → transpose only mixed multi-strip bands
                                   → K-row strips → same page tree and reader
```

### What changes at construction

The experimental `monge` and `rolling` modes retain the declared
and unknown input lengths of `auto` and `online`, respectively.
Keep the same stopping rule, half-open POS cuts at multiples of K,
and direct POS path for at most R predicates. Within each remaining
window with M ≤ R² strips, allow up to R bands of at most R strips
apiece. A band contains consecutive POS positions. Reordering it
by OPS gives the same separation property as in revision 17. A
pure predicate already lies in OS order. A singleton strip goes
straight to the local SPO writer because no ordering within it
can alter its membership.

All proofs in revision 17 carry over. At most two mixed-P bands
per window span a given P and each has at most min(M,R) strips.
For a fixed P the pure bands still inherit OS separation. There
are at most min(M,R) bands needing an OPS separation charge.
Subtrees crossing band boundaries are counted separately as
before. This preserves all six prior queue bounds, 41 candidate
strips per point, the pair bounds and the single-read property
at a batch size of at least K. Actual queue peaks and probe bytes
can change. Each edge still belongs to exactly one strip. The
file stores no cut vector, new order or extra copy.

### Fragment objective and algorithm

Give the distinct predicates in a POS window consecutive ranks
from zero. Let uᵢ and vᵢ denote the first and last ranks in
untransposed strip i. For a candidate band [i,j), there are
exactly 1 + vⱼ₋₁ − uᵢ distinct predicates. Each can appear
in at most j − i final strips. Price that band by

```text
W(i,j) = (j − i)(1 + v[j−1] − u[i])
```

Splitting a band cannot increase the sum of W, since both children
use subsets of its predicates. It is sufficient to use exactly
t = min(M,R) bands. The previous fixed boundaries form a feasible
partition with at most t bands. An optimum is therefore no more
expensive under this charge. Only the charge is optimized.

For i < a < j < b the difference
W(i,b) + W(a,j) − W(i,j) − W(a,b) equals

```text
(a − i)(v[b−1] − v[j−1]) + (b − j)(u[a] − u[i]) ≥ 0.
```

The [solver](../bench/vldb/unified/adaptive/paged/build/partition/bands.rs)
uses a row of minimum costs for each band count. For an endpoint j
and count h, minimize the previous row at i plus W(i,j), with
h−1 ≤ i ≤ (h−1)R and 1 ≤ j−i ≤ R. If two minimizing predecessors
crossed, exchanging them would remain feasible since the permitted
interval moves right. The inequality says that this exchange
cannot cost more. Taking the first minimizing predecessor therefore
produces nondecreasing choices. Solve the midpoint of a row and
restrict each half to its corresponding predecessor interval.

Recover cuts by meeting a forward and a reverse row after half the
bands, choosing the smallest minimizing boundary. Release these
rows and recurse on both parts. The componentwise minimum of two
optimal boundary sequences is optimal. Indeed their pointwise
minimum and maximum preserve all length bounds and uncrossing
each pair of links cannot increase their summed cost. This also
justifies the deterministic tie rule in the independently computed
full recurrence.

Computing the endpoint ranks takes O(KM) work. Each midpoint
level inspects O(M) options in total. A row costs O(M log(M+1)).
During cut recovery, the total of subproblem lengths at a level
is M and their band counts decrease geometrically. The total
extra time is O(KM + t M log(M+1)), including reconstruction.
The solver holds two ranks per strip, at most three cost rows
of M+1 unsigned 128-bit values, t band lengths and logarithmic
recursion state. Both M ≤ R and M = R² have forced partitions
and bypass the solver. Reading the source, POS sorting, final
strip formation and serialization are still charged.

### A failure of the proxy

With K = R = 2, take these six triples in POS order.

```text
(2,1,0) (3,2,1) (5,2,1) (1,3,0) (4,3,0) (0,3,1)
```

Bands of lengths 2 and 1 have charge seven and four actual
parts. Lengths 1 and 2 have charge six and five actual parts.
The upper bound omits exact object interleaving and the limited
population of a rare predicate. This example is a regression
fixture in the [independent tests](../bench/vldb/unified/adaptive/test_grid.py).

### Observations

Source `c3f2c7695dc0356112540527e99b0a22976bf1c7` produced
the following paired ledgers. K is also the scan batch size.

| K | Declared length | Unknown length |
|---|---|---|
| 128 | [Fixed bands](../bench/vldb/unified/adaptive/evidence/bands-auto-128-v31.jsonl) and [chosen bands](../bench/vldb/unified/adaptive/evidence/bands-monge-128-v31.jsonl) | [Fixed bands](../bench/vldb/unified/adaptive/evidence/bands-online-128-v31.jsonl) and [chosen bands](../bench/vldb/unified/adaptive/evidence/bands-rolling-128-v31.jsonl) |
| 256 | [Fixed bands](../bench/vldb/unified/adaptive/evidence/bands-auto-256-v31.jsonl) and [chosen bands](../bench/vldb/unified/adaptive/evidence/bands-monge-256-v31.jsonl) | [Fixed bands](../bench/vldb/unified/adaptive/evidence/bands-online-256-v31.jsonl) and [chosen bands](../bench/vldb/unified/adaptive/evidence/bands-rolling-256-v31.jsonl) |

Each pair below shows revision 17 followed by revision 31. Skew
uses the frozen seed and degree rule from the 10M panel at a
fresh cardinality of one million. Queue counts are maximum
pending triples over the six orders. Build times are one local
diagnostic per configuration, including writes.

| Input | K | Length | Parts | File bytes | Peak queue | Build ms |
|---|---:|---|---:|---:|---:|---:|
| Skew | 128 | Known | 38,209 → 13,284 | 8,018,188 → 5,398,816 | 50,331 → 50,548 | 284 → 260 |
| Skew | 128 | Online | 39,760 → 36,424 | 8,321,536 → 7,985,440 | 55,662 → 59,118 | 296 → 265 |
| Skew | 256 | Known | 19,436 → 18,431 | 5,777,056 → 5,669,972 | 51,902 → 51,902 | 228 → 222 |
| Skew | 256 | Online | 26,835 → 12,485 | 6,695,628 → 5,185,948 | 76,262 → 93,670 | 217 → 216 |
| Cube | 128 | Known | 46,442 → 23,488 | 7,098,028 → 4,138,916 | 53,324 → 56,131 | 375 → 288 |
| Cube | 128 | Online | 56,719 → 44,445 | 8,195,928 → 6,614,760 | 66,696 → 76,921 | 279 → 237 |
| Cube | 256 | Known | 23,326 → 21,014 | 3,724,828 → 3,401,396 | 53,327 → 53,112 | 259 → 219 |
| Cube | 256 | Online | 39,186 → 26,977 | 5,700,652 → 4,152,064 | 96,993 → 105,250 | 208 → 180 |

The 128-row known-length skew case reduced the charge from
40,231 to 14,543, sorted 189,632 rows by OPS instead of
508,480 and saved 2,619,372 persisted bytes. Of this, 1,894,300
bytes came from the 76-byte fields. Build and verification peak
RSS rose from 7,667,712 to 7,684,096 bytes. On the same data
with 256-row strips only one window could move boundaries.
A full R²-strip window has no slack. Unknown length reversed
the strength of these gains across strip sizes and made the
256-row peak queue 23% larger.

At K = 128 known-length ontology, citations, wide IDs and thin
all yielded the same images as before. With unknown length,
only ontology changed among those four, from 414,316 to 411,016
bytes with 9,235 to 9,618 queued rows. These cases do not
establish a general improvement on real data.

The [independent recurrence](../bench/vldb/unified/adaptive/band_model.py)
uses strip vocabularies and all feasible predecessors. It
reorders the raw band rows for both policies, checks the
charged and actual part counts, and predicts every leaf corner.
All 384 scans matched raw sorts, reading every strip once. Each
builder also verified SPO row by row without spilling. All 46
Rust panel and 51 Python tests passed, including an exhaustive
comparison on every predicate boundary pattern through 12
rows. Both structure checks passed.

```sh
for k in 128 256
do
    cases=(cube skew)
    if [ "$k" = 128 ]; then cases=(ontology citations wide cube thin skew); fi
    for mode in auto monge rolling online
    do
        python3 -B "$d/disk_panel.py" "$new/bands-$mode-$k.jsonl" --binary /tmp/tl-panel --input "$registered_dumps" --mode "$mode" --cap "$k" --batches "$k" --cases "${cases[@]}"
    done
done
```

## Revision 32. Spend the width limit only when the order changes

A full window of R² strips forced every revision 31 band to
have length R. In the skew test this placed few boundaries
where the many rare predicates needed them. A long POS range
that is already sorted by OPS can remain intact.

```text
Before     POS window → all links at most R strips → optimize → OPS
After      POS window → mark strict object descents
                         → admissible cuts at width R or inside a common run
                         → optimize → visit only required transpositions
Reader     unchanged matrix ownership, descriptors and ordered frontiers
```

### Feasibility and proof

In POS order a tie in O is ordered by P and then S. Thus a
range agrees with OPS exactly when its objects never decrease.
Store the number of object descents at the first and last
position of each provisional strip. The
[extended solver](../bench/vldb/unified/adaptive/paged/build/partition/bands.rs)
permits [i,j) if j−i ≤ R or those outer descent counts agree.
It uses the same W, band count t, row limit K and source
windows. Every old partition stays feasible.

A direct long band is simultaneously sorted by POS and OPS.
For a given P it has at most two mixed-P strips spanning P.
Long bands require R ≥ 2, so this lies within the earlier R
allowance for each mixed band. Their pure-P strips inherit
OS separation. OPS separation also holds by construction.
This is the only place where the length ceiling matters
in the revision 17 leaf argument. The same reasoning works
inside a band for consecutive subtrees, with inter-band nodes
still charged separately. All six scan bounds and both point
and pair arguments continue to apply.

Every subinterval of an admissible interval remains admissible.
The first feasible predecessor of j is the smaller of the
width-limited start and the first whole strip still in the
same object run as the final row. This minimum is nondecreasing
with j. The maximum feasible endpoint also moves right with
the start. After h bands the reachable endpoints form a
contiguous interval starting at h. To extend that interval,
take the furthest permitted endpoint from the previous maximum,
capped at the window end. Every start can take at least one
strip unless already at the end, so there is no gap. The same
facts apply in reverse. Binary search these monotone endpoints
for the midpoint recurrence in revision 31. The extra two
ranks per strip and O(log(M+1)) search per midpoint preserve
its overall space and work orders.

The [independent verifier](../bench/vldb/unified/adaptive/band_model.py)
computes admissibility by keeping the position of the last raw
object inversion. It checks candidate costs using explicit
strip vocabularies. For a pure suffix it only needs the first
feasible predecessor. Removing a final strip reduces a fixed
partition's charge by at least one. If it removes a singleton
band, split a remaining band to restore the band count whenever
the shorter prefix is feasible. Thus the optimal charge minus
prefix length is nondecreasing for a fixed number of bands.
The price of adding a pure suffix grows by exactly one per
strip. Exhaustive comparisons with all legal partitions also
include tied objects and accepted long mixed-predicate bands.

### Measurements

The known-length [128](../bench/vldb/unified/adaptive/evidence/bands-elastic-128-v32.jsonl)
and [256](../bench/vldb/unified/adaptive/evidence/bands-elastic-256-v32.jsonl)
and online [128](../bench/vldb/unified/adaptive/evidence/bands-dynamic-128-v32.jsonl)
and [256](../bench/vldb/unified/adaptive/evidence/bands-dynamic-256-v32.jsonl)
reports use `2a866c744b4b9d3079972a51abe15c321f07d586`. The
same sources as revision 31 were used. The following changes
are relative to its optimized bands on one million skewed rows.

| K | Length | Long bands | OPS rows | Parts | File bytes | Peak queue |
|---|---|---:|---:|---:|---:|---:|
| 128 | Known | 24 | 189,632 → 127,552 | 13,284 → 11,802 | 5,398,816 → 5,269,688 | 50,548 → 50,456 |
| 128 | Online | 53 | 216,384 → 139,200 | 36,424 → 18,779 | 7,985,440 → 6,103,020 | 59,118 → 75,374 |
| 256 | Known | 24 | 205,376 → 128,064 | 18,431 → 9,271 | 5,669,972 → 4,736,108 | 51,902 → 51,857 |
| 256 | Online | 36 | 260,416 → 155,200 | 12,485 → 9,692 | 5,185,948 → 4,931,008 | 93,670 → 105,190 |

Every long band selected on the measured inputs was pure.
Online ontology went from 411,016 to 408,260 bytes while
queued rows rose from 9,618 to 10,258. Every other nonskew
case produced the exact revision 31 image. These results
leave the mixed-predicate generalization unproven as a source
of empirical benefit. Fewer reordered rows also did not
guarantee faster construction. The known-length 256-row skew
build took 319 ms versus the prior 222 ms. Even runs giving
identical images varied widely on this shared host. Timings
have diagnostic value only.

All 192 scans matched independent raw sorts with no repeated
strip reads. Both audit passes and repository checks succeeded.
The Rust panel passed 48 tests and the Python suite 53.
Use the revision 31 commands with `elastic` and `dynamic`
as the respective modes.

## Revision 33. Leave interleavings in place when every page level permits it

The two orders POS and OPS may disagree even if their local
endpoint intervals overlap very little. This revision tests the
intervals that the merge actually sees. It can leave strips in
the POS order of formation even across many object inversions.
Modes `overlap` and `sliding` respectively use declared and
unknown source lengths. The reader sees the same `TLGRID01`.

```text
Before     POS window → object descents → one Monge recurrence
After      POS window → closed object intervals at each aligned level
                        → forbidden triples → feasible direct intervals
                       ↘ width R → admissible OPS transpositions
                two cost rows → choose cuts → local SPO matrices
Reader     same leaves, six heap orders and exact membership probes
```

### Admission at all levels

Start with M provisional K-row strips in POS order. For width
g = 1, 64, 4096, … use the groups of g consecutive strips
aligned to the *original global strip number*. A band [i,j)
may keep that order when the following holds at every width.
Among complete groups contained in the band, at any object y,
at most two groups with distinct object extrema have a closed
interval covering y. Call them mixed groups. Pure groups have
a single object. Bands can instead be transposed to OPS if
j−i ≤ R. A common POS/OPS ordering passes the test immediately.
Every subinterval of an admitted direct band also passes because
absolute alignment is unchanged. Retesting in local coordinates
after cutting or reversing would destroy this property.

For example 192 strips with alternating constant objects 0 and
1 have no mixed leaves. Three aligned 64-strip parents all span
[0,1], so keeping all 192 fails when the run starts on a parent
boundary. Shifting by one strips off the first full parent. A
leaf-only test would miss this obstruction.

The [sweep](../bench/vldb/unified/adaptive/paged/build/partition/bands/coverage.rs)
handles each width separately. Ignore pure groups, then visit
the lower and upper endpoints of each mixed interval in order,
with arrivals before departures on ties. Maintain active group
starts in an ordered set. On insertion at b emit only the
triples formed by b with its two nearest predecessors, with
its nearest neighbor on each side, or with its two nearest
successors. Skip nonexistent triples.

Each emitted triple has a common object. Conversely suppose
a candidate band includes a violating triple and consider the
last arrival among its members. The other two are still
active because the intervals are closed. If both are on the
same side, the two nearest neighbors there are inside the
band. If they straddle the arrival, both immediate neighbors
are inside. In either case an emitted triple already rules
out that band. For starts a < b < c record the lower bound
a+1 at endpoint c+g. Prefix maxima give the earliest direct
start at every endpoint. A linear forward pass inverts these
monotone limits. Width g has O(M/g) events and O(M) hull work
in this implementation. Altogether preprocessing costs
O(KM + M log(M+1)) time and O(M) working words. The file
stores none of these decisions.

The proof uses the same hereditary window principle as
[Chan, Hershberger and Pratt, pp. 2–4](https://tmc.web.engr.illinois.edu/timewin.pdf#page=2).
The specific construction here combines a triple obstruction
on closed intervals, absolute radix alignment and a choice
between retaining and transposing a range.

### Scan and probe guarantees

For a direct band consider complete groups at a fixed level.
In OPS at most two mixed-O groups cover the search object.
For pure-O groups with that object, POS gives lexicographic
separation by PS. At most three are active by the separation
lemma, so OPS still charges five per band. If S is also
constant, pure-O groups are separated by P, leaving at most
one. This gives the SOP allowance of three in pure-S windows.
For OSP the mixed-O charge remains two and the pure-O
projection proof uses the same source windows as before.

For PSO and POS a direct band contributes at most two mixed-P
groups containing P. A band with more than one strip requires
R ≥ 2. This covers its mixed-P charge even if the band is
long. Pure-P groups in such a band are separated by OS,
including across pure-P bands at the same P. SPO uses source
window order alone. Internal groups crossing a band boundary
and the one possible incomplete final group fit in the
existing F + G allowance. These facts preserve the bounds
of revision 17. For complete point membership each band
is still ordered in one of POS or OPS, so separation applies
in its own coordinates. For fixed PO within a mixed-P band,
a direct band has at most two mixed-P candidates and at most
two additional mixed-O candidates inside its pure-P run.
The SP and SO bounds use the same source windows and mixed-O
allowances. Thus the 41-strip point and pair bounds still hold.

### Two cost rows

Let dᵢ count distinct predicates in original strip i and A(j)
sum dᵢ for i < j. A direct band costs A(j)−A(i) exactly.
Transposition still costs the conservative W(i,j) of revision
31. Its actual part count may be smaller. Direct intervals
cost no more than W. The new optimum therefore cannot exceed
revision 32's charge with the same number of bands.

Taking a minimum inside the old Monge solver would be wrong.
For five consecutive two-row strips with a separate predicate
in each, use object pairs (0,1), (0,1), (0,0), (0,1), (0,1).
Give tied objects distinct subjects. Embed in a window with
R ≥ 5. The middle three strips pass, each four-strip interval
fails, and all five fail. The minimum admissible price C
has C(0,4)+C(1,5) = 32 > 28 = C(0,5)+C(1,4).

Instead calculate a row of W transitions with width R and
a second row for direct transitions. The latter needs only
one predecessor per endpoint. For fixed h let Dₕ(i) be the
minimum charge of h nonempty bands ending at i. On its
reachable domain Dₕ(i)−A(i) is nondecreasing. Delete the last
strip from an optimal partition. A direct band saves exactly
its d, and a transposed band saves at least that d by reducing
the length and possibly the vocabulary in W. If this removes
a singleton band and the shorter prefix can support h bands,
split another band in two. Both parts remain legal, and
splitting cannot raise either price. Hence Dₕ(i−1) ≤ Dₕ(i)−dᵢ₋₁.
The earliest feasible predecessor minimizes the direct price.

Reachable endpoints still form an interval. Advance the previous
maximum by the greater of the width-limited and direct reaches,
then take the pointwise cheaper of the two rows on their
respective domains. The reverse calculation uses the inverted
limits clipped to the current subproblem in original coordinates.
Recover the first optimal middle boundary recursively as in
revision 31. Work for t bands is O(KM + Mt log(M+1)), with O(M)
additional words beside the buffered window.

### Paired measurements

Source `50926fdaac9d3c16d4f5b6527a3a6fd8faaf1b19` built
both sides of every comparison. The extra `braid` fixture has
15,360 subjects and 64 predicates, one edge per pair.
Predicate p of subject s reaches object
2048⌊p/2⌋ + 2(s mod 1024) + (p mod 2). Predicate pairs thus
interleave in disjoint ranges. The fixture deliberately
contains object descents. These are controlled examples.

| K | Length | OPS rows | Parts | File bytes | Peak queued rows | Build ms |
|---|---|---:|---:|---:|---:|---:|
| 128 | Known | 983,040 → 0 | 15,360 → 7,680 | 4,769,444 → 4,492,964 | 16,305 → 8,128 | 127 → 142 |
| 128 | Online | 982,528 → 0 | 16,288 → 8,944 | 4,855,588 → 4,590,436 | 17,969 → 8,128 | 159 → 100 |
| 256 | Known | 983,040 → 0 | 7,680 → 3,840 | 4,166,436 → 4,212,516 | 17,265 → 16,320 | 143 → 111 |
| 256 | Online | 982,016 → 0 | 8,608 → 5,104 | 4,226,980 → 4,267,748 | 20,593 → 16,320 | 152 → 121 |

At K = 128 known length, 923,520 rows stayed in direct bands
containing actual descents. Even halving the parts did not
guarantee savings at K = 256. Local matrix and axis encodings
can outweigh the reduction in headers. At K = 128 known-length
skew the charge went from 12,540 to 12,535 but the actual parts
rose from 11,802 to 11,809, and the file grew by 1,172 bytes.
Online cube reduced its image by 7,128 bytes and grew the
peak queue from 76,921 to 80,373 rows. Online ontology saved
376 bytes and added 19 queued rows. Known-length ontology
and both citations images were unchanged. The shared-host
build times are diagnostics only.

The [independent checker](../bench/vldb/unified/adaptive/overlap_model.py)
uses an explicit depth counter over endpoint ranks and checks
every feasible predecessor, including recursive tie priority.
Small tests enumerate all cut sets and all object thresholds.
All 480 raw-sort comparisons matched, with one read per strip.
The [receipts](../bench/vldb/unified/adaptive/evidence/) use
the names `bands-{mode}-{k}-v33.jsonl`.

```sh
for k in 128 256
do
    cases=(cube skew braid)
    if [ "$k" = 128 ]; then cases=(ontology citations wide cube thin skew braid); fi
    for mode in elastic overlap sliding dynamic
    do
        python3 -B "$d/disk_panel.py" "$new/bands-$mode-$k-v33.jsonl" --binary /tmp/tl-panel --input "$registered_dumps" --mode "$mode" --cap "$k" --batches "$k" --cases "${cases[@]}"
    done
done
```

All 53 Rust panel tests and 56 Python tests passed, including the
shared-host ledger replay. Both code structure checks passed.

## Revision 34. Move endpoint ownership out of individual matrices

The external grid often opens many matrices to answer a narrow
SP request. The bounding box says which subjects might occur
but only a local label array can prove absence. Move this array
into an endpoint-major relation over neighboring strips. A
matrix remains at its original physical position in the ordering
of strips. Its edges now refer to local ranks on the selected
coordinate. A single grouped page can reject many matrices before
the first payload read.

```text
Before   64-way parent → global corners of each strip
                     ↘ S labels + O labels + edge matrix per P

After    64-way parent → same global corners + optional group extent
                     ↘ (global label, owner strip) ordered by label
                         → select surviving rank domains
                         → ordinal S + global O + unchanged matrix
                           or global S + ordinal O + unchanged matrix
                         → restore global IDs before heap comparisons
Fallback                → unchanged independent strip
```

Shared physical groups and logical scan units have separate
boundaries. The latter still contain K triples except at the
end. A group can include different predicates provided each
strip has exactly one. Each strip can lend S, lend O, or keep
both arrays. The prototype lends at most one axis at a time.
The uppercase term *owner* below refers to a strip with at
least one edge incident on an endpoint. Repeated labels in
different strips remain separate incidences.

### Precedents and boundary of the experiment

[Grabowski and Bieniecki, Algorithm 2](https://arxiv.org/pdf/1006.0809#page=7)
merge graph neighbor lists, store a sorted distinct union and
encode list membership using masks or gaps between bits.
[Ottaviano and Venturini, §§2–4](https://pages.di.unipi.it/rossano/assets/pdf/papers/SIGIR14.pdf#page=2)
study partitioning an ordered sequence for Elias–Fano storage,
including variable block sizes and minimizing encoded size.
These are precedents for the membership representation and
partition objective. Neither primitive is a novelty claim.

The experiment tests a particular physical invariant. Within a
fixed radix parent, the original descriptor extrema and two
per-strip counts suffice to price every possible transfer before
constructing any incidence list. A transfer exchanges local
labels for an exact access path, leaves the original edge
matrix bytes intact and preserves all six logical orders.
The one-owner control measures how much of the outcome is
already available through a different local label encoding.

### Physical specification

The [writer](../bench/vldb/unified/adaptive/paged/build/group.rs)
uses the same strict SPO input and rank windows as revision 17,
with equal demands and the anchored matrix policy. Modes `solo`
and `pooled` use the declared count, with maximum group widths
one and 64 respectively. Mode `streamed` uses doubling epochs
and maximum width 64. Controls `auto` and `online` use the
same strip schedules with both coordinates stored locally.

The footer magic is `TLAXIS01`. Upper directories retain
their old layout. In a first-level child descriptor the low
32 bits of the length word give the byte count of that strip's
`TLTILE01` body, which must fit in a nonzero u32. The high
32 bits are zero unless a grouped page immediately precedes
that body. In the high word, bits 0–5 give h−1 for h owners,
bit 6 chooses O when set and S otherwise, and bits 7–31 give
the additional page length. A group uses h consecutive sibling
strips from that starting position. No group crosses a radix
parent. A file with one strip has no parent, so it keeps
both original coordinates. The group field adds no bytes.
All parent subtree lengths count the actual stored bytes.
The high word is protected by the parent checksum.

Let m be the least endpoint on the selected axis across those
h strips. For owner a in [0,h) insert one position

```text
x = (label − m) h + a
```

for each distinct selected label in that strip. There are Q
positions with h ≤ Q ≤ 2²⁰. Sort only within the selected group,
using u128 for positions. In ascending order define yᵢ = xᵢ−i.
This is a nondecreasing sequence with last value

```text
D = maxₐ ((highₐ − m) h + a) + 1 − Q.
```

The [incidence page](../bench/vldb/unified/adaptive/paged/atlas.rs)
contains Q as little-endian u32, all low b bits of yᵢ in order,
then a bit vector with ones at i + ⌊yᵢ/2ᵇ⌋. Fields use low bits
first without intermediate padding. Zero-pad the last byte
and append the same eight-byte checksum used for directories.
The byte count is exactly

```text
P = 12 + ⌈(Q (1+b) + ⌊D/2ᵇ⌋) / 8⌉
b = ⌊log₂ max(1, ⌊D/Q⌋)⌋.
```

Increasing b by one changes the bit count by
Q−⌈⌊D/2ᵇ⌋/2⌉. This is nondecreasing and crosses zero at the
stated width, allowing ties. Q and the old directory determine
the width and both field lengths. Recover yᵢ from the ith one
and the low bits, then xᵢ. Division by h restores the offset
from m and the remainder identifies the owner. For each owner,
labels emerge in strictly increasing original order. The reader
checks checksums, lengths, extrema, bounds and monotonicity.
This is a local experimental image with corruption checks.
The checksums provide no authentication.

For a pure strip with d distinct labels the original field held
13 header bytes and

```text
W = 8 ⌈d · bit_length(high − low + 1 − d) / 64⌉
```

gap bytes. After the exchange the coordinate is [0,d), so W
becomes zero. The 13 bytes remain, including a zero first ID.
The companion coordinate, predicate, matrix and framing sizes
are unchanged. The strictly increasing remapping preserves
all row and column ranks and every local matrix decision under
the constant demand used here. Each group therefore saves
Σ W − P bytes. The experiment charges all incidence bits to
navigation, including their endpoint information. It charges
the 12-byte count and check to framing. There are no extra
edge payloads.

### Placement, execution and bounds

For a parent with m′ ≤ 64 strips, let B(i) maximize savings on
the suffix from i. Set B(m′)=0. Choose the best of skipping
strip i at B(i+1) and every admissible interval [i,j) with
one axis at Σ W − P + B(j). Every disjoint placement has
exactly one of these first steps. A strict improvement is
required to replace an existing choice. The direct layout is
always feasible, so the chosen file cannot exceed the direct
file length within the stated representable dimensions.

For each start and side, maintain the minimum ID, the maximum
pair (ID, owner), Q and Σ W while extending the right boundary.
These quantities suffice to calculate the exact price in
constant time per candidate. This takes O(m′²) work and O(m′)
planner words per parent. Sorting labels and mapping ranks
cost O(m′ K log(K+1)) in the prototype. Only winning groups
build the endpoint-major sequence, with O(Q log(Q+1)) work
per group. The extra builder buffer is one parent of at most
64 K rows with both endpoint lists and one selected incidence
page. The source window and directory carry chain are separate.
There is no global endpoint sort or spill.

The [projected cursor](../bench/vldb/unified/adaptive/paged/read/projection.rs)
first applies the ordinary global corner test. If any candidate
in a group survives, it reads that group's page once and
decodes its endpoint arrays. For a fixed endpoint, binary
search its local array and reject the leaf if absent. For an
interval, use lower bounds on both ends, respecting an open
upper endpoint. A seek can stop at the first response. Every
ordinal comparison is order preserving within a strip.
Resumption keys remain local. Staged triples and heap keys
use restored global IDs, so comparisons between different
owners are valid. Consumers of a bare ordinal tile must keep
its enclosing directory context. Bypassing the projected cursor
would reinterpret ranks as global IDs. Direct page-cache,
compressed star and deferred-join paths do not support this
new format. The prototype rejects direct first-level selection.

For a complete query let C be the candidate strips from the
old corner test, A the surviving subset, and G(C) the touched
groups. Let Lᵢ be the original strip bytes and Wᵢ zero for
an independent strip. At batch ≥ K the file read is

```text
directory bytes + Σ over G(C) of P + Σ over A of (Lᵢ − Wᵢ).
```

Seeks count the directory calls, touched groups and surviving
strips. These are upper bounds under early cancellation. Full
scans read every file byte once. Every group decode costs
O(Q) word work at fixed ID width. Local searches cost O(log d)
and each returned rank takes O(1) to restore. This implementation
keeps decoded ID arrays until their strip has been consumed.
The heap therefore holds additional array capacities of up
to O(K) per queued strip without increasing the row count.
A directory expansion also needs up to a parent's temporary
arrays. The meter reports queue capacity including the
retained projections. RSS includes temporary allocations.
The comparison uses the same executable with one optional
projection pointer per heap entry in both arms.

### Matched observations

The [driver](../bench/vldb/unified/adaptive/axis_panel.py)
used source `1d7db74271bddcde5e40131b22ea4431c0b5eb71`.
The [independent decoder](../bench/vldb/unified/adaptive/axis_check.py)
restored global coordinate fields, rebuilt directory offsets,
recomputed all checksums and matched the original file SHA-256
for every transfer arm. It also recomputed the optimal price by
a prefix recurrence using the opposite traversal direction.
The [ledgers](../bench/vldb/unified/adaptive/evidence/) are
named `axes-{case}-{K}-v34.jsonl`. The two real training dumps
share the case label `real`. Input vocabulary bytes, where
available, are unchanged and recorded in each header. File
bytes below are for the relation alone.

Each SP or PO read total covers four sampled pair queries in
one logical order with fresh handles. The same queries run on
each arm. These totals illustrate the direction of an effect
on this particular packet. They cannot estimate a tail latency
or a general workload distribution.

| Dataset | K | Placement | File bytes | SP bytes | SP seeks | PO bytes | Peak queue bytes |
|---|---:|---|---:|---:|---:|---:|---:|
| Ontology | 128 | Local | 397,608 | 104,424 | 153 | 182,484 | 365,568 |
| Ontology | 128 | One owner | 356,936 | 38,973 | 160 | 179,375 | 836,448 |
| Ontology | 128 | Pooled | 351,853 | 38,444 | 30 | 301,692 | 836,448 |
| Citations | 128 | Local | 1,604,860 | 159,000 | 268 | 628,864 | 728,064 |
| Citations | 128 | One owner | 1,462,523 | 87,482 | 386 | 613,732 | 3,175,072 |
| Citations | 128 | Pooled | 1,432,329 | 78,108 | 126 | 981,854 | 3,174,560 |
| Skew | 128 | Local | 8,018,188 | 264,036 | 239 | 686,944 | 2,067,456 |
| Skew | 128 | One owner | 7,622,354 | 194,541 | 250 | 681,099 | 6,370,208 |
| Skew | 128 | Pooled | 7,562,454 | 192,563 | 77 | 956,713 | 6,438,080 |
| Citations | 256 | Local | 1,329,300 | 200,280 | 205 | 382,920 | 479,232 |
| Citations | 256 | One owner | 1,158,566 | 111,515 | 300 | 363,722 | 2,868,672 |
| Citations | 256 | Pooled | 1,144,079 | 102,947 | 118 | 582,367 | 2,868,672 |

The one-owner control explains most of the absolute file
savings. Pooling adds a 5,083-byte gain on ontology and 30,194
on citations at K = 128. Its larger effect is reducing calls
when disjoint skips share a single proof of membership. On
ontology the SP packet went from 141 strip reads to 11 under
both transfer policies. The pooled arm could answer with 30
total seeks while the single-owner arm needed 160. The same
aggressive grouping increased PO bytes 65% relative to local
axes, SO bytes from 36,548 to 50,718, and four complete SPO
hits from 22,664 to 36,320. At K = 256 the known-length skew
file fell from 5,777,056 to 5,233,147 bytes but the build
took 571 ms versus 255 ms for local axes.

The declared-length cube, thin and interleaved graphs admitted
no transfer at K = 128. Wide labels admitted 7,812 pages but
every page had just one owner. SP calls almost doubled, from
246 to 476, with zero additional strip rejections. Wide
labels also had the largest retained array charge, 8,120,128
bytes. The online citations result ran counter to the
declared-length PO regression. Its PO packet fell from 784,328
to 761,592 bytes at K = 128 while SP seeks increased from 122
to 148. The full scan row counts and maximum pending rows
were identical to their matched controls throughout.

Shared-host build time on ontology rose from 14.77 to 16.91
ms, with process peak RSS from 4,521,984 to 5,226,496 bytes.
On citations these went from 70.39 to 91.30 ms and 4,571,136
to 5,423,104 bytes. Summed times across its six scans rose
from 408 to 534 ms. All timings are diagnostics, including
those favoring a new arm. The process peak includes the
verification pass. These runs provide no cold-cache or
production server claim.

All 55 builds compared their SPO results to raw rows on disk.
The 330 full scans matched independently sorted hashes. All
6,600 complete, absent, pair, unit and early-stop probes
agreed with raw answers. The non-stopping probes exactly
matched the file byte and seek forecasts. Early stops stayed
within them. The queue and opposite-direction regressions
motivate an admission rule based on the cost to an individual
request in addition to the size of a complete file.

```sh
for k in 128 256
do
    cases=(real skew braid)
    if [ "$k" = 128 ]; then cases=(real skew cube braid thin wide); fi
    for tag in "${cases[@]}"
    do
        packet=("$tag")
        if [ "$tag" = real ]; then packet=(ontology citations); fi
        name="$new/axes-$tag-$k-v34.jsonl"
        python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary /tmp/tl-panel --online --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
done
```

The panel passed 56 Rust tests. All 59 Python tests passed, including
the 55-archive replay and independent width and placement checks.
Clippy, the standalone structure check and repository structure
check passed.

## Ten-million-row follow-up to revisions 31 and 32

This run was frozen before adding the overlap and axis-page
experiments. The [source](../bench/vldb/unified/adaptive/scale_panel.py)
was checked out separately at
`d6066d22cd589bedf05e1a8e4e87a7cbde4ee982`.
The local macOS binary SHA-256 was
`dadc755e3a743cbf06e5b06a0539887b1a84f3ad0f3db055a240850c6830cfe3`.
The one-worker agreement and free-space guards apply to
this follow-up alone. Wall times are diagnostic.

The [original record](../bench/vldb/unified/adaptive/evidence/scale-v17-10m.jsonl)
pins the 10,000,000-row source, seed `0x17a2b3c4d5e6f709`,
four probe samples, raw-order digests and physical baseline
hashes. The immutable 240,000,000-byte SPO file has SHA-256
`6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d`.
All six builders used this same file in turn and one 256-row
batch per strip, keeping one image and a 128-byte trace beside
the source. Scratch measurements exclude the separately
retained input, ledger, executable, anonymous process memory,
kernel caches and temporary capture logs. The working-space
guard sampled named file sizes and required at least 15 GiB
of global free space. The extra directory budget was 169 MiB.
A 1,560-second campaign guard and 480-second child limit were
configured. Read volumes below are user-space file requests.

### Measurements and controls

The [follow-up ledger](../bench/vldb/unified/adaptive/evidence/scale-v32-10m.jsonl)
has SHA-256
`15d921a1870b310a74d31dba5ce706186f9062d3a422c14f8a905d30b9f9e65e`.
Both baseline images reproduced the exact historical digests.
The new raw oracle also reproduced all historical scan and probe
answers. Every builder checked all ten million SPO triples
against the file and reported zero spill. The largest live
image plus trace occupied 58,759,484 bytes. The campaign
constructed the first three layouts in the order shown, then
the final three in reverse order. Process RSS below includes
verification. Build time ends after flushing output, before
the verification pass.

| Length | Placement | OPS rows | Predicate parts | File bytes | Build ms | Build RSS bytes |
|---|---|---:|---:|---:|---:|---:|
| Known | auto | 5,133,952 | 137,705 | 57,447,532 | 1,400 | 24,379,392 |
| Known | monge | 1,247,616 | 49,049 | 49,587,804 | 1,311 | 24,281,088 |
| Known | elastic | 1,247,616 | 45,687 | 49,417,756 | 1,343 | 24,330,240 |
| Online | online | 5,052,032 | 137,005 | 58,759,356 | 1,393 | 18,006,016 |
| Online | rolling | 1,708,160 | 88,429 | 54,178,380 | 1,351 | 17,809,408 |
| Online | dynamic | 1,270,400 | 58,867 | 51,575,956 | 1,348 | 18,087,936 |

The smallest known-length file saved 8,029,776 bytes (14.0%),
comprising 2,484,360 payload, 760,480 navigation and 4,784,936
framing bytes. On this source 39 known-length and 77 online
bands exceeded the previous width. Every such band was
single-predicate. The online change saved 7,183,400 bytes
(12.2%). File sizes exclude term dictionaries. These results
are for a seeded ID distribution.

The six layouts had 39,063 strips and 622 directory nodes
each. All 36 ordered scans matched the independently sorted
raw digests. Each used 39,686 reads, including the footer,
and read the exact file length once. Directory traffic was
2,227,308 bytes in every complete scan. The following peaks
are maxima over the six orders and can arise on different
orders. The rows column counts pending triples. Queue capacity
also includes the allocated heap entries and reserved row slots.

| Placement | Peak rows | Queue bytes | Scan RSS bytes | Sum of six scans ms |
|---|---:|---:|---:|---:|
| auto | 320,968 | 8,155,136 | 11,747,328 | 9,632 |
| monge | 320,968 | 11,245,568 | 14,057,472 | 9,375 |
| elastic | 320,968 | 12,474,368 | 15,417,344 | 9,424 |
| online | 263,512 | 15,085,568 | 19,628,032 | 10,127 |
| rolling | 312,408 | 16,394,240 | 20,561,920 | 10,067 |
| dynamic | 406,431 | 18,421,760 | 22,691,840 | 9,904 |

The unchanged maximum number of known-length pending rows
masks a substantial regression. SPO still peaked at 320,968,
while OSP and OPS went from 97,267 to 268,416 pending rows.
Those orders held more than 20,000 active heads. Their memory
peak overtook SPO. The online penalty was visible even in
the pending count, which grew by 54% for `dynamic`.

All 720 prefix and seek checks matched the raw answers.
The complete probes agreed with predicted body and directory
read volumes. Early-stop seeks stayed within their predicted
limits. Each pair column below sums four probes in one order.
Each layout returned the same 21, 4 and 1,337 triples
respectively. The last column sums 24 seeks across six orders.

| Placement | SP bytes | SO bytes | PO bytes | Seek bytes |
|---|---:|---:|---:|---:|
| auto | 762,816 | 232,480 | 1,542,720 | 856,200 |
| monge | 654,168 | 356,596 | 1,545,284 | 649,640 |
| elastic | 650,064 | 391,996 | 1,545,180 | 641,432 |
| online | 425,764 | 187,488 | 4,509,692 | 1,666,320 |
| rolling | 359,812 | 209,724 | 4,490,708 | 1,537,072 |
| dynamic | 338,572 | 235,152 | 4,517,104 | 1,503,944 |

On known-length SO probes the change from 48 to 140
candidate strips outweighed the smaller files. Full PO
queries spent 1,138,144 bytes on directories alone under
`elastic`, rising to 3,085,008 under `dynamic`. The original
`auto` probe packet's first-column results are the motivation
for the endpoint experiments in revisions 34 and 35.

### Reproduction

Use the frozen source to build the binary and run its script.
The output ledger must be a fresh path outside the immutable
dataset directory. The comparison record for the reference is
the version already present in the frozen source.

```sh
d=bench/vldb/unified/adaptive
ref="$d/evidence/scale-v17-10m.jsonl"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$scratch/l4-adaptive-panel33"
nice -n 15 python3 -B "$d/scale_panel.py" "$new/scale-v32-10m.jsonl" --fragments --workspace "$scratch" --input "$immutable_10m" --binary "$scratch/l4-adaptive-panel33" --cap 256 --factor 32 --reserve-gib 15 --scratch-mib 169 --max-seconds 1560 --reference "$ref"
python3 -B "$d/scale_panel.py" "$new/scale-v32-10m.jsonl" --replay --reference "$ref"
```

The input generator and permissions follow revision 17. The
replay also verifies the reference record hash and requires
the scan, charge and comparison fields to be present.

## Revision 35. Charge a shared page to the first strip that needs it

The previous admission rule minimizes total bytes. A narrow
query may open one strip and read the coordinate arrays of 63
neighbors. An early stop may also leave the entire group
unused after its page has been read. The new admission rule
bounds bytes and priced file calls for *each* ordered request.
A separate scheduling change is necessary for that bound to
survive early cancellation.

```text
Before    open parent → read every intersecting axis page
                        → queue survivors → consume strip
After     open parent → queue group at the earliest child position
                        → at first demand read that axis page once
                        → restore every candidate priority
                             exact rejection → empty marker
                             possible hit   → local ordinal cursor
```

### First-demand equivalence

The physical page code is unchanged. Footer magic `TLAXIS02`
requests the delayed traversal. The `late` control uses exactly
the same placements as `pooled`. Their body hashes must match.
Each heap head has priority (lower key, physical start). A
strictly increasing renumbering of the starts preserves ties.
Placing a page before its first owner's body is such a
renumbering for all the original nodes of the tree. Within a
subtree, the first child and its parent may begin at the same
byte. They are never both in the frontier.

For a group whose parent opens, run the ordinary strip corner
test. Ignore a group with no candidates. Otherwise put *one*
unread group into the heap at the exact minimum priority among
the candidates. Keep the original corners, lengths and order.
When it reaches the top, read and decode the page and restore
every candidate at its original position. A candidate proved
empty becomes a marker that expires at its ordinary heap turn.
It has no matrix read. The fresh entries go back into the
heap before any row is resumed.

To prove equivalence with the local-label control, conceptually
expand every unopened group into all its candidates. While
such a group waits, it contributes exactly the least key that
the expanded group would contribute to any competing cursor.
When it wins, expansion is a step that leaves this conceptual
heap unchanged. Absent-coordinate markers have the same heap
effect as the control's empty scans. Nonempty local scans
compare order-isomorphic keys and restore global pending rows.
Induction couples every ordinary heap pop, its competing limit,
the pending row count, all consumed answers and the cancellation
point. This argument also covers ties, resumes at small batch
limits, and range probes that can stop before the next ordinary
group. Skipping future empty heads at expansion would lose
this exact coupling.

### A per-request bound

Fix a nonnegative charge λ in byte equivalents per file seek.
For each potential group with stored page length P and removable
gap bytes Wᵢ of each member require

```text
P + λ ≤ minᵢ Wᵢ.
```

The builder maintains the minimum incrementally during the
revision 34 recurrence. Thus time and space orders are
unchanged. Mode `strict` uses λ = 0. Mode `priced` uses λ = 64
as a sensitivity point. The latter is an explicit assumption,
with no claim of a calibrated device price. Both remain free
to select independent strips. Any profitable one-owner page
is feasible in `strict`.

Consider a successful request, even if the consumer cancels
after an arbitrary answer. Every group read is coupled with
the control's first matrix read in that group. This is the
first owner's *access in query order*, which may belong to
any physical member. If its body is needed, the original read
of Lᵢ bytes and one call becomes a page and a body costing
P + Lᵢ − Wᵢ bytes and two calls. Its new cost is at most
Lᵢ + λ. If rejected, only P and one call remain. Every later
member or reopening uses at most its old read bytes and calls.
Directory visits are identical. Therefore total file bytes
plus μ times seeks never exceed those of the matched control
for any 0 ≤ μ ≤ λ. In particular file bytes alone cannot
increase. The guarantee counts requested bytes and seeks.
It does not bound storage-device reads, CPU work, peak queue
bytes, or elapsed time. It assumes identical rank windows,
batch limits, valid immutable images and the same stopping
consumer. The fee is a placement parameter and is recorded
in the campaign, outside the format.

The memory charge for an unopened group includes the boxed
candidate descriptors. After activation it covers the retained
endpoint arrays and empty markers. This avoids populating
arrays for every unopened group. It still permits many
simultaneous partially consumed groups. When a group consists
of one owner and batch ≥ K, its decoded labels need survive
only through the initial matrix visit. No second copy of
the encoded coordinate arrays is persisted.


### Measurements

The [ontology and citations ledger](../bench/vldb/unified/adaptive/evidence/axes-real-128-v35.jsonl)
and companion records use
`92321d302c4013ebd3e0ea24ff77a17dad772638`, including
[the implementation](../bench/vldb/unified/adaptive/paged/build/group.rs)
from `bab08e718ae807f1ffd259ec31c18ba6e285fc08`.
The macOS executable SHA-256 was
`f893f3d2943169423fc68edfd0112ab065f5d0247d5056c18d2738e070af71de`.
The six policies use identical rank strips and registered IDs.
Probe bytes include directories. Queue charges include heap
reservations and projected labels. File sizes exclude term dictionaries.
Pair columns as in revision 34 sum four probes of each kind.
The peak is the largest queue across six complete scans.
K = 128 in this table.

| Input | Policy | File bytes | SP bytes | SP seeks | PO bytes | PO seeks | Peak queue bytes |
|---|---|---:|---:|---:|---:|---:|---:|
| Ontology | auto | 397,608 | 104,424 | 153 | 182,484 | 112 | 365,568 |
| Ontology | late | 351,853 | 38,444 | 30 | 301,692 | 143 | 611,808 |
| Ontology | strict | 356,924 | 38,973 | 160 | 179,375 | 142 | 413,480 |
| Ontology | priced | 358,565 | 42,061 | 160 | 179,375 | 142 | 410,976 |
| Citations | auto | 1,604,860 | 159,000 | 268 | 628,864 | 313 | 728,064 |
| Citations | late | 1,432,329 | 78,108 | 126 | 981,854 | 456 | 2,498,392 |
| Citations | strict | 1,455,895 | 84,668 | 318 | 617,806 | 453 | 734,912 |
| Citations | priced | 1,582,133 | 151,712 | 291 | 627,068 | 318 | 772,848 |
| Skew | auto | 8,018,188 | 264,036 | 239 | 686,944 | 345 | 2,067,456 |
| Skew | late | 7,562,454 | 192,563 | 77 | 956,713 | 426 | 3,878,464 |
| Skew | strict | 7,622,354 | 194,541 | 250 | 681,099 | 433 | 2,479,728 |
| Skew | priced | 7,624,586 | 194,835 | 250 | 681,622 | 415 | 2,479,728 |

The safe rule almost collapsed to one-owner placement on
ontology. Only one of 525 groups had two or more owners.
On citations 562 of 2,195 groups were genuinely shared.
Relative to independent one-owner pages this saved another
6,628 file bytes and 68 SP seeks. Raising the fee to 64 lost
most of the file gain on citations. Its 323 remaining groups
all had one owner.

Delay alone reduced the peak queue for the same pooled
placements on wide IDs from 9,676,576 to 2,664,720 bytes.
All 7,812 groups there have one owner. Independent local
labels used 1,563,648 bytes of queue, and even the priced
policy used 476 SP seeks versus 246 for local labels. The
per-request bound buys no guarantee on either quantity.
Cube, thin and braid admitted no groups at this width.

Elapsed times are single-worker, shared-host diagnostics.
On citations `strict` took 69.49 ms to build and 376.18 ms
summed across six scans. Local labels used 56.26 and 344.44
ms. Build-process peak RSS including verification was
5,144,576 and 4,669,440 bytes respectively.

Changing the strip width matters. At K = 256 on citations,
625 of the 754 strict groups had multiple owners and the
file went from 1,329,300 to 1,151,302 bytes. Even there,
PO seeks grew from 190 to 284. Ontology SP seeks fell from
110 to 103 at this width, in contrast with the smaller strips.

Across the 11 dataset and width combinations, every one of
the 66 builds passed an SPO comparison with the raw input.
All 396 independent full scans and 7,920 probes matched their
raw references. The same per-query inequalities also passed
for each complete scan. The following totals weight every
registered probe once. The 1,320 probes per arm include
early stops and both widths.

| Placement | Probe bytes | Seeks | More bytes than local | More seeks | More bytes + 64 × seeks |
|---|---:|---:|---:|---:|---:|
| auto | 27,973,416 | 16,658 | 0 | 0 | 0 |
| solo | 31,268,551 | 28,970 | 99 | 682 | 196 |
| pooled | 36,000,728 | 23,071 | 569 | 669 | 569 |
| late | 31,146,880 | 17,412 | 544 | 663 | 544 |
| strict | 26,278,480 | 19,124 | 0 | 648 | 221 |
| priced | 26,426,434 | 18,990 | 0 | 569 | 0 |

Delaying the same pooled pages avoided 5,659 page reads
across 84 probes. It left 544 probes above the local byte
cost. Even eagerly reading only one owner's page regressed
on 99 probes. The strict rule improved bytes on 704 probes
and tied on 616. The priced rule improved bytes on 624.
Replacing the fee policy with a global comparison would
have picked `strict` over `priced` at the stated fee on
this packet, at the expense of 221 individual regressions.
These are counts on a fixed trace. No workload prevalence
or elapsed-time bound follows.

All 58 Rust tests, Clippy, standalone and repository structure
checks passed for the implementation. Four Python ownership
tests include both physical campaigns and the counterexamples.

Use a fresh output directory. `registered_dumps` has the
same registered ontology and citations sources as revision
34. The other inputs are regenerated deterministically.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel36"
for k in 128 256
do
    cases=(real skew braid)
    if [ "$k" = 128 ]; then cases=(real skew cube braid thin wide); fi
    for tag in "${cases[@]}"
    do
        packet=("$tag")
        if [ "$tag" = real ]; then packet=(ontology citations); fi
        name="$new/axes-$tag-$k-v35.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel36" --deferred --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
done
```

## Revision 36. Count joins with shared pages and bounded live state

The [count operator](../bench/vldb/unified/adaptive/paged/read/degree.rs)
has two legs. Each fixes one predicate and chooses S or O
for a common variable x. The remaining endpoints are separate
variables. There are no equality filters between them. Results
are multiset counts over distinct input triples. For example,
the path (?a p ?x) (?x q ?b) has multiplicity

```text
d₁(x) = |{a : (a,p,x) in R}|
d₂(x) = |{b : (x,q,b) in R}|
COUNT(*) = Σₓ d₁(x) d₂(x).
```

The four choices include both star directions and both path
orientations. Reusing p on both sides is legal. Two occurrences
of the same leg contribute a square, including assigning the
same edge to both patterns. The operator reports all ascending
(x,d₁,d₂) with positive total mass, even if only one side
contributes, plus exact row totals, the number of common keys
and the join count. Products and their sum fit u128 because
Σₓ d₁(x)d₂(x) ≤ |R₁||R₂| ≤ (2⁶⁴−1)². It does not enumerate
joined bindings or support arbitrary SPARQL.

Grouping before joining has substantial precedent. See
[Moerkotte and Neumann on Groupjoin](https://www.vldb.org/pvldb/vol4/p843-moerkotte.pdf#page=1)
and the pairwise aggregate indexes in
[RDF-3X, §3.3](https://cs.uwaterloo.ca/~gweddell/cs848/papers/RDF-3X.pdf).
The experiment asks when two different physical orders may
share one access without losing a bound on retained state,
and when the existing endpoint pages and corners determine
both marginals. There is no persisted degree sequence.

```text
Before    two predicate-leading scans → two materialized degree lists
                                       → ordered merge and dot product

After     one tree directory → describe, split or share each child
                                  ├─ rectangle proof → dense counts
                                  ├─ endpoint proof  → uniform counts
                                  └─ local matrix    → weighted keys
                     lower bounds and exact heads → ordered sum
                                                   → dot product
```

### Exact marginals without enumerating triples

The [shared directory parser](../bench/vldb/unified/adaptive/paged/read/directory.rs)
returns an ordinary child, or a group of pure-predicate
children with an unopened axis page. Each child has its
exact row count n from its rank and height. The parser is
also used by the six-order cursor. Nothing changes on disk.

In a matrix the degree is a stripe count. If the selected
axis has n distinct labels in that predicate part, every
degree is one. Every eligible matrix contributes one sorted
list per requested role, or just one list with a two-leg
mask for identical requests. A missing predicate contributes
nothing. If only the opposite axis was moved, stripe counts
are invariant under its unknown order-preserving relabeling.
The page need not be fetched for that leg. If a requested
side was moved, its local rank recovers the corresponding
global label from the shared page.

Three exact shortcuts apply only when the child predicate
is constant and matches the request.

* A constant chosen endpoint has degree n. If n is the product
  of the two integer spans, both endpoints have dense degree
  sequences with weights equal to the opposite span. The
  distinctness of the RDF edges forces every cell to occur.
  This works even for a whole subtree.
* If the requested axis page supplies d labels and d = n,
  their weights are all one even with arbitrary label gaps.
* If n = dw for opposite integer span w, all d labels have
  degree w and the opposite side is dense with weight d.
  Every possible distinct pair is present. Both leg lists
  follow from one page without the matrix.

Integer spans include endpoints, so an extreme pair can
span 2⁶⁴. Rust tests divisibility and compares the quotient
to the other span in u128. It never multiplies two potentially
full-domain spans. Missing one edge can break the saturation
proof. The operator does not speculate by fetching a page
solely to learn d when just the opposite side is requested.
The tests and meter include this missed opportunity.
Correctness assumes valid immutable trees. An unread block
is not subjected to a checksum test.

### Scheduling different orders

A heap item is either an unopened subtree at a lower bound
on its possible keys, a dense count range, a shared-label
list with one uniform weight, or a sorted array of weighted
keys. Expanding a subtree filters the predicates by their
intervals, applies any allowed inference, then queues the
remaining children. The lower bound is the smaller requested
endpoint minimum. Advancing a list inserts its next exact
key. Both operations introduce no key below the key just
removed. Counting heads precede unopened heads at ties.
Among unopened items, the deeper item goes first. All
contributions at a key can therefore be accumulated and
emitted as soon as a strictly greater priority key appears,
with a final flush at exhaustion. This includes many fragments
contributing to just one endpoint.

The `rows` control scans both predicate ranges using the
ordered reader, retains run-length lists separately, and
merges them. `separate` shares an open handle and footer but
issues two independent compressed root requests. `once`
combines both requests wherever possible. `overlap` allows
a shared child visit only if the two closed endpoint intervals
intersect. Otherwise it submits two visits with one leg each.
`infer` adds the three proofs to `overlap`. Every split
partitions the remaining legs. Each node and each page is
read at most twice. A shared visit requires at most the union
of the reads of the two individual visits.

For each of bytes, seeks, body reads and axis pages this gives

```text
once ≤ overlap ≤ separate ≤ rows
infer ≤ overlap.
```

Here the ordered baseline uses a batch at least K. For
`strict` transfer the page price of revision 35 is paid by a
body that would have been opened in `auto`. On `infer`, the
descriptor-only prunings match before a transfer can incur any
page cost. Extra inference may remove body reads. Thus file
bytes are still at most those of `auto` for each matched plan.
This argument does not imply an improvement in elapsed time
or local work.

### A bound that distinguishes shared reads from bounded memory

At level j above the leaves, include a node once per leg whose
predicate its bounds can contain. For each included occurrence
with distinct minimum and maximum on the requested endpoint,
place the corresponding closed interval on the key line.
Let Δⱼ be the maximum overlap depth, counting both copies if
legs are identical. The [independent calculation](../bench/vldb/unified/adaptive/degree_check.py)
sweeps signed events, including an event at 2⁶⁴ when needed.

Consider `overlap`, `infer` or `separate`. For a nonroot
node each actual visit covers a connected union of its one or
two requested intervals. At the current popped key x, an
already expanded visit with any pending output or unopened
descendant started at or before x and extends at least to x.
Connectedness puts x inside its union. If the visit has a
nonconstant interval, at least one such interval contains x.
Charge it to that node and leg occurrence, used by no other
visit. If all intervals are constant, they are identical at x.
Ties drain all known contributions and deeper expansions at x
before another visit at this level. Only one such constant
visit per level can be contributing pending state. The root
starts at zero and is charged separately.

A leaf contributes at most 2K allocated weighted pairs, or
at most two for a constant visit. Count the entire list
including consumed prefixes up to its last pop. Each internal
visit creates at most 128 new heads, two per child. Retained
axis arrays arise only when a first-level visit expands its
up to 64 children. Root visits together have at most two legs.
For a tree with at least two leaves and height h this yields
the following conservative simultaneous bounds.

```text
allocated pair slots A ≤ 2KΔ₀ + 2
allocated label slots B ≤ 128K(Δ₁ + 1)
heap heads            H ≤ 2 + 2(Δ₀ + 1) + 128 Σⱼ₌₁…ₕ (Δⱼ + 1)
```

The last term overcounts the root if its depth is nonzero.
Heads include inline dense ranges. Pending positions count
each dense range once, all unconsumed weighted keys and
uniform IDs, and IDs waiting for body reads. This count is
at most A + B + H. `peak_queue_bytes` measures the actual
reserved heap array plus the separately allocated 16A and
8B bytes, with each value evaluated at that heap update.
It excludes temporary page decoders, callback state, the
current matrix and the allocator. Process RSS is separate.

For revision 17 rank windows, a mixed S interval covering x
at the leaf level is in one of at most two source windows,
hence at most 2U candidates per leg. For O the mixed bound
is 2G + C by the OSP analysis. At higher levels charge at
most F−1 nodes crossing source windows. Within a window
the same S argument applies. In a direct POS window with
t predicates, at most t−1 nodes cross predicate boundaries
and at most two mixed O nodes per predicate cover x. A
subdivided window has at most one crossing per band boundary
and at most two mixed O nodes per band. If a window contains
fewer strips than the respective bounds, charge all its
strips. Thus Δⱼ is O(U+G) at every level, preserving the
revision 17 sublinear bound on live data slots plus
O((U+G) log(L+1)) heads. The algorithm uses one heap operation
per inserted item and one per removal, each O(log(H+1)), in
addition to directory work, endpoint decoding, local matrix
opening and stripe counts.

A counterexample to applying this bound to `once` is
(S = i, P = 13, O = 2⁶⁴−1−2i) with 0 ≤ i < N < 2⁶².
On the local layout each leaf spans consecutive source ranks
in reverse O order. Every S precedes every O. Reading both
directions together accumulates all N opposite contributions
before the first can be settled. Here Δ₀ = 1 for the crossed
query when K ≥ 2 and N ≥ K. Splitting reads allows a second
pass in the opposite order. This lower example concerns
the explicit one-read list algorithm. It rules out no
algorithm that retains the unresolved answers in compressed
form.

### What the measurements include

Each process handles one layout and one plan on a packet.
A query opens a new file handle. Its timer starts after the
handle is open and covers footer validation, all traversal,
aggregation and digest updates. The process RSS includes
trace loading, all queries and teardown. The file meter wraps
Read and Seek and reports directory bytes (including owner
pages), body bytes and calls. The kernel's storage reads and
cache misses are unobserved. The logical local work counts
matrix stripe and endpoint accesses separately from file bytes.
The compressed plans charge every projected label decoded,
including unused lists, all marginal pairs appended, and
every heap insertion to buffering. Heap insertions are also
sorting work. Decoding counts assembled triples and excludes
individual labels, positions and degree values. The row
control's two arrays have a separate materialized-byte charge
equal to the sum of their final allocated capacities.

The raw oracle independently counts endpoint incidence by
predicate. It uses the two most frequent predicates p and q,
breaking ties by numeric ID, or the only one p. It checks
all four directions with (p,p) and, when available, (p,q).
It compares both leg totals, the join count, the size of
the key union and intersection, and a rolling digest of
the entire ordered vector of degree pairs. A digest can
collide. Small Rust tests also compare actual lists. A
separate traversal of every persisted archive reconstructs
the original unprojected file digest, derives each physical
node and predicts every query byte, seek, body and page
count and every inference mass from that structure. Replay
checks the measured fields against the recorded forecasts.

### Results at K = 128

Source `885a4d8bebb6872d50c3209baa2562243a3017ec`.
The macOS executable SHA-256 was
`67127a9e8cbbbd53f4724d4a4b455c4b7487532c5b31a4d1bb4bdc9391a73ed8`.
The [three small controls](../bench/vldb/unified/adaptive/evidence/degrees-toy-128-v36.jsonl)
use p = 13. The gap and diagonal each have 65,537 edges.
The rectangle has 16,384 odd subjects each joined to 0,1,2,3.
The gap example's O-to-S query joins zero times and still
reports 131,074 distinct one-sided keys. It exercises the
ordered marginal interface even if a count-only implementation
could reject the join from disjoint global bounds.

| Gap, local axes | File bytes | Seeks | Allocated pairs | Queue bytes |
|---|---:|---:|---:|---:|
| Separate compressed walks | 599,564 | 1,047 | 128 | 12,288 |
| Read once | 299,796 | 524 | 65,664 | 1,132,544 |
| Overlap | 599,052 | 1,046 | 128 | 12,288 |
| Infer | 598,684 | 1,042 | 128 | 12,288 |

All three measured depths were one, so the pair bound was
258. The unrestricted one-read case exceeded it by more than
two orders of magnitude. The row control used 4,194,304
additional bytes for its two materialized arrays. On the
diagonal, overlap matched the one-read byte count. For the
rectangle under `strict`, inference answered all four queries
without a matrix read. It used 1,536 page reads and inferred
262,144 leg contributions from descriptors plus 262,144
from owner counts.

The [real training graphs](../bench/vldb/unified/adaptive/evidence/degrees-real-128-v36.jsonl)
and [seeded skew](../bench/vldb/unified/adaptive/evidence/degrees-skew-128-v36.jsonl)
show the limitations. Each row sums bytes and seeks over its
packet and takes maxima for retained pair slots and queue
bytes. Citations uses four queries. Ontology and skew use
eight each.

| Graph | Layout | Plan | File bytes | Seeks | Pairs | Queue bytes |
|---|---|---|---:|---:|---:|---:|
| Ontology | local | separate | 4,058,768 | 5,840 | 13,572 | 227,392 |
| Ontology | local | once | 2,680,960 | 3,948 | 23,600 | 459,520 |
| Ontology | local | overlap | 3,030,848 | 4,506 | 8,880 | 224,000 |
| Ontology | pooled | infer | 2,311,759 | 4,317 | 7,822 | 595,872 |
| Ontology | strict | infer | 2,334,093 | 6,480 | 7,822 | 595,872 |
| Citations | local | separate | 12,838,768 | 22,420 | 14,748 | 775,840 |
| Citations | local | once | 6,419,440 | 11,212 | 91,779 | 1,796,144 |
| Citations | local | overlap | 9,111,664 | 16,326 | 11,071 | 832,496 |
| Citations | pooled | infer | 7,697,047 | 16,614 | 11,071 | 2,221,896 |
| Citations | strict | infer | 7,760,841 | 22,908 | 11,071 | 2,267,864 |
| Skew | local | separate | 20,524,464 | 44,952 | 26,356 | 663,552 |
| Skew | local | once | 14,921,712 | 31,956 | 198,914 | 3,510,304 |
| Skew | local | overlap | 16,292,544 | 34,982 | 26,098 | 590,416 |
| Skew | pooled | infer | 12,894,388 | 34,451 | 21,159 | 1,526,464 |
| Skew | strict | infer | 13,033,185 | 44,549 | 21,159 | 1,475,928 |

Under `pooled`, the saturation proofs eliminated 336 body
reads on ontology, 1,530 on skew and only three on citations.
There the count shortcut saved 912 bytes over overlap.
Most of the change relative to the local separate walks came
from sharing requests and omitting labels for the opposite
side. The lower pair counts miss the storage of label
vectors. On citations `strict` with inference retained
1,472,048 label bytes on its largest such queue, more than
the entire peak local overlap queue. Its child RSS was
6,225,920 versus 4,014,080 bytes for local overlap.

The local cube, braid and thin controls gained nothing from
saturation, despite the underlying density in cube and thin.
A rank cut need not produce complete integer rectangles.
On thin the overlap plan's 1,640 pairs versus 20,322 for
`once` still coincided with a slightly larger total queue
(678,192 versus 677,840 bytes). On skew, pooled inference
took 691 ms for the packet versus 583 ms for pooled overlap,
despite the saved body reads. These are single-worker
shared-host diagnostics, without a timing claim.

Wide IDs are a stronger warning. The strict inference plan
proved 3,999,616 of 8,000,000 leg contributions from page
counts. Relative to local overlap it reduced reads from
78,713,968 to 38,886,280 bytes and pairs from 15,904 to
4,096, yet total queued storage rose from 909,824 to
8,654,336 bytes. The peak retained labels alone were
7,998,976 bytes. The first-level bound permits this
practical result at these dimensions. Eagerly loading all
labels for an expanding first-level directory is costly
even when separate body requests have excellent locality.

All 30 builds compared the entire SPO sequence to raw
input. The 150 query processes checked 960 answers and
the physical forecasts. The 192 ordered-scan controls
decoded 76,970,112 triples. The 768 direct queries decoded
zero. The matched strict byte bound and all overlap
bounds held. The suite includes 65 panel and 38 standalone
Rust tests with some shared cases, plus independent
Python tests. Clippy, standalone and repository structure
checks passed. The first standalone structure check had
found a cycle through the new group descriptor and the
archive. The final reader owns all seeks. A descriptor
only supplies physical ranges to that reader.

Use the registered training directory and fresh output files.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel37"
for tag in toy real skew cube braid thin wide
do
    packet=("$tag")
    if [ "$tag" = toy ]; then packet=(gap diagonal rectangle); fi
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    name="$new/degrees-$tag-128-v36.jsonl"
    nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel37" --cap 128 --cases "${packet[@]}"
    python3 -B "$d/degree_panel.py" "$name" --replay
done
```


## Revision 37. When the two endpoint orders determine every edge

The gap between all-or-nothing descriptor proofs and a full
matrix motivated a separate experiment at the fragment level.
Can the two degree sequences, together with a constant-size
witness, support ordered neighborhoods in both directions?
The answer depends on **how occurrences align**, even among
relations with identical local labels and degrees.

```text
Before (auto)
  rank strip -> per-predicate sorted S and O labels
             -> occupancy cells -> row or column stripe

After (opt-in)
  same strip -> same two label sets, one possibly projected
             -> one of four kinds of evidence
                dense cells        -> mask by cell position
                n positions        -> runs + opposite rank planes
                product or fringe  -> clipped integer interval
                two run orders     -> offset and orientation
             -> one temporary stripe mask, ordered on either axis
             -> existing prefix, intersection and marginal consumers
```

The [selector](../bench/vldb/unified/adaptive/matrix/position/shape.rs)
operates after the existing rank cuts and predicate split. Each
nonempty fragment has n distinct edges using a active subjects
and b active objects. All ranks start at zero. Let
L = ⌈n/8⌉, w(d) = ⌈log₂ d⌉, and u(X) be 1 when the degrees
on side X differ, 0 otherwise. A run lane marks the last
position of each label in its expanded occurrence list.
The marked-byte order is little endian within each block,
with the first slot at the low bit. A missing lane means
every run has length n/d and requires divisibility. All
unused high bits are zero. Rows and columns are nonempty.

| Tag | Relation body | Body bytes |
|---|---|---:|
| 8 | All ab pairs | 0 |
| 9, 10 | Consecutive ranks in row or column order | 1 |
| 11 | Row-major bitmap | ⌈ab/8⌉ |
| 12–15 | Major-side run lane if needed, then planes naming opposite ranks | L (u(major) + w(other)) |
| 16–31 | Optional shift byte, then S and O run lanes as needed | [t ≠ 0] + L (u(S) + u(O)) |

In tags 12–15 bit 0 chooses O as major and bit 1 marks an
irregular major. The low plane names the low bit of the
opposite rank. Equal-major positions retain increasing
opposite ranks in either orientation by stable placement of
the sorted input. A major query selects its run and reads
the opposing ranks. A minor query intersects bitplanes by
the target code, then takes the number of ends strictly
before each surviving position. Major degree uses just run
boundaries, minor degree just the filtered population.
The dense alternative and the two positions alternatives
compete by exact body length under `positions`.

`products` also tries both lexicographic orders. A simple
relation with n = ab fills the product. Otherwise, if the
largest rank minus the smallest is n−1, distinctness forces
the interval [z,z+n). Its start z is in the first major
row, hence below the opposite dimension and encodable in
one byte. Given a major id, clip the global interval to
its row of width d. Given a minor id y, solve
z ≤ xd+y < z+n for x by ceiling division. Each direction
needs a single interval. Dense rectangular graphs can have
only fringes at strip boundaries.

### Ordered occurrence alignment

`aligned` adds a fourth representation. In tags 16–31 the
low two bits identify S and O run lanes. Bit 2 reflects
the order and bit 3 stores a nonzero offset t. The
subject slot i corresponds to object slot

```text
f(i) = t+i       (mod n)    forward
f(i) = t−1−i     (mod n)    reflected.
```

Pair each subject with the object owning its mapped
position. The inverse map subtracts t in the forward
case, and reflection is self-inverse. For a run [l,h),
the image is a circular interval of h−l slots starting
at t+l or t−h respectively. All slots of that run must
visit different opposing labels. In increasing slot order,
they therefore visit **successive** ranks modulo the
opposite dimension. One opposite rank query at the
interval start and the known degree give at most two
ordered output intervals. This applies in both directions.
An archive reader validates all runs, offsets and padding
and checks that no row spans more than b slots or has two
consecutive mapped slots with the same object. The latter
two conditions imply distinct labels, since the ordered
circle returns to a label after at least b changes.

For construction, check that each requested pair's two
occurrence intervals intersect under the proposed map.
This suffices even if the map could have produced
multiplicities. A map always gives n occurrences and n
different requested pairs require at least one each.
The test uses the endpoints of the two arcs, splitting
at zero when necessary. Multiplicities or extraneous
pairs would leave at least one request uncovered.

**Candidate lemma.** For a,b > 1, at most two trials per
orientation suffice for exact admission. Reject when
n > a+b, since the n−a internal steps within subject runs
must each cross one of the b object boundaries.

1. If a row has degree r with 1 < r < b, its neighbors
   must be a proper circular interval of ranks. Look in
   sorted order for the sole break, including the wrap.
   Otherwise reject. In the forward orientation, the
   first subject slot must map to the last occurrence of
   the first object after the break. The next slot must
   change label. The reflected case starts at the first
   occurrence of the last object before the break.
2. If some row visits all b columns, some column repeats
   globally because at least one other row is nonempty.
   Its occurrence within that full row must be the first
   or the last slot. An interior occurrence would have
   equal neighbors on at least one side. The repeated
   column's outward boundary is therefore prescribed by
   the chosen end and direction. Try both.
3. Otherwise every row has degree one. The first observed
   transition to a different object forces an object-run
   boundary in each direction.

Each forced slot fixes the shift. The [detector](../bench/vldb/unified/adaptive/matrix/position/fit.rs)
checks all pairs for each candidate and prefers zero
shift on equal feasibility. Thus the best admitted
alignment costs linear work and O(a+b) scratch after
ranking. Products with a singleton dimension use tag 8.
All newly admitted forms pay one tag byte. Selection
minimizes total bytes **within this family**. There is
no guarantee against the older tile grammar. Fragments
above 256 edges revert to the old grammar. The campaign
requires K ≤ 256 so every measured part uses the new
grammar. Old readers do not understand the new tags.
The default writer is unchanged.

### Costs and precedents

A local strip costs 28 bytes plus, for each predicate
part, 15 framing bytes, 24 bytes of first S, first O
and predicate, padded gap words, and the selected body.
The existing directory and optional page charges from
§34–35 still apply. `maplate` and `mapstrict` apply the
unconstrained and zero-price guarded label plans to the
same aligned file. Neither affects active rank orders.
In the absence of degree information a simple a × b
relation of n edges allowing unused labels has
C(ab,n) possibilities. Conditioning on both positive
degree sequences gives at most n! / (∏ rᵢ! ∏ cⱼ!)
simple matrices, since each simple matrix has exactly
∏ rᵢ! ∏ cⱼ! assignments of labeled occurrence slots.
This is an upper bound on the cardinality, hence no
universal bit lower bound. The aligned family covers
at most 2n such matrices for fixed margins. A uniform
margin can omit even its lane. Codes that identify an
ordered neighborhood from degree alone cannot represent
all graphs with those degrees.

A temporary mask uses four u64 words. Let m = ⌈n/64⌉ ≤ 4.
Marked rank or select reads at most m words and may clear
up to 63 low bits in the final select word. With uniform
degrees it uses arithmetic. Alignment needs one select,
one rank and at most two interval fills. A plane-major
stripe of degree r takes a select and O(r w(other)) bit
checks. A plane-minor stripe takes O(m w(other)) word
intersections plus one major-rank computation per
survivor. A dense stripe can inspect every opposing label.
Degree counts avoid enumeration on all but dense bodies.
The opening validator includes a full structure check,
so a cold point lookup can still inspect a complete
fragment. Bitplane writing touches at most eight planes
per edge here. The strip builder still pays local sorting
and rank assignment, and a page policy may retain 64
strips. No page or body change bounds the outer pending
queue in a hostile order. The ledger charges all of it.

Known components include [product factorization](https://www.cs.ox.ac.uk/dan.olteanu/papers/oz-icdt12.pdf#page=2),
[uniform binary regions](https://users.dcc.uchile.cl/~gnavarro/ps/spire13.3.pdf#page=4),
[BitWeaving/V](https://15721.courses.cs.cmu.edu/spring2018/papers/22-vectorization2/li-sigmod2013.pdf#page=8),
[compact binary relations](https://www.sciencedirect.com/science/article/pii/S0890540113001144)
and [compressed permutations with runs](https://barbay.cl/Publications/2013-TCS-OnCompressingPermutationsAndAdaptiveSorting-BarbayNavarro.pdf#page=5).
[Circularly compatible ones](https://www.tandfonline.com/doi/pdf/10.1016/j.akcej.2015.06.007#page=7)
also studies circular rank intervals. The specific hypothesis
here is stronger than interval-shaped rows. Both ordered
degree expansions must agree under the **same** phase and
direction. We test the candidate lemma and its direct
two-sided emission rule, without claiming a first result
for circular graphs or any primitive.

### Paired measurements and limitations

Source `7e0579f041a3b66fedf74d55e6d60666f1635754`.
The single-worker macOS executable SHA-256 was
`b1ac9eb8212b3b0131d4750789e11a04c6e801945be88b062ae074036c86fac1`.
The [independent reader](../bench/vldb/unified/adaptive/position_check.py)
reconstructs every active label, local edge, shape and
physical body length from each new archive and the raw
input. It checks simultaneous shifts by intersecting
n-bit sets, independently of the candidate lemma. All
measurements use shared training data or fully specified
generated relations, in ascending SPO order. These are
index-only sizes over the existing numeric identifiers.
The aligned and positions layers change the physical
matrix grammar, including 37 fewer framing bytes per
predicate part. The comparison between `products` and
`aligned` isolates the incremental alignment effect.

| K = 128 | Edges | Auto | Positions | Products | Aligned | Mapstrict | Aligned rows |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Ontology](../bench/vldb/unified/adaptive/evidence/positions-real-128-v37.jsonl) | 71,496 | 397,608 | 296,442 | 296,442 | 296,442 | 255,758 | 0 |
| Citations | 352,807 | 1,604,860 | 1,152,595 | 1,152,595 | 1,152,595 | 1,003,630 | 0 |
| [Skew](../bench/vldb/unified/adaptive/evidence/positions-skew-128-v37.jsonl) | 1,000,000 | 8,018,188 | 4,781,395 | 4,781,335 | 4,764,845 | 4,369,011 | 40,301 |
| [Cube](../bench/vldb/unified/adaptive/evidence/positions-cube-128-v37.jsonl) | 884,736 | 7,098,028 | 2,536,737 | 2,407,324 | 2,407,324 | 2,407,324 | 0 |
| [Braid](../bench/vldb/unified/adaptive/evidence/positions-braid-128-v37.jsonl) | 983,040 | 4,769,444 | 2,726,564 | 2,726,564 | 1,989,284 | 1,989,284 | 983,040 |
| [Thin](../bench/vldb/unified/adaptive/evidence/positions-thin-128-v37.jsonl) | 819,200 | 1,849,764 | 906,964 | 800,164 | 800,164 | 800,164 | 0 |
| [Wide](../bench/vldb/unified/adaptive/evidence/positions-wide-128-v37.jsonl) | 1,000,000 | 11,241,744 | 9,265,074 | 9,265,074 | 9,265,074 | 8,679,903 | 0 |
| [Cycle](../bench/vldb/unified/adaptive/evidence/positions-toy-128-v37.jsonl) | 65,536 | 197,156 | 112,676 | 112,676 | 64,036 | 64,036 | 65,536 |
| Switch | 65,536 | 197,156 | 112,676 | 112,676 | 112,676 | 112,676 | 0 |
| Shuffle | 65,536 | 197,156 | 112,676 | 112,676 | 112,676 | 112,676 | 0 |

The last column counts edges represented by tags 16–31,
including ties with other formats. In the braid the rank
orders are identical on 15,360 parts. The resulting zero
matrix-body bytes still leave a 1,989,284-byte archive.
Cube used products on 714,444 edges and fringes on the
remaining 170,292. Thin changed from 6,400 fringes to
3,200 complete products [at K = 256](../bench/vldb/unified/adaptive/evidence/positions-thin-256-v37.jsonl).

Each equal-degree graph comprises 512 disjoint 64-subject
blocks with p = 13. Subject i has local neighbors i and
(i+1) mod 64. Switch exchanges the destinations of
(0,0) and (32,33). Shuffle relabels every object j by
(5j+3) mod 64. All endpoint lists and degrees remain
identical. One offset byte per block suffices on cycle,
versus 96 body bytes on switch and shuffle. With [K = 256](../bench/vldb/unified/adaptive/evidence/positions-toy-256-v37.jsonl),
each strip covers two cycles. No alignment qualifies on
any of the three graphs. The matrix body rises to 57,344
bytes, with whole files of 89,124 bytes. This is a loss
against K = 128 on cycle and an improvement on the two
negative controls.

At [K = 256 on training inputs](../bench/vldb/unified/adaptive/evidence/positions-real-256-v37.jsonl),
five ontology edges qualify, saving two bytes, and none
qualify on citations. On [seeded skew](../bench/vldb/unified/adaptive/evidence/positions-skew-256-v37.jsonl)
the aligned population falls to 4,296 edges. All six
scan times summed at K = 128 were 78.46 ms for auto
and 93.08 ms for aligned on ontology, 365.06 and
463.73 ms on citations. The aligned build on skew took
277.55 ms against 175.71 for positions. The shared host
and single executions allow only diagnostic timing.

The 102 build processes verified complete SPO equality.
All 612 disk scans matched the independent raw order
digests and all 12,240 prefix events matched including
negative lookups. Queued rows matched the local policy
throughout. Relative to aligned, mapstrict improved byte
traffic on 704 of 2,040 requests and never read more.
It increased seeks on 648. Maplate raised bytes on 545
and reduced them on 227. This reproduces the payment
problem with an independent relation grammar.

### Composition with endpoint-count joins

The [degree packet](../bench/vldb/unified/adaptive/evidence/margins-real-128-v37.jsonl)
uses the same traces and five modes as revision 36. For
the inference plan the table sums file and logical local
reads across all requests and takes peak queued bytes.
Logical local reads count accesses to compressed structure,
including repeated accesses. They exclude the file parser's
internal validation. These counters measure different work.

| K = 128 | Layout | File bytes | Seeks | Local read bytes | Peak queue |
|---|---|---:|---:|---:|---:|
| Ontology | auto | 3,030,848 | 4,506 | 54,243,330 | 224,000 |
| Ontology | aligned | 2,272,878 | 4,506 | 17,723,519 | 224,000 |
| Ontology | mapstrict | 1,633,427 | 6,480 | 17,259,797 | 595,872 |
| Citations | auto | 9,111,664 | 16,326 | 180,927,051 | 832,496 |
| Citations | aligned | 6,461,392 | 16,326 | 60,334,881 | 832,496 |
| Citations | mapstrict | 5,110,992 | 22,908 | 59,385,834 | 2,267,864 |
| [Skew](../bench/vldb/unified/adaptive/evidence/margins-skew-128-v37.jsonl) | auto | 16,292,544 | 34,982 | 219,376,276 | 590,416 |
| Skew | positions | 11,368,706 | 34,982 | 51,262,911 | 590,416 |
| Skew | aligned | 11,368,226 | 34,982 | 51,257,626 | 590,416 |
| Skew | mapstrict | 8,352,317 | 44,549 | 49,186,710 | 1,475,928 |
| [Wide](../bench/vldb/unified/adaptive/evidence/margins-wide-128-v37.jsonl) | auto | 78,713,968 | 55,594 | 62,012,289 | 909,824 |
| Wide | aligned | 64,875,782 | 55,594 | 96,319,338 | 909,824 |
| Wide | mapstrict | 31,964,906 | 55,596 | 69,773,956 | 8,654,336 |

In [the equal-degree packet](../bench/vldb/unified/adaptive/evidence/margins-toy-128-v37.jsonl)
the aligned cycle used 310,272 local bytes compared to
9,747,456 for positions. Both switched and shuffled
graphs stayed at 9,747,456. Wide reverses the general
local-read gain from positions on training graphs. The
absence of replicas leaves some reverse degree queries
paying repeated vertical filters. The queue cost of
external labels also survives this change. Direct
marginal evaluation still accesses endpoint labels.

Across 78 independently reconstructed join builds and
390 processes the oracle checked 2,280 ordered answers.
The 456 row-control queries decoded 163,377,408 triples,
and the 1,824 direct queries decoded zero. Every query
matched the structure-based file and inference forecast.
On the [gap graph](../bench/vldb/unified/adaptive/evidence/margins-degree-128-v37.jsonl)
512 reflected blocks and the final singleton used no
matrix body. The 57,344 bytes of label gaps remained.
The inference packet read 724,464 bytes and spent
285,696 local bytes. The latter equaled the older auto
grammar. Eight leg contributions came from descriptors
and 524,288 came from opened bodies. Within those bodies
one active endpoint per edge gave degree one without
examining any occupancy cell.

The [Rust tests](../bench/vldb/unified/adaptive/matrix/position/tests.rs)
enumerate every nonempty 4 × 4 subset, compact inactive
ranks and compare the detector with explicit assignment
under all 2n maps when both dimensions exceed one.
They reopen both positions and aligned files and check
both directional stripes and degrees. Separate tests
exercise width boundaries through 256 and internally
inconsistent, rechecksummed fragments. The 69 panel and
42 standalone Rust tests include shared cases. The source
run passed 72 Python tests. Standalone Clippy, standalone
structure checks and repository deslop passed after a
diagnostic on iteration inside the word mask was fixed.
The implementation has no HTTP path, external dictionary
builder, host-cache control or end-to-end SPARQL engine.
Only the raw numeric streams, ordered archive APIs and
specified packet semantics are covered here.

Use fresh output files and the registered training dumps.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel38"
for tag in toy real skew cube braid thin wide degree
do
    packet=("$tag")
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = degree ]; then packet=(gap diagonal rectangle); fi
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    if [ "$tag" != degree ]; then
        caps=(128)
        case "$tag" in toy|real|skew|thin) caps+=(256);; esac
        for k in "${caps[@]}"
        do
            name="$new/positions-$tag-$k-v37.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel38" --positions --caps "$k" --cases "${packet[@]}"
            python3 -B "$d/axis_panel.py" "$name" --replay
        done
    fi
    name="$new/margins-$tag-128-v37.jsonl"
    nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel38" --positions --cap 128 --cases "${packet[@]}"
    python3 -B "$d/degree_panel.py" "$name" --replay
done
```


## Revision 38. How many endpoint links must change?

A two-edge switch or a second disjoint cycle in a strip
destroyed the exact alignment of revision 37. We now allow
a permutation on a selected subset of occurrence slots.
The optimization variable is the number of **slot links**
that change for an exact simple graph. Slot links are
internal to the physical relation. They do not rename RDF
IDs or modify the graph.

```text
Before
  two degree orders -> one exact phase f or fall back
                     -> run arithmetic on exact matches

After
  two degree orders -> phase coverage -> retain one slot per hit
                     -> route the free slots in cycles
                     -> f after the cycle permutation
  forward stripe -> moved objects + unchanged arcs -> rank mask
  reverse stripe -> moved subjects + inverse arcs -> rank mask
  degree         -> either run length, cycles left unread
```

### Exact support theorem

Consider any phase f from revision 37, even one yielding
parallel edges. Expand both positive degree sequences
in the existing label order. Let c(f) count the **distinct
requested** pairs present under f. Then the minimum
number of slots moved by a permutation σ satisfying
the graph under f ∘ σ is

```text
m(f) = n − c(f).
```

Every currently absent requested pair requires a changed
slot. There are n−c(f) such pairs. For sufficiency, reserve
one witnessing slot per covered pair. Different pairs
cannot reserve the same slot. Each subject's unreserved
slot count now equals its number of missing incident
edges. Applying f to the free slots gives precisely the
same residual degrees on the object side. For each missing
(s,o), consume one free subject slot x of s and one free
object slot j of o and set σ(x) = f⁻¹(j). Every free
subject and every free object slot is used once. These
assignments form a permutation of the free slots with no
fixed point, since a fixed point would witness a pair we
called missing. Fix all reserved slots. This also proves
that m(f) cannot be one.

The proof uses **one** witness per requested pair.
Counting all baseline occurrences that hit some requested
pair can understate the support. In a four-slot example
with both expanded lists (0,0,1,2), the identity pairing
yields two copies of (0,0), plus (1,1) and (2,2). For the
target {(0,0), (0,1), (1,0), (2,2)}, the correct support
has size two, although three baseline slots hit requested
cells.

### All phases in one linear pass per orientation

For a requested (s,o), let [l,h) and [u,v) be its subject
and object occurrence intervals, respectively. The phases
that witness it form one discrete circular interval.
Taking differences of positions for f(i) = t+i and sums
plus one for f(i) = t−1−i gives

```text
forward    [u−h+1, v−l)         modulo n
reflected  [u+l+1, v+h)         modulo n
length     min(n, (h−l)+(v−u)−1).
```

The length is capped before splitting at zero. A prefix
sum of signed interval endpoints gives c(f) for every
phase, including phases whose pairing has duplicates.
Computing the two score arrays takes O(n) time and
O(n) scratch after rank assignment. This avoids materializing
2n candidate relations. For a chosen phase the [builder](../bench/vldb/unified/adaptive/matrix/position/repair.rs)
intersects two arcs in constant time per requested pair.
Monotone cursors over each run assign the remaining free
slots in another O(n) pass. Per-graph source order,
the strip schedule and the absence of a global sort are
unchanged.

### A single correction list for both directions

For m > 0 write the moved slots as cycles of σ, each
with its largest slot first, sorted by increasing first
slot. New left-to-right maxima recover cycle boundaries.
For example 3,1,6,2,5 gives (3 1)(6 2 5). The writer
constructs the inverse assignment as a temporary table,
visits unvisited cycle maxima in descending order and
walks backwards, appending the maximum last. Reversing
the whole list gives the prescribed order in O(n) work.
The permutation has no persistent target array or second
list. The low nibble of the tag retains the lane, reflection
and offset bits. The high nibble is 1 for zero moves
(the prior tags 16–31), m for 2 ≤ m < 15, and 15 followed
by one byte m−15 otherwise. The optional offset and run
lanes precede the little-endian packed slot list.
With w = ⌈log₂ n⌉, bytes beyond the common tag and run
lanes are exactly

```text
[t ≠ 0] + [m ≥ 15] + ⌈mw/8⌉.
```

The search minimizes this expression across phases,
breaking ties by m, zero phase, forward orientation and
offset. An unshifted solution can be cheaper even with
more moves. The optimality is over this fixed tag and
slot grammar. The scheme retains the prior minimal body
on ties. Exact matches need no correction search because
a moved support costs at least one byte. If a two-slot
correction plus both required run lanes cannot improve
the incumbent, no larger support can improve it either.
All claims apply to n ≤ 256 with unchanged active labels.

[Stripe evaluation](../bench/vldb/unified/adaptive/matrix/position/cycles.rs)
begins with the queried run as a mask of natural slots.
For every cycle arc x → y the corrected pair uses
subject slot x and object slot f(y). If the queried run
contains the relevant slot, remove it from the natural
mask and insert its corrected opposite in a target
mask. For reverse access the test is at f(y) and the
insertion is x. Apply f or f⁻¹ only to the remaining
natural spans. The resulting positions are exactly the
adjacency in the chosen direction. Each maximal target
span of length d visits d distinct, consecutive ranks.
A single owner computation yields its first rank. Merge
the rank intervals into the output mask. Degree needs
only the run length because the correction preserves both
margins.

The number of initial spans is one. Deleting m slots
increases it by at most m, applying the common circular
map adds at most one wrap, and inserting at most m
corrected singletons adds at most m spans. Thus at most
2m+2 final spans need owner queries. The implementation
can scan four words for each span and at most four per
rank query, plus O(m) slot reads and the requested output.
The spare masks are fixed-size. Opening validates cycle
lengths, distinct slots, support bounds and padding. It
uses a temporary 256-byte slot permutation to reject
duplicate objects within any corrected row. Validation
is a full fragment operation. It is included in elapsed
times and file traffic. The direct matrix meter counts
post-validation accesses.

### Closest existing techniques

Labeled endpoint stubs and rewiring under prescribed
degrees are classical, including the [configuration model](https://www.cs.cornell.edu/courses/cs6241/2019sp/readings/Fosdick-2018-configuration.pdf#page=5).
[Delgosha and Anantharam §4.7.1 and §9](https://arxiv.org/pdf/2301.05742#page=25)
study compression of simple bipartite graphs with given
degrees. [Navlakha et al.](https://navlakhalab.net/pubs/sigmod2008.pdf#page=2)
combine a graph summary and edge corrections. The
[fundamental bijection](https://arxiv.org/pdf/1811.00857#page=12)
between cycles and left-to-right maxima supplies the
list representation. [Circular pattern matching](https://arxiv.org/pdf/1907.01815#page=2)
optimizes other rotation objectives such as Hamming
distance. Here arbitrary permutations **within both
repeated-label runs** are free during matching, and one
baseline pair may occur many times. The proposed result
combines the exact moved-support theorem with the
distinct-pair phase sweep and a two-sided adjacency
procedure on that minimum support. No priority claim
is made for the underlying techniques.

### Admission and counterexamples

Source `58a2ff916f36fbd6c6267f88036d7b6e68518abf`.
The macOS binary SHA-256 was
`c6d819459b20806b31953e7a9d86d3f7badf30bd0ad138f3309f5ed7c7dcc13a`.
Seven arms replay the same strip plans. The first four
are auto, positions, products and aligned. The last
three are repaired, fixlate and fixstrict. The latter
two run the page policies of revision 35 on repaired
matrices. For each pair of K and graph the unprojected
repaired file is the baseline for page charges. The
following table counts only the local aligned and
repaired files. Active means edges in fragments on
which the new form won. Moved is the number of support
slots within those fragments.

| K = 128 | Aligned bytes | Repaired bytes | Active | Moved |
|---|---:|---:|---:|---:|
| [Cycle](../bench/vldb/unified/adaptive/evidence/repair-toy-128-v38.jsonl) | 64,036 | 64,036 | 0 | 0 |
| Switch | 112,676 | 65,060 | 65,536 | 1,024 |
| Shuffle | 112,676 | 112,676 | 0 | 0 |
| [Sweep](../bench/vldb/unified/adaptive/evidence/repair-defects-128-v38.jsonl) | 114,724 | 81,460 | 65,536 | 16,896 |
| Parallel | 129,060 | 80,932 | 65,536 | 1,024 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/repair-real-128-v38.jsonl) | 296,442 | 295,124 | 16,213 | 12,520 |
| Citations | 1,152,595 | 1,152,291 | 4,224 | 2,165 |
| [Skew](../bench/vldb/unified/adaptive/evidence/repair-skew-128-v38.jsonl) | 4,764,845 | 4,751,514 | 61,073 | 38,296 |
| Braid | 1,989,284 | 1,989,284 | 0 | 0 |
| Cube | 2,407,324 | 2,407,324 | 0 | 0 |
| Thin | 800,164 | 800,164 | 0 | 0 |
| Wide | 9,265,074 | 9,265,074 | 0 | 0 |

The switch correction adds two 7-bit slots to a one-byte
offset. It recovers 47,616 of the 48,640 bytes lost
against the unmodified cycle. The shuffle retains the
plane representation. Sweep repeats the cycle 16 times
for each k from 0 through 32, swapping the left edge of
subject i with the right edge of 32+i for i < k.
Each of the 16 exact cases needs no correction. The
remaining 512 use 2k moved slots each. Parallel repeats
32 four-edge subgraphs per strip. Its first component
is the multiplicity counterexample above. All other
components have edges (0,0), (0,1), (1,1), (2,2),
translated by a multiple of three on each axis.
Every second strip reverses the object labels. The
reader recovers both directions using two moves for
every strip, with both irregular lanes stored.

The same detector mostly falls back on training data.
On ontology even 16,213 active edges save only 1,318
bytes. On citations the 304-byte change is below
0.03% of the aligned file. On sweep the six scans took
65.17 ms versus 37.60 ms despite the smaller file.
The corrected ontology build took 33.88 ms compared
with 15.23 ms. Single-run, shared-host diagnostics
do not establish a speed difference.

With [K = 256](../bench/vldb/unified/adaptive/evidence/repair-toy-256-v38.jsonl),
each pair of cycles needs two moves per strip. This
recovers the case lost to revision 37. The 89,124-byte
cycle file falls to 32,548 bytes. The switch variant
uses six moves per strip for 33,572 bytes, and shuffle
stays at 89,124. In [parallel](../bench/vldb/unified/adaptive/evidence/repair-defects-256-v38.jsonl)
the two halves now prefer **opposite orientations**.
The minimum chooses 130 moved slots per strip. File
size falls from 105,508 to 81,700 bytes but the six
scans took 132.24 ms compared to 47.09 ms. On [real
training inputs](../bench/vldb/unified/adaptive/evidence/repair-real-256-v38.jsonl)
the ontology saving is 780 bytes and citations saves
just 48 bytes. On [skew](../bench/vldb/unified/adaptive/evidence/repair-skew-256-v38.jsonl)
the saving is 22,149 bytes on 85,636 active rows.
Fixstrict takes 3,252,714 bytes on this million-edge
numeric relation, excluding the dictionary.

The storage packet covers 140 builds, 840 full scans
and 16,800 prefix events. Every scan matched the raw
order digest. Every prefix event matched the raw oracle
and every loaded matrix was reconstructed independently
from the stored bytes. Across 2,400 requests per policy
the strict rule avoided all increases in byte traffic,
with improvements on 704 and extra seeks on 648. The
unconstrained placement spent more bytes on 547 and
improved 225. Local pending rows did not change.

Across 56 additional builds and 280 fresh query processes
the endpoint-count oracle checked 1,400 answers. The 280
row controls decoded 82,423,824 triples. All 1,120 direct
answers decoded zero triples. Every structure-based file
forecast matched. In [the switched graph](../bench/vldb/unified/adaptive/evidence/repaired-degrees-toy-128-v38.jsonl)
the inference packet's local logical reads fell from
9,747,456 to 310,272 bytes, equaling the exact cycle.
Degree needs only the margins after file validation.
In [parallel](../bench/vldb/unified/adaptive/evidence/repaired-degrees-defects-128-v38.jsonl)
the same count fell from 18,299,904 to 3,947,520 bytes.
[Ontology](../bench/vldb/unified/adaptive/evidence/repaired-degrees-real-128-v38.jsonl)
fell from 17,723,519 to 15,996,739. This effect does
not generalize. The [skew](../bench/vldb/unified/adaptive/evidence/repaired-degrees-skew-128-v38.jsonl)
inference packet read 26 fewer file bytes but 1,135
more local bytes than aligned. These aggregate trials
use K = 128.

### Checks and reproduction

The [Rust exhaustive test](../bench/vldb/unified/adaptive/matrix/position/tests/recovery.rs)
enumerates all 65,535 nonempty subsets of a 4 × 4
matrix. It remaps used labels, checks the residual of
each of the 2n phases against the distinct actual pair
set, verifies the exact byte minimum and round-trips
the winning corrected form even on tiny graphs where
the ordinary grammar would choose a dense bitmap.
Additional tests exercise byte boundaries through 256,
both nonuniform margins and invalid rechecksummed
supports. The [separate Python oracle](../bench/vldb/unified/adaptive/repair_check.py)
expands the slots of each object to a bit mask. It
unions rotations for every slot in one subject interval
by doubling and adds the pair coverage masks in
bit-sliced binary. It checks the chosen byte cost and
support without using the difference sweep. It also
recovers cycle boundaries from record maxima and
compares each restored pair against raw input.

All 74 panel, 47 standalone Rust tests and 78 source
Python tests passed. The two Rust suites overlap.
Standalone structural checking initially found a cycle
between shape selection and the support writer through
a common width function. Width now belongs to the
shared bit-mask layer beneath both. A Python run that
had loaded the newly expanded fixture list before the
matching test split was interrupted while formatting a
large difference. The corrected equal-degree tests name
their three controls. The irregular fixture has its own
multiplicity check. Standalone deslop, Clippy and
repository deslop passed. No changes were made to the
default production path.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel39"
for tag in toy defects real skew thin braid cube wide
do
    packet=("$tag")
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    caps=(128)
    case "$tag" in toy|defects|real|skew) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/repair-$tag-$k-v38.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel39" --repaired --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
    if [ "${#caps[@]}" = 2 ]; then
        name="$new/repaired-degrees-$tag-128-v38.jsonl"
        nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel39" --repaired --cap 128 --cases "${packet[@]}"
        python3 -B "$d/degree_panel.py" "$name" --replay
    fi
done
```

## Revision 39. Can the values of one occurrence column define the whole relation?

The small savings on the two training graphs in revision 38
came from asking whether the two sorted sets and their
degrees almost determine a matching. Yet many labels in a
strip occur **once**. Sending those values in increasing
order and then transmitting the order of their occurrences
can be wasteful. This experiment gives exactly one of the
two columns the option to carry those occurrences in the
order of the other endpoint. Its alphabet, permutation and
local incidence planes become *derived state*. The expensive
case is a query opening many short strips for very few rows.

```text
Before, revision 38
  SPO windows → rank cuts → predicate
                              ├── two sorted label sets
                              └── matrix of their local ranks

After, revision 39
  same windows, predicates and cuts
    ├── retained revision 38 layout
    └── either S or O in the run order of its peer
           ├── file   sorted peer IDs, run boundaries if needed,
           │          actual endpoint displacement at each slot
           └── open   order slot indices by (displacement, slot)
                         ├── compact one representative per value
                         └── scatter dense ranks → query planes
  both paths → common stripe, transpose, merge and count operators
```

[HDT BitmapTriples](https://www.rdfhdt.org/hdt-binary-format/)
already uses a sequence of IDs and end markers for adjacency.
[O'Neil and Quass](https://courses.cs.duke.edu/spring03/cps216/papers/oneil-quass-1997.pdf#page=4)
describe the projection of a value per row and a bit-sliced
view of those values. [BtrBlocks](https://www.cs.cit.tum.de/fileadmin/w00cfj/dis/papers/btrblocks.pdf#page=2)
adapts the encoding of a block, including dictionary and
frame-of-reference compression. Building a query index
on demand is also established. For example, [stochastic
database cracking](https://arxiv.org/abs/1203.0055)
studies adaptive changes retained across queries.
This experiment asks a narrower question. Given either
orientation, one local matrix budget and the *actual*
ID span on each axis, which endpoint, if any, should own
a slot sequence from which both its sorted label set and
all incidence access paths can be recovered? The proof
and trials below concern that decision. The file is
immutable. There is no cross-query learning here.

### Choice and representation

The [source](../bench/vldb/unified/adaptive/matrix/position/authority.rs)
is opt-in as `occurrencesK`, with K in rows. Assume a
nonempty predicate part of n ≤ 256 edges with distinct
endpoint counts dⱼ and global-ID spans Xⱼ, for j = 0 (S)
or 1 (O). Let w(t) be the bit length of t including
w(0) = 0. Let L = ⌈n/8⌉ and uⱼ be 1 if the nonzero
degrees along j differ and 0 otherwise. Let B be the
revision 38 minimum matrix size after the tag. Set

```text
Wⱼ = 8⌈dⱼ w(Xⱼ − (dⱼ−1)) / 64⌉
Zⱼ = 8⌈ n w(Xⱼ)          / 64⌉

L₀ = min( W₀ + W₁ + B, Z₀ + W₁ + L u₁, Z₁ + W₀ + L u₀ ).
```

W is the packed sorted gap column, Z the price of
encoding *every* ID occurrence relative to the minimum.
Omit a Z alternative when its span is zero. Break ties
in displayed order. The minimum is exact within these
three choices because each pays the same two 13-byte
axis headers, matrix tag, predicate and count. Each part
can decide independently under a fixed strip schedule.
This does not optimize the cuts, global term numbering or
CPU time. Parts larger than 256 retain the anchor fallback.
The per-edge values may repeat. All repetitions are paid
in the payload. The edge is represented once, with no
second copy of a sorted alphabet for the occurrence side.

The new [axis reader](../bench/vldb/unified/adaptive/packed/axis.rs)
interprets the high bit of the width as the occurrence
flag, stores n in the count field and uses width 1 through
64 in the low seven bits. The tag of the matrix is
12 + major + 2uₘₐⱼₒᵣ, major = 1−j. If uₘₐⱼₒᵣ = 1, the
only transmitted matrix body is the little-endian L-byte
mask marking final positions of runs. Otherwise each of
the dₘₐⱼₒᵣ labels owns n/dₘₐⱼₒᵣ positions. Both axes
cannot set the flag. The archive retains the revision 38
envelope. Earlier readers reject a flagged width. The
new reader accepts old images.

**Reconstruction.** For each increasing peer ID,
concatenating the strictly increasing opposite IDs
specifies precisely its edge set. The mask or common
degree partitions the slots uniquely. Ordering slot
indices by (packed value, index) puts equal IDs together.
Every change of value starts a new rank. Save the first
index of that run and scatter the rank back to all original
slots. Compacting the first indices into the order vector
is safe since the number of runs never exceeds the number
of consumed indices. Representatives map ranks back to IDs
by rereading their original slot. Rank bit planes obtained
from the scatter therefore give exactly the original local
matrix in the selected orientation. Duplicate targets in a
run are invalid. The reader also checks coverage, mask
padding, span arithmetic and the direction tag. A monotone
renaming preserves every subsequent local comparison, so
the existing merge yields all six global orders. For equal
scan schedules the file bytes read can only decrease.
An unchanged directory and candidate set imply equal
numbers of seeks and equal pending row counts, independent
of the extra CPU and local traffic.

### What is generated and charged

Per occurrence part, assigning slots by degree prefix
sums fits in O(n) work once the local pairs are present.
Computing the ordinary alternative still runs the revision
38 selector. Each open sorts n one-byte indices using the
packed column, with O(n log n) comparisons, and forms the
planes in O(n w(dⱼ−1)) bit operations. With sorted ranks,
lower bound on the distinct values costs O(log dⱼ) probes
and indexing a representative needs one slot lookup and
at most two packed words. The other axis and the existing
plane queries follow revision 37. A forward scan can thus
pay for reverse navigation even if the query never asks
for it. Repeated cold opens pay the sorting cost again.

The diagnostic meters separately include the following.

* Each open adds n sorted positions and 3n + dⱼ buffered
  items, covering the order, rank scatter, incidence slots
  and dⱼ representatives. The serialized IDs stay packed.
  Sorting and compacting charge one width byte plus 8 or
  16 packed bytes on every value lookup, even repeated
  comparisons. `rank_reads` reports these logical accesses.
* During one open the additional navigation bytes are bounded
  by the sum of dⱼ + L w(dⱼ−1) over its occurrence parts
  plus twice the largest n among them. The sum is the
  representative arrays and rank planes. The last term
  covers the slot order and temporary ranks. This
  `peak_rank_bytes` model is leaf-local. It excludes
  object headers, allocator rounding, stack, the on-disk
  marker, external queues and retention of separate opened
  leaves. It is not a process RSS or cache-miss estimate.
* Queries pay for subsequent accesses via representatives
  separately. A full ordered sweep of a generated axis
  charges a 13-byte header plus a representative byte,
  width byte and one or two packed words per ID. Archive
  diagnostics use the metered restore path. The original
  in-memory `Index::open` interface has no work argument.

### Paired controls

The [archive packet](../bench/vldb/unified/adaptive/axis_panel.py)
uses source `89b7d5109b2bb34cba20be91e0c0dc34befec650`
and the same raw input for revision 38 local (`repaired`),
its strict endpoint placement (`fixstrict`), and the new
local occurrence choice. These are complete numeric
archive sizes including navigation. Add the same 219,531
dictionary bytes to each ontology arm and 155,204 to
each citations arm. The synthetic controls have no term
dictionary. Both real graphs are training inputs.

| Input | K | Local | Strict | Occurrences | Generated slots | Packed bytes read for ranks per complete pass |
|---|---:|---:|---:|---:|---:|---:|
| [Ontology](../bench/vldb/unified/adaptive/evidence/occurrence-real-128-v39.jsonl) | 128 | 295,124 | 254,440 | 243,672 | 71,496 | 11,204,258 |
| [Citations](../bench/vldb/unified/adaptive/evidence/occurrence-real-128-v39.jsonl) | 128 | 1,152,291 | 1,003,326 | 983,538 | 351,783 | 54,278,971 |
| [Skew](../bench/vldb/unified/adaptive/evidence/occurrence-skew-128-v39.jsonl) | 128 | 4,751,514 | 4,355,680 | 4,283,549 | 763,471 | 106,476,509 |
| [Wide](../bench/vldb/unified/adaptive/evidence/occurrence-wide-128-v39.jsonl) | 128 | 9,265,074 | 8,679,903 | 8,640,090 | 1,000,000 | 245,835,252 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/occurrence-real-256-v39.jsonl) | 256 | 271,944 | 223,133 | 211,757 | 71,494 | 12,812,734 |
| [Citations](../bench/vldb/unified/adaptive/evidence/occurrence-real-256-v39.jsonl) | 256 | 979,787 | 801,789 | 814,938 | 350,503 | 61,408,229 |
| [Skew](../bench/vldb/unified/adaptive/evidence/occurrence-skew-256-v39.jsonl) | 256 | 3,780,316 | 3,252,714 | 3,230,255 | 794,687 | 124,853,131 |
| [Wide](../bench/vldb/unified/adaptive/evidence/occurrence-wide-256-v39.jsonl) | 256 | 8,984,106 | 8,198,114 | 8,234,140 | 1,000,000 | 283,192,964 |

At K = 128 eight more controls activated zero occurrence
columns. [Cycle, switch and shuffle](../bench/vldb/unified/adaptive/evidence/occurrence-toy-128-v39.jsonl)
remained at 64,036, 65,060 and 112,676 bytes.
[Sweep and parallel](../bench/vldb/unified/adaptive/evidence/occurrence-defects-128-v39.jsonl)
remained at 81,460 and 80,932 bytes. So did
[thin](../bench/vldb/unified/adaptive/evidence/occurrence-thin-128-v39.jsonl)
at 800,164, [braid](../bench/vldb/unified/adaptive/evidence/occurrence-braid-128-v39.jsonl)
at 1,989,284 and [cube](../bench/vldb/unified/adaptive/evidence/occurrence-cube-128-v39.jsonl)
at 2,407,324. The upper bound on scratch plus retained
rank bytes per activated leaf reached 496 bytes at K = 128
and 1,024 at K = 256.

All 48 builds, 288 fresh full scans and 5,760 prefix
events matched independent reconstruction, raw order
digests and the query oracle. Of 1,920 requests to the
occurrence arm, 954 transferred fewer file bytes than
the local control and 966 tied. Every seek count and peak
pending-row count tied. Exactly those 954 requests with
file savings paid for additional rank generation. In
total the arm transferred 31,622,856 file bytes and
performed 273,492,542 logical packed bytes of rank work.
Strict placement transferred fewer bytes (30,967,050),
at 23,829 seeks against 20,668 for each local arm.

The extra work matters. On wide at K = 256 the six fresh
scans took 1,456.12 ms in total against 712.73 ms for
the local control. Strict placement produced a smaller
file there and on citations at that cap. On skew at
K = 128 the scan totals were 1,740.97 and 1,253.94 ms,
and the builds took 177.00 and 172.66 ms respectively.
These are single-pass shared-host diagnostics. There
is no isolated cold-cache or throughput inference.

The endpoint-count packet adds 27 independent builds and
135 fresh query processes. All 720 answers matched raw
counts. The 144 row controls decoded 59,324,496 triples.
The 576 direct answers decoded zero complete triples,
yet eagerly preparing each leaf for all directions made
local read costs worse. In [the wide inference
packet](../bench/vldb/unified/adaptive/evidence/occurrence-degrees-wide-128-v39.jsonl)
96,319,338 local read bytes rose to 1,784,870,666 even
as file reads fell from 64,875,782 to 60,500,550.
Strict placement read 31,964,906 file and 69,773,956
local bytes in that packet. In [the real
packet](../bench/vldb/unified/adaptive/evidence/occurrence-degrees-real-128-v39.jsonl),
ontology's 15,996,739 local bytes rose to 120,684,667
and citations' 60,104,505 to 417,199,941. In
[skew](../bench/vldb/unified/adaptive/evidence/occurrence-degrees-skew-128-v39.jsonl),
51,258,761 rose to 564,327,012. This falsifies the
assumption that keeping a count operator over incidence
planes preserves low local traffic when the planes have
to be generated on every open.

### Verification and reproduction

The [independent verifier](../bench/vldb/unified/adaptive/occurrence_check.py)
sorts the raw local edge set in either major order and
builds all candidate payloads at the selected price. It
checks every byte of the chosen direct columns and masks,
the existing matrix oracle for the rest, and generated
work counts. Additional tests use every width from 1 to
64, axes near the maximum ID, crossed words and damaged
records. The standalone structural audit initially
flagged the expanded root and the residual packing
module. The axis and its charges now share an interface
above the raw bit store. Clippy's return-type warning
was resolved by naming the recovered slot ranks. A
missing test import was fixed. Repository and standalone
deslop and standalone Clippy passed, as did 76 panel and
50 standalone Rust tests (overlapping), plus 83 Python
tests at the source pin.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel40"
for tag in real skew wide toy defects thin braid cube
do
    packet=("$tag")
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/occurrence-$tag-$k-v39.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel40" --occurrences --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
    case "$tag" in thin|braid|cube) continue;; esac
    name="$new/occurrence-degrees-$tag-128-v39.jsonl"
    nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel40" --occurrences --cap 128 --cases "${packet[@]}"
    python3 -B "$d/degree_panel.py" "$name" --replay
done
```

## Revision 40. When moving labels changes who stores the edge

Revision 39 had two different winners at K = 256. Local
occurrences beat shared axes on ontology and skew. The
earlier shared axes beat local occurrences on citations
and wide. Combining those two choices creates a new
dependency. Moving an alphabet out of a leaf can make
the leaf switch which endpoint stores the occurrence
sequence, activate it or drop it entirely.

```text
Before
    fixed ordinary matrix → offer gap words → choose shared pages
    local occurrence plan → emit independent leaf

After
    one ranked relation and one matrix fit
                ├── best with both global axes
                ├── best with S replaced by ranks
                └── best with O replaced by ranks
        two net credits → disjoint interval optimization
                                ├── emit selected endpoint pages
                                └── emit one winning body per strip
    read → delayed page and query translation → restored local matrix
```

[Kimura, Narasayya and Syamala](https://www.vldb.org/pvldb/vol4/p657-kimura.pdf)
study compression in physical database design.
[Glas, §4.2.6](https://homepages.cwi.nl/~boncz/msc/2023-ThomasGlas.pdf#page=50)
describes dictionary sharing across two columns with
overlapping values. Costing compression and sharing
endpoint data are established ideas. The specific
question here is whether optimizing a run orientation
together with the placement of labels can preserve a
*per-request* bound when the representation of the
underlying incidence changes. The experiment keeps one
incidence stream and the page format from revision 35.

### Decision and proof

Write F(X₀,X₁) for the revision 39 minimum L₀ at the two
observed ID spans. The [builder](../bench/vldb/unified/adaptive/streamed/projection.rs)
fits B once per eligible strip. Under the order-preserving
bijection that replaces one endpoint j by its local ranks,
exactly that span becomes dⱼ−1. The local rank pairs,
degree boundaries, best rotation, support and ordinary
cost B remain invariant. Evaluate the same three-way
minimum with the new span. The credit available to pay
for the external page is

```text
Dⱼ = F(X₀,X₁) − F(X with Xⱼ = dⱼ−1).
```

Each candidate remains equal or gets cheaper after the
renaming. Hence Dⱼ ≥ 0. In particular an axis with dⱼ = 1
has zero credit. Once the page choice is known, replace
only the chosen label vector in place and emit the
winning body. The bijection preserves strictness and
across-run equality, including when the chosen carrier
is the projected side itself. No second ranked relation
or set of physical candidate files is needed.

**Why the gap charge fails.** Let A be the better of
the ordinary body and the alternative carrying the
opposite endpoint, including the other axis charge but
excluding Wⱼ. Both keep the same price A after projection.
Let T and T′ be the two prices of carrying j itself,
including the opposite labels and marker lane. Thus

```text
Dⱼ = min(A+Wⱼ, T) − min(A, T′).
```

This can be **smaller** than Wⱼ. For i in [0,128) use
subjects 65,537i and objects 73i mod 128 with one
predicate. A single owner page costs 300 bytes. The
old credit is 368 but D₀ is only 262. The new policy
rejects the change that would add 38 bytes. On 97
subjects 65,537i with objects 73i mod 19 the winning
carrier flips from S to O after projecting S.

It can also be **larger**. For i in [0,97) use subjects
i and objects 65,537(73i mod 19). The ordinary assignment
wins locally. Projecting O replaces a 65-byte rank
matrix by 64 bytes of packed five-bit occurrences.
D₁ = 57 versus W₁ = 56. This direction of error is
limited. Put b = w(dⱼ−1). Ordinary B is at most the
price of the peer runs and Lb rank planes. Thus

```text
Dⱼ − Wⱼ ≤ max(0, A − T′) ≤ max(0, Lb − 8⌈nb / 64⌉).
```

For b in [1,7] this upper bound is at most b−1 since
Lb − nb/8 < b. For b = 8 it vanishes by equality.
For n divisible by 8 it vanishes for every b. These
[small counterexamples](../bench/vldb/unified/adaptive/test_joint.py)
motivate recomputing both offers even if the original
leaf used an ordinary matrix.

**Joint optimum within the page family.** As in
revision 35, consider disjoint intervals of up to 64
siblings with one predicate per strip. A page P for
one such interval and side j costs its full framed
length. Its net saving is Σ Dᵢⱼ − P. The three policies
are `occurlate` with no extra constraint,
`occurstrict` requiring P ≤ min Dᵢⱼ and
`occurpriced` requiring P + 64 ≤ min Dᵢⱼ.
The dynamic program either skips strip i or chooses
an admitted interval starting there and adds its saving
to the best suffix after it. These alternatives cover
every feasible first choice. The rest has no effect
on F for any earlier strip. Backward induction proves
the optimum for the specified grammar and fixed tree.

A strict or priced page can be charged to the first
baseline read of any member. That member saves Dᵢⱼ
bytes even with the change of matrix, or saves its
entire leaf if rejected by exact page membership.
The delayed cursor preserves the same pending keys
and early stops. Subsequent member reads only help.
This gives the same pointwise file guarantee as in
revision 35 at the specified call price. There is no
logical CPU, local-read or heap guarantee. In particular,
switching from a short to a wide packed column may
increase the cost of sorting at open time.

The [pending group](../bench/vldb/unified/adaptive/paged/build/group.rs)
retains up to 64 strips. For one prepared strip with
n ≤ 256 it holds 8n bytes of rank pairs, two u64 label
sets and two degree prefix vectors of dⱼ+1 machine
words each, plus scalar plans, capacity slack and
headers. It releases the source triples of that strip.
The fit runs once and the additional price evaluations
scan degree partitions in O(n) time. Each offer then
takes O(1). The parent uses O(h²) page candidates and
O(h) decisions for h ≤ 64. The previous rank cuts,
external page assembly and merge costs still apply.
Mixed predicates keep their local bodies. Larger pure
strips retain the anchor fallback and previous gap price.
No new scratch files or global sorts are required.

### Structural comparisons

The source pin is `02f1c6833e0859c9f6b4f075ffd901262d8a9d8c`.
Six layouts share each input and cap. Local matrices and
the old strict sharing policy are the previous controls.
The local occurrence choice is the reference for the
three new policies. The complete archive includes page
navigation and framing. For total storage add the same
219,531 bytes on ontology and 155,204 on citations for
terms. The other graphs have numeric IDs only.

| Input | K | Old strict | Local occurrences | Joint unrestricted | Joint strict | Joint at 64 |
|---|---:|---:|---:|---:|---:|---:|
| [Ontology](../bench/vldb/unified/adaptive/evidence/joint-real-128-v40.jsonl) | 128 | 254,440 | 243,672 | 226,461 | 227,207 | 240,499 |
| [Citations](../bench/vldb/unified/adaptive/evidence/joint-real-128-v40.jsonl) | 128 | 1,003,326 | 983,538 | 890,213 | 908,172 | 983,538 |
| [Skew](../bench/vldb/unified/adaptive/evidence/joint-skew-128-v40.jsonl) | 128 | 4,355,680 | 4,283,549 | 4,020,198 | 4,044,081 | 4,269,622 |
| [Wide](../bench/vldb/unified/adaptive/evidence/joint-wide-128-v40.jsonl) | 128 | 8,679,903 | 8,640,090 | 8,515,622 | 8,606,079 | 8,640,090 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/joint-real-256-v40.jsonl) | 256 | 223,133 | 211,757 | 191,691 | 191,778 | 196,092 |
| [Citations](../bench/vldb/unified/adaptive/evidence/joint-real-256-v40.jsonl) | 256 | 801,789 | 814,938 | 717,335 | 725,337 | 759,445 |
| [Skew](../bench/vldb/unified/adaptive/evidence/joint-skew-256-v40.jsonl) | 256 | 3,252,714 | 3,230,255 | 2,925,841 | 2,937,008 | 2,937,419 |
| [Wide](../bench/vldb/unified/adaptive/evidence/joint-wide-256-v40.jsonl) | 256 | 8,198,114 | 8,234,140 | 8,093,839 | 8,139,435 | 8,234,140 |

At K = 128 the strict placement on ontology changed the
carrier for 9,416 slots and returned 3,328 slots to
ordinary matrices. Among 1,052 possible offers, 491
would overstate the actual credit using the gap charge.
On citations 115,200 slots switched sides and 22,400
ceased to need a generated rank, reducing the local
rank-generation work from 54,278,971 to 49,881,529
logical bytes. The old charge for the chosen pages would
have been 251,960 bytes. The measured reduction in the
leaf payloads was only 222,490 before page costs.
Neither cap changed the carrier on wide. The wide
test used a million generated slots and had the
highest rank-generation cost at both caps. The 64-byte
fee rejected every opportunity there.

At K = 128 the previous sizes of
[cycle, switch and shuffle](../bench/vldb/unified/adaptive/evidence/joint-toy-128-v40.jsonl),
[sweep and parallel](../bench/vldb/unified/adaptive/evidence/joint-defects-128-v40.jsonl),
[thin](../bench/vldb/unified/adaptive/evidence/joint-thin-128-v40.jsonl),
[braid](../bench/vldb/unified/adaptive/evidence/joint-braid-128-v40.jsonl)
and [cube](../bench/vldb/unified/adaptive/evidence/joint-cube-128-v40.jsonl)
were unchanged under the strict policy. None used
external pages or generated ranks.

Across 96 builds, 576 full scans and 11,520 prefix
events all answers, ordered digests and leaf prices
matched the independent oracles. The table sums 1,920
prefix requests per policy. Counts of changes use the
local occurrence layout as reference.

| Policy | File bytes | Seeks | Fewer bytes | More bytes | More seeks | More rank reads |
|---|---:|---:|---:|---:|---:|---:|
| Local | 31,622,856 | 20,668 | 0 | 0 | 0 | 0 |
| Unrestricted | 34,923,074 | 22,192 | 372 | 520 | 792 | 28 |
| Strict | 29,615,049 | 24,973 | 848 | 0 | 782 | 25 |
| At 64 | 31,346,977 | 21,471 | 264 | 0 | 227 | 3 |

The pointwise bound held, including on early sought
results. Strict raised the logical reads used to
generate ranks on 25 requests despite reducing them in
aggregate from 273,492,542 to 178,652,702. Full-scan
pending rows matched the underlying local layout.
In a shared-host diagnostic, the six scans of citations
at K = 128 took 712.84 ms under strict compared to
600.92 ms under local occurrences and 497.76 ms under
old strict. On skew at K = 256 the strict build took
222.11 ms compared to 156.39 ms for local occurrences.
No repeatability or speed claim follows from a single
capture.

The count panel adds 54 builds and 270 fresh count
processes. All 1,440 answers agreed with the raw input.
The 288 row controls decoded 118,648,992 triples.
The 1,152 direct answers decoded zero complete triples.
[On ontology and citations](../bench/vldb/unified/adaptive/evidence/joint-degrees-real-128-v40.jsonl)
the strict joint policy reduced inference file bytes
relative to both previous controls. Citations required
4,608,661 file bytes against 5,468,282 for standalone
occurrences and 5,109,238 for old strict. However
372,912,304 local logical bytes still exceeded old
strict's 59,155,458. [Skew](../bench/vldb/unified/adaptive/evidence/joint-degrees-skew-128-v40.jsonl)
saw 186,919,443 local bytes against 564,327,012 for
local occurrences and 49,187,845 for old strict.

[Wide](../bench/vldb/unified/adaptive/evidence/joint-degrees-wide-128-v40.jsonl)
shows why the underlying choice matters for aggregation.
The joint strict file was smaller than old strict, yet
its inference packet spent 59,069,571 file bytes and
82,934 seeks against 31,964,906 bytes and 55,596 seeks
for old strict. The old choice can infer a margin when
the chosen axis is injective. Keeping the occurrences
there preserves the expensive inverse construction.
Joint strict spent 1,783,558,634 local bytes against
69,773,956 for old strict. The peak queue was smaller
at 909,824 against 8,654,336 bytes. The bound against
the **local occurrence control** offers no general
bound against a different choice of lent axis.

### Verification and reproduction

The standalone Rust test independently rebuilds all
three coordinate systems on each of 511 nonempty
subsets of a 3 × 3 relation and additional strips through
256 rows. It compares serialized bytes, scores and every
logical order. A paged test covers both sides, mixed
predicates, the larger fallback, early stops, protracted
small-batch merges and all three policies.

The [Python verifier](../bench/vldb/unified/adaptive/joint_check.py)
recomputes each of the three prices using raw edges.
It independently checks page membership, each chosen
payload, both potential credits and the interval optimum.
The verifier retains a copy of the already checked
reference leaves in Python to restore the byte-identical
local archive and directory. That copy is outside the
Rust process. It is never read by construction or query
execution. The first smoke replay correctly rejected
the previous assumption that placement preserved matrix
identity. The new verifier checks the exact projected
payload and reconciles every activation, retirement
and change of carrier. The old identity test remains
for all fixed-matrix controls.

A first standalone structural audit rejected the cycle
between matrix construction and assignment selection,
and the extra file at the root. Selection now belongs
above the encoder, while coordinate preparation lives
with streaming ingestion. Standalone deslop and Clippy,
repository deslop, 77 panel tests, 51 standalone Rust
tests (overlapping) and 88 Python tests passed. This
is an isolated experimental format. The two real
graphs are training inputs and the large numeric tests
end at one million rows here.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel41"
for tag in real skew wide toy defects thin braid cube
do
    packet=("$tag")
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/joint-$tag-$k-v40.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel41" --joint --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
    case "$tag" in thin|braid|cube) continue;; esac
    name="$new/joint-degrees-$tag-128-v40.jsonl"
    nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel41" --joint --cap 128 --cases "${packet[@]}"
    python3 -B "$d/degree_panel.py" "$name" --replay
done
```

## Revision 41. Count directly from the stored occurrence order

The previous trial found a sharp regression. The operator
for a two-pattern count requested only endpoint degrees,
yet an occurrence leaf built a full inverse mapping on
every open. Even a predicate fragment unrelated to
either leg paid this cost. This trial changes the
reader and the count operator. The archive bytes and
the two-leg scheduler are held fixed.

```text
Before
  delayed page → open leaf → order every occurrence column
                                → distinct labels + rank planes
                                → read requested margins → count queue

After
  same page and leaf schedule
     ├── ordinary matrix → existing degree path
     └── occurrences → validate values and run boundaries once
                       ├── peer requested    count by run lengths
                       ├── other requested   merge after each descent
                       └── neither requested validate only
                             → ordered weighted endpoint queue
```

[RDF-3X](https://cs.uwaterloo.ca/~gweddell/cs848/papers/RDF-3X.pdf#page=7)
stores aggregated projections and uses merge processing.
[Barbay and Navarro](https://arxiv.org/abs/1108.4408)
relate monotone runs of permutations to adaptive sorting
and compression. Finding natural runs, merging with a
tournament and summing frequencies are established.
The narrow experiment concerns a physical invariant.
When one side owns endpoint occurrences in the order
of its peer, can the reader validate the immutable
column, produce either or both exact margins, and
avoid constructing *any* inverse navigation for this
operation? Repeated IDs and aliases make the multiset
semantics important.

### Invariant and algorithm

Consider a predicate fragment of n ≤ 256 edges. Let x
denote the sequence of n packed displacements from the
minimum carrier ID. It is partitioned by the m ordinary
peer labels in increasing order, with one nonempty
strictly increasing list per peer. Strictness follows
from distinct RDF triples. Equal values in different
lists are legal. Define

```text
r = 1 + |{ i in [1,n) where x[i] < x[i−1] }|.
```

Every descent must be a peer boundary, so 1 ≤ r ≤ m.
Splitting only there produces the fewest contiguous
nondecreasing pieces. Any legal partition must split at
every such descent and no other split is necessary.
An equality at a peer boundary stays inside the same
piece. In particular r does not count all distinct
labels, all edges, or even all adjacency lists.

The [reader](../bench/vldb/unified/adaptive/packed/margins.rs)
checks the usual framing, checksums, mask coverage,
within-list order, exact width, zero minimum displacement,
padding and maximum-ID arithmetic. It processes every
column, including an unselected one. When requested,
each peer ID receives the length of its adjacency
list. When the opposite side is requested it also
records the first slot and value of each nondecreasing
piece during that pass. Adjacent starts and the final
n give exclusive ends.

The [tournament](../bench/vldb/unified/adaptive/packed/margins/merge.rs)
uses r leaves at heap positions r through 2r−1.
Each active leaf remembers one displacement, a slot
and its exclusive end. Internal entries store just the
winning run number. Order live heads by (value, run
number) and use a separate sentinel for retired runs.
No term ID is reserved. The smallest unconsumed item
of each piece is its head. Therefore the root holds
the globally smallest value, with equal IDs broken
in physical order. Retire or refill the winner and
repair only its path to the root. Induction shows
that the output multiset contains each occurrence
exactly once. Coalescing consecutive equal IDs yields
the sorted opposite degrees. Summing on the merge
keys and multiplying the two exact masses per shared
endpoint gives the same bag count as revision 36.
When two legs request the same predicate and side
the resulting margin is produced once and charged
to both legs.

### Costs and counters

For displacement width b and T = 8⌈nb/64⌉, the validation
sweep charges 13 + T logical column bytes. Add the
matrix tag, an optional marker lane, and a peer label
sweep only if requested. Predicate and edge-count
headers cost 12 bytes per part in the direct reader.
The opposite side, if requested, reads the remaining
n−r slots once each. Each refill charges nine bytes
plus eight if its packed field crosses a word. The
first value of every piece was already captured.
The weighted endpoint outputs are retained and billed
by the same queue as before.

Let C be the total number of internal-node updates.
It equals r−1 plus the sum of the initial leaf depths
over all emitted occurrences, even on final retirements.
Let V count updates with two live competitors. These
are the only key comparisons in the tournament.
Charge an additional 10n + 4C + 16V logical bytes for
the winner key and root index, both child indices per
update and both cached keys per comparison. Include
these in local read bytes, regardless of actual cache
residency. The counters exclude scalar temporaries,
writes and hardware cache effects. The merge charges
n ordered items when r > 1 and zero when r = 1.
It charges n head insertions or replacements and 2r−1
tree entries as buffered items. It generates no rank
representatives, rank planes or reconstructed triples.

Time is O(n) for peer counts or validation alone,
O(n + n log r) for the opposite margin. The additional
heap storage for a live tournament is the allocated
capacity of its head vector times the size of one
head plus 4r bytes for the u16 tree, including the
unused slot at zero. On the test host heads are 16
bytes. It can need more scratch than the inverse
when r approaches n. The per-fragment maximum is
reported separately from the endpoint queue, the
loaded image, the output lists being assembled and
process RSS. These logical counts are not measurements
of disk sectors or cache misses.

### Results and limits

At source `e8c59c659d41341f932024cfd360cca8d26e4f59`,
114 builds and 342 fresh count processes tested 15
graphs at K = 128 and repeated both training graphs and
both million-row cases at K = 256. All 1,800 answers
matched the raw SPO oracle. The 600 materializing
controls decoded 230,908,224 triples. The 600 inverse-based
and 600 direct answers each decoded zero complete
triples. Both readers used identical file bytes, seeks,
page counts and leaves on each request. All 78
archives from earlier matching builds had the same
SHA-256 and input digest. The other 36 builds form a
separate controlled experiment below.

The table shows the joint strict policy, with the
columns for logical bytes and scratch reporting the
old inverse first, then the direct count. Logical
bytes include cached keys and tree accesses. Each row
sums one packet of either four or eight requests and
takes the peak scratch over those requests.

| Input | K | File bytes | Inverse slots avoided | Logical bytes before | Logical bytes after | Scratch B before | Scratch B after |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Ontology](../bench/vldb/unified/adaptive/evidence/natural-real-128-v41.jsonl) | 128 | 1,596,387 | 524,672 | 112,385,043 | 31,946,348 | 496 | 1,268 |
| Citations | 128 | 4,608,661 | 1,930,986 | 372,912,304 | 121,958,889 | 493 | 2,324 |
| [Skew](../bench/vldb/unified/adaptive/evidence/natural-skew-128-v41.jsonl) | 128 | 8,056,809 | 801,024 | 186,919,443 | 66,766,389 | 496 | 2,348 |
| [Wide IDs](../bench/vldb/unified/adaptive/evidence/natural-wide-128-v41.jsonl) | 128 | 59,069,571 | 7,000,576 | 1,783,558,634 | 417,505,173 | 496 | 628 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/natural-real-256-v41.jsonl) | 256 | 1,360,135 | 548,352 | 164,327,631 | 38,479,563 | 1,024 | 2,528 |
| Citations | 256 | 3,743,483 | 1,898,140 | 456,059,705 | 141,901,627 | 1,002 | 2,556 |
| [Skew](../bench/vldb/unified/adaptive/evidence/natural-skew-256-v41.jsonl) | 256 | 6,397,261 | 818,176 | 269,218,691 | 89,601,757 | 1,023 | 2,540 |
| [Wide IDs](../bench/vldb/unified/adaptive/evidence/natural-wide-256-v41.jsonl) | 256 | 57,092,200 | 7,001,344 | 2,045,015,492 | 483,505,811 | 1,024 | 1,256 |

Some costs remain high. Cached heads and tree lookups
account for 111,276,810 of 121,958,889 logical bytes
on citations at K = 128. The earlier strict matrix
layout (`fixstrict`) still spends fewer local bytes
there, 59,084,478 on this same reader. It spends
69,664,540 logical bytes on wide IDs at K = 128 and
reads 31,964,906 file bytes. It can infer certain
injective margins directly from its selected shared
axis. On [cycles and switches](../bench/vldb/unified/adaptive/evidence/natural-toy-128-v41.jsonl)
and [defect controls](../bench/vldb/unified/adaptive/evidence/natural-defects-128-v41.jsonl)
no occurrence parts activated. Small changes in
reported local bytes on those runs reflect the new
header walk. They give no evidence about merging.

The [controlled series](../bench/vldb/unified/adaptive/evidence/natural-runs-128-v41.jsonl)
has 256 strips per case. Within a strip 64 peers each
have degree two, and 128 unique carrier labels have
degree one. For parameter r and c = 64/r, peer i
owns labels at positions 2j and 2j+1, where
j = (i mod c)r + ⌊i/c⌋. The labels are spaced by
65,537. Every strip has r nondecreasing stretches.
At r = 1 the physical selector stays with an
ordinary representation. It contributes zero
occurrence events, and the table retains this case.
All rows use the local occurrence option and include
the four-request packet's 747,354 file bytes.

| r | Merged events | Active heads | Key comparisons | Peak scratch B | Local read B |
|---:|---:|---:|---:|---:|---:|
| 1 | 0 | 0 | 0 | 0 | 382,440 |
| 2 | 98,304 | 1,536 | 96,768 | 72 | 4,683,244 |
| 4 | 98,304 | 3,072 | 190,464 | 80 | 6,567,916 |
| 8 | 98,304 | 6,144 | 276,480 | 160 | 8,309,740 |
| 16 | 98,304 | 12,288 | 344,064 | 320 | 9,741,292 |
| 32 | 98,304 | 24,576 | 368,640 | 640 | 10,429,420 |

For r from two through 32, degree histograms, sizes,
input event counts and carrier cardinalities are all
fixed. Relative order alone changes the work. Local
logical reads more than double. The simple histogram
is insufficient to forecast this cost. All timings
are single shared-host diagnostics. No speedup or
transfer to held-out or billion-edge graphs follows.

### Verification and reproduction

The [independent checker](../bench/vldb/unified/adaptive/natural_check.py)
sorts raw events by value and run number once. It
builds static leaf masks. On the last occurrence of
each run it removes that run from the live mask. Two
live intersections at each updated ancestor predict
a key comparison, independently of the tournament
implementation. The checker also predicts the exact
packed words, crossing reads, initial and incremental
tree work, slots, comparison charges and a capacity
bound. The verifier's sorting is outside the measured
reader. The requested endpoint masks and page order
come from an independent archive walk.

Tests exhaust the nonempty subsets on a 3 × 3 graph
with both orientations, 0 and u64::MAX, non-power-of-two
trees and the last of 256 positions. They include
corrupt unrequested data. The first standalone deslop
check objected to exposing separate raw columns.
The paired reader now owns the validation and runs.
Standalone deslop and Clippy, repository deslop, 81
Rust panel tests, 54 overlapping standalone tests and
92 Python tests passed. Rust uses the standard library.
The direct path here is specific to two-leg degree
counts over unfragmented pages. It does not supply
an ordered scan, a general join plan or a production
reader.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel42"
for tag in real skew wide runs toy defects
do
    packet=("$tag")
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    if [ "$tag" = runs ]; then packet=(runs1 runs2 runs4 runs8 runs16 runs32); fi
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/natural-$tag-$k-v41.jsonl"
        nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel42" --natural --cap "$k" --cases "${packet[@]}"
        python3 -B "$d/degree_panel.py" "$name" --replay
    done
done
```

## Revision 42. Ordered scans and continuations on one occurrence column

Revision 41 produced counts without first constructing an
inverse. Scans still reconstructed a permutation, dense
representatives and rank planes on every leaf open, even
on a one-row seek. This trial holds the bytes and the outer
scheduler fixed and changes how an opened leaf serves an
ordered request. The reader is opt-in, including on every
reopen of a suspended leaf.

```text
Before
  global key frontier → page ID translation → read the leaf
    → recover ranks and occurrence planes → per-axis stripes
    → merge predicates → translate and queue

After
  same frontier, translation and file reads
    → validate the whole leaf
       ├── ordinary labels → matrix stripes with one suffix cut
       └── occurrence column → one interval per matching stretch
            ├── peer first    → concatenate
            └── carrier first → tournament of active intervals
    → merge predicates → same translation and queue
```

[Arroyuelo et al.](https://cs.uwaterloo.ca/~ajsaling/papers/tcs11.pdf)
use decompositions into monotone chains to obtain adaptive
two-dimensional range searching. [Barbay and Navarro](https://barbay.cl/Publications/2013-TCS-OnCompressingPermutationsAndAdaptiveSorting-BarbayNavarro.pdf#page=5)
encode permutations using ascending runs. The geometry,
ascending run decomposition and merge primitives are
established. Here the stored orientation is fixed and may
have repeated endpoint IDs. The practical question is
whether a single validating sweep can recover the intervals
of one **requested ordered suffix** on that orientation
and serve all six orders without any inverse ranks.
The linear validation pass rules out claiming sublinear
search inside a leaf.

### One interval per stretch

Let a predicate part be ordered by peer ID u and then
carrier displacement v. In revision 41's maximal
nondecreasing stretches of v, both u and v are
nondecreasing. Distinctness excludes equal pairs.
Every triple order restricted to this predicate is
therefore strictly increasing inside each stretch.
A prefix and a half-open interval on its next field
form one lexicographic interval. Its intersection
with a strict continuation after the last consumed
key is also an interval. The preimage under a strictly
increasing map is an interval, possibly empty. Thus
every surviving stretch needs only a first and final
slot. Equality across a list boundary stays inside
the stretch.

[The ordered reader](../bench/vldb/unified/adaptive/query/scan/ordered.rs)
deletes the predicate p from the comparison with a
previous key. Write (x,y) for the remaining coordinates
in requested order and (a,b) for the previous endpoint
coordinates. With p₀ the previous predicate, the exact
lower test is

| Predicate position | p < p₀ | p = p₀ | p > p₀ |
|---|---|---|---|
| First | reject | (x,y) > (a,b) | accept |
| Middle | x > a | (x,y) > (a,b) | x ≥ a |
| Last | (x,y) > (a,b) | (x,y) > (a,b) | (x,y) ≥ (a,b) |

In particular, a tie on the first endpoint can become
legal or illegal with the middle predicate. An ordinary
matrix seeks the first admissible stripe and applies the
second-coordinate cut only to the equal first stripe.
[An occurrence column](../bench/vldb/unified/adaptive/packed/margins/select.rs)
translates a peer lower bound by lower_bound in its sorted
labels and a carrier lower bound by subtracting the base
with saturation at zero. Equality to x means membership
in the interval between the translated lower bounds of
x and x+1. This handles absent values exactly. The endpoint
past u64::MAX is represented separately. It is never
encoded by an RDF ID.

The sweep validates all events, even if no predicate or
slot can match. It retains, for each surviving interval,
one peer rank and displacement, its position and its
exclusive end. It marks selected list ends in an n-bit
byte-rounded mask. Inside each surviving interval the next
slot advances the peer rank by the current end bit. In
peer order the intervals concatenate. In carrier order
the tournament of revision 41 compares by displacement
and then interval number. Equal displacements in two
different intervals have increasing peer ranks in physical
order. The tie rule therefore preserves the required order.

After consuming the complete unfragmented leaf and
checking its count, checksum and last byte, the reader
exposes streams to the ordinary predicate merge. A heap
is needed when an unfixed coordinate precedes p and more
than one part participates. Otherwise the ascending
predicates concatenate. The existing page translation
is increasing, and the frontier resumes using the last
**local** key. Induction over leaf visits, merge steps
and resumptions proves identical output and pending-row
limits, including when a consumer stops early. A bad later
part cannot expose any earlier row of that same leaf.

### Meter and bounds

For one occurrence part write n for the physical slots,
r for their ascending stretches, m for matching slots and
h for nonempty intervals. Then h ≤ min(m,r). The sweep
costs O(n) plus the bound translations. Concatenation
takes O(m) time, the opposite merge O(m + m log h)
if h > 0. On a drained request there are m−h packed
refills and h initial heads. As in revision 41, the
tournament is stored at heap positions 1…2h−1. Even
the single-head reverse case charges its array.
A scan orders m transient slots only when a reverse
merge has at least two surviving intervals. The buffered
count is m plus 2h−1 if a tournament exists. Early stops
charge exactly the heads already created or refilled,
even if the last refill is never used.

Column reads include the unselected validation sweep
and every refill. With z emitted or prefetched events,
v reverse events, f refills, C internal updates and V
two-live comparisons, the extra cached read charge is

```text
9z + 2v + f + 4C + 16V.
```

This counts the winning displacement and peer code,
the reverse root indices, one cached end byte per
refill, child indices and competing displacements. Peer
label probes and eight bytes per decoded predicate
are additional. The direct walk also charges 12 bytes
per visited part for its predicate and count. As with
earlier readers the counter excludes register state,
writes and validation of ordinary matrix bodies already
billed as file traffic. It does not measure cache misses.

A live direct cursor allocates 16 bytes per capacity
slot of its head vector, 4h tree bytes if reversed and
⌈n/8⌉ mask bytes. No mask or heads are allocated for a
part with zero matches. The meter reports the maximum
sum of these capacities for one open leaf, the maximum
capacities of the two part arrays and flags, the stream
and predicate heap capacities, and a per-leaf bound on
their simultaneous sum. The latter may overestimate
overlap when a stream drains while others are opening.
These amounts exclude the image, ordinary matrix and
label payloads, stack, allocator overhead, and the outer
queue. Outer queue bytes and process RSS are separate.
The old scratch meter includes representatives,
rank planes and transient sorting slots. Compare that
instrument with the new head and mask capacity, without
attributing the whole leaf to either scratch component.

### Paired results and regressions

The reader and driver were frozen at
`f1b9aeaeae26ad7ca96bb18527fb91a6237ee50b`.
All 114 archives and input digests reproduced their
revision 40 controls or revision 41 run fixtures.
The old and new processes ran against the **same**
file in fixed order, with the checksum verified again
after both sets of probes. All 684 paired full scans
and 13,680 paired probes matched raw sorted answers
and physical plans. Each reader decoded 193,497,912
full-scan triples. Rows are still emitted and paid for.
The outer queue and physical traffic do not improve.

Partitioning by whether the opened leaves include
an occurrence column isolates the header cost from
the inverse cost. Each row gives the total bytes for
one reader on that request class. The file column
is identical for both readers.

| Operation | Occurrences opened | Pairs | File B | Local B before | Local B after | More local reads |
|---|---|---:|---:|---:|---:|---:|
| Scan | Yes | 312 | 640,697,046 | 34,188,377,988 | 10,155,329,844 | 0 |
| Scan | No | 372 | 364,674,810 | 4,432,758,744 | 4,444,880,376 | 372 |
| Probe | Yes | 6,084 | 101,860,208 | 975,222,466 | 41,205,342 | 0 |
| Probe | No | 7,596 | 71,518,972 | 12,636,117 | 12,796,313 | 1,869 |

Every full scan without occurrences spent exactly
12 more local bytes per opened part, from the new
header walk. A selective query also changes how
predicate search is charged. Each of the 6,396
requests that touched an occurrence column used
fewer logical bytes than its own inverse control
on this packet. The direct scans avoided 103,221,744
generated rank slots. They made 230,033,298 cached
comparisons and decoded 51,610,872 occurrence events
in each direction. The probes validated 4,783,864
slots and selected 260,623. Of those they consumed
231,446 after early stops. Single-pass timings in
the packet summed to 27.10 s before and 16.25 s
after for scans that opened occurrences. Among
such probes 128 individual captures were slower
with the new reader. Fixed order and shared-host
contention preclude a speed claim.

The following table compares six scans of each
strict joint archive, and all 120 probes on it.
For the fourth numeric column, the older strict
layout (`fixstrict`) uses the same new reader. This
is a different archive and its physical traffic
can differ. Scratch is the peak per leaf for the
old generated ranks and then the new masks, heads
and tournament. Other control structures remain
in the receipts.

| Input | K | Scan B before | Scan B after | Older strict scan B | Probe B before | Probe B after | Peak scratch B before → after |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Ontology](../bench/vldb/unified/adaptive/evidence/ordered-real-128-v42.jsonl) | 128 | 103,321,458 | 35,030,394 | 40,145,610 | 14,521,395 | 379,622 | 496 → 2,336 |
| Citations | 128 | 456,377,145 | 178,321,200 | 139,643,751 | 14,820,054 | 504,704 | 493 → 2,340 |
| [Skew](../bench/vldb/unified/adaptive/evidence/ordered-skew-128-v42.jsonl) | 128 | 852,325,230 | 365,624,334 | 333,125,622 | 9,013,058 | 584,971 | 496 → 2,364 |
| [Wide IDs](../bench/vldb/unified/adaptive/evidence/ordered-wide-128-v42.jsonl) | 128 | 2,060,936,304 | 532,770,240 | 246,821,136 | 30,668,176 | 1,647,996 | 496 → 760 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/ordered-real-256-v42.jsonl) | 256 | 140,416,986 | 39,573,540 | 51,355,452 | 26,662,135 | 1,026,246 | 1,024 → 4,648 |
| Citations | 256 | 552,869,205 | 198,883,656 | 187,740,306 | 23,600,968 | 527,940 | 1,002 → 2,588 |
| [Skew](../bench/vldb/unified/adaptive/evidence/ordered-skew-256-v42.jsonl) | 256 | 1,131,804,438 | 418,782,501 | 465,440,763 | 15,732,841 | 628,741 | 1,024 → 3,996 |
| [Wide IDs](../bench/vldb/unified/adaptive/evidence/ordered-wide-256-v42.jsonl) | 256 | 2,663,938,152 | 589,442,640 | 317,650,200 | 53,604,588 | 3,402,520 | 1,024 → 1,412 |

On skew the relative local cost changes sign between
the two leaf sizes. At both caps six of the strict
joint probes used more local bytes. Those six opened
only ordinary parts. On [the controlled run series](../bench/vldb/unified/adaptive/evidence/ordered-runs-128-v42.jsonl)
the local occurrence option at K = 128 and r from 2
to 32 spends 10,334,208 to 15,765,504 logical bytes
for the same 196,608 full-scan events. Peak cursor
scratch rises from 88 to 656 bytes. At r = 1 the
selector stays ordinary and local read bytes rise
from 6,930,432 to 6,948,864. All [cycle and switching](../bench/vldb/unified/adaptive/evidence/ordered-toy-128-v42.jsonl)
and [defect](../bench/vldb/unified/adaptive/evidence/ordered-defects-128-v42.jsonl)
controls are retained.

### Verification and reproduction

The [raw-edge verifier](../bench/vldb/unified/adaptive/ordered_check.py)
operates on each raw list when the corresponding
archive part has passed the separate encoding verifier.
It expands any shared ranks into global IDs for testing
the query predicate. It prices each surviving contiguous
interval at its original physical slot and field width.
It predicts exact interval counts, packed reads, cached
reads, live comparisons, tree updates and per-leaf
cursor capacities. The tournament prediction uses
revision 41's static sibling masks. For a seek, early
termination makes the complete matching schedule an
upper bound. The paired reader must still use the same
file bytes, calls, range plan on full scans, queue
peaks and answer digest on every attempt. The input
trace includes exact hits, deliberate misses, pairs,
single-value intervals and first matches after a bound.

The first standalone structural audit reported circular
dependencies between the lower-level column types and
the ordered reader. Parsing and planning now depend on
the column layer in one direction. Clippy also rejected
a large asymmetric stream enum. The merge now moves an
active cursor into the stream and keeps ordinary
matrices in their own array. Separate tests force
either orientation for every nonempty 3 × 3 relation
with encodable displacements. Mixed predicates, early
stops, empty ranges, skipped continuation keys, maximum
IDs, 256-slot parts, malformed late parts and suspended
projected pages are checked independently. Standalone
deslop, Clippy, repository deslop, 85 panel tests and
58 overlapping standalone Rust tests passed. The
Python suite passed 95 tests including retained replay.

This experiment supports ordered leaf visits in the
bounded page reader. The original inverse-based reader
remains available. The new path supplies no standalone
intersection, SPARQL execution or persistent random
access index. The raw-sort oracle and Python checker
are outside the timed query processes. Timings are
shared-host diagnostics. No cache flushing or repeated
latency campaign was performed.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel43"
for tag in wide skew real runs toy defects
do
    packet=("$tag")
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    if [ "$tag" = runs ]; then packet=(runs1 runs2 runs4 runs8 runs16 runs32); fi
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/ordered-$tag-$k-v42.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel43" --ordered --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
done
```

## Revision 43. Minimize reverse runs and the jumps between stored positions

The direct reader avoids reconstructing ranks but spends
most of its opposite-order work merging many short runs.
Are the run boundaries forced? The original source order
fixes the succession of the peer lists. In the opposite
direction the reader may process the selected values **of
each peer** in a different order before merging. The
distinct values of one peer do not impose a tie in
opposite order. Among equal carrier values the peer order
is still essential.

```text
Before
  validate → split the physical column at descents
           → clip stretches → reverse merge

After
  validate → clip each sorted peer list
           ├── one-pass cyclic rotation
           └── minimum-jump plan from adjacent lists
           → same reverse merge with skipped spans
  peer-first access stays on the previous reader
  all files, physical ownership and page scheduling unchanged
```

### Closest precedents and objective

A peer with its nonrepeating carrier labels is a block
of an ordered multiset partition. [Rhoades, Definition 2.1
and Lemma 3.1](https://arxiv.org/pdf/1605.04007#page=5)
already give a cyclic block arrangement minimizing the
major index, the sum of the descent positions. Reverse
the block order, complement the alphabet, apply that
construction, then reverse and complement the resulting
word. This is the greedy rule below. Even minimum
descent count follows from the older result. Prepend
more than n² singleton blocks carrying a new least
letter to the major-index problem. The right-to-left
construction on the original blocks is unchanged.
Every original descent receives the same added weight,
which dominates any difference in the earlier sum.
The extra prefix contributes no descent. Thus neither
the rotation nor its minimum run count is a novelty
claim.

[Bentley, Gibney and Thankachan](https://www.cs.ucf.edu/~sharma/papers/RLBWT_complexity.pdf#page=11)
also optimize the internal order of fixed tuples for
BWT compression. Their run criterion is equality of
adjacent symbols. Our metric counts decreases in a
sequence of ordered IDs and additionally prices the
nonconsecutive accesses needed to visit that sequence
in an existing, immutable byte layout. The latter
criterion matters even for words with identical descent
counts. The technical questions here concern the joint
optimum and its execution with no stored permutation.

Fix one reverse request after applying the prefix,
range and continuation. Empty lists disappear. Let
A₀,…,Aₘ₋₁ be the nonempty selected lists in peer order.
Each Aᵢ is a **contiguous** piece of its original
strictly increasing list by the interval property of
revision 42. A feasible word permutes values within
each Aᵢ arbitrarily and concatenates the results.

* A run starts at the first selected item or immediately
  after a strict descent. If there are no selected items
  there are zero runs.
* A jump is a transition **within a run** whose next
  selected ordinal differs from the current ordinal
  plus one. Ordinals here refer to the original
  concatenation of the selected sorted lists. A gap
  over filtered-out slots alone is charged separately.
  A new run has a head and needs no preceding jump.
* Minimize the pair (run count, jump count)
  lexicographically. File seeks, physical span lengths,
  tournament comparisons and wall time are separate
  objectives.

For instance the lists (1), (0,2), (3) can stay in
physical order with two runs and zero jumps. The
minimum-major-index rotation in the reversed system
gives (1), (2,0), (3), also two runs but two jumps.
With (2), (0,3), (1), the analogous cut saves a run.
The two examples have identical cardinalities, degree
sequences and alphabets.

### Greedy count and a factor-two bound

For a prefix retain the least possible final value z
among words with the fewest descents. Start with the
first sorted list. When appending A, emit the sorted
suffix of values ≥ z and then the sorted prefix < z.
If all values are at least z there is no additional
descent. The last value must then be max(A). Otherwise
at least one additional descent is necessary. With
one new descent, every value below z must be after
that descent and in increasing order. The least
possible last value is therefore max{v ∈ A | v < z},
attained by the cyclic cut. A prefix that had already
paid one extra descent could at best append all of
A with no descent, ending at max(A). It cannot lower
this minimum. This proves the invariant by induction.

Call a boundary bad if max(Aᵢ) > min(Aᵢ₊₁). Let R be
the number of runs in the selected, physically ordered
subsequence, and r the minimum. Every bad boundary
requires a descent somewhere in the word restricted
to those two neighboring lists. One descent belongs
to at most two such restrictions, so

```text
r ≤ R ≤ 2r−1      for a nonempty selection.
```

The four-edge example saving one run attains equality.
Repeated copies on successively larger disjoint
alphabets attain it at arbitrarily large r. R can
already be lower than revision 42's number of clipped
intervals, because inactive intervening rows may have
introduced descents.

### Joint optimum by disjoint intervals

Consider a maximal chain of t consecutive peers whose
lists have been permuted away from sorted order. It
contains at least t internal descents. Returning them
all to sorted order would contribute at most t+1 bad
boundaries, counting the two exterior neighbors.
The replacement has no jumps in any changed transition
because the exterior peers are sorted. On a tie in
descents, at least t originally bad boundaries no
longer descend because at least t descents are
internal. Each of those boundaries has to jump. Thus
an optimum retains only chains **strictly** improving
on their sorted replacements. Such a chain necessarily has
both exterior neighbors, all t+1 boundaries originally
bad, exactly one descent per internal peer and no
descent across any boundary. It saves exactly one
descent. Each of the t+1 repaired boundaries requires
a jump. A consecutive physical transition there would
go from the previous maximum to the next minimum,
which is descending. This reasoning includes arbitrary
noncyclic permutations.

Starting at a sorted left peer i with threshold
z = max(Aᵢ), advance through successive bad boundaries.
At the next peer j there are three possibilities.

1. If z ≤ min(Aⱼ), stop at j with that peer sorted.
2. If z > max(Aⱼ), the boundary cannot be repaired
   without a boundary descent. This start fails.
3. Otherwise cut Aⱼ at its first value ≥ z. Pass the
   immediately preceding value as the new z.

The greedy invariant proves that the propagated value
is the smallest possible final value after each forced
internal descent. If any arbitrary chain from i is
feasible then this procedure closes no later. Closing
earlier preserves the one saved descent, uses fewer
boundaries and never blocks a later chain. Each
interior cyclic cut consists of two consecutive
physical pieces. Thus there are no additional
within-list jumps. This attains the lower bound of
one jump per repaired boundary.

Write Jᵢ for the first feasible closing peer from i,
if any. A retained chain occupies the half-open interval
of boundaries [i,Jᵢ). Consecutive chains may share
a sorted endpoint peer. They cannot share a boundary.
The joint optimum therefore chooses disjoint intervals
to maximize their number and, secondarily, minimize
their total length. A suffix dynamic program compares
skipping i with gaining one repair at cost Jᵢ−i and
continuing at Jᵢ. It skips on exact ties.

The [solver](../bench/vldb/unified/adaptive/packed/margins/merge/planner.rs)
finds all Jᵢ in linear time without an independent
search from every start. At each physical slot x in
list i, store the earliest closing peer attainable
when passing its value into list i+1. Process lists
from right to left. The three cases above apply at
every slot. The third case uses the stored answer
at the predecessor slot of the next list and requires
the next boundary to be bad. A shared forward pointer
finds all predecessors of the increasing values of
list i. Each list is probed at most twice, once on
each side of a boundary. The answer at the final
slot of i supplies Jᵢ whenever its first boundary
is bad. A pivot byte at each slot lets the chosen
intervals be reconstructed without a second search.
The independent verifier instead tries starts in
forward order and retains complete paths.

### Executing a repair without moving rows

In virtual run order each run begins with at most
one sorted prefix of a split list, continues through
whole selected lists, and ends with at most one
sorted suffix of a split list. All physical slot
addresses within the run are increasing. Only the
transition after the opening prefix and the transition
before the closing suffix can skip other selected
slots. Two pairs of byte positions suffice for those
jumps. A head stores a 64-bit key, the current and
last slot, the peer rank and these two pairs. It
occupies 16 bytes on the test host. Slot 255 can be
a destination but can never have a successor.

A two-bit symbol at every physical position records
whether that position ends its peer and whether the
**next** position is selected. To advance, pass over
the positions before the jump destination, then seek
the next selected slot. Count the peer ends passed
to advance the owner rank. Every physical position
lies in at most two inclusive run spans. Within a
split list just those two runs may overlap. Between
two surviving peers at most one run crosses a gap
of filtered-out peers. The summed span is therefore
at most 2n for n stored edges, including filtered
positions. For a drained request, the number of
symbol reads equals that sum minus the number of
heads. The previous tournament remains correct.
Within one run both values and peer ranks are
nondecreasing. Two runs can share one split peer,
yet their value sets on that peer are disjoint,
so equal keys are still ordered by peer rank.

The greedy mode builds the next prefix while still
holding the previous run open for the suffix encountered
later on disk. Both are scalar pending heads. The
minimum-jump mode charges arrays for m selected peer
spans and m scores, each record three bytes, and n
bytes each for the closing peers and pivots. The
actual capacities are reported as peak table bytes.
Those arrays contribute 2m+2n buffered positions.
The slot-level comparisons, stored answer reads,
reconstruction probes and reloaded head values are
charged in the corresponding table or packed totals.
One additional symbol byte is charged per traversed
position. When a part has any jumps, the reader
charges four cached bytes per refill to test both
jump descriptors. These charges replace the earlier
one end-byte read per refill. No query-time table
is serialized. Under either variant a selected
reverse part costs O(n + k log(r+1)) time for k
returned events after validating n stored slots.
The optimum concerns the two discrete costs above.
It gives no upper bound against the earlier reader
on total logical reads.


### Matched controls and failures

The measurements use source
`adcff664b2ea69c9dd42ae082aab1015a6b3afe1` and panel
`f24cbadd54829fedb418c50c6bb5f20180ad4d7924e352d9bbcd09c4ab1023c2`.
The six layout arms, 128-row and 256-row limits and two
training graphs follow revision 42. The three new
32,768-row fixtures repeat the four-edge examples and
a two-interior-peer chain with two following singleton
peers. Multiplying values by 65,537 makes the column
nontrivial to encode. Each arm independently reconstructs
its input. All 114 shared archive and input hashes
matched the earlier controls. There were 132 builds,
792 orders and 15,840 selective requests. Each request
runs on the inverse-rank control, the direct clipped
reader, the greedy rotations and the minimum-jump plan.
All match on answer, physical file traffic and queue
bound. Aggregate interval counts include untouched
native-direction intervals. Planning counters refer
to the reverse directions only.

The six-order totals below use local occurrence
ownership for the three new fixtures and strict
shared-axis admission for the others. Numbers joined
by arrows follow direct, greedy and minimum-jump
order. For intervals the two new algorithms always
agree. The jump pair compares greedy and minimum.

| Input | K | Intervals before → after | Jumps | Local logical read bytes |
| --- | --: | --: | --: | --: |
| Split | 128 | 99,840 → 75,264 | 49,152 → 49,152 | 16,856,064 → 15,707,136 → 19,476,480 |
| Idle | 128 | 50,688 → 50,688 | 49,152 → 0 | 15,295,488 → 15,694,848 → 18,991,104 |
| Chain | 128 | 75,264 → 62,976 | 36,864 → 36,864 | 16,253,952 → 15,780,864 → 19,513,344 |
| Ontology | 128 | 119,484 → 115,254 | 16,704 → 9,081 | 35,030,394 → 35,231,253 → 41,399,430 |
| Citations | 128 | 725,832 → 690,357 | 125,583 → 75,396 | 178,321,200 → 179,266,872 → 209,061,759 |
| Skew | 128 | 1,609,470 → 1,549,767 | 204,987 → 125,496 | 365,624,334 → 366,846,384 → 425,100,669 |
| Wide | 128 | 1,235,406 → 1,235,406 | 0 → 0 | 532,770,240 → 532,770,240 → 640,957,230 |
| Ontology | 256 | 116,946 → 112,188 | 18,315 → 10,305 | 39,573,540 → 39,708,240 → 45,956,049 |
| Citations | 256 | 698,742 → 661,770 | 129,945 → 79,098 | 198,883,656 → 199,775,412 → 228,914,745 |
| Skew | 256 | 1,591,002 → 1,518,156 | 248,844 → 154,362 | 418,782,501 → 419,606,895 → 478,514,127 |
| Wide | 256 | 1,292,340 → 1,292,340 | 0 → 0 | 589,442,640 → 589,442,640 → 701,880,924 |

The split and chain fixtures admit fewer reverse runs
and fewer logical reads under the greedy rule. The
idle fixture pays for jumps with no run reduction.
The optimum removes all its jumps but still charges
2,598,144 packed setup bytes and 1,097,472 table bytes.
At K = 128 on citations, reducing jumps by 50,187
actually increases tournament comparisons from
4,766,934 to 4,771,482. On the wide input no jump
is required by either algorithm, yet the optimum
inspects an extra 97,194,852 packed setup bytes.
At the same limit on selective citations probes,
the local read totals are 504,704, 490,290 and
571,849. A benefit for one operation does not predict
a benefit for another.

The [paired replay](../bench/vldb/unified/adaptive/test_routes.py)
counts comparisons request by request. A request is
active here if at least one reverse selection is
nonempty. Of 792 full scans, 246 were active. Both
plans reduced intervals on 126. Greedy reduced
logical reads on 18 and increased them on 114. The
minimum-jump plan increased reads on all 246. Of
15,840 probes, 2,715 were active. Both plans reduced
intervals on 291. Greedy reduced reads on 188 and
increased them on 113. The minimum-jump plan reduced
reads on four and increased them on 2,711. The
largest auxiliary table used 2,048 bytes. Both new
readers increased peak cursor bytes on 159 orders
and 2,513 probes.

These are arithmetic summaries over the registered
requests.
The arms reuse datasets and cannot be treated as
independent observations. A jump counts discontinuity
of a selected slot sequence. It does not imply a file
seek. The query process prices logical cached and
packed reads, while timings are shared-host
diagnostics. Neither planner changes any production
setting or the default experimental reader.

### Verification and reproduction

The [independent verifier](../bench/vldb/unified/adaptive/route_check.py)
forms the selected peers from source edge pairs
instead of using the packed token stream. It searches
each potential start separately, uses prefix scores
and explicit paths, constructs full lists of slot
ordinals and checks both jump counts and charged
transitions. The earlier raw schedules still predict
the physical reader. As in revision 42, an early-stop
request can consume only part of the predicted walk.

For up to four lists over three letters, exhaustive
enumeration of arbitrary within-list permutations
matched both objectives on 2,800 structures. Of
these, 1,016 saved a run compared with the original
lists and 1,178 saved a jump compared with greedy
rotation. The Rust reader handles the 2,788 examples
with varying displacements. The other twelve use
constant columns. Another 700 random structures
were checked against a separate cyclic-cut recursion.
Repair chains through 127 interior peers use all
256 positions. The initial module audit flagged direct
access to head storage and jump flags. The merge now
publishes a finished head and returns its span and
jump count together. Standalone deslop, Clippy,
repository deslop, 87 Rust panel tests and 60
overlapping standalone tests passed. The Python
suite passed 99 tests with retained replay included.

The earlier replay relied on the preceding iteration's
scan, prefix and summary variables. The integrated
checker now holds them explicitly until the last
active reader consumes the reference. The first
standalone conformance build rejected unused route
arms. The leaf verifier now exercises every active
arm and keeps the extra checks outside the original
stored-reader work counter. The conformance program
and its 47 overlapping tests passed.

The receipt revision reads both plain and compressed
JSONL ledgers. Each compressed copy was expanded,
compared byte for byte and replayed against the plain
summary. The pinned measurement source reads plain
JSONL directly. Use `gzip -dc` first when replaying
a retained file with that source.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel44"
for tag in wide skew real runs toy defects splits
do
    packet=("$tag")
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    if [ "$tag" = runs ]; then packet=(runs1 runs2 runs4 runs8 runs16 runs32); fi
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    if [ "$tag" = splits ]; then packet=(split idle chain); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/routes-$tag-$k-v43.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel44" --routes --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
done
```

## Revision 44. Recover the optimal jumps during validation

Revision 43 rereads both sides of most boundaries to
plan the reverse merge. On the million-edge wide-ID
case at K = 128 this alone costs over 97 million logical
packed bytes across the six orders, with no jump to
remove. Can we recover **the same optimal plan** from the original validation
pass? The reader must still reread each non-head
displacement while actually draining the merge.

```text
Before
  validate → store selected peer spans
           → reread packed lists from adjacent spans
           → suffix scores → reload heads → merge

After
  validate ┬→ one provisional head per natural run
           └→ increasing thresholds → prefix decisions
  trace decisions → compact heads in place → same merge
```

### Propagate possible repairs, discarding dominated starts

The [weighted interval recurrence](https://www.cs.princeton.edu/~wayne/kleinberg-tardos/pdf/06DynamicProgrammingI-2x2.pdf#page=2)
is standard. Intervals here are implicit. We cannot
look up the last compatible interval until we know
which repairs are feasible. The following construction
uses their threshold order to combine discovery,
dominance and scoring.

At a selected peer boundary keep every still-possible
start with its propagated threshold z, origin natural
run number, last prefix slot and the optimal pair
(saved descents, jumps) through that origin. Save
the immediately preceding list's last value separately.
It is the threshold for starting a fresh repair. Any
older, propagated threshold is a **strict predecessor**
of some value in that list and hence smaller.

Thresholds are nondecreasing by start. Propagation at
the next list maps z to the largest element below z,
a nondecreasing map wherever it is defined. Equal
thresholds need only the latest start. The optimum
through a later start already has at least as many
saved descents. At equal savings its previous jumps
are no higher and the new chain is strictly shorter.
The same argument selects the latest start among
those able to close at the current peer. Every
crossed boundary of a profitable chain was bad,
so differences in natural run numbers count exactly
the chain's jumps. A good boundary clears all starts.

On a bad boundary visit the sorted values x₀,…,xₐ of
the next list once during validation.

1. Thresholds ≤ x₀ can close. Compare the latest such
   candidate to the previous prefix optimum. Prefer
   closing on an exact tie.
2. For every successive value xᵢ, consume the
   thresholds xᵢ₋₁ < z ≤ xᵢ. If nonempty, emit the
   latest start at threshold xᵢ₋₁. Its token is the
   physical position of xᵢ₋₁, immediately before
   the cut.
3. Thresholds above the maximum fail. Form the new
   terminal from xₐ and the current optimal prefix.

The [implementation](../bench/vldb/unified/adaptive/packed/margins/merge/planner/forward.rs)
alternates two increasing queues. The terminal stays
in fixed state. A token representing a second or
later consecutive cut links to the earlier token.
One byte per physical slot suffices, allocated only
upon such a continuation. A closure retained at run
j records (start run, token) in a separate array,
allocated at the first closure. Token zero is
impossible because some selected position precedes
the first interior peer. A token may never be 255
because the higher suffix is nonempty. Endpoints,
run numbers, jumps and links all fit in a byte on a
256-edge part. The **number** of runs can be 256
and is kept wider.

### Why the tie break reconstructs the same cuts

For feasible starts i < h, Jᵢ ≤ Jₕ. If the earlier
repair has not closed by h, its threshold leaving h
is smaller than the new threshold there. Subsequent
propagation preserves that inequality weakly. On
a common boundary the earlier repair will close no
later than the later one. Only feasible starts matter
to this statement.

Take two optimal schedules, listed in increasing
order of starts. The coordinatewise maximum schedule
is feasible. Each chosen start can still finish by
the greater of the two next starts. The coordinatewise
minimum schedule is also feasible because J is
nondecreasing. These two schedules together reuse
all the original intervals, so their total cost is
unchanged and both remain optimal. There is therefore
a unique componentwise latest optimum. The suffix
algorithm skips on ties, producing the latest first
start and then the latest optimal suffix. The prefix
algorithm closes on ties, producing the latest last
start and then the latest optimal prefix. A strictly
earlier closing time cannot have a later last start
by monotonicity of J. Both choices recover that
same coordinatewise latest schedule. The greedy cuts
within each chosen interval were fixed by its start.

### Reconstruct without a packed probe

Validation initially builds one head for each of R
natural runs on the selected positions. Backtracking
a retained interval marks its last head for removal
and its interior heads for splitting. Those interior
peers were bounded by bad boundaries and therefore
constituted whole natural runs. The next action can
overwrite its decision slot since no visited decision
will be needed again. The preceding start is still
available as a possible earlier closure.

Compact the heads in place with one pending head.
A split extends the pending head to include the
higher suffix, then starts the next head on the
lower prefix, retaining its original minimum. A
removal extends the pending head to include the
whole closing run. It can include a following
sequence of already good boundaries. A shared
endpoint can receive one jump on each side. No
other head changes its initial value. This yields
the same heads, order, spans, tournament and access
sequence as the earlier optimum.

### Width and logical read bounds

Let n be the part size, k the selected slot count
and m the number of surviving lists. If d propagated
thresholds are active after a list, it contained
at least d+1 selected slots. The preceding list
had at least d thresholds including its terminal.
A list contributes at most one new origin so
induction gives

```text
(d+1)(d+2)/2 ≤ k ≤ n.
```

Thus d ≤ 21 on a 256-row part. This is tight.
For i = 0,…,21 let the i-th list be
(21−i, 23−i, …, 21+i). Every preceding threshold
falls strictly between two adjacent values. All
starts survive at distinct propagated values, using
253 selected positions. Appending a singleton 41
then closes all 21 choices together. Appending 0
instead selects the earliest repair of length 22.

Let P be the number of nonterminal states **read**
from the queues, s the number of chosen interior
splits and a = R−r the number of saved descents.
A state holds 12 logical bytes and occupies 16 in
memory. A state is loaded at most once. There are
at most k−m emitted states, one per noninitial
position of a selected list. The extra planning
reads F in the new algorithm are

```text
F = 12P                                           if a = 0
F = 12P + 2(R−1−s) + (s−a) + 18R                otherwise.
```

The terms charge the loaded frontiers, visited
two-byte decisions, links between consecutive
splits and a full head plus two action bytes per
original run during compaction. F ≤ 20k since
P ≤ k−m and R ≤ m.

For a nonempty reverse selection the previous
planning cost B always exceeds F under this logical
read model. Its left-list probes include at least
m−1 first items plus every propagated token read
at the following boundary. Its right-list probes
include at least m−1 first items plus every token
emission. Indeed each emission occurs at a distinct
noninitial position no later than the first item at
least as large as the previous maximum. Every probe
and every reloaded final head costs at least nine
bytes. The old table work adds at least 10 bytes
per boundary and four per list. Hence

```text
B ≥ 9(2P + 2(m−1) + r) + 10(m−1) + 4m.
```

For a = 0 the inequality B > F follows directly.
For a > 0 use m ≥ 3 and F ≤ 12P + 20m−2.
This proof compares only the two minimum-jump
planners on the same immutable input. Emitted rows
and earlier termination select the same drains.
Total work remains O(n + k log(r+1)).

Memory can increase. The old cursor reserved capacity for r
heads, whereas compaction retains the capacity for
R heads. Two frontier buffers have independent
capacity rounding. The path and links consume 2n
and n allocated bytes when active, respectively.
Actual dynamic capacities are charged separately
for transient planning and retained cursor state.
The two scratch peaks need not occur simultaneously.
The model prices logical reads. Writes, allocator
work, fixed control state and the cost of branch
decisions are not byte traffic in this model. This
does not imply a latency or hardware cache bound.

### Verification boundary

The combined standalone package now checks the
example program, measurement driver and common
conformance executable together. Adding the third
target to the audit exposed an overly wide root
module. The local tile implementation serves only
the matrix representation. Placing the common
price definition inside it at first exposed a cycle
with the band representation. The common prices
now live with the ownership policy. Tile-specific
charges stay in the matrix implementation. The
example's relation-wide oracle checks are grouped
with the other diagnostics. All existing entry
points are preserved.

```text
Before
  root → local tiles with price definition
       → matrix → local tiles and bands
       → bands → tile prices
       → relation tests, diagnostics
  audit → standalone, panel

After
  root → common policy and prices
       → matrix → private tiles, bands
       → diagnostics including relation tests
  audit → standalone, panel, conformance
```

The [Rust tests](../bench/vldb/unified/adaptive/query/scan/ordered/tests.rs)
compare both optima and the greedy rule against
the same sorted rows. In addition to the prior
exhaustive graph set, they cover 1,500 wide-ID
graphs with filtered and whole selections, every
possible isolated repair length, 256 descending
singletons and the tight 21-threshold example.
The [Python checker](../bench/vldb/unified/adaptive/route_check.py)
computes independent frontiers from threshold sets
and binary searches on the raw lists. It verifies
the exact two-buffer capacities, path allocation,
links, buffered positions, read bound and unchanged
drain counters. Early seeks again have a complete
drain upper bound.

### Matched controls

The [retained panel](../bench/vldb/unified/adaptive/evidence/)
uses all ten `forward-*-v44.jsonl.gz` ledgers.
The independent build source was
`4736bbf9c8f122b246d7c3b84e50b50613fe9e74`.
Its local optimized executable has SHA-256
`67d4f57cfd94876bfa6be9ed0a68cb08ac88fb893705044a1a575f609dad743a`.
Keep the source, input and compile settings together
when reproducing a measurement. The integration
also retains the merged package's public check
script and two preexisting Python driver corrections.

All 132 archive digests match revision 43 on the
same registered inputs. The [paired regression](../bench/vldb/unified/adaptive/test_routes.py)
verifies the same earlier structural summaries.
Across 792 complete scans and 15,840 short requests
there are 246 and 2,715 with at least one selected
reverse run, respectively. The new minimum-jump
planner beats the earlier one on every one of
these active requests. It ties on the rest.

Logical local bytes summed over the panel follow.
Each comparison uses the identical request within
each matched layout. The two right columns count
requests on which the forward planner reads less
or more than the named reader. The total weights
these cases by the supplied panel, without claiming
to reflect production frequencies.

| Request | Other reader | Other bytes | Forward bytes | Less | More |
| --- | --- | ---: | ---: | ---: | ---: |
| Scan | Stored | 15,020,859,180 | 15,210,254,979 | 0 | 126 |
| Scan | Greedy | 15,040,070,286 | 15,210,254,979 | 6 | 126 |
| Scan | Earlier optimum | 16,775,809,434 | 15,210,254,979 | 246 | 0 |
| Short | Stored | 54,668,075 | 54,711,204 | 118 | 177 |
| Short | Greedy | 54,399,732 | 54,711,204 | 12 | 86 |
| Short | Earlier optimum | 58,903,768 | 54,711,204 | 2,715 | 0 |

The earlier planner reread 1,401,933,117 packed
bytes to set up the complete scans and 3,684,797
for short requests. That component is now zero.
Table reads on scans fall from 340,751,982 to
177,130,644 bytes. On short requests they fall
from 831,249 to 323,482. The new table requires
no reads on 120 active complete scans and 2,627
active short requests. On complete scans this
saves exactly 1,565,554,455 bytes relative to the
earlier optimum, yet still costs 189,395,799 more
than stored order.

Peak dynamic planning memory falls on every active
scan. Across short requests it falls on 2,708 and
rises on seven. Retained cursor capacity rises
on 21 scans and 28 short requests. Combined
dynamic control capacity rises on 30 and 28
respectively. The largest observed combined
capacities, 54,336 and 35,904 bytes in the two
panels, are unchanged.

On the strict shared placement at K = 128, the
six citation scans needed 178,321,200 local bytes
in stored order, 179,266,872 using greedy rotation,
209,061,759 using the earlier optimum and
187,128,471 using this planner. Both optimum
plans used 75,396 jumps. Planning capacity fell
from 1,012 to 512 bytes. Retained cursor capacity
rose from 2,064 to 2,336 bytes.

The million-edge wide-ID control at K = 128 has
no repair to make. On that placement the new
optimum, greedy and stored orders all read
532,770,240 logical bytes, compared with 640,957,230
for the earlier optimum. On the skew control at
the same cap, forward planning reduces 425,100,669
to 379,570,074, still above the 365,624,334 of
stored order. This result justifies replacing
the earlier planner for the stated logical objective.
It gives no blanket reason to plan every traversal.

The three-program structure check and Clippy passed.
The panel, standalone and conformance test binaries
passed 90, 63 and 50 overlapping tests and the common
executable passed its 262 checks. The repository
gate retained one preexisting finding. The Python
suite, including replay, passed 102 tests.
Each compressed ledger expands to the exact original
bytes and produces the same replay summary.
Use a fresh output directory with the revision 43
inputs and the following commands.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel45"
for tag in wide skew real runs toy defects splits
do
    packet=("$tag")
    if [ "$tag" = real ]; then packet=(ontology citations); fi
    if [ "$tag" = runs ]; then packet=(runs1 runs2 runs4 runs8 runs16 runs32); fi
    if [ "$tag" = toy ]; then packet=(cycle switch shuffle); fi
    if [ "$tag" = defects ]; then packet=(sweep parallel); fi
    if [ "$tag" = splits ]; then packet=(split idle chain); fi
    caps=(128)
    case "$tag" in real|skew|wide) caps+=(256);; esac
    for k in "${caps[@]}"
    do
        name="$new/forward-$tag-$k-v44.jsonl"
        nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel45" --forward --caps "$k" --cases "${packet[@]}"
        python3 -B "$d/axis_panel.py" "$name" --replay
    done
done
```

## Revision 45. Pay for reverse locality by changing the stored order

Revision 44 can minimize reverse runs and jumps
without rereading a packed item for planning. The
control still wins on many shapes, and the chosen
jumps are a recurring charge. Could the writer do
the work once, with a verifiable cost in the
other direction?

The [writer](../bench/vldb/unified/adaptive/matrix/position/turn.rs)
receives the same owner lists and carrier ranks as
before. The ownership decision is frozen first.
Each peer can cut its sorted list into a lower
prefix and a higher suffix, writing the suffix
first. Only the carrier displacement assignments
change. The width, word count, owner marks,
navigation bytes, dictionary and page addresses
stay fixed. Replicas stay at zero for these parts.
The experiment is enabled only by an explicit price.

```text
Before
  ownership → sorted ranks ┬→ temporary inverse
                            └→ packed displacements
  open → validate → choose jumps per request → merge

After
  ownership → sorted ranks ┬→ temporary inverse
                            └→ charge native ranges → rotate → pack
  open → validate ┬→ merge physical reverse stretches
                  ├→ concatenate native pieces
                  └→ undo rotations for the inverse reader only
```

The producer identifies a part containing at least
one actual turn with an unused width tag. Existing
occurrence tags 129 through 192 remain unchanged.
New tags 193 through 255 identify turned widths 1
through 63. Tag 128 identifies turned width 64.
Constant-width labels keep the ordinary path.
Readers of earlier revisions reject the new layouts.
These are opt-in research archives.

A list having one strict descent, with each piece
strictly increasing and the last value below the
first, is precisely a nontrivial rotation of a
strictly sorted list. The list end closes validation.
Two descents, equality, interleaving pieces, changed
ownership and an unwarranted marker are invalid.
A cursor may be prepared during validation but may
only escape after the entire part passes.

[Physical order](../bench/vldb/unified/adaptive/packed/margins/merge/native.rs)
is sufficient for the reverse merge. A duplicate
carrier in separate runs belongs to separate peers
and the physical order of those peers has not changed.
For a native request hold at most two partial heads
for the current peer, emit the lower piece first,
then the higher piece. Within each piece the selected
positions are consecutive. Adjacent physical ranges
can be joined whenever they are consecutive in
native output. Existing virtual planners require
sorted lists and therefore use physical execution
on the new parts. The independent inverse reader
rotates only the reconstructed ranks back to
ascending order, keeping the stored column intact.

### Exact tradeoff between contiguous native ranges and reverse runs

Let R be the number of reverse runs before rotation,
q the number afterward and h the minimum number of
consecutive increasing **physical slot** ranges
concatenated to recover the original native order.
The latter includes only adjacent slot addresses,
with no wraparound or gaps. A full unturned part has
h = 1 even across a drop of the carrier value. Its
peer has increased, so the native output is still
ordered. To avoid comparing against an unnecessarily
fragmented baseline the physical reader coalesces
these adjacent positions even on the unturned control.

The following claim applies to **all within-list
permutations**, without assuming any cyclic structure.
A maximal chain of t permuted lists is bracketed by
unchanged lists whenever those neighbors exist.
Replacing it by sorted lists removes all breaks of
native adjacency affected by the replacement. At
least one break per internal list was present because
a nonidentity permutation disrupts some consecutive
pair. Thus any nondominated representation must
strictly improve the reverse run count in every
such chain. The chain argument of revision 43 applies.
There were L = t+1 bad boundaries, each repaired,
and t new descents. The saving is one run.

In addition to the t internal breaks, all L repaired
boundaries disrupt a native adjacency. Otherwise
the previous maximum would physically precede the
next minimum at a descending boundary. The native
cost is therefore at least 2L−1 new intervals.
A cyclic cut per interior list has exactly one
internal break and attains equality. Shortening a
repair to its earliest closing peer never increases
its cost and leaves all other repairs feasible.

For a schedule of a disjoint repairs using j bad
boundaries in total we obtain

```text
q = R−a
h = 1 + 2j−a
h ≤ R+q−1 ≤ 3q−2.
```

The two inequalities follow from j ≤ R−1 and
R ≤ 2q−1. For equality, start with singleton (m).
For i = m,…,1 append (i−1,i) followed by singleton
(i−1). Each two-boundary repair shares its closing
peer with the next start. All 3m+1 native slots
become separate ranges and there are m+1 reverse
runs. A lexical clip including a continuation is
contiguous in native order, hence needs at most h
native ranges. It also intersects each reverse run
in at most one range. These bounds refer to the
whole part. A selective query can still require
more intervals than on the corresponding unturned
input.

### Global allocation and a scalar price

For a fixed part retain each earliest feasible
repair interval [i,Jᵢ). Choose a disjoint schedule
of a repairs at minimum total extra native cost
f(a). The empty schedule has zero cost. Every
cardinality from zero through the maximum is
possible by deletion. The marginal costs

```text
δ(a) = f(a)−f(a−1)
```

are odd and at least three. Every interval cost is
odd, has at least two boundaries, and could be
dropped from any optimal schedule.

In fact δ is nondecreasing. Take optimal schedules
of lengths a−1 and a+1 and sort their multiset
of intervals by start. Among any three consecutive
intervals two must be disjoint since two came
from the same schedule. By monotonicity of J, the
first and third must be disjoint. Thus taking
alternate intervals produces two valid schedules
of length a, with the same total cost as before.
This proves 2f(a) ≤ f(a−1)+f(a+1).

With many independent parts, sort all marginal
costs, respecting earlier positions in any tied
part. The longest prefix within a given native
budget yields the largest total reduction in reverse
runs. Its feasibility follows from the per-part
prefix property. No other allocation of the same
cardinality costs less than those cheapest entries.
Reconstruct each part at the resulting cardinality.
The repairs themselves need not be nested.

For example, the peer lists below allow precisely
the three earliest intervals [0,3), [2,4) and
[3,6). Buying one calls for the middle interval.
Buying two calls for both outer intervals instead.

```text
(6) (3,10) (0,8) (1,9) (5,11) (2,7) (4)
f = (0,3,10)     δ = (3,7)
```

The streaming Rust producer uses a single
nonnegative price W per reverse run in units
of a native interval. Its optimization maximizes
W·a−f(a), taking fewer native ranges on a tie.
It includes exactly the marginal costs below W.
Tied starts prefer the later schedule. Prices
through three cannot justify a turn. A price of
256 chooses the lexicographic minimum of (q,h)
since no marginal can exceed 255. Choosing only
some of a group of equal marginal costs for an
exact global budget needs a tie policy or explicit
cardinalities. The [independent checker](../bench/vldb/unified/adaptive/turn_check.py)
implements allocation with all curves present.
The producer does not retain a graph-wide table.

This is a structural cost on complete scans over
these parts. Read bytes, tournament comparisons
and cursor memory also depend on run lengths,
carrier order, bit crossings and capacity rounding.
A workload that issues one query in each direction
need not value the two units equally.

### Construction and recovery charges

A decreasing sweep of peer indices computes earliest
closures using the same threshold transfer as
revision 43. The suffix recurrence can be evaluated
at the same time. When the first interval is taken,
continue at its end, where another interval can
begin. Otherwise advance one peer. A second sweep
of just the chosen interiors recovers pivots.
These lists are disjoint and each is scanned at
most once during the recovery. Rotating these
slices changes at most n rank positions.

A part of n slots on m peers costs O(n) time with
n one-byte closures and m three-byte decisions.
At any suffix the saved runs and extra native ranges
fit separately in a byte since both are bounded by
n−1. The product with a 16-bit price is evaluated
in signed 32-bit arithmetic. The price-zero control
and any ineligible part skip these tables. The
reported comparison count comes from reconstructing
the two-pointer sweep against raw labels. It counts
the m−1 peer transitions, all successful and failed
threshold comparisons and the final pivot searches.
It omits scalar score comparisons and hardware effects.

For each turned part the inverse reader charges n
rank reads, n mark reads if explicit marks are
present, and one logical read and one write per
moved rank. Sorting representative slots can also
change other read counts. The direct physical
reader pays no inverse normalization and installs
no jump planner. Active merge heads, tree memory,
mask bytes, packed probes and tournament reads are
included under the revision 42 accounting. Two
temporary heads during native validation form fixed
control state outside the dynamic cursor capacity.
Stored bytes and logical reads do not imply elapsed
time, cache misses or device bandwidth.

### Where the argument fits

[Chakraborty, Mukherjee, Raman and Satti](https://drops.dagstuhl.de/storage/00lipics/lipics-vol112-esa2018/LIPIcs.ESA.2018.13/LIPIcs.ESA.2018.13.pdf#page=4)
discuss graph algorithms that change adjacency
starts or permute entries to carry traversal state.
Here a producer chooses an immutable order, with
a verified descent recovering the start of the
logical list. The run argument itself uses the
precedents in revision 43.

The interval overlap graph is claw-free. If an
interval intersects three mutually disjoint others,
compare its start with the middle one's. Starting
after the middle misses the first. Starting no
later forces its end no later than the middle
one's and misses the third. Thus the discrete
convexity of optimum stable-set costs also fits
the [classical cardinality intersection result](https://doi.org/10.1016/S0167-5060(08)70877-X)
of Calvillo. An [overview](https://www.mathprog.org/Optima-Issues/optima86.pdf#page=3)
describes the connection. The specific question
here is whether these intervals are sufficient for
the joint placement cost over arbitrary within-peer
orders, with a single verified physical column.

### Validation and interface boundaries

The first implementation let the paired endpoint
reader inspect a representative table to recover
its physical order. The module audit flagged that
dependency and a logical alphabet interface that
also dispatched the raw column type. Making
individual accessors private left the underlying
problem intact. The column reader now owns the
tag grammar and decides whether to open an
alphabet or an event stream. An event stream
carries its own placement when it produces ranks.
Both consumers receive the same validated owner
boundaries. The matrix tag and edge count must
agree with those ranks before normalization.

```text
Before
  paired endpoints → representative table → layout
  logical alphabet → raw tag parsing
  native and inverse readers → separate run-end loops

After
  column parser → dictionary validation → logical alphabet
                └→ occurrence stream ┬→ physical traversal
                                      └→ owned ranks → inverse
  matrix run ends ────────────────────→ both consumers
```

The standalone example compares the images
of the unturned and priced builds on an input
that admits no turn. The conformance tests also
force actual turns in both possible directions,
using projected and unprojected checks separately.

### Measured gains, repayments and a counterexample

Source `23edf4f0c71dda20e6c5f24c562d64484047009d` produced
26 ledgers and 212 archives. The price-zero
control matches all 44 corresponding revision
44 archive hashes. Each of 160 nonzero-price
builds was paired with the same case, placement
and cap at price zero. The other 52 builds are
the controls reused in these pairs. The four
placements were repaired, local occurrences,
joint unrestricted and joint strict. Comparisons
include the controls that never turn. The 128-slot
panel covers ontology, citations, skew, wide IDs
and five constructed graphs. The 256-slot panel
retains the first four. Each aggregate
below counts one complete comparison
per nonzero price, so repeated controls carry
repeated weight.

All six order digests, short answers,
file sizes, file reads, physical seeks and peak
pending rows matched their respective controls.
Exactly 65 paired archives changed content.
Across these pairs 92,854 parts turned
and the producer moved 1,937,435 rank positions.
Reconstructed planning comparisons numbered
40,859,980. Directional counts in the
following table are for one visit per part per
direction. Δ is priced minus control on the
physical reader, in logical bytes over the full
six-order packet or the sampled short requests.
The last two columns add a separate 16- or
64-byte charge per **additional head** on the
six full scans. They represent assumed head costs. This panel
does not measure hardware cache misses.

| K | W | Builds | Changed | Reverse saved | Native extra | Full Δ | Short Δ | Full Δ at 16 | Full Δ at 64 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 128 | 4 | 36 | 13 | 99,403 | 298,209 | -24,479,136 | -28,718 | -14,936,448 | 13,691,616 |
| 128 | 6 | 36 | 14 | 112,566 | 364,024 | -29,311,548 | -33,232 | -17,241,564 | 18,968,388 |
| 128 | 8 | 36 | 14 | 119,591 | 413,199 | -31,545,876 | -34,718 | -17,452,692 | 24,826,860 |
| 128 | 256 | 36 | 15 | 119,934 | 446,522 | -33,819,144 | -35,082 | -18,142,920 | 28,885,752 |
| 256 | 256 | 16 | 9 | 114,803 | 375,271 | -29,557,656 | -34,972 | -17,055,192 | 20,452,200 |

| Reader | Paired requests | Before B | After B | Requests reading less | Requests reading more |
|---|---:|---:|---:|---:|---:|
| Physical full | 960 | 24,752,160,960 | 24,603,447,600 | 390 | 0 |
| Physical short | 19,200 | 79,355,942 | 79,189,220 | 635 | 4 |
| Inverse full | 960 | 64,669,013,154 | 64,808,596,140 | 66 | 324 |
| Inverse short | 19,200 | 1,460,356,541 | 1,467,173,859 | 1,927 | 4,969 |

For the physical full scans, total ranges changed
from 30,468,699 to 34,461,483. Comparisons
changed from 406,955,202 to 402,600,537.
The corresponding aggregate change in logical
reads breaks even at 37.25 bytes per extra head.
At a price of 16 bytes, 216 requests improve
and 174 worsen. At 64 bytes, 192
improve and 198 worsen. For short requests
the break-even is 30.85 bytes per extra head.
The number of full requests with a higher
dynamic cursor peak was 60,
and the short count was 163.
Maximum full cursor capacity across all requests
stayed at 4,648 bytes.
On the inverse path the full scans required
166,284,498 extra rank and mark reads and
11,624,610 rank writes specifically for
restoration. Other access costs can offset part
of that charge.

The [128-slot real comparison](../bench/vldb/unified/adaptive/evidence/turned-real-128-4-v45.jsonl.gz)
at W = 4 reduces full physical reads from
878,554,221 to 869,364,249. Adding 16 bytes
per head still saves 5,832,468 bytes. At 64,
the same change costs 4,240,044 extra bytes.
The [wide control](../bench/vldb/unified/adaptive/evidence/turned-wide-128-256-v45.jsonl.gz)
makes no turn even at the largest price.
The [constructed chains](../bench/vldb/unified/adaptive/evidence/turned-splits-128-256-v45.jsonl.gz)
include deliberately expensive choices with
few saved reverse runs.

All four higher short reads occur on the
[256-slot real packet](../bench/vldb/unified/adaptive/evidence/turned-real-256-256-v45.jsonl.gz).
Ontology sample 2 under PSO seeks costs 178, 208
and 178 additional logical bytes respectively on
local, unrestricted and strict occurrence layouts.
The unrestricted citation OSP seek at sample 2
costs six more. All four require fewer intervals.

The direction of logical read changes in this
panel is an observation. The [additional
twelve-slot counterexample](../bench/vldb/unified/adaptive/evidence/turn-counterexample-v45.jsonl)
illustrates its limits. For predicate 13 and
peers 0 through 10 store these carrier lists.

```text
(16) (12) (6) (5) (4) (1,27) (25) (23) (14) (8) (7)
```

Turning the only two-element list changes the
reverse run count from 11 to 10 and the native
interval count from one to four. The merge tree
uses 49 updates instead of 53 but 28 comparisons
instead of 25. Combined packed and cache reads
for one full scan in each direction rise from
1,014 to 1,026 bytes. At six orders these
charges are 3,042 and 3,078 bytes respectively.
The Rust full local read counter, including the
other leaf work, rises from 4,356 to 4,392 bytes.
Both 105-byte files return all twelve rows with
the same six digests.

The panel, standalone and conformance tests
passed 95, 68 and 56 overlapping checks.
The common oracle passed 262 checks. The Python
suite passed 109 tests, including every archived
pair. The standalone module audit and Clippy
passed and the repository audit retained its one
baseline finding. The original ledgers were
compressed with gzip, round-tripped byte for
byte and replayed against their original summaries.

### Reproduction

Select the price before building each image. Use
the same input directory for every price. The
paired reader captures the inverse and physical
walks on each identical image.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel46"
for k in 128 256
do
    prices=(0 4 6 8 256)
    if [ "$k" = 256 ]; then prices=(0 256); fi
    for price in "${prices[@]}"
    do
        for tag in splits real skew wide
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = splits ]; then
                if [ "$k" = 256 ]; then continue; fi
                packet=(split idle chain exchange linked)
            fi
            name="$new/turned-$tag-$k-$price-v45.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel46" --turn-price "$price" --caps "$k" --cases "${packet[@]}"
            python3 -B "$d/axis_panel.py" "$name" --replay
            if [ "$price" != 0 ]; then
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$new/turned-$tag-$k-0-v45.jsonl"
            fi
        done
    done
done
```

For the twelve-slot negative control use a fresh
output directory. The three records in the receipt
retain the raw truth and the build and scan events
for each price.

```sh
python3 -B - "$new/small.bin" <<'PY'
from pathlib import Path
import struct,sys
groups = ((16,), (12,), (6,), (5,), (4,), (1,27), (25,), (23,), (14,), (8,), (7,))
with Path(sys.argv[1]).open("xb") as out:
    for i,part in enumerate(groups):
        for x in part:
            out.write(struct.pack("<3Q",i,13,x))
PY
exe="$scratch/l4-adaptive-panel46"
"$exe" "$new/small.bin" truth 12
for w in 0 256
do
    "$exe" "$new/small.bin" stream "$w@occurrences12" "$new/spill-$w" "$new/archive-$w"
    for order in 0 1 2 3 4 5
    do
        "$exe" "$new/archive-$w" disk_physical "$order" 12
    done
done
```

## Revision 46. Can one placement serve both ordered scans and exact prefixes?

On the same occurrences, a full reverse scan can
benefit from joining an increasing pair of *different*
IDs. A lookup of one ID only benefits from a boundary
where those IDs are *equal*. A native request depends
on consecutive physical slots in its logical output.
These are different rewards on the same possible
adjacencies. They can change the class of physical
layouts worth considering.

```text
Before
  sorted lists → price two full scans → cyclic turns
  reader → validate turns → two native pieces or reverse merge

After
  sorted lists → price scans and exact prefixes together
       ├→ retain sorted order
       ├→ use only cyclic turns
       └→ allow three or four pieces where needed
  reader → one validation pass ┬→ deliver native pieces
                               ├→ merge reverse runs
                               ├→ count exact lookup intervals
                               └→ restore ranks only for inverse queries
```

The physical decision follows assignment of each
predicate part to its axes. Peer and carrier mean
the original major endpoint and the other endpoint
respectively. A part has m nonempty peer lists with
n slots in all. Their strictly increasing carrier
labels are known locally. Peer order is immutable.
An alternative layout may arbitrarily permute the
slots **inside** each list. The result below does
not assume a bound on the number of pieces of that
permutation.

### The two transition rules

Consider a workload of nonnegative integer prices.
Each request selects one contiguous interval of
lexical ranks per list. Any interval can be empty.
For a native request count the physically consecutive,
increasing ranges of slots when emitting in peer,
carrier order. For a reverse request count the
physically consecutive stretches of selected slots
with nondecreasing carrier labels. Tied carriers
already have increasing peers. A hole in physical
positions prevents either kind of coalescing.

In both cases start with one charge per selected
slot and deduct one for each qualifying physical
adjacency. Inside a list a native adjacency is
between consecutive lexical ranks. At a boundary
the last physical rank in the preceding peer must
be the greatest selected rank and the first in the
next must be the least selected there. A reverse
adjacency, within or between lists, requires both
slots selected and labels in nondecreasing order.
These tests include the dependence between neighboring
lists and depend on no more distant list.

The [general reference solver](../bench/vldb/unified/adaptive/interval_sweep.py)
can optimize arbitrary such requests. A physical
reader does not currently accept arbitrary lists of
intervals. Its lexical range, prefix and continuation
queries satisfy the interval restriction within
each list. The [Rust producer](../bench/vldb/unified/adaptive/matrix/position/prefix.rs)
optimizes the scan and exact-prefix specialization
below.

### Four pieces suffice simultaneously for all interval workloads

Hold the first and last physical ranks u,v of
a list of degree d fixed. Use inclusive intervals
and omit empty pieces. For d = 1 there is no choice.
For d ≥ 2, u and v are distinct. If u = 0 and
v = d−1, sorting attains one range for every
nonempty interval in either direction.

For u > v use the following order.

```text
H = [u,d−1]   M = [v+1,u−1]   L = [0,v]
physical   H M L
logical    L M H
```

Every permutation with these endpoints misses the
native adjacency entering u and the one leaving v.
These may be the same adjacency. The displayed
order misses exactly those. For the reverse cost
an interval meeting H and M contains u at the start
and a smaller rank later, forcing a split. One
meeting L and M forces a split in the other direction
because v is last. An interval meeting H and L
contains u, v and every rank in M. No rank in M
can share an increasing stretch with either
endpoint. This proves the lower bound of one
stretch per nonempty intersected piece, attained
by the display.

For u < v other than the two outermost endpoints,
some consecutive ranks t,t+1 with u ≤ t < v
cannot occur in that order at adjacent physical
positions. Otherwise [u,v] would occupy the entire
list despite at least one exterior slot. Use any
such t.

```text
L = [0,u−1]   A = [u,t]   B = [t+1,v]   H = [v+1,d−1]
physical   A H L B
logical    L A B H
```

The lost native adjacencies are the chosen gap
and the forced gaps at the exterior pieces.
Each was already lost. The display has exactly
one descent. A selected interval intersecting
[u,v] and L contains u before a smaller rank.
One intersecting [u,v] and H contains v after
a larger rank. Either requires two reverse
stretches, which suffice in the display. An
interval contained in [u,v] crossing gap t
cannot fit in one increasing physical stretch
because t,t+1 are missing as an adjacency.
All other nonempty intervals use one stretch.

Thus a single replacement weakly improves both
local costs for **every** interval and leaves
all boundary rewards unchanged. Applying the
replacement independently to each peer proves
the claim. Distinctness per peer matters in this
argument. The in-memory constructor removes duplicate
triples first. The strict SPO stream rejects them.

### Optimizing arbitrary lexical clips

Number a gap by the rank **after** it. At a list
of degree d the interior gaps are 1 through d−1.
External gaps 0 and d have weight zero. Charge one
per nonempty peer selection per request as a
constant. Let E(s) be total native plus reverse
weight crossing gap s. Let R(s,t) be the reverse
weight crossing both s and t. For a preceding
optimal suffix rank x and new first rank u,
subtract all eligible boundary rewards before
optimizing the interior. Denote this best incoming
cost by I(u).

* For u > v add E(u) and E(v+1) to I(u), charging
  a coincident gap once.
* For u < v in the second display set s = t+1.
  The additional cost is
  E(u)+E(s)+E(v+1)−R(u,s)−R(s,v+1). A reverse
  interval that crosses several of these ordered
  gaps pays only once. Crossing both outer gaps
  implies crossing the middle gap.
* The sorted option adds zero at u = 0, v = d−1.

The [table checker](../bench/vldb/unified/adaptive/interval_check.py)
uses rectangle differences for the reverse
boundary rewards, point entries for the native
boundaries and a table of joint cut prices. It
minimizes the left part over u < s once per s,
then the right part over s ≤ v once per v. For
Q requests it costs O(n²+Qm) work. The following
sweeps avoid building a quadratic table.

1. Sweep u. Each reverse boundary has one active
   interval of new ranks and adds a reward on an
   interval of previous ranks. Maintain previous
   costs under range addition. Query their minimum
   up to the largest previous label ≤ the new label.
   An unadjusted global minimum covers the other
   ranks because all rewards are nonnegative.
   Native rewards apply to individual rank pairs.
   Evaluate each such point at its u, using the
   adjusted value only for a previous rank inside
   the eligible reverse prefix.
2. For a vector V compute, for all t, the minimum
   of V(s)−R(s,t) over s < t. A reverse clip [a,b)
   covers gaps a+1 through b−1. Initially deduct
   its price on the suffix s ≥ a+1. Restore the
   price at t = b. The prefix query s < t ensures
   that no early start can be counted. Skip clips
   with fewer than two slots.
3. Apply this sweep first to I+E and then to the
   result plus E on interior gaps. Adding E(v+1)
   gives the optimum for the second display.
   For the first display use suffix minima with a
   separate cyclic case. Keep the sorted alternative
   explicitly. Save a predecessor, first rank and
   interior gap per terminal rank.

With a range-add minimum tree the total work is
O((n+Qm) log(1+dₘₐₓ)). Auxiliary space is
O(n+Q+dₘₐₓ) beyond the supplied clips. A generator
of Q requests in the reference implementation
is materialized to allow repeated access. Neither
solver needs a global RDF alphabet.

The interior gap really can matter. With peers
(1), (0,1,2,3,4), (3), price the reverse lookup
of each of 1 and 3 at three, and the native
interval [1,2] in the middle peer at one. Storing
(1,2,4,0,3) between the singleton peers costs
seven. Using (1,4,0,2,3) instead costs eight.
The exact-prefix specialization can fix t = u.
Doing so for the general problem would be wrong.

### Linear placement for full scans and exact endpoint prefixes

Let A and B price a complete native and reverse
scan. Charge D for each distinct peer lookup
and C for each distinct carrier lookup. These
lookups fix exactly the specified leading endpoint.
At construction the caller supplies four u16
prices in global order, full S, full O, exact S,
exact O. The writer maps roles separately for
each part. Every part has a fixed list of owners
and carriers, so no physical choice changes
which prefix values exist.

A single peer of degree d has starting cost
A+B+D+dC. Set H = A+D. Inside a list, a carrier
lookup cannot coalesce distinct labels. Each
missing native adjacency costs H. Each descent
costs B. For u < v all allowed interior gaps
therefore tie, and the writer chooses t = u.

| First, last | Additional cost |
|---|---:|
| 0,d−1 | 0 |
| u = v+1 | H+B |
| u > v+1 | 2H+2B |
| u < v with exactly one exterior piece | 2H+B |
| 0 < u < v < d−1 | 3H+B |

Before each new peer take the least preceding
cost for every possible first rank u after these
rewards. Deduct A for a transition between the
two original boundary positions, B when carrier
labels do not decrease and C on equality. A
sorted two-pointer sweep maintains the best
preceding position eligible for the B discount.
Only one position can earn C. Explicitly test
the old physical boundary for the A discount
with all other applicable rewards. A previous
unadjusted minimum covers all remaining pairs.

At each last rank v, cases in the table refer
to one designated first rank, a prefix minimum
or a suffix minimum. Thus an entire layer costs
linear time in its two list sizes, for O(n)
work total. Backtracking records two ranks per
slot, with three rolling vectors of 8, 8 and 1
bytes per position of maximum degree. These
payload counts exclude vector headers and the
input. Each of the n slots fits in a byte index
even at n = 256. Multiply the price by 257 and
add the native full cost as the tie break. The
secondary score is at most 256. Signed 64-bit
arithmetic easily covers the resulting costs.

The price is per occurrence part and covers
only the number of ranges. The writer does
not retune axis placement, width, queue shape,
shared pages or dictionary. The per-part costs
add for these local cursors. A global selection
might choose other placements if allowed to
change those objects.

### Exact price regimes, including the effect of the strip cap

For a class of parts with at most K slots,
K ≥ 6, the following strict conditions are
necessary and sufficient for *some* member to
require the indicated feature. They do not
imply every such part uses that feature.

| What a best placement can require | Condition |
|---|---|
| Any change from sorted lists | B+2C > 3A+D |
| A change beyond cyclic rotations | C > 2A+D |
| Four pieces of a single list | C > 2H and B+⌊(K−2)/2⌋(C−2A−D) > H |

Take a maximal chain of t changed lists. Write
b for the number of internal native breaks,
s for the number of new internal descents,
d for the number of disturbed boundaries,
and y for the number of formerly descending
boundaries now nondecreasing. A sorted boundary
has the old maximum on the left and minimum on
the right. Any change lowers the former or
raises the latter. A new equality can therefore
occur only on one of the y repaired boundaries.
The net gain over sorting the chain is at most

```text
(B+C)y − Bs − Ad − Hb
b ≥ t,   s ≥ t,   y ≤ d ≤ t+1 ≤ 2t.
```

**Sorted lists.** For B+C ≤ A the first and
third terms together are nonpositive. Otherwise
replace y and d by 2t in their combined upper
bound. No positive gain is possible unless the
first condition holds. The lists (1), (0,1), (0)
attain equality in the bound when the middle
list turns. On a tie keep the smaller native cost.

**Cyclic rotations.** Suppose C ≤ 2A+D = A+H.
A chain with y ≤ t cannot profit, by substitution
above. Neither can any containing a three-piece
descending order H M L with M nonempty, since
then s,b ≥ t+1. For an ascending endpoint pair
u < v with only one exterior piece, sorting the
list removes two internal breaks and one descent
at a possible cost of at most B+C on one boundary.
With two exterior pieces replace its order by a
rotation with the same first rank and new last
rank u−1. The outgoing label only decreases.
The full reverse reward cannot fall. The only
possible loss is C on that boundary, against
two internal native breaks saved. These exchanges
prove sufficiency of rotations. Conversely,
(2), (0,1,2), (0) with the middle list reversed
gains 2C−4A−2D. The best rotation gains at most
max(0,C−3A−D). Beyond the threshold reversing
strictly wins.

**Four pieces.** The preceding rotation exchange
also excludes a fourth piece whenever C ≤ 2H.
Otherwise put g = C−A−H, so g > D. A changed
chain containing a four-piece list has b ≥ t+2
and s ≥ t. For y = t+1 there are two bracketing
unchanged peers, so the part needs at least
2t+4 slots. For y ≤ t it needs at least 2t+2
slots. Either way y ≤ ⌊(K−2)/2⌋, and the gain
bound is at most B+yg−H. This proves necessity
of both inequalities in the last row.

For sufficiency set T = ⌊(K−6)/2⌋. Use the
following 2T+6 slots in fixed peer order.

```text
(T+1)
(i,i+1)           for i = T down through 1
(0,1,T+2,T+3)
(T+2)
```

Reverse each pair. Store the long list as
(1,T+3,0,T+2). All T+2 boundaries now match.
The gain is (T+2)g+B−H, strictly positive by
assumption. Matching both boundaries incident
to the long list forces these same endpoints
and hence four native pieces.

To exclude a cheaper alternative, let e count
equal boundaries and r count reversed pairs.
Every repaired boundary away from the long
list requires its right-hand pair reversed.
If the long list is unchanged, both incident
boundaries still descend, full reverse gain
is nonpositive and e ≤ r. Any changed pair
disturbs at least one further boundary without
a match, at the right of the last changed pair.
Thus the gain is at most Tg−A for any such
change, strictly below the displayed solution
by at least 2g+B−D. Sorting everything gains zero.

If the long list changes and at most one of its
boundaries matches, full reverse gain is at most
B and e ≤ r+1 ≤ T+1. A cyclic long list disturbs
both endpoints, so d ≥ e+1 and b ≥ e. A different
change gives b ≥ r+2 ≥ e+1 and d ≥ e. Since H ≥ A,
either gain is at most (T+1)g+B−A, below the
displayed solution by C−2H. This proves sharpness.

With A = 126, B = D = 0 and C = 253, no part
through 255 slots needs a fourth piece. For
T = 125 the 256-slot witness costs 64,894
with up to three pieces versus 64,893 with four.
Its full native range count rises from one
to 256. A win on that demand can be a severe
loss on another.

### Reading the new placements

Only an actual noncyclic part sets bit 31 of
the existing event count under a width tag in
129 through 192. Other counts, widths and
payload lengths are unchanged. Ordinary sorted
columns and revision 45 turns retain their bytes.
A previous reader rejects the new count. This
remains an opt-in benchmark encoding.

The [parser](../bench/vldb/unified/adaptive/packed/axis/cycle.rs)
recognizes the canonical forms in one pass.
Keep the first value and the second, if any,
of the initial increasing stretch. Before the
first descent distinguish the first slot from
the rest. After a descent mark values below and
above the first value as separate pieces. A
further descent is legal only if all of the
middle stretch lies strictly below the first
value and the final stretch lies strictly below
the middle minimum. Reject adjacent equality,
any later repetition of the first value and a
third descent. For a single descent ending above
the initial value, require the second value
of the initial stretch, if present, to exceed
the final value. These tests make the pieces
strictly separated, including nonadjacent ones.
The maximum class seen across the part must
match its marker.

At most four partial heads per peer are needed
during validation. The native reader emits them
in lexical piece order and coalesces adjacent
physical positions. The reverse reader uses
the original increasing-stretch merge. Counting
heads separately per peer gives the total for
every exact native prefix. In reverse order,
each equal-label physical stretch contributes
one head to a single carrier prefix. Count
these during the same validation pass. An
independent observer compares the two totals
to raw physical adjacencies and the complete
range pricing vector.

The inverse reader reconstructs ascending
ranks with at most two rotations per list.
For H M L, rotate the whole list to L H M,
then the remaining suffix to M H. For A H L B,
where A is a singleton, rotate the first three
pieces to L A H, then the last two to B H.
Empty moves cost zero. Charge one logical read
and write for each slot in each executed rotation,
besides reading the ranks and applicable marks.
A slot can be charged twice. The forward writer
performs the inverse operations. Dynamic memory
meters exclude scalar parser state and the
four temporary heads.

### Keeping ownership inside the paired decoder

The initial version exposed the classification
of a physical list and left each reader to
choose the owner independently. The structure
audit flagged the column interface. The parser
now reads a complete endpoint pair before
admitting either two ordinary alphabets or a
single owner with an event stream. Two competing
owners are rejected before synthesizing ranks.
Physical consumers receive the order in which
to deliver pieces. Details of cuts and restoration
stay private to the column reader. A first
refactor made the physical parser depend on the
materialized wrapper that used it, creating a
cycle. The ordinary case now supplies two checked
alphabets to the wrapper. The parser has no
dependency on the eventual use of those axes.

```text
Before
  two raw columns ┬→ margin and scan orientation checks
                  └→ separate inverse orientation checks
  physical cut → decide delivery in native reader

After
  paired parser ┬→ ordinary endpoints
                └→ owner and events ┬→ ordered and count consumers
                                    └→ materialized ranks
  validated list → delivery order → pending heads
```

### Closest precedents

With only C positive the objective is already
[Tuple Ordering, Problem 16 and §5.2 of Bentley,
Gibney and Thankachan, ESA 2020](https://drops.dagstuhl.de/storage/00lipics/lipics-vol173-esa2020/LIPIcs.ESA.2020.15/LIPIcs.ESA.2020.15.pdf#page=10).
The ordered tuples there have distinct symbols
in each tuple. Their run count is exactly our
number of physical carrier-prefix intervals.
Their first and last symbol graph and linear
algorithm apply directly to that special case.
[Bertola et al.](https://drops.dagstuhl.de/storage/00lipics/lipics-vol296-cpm2024/LIPIcs.CPM.2024.7/LIPIcs.CPM.2024.7.pdf#page=5)
discuss related interval orderings for string
collections. On general tables, [Lemire, Kaser
and Gutarra](https://arxiv.org/pdf/1207.2189#page=6)
study row ordering for run-length compression
under a Hamming-distance objective.

[Kou](https://doi.org/10.1137/0206004)
studies how record duplication affects the number
of consecutive retrieval blocks.
[Iterated local search for consecutive block minimization](https://www.sciencedirect.com/science/article/pii/S0305054821000654)
considers a general binary incidence objective.
[Çela, Deineko and Woeginger](https://arxiv.org/pdf/2009.14746#page=1)
use fixed-endpoint paths under symmetric costs.
A native request here can reward i→i+1 without
rewarding i+1→i. A reverse request also rewards
some increasing nonconsecutive pairs, and some
requests can omit both positions. The results
specific to this model are simultaneous domination
on intervals under both ordered transitions, the
tight price regimes and the corresponding bounded
placement and recognition algorithms.

### Matched demands, shifts and failed predictions

Source `5718711d12e039e700668979e1cb4081cd50aab1` and panel
`2dbc853b8eb743c2bff2c926977d45a9b252e9da725f3e379092bb21307f341f`
produced 36 [ledgers](../bench/vldb/unified/adaptive/evidence/)
and 256 archives including 48 zero-price builds.
There are four build arms, the repaired matrix,
local occurrences, untaxed projected occurrences
and strict projected occurrences. Prices in order
are full S, full O, exact S and exact O. For the
128-slot packet the skewed prices each also have
an independent cyclic-only control. The real
inputs are ontology and citations. Skew and wide
each have one million rows. Four 32,768-edge
patterns repeat the first three-piece and
four-piece witnesses, mix them, or transpose
the mixture. The 256-slot packet omits these
constructed witnesses. The inputs overlap
between arms and prices, so these totals describe
registered requests and have no independence
interpretation.

[Raw-edge verification](../bench/vldb/unified/adaptive/prefix_check.py)
prices every first and last pair per list, checks
each resulting column byte for byte and predicts
the physical reader's costs from explicit rows.
The observer does not use the producer sweeps
or piece pruning. [Replay](../bench/vldb/unified/adaptive/test_prefix.py)
checks the captured requests against their controls
and matches 32 overlapping archive digests to the
zero-price writer in revision 45. The wider Rust
matrix includes 2,800 collections of one to four
nonempty subsets of three labels, exhaustive
permutation optima for twelve price vectors and
their transposes, both marker forms, the 256-slot
threshold and malformed lists. The grammar test
enumerates every list permutation through degree
eight and short repeated-label words. All candidate
and control outcomes agree on full and selective
answer hashes, rows and physical schedules. Archive
sizes are unchanged under the new physical order.

The first comparison pairs each nonzero-price
build with the sorted one. The number of cheaper
builds uses the candidate's prices on both
interval vectors. Savings are in those units.
The direct scan delta is candidate minus control
logical read bytes, summed over all six orders.
The last field counts individual scans reading
less or more respectively. A leading c restricts
placement to cyclic turns.

| K | Prices | Cheaper builds | Saved | Four pieces | Direct B delta | Less / more |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 128 | 1155 | 6 / 32 | 1,289 | 0 | -82,212 | 30 / 6 |
| 128 | c1115 | 15 / 32 | 39,790 | 0 | -3,583,482 | 81 / 9 |
| 128 | 1115 | 15 / 32 | 76,902 | 9,234 | -4,489,656 | 81 / 9 |
| 128 | c1151 | 12 / 32 | 16,620 | 0 | -1,921,818 | 72 / 0 |
| 128 | 1151 | 12 / 32 | 29,046 | 3,074 | -2,118,324 | 72 / 0 |
| 256 | 1155 | 5 / 16 | 952 | 0 | -71,256 | 24 / 6 |
| 256 | 1115 | 5 / 16 | 12,038 | 12 | -1,140,792 | 30 / 0 |
| 256 | 1151 | 9 / 16 | 5,967 | 4 | -708,894 | 54 / 0 |

There are 79 strictly cheaper builds
in 208 comparisons. Across those comparisons the
largest requested rolling arrays plus witnesses
occupy 3,487 bytes. The writer charges 388,134
slot writes to rearrange the lists. Full restoration
charges 2,329,896 moved ranks across the six
orders. The following table pairs actual local
read totals by physical request. Early termination
retains its earlier upper-bound checks.

| Reader | Requests | Before B | After B | Less | More |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct scans | 1,248 | 39,484,398,285 | 39,470,281,851 | 444 | 30 |
| Direct short | 24,960 | 139,749,442 | 139,731,796 | 228 | 15 |
| Inverse scans | 1,248 | 107,526,274,353 | 107,568,190,881 | 42 | 432 |
| Inverse short | 24,960 | 2,616,510,328 | 2,619,196,166 | 924 | 3,627 |

The direct full reader publishes 773,373
additional heads. The packed reload and tournament
changes can favor more heads at this cost metric.
Charging another 16 bytes of setup per head
changes the overall direct full read delta from
-14,116,434 to -1,742,466 bytes.
At 64 bytes it is 35,379,438 bytes.
These two prices are sensitivity checks. The
timings remain shared-host diagnostics.

**How much does the fourth piece matter?** Compare
only the paired cyclic-restricted and unrestricted
orders at 128 slots, under the same two skewed
requests. The price difference includes improvements
from both three-piece forms and from four pieces.
The final column counts lists on which all four
pieces were used. All costs below
are weighted physical intervals.

| Input group | Cheaper builds | Cyclic cost | Unrestricted cost | Four pieces |
| --- | ---: | ---: | ---: | ---: |
| Constructed | 12 / 32 | 4,829,184 | 4,780,032 | 12,288 |
| Real pilots | 6 / 16 | 12,254,199 | 12,253,826 | 20 |
| Skew | 1 / 8 | 21,246,951 | 21,246,938 | 0 |
| Wide | 0 / 8 | 23,782,290 | 23,782,290 | 0 |

Across 64 paired builds, 49,152 of the 49,538
weighted interval savings come from the constructed
inputs. The unrestricted case on the real pilots
saves 373 units over cyclic. At the same time
the direct six-order total on these pilots decreases
by just 636 logical bytes, with 27 individual
scans reading less, nine reading more and the
rest unchanged. The corresponding direct short
requests do not change total reads. The inverse
full reader adds 70,866 bytes. On skew the direct
full reader adds 3,876 bytes despite reducing
interval price by 13. This comparison establishes
the value of allowing all four pieces together.
It does not isolate the fourth piece from the
third.

**Changing demand.** The following values subtract
the chosen cost from the sorted cost on the *same*
eight 128-slot real builds. Each row uses the exact
stored order selected for its training prices, then
recomputes the linear score for the demands across
columns from its four observed interval counts.
Positive values favor the chosen order. No new
reader timings or request frequencies enter these
calculations.

| Training prices | (1,1,5,5) | (1,1,1,5) | (1,1,5,1) |
| --- | ---: | ---: | ---: |
| [Balanced](../bench/vldb/unified/adaptive/evidence/prefix-real-128-1155-v46.jsonl.gz) | 1,289 | 2,357 | −1,535 |
| [Object-heavy](../bench/vldb/unified/adaptive/evidence/prefix-real-128-1115-v46.jsonl.gz) | −16,790 | 12,366 | −47,370 |
| [Subject-heavy](../bench/vldb/unified/adaptive/evidence/prefix-real-128-1151-v46.jsonl.gz) | −12,670 | −32,502 | 6,930 |

The object-heavy placement can thus lose almost
four times its training gain after a switch in
demand. Balanced demand changes six real builds,
yet changes neither million-edge input at this
limit. A conditional structural optimum does
not establish a safe default placement.

At 256 slots on the same eight real builds,
the object-heavy policy saves 12,038 in its own
units and loses 49,194 under subject-heavy demand.
The subject-heavy policy saves 5,267 and loses
25,229 under the reciprocal shift.

### Reproduction

The four prices in order refer to full S,
full O, exact S, exact O. Append the cyclic
restriction only when collecting its own
matched control. The build transforms only
the admitted occurrence columns. `repaired`
is kept as a negative control.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel47"
for k in 128 256
do
    profiles=(0000 1155 c1115 1115 c1151 1151)
    if [ "$k" = 256 ]; then profiles=(0000 1155 1115 1151); fi
    for profile in "${profiles[@]}"
    do
        args=()
        prices="${profile#c}"
        if [ "$prices" != "$profile" ]; then args+=(--cyclic-only); fi
        for tag in witness real skew wide
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = witness ]; then
                if [ "$k" = 256 ]; then continue; fi
                packet=(threepiece fourpiece pieces transposed)
            fi
            prefix="$new/prefix-$tag-$k"
            name="$prefix-$profile-v46.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel47" --caps "$k" --cases "${packet[@]}" --prefix-prices "${prices:0:1}" "${prices:1:1}" "${prices:2:1}" "${prices:3:1}" "${args[@]}"
            python3 -B "$d/axis_panel.py" "$name" --replay
            if [ "$profile" != 0000 ]; then
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$prefix-0000-v46.jsonl"
            fi
            if [ "$k" = 128 ] && { [ "$profile" = 1115 ] || [ "$profile" = 1151 ]; }; then
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$prefix-c$profile-v46.jsonl"
            fi
        done
    done
done
```

## Revision 47. Can lookup intervals own the packed displacements?

Consider a fragment that revision 39 already represents
by occurrence order. Every edge still has one physical
position. Equal carrier labels in adjacent positions
give a contiguous carrier lookup. The same adjacency
allows those positions to share a stored displacement.
If the reverse reader has already won a merge with
that label, the next occurrence can also retain its
winning tournament path.

```text
Before
  admitted owner → price four classes of reads
                 → one displacement per physical position
  reverse scan   → refill displacement → update ancestors

After
  admitted owner and displacement width
       ├→ ordinary placement and packed words
       └→ placement with exact whole-word cost
           → one displacement per equal run and a copy map
  elected column
       ├→ native pieces, reverse merge or degree reduction
       │     copy step → keep displacement and tournament winner
       └→ sort literal indices → restore ranks → ordinary operators
```

The result below concerns one selected ownership
and one fixed partition into peer lists. Projected
page discounts are disabled in this experiment.
An alternate page can change both the displacement
width and which endpoint wins ownership. Existing
discounts would then price a different payload.
The ordinary, cyclic and expanded readers retain
their old byte grammar. The new flag is restricted
to the experimental occurrence format.

### Prior work and the precise question

A sequence of run symbols and a bit marking each
run start is classical. See [Mäkinen and Navarro,
CPM 2005, Definition 1](https://users.dcc.uchile.cl/~gnavarro/ps/cpm05.pdf#page=5).
[Abadi, Madden and Ferreira on C-Store](https://web.stanford.edu/class/cs245/win2020/readings/c-store-compression.pdf#page=8)
describe column operators that exploit repetitions
directly. [Boldi and Vigna on WebGraph](https://vigna.di.unimi.it/ftp/papers/p595-boldi.pdf#page=3)
exploit similarity between adjacency lists.
[Lemire, Kaser and Gutarra](https://arxiv.org/pdf/1207.2189#page=6)
study row orders that reduce runs.
[Bentley, Gibney and Thankachan](https://drops.dagstuhl.de/storage/00lipics/lipics-vol173-esa2020/LIPIcs.ESA.2020.15/LIPIcs.ESA.2020.15.pdf#page=10)
already solve the unpriced problem of maximizing
equal adjacencies across fixed-order tuples.
The finite-state product of a path algorithm
and a modular counter is also a general technique.

The question specific to this model is whether
the two directions of ordered navigation, their
exact lookups and the *actual packed byte count*
can all be optimized over every physical order
inside every peer, while admitting both raw and
run forms. There is a direct relation between
the selected lookup intervals, storage offsets,
query-time key changes and inversion. The same
solver can optimize those intervals even when
an extra saved symbol has no immediate byte value.

### A byte-optimal choice can be unsupported by every linear price

Take 28 peers. Their first three carrier lists are
(2), (0,1,2), (0). Append 25 singletons
3 + (7i mod 25), i = 0,…,24. Map consecutive
peer ranks to multiples of 2⁴⁰ and carrier ranks
to multiples of 257. A 30-row part then uses a
13-bit span. Including both column headers and excluding
the common one-byte matrix tag, the local selector
charges 258 bytes to the ordinary matrix and
246 to the winning occurrence orientation.

Let e count equal adjacent labels and h count
native full traversal intervals. Only the two
boundaries around the three-element list can
increase e. For e = 0 the sorted list attains
h = 1. One rotation can attain e = 1 and h = 4.
Getting both rewards forces (2,1,0), with h = 5.
These are minima by the six permutations.
A linear score h − λe can select the middle
point only if λ ≥ 3 and λ ≤ 1 at once.

At one unit per native interval and one unit per
encoded displacement byte the result changes.
There are four bytes of repeat marks whenever
the run form is selected.

| Equal boundaries e | Min h | Ordinary B | Run B | Best total |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 1 | 56 | ineligible | 57 |
| 1 | 4 | 56 | 52 | 56 |
| 2 | 5 | 56 | 52 | 57 |

Thus even exhaustive tuning of a scalar price
per repetition misses a strict optimum. The next
equality frees thirteen bits in the final word.
Its word count stays the same.

### Exact pricing with bounded residue

As in revision 46, let h and q be the full native
and reverse interval counts, d the total intervals
for all exact peer lookups and c the corresponding
total for all exact carrier lookups. For n slots
in m nonempty lists, c = n − e. A list contains
distinct labels, so equality is possible only at
a boundary. The placement objective for a w-bit
displacement and a storage price F is

```text
work = A h + B q + D d + C c
L    = 8 ceil(n w / 64)
M    = ceil((n−1)/8)
R    = M + 8 ceil(c w / 64)
score = work + F min(L,R).
```

All prices are nonnegative integers. Common bytes
can be dropped from the comparison. Selecting R
requires at least one repetition. A zero price
or a tie on both total score and native head count
keeps L. In a winning linked order R < L. Otherwise
that order with L would be at least as good.

**Canonical reduction.** For fixed first and last
positions in each list, the number of equal
boundaries is fixed. The interiors of revision 46
simultaneously minimize the other three interval
counts, hence minimize the new score for those
positions. Four pieces still suffice. The pruning
thresholds based on a constant marginal reward
need no change for L. The R solver conservatively
retains every first and last position.

**Residue reduction.** Optimize L once using the
previous algorithm. For R, multiply the objective
by eight. The exact bit price becomes

```text
8 A h + 8 B q + 8 D d + (8 C + F w)c
    + F (8 M + ((−c w) mod 64)).
```

Keep the additive terms in the previous placement
algorithm, carrying e modulo p = 64 / gcd(64,w).
The remaining padding is constant within a residue.
For any two partial paths ending at the same last
position and residue, every continuation has the
same new work and changes their padding equally.
Keeping only the cheaper path in each such state
therefore loses no optimum.

One can bound e by the number of adjacent pairs
of lists whose label sets intersect, and by n
minus the number of distinct carrier labels.
Take their minimum E. If R at e = E still costs
at least L bytes, skip the second solver. Otherwise
only s = min(p,E+1) states are needed per slot.
The first list starts at residue zero. An unreachable
state initially costs 2⁵⁵. Each transition costs
at most a small fixed number of scaled u16 prices.
Even charging eight per slot plus all 64 displacement
bits at every position keeps the absolute change
below 2⁴⁰ for n ≤ 256. Multiplying the exact bit
price by 257 leaves room for the native head count
as its final tie-breaking digit.

**One pass per layer.** For a candidate first
value y, take a suffix minimum over previous
last values x > y. A second pass takes a prefix
minimum over x < y with the reverse-continuity
reward. Both keep the residue. Also apply the
native reward to the original last-to-first
boundary when its values differ. A merge of
the two sorted lists locates all x = y transitions.
For these transitions advance the residue and
apply the reverse and carrier rewards together,
plus the native reward on the original boundary.
The strict inequalities matter. Permitting equality
in either unchanged transition would let a path
charge its final padding for a fictitious number
of repeats.

Each residue independently reuses the two interior
sweeps. The terminal comparator adds exact word
padding and the fixed map price. A tie uses smaller
native head count, then the ordinary form, then
smaller last position and residue. A tie within
a layer uses the smaller first position and then
the smaller predecessor position. Recover the plan
from right to left. When the two endpoints are
examined for equality both lists are still in their
original order. That test recovers the predecessor
residue. No third witness byte is required.

The [solver](../bench/vldb/unified/adaptive/matrix/position/prefix/repeats.rs)
takes O(n(1+s)) time. At maximum degree Δ it
requests at most n + s(2n + 17Δ + 72) dynamic
bytes beyond the existing arrays for ownership
and rank construction on the 64-bit test build.
This includes a saved ordinary order, two witness
bytes per state and slot, two i64 arrays and a
byte array per state, plus three vector headers
per state. The ordinary path runs first and releases
its own arrays before the second pass. With no
second pass its 2n + 17Δ bound still applies if
needed. The distinct-label census uses four scalar
u64 words. These bounds exclude allocator rounding
and fixed locals, and differ from measured peak RSS.

### Reader and byte grammar

An occurrence count keeps the physical slot count
n in the low bits. Bit 31 retains its revision 46
meaning. Bit 30 selects a bounded repeat map,
independently of the layout. The ordinary label
grammar keeps its complete u32 count. Older
readers reject a linked occurrence count because
the high bit makes it exceed the slot bound. The new
[map reader](../bench/vldb/unified/adaptive/packed/axis/links.rs)
checks n ≤ 256 through the column parser, n ≥ 2,
a nonempty set of repeat marks and zero tail bits.
Bit i−1 means that physical slot i takes its value
from slot i−1, starting at i = 1. Bits are packed
least significant first, in increasing byte order.
The map follows the width tag. Its M bytes count
as navigation. After it come exactly
ceil((n−popcount(map)) w / 64) little-endian u64
words of data. These words contain one fixed-width
displacement per equal run. Original base, span
and zero-padding checks apply to this shorter field.

A marked stream requires successive literals to
differ. The checked strictly separated pieces of
each peer reject every internal repetition.
Together these conditions make the map uniquely
determined by the physical sequence. A marked
fragment is rejected before any ordered answer
is returned if either check fails. The writer
emits only strictly profitable masks. Profitability
belongs to the selection policy and is unnecessary
for lossless reading.

**Rank synthesis.** Sort indices of the c stored
literals, breaking ties by index. Use the first
index in each tie group as the representative for
that rank. The compact prefix of a byte array
of length n receives c ranks. Scatter backward
from the last slot. Pass the same rank through
each copy and consume another rank at each
boundary. The next unread rank always lies at
or before the current output position, because
each remaining rank must have at least one slot.
Checking neighboring literal ranks for inequality
here is equivalent to comparing their original
offsets. The revision 46 inverse then restores
the logical peer rows. A rank probe uses a
representative **literal** index and never scans
the repeat map.

A linked fragment submits c indices to sorting.
Beyond the common representative and rotation
work it charges 2c + 2n transient positions,
including n backward writes. A plain fragment
retains the former 3n charge. Link validation
and expansion add 2M + c logical read bytes.
The active derived array bound for a leaf
is the sum of representative, bit-plane and
repeat-map bytes plus the largest n + c
temporary rank workspace of an individual part.
For a plain part take c = n and M = 0 in
these workspace bounds. This account excludes
vector headers and allocator overhead.

**Direct access.** The validation pass streams
the packed words once, checking the repeat map
and retaining the literal index, slot, value and
owner at the start of each selected interval.
A clipped interval can begin on a copy whose
predecessor was excluded. Its first value has
already been obtained during validation.
The original physical head has an unused byte
on the test platform. It carries the first
literal index there, keeping the head at 16 B.
Windows requesting virtual cuts use the physical
reader on every linked part. This permits only
adjacent slot advances inside a published head.

A linked part charges two reads of its repeat-map
bytes during parsing and validation, one for the
population count and one cached byte per group of
eight positions. A refill reads one map byte. A
new literal also reads one cursor byte and the
required width byte and one or two packed words.
A copy keeps the displacement and its index.
In reverse order the tournament key is the pair
(displacement, run number). After a copy this pair
is unchanged, and no other run moved. Every cached
winner therefore remains valid. The new ordinal
and owner are still delivered. Native order uses
the same copy mechanism without the tournament.

For k selected slots in r nonempty reverse
stretches with t copy refills, the validation
pass costs O(n). Afterward at most k−t terminal
changes propagate through a tree of height
ceil(log₂ r). The complete time bound is
O(n + k + (k−t) log(r+1)). These streams
still visit each returned occurrence and
charge its transient update. The direct degree
reader also uses this shortcut, including at
u64::MAX. It consumes one event per occurrence.
The measurements below cover scans and prefixes.
Degree semantics are checked separately in the
Rust test suite.

Cursor storage includes the repeat maps of
all checked parts even when a filter retires
one immediately. The sum bounds peak live
map bytes from above. The measured control
capacity also charges the sizes of the Rust
cursor and part records. A larger optional
field can raise that charge even on a query
using no repeat links.

### Independent checks

The [reference implementation](../bench/vldb/unified/adaptive/coalesced_check.py)
keeps every reachable pair of exact repeat count
and final value, including a full reconstruction
path. It explicitly prices every endpoint
combination. There are no modular state merges,
strict-prefix minima or in-place reconstruction
in that verifier. After rebuilding the physical
byte string, it predicts all native and reversed
intervals from explicit row sequences. For a
linked reverse tournament it removes each run
of identical adjacent values within a head before
checking sibling liveness and counting updates.
Stored byte checks still use full rows. The
independent upper bounds for early-stop queries
remain in force.

The Rust permutation tests compare 30,800 choices
of collection and prices with exhaustive orders
and both storage forms, then transpose the roles.
A separate Python test covers 2,058 combinations
of three lists and prices. The reader tests
exercise every displacement width, slot 255,
multiple complete alignment periods, inverted
ranks, byte-identical rewriting, duplicate source
rows, all six orders, exact and partial prefixes,
clipped starts, early exits, both degree directions
and malformed masks with valid checksums. They
include repeated extreme labels in fragments
with each of the three physical layout markers.
A second check pairs actual placements chosen at
different fees. Write W and Z for their range
score and body bytes respectively. If F₁ < F₂,
adding their two optimality inequalities gives
Z₁ ≥ Z₂. Substituting back gives

```text
F₁(Z₁−Z₂) ≤ W₂−W₁ ≤ F₂(Z₁−Z₂).
```

The [receipt test](../bench/vldb/unified/adaptive/test_coalesced.py)
checks both inequalities on every eligible build,
before combining any cases or prices.

The first standalone audit found that the
residue planner initialized input scores itself
and read a predecessor score while crossing
layers. The layer type now owns both the seed
and every matched and unmatched transition.
The outer procedure asks for a complete period
step, solves the interior and selects a terminal
state. The isolated structural audit and Clippy
then passed with no new exceptions. Repository
deslop retained its one baseline finding.

```text
Before
  planner → seed score cells
          → read costs and transfer between residues
  layer   → strict boundaries and list interiors

After
  planner → request one boundary step
  layer   → seed or combine strict and equal paths
          → solve list interiors
  planner → compare complete placements
```

### Results on the fixed-owner controls

Source `86c612c39e6b6bcdd8b0f218dc8e1763359381ab` produced
[39 ledgers](../bench/vldb/unified/adaptive/evidence)
using binary SHA-256
`032ca41d683a4e1df7425c16c28bfa9ef37aa37347513eb535de5f9aa4d0437c`.
There were 128 complete archive builds and
two readers, each with 768 full scans and
15,360 short requests. The raw ledgers matched
their gzip round trips and replayed answers.
Twenty overlapping zero-fee archives matched
revision 46 by digest. For each build the
same source, tree, projection policy and
occurrence owners apply across prices.
The two real inputs are training data. The
skew and wide stress controls have a million
rows each. File sizes here include the entire
numeric index. A shared RDF dictionary is
additional, unchanged across these arms.

**No savings appeared on either real input or
either million-row control.** At K = 128 and
K = 256 the local owner decisions left zero
profitable candidates even under the optimistic
repeat bound. This is visible in the
[training](../bench/vldb/unified/adaptive/evidence/coalesced-real-256-r4-v47.jsonl.gz),
[skew](../bench/vldb/unified/adaptive/evidence/coalesced-skew-256-r4-v47.jsonl.gz)
and [wide](../bench/vldb/unified/adaptive/evidence/coalesced-wide-256-r4-v47.jsonl.gz)
receipts. No variant here supports a general
storage or throughput claim.

The smaller constructed inputs do separate the
mechanisms. The numbers below use the occurrence
arms. Each cell includes every strip. The last
three columns in the second table sum the six
full scans for the [same placement](../bench/vldb/unified/adaptive/evidence/coalesced-witness-128-u4-v47.jsonl.gz)
before and after enabling links. Local read
bytes count logical accesses. They do not
estimate transferred cache lines or elapsed time.

| Case | K | F | Literal archive | Pack after placement | Joint archive | Copies | Map bytes |
|---|---:|---:|---:|---:|---:|---:|---:|
| [Rounded](../bench/vldb/unified/adaptive/evidence/coalesced-rounded-30-r1-v47.jsonl.gz) | 30 | 1 | 375,744 | 375,744 | 371,376 | 1,092 | 4,368 |
| [Pieces](../bench/vldb/unified/adaptive/evidence/coalesced-witness-128-r4-v47.jsonl.gz) | 128 | 4 | 177,188 | 177,188 | 175,140 | 3,328 | 4,096 |
| Transposed | 128 | 4 | 177,188 | 177,188 | 175,140 | 3,328 | 4,096 |
| Widely spaced subject IDs | 128 | 4 | 283,684 | 283,684 | 283,684 | 0 | 0 |
| Consecutive subject IDs | 128 | 4 | 93,220 | 91,172 | 91,172 | 4,096 | 4,096 |

| Case | Direct read bytes | Tournament updates | Inverse read bytes |
|---|---:|---:|---:|
| Rounded | 15,862,392 → 15,914,808 | 343,980 → 334,152 | 35,190,792 → 34,365,240 |
| Pieces | 19,848,192 → 18,946,560 | 678,144 → 618,240 | 54,956,544 → 49,614,336 |
| Transposed | 19,848,192 → 18,946,560 | 678,144 → 618,240 | 54,956,544 → 49,614,336 |
| Widely spaced | 21,135,360 → 21,135,360 | 561,408 → 561,408 | 67,464,192 → 67,464,192 |
| Consecutive | 18,674,688 → 17,187,840 | 646,656 → 572,928 | 48,445,440 → 49,127,424 |

The short reads show an additional loss. Over
the four K = 128 witnesses, including their
unchanged repair controls, 354 of 960 direct
requests consumed more local bytes and none
consumed fewer. Their total rose from 603,000
to 605,884. Inverse requests improved in
240 cases and worsened in 114. The total fell
from 11,412,702 to 10,617,414. Each linked
reader still validates a whole part before
returning a partial answer. At K = 30 only
four direct short requests changed, each
reading six additional bytes. A lower number
of winner changes alone is insufficient to
predict a lower total read count.

For the first three rows the joint solver
improved both the priced score and the stored
length over [packing afterward](../bench/vldb/unified/adaptive/evidence/coalesced-witness-128-p4-v47.jsonl.gz).
At fee one the K = 128 pieces and their
transpose retain ordinary storage. The largest
observed DP used 17 states with 6,860 requested
bytes under the array accounting above.

**Why the two ID spacings differ.** Each
128-slot strip of the final two cases has
112 distinct objects, 16 repeated adjacencies
and 15-bit object values relative to its
minimum. With subjects spaced by 2⁴⁰ the
ordinary subject carrier costs 752 + 216 + 16
bytes. Objects cost 240 + 752. After packing,
objects would tie the incumbent at 216 + 16
+ 752. The old choice therefore exposes no
repeated subject value. Consecutive subject
IDs change those ordinary alternatives to
112 + 216 + 16 and 240 + 0. The latter wins.
Its linked body saves eight bytes per strip.
This example motivates evaluating both
orientations before selecting one.

### Reproducing the placement and execution controls

Use Bash with an empty output directory `$new`
and a writable temporary directory `$scratch`.
The two pilot dumps follow the earlier folder
convention under `$registered_dumps`. Use
`--replay` directly on a checked-in `.jsonl.gz`
file to verify its recorded events.

The 30-slot witness prices native subject scans
at one and sets the remaining range prices to
zero. The other packets price all four range
counts equally at one. The `r` arm prices
actual storage during placement. At zero fee
it reproduces literal-only placement. The `p`
control first optimizes ranges, then encodes
runs only for strict byte savings. The `u`
control uses exactly the selected order of the
matching `r` arm and emits the ordinary body.
An independent digest of the complete physical
pair stream must match between `u` and `r`.
The implied ranks, copy map and packed words
are verified against the input before the
temporary archive is retired.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel48"
for k in 30 128 256
do
    modes=(r0 r1 p4 u4 r4)
    prices=(1 1 1 1)
    tags=(real skew wide)
    if [ "$k" = 128 ]; then tags=(witness real skew wide); fi
    if [ "$k" = 30 ]; then
        modes=(r0 p1 u1 r1)
        prices=(1 0 0 0)
        tags=(rounded)
    fi
    for mode in "${modes[@]}"
    do
        for tag in "${tags[@]}"
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = witness ]; then packet=(pieces transposed runslots compactids); fi
            prefix="$new/coalesced-$tag-$k"
            name="$prefix-$mode-v47.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel48" --caps "$k" --cases "${packet[@]}" --prefix-prices "${prices[@]}" --run-mode "${mode:0:1}" --run-fee "${mode:1}"
            python3 -B "$d/axis_panel.py" "$name" --replay
            bases=()
            if [ "$mode" = r1 ] || [ "$mode" = r4 ]; then bases=(r0); fi
            if [ "$mode" = r4 ] || { [ "$mode" = r1 ] && [ "$k" = 30 ]; }; then
                bases+=("p${mode:1}" "u${mode:1}")
            fi
            for base in "${bases[@]}"
            do
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$prefix-$base-v47.jsonl"
            done
        done
    done
done
```

## Revision 48. Which endpoint should carry physical occurrences?

A compact representation can be missed entirely if only
the previously chosen orientation gets to price it.
This experiment gives both endpoints the option to store
runs. It prices the unprojected leaf and each of its
two possible coordinate substitutions before any sibling
borrows a shared axis page. Only the winner needs a
physical order. Among all orders at that byte count the
winner minimizes the four range prices of revision 46.
The input partition and the file parser remain unchanged.

```text
Before
  ordinary matrix and literal owners → one local owner
  one local owner → paid run placement or literal order

After
  ordered rank lists for S and O → two scalar maximum repeat counts
  local IDs, S ranks, O ranks    → three independent owner comparisons
                                  → two exact page credits
  sibling plan                    → local or one projection per strip
  selected owner                  → cheapest order at its byte count
```

The [assignment](../bench/vldb/unified/adaptive/matrix/position/authority.rs)
fixes its pricing policy before making a
[projection offer](../bench/vldb/unified/adaptive/streamed/projection.rs).
Preparing under one policy and finishing under another
could invalidate the parent's admission proof.
The two local controls that price masks only *after*
ownership selection cannot participate in shared pages.
A first build left an unused preparation entry point.
The single preparation interface now takes the strategy
and owns both the offers and the eventual physical order.

### Maximum repeats and a single excluded terminal

For one orientation let each peer own a nonempty list
of distinct sorted carrier ranks. Independently permute
the list interiors. Let E be the maximum number of
adjacent equalities. Only list boundaries can match.
This unweighted objective is the tuple-ordering special
case already studied by [Bentley, Gibney and
Thankachan, ESA 2020, §5.2](https://drops.dagstuhl.de/storage/00lipics/lipics-vol173-esa2020/LIPIcs.ESA.2020.15/LIPIcs.ESA.2020.15.pdf#page=10).
[Cenzato and coauthors, Algorithm 1](https://arxiv.org/pdf/2212.01156#page=6)
also treat common labels across adjacent tuples,
including singletons. The question here concerns
the additional range objective at a whole-word byte
minimum, the bidirectional comparison and its interaction
with an existing pointwise page rule.

For the first j lists, every last letter attains the
prefix optimum except possibly one. Assume the claim for
j−1 and intersect its optimal last letters with list j.
The intersection is found by merging two sorted lists
while ignoring the previous exclusion.

* If it is empty, adding a match requires a previously
  suboptimal prefix. The optimum stays put and all
  current last letters can be used.
* Otherwise the optimum rises by one. A singleton
  necessarily attains it. For a longer list any matched
  first letter x permits every different last letter.
  Thus the only exclusion occurs with exactly one
  possible match x. It excludes x and costs at most
  one equality if x is required.

All last letters work for the first list. Induction
proves the procedure, which only needs the maximum,
one optional position and the first two matches.
Each list is scanned at most twice. Stable placement
of the input rank pairs into peer lists also takes
O(n) time. Do this independently for S and O. Since
a coordinate substitution is strictly increasing on
the active labels, both maxima remain exact in all
three coordinate systems. Only two bytes of maxima
must survive until a projection is selected. The
temporary array for one direction has n rank bytes
and a vector of at most n+1 machine-word offsets.
All-distinct and constant fields skip the sweep.

### Cheapest navigation at the minimum size

Write P(k,w) = 8⌈kw/64⌉ and M = ⌈(n−1)/8⌉.
The winning variable body for one carrier of width w
costs R(w) = min(P(n,w), M + P(n−E,w)).
An ordinary tie retains the literal form. Charge the
opposite alphabet and its irregular boundaries, then
compare against the other orientation and the existing
ordinary matrix. Equal prices keep the ordinary matrix
first and then prefer S to O. A constant column is
ineligible. These tie rules fix ownership before
optimizing ranges. Range prices do not decide among
equally small matrices or different page plans.

If a linked body wins, write c = n−E. The last
word allows the selected order to lose

```text
δ = floor(64 ceil(c w/64) / w) − c
```

equalities at unchanged byte cost. Every admissible e
satisfies E−δ ≤ e ≤ E. A width of one cannot win,
since M + 8 ≥ P(n,1). Thus δ ≤ ⌊63/w⌋ ≤ 31.
A literal winner uses revision 46 directly.

**State bound.** Set s = δ+1. Scale the range
prices by 257 and add one to the full native price,
as before. Write A, B, D, C for the resulting native,
reverse, exact peer and exact carrier prices.
For m lists put

```text
W = A h + B q + D d + C (n − e)
H = m(A+B+D) + n C
Λ = 1 + n(A+B+D+C).
```

All counts are at most n, hence 0 ≤ W < Λ.
Use the [revision 47 recurrence](../bench/vldb/unified/adaptive/matrix/position/prefix/repeats.rs)
with period s and an extra reward Λ for each
matched boundary. Its score omits the common H.
At termination restore H and add EΛ, obtaining

```text
T = (E−e) Λ + W.
```

Keep the minimum T for each last letter and residue.
Every continuation of a pair of partial paths with
the same terminal and residue adds the same score
and the same number of copies. A smaller partial
score therefore dominates a larger one for the
minimum T in that state. At the end no two different
admissible counts can have the same residue. An
inadmissible count cannot displace an admissible one
since it would cost at least sΛ. Discard every final
T ≥ sΛ and minimize T modulo Λ among the survivors.
The last position and residue break ties. This returns
the minimum W over **all** physical orders at the
minimum size, using the same canonical interiors
and predecessor witnesses. The `MaxRepeats` control
sets s to one, independently of the rounding tolerance.

The new recurrence takes O(ns) time and
s(2n + 17Δ + 72) requested dynamic bytes with
maximum peer degree Δ, including the three vector
headers per layer on a 64-bit target. It needs no
saved ordinary solution. A literal path may still
request 2n + 17Δ bytes. The maximum scaled price
digit Λ is below 2³⁵. Even charging n such rewards,
constant offsets and all range terms is safely
within i64 and below the 2⁵⁵ sentinel. These are
construction bounds. They exclude the separate
rank, marker, preflight and page-selection arrays,
fixed locals and allocator rounding.

### Sharpness for the residue rule

A [249-slot family](../bench/vldb/unified/adaptive/test_floor.py)
uses four labels and realizes every δ from 0 to 31
at w = 2. Let r = δ+1, a = (−3δ−5) mod 32 and
t = 249−3r−4−a. The first t lists are singletons
(3). For j from 0 through r set xⱼ = 3−(j mod 2)
and yⱼ = j mod 2. Append (xⱼ), then the two-element
list (yⱼ,xⱼ). After the last pair append (xᵣ),
then a alternating singletons starting at (0).

Each early pair gains one match exactly when reversed.
Neither of its possible endings equals the next x.
The final pair gains exactly one match in either order.
The t matches through the initial copy of (x₀) are
fixed. Thus E = t+r+1, c = 2δ+5+a, and c ≡ −δ
modulo 32. The linked cost 31+8⌈c/32⌉ is at most
63, below the 64 literal bytes. The cheapest word
count requires at least t+2 matches.

Use A = 1 alone before scaling. Each reversed pair
breaks three distinct native adjacencies. Every
optimal order reverses one early pair and leaves
the last sorted. Its h is four, and e = E−δ.
For any smaller positive period p ≤ δ, the count
e+p is feasible and ends at the same final
singleton. It is more expensive in native ranges
yet it wins the high digit in that residue. The
smaller period therefore discards every optimum.
This proves sharpness for this class of modular
merges. Other formulations may have different
state requirements.

There is a second trap. Immediately after the last
two-element list every optimum is δ+1 behind the
best prefix. It needs the next singleton to recover
one equality. Pruning a prefix solely because it
is more than δ behind the current leader fails
on every member of the family.

### How far can an alphabet estimate miss the projection credit?

Consider projecting one axis with d ≥ 2 distinct
labels, raw span z, raw width w, rank width
b = ⌈log₂ d⌉ and gap width g = bitlength(z−d+1).
Let W = P(d,g) be the former estimate of its
credit. Let T(v) = J + R(v) where J is the
opposite alphabet plus its boundary marks when
the projected axis is the carrier. Let A be the
best cost of the other two choices excluding W.
The ordinary bit planes ensure A ≤ J+Lb with
L = ⌈n/8⌉. The actual saving is

```text
D = min(W+A,T(w)) − min(A,T(b)).
```

A constant column has zero credit. Otherwise
D ≥ min(W,R(w)−R(b)) ≥ 0. In addition R(w) ≥ W,
since the number of literals c is at least d
and w ≥ g. Thus W−D ≤ R(b) ≤ 256. For the
other side, if A wins after projection, D ≤ W.
If T(b) wins, subtract W to obtain

```text
D−W ≤ max(0, min(Lb,R(w)−W) − R(b)).
```

At a fixed width w, the smallest possible span
is z₀ = max(d−1,2^(w−1)). Take g₀ equal to
bitlength(z₀+1−d). The right side only decreases
as g grows. An earlier proof check used w−1
for every w > b. That fails at w = b+1, for
example d = 128 and z = 128 give g = 1. Using
the exact minimum preserves the extremum below.
This correction only affects the exhaustive
inequality check. The producer and the byte
verifier always evaluate the observed span.
The [integer check](../bench/vldb/unified/adaptive/test_floor.py)
loops over 2 ≤ d ≤ c ≤ n ≤ 256 and b ≤ w ≤ 64,
using g₀ and dropping cases where
Lb−R(b) ≤ 120. The latter decreases with c.
Exactly one remaining tuple exceeds 120. It gives
n = 249, d = 33, c = 53, w = 63, g = 62
and an upper bound of 121.

Both extremes of **−256 ≤ D−W ≤ 121** are
attainable under the full matrix selector,
including its sparse repairs.

* In the 249-row example, subjects are consecutive.
  Objects have labels 0 through 31 and 2⁶².
  Use 53 successive equal runs of ranks 19j mod 33
  for j = 0,…,52. The first 37 runs have length
  five, the rest four. W is 256. The ordinary
  plane choice costs 192 more, below the 455
  bytes of an occurrence body. After projection
  the occurrence body costs 31+40 = 71, so the
  credit is 377. A single 255-byte page plus a
  64-byte call charge is affordable under D and
  would be rejected under W.
* With 256 consecutive subjects i, assign object
  rank (2i + ⌊i/128⌋ + 1) mod 256 and label the
  last rank 2⁶³+255, using the ranks themselves
  for the others. Both sums and differences
  with i modulo 256 are injective within each
  half. Each orientation and phase covers at
  most two edges, and either zero phase covers
  exactly one. A sparse repair must spend at
  least 256 bytes including its support count
  and any shift byte. The direct body costs
  2,048 locally and ranks cost 256. W = 2,048
  and D = 1,792. A single page costs 1,836.
  Naive admission predicts a 212-byte saving
  and would add 44 bytes.

These are per-strip examples. The
[Rust tests](../bench/vldb/unified/adaptive/diagnostics/relation.rs)
repeat both with S and O exchanged. They compare
the actual unprojected and projected images with
an independent invocation on explicitly remapped
rows, then query every order. Complete image checks
include the 20-byte header, 12-byte part header,
two 13-byte columns, one matrix tag and the
eight-byte checksum before comparing the
variable lengths above.

### A pointwise page guarantee can force a larger archive

An unrestricted sibling plan cannot grow. Every old
projection and every old local choice still has
a cheap enough representation at the same coordinates.
The old partition into pages therefore remains an
upper bound, including every checksum and descriptor.

The strict and call-priced policies ask for an extra
condition. A page costing P bytes must fit, together
with its extra call price α, in the smallest participating
strip credit. The reference for that credit is the
**new local** archive. A shorter local representation
can invalidate a previously admissible page.

Consider two consecutive strips with different predicates.
For rows i = 0,…,n−1 the subjects within one strip
are 0 through n−2 and then 2,047. Shift the second
strip by 2,048. Use d object ranks in the order
37j mod d for j from 0 through d−1. Emit each of
the first n−d in that order twice consecutively,
the rest once. Only the last rank changes as a
label, increasing by 1,024. Both rows of the table
give the S and O credits in bytes. The paired O
page is the old winner.

| n | d | α | Old local | New local | Old credits | New credits | O page | Old strict file | New strict file |
|---:|---:|---:|---:|---:|---|---|---:|---:|---:|
| 129 | 116 | 0 | 361 | 360 | 177, 160 | 184, 159 | 160 | 844 | 848 |
| 249 | 218 | 64 | 680 | 679 | 336, 304 | 344, 303 | 240 | 1,274 | 1,276 |

Local costs omit invariant bytes. The archive columns
include them. The exact old threshold P+α becomes
one byte too large in both cases. Separate S pages
cost 107 and 162 bytes per strip respectively.
They are the best remaining strict choices.
Unrestricted grouping still gives 844 and 1,274
bytes. The new strict guarantee is relative to its
own local control in each case.

The first attempted fixture used 256 strips with
one common predicate and overlapping object ranges.
The POS window ordering mixed their intended groups.
That case is retained as `interleave`. The two-strip
fixtures isolate the page decision by assigning
one predicate per strip. They exercise the existing
window construction and share all object IDs.

### Verification and controls

The [Python model](../bench/vldb/unified/adaptive/floor_check.py)
uses an explicit vector of best scores per terminal
for every list. It computes every attainable final
repeat count separately before selecting the
cheapest layout. It checks local and projected
rank assignments, rewrites every physical column
from raw triples and verifies both the projected
leaf and the reconstructed unshared file. A change
of projection can transfer mask bytes into or out
of navigation. If H is the net increase in mask
bytes, the payload saving must equal the raw credit
plus H. The archive verifier also checks the complete
navigation and framing change.

The Rust permutation enumerator checks 39,200
choices of list collection, width, demand and
count policy in both role directions. The
[additional tests](../bench/vldb/unified/adaptive/test_floor.py)
cover the last-letter exclusion, sharp periods,
orientation changes, credit extremes and lost page
eligibility. Cases include a full 255 possible copies,
u64 endpoint limits and maximum price digits.
The standalone analyzer, Clippy and repository
structural gate passed with no baseline additions.

Each experiment uses four policies on the same
immutable inputs. They share the repaired matrix
control and all prefix prices.

| CLI option | Policy | Owners and eligibility |
|---|---|---|
| `--compression o` | Literal | Original literal prices, all page controls |
| `--compression y` | KeepOwner | Minimum bytes for the former local owner, no pages |
| `--compression x` | MaxRepeats | Repriced owners and pages, require E whenever linked |
| `--compression z` | MinBytes | Identical byte minimum, admit every count in the last word |

The local comparison decomposes savings into
the gain at the previous owner and the additional
gain from allowing different owners. In the page
arms this decomposition is conditional on the
selected coordinate systems. The end-to-end
difference must include all shifts in page choices
and sizes. Between `x` and `z` the verifier checks
equal ownership digests and archive size, the same
framing and navigation totals and a weakly lower
range score under `z`. Sorted rows and work
counters are checked separately from file reads.

### Fixed diagnostic packet

The [receipt test](../bench/vldb/unified/adaptive/test_floor.py)
replays 48 compressed ledgers, with 340 archives on 20
case and cap combinations. It verifies the immutable inputs,
source revision, executable and matching controls. Every
archive has six ordered scans and 120 short requests with
both the inverse and physical reader. This gives 4,080
scans and 81,600 short requests. The paired answers,
checksums and independent byte reconstruction passed.
The full invocation below identifies the exact controls.
All numbers here are deterministic counters from the
local harness. Times and RSS in the ledgers describe
individual processes on a shared machine.

Savings are old bytes minus new bytes. The two local
columns add to the local change. The first keeps the
old owner and the second allows reassignment.
Unrestricted size includes all file structures in the
new unrestricted plan. The last three columns give the
complete archive changes from o to z. Negative values
are losses. Each row represents a separate build.

| Cap | Case | Local at owner | Local reassignment | Unrestricted size | Unrestricted saving | Strict saving | Strict + 64 saving |
|---:|---|---:|---:|---:|---:|---:|---:|
| 30 | rounded | 4,368 | 0 | 367,384 | 4,368 | 4,368 | 4,368 |
| 128 | citations | 0 | 8 | 889,275 | 938 | 661 | 8 |
| 128 | compactids | 2,048 | 0 | 91,172 | 2,048 | 2,048 | 2,048 |
| 128 | ontology | 0 | 0 | 222,089 | 4,372 | 2,519 | 150 |
| 128 | pieces | 2,048 | 0 | 160,548 | 2,048 | 2,048 | 2,048 |
| 128 | rebid | 0 | 4,096 | 114,212 | 6,144 | 6,144 | 22,016 |
| 128 | runslots | 0 | 0 | 266,276 | 1,024 | 1,024 | 1,024 |
| 128 | skew | 0 | 3 | 4,020,087 | 111 | 111 | 475 |
| 128 | transposed | 2,048 | 0 | 160,548 | 2,048 | 2,048 | 2,048 |
| 128 | wide | 0 | 0 | 8,179,919 | 335,703 | 426,160 | 193,548 |
| 129 | boundary | 0 | 2 | 844 | 0 | −4 | 8 |
| 129 | interleave | 0 | 0 | 87,700 | 0 | 0 | 0 |
| 249 | admission | 0 | 2 | 1,274 | 0 | 0 | −2 |
| 249 | slack | 0 | 1,636 | 26,116 | 1,636 | 1,636 | 1,636 |
| 249 | windfall | 0 | 0 | 923 | 242 | 242 | 244 |
| 256 | citations | 0 | 0 | 716,595 | 740 | 577 | 531 |
| 256 | excess | 0 | 0 | 4,378 | 0 | 0 | 0 |
| 256 | ontology | 0 | 0 | 188,280 | 3,411 | 2,521 | 4,082 |
| 256 | skew | 0 | 2 | 2,925,839 | 2 | 2 | 2 |
| 256 | wide | 0 | 0 | 7,573,268 | 520,571 | 566,167 | 660,853 |

On the two training dumps, 128-row local ownership
saves eight bytes combined. Unrestricted projection
saves 5,310 bytes while increasing total bytes read
over their fixed short requests. This is the effect
of a changed projection decision on the same data.
The million-row skew and wide cases also diverge.
At cap 128 the unrestricted savings are 111 and
335,703 bytes respectively. Wide has eleven short
byte losses and 109 gains. For strict sharing on
wide, twenty losses outweigh one hundred gains.
Bytes read rise from 4,531,502 to 4,910,153 over
those 120 requests even as the archive shrinks.

The next table covers the two training dumps only.
Each row aggregates 240 short requests for one cap
and one policy. Counts show **higher / lower** under z
against o. Unchanged pairs are omitted. Local reads
are modeled touches to the in-memory structures on
the physical reader. They are distinct from file bytes.

| Cap | Policy | Archive saving | Short file bytes | Byte counts | Seek counts | Local read counts |
|---:|---|---:|---:|---:|---:|---:|
| 128 | Local | 8 | 3,348,254 → 3,348,254 | 0 / 0 | 0 / 0 | 0 / 0 |
| 128 | Unrestricted | 5,310 | 3,609,291 → 3,706,546 | 47 / 33 | 17 / 12 | 26 / 47 |
| 128 | Strict | 3,180 | 3,207,173 → 3,190,085 | 11 / 35 | 11 / 8 | 16 / 30 |
| 128 | Strict + 64 | 158 | 3,338,864 → 3,338,378 | 0 / 2 | 0 / 0 | 0 / 2 |
| 256 | Local | 0 | 3,068,378 → 3,068,378 | 0 / 0 | 0 / 0 | 0 / 0 |
| 256 | Unrestricted | 4,151 | 3,144,403 → 3,259,956 | 91 / 11 | 11 / 10 | 18 / 76 |
| 256 | Strict | 3,098 | 2,860,177 → 2,841,135 | 17 / 53 | 17 / 8 | 21 / 49 |
| 256 | Strict + 64 | 4,613 | 2,918,659 → 2,894,650 | 14 / 56 | 22 / 8 | 14 / 56 |

The following paired counts include every packet
with the same higher / lower convention. Each row
has 2,400 short and 120 full requests. Both readers
use identical physical file schedules for each archive.
The call-priced guarantee compares with each arm’s
own local baseline. It cannot order two different
compressed policies.

| Change | Policy | Archive saving | Short bytes | Short seeks | Short local reads | Full local reads |
|---|---|---:|---:|---:|---:|---:|
| o → z | Local | 16,261 | 0 / 936 | 0 / 0 | 674 / 255 | 30 / 36 |
| o → z | Unrestricted | 885,406 | 178 / 1,150 | 76 / 96 | 547 / 652 | 39 / 57 |
| o → z | Strict | 1,018,272 | 86 / 1,296 | 70 / 90 | 560 / 708 | 42 / 60 |
| o → z | Strict + 64 | 895,087 | 32 / 1,388 | 414 / 8 | 625 / 795 | 42 / 66 |
| x → z | Local | 0 | 0 / 0 | 0 / 0 | 29 / 1 | 30 / 0 |
| x → z | Unrestricted | 0 | 0 / 0 | 0 / 0 | 46 / 2 | 54 / 0 |
| x → z | Strict | 0 | 0 / 0 | 0 / 0 | 43 / 3 | 54 / 0 |
| x → z | Strict + 64 | 0 | 0 / 0 | 0 / 0 | 30 / 3 | 42 / 0 |

The last-word choices in z reduce the priced range
score compared with x at exactly the same archive
sizes and owners. That score measures interval demand.
The physical reader can pay more for the associated
order. For example, the 128 strips of `slack` take
up to 32 states under z. Their total local score drops
from 6,464 to 512, with a measured change in actual
work. The table includes all cases and reports the
physical local reads as a separate quantity.

| Policy | Score x → z | Full local reads x → z | Short local reads x → z |
|---|---:|---:|---:|
| Local | 7,854,433 → 7,843,870 | 2,796,955,827 → 2,798,344,791 | 13,157,999 → 13,163,403 |
| Unrestricted | 7,655,780 → 7,641,899 | 1,869,455,325 → 1,871,498,133 | 5,540,095 → 5,546,397 |
| Strict | 7,531,879 → 7,518,368 | 1,876,444,563 → 1,878,423,597 | 5,887,562 → 5,893,642 |
| Strict + 64 | 7,690,150 → 7,679,030 | 2,204,303,325 → 2,205,784,251 | 8,133,064 → 8,138,580 |

The packet deliberately includes stress cases,
two caps on each training dump and repeated synthetic
inputs. Its sums are diagnostic and supply no estimate
of the prevalence of these changes on arbitrary RDF.

### Reproduction

Run in Bash on source `f0a418638ccd1f90aefd5aa827a71a7e1adc9946`.
Use an empty output directory, the same registered
training dumps and the same Rust version and flags.
The later receipt commit adds a test for these
specific captures. For one existing capture use
`--replay` with its `.jsonl.gz` path. For a
comparison pass the corresponding control with
`--against`. A complete reproduction uses the
following packet.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel49"
for k in 30 128 129 249 256
do
    prices=(1 1 1 1)
    case "$k" in
        30) tags=(rounded); prices=(1 0 0 0) ;;
        128) tags=(witness real skew wide) ;;
        129) tags=(boundary interleave) ;;
        249) tags=(challenge); prices=(1 0 0 0) ;;
        256) tags=(excess real skew wide) ;;
    esac
    for policy in o y x z
    do
        for tag in "${tags[@]}"
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = witness ]; then packet=(pieces transposed runslots compactids rebid); fi
            if [ "$tag" = challenge ]; then packet=(admission windfall slack); fi
            prefix="$new/minimum-$tag-$k"
            name="$prefix-$policy-v48.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel49" --caps "$k" --cases "${packet[@]}" --prefix-prices "${prices[@]}" --compression "$policy"
            python3 -B "$d/axis_panel.py" "$name" --replay
            bases=()
            if [ "$policy" = y ]; then bases=(o); fi
            if [ "$policy" = z ]; then bases=(o y x); fi
            for base in "${bases[@]}"
            do
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$prefix-$base-v48.jsonl"
            done
        done
    done
done
```

## Revision 49. When does sharing an axis waste space?

A pure predicate strip previously had to borrow an external
page to replace an endpoint by dense ranks. That page merged
all participating (ID, strip) incidences. It could reject a
missing ID before a strip was read. It also tied both the
encoder and the reader to a group of siblings.

This experiment moves the two *rank decisions* into the
part. Each part may replace S, O or both by local coordinates.
It retains a single physical relation. The carrier, if
present, serves both directions. The result applies also to
leaves with several predicates. A group of G owners using
the earlier incidence format costs at least 12 + ⌈G/8⌉
bytes more than a feasible local replacement under the
current 256-row limit. The proof below permits a different
carrier after substitution.

```text
Before
  Up to 64 pure strips
    → choose disjoint groups and one S or O projection per group
    → external (ID, owner) incidences + local ordinal leaves
    → support page → selected leaf → direct or inverse scan

After
  One strip at a time
    → S and O supports + ranked edge lists
    → choose ordinary matrix, S events or O events
       × raw or private S
       × raw or private O
    → one self-contained leaf → direct or inverse scan
```

“Private” means a support used within one part. It has no
security meaning. Four prices affect the selected order
at minimum size, using the exact method of revision 48.
The local plan has no incidence pages, page lookups or
cross-strip dependency. A short query that used to fail
in the incidence page can now reach a leaf. This tradeoff
is measured separately.

The compression components have precedents.
[Vigna](https://arxiv.org/pdf/1206.4300#page=3)
describes the low fields and unary high positions of
Elias–Fano.
[Ottaviano and Venturini](https://homepages.dcc.ufmg.br/~mirella/DCC851/Exemplos%20Artigos/ottaviano-SIGIR2014-bestpaper.pdf)
use local coordinate ranges with partitioned Elias–Fano.
[Pibiri and Venturini](https://pages.di.unipi.it/pibiri/papers/TOIS17.pdf#page=10)
investigate common dictionaries for clustered lists.
[BtrBlocks](https://www.cs.cit.tum.de/fileadmin/w00cfj/dis/papers/btrblocks.pdf#page=2)
selects encodings for chunks. The questions here concern
the finite cost of eliminating a shared directional
dependency and which physical occurrence carriers survive
that change. No priority claim attaches to a gap code,
dictionary indexing or independent per-column selection.

### One support, three possible roles

Input is the same strict SPO stream, with full-width
unsigned IDs and unchanged strip boundaries. Each predicate
part has n rows in 1 through 256. A support contains d
distinct labels in order x₀,…,x_{d−1}. A private support
stores a sorted coordinate map. It may also contain events
in rank space. Recovering an ID from any event then uses
that same map. A matrix part still stores one relation.
An event part still has only one carrier.

Put q = d−1, yⱼ = xⱼ−x₀−j for 1 ≤ j ≤ q, and g = y_q.
If d = 1 or g = 0 the old sorted alphabet is implicit,
and raw event displacement equals event rank. Keep the
old representation. Otherwise choose

```text
ℓ = min(62, floor(log₂(max(1, g/q))))
h = floor(g / 2^ℓ)
B = q(1+ℓ) + h − 1
U = ceil(max(0, B−12) / 8)
```

The [support encoder](../bench/vldb/unified/adaptive/packed/axis/dictionary.rs)
writes q low fields in order with ℓ bits each. It sets
unary marks at positions j−1 + floor(yⱼ / 2^ℓ) after
those fields. The last mark is fixed at q+h−1 and
omitted. This removes the first zero gap and the final
one without losing intermediate equal gaps. Low width
62 suffices to keep h ≤ 509 for all d ≤ 256. In the
clamped two-label case h ≤ 3.

The old 13-byte column header supplies the first ID
in eight bytes. Tag 65+ℓ occupies the formerly invalid
range 65 through 127. The little-endian count word
stores d−1 in bits 0–7, h in bits 8–16, role in bits
17–19 and the first 12 tape bits in bits 20–31.
Role zero means sorted labels, roles 1, 2, 3 mean
ascending, cyclic and general event orders. Adding
three to the event role enables the repeat mask.
Seven is invalid. The enclosing part already gives n.
Only U bytes follow for the remainder of the map.
A carrier appends its mask, if any, then packed rank
words in the existing order. Its word width uses d.
The physical costs include the full 13-byte frame
even when the tape ends inside the count word.

Headers with the old tags retain their meaning.
An older reader rejects a new field. The prototype
changes no production format or default. Checks on
open include support limits, mark cardinality, canonical
width, monotone gaps, endpoint overflow, zero padding,
valid event rank range and a four-word certificate
that *every* declared rank occurs. Both the direct
reader and the inverse reader validate the event order.
A valid reserialization is byte identical.

### The incidence-page inequality

For a group of G strips let Q = Σ dᵢ, L be the least
label, H the greatest and t the largest zero-based owner
of H. The previous format encodes the increasing integers
G(x−L)+i. The final gap after subtracting positions is
g = G(H−L)+t+1−Q. If gᵢ is the individual support
gap in strip i, then Σ gᵢ ≤ g. Each minimum is at least L,
and the G−1−t strips after t miss H. This accounts for
the possibly incomplete last row of the incidence grid.

Let b be the former page width. Its bit count is
F = Q(1+b)+floor(g/2ᵇ) and the charged page is
P = 12 + ⌈F/8⌉, including the checksum. Define
Fᵢ = dᵢ(1+b)+floor(gᵢ/2ᵇ). Then Σ Fᵢ ≤ F because
the sum of floors cannot exceed the floor of the sum.

For each owner, f(v) = qᵢ(1+v)+floor(gᵢ/2ᵛ) changes
by qᵢ−⌈floor(gᵢ/2ᵛ)/2⌉ on increasing v by one.
This difference is monotone. The selected ℓ minimizes
f on 0 through 62. The old width cannot exceed 63
since Q ≥ G and g < G·2⁶⁴. At b = 63 the clamp can
cost at most one bit because floor(gᵢ/2⁶²) is at most
three and qᵢ ≥ 1 on a nondense support. Hence
Bᵢ ≤ Fᵢ−b−2+[b=63]. If Bᵢ > 12, padding the tail
costs at most seven bits, so 8Uᵢ ≤ Fᵢ−7.
A shorter tape, a dense support or one label costs
zero tail bytes. In all cases

```text
8Uᵢ ≤ Fᵢ − min(7,Fᵢ)
P − Σ Uᵢ ≥ 12 + ceil(Σ min(7,Fᵢ)/8) ≥ 12 + ceil(G/8).
```

Keep every previously chosen operation on ranks, owner,
boundary vector and order. The private replacement of
the projected side can execute it exactly at this cost.
The opposite side may keep its old raw choice. Any
unprojected part can also reproduce its former local
choice. Since actual selection minimizes over these
candidates, all these inequalities survive reassignment.
The old tree, fixed-width descriptors and checksums
have the same sizes. Thus substitution subtracts at least
the sum of the group bounds from the complete archive,
even against the unrestricted optimum on the same strips.
In particular, a full scan saves every old axis-page
seek. Any request is covered against the local unshared
control on the same plan. A comparison against the
projected file requires the measured probe traffic.

This statement is specific to the incidence page storing
all (ID, owner) pairs. A format that identifies equal
supports across strips or stores a small common superset
once need not have that cost. The theorem cannot rule out
an advantage for those forms of sharing.

### Two limits on which carriers can win

For sorted labels put w = bitlength(g). Let W be their
former tail cost of 8⌈dw/64⌉ bytes. For 1 ≤ w ≤ 63,
the feasible low width w−1 gives B ≤ qw. At w = 64
width 62 gives B ≤ 63q+2 ≤ 64q+1. The carry into
whole tail bytes therefore still saves at least
min(W, floor((w+12−[w=64])/8)) bytes. Every nondense
sorted alphabet strictly shrinks. One byte is sharp.
With 64 labels and final gap one, the old tail costs
eight bytes, the new one seven.

For an event owner with d ≥ 2 put b = bitlength(d−1)
and L = ⌈n/8⌉. The ordinary matrix can keep the same
two supports and use Lb bytes for bit planes with the
same boundary marks. An unlinked ordinal event stream
takes 8⌈nb/64⌉ bytes. Its gain against this candidate
is at most six bytes for 1 ≤ n ≤ 256, and at most zero
when n is divisible by eight. The sharp maxima by
b = 1,…,8 are 0, 0, 2, 0, 4, 4, 6, 0. They follow
by enumerating n modulo 64, as both terms increase
by 8b on adding 64. Ordinary wins ties. At full 128-
or 256-row single-predicate leaves, a private carrier
in the unrestricted local portfolio must therefore
have *links*. This limits the usefulness of alphabet
substitution alone. It also isolates the contribution
of the physical order and repeat mask.

### Construction, opening and charged work

The ranked edge lists, repair search, shape costs,
two maximum repeat counts and final order computation
are unchanged. Per side the builder also computes U
from d and the observed endpoints. An ordinary
placement pays the cheaper sorted support plus the
matrix for one relation. An event placement on side j
pays the cheaper of R(w) and U+R(b), where w is the
raw span width and R denotes the minimum whole-word
event body including any profitable repeat mask
from revision 48. It adds the opposite support and
opposite boundary marks. The two ablations allow the
private choice only for sorted columns or only for
event columns. The unrestricted local arm admits both.
A constant side cannot carry events. All prices include
a fixed frame even when a field has no payload.

For d nonconsecutive labels, construction and cold
support validation each take O(d) word operations
on this fixed-width ID machine. The decoder borrows
the tail and materializes d offsets, charging 13+U
input bytes, d buffered values and 8d dynamic bytes.
There is no second copy of the support tape on open.
A direct rank-to-label lookup reads an eight-byte
offset. Seek in that support takes O(log d) probes.
A direct event scan charges one offset lookup per
stored ordinal literal, plus one per literal reached
again during cursor traversal. It still validates
all n slots. A short filtered request may pay for
a support it ultimately drops. The control-space
bound includes these charged transient supports.

For the inverse route an ordinal event owner can
install the validated ranks without sorting or
building representative pointers. It uses n bytes
of scratch during rank restoration. A raw owner
with c literal positions still requires n+c bytes.
Both restore copies, logical list order and rank
planes. The occupancy check uses four stack words.
The dynamic estimates exclude stack, allocation
headers and unused allocator slack. Actual process
RSS remains in the ledgers. Local work is a model
of logical accesses. It does not count hardware
cache misses or instruction cycles.

There is no wildcard RDF value reserved by the
encoding. The common materialized constructor
accepts sorted rows with repetitions, whereas the
streamed path requires a strict set. Both endpoints
support the full unsigned range. This experiment
checks the six physical orders, prefix answers and
the two exact degree projections on selected leaves.
It makes no claim for a complete SPARQL engine,
HTTP timing or fully warm and cold device behavior.

### Independent checks and matched controls

The [Python enumerator](../bench/vldb/unified/adaptive/private_check.py)
builds the entire gap tape as one integer, including
the final high bit, before deleting the known marker.
For each part it tries all combinations of role and
support ownership. It regenerates the columns from
the input and checks every persisted byte against
the measured archive. Its direct-query forecast
includes the extra ID reads for ordinal carriers,
mask reads, charged support buffers and complete
opening of a filtered leaf. It partitions every
available private event candidate into four cases.

1. The ordinary bit planes cost no more.
2. The raw event field costs no more.
3. A cheaper shape, the opposite direction or a tie
   rule defeats this event field.
4. The private event field wins.

The first applicable case is counted. Only the
unrestricted local choice admits all four outcomes.
The [integer tests](../bench/vldb/unified/adaptive/test_private.py)
check all 54,240 nonempty groups of one through four
ordered owners with supports drawn from four values.
They also check wide supports and up to 64 owners,
every feasible rank width, the low-width fold and
every supported cardinality ending at the maximum
64-bit ID. The [Rust tests](../bench/vldb/unified/adaptive/packed/tests/inline.rs)
round-trip 16,320 cardinality and gap-scale pairs
with ordered lookup, links, ordinal recovery,
byte-for-byte serialization and independent corruption
checks. The [leaf oracle](../bench/vldb/unified/adaptive/leaf_check.rs)
checks both endpoint roles, six orders, five cursor
modes, suffixes, both degree marginals and exact
inverse opening on the ablations.

Three fixtures share the same degree distribution
in 256-row strips. In `rankgroups` the first 128
owners pair off with 64 distinct keys. The rest
repeat a sequence of 64 keys twice. Multiply all
key ranks by 37 modulo 128. The owner stride is
two, the carrier stride is 2⁴⁸. The mask therefore
leaves 192 literals. Their seven-bit words cost
168 bytes, plus 32 mask bytes. The ordinary bit
planes would cost 224 bytes. `rankmirror` reverses
the roles and `rankdense` uses consecutive labels.
All three have 128 pure strips. Consecutive
strips have disjoint intervals in each coordinate.
An initial fixture reused the same object interval.
The existing OPS fallback mixed eight predicates per
strip. Those controls are retained as `rankmix` and
`densemix`. The first smoke check also caught a
Python variable collision between the ordinal flag and
the list of positions. It mispriced the predicted
packed reads. Separate names and the physical byte
check now cover both raw and ordinal events.
A second replay failure charged no scratch to
ordinary private fields. They also retain label
buffers. The forecast now charges these fields
on the same basis as event fields. Two tests
caught a changed return type in the old occurrence
checker. A separate method on the optional private
selector restores the previous scalar interface.

The first 73-row witness, `rankpatch`, assigns
object (37i mod 65)·2⁴⁹ to subject i, up to the
strip origins. A rank
stream takes 64 bytes against 70 for seven bit
planes. The earlier permutation repair finds a
67-byte ordinary matrix. The observed gain is
therefore three bytes. Retain that control.
In `rankgap` replace 37 with 2. The repair
no longer beats the planes, so the six-byte bound
is attained. Both cases use 128 distinct predicates
to keep the strips independent of object overlap.

### Twenty-seven pairs of data and strip capacity

The [raw results](../bench/vldb/unified/adaptive/evidence/)
use the prefix `inline-` and suffix `-v49.jsonl.gz`.
The [receipt tests](../bench/vldb/unified/adaptive/test_private.py)
bind all 56 ledgers to revision
`e1f453e32bc6eca9b8fbc3436a0ee935ee96f0d2` and binary
`11b7701860eeeeed5bfa373ec2e13619e3cd83aeb0e9627f084592338794a191`.
The two real inputs are the small training graphs.
The two million-row cases, skew and wide, expose
opposite ID distributions. Several inputs recur with
different caps. The totals count the complete packet
including those repetitions. Do not extrapolate these
totals to the full WDBench source.

The prices were (1,1,1,1) except (1,0,0,0) at caps 30
and 249. Each packet has five fresh controls under
the minimum-size order of revision 48, including
the repaired matrix, plus the repaired matrix and
local occurrence placement under each of three
private policies. All 297 images were built anew.
All 100 pre-existing control images retained their
SHA-256 digests. No build wrote scratch data or an
additional edge stream. Each image answers the same
six full orders
and 120 short requests by both inverse and direct
paths, for 74,844 requests in total.

Z is the unshared control. Late and Strict use its
unrestricted and strictly priced incidence pages.
L permits local alphabets only for sorted labels.
E permits them only for events. The combined
choice permits them in either role. These are archive bytes, including
internal framing and navigation. Dictionary bytes
are common across layouts on a given input and
excluded. The last column counts **parts** with
ordinal carriers under the joint choice.

| Case and cap | Z | Late | Strict | L | E | Both | Ordinal parts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| rounded 30 | 371,376 | 367,384 | 370,284 | 349,536 | 371,376 | 349,536 | 0 |
| rankgap 73 | 81,444 | 78,628 | 78,628 | 76,964 | 76,196 | 76,196 | 128 |
| rankpatch 73 | 81,444 | 78,628 | 78,628 | 76,580 | 76,196 | 76,196 | 128 |
| citations 128 | 983,530 | 889,275 | 907,511 | 857,034 | 982,049 | 856,723 | 48 |
| compactids 128 | 91,172 | 91,172 | 91,172 | 91,172 | 91,172 | 91,172 | 0 |
| ontology 128 | 243,672 | 222,089 | 224,688 | 213,546 | 243,621 | 212,820 | 109 |
| pieces 128 | 175,140 | 160,548 | 160,548 | 156,708 | 175,140 | 156,708 | 0 |
| rebid 128 | 132,132 | 114,212 | 114,212 | 110,628 | 132,132 | 110,628 | 0 |
| runslots 128 | 283,684 | 266,276 | 266,276 | 261,412 | 283,684 | 261,412 | 0 |
| skew 128 | 4,283,546 | 4,020,087 | 4,043,970 | 3,598,607 | 4,268,899 | 3,598,385 | 39 |
| transposed 128 | 175,140 | 160,548 | 160,548 | 156,708 | 175,140 | 156,708 | 0 |
| wide 128 | 8,640,090 | 8,179,919 | 8,179,919 | 8,023,338 | 8,640,089 | 8,023,333 | 2 |
| boundary 129 | 1,002 | 844 | 848 | 820 | 1,002 | 820 | 0 |
| interleave 129 | 99,876 | 87,700 | 90,260 | 86,532 | 99,876 | 86,532 | 0 |
| admission 249 | 1,640 | 1,274 | 1,274 | 1,248 | 1,640 | 1,248 | 0 |
| slack 249 | 26,116 | 26,116 | 26,116 | 26,116 | 26,116 | 26,116 | 0 |
| windfall 249 | 1,178 | 923 | 934 | 1,136 | 894 | 894 | 2 |
| citations 256 | 814,938 | 716,595 | 724,760 | 689,720 | 813,249 | 689,427 | 23 |
| densemix 256 | 83,620 | 83,620 | 83,620 | 83,620 | 83,620 | 83,620 | 0 |
| excess 256 | 4,378 | 4,378 | 4,378 | 4,378 | 4,378 | 4,378 | 0 |
| ontology 256 | 211,757 | 188,280 | 189,257 | 180,804 | 211,703 | 179,508 | 99 |
| rankdense 256 | 41,508 | 41,508 | 41,508 | 41,508 | 41,508 | 41,508 | 0 |
| rankgroups 256 | 165,412 | 156,708 | 156,708 | 154,020 | 165,412 | 150,948 | 128 |
| rankmirror 256 | 165,412 | 156,708 | 156,708 | 154,020 | 165,412 | 150,948 | 128 |
| rankmix 256 | 198,308 | 198,308 | 198,308 | 183,076 | 198,308 | 183,076 | 0 |
| skew 256 | 3,230,253 | 2,925,839 | 2,937,006 | 2,671,180 | 3,209,772 | 2,670,826 | 60 |
| wide 256 | 8,234,140 | 7,573,268 | 7,573,268 | 7,494,973 | 8,234,140 | 7,494,973 | 0 |

The [training header](../bench/vldb/unified/adaptive/evidence/inline-real-256-b-v49.jsonl.gz)
also records the dictionary and the original four-order
A snapshot for each pilot. Following the initial
comparison above, A includes its manifest. The combined
choice includes the entire archive and the same charge
for the dictionary. This measures storage on identical
ID streams. The prototype consumes the IDs directly.
These are small input sizes and do not establish a
result for the complete dataset or service.

| Input at cap 256 | Triples | A native total | Common dictionary | Both with dictionary | Total bytes per triple |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ontology | 71,496 | 1,101,370 | 219,531 | 399,039 | 5.581 |
| Citations | 352,807 | 3,612,279 | 155,204 | 844,631 | 2.394 |

The combined local archive totals
25,734,639 bytes. Of its
3,087,269 bytes saved relative to Z,
1,590,833 are available with the
old assignment intact. Another
1,496,436 require reconsidering
the carrier. The changed assignment affects
3,544,313 rows. This includes
6,258 from matrices to
events, 1,233,170 from events
to matrices and 2,304,885
between event directions. Freezing the carrier
would miss these alternative representations.

The joint choice improves by only 10,745
bytes over L and by 3,038,085 over E.
The difference between these ablations has a
structural explanation. Of
149,274 candidate ordinal
fields, 136,244 lose to bit
planes or tie them, 12,079 then
lose to the raw carrier or tie it, and
57 lose on placement.
Only 894 win,
including 315 without links.
The two supports are encoded privately together in
50,952 parts.

### File reads and early rejection

The table compares the same combined local archive
against each control. Required is the measured lower
bound using the number of pages and total owners per
image. It rounds once per archive after imposing one
byte per group, so it can be weaker than summing
each group's ceiling. Call price uses 64 byte
equivalents per seek. The last column sums saved
seeks across six complete direct scans per archive.

| Reference | Initial bytes | Saved | Required | Smaller | Equal | Total seeks saved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Local | 28,821,908 | 3,087,269 | 0 | 22 | 5 | 0 |
| Late | 26,790,835 | 1,056,196 | 251,251 | 22 | 5 | 115,962 |
| Strict | 26,861,337 | 1,126,698 | 352,859 | 22 | 5 | 162,858 |
| Call price | 27,527,680 | 1,793,041 | 145,821 | 22 | 5 | 67,302 |

The change avoids all 19,327
unrestricted pages. The following rows each compare
3,240 direct short requests. More and
Less count increases and decreases in transferred
bytes. Loss bytes and Extra seeks sum only the
positive differences. Worst is the largest single
increase in bytes. Seek losses count requests.

| Reference | Old bytes | Both bytes | More | Less | Loss bytes | Worst | Extra seeks | Seek losses |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Local | 32,059,390 | 31,059,190 | 0 | 2,634 | 0 | 0 | 0 | 0 |
| Late | 33,488,611 | 31,059,190 | 254 | 2,380 | 458,255 | 12,981 | 1,083 | 53 |
| Strict | 30,899,310 | 31,059,190 | 337 | 2,297 | 431,327 | 10,229 | 0 | 0 |
| Call price | 31,334,515 | 31,059,190 | 137 | 2,497 | 185,101 | 6,805 | 0 | 0 |

All 337 byte regressions against Strict coincide
with an earlier page rejection. The real inputs at both
caps account for 89 regressions
in 480 requests, with
6,031,220 versus 6,166,354 bytes.
Their local files together shrink from
2,253,897 to 1,938,478
bytes against Z. This exposes the navigation benefit
of retaining information outside the leaf, even
where the information costs space.

### Local work

Here each row compares Z and Both. The suffix
`_physical` denotes the direct path. Reads count logical
in-memory bytes. Buffer counts cumulative positions,
and Sort counts positions ordered. Worse counts
requests with a larger value in the preceding pair.
The control and candidate complete the same queries.
The sums include unchanged work from the cursor and
the merge queue.

| Task | Reads Z | Reads both | Worse | Buffer Z | Buffer both | Worse | Sort Z | Sort both | Worse |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| scan | 9,468,763,131 | 4,157,488,545 | 6 | 160,176,325 | 143,324,293 | 54 | 44,116,367 | 26,801,105 | 6 |
| scan_physical | 2,895,653,463 | 2,171,346,513 | 48 | 81,842,305 | 101,401,147 | 120 | 29,720,654 | 21,395,918 | 36 |
| peek | 351,591,181 | 130,122,076 | 858 | 7,393,247 | 6,272,183 | 1,222 | 1,835,486 | 788,356 | 120 |
| peek_physical | 13,799,851 | 13,911,327 | 2,322 | 233,164 | 1,947,864 | 2,631 | 75,718 | 53,517 | 101 |

The largest estimate for auxiliary cursor control
increases from 56,188 to 69,337 bytes on full direct
scans and from 20,000 to 44,080 on short direct
requests.
Every private map is charged even when it is decoded
for a predicate excluded by the request. A smaller
file can still require more local work or peak memory. These are single-host diagnostics with
no inference about wall time, physical cache misses
or tail latency.

### Reproduction

Run in Bash on source `e1f453e32bc6eca9b8fbc3436a0ee935ee96f0d2`.
Use an empty output directory, the same registered
training dumps and the same Rust version and flags.
The later receipt commit adds a test for these
specific captures. For one existing capture use
`--replay` with its `.jsonl.gz` path. For a
comparison pass the corresponding control with
`--against`. A complete reproduction uses the
following packet.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel50"
for k in 30 73 128 129 249 256
do
    prices=(1 1 1 1)
    case "$k" in
        30) tags=(rounded); prices=(1 0 0 0) ;;
        73) tags=(rankgap) ;;
        128) tags=(witness real skew wide) ;;
        129) tags=(boundary interleave) ;;
        249) tags=(challenge); prices=(1 0 0 0) ;;
        256) tags=(ranks excess real skew wide) ;;
    esac
    for policy in z l e b
    do
        for tag in "${tags[@]}"
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = witness ]; then packet=(pieces transposed runslots compactids rebid); fi
            if [ "$tag" = challenge ]; then packet=(admission windfall slack); fi
            if [ "$tag" = rankgap ]; then packet=(rankgap rankpatch); fi
            if [ "$tag" = ranks ]; then packet=(rankgroups rankmirror rankdense rankmix densemix); fi
            menu=(--private "$policy")
            if [ "$policy" = z ]; then menu=(--compression z); fi
            prefix="$new/inline-$tag-$k"
            name="$prefix-$policy-v49.jsonl"
            nice -n 15 python3 -B "$d/axis_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel50" --caps "$k" --cases "${packet[@]}" --prefix-prices "${prices[@]}" "${menu[@]}"
            python3 -B "$d/axis_panel.py" "$name" --replay
            bases=()
            if [ "$policy" != z ]; then bases=(z); fi
            if [ "$policy" = b ]; then bases=(z l e); fi
            for base in "${bases[@]}"
            do
                python3 -B "$d/axis_panel.py" "$name" --replay --against "$prefix-$base-v49.jsonl"
            done
        done
    done
done
```

## Revision 50. Can the stored events count a join without a merge?

A query selects two predicates and one endpoint for
each. Let A(x), B(x) be the multiplicities of label x
on those two legs. The output includes the ordered
union of supported labels with their two masses, its
count and digest, the number with both masses positive
and Σ A(x)B(x). This is the two-pattern bag join
count with independent other endpoints. It does not
evaluate arbitrary filters, repeated variables within
a leg or a complete SPARQL algebra.

The ordinary handler reconstructs the relation and
projects each requested degree sequence. The direct
reader of revision 41 uses run ends for one side.
For the opposite side it merges all nondecreasing
stretches of the carrier. When a stretch contains
a run of repeated values linked as in revision 47,
the tournament can leave its winner in place.

Revision 49 makes a second operation possible on
an ordinal carrier. The dictionary gives the exact
universe of stored codes. Even a raw carrier with a
narrow displacement may have a small enough universe
to use the same operation. Accumulate the weights by
code and resolve IDs once per nonzero bin at output.
Validation still resolves each new literal to check
the physical edge order. One pass over the codes can
run concurrently with that validation, or the reader
can observe the number of descents before deciding
whether to read the codes once more.

```text
Before
  Bound the request → read one validated leaf
    → owner ends → peer masses
    → carrier descents → ordered merge → carrier masses
    → global ordered union of weighted labels

After
  Same bounds, pages, validations and peer masses
    → sufficient initial budget → count during validation
    → uncertain → collect heads and count descents
      → certified → retire heads → replay codes into bins
      → otherwise → original ordered merge
    → same ordered union and weighted products
```

Direct aggregation using encoded IDs is established.
[Nowakiewicz et al., BIPie](https://assets.contentstack.io/v3/assets/bltac01ee6daa3a1e14/blt201e363ef92220da/677bcdf45832aa9545255b5e/research-paper-bipie-fast-selection-and-aggregation-on-encoded-data-using-operator-specialization.pdf#page=4)
index arrays by group IDs and consult the dictionary
at output. [Polychroniou and Ross](https://www.cs.columbia.edu/~orestis/damon19.pdf#page=5)
use group IDs to address aggregate states.
[Lee et al.](https://www.vldb.org/pvldb/vol7/p1355-lee.pdf#page=4)
study joins on compressed values including differences
between encodings.
[SingleStore](https://docs.singlestore.com/db/v10/create-a-database/columnstore/encoded-data-in-columnstores/)
documents runtime decisions by encoding and distinct
count. Here the question is narrower. Can a validated
bidirectional stream fund a switch, including a
possible second pass, under four simultaneous resource
bounds on each request? The result below is relative
to this implementation of a run tournament. It gives
no universal implementation or speed bound.

### Four ways to consume a carrier

A part has n ≤ 256 rows, d ≥ 2 distinct carrier IDs
and c literals, d ≤ c ≤ n. The repeat mask uses
m = ⌈(n−1)/8⌉ bytes if present and zero otherwise.
For literal width w it uses W = 8⌈cw/64⌉ bytes of
words. Each non-copy stores a new code and a copy
continues the preceding literal. Equal adjacent
literals are invalid when there is a mask. Without
a mask there is one literal per row.

For a private ordinal field the universe size D is d.
For a raw width w ≤ 8 use D = 2ʷ. Raw fields wider
than eight bits always keep their tournament.
The [counter path](../bench/vldb/unified/adaptive/packed/margins/group.rs)
allocates exactly D zeroed bytes. Collect the length
of the current literal, including any following
copies. On transition, add the pending weight to
the corresponding counter using a checked wider
intermediate. Flush the final weight once. Every
valid carrier has at least two labels, so even
256 rows give at most 255 at any one position.
The [validator](../bench/vldb/unified/adaptive/packed/axis.rs)
checks the ordinary support and order constraints.
No count is emitted before it succeeds. Invalid
codes and overflowing counts are rejected.

Increasing code order is increasing ID order. The
flush partitions the slots into disjoint intervals,
so a counter equals the exact local multiplicity.
A raw gap emits the first ID plus its displacement.
An ordinal uses its validated support once for
each nonzero counter. Counts meet outside the leaf
only after restoring global IDs. This avoids an
assumption that two local codebooks agree. The
other requested margin uses the same run lengths
as before. A duplicated query leg aliases the same
result. Unrequested parts still pass validation.

Let r be the number of maximal nondecreasing
stretches, including the first. Put

```text
r₀ = ceil(c/D) if linked, and 1 otherwise
accept(t,j) iff  D ≤ n  and  D ≤ 20t  and  D + min(D,c) + j < n + 2t.
```

Every linked stretch contains at most D literals
because adjacent literals differ and never decrease
within a stretch. Hence r ≥ r₀. The predicate
accept(t,j) is monotone in t for fixed j,
and accept(t,t) implies accept(t,0). The following
choices leave storage and physical reads unchanged.

* Runs always uses the old tournament.
* Histogram uses a table whenever the universe
  fits in 256 codes, even if the use is expensive.
* Static uses a table only if accept(r₀,0) holds.
* Adaptive starts as Static. After validation
  it may instead retire the provisional heads
  if accept(r,r) holds, debiting each of the r
  provisional heads already buffered. This second decision
  replays the packed codes and mask. It neither
  repeats the dictionary lookups made during
  validation nor reopens the image.

### Per-request accounting

The same predicate, descriptor inference, page
selection, owner mass output and data validation
are common to all four choices. So are any
decoded private supports and masks. Compare the
additional work of reducing one selected carrier.
Let H be the capacity of the head vector, H ≥ r.

| Charge | Runs | Count during validation | Count after validation |
| --- | ---: | ---: | ---: |
| Extra ordered positions | c if r > 1, else 0 | 0 | 0 |
| Buffered positions | n + 2r − 1 | D + d | D + d + r |
| Auxiliary heap bytes | 16H + 4r | D | max(16H,D) |
| Counter writes | 0 | D + c | D + c |
| Counter reads | 0 | D + c | D + c |
| Extra ordinal offset bytes at output | 0 | 8d | 8d |
| Extra code replay bytes | 0 | 0 | 5 + W + m |

Raw offsets require no dictionary reads. The table
lists the ordinal case for that row. The provisional
heads are dropped before allocating any delayed
table. The estimate charges heap payload, with
vector capacity for heads. It excludes stack,
allocator bookkeeping and any internal allocator
rounding. The existing merge charges positions
admitted to the order operation. Each provisional head is charged to
both buffered positions and peak capacity even
when the tournament never opens. Counter writes
include zero initialization. They are exposed
separately from read estimates.

The acceptance test covers the first three
rows because d ≤ min(D,c) and 20r ≤ 16H+4r.
For local reads the merge charges at least
10n bytes, one winner key and a two-byte root
per slot. A direct count adds D+c counter reads
and at most 8d bytes at output. This is at most
10n. For the delayed case r ≥ 2 because acceptance
changed. The initial tournament settles r−1
nodes with two valid children, costing 4+16
bytes each. Each of c literal advances or
retirements requires at least one further
settle, costing at least four bytes. Every
copy keeps its current winner. The following
bounds include the second code pass.

```text
5 + W + m ≤ 12 + c + ceil(n/8)
D + c + 8d + 5 + W + m ≤ n + 10c + 12 + ceil(n/8)
                       ≤ 10n + 4c + 20(r−1).
```

The second inequality uses c ≤ n and r ≥ 2.
Packed refills by the tournament are additional
slack. Summing over selected parts preserves the
read, buffered and ordered bounds. Taking the
maximum with unchanged shared storage preserves
the peak. This proof covers Static and Adaptive
relative to Runs on **each request to the same
archive**. It leaves branch cost, allocation time,
additional counter writes and actual cache misses
unconstrained. An unrestricted histogram can
lose even in these metrics. A shorter local
reduction does not prove an end-to-end speedup.

A counter execution takes O(n+D) work, including
one validation pass and at most one additional
code pass. The tournament takes O(n+c log r).
This change adds no stored bits, construction pass,
degree directory, external sort or operator spill.
Peak external query traffic and the global frontier
are determined by the unchanged scheduler.

### Controls and independent predictions

The [proof checker](../bench/vldb/unified/adaptive/histogram_check.py)
regenerates each event order from SPO and splits on
strict descents. For a linked field it drops equal
neighbors before sorting a list of literal events
with their run indices. The surviving sibling sets
of that order give exact match and duel counts
independently of the Rust winner tree. The mask,
packed word boundaries and ordinal flag give the
exact charges for both refills and a delayed pass.
The checker also computes the largest simultaneously
live label support, including ordinary fields on
unrequested predicates in an opened strip.

The [physical simulator](../bench/vldb/unified/adaptive/degree_check.py)
propagates requested legs through descriptors,
shared pages, duplicate legs and nonoverlapping
coordinate intervals. The [ledger checker](../bench/vldb/unified/adaptive/degree_panel.py)
matches both outputs and traffic to raw degree
counts, including the digest of all mass pairs.
It checks that the local reads outside the event
reduction agree across the four paths. It also
subtracts exactly the inverse cost of generating
ranks. If l raw literals remain after deducting
ordinal literals, the inverse route sorts l and
buffers n + 2l + expanded slots + representatives
− ordinal keys + reordered slots across its
opened carriers. Private support buffers apply
equally on both routes.

The [small tests](../bench/vldb/unified/adaptive/test_histogram.py)
enumerate 12,276 encodings of short tapes over
three possible IDs, including links and partial
requests. The [Rust checks](../bench/vldb/unified/adaptive/packed/tests/group.rs)
exercise narrow and wide raw fields, dictionary
ranks, 255-fold multiplicity, unsigned extremes,
partial orderings and all four decisions. An
initial witness 0,1,2,3,0,1,2 was expected to
switch after collecting two heads. The test
failed because the seventh row already covers
the early table. It remains an early-control test.
With the unlinked four-bin stream 3,1,0,1,2,
the three provisional heads give 4+4+3 positions
against 5+6−1. Rejecting the switch is essential.
Appending 3 equalizes the two charges and permits
a delayed table.

Six additional controls have 128 strips, one
distinct dense owner per edge and predicate 13.
Each strip has a disjoint range on either side.
Owners are in the object role. The physical
subject sequence in that order is given up to
a strip origin.

* At cap eight, `stair8` uses 33 times
  1,2,3,4,5,6,7,0. One descent and eight
  keys require 256 bins in the raw field.
* At cap sixteen, `stair16` uses 17 times
  the even keys followed by the odd keys.
* At cap 256, `links16` uses
  5⌊i/8⌋ mod 16. The companion `linkswide`
  multiplies this result by 2⁴⁸.
* At cap 256, `links32` uses ⌊i/4⌋ mod 32.
  This was intended to require a second pass.
  Instead c = 64 already certifies r₀ = 2,
  so the initial test succeeds. Retain it to
  show why the repeat mask matters.
* The companion `links32late` at cap 256 uses
  5⌊i/8⌋ mod 32. It has one literal per key,
  so r₀ = 1 before the reader sees five runs.

These controls deliberately give the query both
self-joins and disjoint ranges. Every case uses
the most frequent predicate paired with itself
and the next most frequent if present, breaking
ties by ID. Each pair exercises all four choices
of bound endpoint.

### Results across fixed images

The [captures](../bench/vldb/unified/adaptive/evidence)
`hist-*-v50.jsonl.gz` comprise 34 complete ledgers
with 33 pairs of case and strip capacity. Each
uses five Z archives and two B archives. Z prices
the old event layouts without private supports.
B admits private supports on both sides. Each of
the 189 overlapping builds matches the SHA-256 of
its revision 49 archive. The six new controls add
42 archives. The binary SHA-256 is
`5d8cfe6dbc3f6036b137f5714453a15b39ab51b601ce1a7797b4db5935b983af`.
The capture process, including two raw controls
for the operator, issues 1,400 requests per method.
Its totals repeat the same graph across layouts.
They do not estimate the frequency of queries in a
production workload.

| Reader | File bytes | Local bytes read | Buffered positions | Ordered positions | Peak run heap B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reconstruct | 1,331,594,124 | 34,540,297,248 | 929,599,748 | 178,907,604 | — |
| Infer and reconstruct | 956,493,676 | 18,394,402,009 | 627,719,169 | 194,079,554 | — |
| Runs | 956,493,676 | 6,503,626,485 | 375,020,562 | 162,963,086 | 5,468 |
| Histogram | 956,493,676 | 6,174,225,733 | 372,934,664 | 160,314,202 | 4,756 |
| Static | 956,493,676 | 6,450,227,173 | 373,032,001 | 162,522,698 | 5,468 |
| Adaptive | 956,493,676 | 6,368,186,588 | 372,226,261 | 161,904,886 | 5,128 |

Of 27,449 tables admitted by Histogram, Static
certifies 8,288 during validation. Adaptive adds
5,093 decisions after collecting 245,939 heads.
It reads 623,469 bytes on the second passes,
writes 1,540,197 counter bytes in total, reduces
local reads on 252 requests and reduces peak run
heap on 189. Neither certified path increases any
of the four bounded measures on any request.
Histogram attains a smaller total of local reads
but increases them 15 times, increases buffered
positions 128 times and increases peak run heap
40 times.

The next table isolates the local occurrence layout
and reports local read bytes. The training rows
combine Ontology and Citations at caps 128 and 256.
The rows overlap.

| Archive and graph | Requests | Runs | Histogram | Static | Adaptive |
| --- | ---: | ---: | ---: | ---: | ---: |
| Z training | 24 | 339,501,047 | 338,196,416 | 339,501,047 | 339,047,204 |
| B training | 24 | 271,857,991 | 236,433,144 | 266,388,821 | 244,185,213 |
| B Ontology 256 | 8 | 36,947,830 | 23,900,501 | 36,111,720 | 24,801,189 |
| B Citations 256 | 4 | 115,579,839 | 107,949,927 | 114,019,608 | 108,248,394 |
| Z stair8 | 4 | 102,460 | 132,412 | 102,460 | 102,460 |
| Z links32late | 4 | 1,846,812 | 116,892 | 1,846,812 | 140,316 |

On B training the second decision enables 1,068
of 1,515 uses. On Z training all 21 require it,
with little effect on the total. The wide raw
carrier blocks a table in many ordinary cases.
The result supports composition of a local
codebook with this operator on the two training
graphs. A general elapsed-time claim does not
follow. Of 1,400 sequential single-sample pairs
on the shared host, Adaptive takes longer in 590,
including three on `links32late` in the Z layout
shown. The measurements do not control cache state
or isolate the host. No claim is made for HTTP,
cold storage, WDBench or the production query engine.

### Reproduction

Run in Bash on source `5544c1da3241ea06a8a30a192369b2302fca2413`.
Use an empty output directory, the same registered
training dumps and the same Rust version and flags.
The later receipt commit adds a test for these
specific captures. For one existing capture use
`--replay` with its `.jsonl.gz` path. A complete reproduction uses the
following packet.

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel51"
for k in 8 16 30 73 128 129 249 256
do
    prices=(1 1 1 1)
    case "$k" in
        8) tags=(stair8) ;;
        16) tags=(stair16) ;;
        30) tags=(rounded); prices=(1 0 0 0) ;;
        73) tags=(rankgap) ;;
        128) tags=(witness real skew wide) ;;
        129) tags=(boundary interleave) ;;
        249) tags=(challenge); prices=(1 0 0 0) ;;
        256) tags=(links ranks excess real skew wide) ;;
    esac
    for policy in z b
    do
        for tag in "${tags[@]}"
        do
            packet=("$tag")
            if [ "$tag" = real ]; then packet=(ontology citations); fi
            if [ "$tag" = witness ]; then packet=(pieces transposed runslots compactids rebid); fi
            if [ "$tag" = challenge ]; then packet=(admission windfall slack); fi
            if [ "$tag" = links ]; then packet=(links16 linkswide links32 links32late); fi
            if [ "$tag" = rankgap ]; then packet=(rankgap rankpatch); fi
            if [ "$tag" = ranks ]; then packet=(rankgroups rankmirror rankdense rankmix densemix); fi
            prefix="$new/hist-$tag-$k"
            name="$prefix-$policy-v50.jsonl"
            nice -n 15 python3 -B "$d/degree_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel51" --cap "$k" --cases "${packet[@]}" --prices "${prices[@]}" --aggregate "$policy"
            python3 -B "$d/degree_panel.py" "$name" --replay
        done
    done
done
```

## Revision 51. Which absent edges can the directory prove?

Private supports eliminate the old pooled page
but move its negative membership tests inside
the strip. In revision 49, 337 of 3,240 short
requests read more file bytes than the strict
projected layout. Can the local representation
recover any of those savings at the old size?
A complete answer needs both file traffic and
the additional cost of reading a summary.

A child descriptor has three lower bounds,
three upper bounds and its byte length. A
constant predicate occupies two equal words.
Even with no repeated endpoint, the height of
a strip subtree already limits its length. This
revision spends part of that redundancy on
an occupied grid. An adaptive choice can give
more resolution to one axis, split the space
between several axes or represent correlations.
One diagonal with dense marginals demonstrates
why the last choice matters.

```text
Before
  Strict SPO → adaptive windows → one local relation per strip
      → 64-way directories with length and three intervals
      → interval overlap → ordered candidates → leaf readers

After
  Same adaptive windows and byte-identical local relations
      → compute seven occupied grids during strip construction
      → accumulate an exact union per open depth
      → retain one chosen summary in each 56-byte child record
      → interval overlap → test the clipped box
      → fewer or equal candidates with unchanged lower keys
      → same merge and direct or reconstructed leaf readers
```

This builds on established forms of filtering.
[Sidirourgos and Kersten](https://ir.cwi.nl/pub/21383/)
index cache lines by small bit vectors.
[Chovanec and Krátký](https://ceur-ws.org/Vol-471/paper14.pdf#page=4)
describe the Signature R-tree with a per-dimension
summary hierarchy. Their ESR-tree trades a separate
structure for the capacity lost to signatures.
[Šidlauskas et al.](https://heltzi.github.io/publications/ltree.pdf#page=1)
use geometric cuts to remove empty corners of
bounding boxes. In RDF, [Zou et al.](https://www.vldb.org/pvldb/vol4/p482-zou.pdf#page=5)
combine signatures in a tree and aggregate
edge labels for gStore.

The question here is how to vary a summary's
coordinates, dimensionality, scale and available
bits at every child while maintaining exact
occupancy upward. A parent can choose a joint
grid even if every child writes only a marginal.
A fixed memory state per open depth permits
that independence without revisiting a child.
The space claim is relative to revision 49's
existing records. A smaller directory might
use those same bits to reduce storage instead.

### Record layout and capacity proof

The [builder](../bench/vldb/unified/adaptive/paged/build.rs)
accepts this option on the private local layout
with K ≤ 256. Ascending distinct SPO is required.
There is no external support page. The footer
starts with `TLMASK01`. The [reader](../bench/vldb/unified/adaptive/paged/read.rs)
also accepts the earlier files under their
original identifiers. No production format or
default changes.

For a part of n ≥ 1 edges an ordinary placement
is always available. The predicate, count, two
13-byte support frames and one shape tag take
39 bytes. Two raw sorted support tails take at
most 16n bytes, even with 64-bit IDs and word
rounding. A position layout can use one owner
boundary vector and at most eight opposing
planes, costing at most 9⌈n/8⌉ bytes.
The minimum-size choice thus costs at most
39 + 16n + 9⌈n/8⌉ ≤ 64n. A complete leaf
uses at most 28+64K bytes, including checksum.
A subtree of height h has at most 64ʰ leaves
and at most (64ʰ−1)/63 internal nodes, each
at most 64·56+8 bytes. Therefore the byte
length is strictly below 2¹⁶·64ʰ.

For 0 ≤ h ≤ 6 let W = 16+6h. The
[record](../bench/vldb/unified/adaptive/paged/screen.rs)
stores the length in the low W bits of its
word. The next two bits identify a constant
field, preferring P, then S, then O, or
indicate no constant. The next four bits give
the tag. The remaining 42−6h bits hold the
low part of the summary. When any field is
constant its original upper word stores the
high part instead. Thus the budget B ranges
from 6 to 106 bits. A decoder restores that
upper endpoint from its lower endpoint first.
The parent consumes the same 56 bytes and
retains fanout 64. Higher records keep the
original representation.

Tag zero stores no mask. Tags 1 through 7
select nonempty subsets of S, P and O by bits
0, 1 and 2. For t selected axes the mask
concatenates t marginal vectors of m = ⌊B/t⌋
bits, in S, P, O order after omitting unselected
axes. Tags 11, 13, 14 and 15 select joint cells
on the axes in the three low bits. Each uses
m = ⌊B^(1/t)⌋ buckets per selected dimension
and a single mask of mᵗ bits. The first selected
axis varies fastest. All unused bits are zero.
The decoder checks these restrictions, lengths,
bounds, nonempty active masks and occupancy at
both extremes of every represented axis. As
elsewhere, the checksum detects accidental
corruption. An untrusted producer could lie
about an interior bit and recompute a checksum.
Authenticating an untrusted file would require
additional protection or a reconstruction pass.

### Exact merging while the parent changes shape

For interval [a,b] and radix m ≥ 2 choose
the least q such that

```text
floor(b / 2^q) − floor(a / 2^q) < m.
```

A value x maps to ⌊x/2ᵠ⌋ − ⌊a/2ᵠ⌋.
For m = 1 set q = 64. All unselected axes
have this radix. A shift of 64 uses wider
arithmetic. For m ≥ 2, start at the bit
length of ⌊(b−a)/m⌋. Every smaller shift
fails. The initial difference is at most m,
so one further halving, if needed, reduces it
to at most ⌈m/2⌉ < m.

When a child joins a parent, each interval
can only grow and the available bits can
only decrease. A field constant in the parent
is constant in all of its children. The identity
of the reused word can change without affecting
this argument. For any fixed shape the radix
therefore never grows. A coarser dyadic interval
is an exact union of aligned finer intervals.
Every occupied child cell maps to exactly one
parent cell, including a cell clipped at either
bound. Its lower corner suffices as the image
representative. OR over these images gives
precisely the occupied cells of the union.
This also holds between a partly accumulated
parent and its enlarged successor.

The [constructor](../bench/vldb/unified/adaptive/paged/screen/build.rs)
holds seven alternatives for each pending
aggregate. Three unary masks have B bits each.
Three square grids and one cube use their own
maximum radices. Unary masks reproject into
any requested marginal allocation by the same
monotonicity. In particular, no parent depends
on its children's **serialized** choices.
Once merged, a child's alternatives can be
discarded. A closed parent starts the same
process at the next level. Above height six
all lesser summaries are final.

For N input rows and L = ⌈N/K⌉ strips,
there are 7N deposits. A union visits at most
2·7·106 occupied cells, including changes to
the earlier aggregate. Four marginal candidates
may visit at most (2+2+2+3)·106 additional
unary cells. All other candidate masks are
already available. The fixed-size choices and
fanout give O(N+L) additional work. Counters
charge every projected cell, candidate tested
and deposited row per mask. If the final carry
fills a root, its computed choice has no parent
record. It costs work but no serialized bits.
The state holds six open unions and one current
summary in a 1,360-byte heap allocation on the
tested host. Stack temporaries and allocator
rounding are additional. The original strip
and tree buffers, external sort count and
temporary files are unchanged.

### Choosing the retained summary

Independently draw j from 0 through 255 per
axis and use xⱼ = a + ⌊j(b−a+1)/256⌋. Consider
all seven equally weighted nonempty choices of
fixed coordinates. Every such set is a prefix
in some order. For an unconstrained directory
the acceptance score is F = 7·256³. For a
marginal candidate, let yᵢ be the number of
sample keys in occupied bins, or 256 for an
omitted axis. Its score is

```text
(256+y₀)(256+y₁)(256+y₂) − 256³.
```

For a joint grid, project the occupied cells
onto each fixed subset, count each projected
cell once and add the product of its masses.
Unconstrained or omitted axes contribute 256.
For a clipped cell [l,r) in one dimension of
length z = b−a+1, its mass is
⌈256(r−a)/z⌉ − ⌈256(l−a)/z⌉.
The score counts all accepted combinations
exactly without visiting 256³ virtual keys.
The [geometry](../bench/vldb/unified/adaptive/paged/screen/geometry.rs)
uses 128-bit integer intermediates, including
when z = 2⁶⁴.

Try tags 1,2,4 for One, add 3,5,6,7 for Axes,
use 11,13,14,15 for Joint and concatenate Axes
and Joint for Best. Start with the empty tag
and replace it only on a strictly lower score.
All choices are independent at fixed byte cost.
Best minimizes the sum of these per-record
scores over the eleven candidates and the empty
tag. This objective assumes a uniform local
workload, including keys absent from the term
dictionary. It weights every rejection equally,
without conditioning on earlier tests or the
number of bytes below the child. It gives no
optimality guarantee on a real request packet.

### Ordered delivery and measurement

An ordinary bounds test precedes the summary
test. Intersect the bounds with the fixed
coordinates and half-open range of the request.
Skip an unchanged box. On each represented
axis the remaining bins form a contiguous run.
For a joint grid, if the run starts at f,
has length l and uses stride t, form the integer

```text
2^(ft) (2^(lt)−1) / (2^t−1).
```

Multiply the three factors. Every exponent
is a unique mixed-radix cell number, so the
product has no carries and fits within 106
bits. Intersect the product with the summary.
For marginal sets each individual intersection
must be nonempty. A matching edge necessarily
survives each test. Rejecting a subtree never
changes the output. A surviving subtree keeps
its original lower key and byte offset.
Consequently the same heap order is valid in
all six permutations and for early termination.
Degrees and reachability in this revision can
read the descriptor but do not use its filter.

For a complete traversal with a whole-strip
buffer each directory and leaf is read at most
once. Deleting empty subtrees can only reduce
these reads. For a first-answer seek let g be
the least qualifying key and let L be its
unique leaf. Every surviving node with clipped
lower bound below g must be processed before g.
The path to L survives. At a key tied with g,
the heap breaks ties by unchanged byte offset.
If the reader can deliver g directly on opening
L, no outstanding key is below g. Removing
empty subtrees preserves that condition. If it
cannot, inserting g into the heap gives priority
(g, start of L). Only earlier ties can then be
opened before g. Since other answers exceed g,
they cannot introduce a new competing priority.
This proves the same physical bound for the
tested seeks. For an empty result the complete
traversal argument applies. These bounds cover
file reads at batch K. Smaller refill batches
and other early stops have correctness tests
but no general repeated-read claim here.

The reader charges eight local bytes per
covered length and another eight for a reused
upper word, including inactive summaries.
This is an accounting charge on top of file
bytes already read. It excludes arithmetic
time, memory hierarchy effects and actual
storage-device traffic. The size of a
rejected subtree is only an upper bound on
savings. Later bounds and earlier answers
may have suppressed part or all of it.

The [independent model](../bench/vldb/unified/adaptive/screen_check.py)
constructs each subtree directly from the
original rows. It enumerates bucket tuples and
the 256 sampled keys per dimension. It does
not reuse a child summary, the shift formula,
the mixed-radix multiplication or the inverse
mass formula. Starting from the plain image,
it predicts every changed byte, including
checksums. For early seeks it finds the
winning key and leaf directly in the raw
data and simulates lower keys up to that
winner. The [panel](../bench/vldb/unified/adaptive/screen_panel.py)
checks every byte during capture and records
both hashes, expected costs, file traffic and
per-operation answers. The [small Rust cases](../bench/vldb/unified/adaptive/paged/tests/screening.rs)
also cover zero rows, one leaf, partial and
full carries, truncation, repeated input,
reversed input, maximum IDs and small batches.

### Evidence and limits

The [15 captures](../bench/vldb/unified/adaptive/evidence)
`screen-*-v51.jsonl.gz` use binary SHA-256
`fa0be5d1e0eb7c384d59765701eea5bd8f95954dc2a3e3046e52ea8acb65ec55`.
There are 31 combinations of input and cap
with five choices per combination. Each of
155 fresh images serves six full scans and
120 short requests per route. The two routes
cover direct physical order and inverse
reconstruction. This gives 1,860 full scans
and 37,200 short requests. All matched the
raw sorted answers and both routes matched
the same physical predictions. The [receipt
test](../bench/vldb/unified/adaptive/test_screen.py)
also matches all 27 old local image hashes,
request sequences and file costs.

On the matched subset each choice occupies
25,734,639 bytes for 5,294,396 rows counted
with repetition across caps. The strict
projected reference uses 26,861,337 bytes.
There are 32,587 descriptors, 30,342 with a
spare word. Best keeps 31,944 active masks,
including 2,785 joint, for 3,229,548 occupied
or empty bit positions allocated to summaries.
Its constructor deposits 37,060,772 row
projections, maps another 17,943,187 occupied
cells and evaluates 358,457 candidates.
Summed single-process build times on this
shared host were 1.004 s for Plain and 1.482 s
for Best. No extra bytes were spilled.

Each row below covers the same 3,240 matched
short queries on the direct route. A win or
loss compares file bytes with Strict at the
same query. No arm issues more seeks than
Strict on this sample.

| Directory | File bytes | Seeks | Wins | Losses | Local bytes read |
| --- | ---: | ---: | ---: | ---: | ---: |
| Strict projected reference | 30,899,310 | 28,793 | — | — | 6,341,042 |
| Plain | 31,059,190 | 23,100 | 2,297 | 337 | 13,911,327 |
| One | 29,088,092 | 21,008 | 2,388 | 246 | 18,327,751 |
| Axes | 28,628,001 | 20,611 | 2,417 | 217 | 17,748,926 |
| Joint | 28,866,214 | 21,776 | 2,388 | 246 | 19,159,866 |
| Best | 27,300,093 | 20,223 | 2,449 | 185 | 17,374,844 |

Best cuts file bytes on 493 requests relative
to Plain and increases none. It recovers 152
of the 337 losses against Strict. In 11 further
losses it narrows the gap. Summing only excess
bytes on losing requests gives 431,327 for
Plain and 130,116 for Best. The 3,452 rejected
subtrees contain 41,826,501 bytes but avoided
file transfers total only 3,759,097 bytes.
Choosing the cheapest measured alternative
separately for each request gives 26,943,762
bytes, improving 109 times on Best. That
counterfactual requires foreknowledge and
does not charge storing multiple directories.

The cost of examining the extra information
is material. Best charges 5,762,048 metadata
bytes. On the direct route it increases local
read charges on 3,145 requests and increases
elapsed time on 2,443. On the inverse route
local reads fall from 130,122,076 to 108,784,088
in total but rise on 2,890 requests. Avoided
restoration dominates the total there. Across
the six direct full scans, file bytes remain
154,407,834, while local bytes read rise from
2,171,346,513 to 2,174,367,105. Repeated input,
uncontrolled cache state and shared-host
single timings preclude throughput claims.

| Input | Cap | Plain file B | Best file B | Strict losses before → after | Plain local B | Best local B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Ontology | 128 | 1,107,842 | 1,006,288 | 30 → 8 | 636,076 | 704,012 |
| Citations | 128 | 2,142,620 | 1,964,743 | 26 → 13 | 752,699 | 1,186,564 |
| Skew | 128 | 2,761,400 | 2,270,043 | 26 → 12 | 988,995 | 1,293,602 |
| Wide | 128 | 4,963,938 | 4,303,530 | 45 → 24 | 2,122,925 | 2,385,714 |
| Ontology | 256 | 1,135,874 | 945,245 | 18 → 0 | 1,411,380 | 1,381,827 |
| Citations | 256 | 1,780,018 | 1,627,944 | 15 → 8 | 758,782 | 1,088,883 |
| Skew | 256 | 2,443,116 | 1,949,134 | 18 → 6 | 1,052,179 | 1,249,718 |
| Wide | 256 | 5,926,716 | 4,435,500 | 45 → 0 | 3,357,863 | 3,395,920 |

The [four additional controls](../bench/vldb/unified/adaptive/evidence/screen-control-256-v51.jsonl.gz)
use 32,768 rows each and K = 256. A diagonal
with constant predicate and dense endpoint
marginals prevents any marginal admission.
Joint and Best save all 24 miss reads, a total
of only 1,608 bytes. With eight predicates
and a crossed object pattern, Axes rejects
32 subtrees but saves no file reads. Joint and
Best each save 86,208 bytes. Sparse gaps with
stride 255 and the entire unsigned range give
no file savings at all, despite active joint
masks on all 130 nonroot descriptors in each
case. All four controls increase local reads.
Together they rule out recommending unconditional
directory screening on the strength of its
aggregate file savings.

### Reproduction

Use source `8c29c25fe91da6ce779b023b722b121aa3f0ee53`
and an empty output directory. The receipt commit
adds the matched test against the revision 49
ledger hashes. `--replay` also accepts gzip
captures. To reproduce all cases in Bash use

```sh
d=bench/vldb/unified/adaptive
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel52"
for k in 30 73 128 129 249 256
do
    prices=(1 1 1 1)
    case "$k" in
        30) tags=(rounded); prices=(1 0 0 0) ;;
        73) tags=(rankgap) ;;
        128) tags=(witness real skew wide) ;;
        129) tags=(boundary interleave) ;;
        249) tags=(challenge); prices=(1 0 0 0) ;;
        256) tags=(control ranks excess real skew wide) ;;
    esac
    for tag in "${tags[@]}"
    do
        packet=("$tag")
        case "$tag" in
            witness) packet=(pieces transposed runslots compactids rebid) ;;
            real) packet=(ontology citations) ;;
            challenge) packet=(admission windfall slack) ;;
            ranks) packet=(rankgroups rankmirror rankdense rankmix densemix) ;;
            rankgap) packet=(rankgap rankpatch) ;;
            control) packet=(diagonal apart cross extreme) ;;
        esac
        name="$new/screen-$tag-$k-v51.jsonl"
        nice -n 15 python3 -B "$d/screen_panel.py" "$name" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel52" --cap "$k" --prices "${prices[@]}" --cases "${packet[@]}"
        python3 -B "$d/screen_panel.py" "$name" --replay
    done
done
```

## Revision 52. Can incomplete edge information prove exact arrivals?

A complete edge list is more information than
a Boolean layer needs. Suppose both 0 and 1
carry the same active lane. Between these
sources and targets 6 and 7, three of the
four edges exist. No individual edge is
certain. Both targets must receive that lane.
The same conclusion can hold for one target
of a sparse child when an occupied cell
touches only that target.

```text
Before
  Active forward and reverse lanes
    → interval overlap → read candidate strips
    → expand each matching neighbor → Boolean union

After
  Same lanes and files
    → interval overlap → bound the Boolean product of each child
    → publish guaranteed lane arrivals
    → can all possible arrivals already be proved in this layer?
        yes → continue with the next child
        no  → descend and resolve the remaining uncertainty
    → same meetings, exhaustion flags and ordered result positions
```

This is a query over the same archive as
revision 51. No extra byte, build pass, support
page, edge copy or closure index is required.
All six logical scans remain available. The
reader is opt-in and uses the ordinary
reconstructed neighbor path on unresolved
leaves. This revision can still build an
inverse inside that path. It does not yet
exercise the direct join reader of revision 50.

The broader ideas have precedents.
[Navlakha et al.](https://navlakhalab.net/pubs/sigmod2008.pdf#page=2)
combine a graph summary with edge corrections.
[Fan et al.](https://www.pure.ed.ac.uk/ws/portalfiles/portal/17753436/Fan_Li_ET_AL_2012_Query_Preserving_Graph_Compression.pdf#page=5)
compress a graph using a reachability
equivalence. [Arroyuelo et al.](https://arxiv.org/pdf/2307.14930#page=16)
compute restricted Boolean products and
closures on compressed adjacency matrices.
The narrower question here concerns the
tightest per-lane conclusions of the existing
occupancy and cardinality fields, and whether
these conclusions let one physical subtree
pay for another's uncertainty. The experiment
does not establish priority.

### What a directory entry can prove

Fix the current predicate p. For one direction
let X index the source column, Y the target,
and F(x) be the active lane mask of x. Use
the opposite orientation for reverse expansion.
An ID outside the frontier carries mask zero.
Define each answer bit by the existence of
an edge to y from a source carrying that bit.
The real layer will OR these products over
all contributing subtrees.

The [product extractor](../bench/vldb/unified/adaptive/paged/screen/regions.rs)
first restricts to the predicate bucket. An
absent bucket contributes nothing. A joint
grid groups its occupied source bins by
target bin. Marginals give one product of
the unions of marked source and target bins.
An omitted axis contributes its entire
interval as one bin. For a plain descriptor
both axes use this convention. A region
(X,Y) denotes the complete Cartesian product
of its two unions of clipped intervals.
Different regions have disjoint target sets.

Every y in Y has upper mask U, the OR of
F(x) over x in X. Mixed predicates use
lower mask zero. With a constant matching
predicate, all N distinct edges lie in the
union of the regions. Calculate

```text
V = sum over regions of |X| times |Y|
D = V − N.
```

For a lane i and y in Y let a be the number
of x in the region carrying i. If a > D then
lane i must reach y. Avoiding y would require
at least a distinct missing edges. This proof
uses the total deficit, even when a region's
own count is unavailable. The unsigned square
can contain 2^128 points. Saturation at
2^128−1 in that single case preserves the
test since D still exceeds every feasible
frontier size. Subtraction checks N ≤ V.

A second lower bound uses occupation. When
the target bin consists of y alone, any
occupied joint cell for which the entire
source bin carries i guarantees i at y.
With marginals, requiring i throughout X
suffices. If the entire target axis consists
of y, any completely active occupied source
bin suffices again. The implementation takes
the union of these lower bounds, L.

For pure joint masks, these conclusions are
exact for each (i,y) in the following relaxed
model. Allow any N distinct pairs covering
every marked cell and no unmarked cell.
Disregard extra constraints from global
extrema, ordering, descendants and neighboring
entries. To realize U, choose a witnessing
pair inside a marked cell, one pair in each
other cell and enough arbitrary distinct
remaining pairs to reach N. This is feasible
because the actual graph witnesses feasibility
of the counts. To avoid a lane, remove the a
pairs from its sources to y. Some cell becomes
empty precisely in the singleton-target case
covered by the occupation test. Otherwise
one can choose one pair from each remaining
cell and fill to N exactly when a ≤ D.
The result is a pointwise characterization.
Possible bits need not all coexist in one
world. No tightness claim covers marginals,
mixed predicates or the unrelaxed model.

### When to read the payload

The [transfer](../bench/vldb/unified/adaptive/paged/read/reach/certificate.rs)
computes both directions in one recursive
visit. In the following order each strategy
can only remove physical reads from its
predecessor on the same file.

| Strategy | Safe reason to finish a child |
|---|---|
| neighbors | Bounds rule out the child |
| reject | No possible arrival |
| occupied | Every possible bit is forced by occupation |
| cardinality | Add the deficit proof |
| shared_output | Also accept upper bits already reached in this layer |
| siblings | Publish all sibling guarantees before resolving the survivors |

The [layer loop](../bench/vldb/unified/adaptive/paged/read/reach.rs)
retains separate output maps for the two
directions. Before processing an entry, every
published bit is a true arrival in this layer.
Publishing L preserves this invariant. If
the remaining U bits are already present
in the corresponding maps, this entry
cannot change either result. Otherwise
the exact recursion supplies every missing
bit. A redundant publication is harmless
under OR. This proves exact equality before
duplicate elimination, including positive
returns to already visited roots. Reusing
the entire visited set here would change
those returns.

For siblings, first test the candidates in
directory order, keeping the unresolved
ones. Test their upper masks a second time
against the accumulated outputs just before
descending into each. At the point when the
ordinary depth-first traversal would process
a survivor, both algorithms have all true
contributions from earlier children. The
sibling version additionally has the lower
bounds of later children. Thus any child
the first traversal can discharge is also
discharged by the second, possibly during
its first pass. Apply the argument inductively
inside every opened child. The simpler
strategies follow by inclusion of their
tests. Files have unchanged offsets and the
schedules see identical outputs at round
boundaries. The resulting containment applies
to each layer's directory and leaf reads.
There is no corresponding local-work bound.

The scheduler is the paired matching from
revision 25. A query has at most 64 distinct
roots on each side. Layer purchase and
exhaustion remain unchanged, so the same
two-competitive layer bound applies. This
is not an event-order, read-byte or runtime
competitive ratio. The skip rule evaluates
Boolean products within a layer. It cannot
count distinct proofs, parallel edges or
multiplicity by summing L. The batch instead
maps each accepted endpoint pair back to
every original demand and sums its weight.

### Cost and checks

For each direction a descriptor yields at
most ten joint target regions or one marginal
region. The number of occupied cells or
marginal bits is bounded by 106. Each
source interval starts an ordered map range
and each output coverage check starts at
most one. A range costs logarithmic setup
plus returned keys. Coverage stops at the
first missing lane and fails immediately
when an interval is wider than the output
map. A positive publication interval has
length at most N. Each deficit check scans
the active bits in matching input records
and 64 counters, and runs only if D is
smaller than the number of frontier keys.
The second pass needs no counts. Up to
64 candidates per open level are retained.
The reported peak is the sum of live child
vector capacities in bytes. Products,
the fixed 512-byte count array, raw
directory buffers, maps and allocator
overhead are outside this counter. The
separate process peak includes them.

The logical local charge includes 16 bytes
per input lane record read, output record
checked, label publication and arrival
fingerprinted, eight per counted active bit,
512 per completed count vector, and the
revision 51 metadata charge. These are
logical accesses. Tree comparisons, pointer
traffic and cache misses are unpriced.
The timer includes constructing the ordered
arrival digest for every method. It excludes
trace parsing and process startup.

The [small-world proof test](../bench/vldb/unified/adaptive/paged/read/reach/certificate/tests.rs)
enumerates 4,095 nonempty 4×3 relations,
groups them by joint mask and count, and
checks both bounds on every source subset
in each orientation. The [graph tests](../bench/vldb/unified/adaptive/paged/tests/paths/certified.rs)
cover all 512 three-vertex relations,
duplicate demands, star and strictly
positive paths, a mixed predicate and a
witness where a later sibling closes an
earlier uncertainty. The [second implementation](../bench/vldb/unified/adaptive/certify_check.py)
constructs each product from raw SPO and
a reconstructed directory. It requires
full map equality against raw adjacency
in both directions. The Rust receipt uses
a 64-bit digest in addition to exact
round metrics, ordered accepted positions
and mass. The digest alone is not a proof
of map equality.

### Where the proof pays

The [six captures](../bench/vldb/unified/adaptive/evidence)
named `certify-*-v52.jsonl.gz` include
13 dataset and cap combinations, each in
five layouts. The [driver](../bench/vldb/unified/adaptive/certify_panel.py)
runs six strategies then reverses the order
in separate processes. All 780 weighted
queries matched. The [receipt test](../bench/vldb/unified/adaptive/test_certify.py)
also checks all 20 training archive hashes
against revision 51. Eight overlapping
requests preserve the revision 25 trace
hash, matrix and layer schedule, including
requests on smaller strips. The sibling
control has its own schema. It sends one
negative pair with 289 weighted positions
to isolate the second pass.

The totals below count one execution per
strategy and archive. Synthetic totals cover
45 archives. Training totals cover 20 archives,
including both strip sizes. Totals repeat
graphs and requests across layouts.

| Strategy | Synthetic file B | Synthetic leaves | Synthetic neighbor decodes | Training file B | Training local B |
|---|---:|---:|---:|---:|---:|
| neighbors | 1,812,165 | 8,195 | 1,189,850 | 97,610,505 | 6,903,030,757 |
| reject | 1,798,827 | 8,152 | 1,189,850 | 96,466,502 | 7,909,237,479 |
| occupied | 1,798,527 | 8,148 | 1,189,736 | 96,466,502 | 7,909,237,671 |
| cardinality | 1,545,267 | 4,368 | 262,676 | 96,466,502 | 7,909,987,191 |
| shared_output | 1,525,247 | 4,180 | 215,163 | 96,466,502 | 8,030,928,503 |
| siblings | 1,524,688 | 4,173 | 214,590 | 96,466,502 | 9,105,959,895 |

The equal, unequal and varying controls have
different degrees and the same number of edges
and strips. On Best each drops from 256 to 16
leaf reads. The complete square drops from
15 to zero, but even plain local bytes rise
from 7,803 to 23,936. The 80%-dense fixture
on Best drops from 72 to 32 leaf reads and
from 178,343 to 159,133 local bytes. The
chain and punctured square save no file
bytes. On the 45 synthetic archives together,
the second sibling pass saves seven further
leaf reads and increases local charges on
40 archives.

On the two training graphs all file savings
come from empty products. The positive
tests publish 17 lane arrivals across 12
label updates and close no additional
child. Each strategy expands exactly
10,478,370 neighbors in total. The sibling
strategy doubles the frontier record
inspections of the single pass from
64,891,488 to 129,782,976. The original
expansion has no such proof scans.
Peak retained candidate vectors grow
from 4,096 to 16,384 bytes.

| Training graph on Best | Strip cap | Neighbor file B | Sibling file B | Neighbor local B | Sibling local B |
|---|---:|---:|---:|---:|---:|
| Ontology | 128 | 1,100,143 | 991,489 | 28,111,524 | 26,776,796 |
| Ontology | 256 | 972,738 | 919,096 | 34,371,802 | 33,782,182 |
| Citations | 128 | 9,596,665 | 9,448,114 | 719,232,922 | 849,827,673 |
| Citations | 256 | 7,852,555 | 7,791,967 | 599,085,609 | 764,780,219 |

The sibling strategy reads fewer file bytes in
51 of 65 comparisons and never more. Local
read charges improve on 11 and worsen on 54.
The sum of the two measured query durations
increases on 39, including all 20 training
comparisons. These timings are single-worker
diagnostics on a shared host with no cache
reset. The logical charges and file requests
are distinct from physical storage traffic.
No default change follows. The training
observations point to the cost of repeatedly
inspecting large frontiers and reconstructing
the surviving occurrence fragments.

### Reproduction

Source pin `739f636e2933ebaba29dacccf0d18d722e8d2999`
and macOS binary SHA-256
`161fb860147cc65f856e71753706fe180580e4a2f0ed2d63fadb2c2ec24c3d02`.
Use the evidence revision for replay and
the source pin to reproduce the executable.
The scratch and output directories must
already exist. The input directory contains
the two registered training dumps. Pass
an unused ledger name per fresh run.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_certify.py
for ledger in "$d"/evidence/certify-*-v52.jsonl.gz
do
    python3 -B "$d/certify_panel.py" "$ledger" --replay
done
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel53"
for name in trace-16 real-128 punctured-255 matrix-256 degrees-256 real-256
do
    case "$name" in
        trace-*) cases=(chain sibling) ;;
        real-*) cases=(ontology citations) ;;
        matrix-*) cases=(dense almost hub) ;;
        degrees-*) cases=(equal unequal varying) ;;
        punctured-*) cases=(punctured) ;;
    esac
    file="$new/certify-$name-v52.jsonl"
    nice -n 15 python3 -B "$d/certify_panel.py" "$file" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel53" --cap "${name##*-}" --prices 1 1 1 1 --cases "${cases[@]}"
    python3 -B "$d/certify_panel.py" "$file" --replay
done
```

## Revision 53. Two Boolean transfers from one occurrence order

A surviving fragment may store a sequence
of neighboring values attached to ordered
lists. The old traversal first rebuilt
the opposing dictionary and rank planes.
A Boolean product can instead consume
physical events, even if the stored order
cuts a list into several monotone pieces.
The question is how much reuse survives
without transposing, sorting or keeping
an output buffer for every local endpoint.

```text
Before
  One surviving leaf → restore every compressed fragment
    → derive ranks and the opposing index for occurrences
    → forward and reverse neighbor queries
    → OR into the two layer outputs

After
  Same leaf → validate each predicate and column
    ├─ ordinary matrix → existing directional queries
    └─ occurrence → align owner boundaries and carrier values
         → contract both run partitions during validation
         → optional mask table on carrier codes
         → OR each nonempty run into the same layer outputs
```

[Buluç et al.](https://www.fftw.org/~athena/papers/csb.pdf#page=1)
support direct and transposed products on
compressed sparse blocks. [Kozický and Šimeček](https://doi.org/10.1002/cpe.6236)
compute both in one operation with compressed
row and column indices. [CSR5](https://arxiv.org/pdf/1503.05032#page=2)
uses segmented reduction. These are
precedents for combining directions and
reusing run boundaries. This study tests
a more specific property. A placement
chosen for byte count and ordered prefixes
also bounds the number of repeated frontier
lookups. We can derive that bound from the
existing occurrence descriptor and decide
before reading its codes whether to keep
query-local lane masks. No claim of priority
or general matrix-product speedup follows.

### Paired run partitions

Consider one matching fragment of n distinct
edges. The [reader](../bench/vldb/unified/adaptive/packed/messages.rs)
has two streams. Each owner label a occurs
in one contiguous interval. A carrier b may
start several runs, where a run means a
maximal consecutive interval of *equal*
labels. A repeated carrier can cross owner
boundaries. A change of both labels can
happen at the same position. The owner
direction can be either subject or object.

Let M be the number of owners and R the
number of carrier runs. The intersection
of any owner interval and carrier run has
size at most one, since the edge set is
distinct. Each of the n−1 gaps has a change
on at least one side. Therefore

```text
n+1 ≤ M+R ≤ 2n.
```

The lower limit is attained when every
gap changes just one side. The upper is
attained when both labels change each
time. With a copy bitmap, R is exactly
the number of transmitted literals. A
validated bitmap marks every continuation
and no change. Without one, R ≥ n−M+1
even if equal labels occur consecutively.
No sorting or trial probe is required for
either bound.

The [product](../bench/vldb/unified/adaptive/query/reach/transmit.rs)
keeps two live records. Each holds an
endpoint, its active input mask and an
initially empty OR result. When a label
changes, send its accumulated mask to the
opposite direction's output at that label,
if nonzero. Begin the next record with one
frontier lookup. At every slot OR each
record's input into the other's accumulator.
Flush both records at the end. Each slot
contributes exactly once to each directional
union. Separate runs with a repeated
destination commute because publication
is also OR. Thus the method gives the two
Boolean products before the layer's
duplicate handling, including cycles.

The algorithm visits every selected event
and charges one decoded pair for it, even
for a double miss. It allocates no edge
array or inverse for occurrence fields.
A skipped predicate is still validated.
The validation result precedes publication
of any answer to the caller. A malformed
leaf aborts the query and discards private
layer maps. Ordinary matrix fragments retain
their original neighbor path. Their matching
pairs are charged separately. Preceding
directory actions are unchanged.

### When a temporary table pays for itself

For the active roots on the carrier side,
let A be the bit mask selected by layer
matching. All frontier masks are subsets
of A. For nonzero A remove its trailing
zero bits and call the result B. Choose
the smallest byte width w for which

```text
B < 256^w − 1.
```

This reserves all-ones for a missing entry
and leaves zero available for a known miss.
If all 64 roots are active, or none is
active, the [table](../bench/vldb/unified/adaptive/query/reach/transmit/table.rs)
is disabled. Otherwise 1 ≤ w ≤ 8. No root
renumbering is needed. A touched entry
recovers its original lane positions by a
single left shift.

Use d classes for the carrier. A private
dictionary supplies its exact length. For
a raw displacement of width b ≤ 8, take
d = 2^b. Reject larger raw widths. Let q
be the number of distinct classes accessed,
with q ≤ d. A table lives only through
this fragment and needs dw ≤ 2,048 bytes.
It keeps no reverse links or output masks.
Each run reads a table word. On first
touch, read the original frontier record
and fill the slot. No other global lookup
of that carrier in this fragment is needed,
even if the original lookup missed.

For this diagnostic one probe or update
of a map with a 64-bit key and value
costs 16 logical bytes. A failed lookup
has the same charge. Tree comparisons and
cache-line transfers are outside this model.
Carrier lookup costs without and with
the table, including its writes, are

```text
direct     = 16R
with table = wR + 16q + w(d+q).
```

Let H be the literal count if copy marks
are present, or n−M+1 otherwise. The funded
plan admits a table only when

```text
(16−w)H ≥ (16+2w)d.
```

Substituting q ≤ d and H ≤ R proves
`with table ≤ direct`. Owner and publication
charges do not change. This is a per-fragment
bound against segmented lookup. It does not
compare arithmetic, time, branch prediction,
allocator behavior or the previous inverse
reader. The compact plan takes every eligible
table, so the cost of bypassing
this test is observable. The event control
starts two records per slot. Segmentation
never increases its lookup or publication
count. The maximum savings without the
table are n−1 probes per fragment. Thus
run contraction alone cannot reduce endpoint
lookups below linear in n.

### Implementation and independent checks

The raw command `reach_neighbors` keeps
the previous inverse path. Append `+events`,
`+segments`, `+compact` or `+funded` to
select direct transfer. These suffixes also
work on the five directory strategies of
revision 52. The [driver](../bench/vldb/unified/adaptive/transmit_panel.py)
tests plain bounds and the Best directory
with bounds, rejection and sibling proofs.
It mirrors each schedule in the same file.
The local read counter includes map probes,
map updates for events, table reads and the
existing physical field charges. Table
writes are reported separately. Inverse
queries retain their original accounting.
For example, the new streaming fragment
loop charges a 12-byte predicate/count
header instead of the prior predicate
lookup. A query with one ordinary matrix
can differ by five logical bytes per leaf
even when no occurrence code is present.

The [replay](../bench/vldb/unified/adaptive/transmit_check.py)
prices ordinary versus event ownership in
both directions, reconstructs every private
support and ordered carrier sequence from
raw SPO, and checks the resulting fields
against the file. For each predicted strip
visit it forms the two run partitions
independently, counts nonempty contributions
from the two frontiers, and prices all table
accesses. The event and grouped paths must
have identical local costs after removing
their explicit map and table charges. Every
activation and read schedule must match the
inverse path. The [bounded tests](../bench/vldb/unified/adaptive/query/reach/transmit/tests.rs)
include both owners, three-by-three relations
with encodable event columns, shifted and
full lane masks, nonempty and empty probes,
linked and literal carriers and malformed
trailing fragments. All four paths also
run through the existing [conformance
check](../bench/vldb/unified/adaptive/leaf_check.rs).

### Evidence

The [seven ledgers](../bench/vldb/unified/adaptive/evidence)
`transmit-*-v53.jsonl.gz` cover 17 dataset
and strip-cap combinations. Each has two
layouts and four total directory schedules.
Each schedule runs the previous inverse
reader and four alternatives in both
measurement orders. All 680 weighted
queries matched and the file schedules
coincided. The [regression test](../bench/vldb/unified/adaptive/test_transmit.py)
also checks all 26 overlapping image hashes
and the 52 earlier work receipts.

Across the 68 schedules each reader requests
78,849,733 file bytes. The totals below
include one of the two process executions
per reader. The 16 training schedules cover
both training graphs and strip sizes, with
four directory schedules apiece. They
repeat the same demands across layouts.

| Training reader | Decoded pairs | Event map probes | Event updates | Table writes B | Local reads B |
|---|---:|---:|---:|---:|---:|
| Inverse | 8,382,696 | n/a | n/a | 0 | 5,939,649,622 |
| Events | 18,938,454 | 25,588,324 | 2,238,404 | 0 | 3,411,151,592 |
| Segments | 18,938,454 | 20,468,966 | 1,954,228 | 0 | 3,324,695,048 |
| Compact | 18,938,454 | 18,993,252 | 1,954,228 | 6,115,740 | 3,305,871,580 |
| Funded | 18,938,454 | 19,899,250 | 1,954,228 | 1,561,464 | 3,317,451,456 |

The dominant change precedes caching. Reading
events directly removes a repeated rank
construction, at the expense of examining
12,794,162 selected event slots for 2,238,404
directional contacts. Ordinary matrix paths
account for the remaining 6,144,292 decoded
pairs. Another 42,324 event slots belong to
ignored predicates. This operator still visits
individual occurrence pairs. It demonstrates
no reduction in pair decodes.

The funded reader uses 7,708 temporary tables
on the training schedules with a peak of
357 bytes per table and 569,716 hits. Counting
table writes as well, local charges improve
over segmentation on 32 of 68 schedules
and tie on the rest. Compact is cheaper
in aggregate but costs more than segmentation
on all four scarce-reuse controls. On the
plain control it saves 496 map probes but
reads 12,288 table bytes and writes 23,088.
The funded test declines the table there.

The directory savings still come at a cost.
On Citations at cap 256, direct funded
transfer with Best reads 7,852,555 file
bytes and 327,102,724 local bytes using
bounds alone. Sibling proofs reduce file
bytes to 7,791,967 and raise local reads
to 493,919,813. On Ontology at cap 128
rejection improves both measures relative
to the same Best reader with bounds alone.

Funded transfer increases the two-run time
sum against the inverse reader in nine
of 68 comparisons, including one of the
16 training cases. On plain Citations at
cap 128 the two means are 744.6 and 650.7 ms
respectively. These are single-worker,
shared-host diagnostics. The panel does
not control cache temperature or contention
and supports no deployment speedup claim.

### Reproduction

Source pin `8e2b0c1cba74fedc59aa88e0b2b7b8cdedd86c7f`
and macOS binary SHA-256
`3c41c719aecbb204ac5b7ba8be65d76aab037370d86b342ba059c9c69f349354`.
Use the receipt revision for replay.
Fresh runs use the same registered training
dumps as revision 52, an unused output path
per capture and a 15 GiB free-space reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_transmit.py
for ledger in "$d"/evidence/transmit-*-v53.jsonl.gz
do
    python3 -B "$d/transmit_panel.py" "$ledger" --replay
done
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel54"
for name in trace-16 real-128 punctured-255 matrix-256 degrees-256 real-256 carrier-256
do
    case "$name" in
        trace-*) cases=(chain sibling) ;;
        real-*) cases=(ontology citations) ;;
        matrix-*) cases=(dense almost hub) ;;
        degrees-*) cases=(equal unequal varying) ;;
        punctured-*) cases=(punctured) ;;
        carrier-*) cases=(aliases flipped stretches scarce) ;;
    esac
    file="$new/transmit-$name-v53.jsonl"
    nice -n 15 python3 -B "$d/transmit_panel.py" "$file" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel54" --cap "${name##*-}" --prices 1 1 1 1 --cases "${cases[@]}"
    python3 -B "$d/transmit_panel.py" "$file" --replay
done
```

## Revision 54. A minimum set of stars on compressed coordinates

The previous transfer addressed ordered
occurrences. Its other path still published
pairs from small matrices. Here both
directions of such a matrix share a
coordinate system during a layer. The
representation of active labels on that
coordinate can be optimized independently
of the bytes used to store edges.

```text
Before
  Chosen predicate
    ├─ events → revision 53
    └─ ordinary → two directional neighbor expansions
                  → one insertion per matching pair

After
  Same selected fragment and validation
    ├─ events → same funded reader
    ├─ slots or bands → same directional fallback
    └─ positions → gather both frontier label vectors
                 → compile two covers on one coordinate
                 → project both directions
                 → at most one insertion per target rank
```

[Minimum vertex cover for sparse matrix communication](https://www.cs.bilkent.edu.tr/~aykanat/lib/exe/fetch.php?media=siam-2018.pdf#page=14)
assigns nonzeros to either endpoint.
[Work on biclique partitions](https://drops.dagstuhl.de/storage/00lipics/lipics-vol338-sea2025/html/LIPIcs.SEA.2025.18/LIPIcs.SEA.2025.18.html)
uses one-sided stars as starting solutions.
The [Dulmage–Mendelsohn decomposition](https://arxiv.org/pdf/1606.08246#page=3)
describes minimum covers and alternating
reachability. [Incremental matching](https://arxiv.org/pdf/1707.06063#page=15)
relates saturation to the absence of
augmenting tails. We use established
machinery. The specific experiment asks
whether selecting stars on a *frontier*
after grouping identical masks and lanes
gives an economical two-way product on
each of six existing fragment shapes.

### One coordinate, two independent products

For opposite rank sets X and Y, represent
each rank by a subset P(x) or Q(y) of
an at-most-256-element coordinate.
The condition for an edge is

```text
x ~ y    iff    P(x) ∩ Q(y) ≠ ∅.
```

The [coordinate reader](../bench/vldb/unified/adaptive/matrix/position/product.rs)
chooses these subsets directly from the
validated layout.

- For complete, interval, dense, circularly
  aligned and repaired fragments, X denotes
  subjects. P(x) is the stored or implied
  row and Q(y) is a singleton object rank.
  A packed dense row needs up to four
  pieces of at most nine bytes each,
  including both partially covered ends.
  The existing circular reader still
  visits the repair list when producing
  a corrected stripe.
- For bit planes, Y denotes owners on
  either side. Q(y) is its run of slots.
  P(x) is the set of slots with carrier
  code x. Read up to eight bit planes
  once each. Split all slots by the high
  bit, then split each nonempty subset by
  the next bit. After q splits along a
  path, that set contains exactly the slots
  with the path's q-bit prefix, by induction.
  At full depth the subset names one rank.
  Empty code words are absent. A single
  carrier needs no plane. Visiting all
  runs reads a marked boundary vector
  once per sweep or uses equal lengths.

For each direction first compile routes
from the frontier. Sweep Q to accumulate
terms for propagation from Y. During
the sole P sweep, test the completed
Y terms at each x and deposit P(x)
into terms for propagation from X.
A second Q sweep produces the result
at y. Publication takes the global ID
of the target and the lane namespace of
the source. Directions and predicates
remain independent. Validation can still
inspect every arc, including arcs in
unselected fragments. The new product
eliminates the later expansion of a
position matrix into neighbor pairs.
The event path continues to count each
selected event as a decoded pair.

### Cover and certificate

A rank carries a bit mask of at most
64 roots. Drop empty masks and group
equal nonempty masks into classes.
Partition the active bits into columns
with identical sets of incident classes.
The [compiler](../bench/vldb/unified/adaptive/matrix/position/product/basis.rs)
starts with one column and refines
it by each distinct mask. Two bits
stay together exactly while every mask
seen so far agrees on their membership.

A term has a label mask and a union
of coordinate sets. The allowed stars
are one class or one column. If a
class is selected, deposit the positions
of its ranks in one term carrying that
class's full labels. Each remaining
class deposits its positions in each
incident column term, carrying that
column's labels. A valid choice is exactly
a vertex cover of the reduced incidence
graph. For each target, OR the labels
of every term whose union intersects
the target's set. Each source incidence
appears once, and intersection with a
union witnesses an intersection with
a contributing source. This is precisely
the required Boolean product, including
multiple contributing sources for a bit.

The controls choose every row or every
column. The [mixed policy](../bench/vldb/unified/adaptive/matrix/position/product/matching.rs)
freezes the column partition, then inserts
class rows one at a time into a matching.
An alternating depth-first search skips
previously forced columns. Success matches
one more row without dropping any matched
row. On failure, force every newly
reached column and deselect its mate.
Only successful searches change mates.

**Permanence.** Let B be the previously
forced columns, C the newly reached ones
and R the failed root and mates of C.
All of C is matched or the search would
have succeeded. Every neighbor of R is
in B or C. For any nonempty T within C,
its neighbors in R include the distinct
mates of T and at least one more row.
Consider the first discovered member of T.
The row that discovered it was either the
root or the mate of a previously discovered
column outside T. Suppose a minimum cover
of any extension by rows omits exactly T
from C. It includes all those neighboring
rows. Add T and remove those rows, whose
neighbors are now all covered, since B
remains forced by induction. This strictly
shrinks the cover, a contradiction.
This proof needs fixed column signatures
and unchanged old incidences.

**Optimality.** At every prefix, the
chosen rows and forced columns cover
all edges. Each selected vertex charges
a distinct matched edge and accounts for
every matched edge. Thus no smaller
cover exists. Every rejected row sees
only forced columns, so no minimum cover
selects it. The algorithm therefore
selects every row available in any minimum
cover. With r classes, c columns and d
targets, a cover with t vertices costs

```text
tests    = d t
deposits = Σ f(i) · (1 if row i selected else degree(i))
```

where f counts source ranks per class.
The mixed policy minimizes tests, then
deposits among minimum covers using
these routes, since every nonempty class
has degree at least one. In either
direction t ≤ min(r,c). For masks
1, 2, 3, 20 and 24 there are five
classes and five columns. Selecting
the first two bit columns and the
last two classes needs four terms.
Unrestricted rectangles, graph-specific
coincidences between targets, runtime
and total logical traffic lie outside
this guarantee.

### Charges and verification

For m active ranks, class compilation
uses O(m log m + rc) work before routing
on a 64-bit machine. Each of r alternating
searches visits at most c columns, each
once. Deposits find a route by binary
search on classes. Position masks have
four words. With h carrier codes the
number of nonempty internal radix nodes
is the sum of ceil(h / 2^j) for j from
one through the code width. Valid
carrier ranks have contiguous support.
Each plane need only be read from the
image once per product after validation.

All three policies build both partitions
to isolate the cost of the final choice.
The [diagnostics](../bench/vldb/unified/adaptive/diagnostics/reach.rs)
record shape volumes in dense, complete,
interval, planes, coupled, patched order.
For each rank we charge a 16-byte map
lookup, an eight-byte input and output
access and 16 more bytes per nonzero
output publication. Factor reads include
the input access, one shape byte, stripe
and plane payload reads and the following
logical reference budget.

```text
8 · (planning + arcs) + 32 · (deposits + splits) + 40 · tests
```

Planning counts mask inspection, sorting
comparisons by operands, refinement,
graph construction, route setup and
lookups. Arcs count visited search
columns. The budget charges a whole
term for every test. Factor writes count
one logical initialization for each ID,
input and output, collected nonzero
mask, column, graph word, row selection
byte, route and term, plus 32 bytes per
deposit. This excludes intermediate sort
moves, stack temporaries, map internals
and instruction-level effects. As in
revision 53, separately add table and
factor writes to local reads when
comparing logical traffic.

Factor peak sums live vector capacities
for the two gathers, the two outputs,
both term sets and routes and temporary
planning vectors. It excludes allocation
overhead, reallocations in flight, stack
frames, maps, archive and validation.
The stack includes arrays of up to 64
indices, eight planes and recursion on
at most 64 columns or eight plane bits.
The [panel](../bench/vldb/unified/adaptive/partition_panel.py)
records process RSS separately. The
query uses no additional persistent
index or scratch file.

The [independent check](../bench/vldb/unified/adaptive/partition_check.py)
takes ordinary rank sets and incidences
from the SPO dump while comparing them
against the image. It reconstructs column
supports by sets, then solves a unit
flow network with hard incidence arcs.
Reachable columns and unreachable rows
give a minimum cover. Every minimum
source side contains the source-reachable
residual vertices, giving the same
row-maximal cover. It checks active
ranks, terms, deposits, target tests,
strict improvements, nonempty updates,
shape volumes, splits and logical vector
writes. The comparison keeps every
arrival digest, weighted result, ordered
round and file read schedule fixed.

The [matching test](../bench/vldb/unified/adaptive/matrix/position/product/matching.rs)
compares every ordered four-by-four
incidence matrix and every prefix with
enumeration. [Product tests](../bench/vldb/unified/adaptive/matrix/position/product/tests.rs)
cover both plane orientations on every
nonempty three-by-three relation, all
six shapes, repairs, unaligned packed
words and bit 63. [Python checks](../bench/vldb/unified/adaptive/test_partition.py)
enumerate 4,096 mask triples and verify
that the ordinary 17-by-17 demand sampler
produces a strict mixed witness.

### Evidence

The eight [ledgers](../bench/vldb/unified/adaptive/evidence)
`partition-*-v54.jsonl.gz` contain 18
dataset and cap combinations, 36 archive
builds and 720 ordered weighted queries.
All matched, including the extra negative
and mixed controls. The 34 earlier images
and packets reproduced their hashes and
136 inverse and funded records repeated
all prior deterministic work fields.
The checker verifies the measurements
again after a lossless gzip round trip.

The table sums one observation per
schedule, with all four schedules,
two strip caps and two training dumps.
Every reader accessed 77,345,534 file
bytes. The last column combines local
reads with the explicit table and
factor writes above.

| Reader | Decoded pairs | Term tests | Deposits | Local bytes |
| --- | ---: | ---: | ---: | ---: |
| Inverse | 8,382,696 | 0 | 0 | 5,939,649,622 |
| Funded | 18,938,454 | 0 | 0 | 3,319,012,920 |
| Classes | 12,794,162 | 65,556,888 | 3,007,480 | 6,281,282,736 |
| Lanes | 12,794,162 | 36,640,092 | 4,707,412 | 5,228,305,200 |
| Cover | 12,794,162 | 36,623,184 | 4,639,696 | 5,227,276,016 |

The mixed reader processed 116,974
ordinary fragments. Their rows included
20,787,594 plane slots, 6,400 dense
edges and 14,618 repaired edges. Across
both directions, 28,548 covers used
both kinds of term. Only 124 needed
strictly fewer terms than *either*
one-sided plan. All 124 occurred on
citations, with 25 per schedule at
128 rows and six at 256. The hybrid
control supplied another four cases.
Peak charged factor capacity on the
training schedules was 12,941 bytes.

**Negative result.** The cover removed
all 6,144,292 ordinary neighbor pair
expansions relative to funded. It also
paid for every endpoint, even with a
sparse frontier. Local charges increased
on all 16 training schedules and on
39 of 56 synthetic schedules, matching
the other 17. The sum of the two
diagnostic timers increased on 14 of
16 training schedules and 42 of 56
synthetic schedules. Shared-host times
are descriptive. The guaranteed term
count has little additional value over
lane grouping on this sample, and neither
predicts a better default than funded.
This is an opt-in query experiment.
### Reproduction

Source pin `944183a9065f331a258629d6bf9af8ace20aba24`
and macOS binary SHA-256
`48dc88386a371cd4f7d6f0e9f51cb327e6bf89dd3550de448c2c0476beb7e064`.
Use the receipt revision for replay.
Fresh runs use the same registered training
dumps as revision 52, an unused output path
per capture and a 15 GiB free-space reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_partition.py
for ledger in "$d"/evidence/partition-*-v54.jsonl.gz
do
    python3 -B "$d/partition_panel.py" "$ledger" --replay
done
rustc +1.100.0 --edition=2021 -O -D warnings "$d/panel.rs" -o "$scratch/l4-adaptive-panel55"
for name in trace-16 real-128 punctured-255 matrix-256 degrees-256 real-256 carrier-256 hybrid-256
do
    case "$name" in
        trace-*) cases=(chain sibling) ;;
        real-*) cases=(ontology citations) ;;
        matrix-*) cases=(dense almost hub) ;;
        degrees-*) cases=(equal unequal varying) ;;
        punctured-*) cases=(punctured) ;;
        hybrid-*) cases=(hybrid) ;;
        carrier-*) cases=(aliases flipped stretches scarce) ;;
    esac
    file="$new/partition-$name-v54.jsonl"
    nice -n 15 python3 -B "$d/partition_panel.py" "$file" --input "$registered_dumps" --binary "$scratch/l4-adaptive-panel55" --cap "${name##*-}" --prices 1 1 1 1 --cases "${cases[@]}"
    python3 -B "$d/partition_panel.py" "$file" --replay
done
```

## Revision 55. Ordered scans from one band representation

The external 100-million-row diagnostic
motivated a separate test of broad reads.
The [broad packet](https://github.com/odysa/triplelight/blob/efe11246ef4e61ee3ebce64889eab725fee167ad/bench/vldb/unified/trial/scale_scans.py)
requests 791,225,867 rows over 58 scans.
Seven scan the entire relation, including
OPS twice. Individual subject, predicate
and object masks add 69, 85,251,183 and
5,974,615 rows. Each of the two
`E-anchors-fold` proof launches reached
the **180-second** cutoff. The [697-operation panel](https://github.com/odysa/triplelight/blob/efe11246ef4e61ee3ebce64889eab725fee167ad/bench/vldb/unified/trial/scale_policy.py)
has a separate **360-second** limit.
The broad receipts identify no failing
order, elapsed time to completion or
timed phase for that arm. This revision
uses only those diagnostics to motivate
a new training experiment. It makes no
extrapolation to a completed large run.

The two receipt identities for this
motivation are `scans/plan.json` SHA-256
`0d981a481bbd8e6dc837396f920a9a38b705fa32b786b9557d141a1371f4b2a8`
and `scan-results.json` SHA-256
`0578a6a1bf694264a2c6ad7543087a4d24ecf623ef6dd1f607505d607008e1ec`.
They belong to the separate scale
campaign. The local study below has
its own inputs, query generator, oracle
and timings.

```text
Before
  Subject rank → search the band's planes for that row
  Object rank  → locate each segment by anchor search
    → competing predicates enter one heap per edge

After
  Same compressed bands and inverse tags
    ├─ subjects → local ordinal lists in bounded scratch
    └─ objects  → consecutive slots with packed counters
  Predicate first → concatenate
  Endpoint first  → merge one key per endpoint rank
                         └─ competing last-predicate tails
                            → local second heap
```

The [query](../bench/vldb/unified/adaptive/query/scan/broad.rs)
is opt-in. Complete scans in every order
and complete predicate slices of
unfragmented band images are eligible.
Fixed endpoints, clipped ranges, split
predicates and other matrices retain the
original reader. All formation, placement
and persisted size costs are unchanged.
The benchmark isolates two independent
questions, local enumeration and ordering
between predicates. Its four arms
`Current`, `Ranks`, `Turns`, `Combined`
enable neither, just ordering, just local
enumeration or both. Every callback can
stop immediately.

Prior designs include [RDFCSA](https://arxiv.org/abs/2009.10045)
for circular RDF navigation, [compressed
sparse blocks](https://www.fftw.org/~athena/papers/csb.pdf#page=1)
for direct and transposed products, and
[CSR transpose](https://www.tristandyer.com/dyer-correctness-2019.pdf#page=6)
for reordering sparse entries. Splitting
positions into high and low parts is
standard in [monotone integer compression](https://pages.di.unipi.it/pibiri/papers/inverted_index_compression.pdf#page=6).
Here the high part changes *during*
a scan and many streams are interleaved.
The test is whether temporary counters
can use the physical block boundaries
as addresses, with no additional
pointer array, while ordered visits
consume the existing low parts. No
priority claim is needed.

### Packed progress over inverse tags

Consider the n edges of a predicate
in rank form. A band consists of up
to 2^b consecutive subject ranks.
The sole occurrence stream groups
by band, object rank and local subject
rank, in that order. A terminal bit
marks the end of each occupied band
and object segment. The inverse
directory lists band tags in order of
object rank, then band. A tag holds
the band number and k low bits of the
segment's start. The point reader can
recover the high part by searching the
anchor samples. With no anchors take
k = 0 and the tag names only the band.

**Consecutive segments.** During a full
object-major visit, restrict the tag
sequence to any one band. It now lists
all its occupied objects in increasing
order, exactly their order in the
physical stream. Thus the start of
each such segment is the preceding
segment's exclusive end in that band.
The first segment starts at the band's
first slot. Interleaved visits to
other bands preserve this invariant.

**Boundary space.** Put L = 2^k. A band
covering slots [a,z) spans blocks q
through q+h, with

```text
q = floor(a/L)
h = floor((z−1)/L) − q.
```

Store the high block of the next start
relative to q. This takes d = ceil(log2(h+1))
bits, including zero when h is zero.
Place the field *at bit q* in a shared
bit array per predicate. Since 2^h ≥ h+1,
d ≤ h. The next band starts at a block
index at least q+h, even if it shares
the previous band's last block. Hence
the fields cannot overlap. They fit
within F = floor((n−1)/L) bits rounded
up once to 64-bit words.

Initialize every counter to zero.
The [decoder](../bench/vldb/unified/adaptive/bands/ordered/carry.rs)
adds the current field to q, shifts
by k and combines with the tag's low
bits. By the segment invariant this
is the exact start. Read through the
next terminal bit. If another segment
of the band remains, record its new
block only when it differs. A segment
may cross many blocks. The positive
increments sum to at most h per band,
hence at most F over the predicate.
No field is needed past a band's final
segment, including an end exactly on
a block boundary.

Each decoded segment emits increasing
local ranks. Band order gives increasing
full subject ranks for each object. No
inverse sample or search for a distinct
target is needed after admission. The
method depends on starting at the first
object and never dropping a segment.
A refused predicate uses ordinary
stripes throughout. Starting the
counter partway could lose a carry.

### Subject order with bounded links

The previous stripe method may read
the same plane words for each row in a
band. Instead visit its m slots in
reverse. Begin at the end of the band's
t distinct object ranks and decrement
the ordinal on every terminal. Each
slot then knows its relative target
ordinal, including the last slot of
each segment. Prepend that slot to the
list headed by its local subject.
Each list is now in increasing target
order because a subject occurs at most
once in each target segment.

A [temporary slot](../bench/vldb/unified/adaptive/bands/ordered/scatter.rs)
contains that ordinal above a one-based
next link with zero reserved for the end.
For H subject ranks the representation
requires 4(m+H) bytes when

```text
ceil(log2(m+1)) + ceil(log2(t)) ≤ 32.
```

A one-row band can iterate the stored
targets directly. If the inequality
fails or space is unavailable, the
entire band uses ordinary stripes.
The two-row, 65,536-distinct-target
fixture forces 17 + 16 bits. Even
ample scratch must decline that group.

The [allocator](../bench/vldb/unified/adaptive/bands/ordered.rs)
charges capacity across all active
predicates. A first allocation is exact.
A growing row buffer may round up to
a power of two, clipped by the free
budget. It drops the previous slab
before allocating the next one. Buffers
are released after the last rank or
when a callback stops the query. A
cap of 16 bytes per input edge covers
even doubled row buffers because H ≤ m
and band spans are disjoint. This is
an upper bound, independent of the
queue and cursor allocation discussed
below. The object side needs at most
the sum of 8 ceil(F/64) over predicates.

### Ordering across predicates

For PSO and POS, or a single predicate,
concatenate the local streams. Otherwise
the [outer heap](../bench/vldb/unified/adaptive/query/scan/broad/merge.rs)
keeps one first endpoint per live
predicate. Predicate indices preserve
predicate ID order. For SPO and OPS,
drain an entire rank after removing its
minimum key, then offer the next rank.
For SOP and OSP, do the same when the
first endpoint belongs to one predicate.
On a tie, remove all predicates sharing
that first endpoint and merge just their
tails by second endpoint and predicate
index. Each successor outer key is
strictly greater than the tied endpoint.
All pending tails thus precede it. No
comparison between predicates needs a
complete pending triple in these heaps.

For N edges and K > 1 participating
predicates, let U count distinct
(predicate, first endpoint) pairs.
Let C count edges whose first endpoint
occurs in at least two predicates.

| Order | Current and Turns pushes | Ranks and Combined pushes |
| --- | ---: | ---: |
| PSO or POS | 0 | 0 |
| SPO or OPS | N | U |
| SOP or OSP | N | U+C |

The last row can be worse, up to 2N.
The time for merging is bounded by
O((U+C) log K) and queue storage is
O(K). When every band is admitted,
a direct subject pass processes each
slot once for ordering and each link
once for output. A column pass reads
each tag once. Terminal searches touch
O(number of tags + n/64) words in
total because segments are disjoint.
A local rank still needs up to b plane
reads, b ≤ 10. These bounds concern
enumeration after loading the relation.
Every refused band retains its previous
read and time complexity.

### Measurement protocol

The [one-worker driver](../bench/vldb/unified/adaptive/sweep_panel.py)
builds one immutable image per case
and charges its input loading, construction,
serialization, byte categories and process
RSS. It uses the original unfragmented
constructor. A small query working set
does not imply a lower construction peak.
The sum of cursor and queue capacities
is separate from the band budget. It
excludes allocation overhead and stack
frames. Reopening copies the file into
the in-memory representation. Peak
process RSS includes simultaneous
residency of both during that operation.

Each local 58-query packet includes
17 draws with replacement for each of
S, P and O using seed 0x5501, followed
by six complete ranges and another
unbound OPS visit. The order for each
mask follows the common last-maximum
prefix convention. These are new local
training packets. The [oracle](../bench/vldb/unified/adaptive/diagnostics/broad.rs)
compares each returned row against
a sorted raw reference for every arm
before separate measurements. Timed
workers consume the same rotate-and-add
fold as the common driver. All plans
run forward, then in reverse plan and
request order. The paired deterministic
fields and folds must repeat exactly.

The [independent census](../bench/vldb/unified/adaptive/sweep_check.py)
reads widths, counts and anchor spacing
from the file. From raw pairs it rebuilds
band supports, segment lengths, counter
jumps, link eligibility, rank collisions
and heap pushes. Local byte counts are
logical reads of the representation
and explicit scratch accesses. We report
band writes separately from capacity
allocated. Initialization of linked
heads, stores to heads and links, zeroing
of carry words and changed words are
charged. No estimate is made of allocator
zeroing, heap comparisons or cache traffic.
The sort count includes all linked
positions and queue pushes, with every
retained cursor additionally buffered.
[Small tests](../bench/vldb/unified/adaptive/query/scan/broad/tests.rs)
include cancellation, clipped and fixed
ranges, repeated rows, zero and maximal
IDs, memory pressure and mixed ownership.
[Band tests](../bench/vldb/unified/adaptive/bands/ordered/tests.rs)
vary the width from zero through ten,
anchor policy, odd boundaries and
allocation failures.

### Evidence

The [replay test](../bench/vldb/unified/adaptive/test_sweep.py)
covers 28 builds, 6,496 row-checked
queries and 12,992 timed queries.
Four zero-budget builds reproduce
the corresponding anchor images byte
for byte. The nine inputs agree on
query results across all their layouts.
All controls and both mirrored passes
are retained, including pressure and
word overflow. Only the training dumps
and the explicitly generated fixtures
participate.

Here are six complete orders, one
pass per order and no masked calls.
Traffic sums logical reads and scratch
writes. Capacity takes the largest
sum of band, cursor and queue bytes
within a query. Each pair compares
Current and Combined.

| Anchor input | Triples | Image B | Traffic B | Heap pushes | Capacity B |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Mixture](../bench/vldb/unified/adaptive/evidence/sweep-mixture-anchors-v55.jsonl.gz) | 1,000,000 | 3,650,916 | 2,865,154,461 / 784,764,030 | 4,000,000 / 2,327,917 | 32,768 / 1,103,360 |
| [Citations](../bench/vldb/unified/adaptive/evidence/sweep-citations-anchors-v55.jsonl.gz) | 352,807 | 1,026,112 | 1,183,381,512 / 276,719,763 | 0 / 0 | 0 / 131,072 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/sweep-ontology-anchors-v55.jsonl.gz) | 71,496 | 345,976 | 246,565,569 / 61,929,510 | 285,984 / 209,857 | 2,048 / 59,184 |
| [Dense](../bench/vldb/unified/adaptive/evidence/sweep-dense-anchors-v55.jsonl.gz) | 131,072 | 108,144 | 37,360,389 / 50,077,485 | 0 / 0 | 0 / 32,832 |
| [Shared](../bench/vldb/unified/adaptive/evidence/sweep-shared-anchors-v55.jsonl.gz) | 196,608 | 381,212 | 483,610,098 / 140,210,592 | 786,432 / 622,976 | 16,384 / 1,072,128 |
| [Disjoint](../bench/vldb/unified/adaptive/evidence/sweep-disjoint-anchors-v55.jsonl.gz) | 65,536 | 534,688 | 29,185,581 / 24,380,559 | 262,144 / 262,144 | 32,768 / 25,728 |

The million-row ablation separates
the local and queue effects. Sorting
work includes linked slots as well as
heap pushes, so fewer heap operations
can coincide with *more* sorted rows.
This also happens on the ontology.
The two durations sum the six per-query
timers separately for each pass, in
milliseconds on a shared macOS host.
They are diagnostic and exclude open.

| Plan | Reads B | Scratch writes B | Heap pushes | Sorted rows | Pass 1 ms | Pass 2 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 2,865,154,461 | 0 | 4,000,000 | 4,000,000 | 1835.66 | 1688.75 |
| Ranks | 2,865,155,229 | 0 | 2,327,917 | 2,327,917 | 1495.92 | 1517.42 |
| Turns | 754,374,942 | 30,389,088 | 4,000,000 | 7,000,000 | 487.01 | 468.92 |
| Combined | 754,374,942 | 30,389,088 | 2,327,917 | 5,327,917 | 367.03 | 310.73 |

In this mixture, each forward order
falls from 797,064,397 to 137,557,672
traffic bytes. Each reverse order
falls from 157,987,090 to 124,030,338.
SOP increases heap pushes from one
million to 1.4 million, while OPS falls
to 138,970. Across the 168 order and
build pairs, Combined increases traffic
in 27 and pushes in 25. The dense
16-row bands need only 5,202,528
original bytes per forward order,
against 9,851,799 with links. The
[extreme IDs](../bench/vldb/unified/adaptive/evidence/sweep-extreme-anchors-v55.jsonl.gz)
also increase aggregate traffic.
A [wide overflow case](../bench/vldb/unified/adaptive/evidence/sweep-overflow-wide-v55.jsonl.gz)
declines all three forward transposes.
There are 492 further refusals due to
the zero capacity controls. A separate
[one-row layout](../bench/vldb/unified/adaptive/evidence/sweep-citations-one-v55.jsonl.gz)
reduces Combined traffic on citations
to 126,887,820 bytes but requires
1,844,688 stored bytes.

Adding the other 52 calls gives these
whole packet results. The repeated
unbound OPS counts again. Per-process
RSS takes the larger timed worker in
each arm. Build RSS includes the raw
source and construction temporaries.
It varies independently of scan space.

| Anchor input | Rows emitted | Current ms | Combined ms | Timed RSS B, Current / Combined | Build RSS B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixture | 11,409,016 | 2194.61 / 2041.83 | 575.40 / 504.93 | 10,518,528 / 11,730,944 | 89,915,392 |
| Citations | 8,468,366 | 875.05 / 741.99 | 279.99 / 279.24 | 4,521,984 / 4,685,824 | 34,848,768 |
| Ontology | 1,269,206 | 180.21 / 183.90 | 60.23 / 52.91 | 3,293,184 / 3,473,408 | 8,552,448 |
| Dense | 3,158,784 | 48.06 / 49.92 | 56.21 / 60.74 | 2,621,440 / 2,736,128 | 13,205,504 |

This supports a mechanism for avoiding
repeated decompression and redundant
heap entries in many training queries.
The large receipt cannot isolate their
contributions to its timeout. It also
cannot establish how many row buffers
would be refused under the local cap.
A fresh, separately registered comparison
at that scale is necessary.

### Reproduction

The source pin is
`0b6ae4db34c57ab9818b7af56a6c6262ba6c87fb`.
The macOS panel binary SHA-256 is
`a935fd40e193ccc1da6ea10490b2c783993249f81b37e76da4a76e6f92354bb2`.
Use the receipt revision for replay.
Capture from the source pin using
an empty output directory and the
training dumps registered in revision
52. The scratch volume needs 15 GiB
free throughout the experiment.
Each worker has a 180-second deadline.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_sweep.py
for ledger in "$d"/evidence/sweep-*-v55.jsonl.gz
do
    python3 -B "$d/sweep_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel56b"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
for label in anchors bands one wide zero
do
    layout="$label"
    budget=16777216
    case "$label" in
        anchors) cases=(mixture ontology citations dense shared disjoint ragged overflow extreme) ;;
        bands) cases=(ontology citations shared disjoint ragged) ;;
        one|wide) cases=(citations dense shared ragged overflow) ;;
        zero) cases=(citations shared ragged overflow)
              layout=anchors
              budget=0 ;;
    esac
    for name in "${cases[@]}"
    do
        file="$new/sweep-$name-$label-v55.jsonl"
        nice -n 15 python3 -B "$d/sweep_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout" --budget "$budget"
        python3 -B "$d/sweep_panel.py" "$file" --replay
    done
done
```

## Revision 56. Build both directions in the packed output

Revision 55 changes only queries.
Its million-row constructor still
peaks at 89,915,392 process bytes
for a 3,650,916-byte image. This
experiment asks whether **the final
compressed directories themselves**
can place occurrences and reverse
references during construction.

```text
Before
  SPO → per-predicate (subject, object) vectors
      → sorted column labels and searched rank pairs
      → profile, chains, count arrays and unpacked tags
      → packed image

After
  SPO census → support bounds → per-predicate integer keys
  SPO ranks  → packed subject gaps       │
                sorted (object, rank) ←─┘
                  ├─ consecutive ranks → all width costs
                  ├─ segment counts → final two packed directories
                  └─ replay segments → advance both directories
                                     → planes, targets and inverse tags
                                       in their final locations
```

The image and row order are identical
for the same band policy. The new
[constructor](../bench/vldb/unified/adaptive/streamed/direct.rs)
is opt-in, takes a borrowed ascending
SPO slice and collapses equal rows.
It rejects descents, more than
2^32−1 input positions, widths above
10 and policies other than Anchors
or Bands. Empty input is valid.
The streaming and external builders
are unchanged. This algorithm still
requires the input to be in memory.

Vertical partitioning appears in
[TripleBit](https://istc-cc.cmu.edu/publications/papers/2013/p517-yuan.pdf#page=3).
[Quesadilla](https://willowahrens.net/assets/documents/mueller_sparse_2020-1.pdf#page=1)
uses input order to reduce partial
sorts, while [TACO](https://compilers.stanford.edu/publications/taco-formats.pdf#page=12)
separates coordinate insertion from
appending. Histogram, prefix sum and
scatter are established [sparse matrix
transpose](https://synergy.cs.vt.edu/pubs/papers/wang-transposition-ics16.pdf#page=3)
steps. Even reusing the destination
pointers as counters has a direct
precedent in [SciPy's CSR conversion](https://github.com/scipy/scipy/blob/main/scipy/sparse/sparsetools/csr.h#L408-L449).
The narrower question here is whether
*two differently sized, gap-compressed
prefixes* can do this together at their
final field widths. The algorithm below
shares their single first-segment flag
and ends with both fields already in
the persisted form.

### Sorting and choosing a band width

A first pass counts distinct triples
and subject ranks per predicate and
records endpoint extrema. For a
predicate with R distinct subjects,
let r = ceil(log2 R), and let a and z
be its smallest and largest object
IDs. A second pass assigns subject
ranks x in order. The first appearance
of x writes the final subject gap
s − first − x. Because each predicate
subsequence is already in SO order,
the rank increments precisely when
the subject changes.

For each distinct edge form the
[integer key](../bench/vldb/unified/adaptive/streamed/direct/slots.rs)

```text
((object − a) << r) | x
```

when r + bit_length(z−a) ≤ 64. Ordering
these keys by value orders (object, x)
lexicographically. Every key is unique.
Fit takes the first sufficient width
among 16, 32 and 64. Wide always
uses 64 bits where sufficient. For a
larger span, both store the source
ordinal above the 32-bit subject rank,
sorting by the referenced object and
then the rank. Ordinal forces that
indirection even when a smaller key
would work. All three perform a local
unstable sort for each predicate.

A [single pass](../bench/vldb/unified/adaptive/bands/assembly.rs)
over the ordered keys counts C objects
and computes the segment count T for
each candidate width b. The first rank
of an object always opens a segment.
For consecutive distinct ranks x and y
of that object, the boundary remains
exactly for b ≤ floor(log2(x XOR y)).
A reverse prefix sum over the eleven
buckets gives the counts for all
widths. These are the same consecutive
ranks encountered in source order by
the original per-object table. Thus
the existing price function and tie
rule choose the identical width.
Fixed b bypasses that choice.

### One shared bit for two prefixes

Write n for predicate edges and
G = ceil(R / 2^b) for occupied subject
bands. Let aᵢ count occurrences in
band i and tᵢ count its distinct objects.
Band ranks come from occupied subjects,
so aᵢ ≥ tᵢ ≥ 1. The two final directories
store inclusive excesses

```text
Aᵢ = sum over j ≤ i of (aⱼ − 1)
Dᵢ = sum over j ≤ i of (tⱼ − 1).
```

Their respective widths are
bit_length(n−G) and bit_length(T−G).
Each may independently be zero.
The [builder](../bench/vldb/unified/adaptive/bands/assembly/place.rs)
initializes both to zero, with one
additional zero bit per band.

An occupied (object, band i) segment
of length m increments the two fields
by (m−1+h, h), where h is the previous
seen bit for i. Set that bit. The first
segment contributes m−1 occurrences
and zero targets. Every later segment
contributes m and one target. Thus a
complete pass leaves local excesses
(aᵢ−1, tᵢ−1). Convert these in place to
*exclusive* prefix sums, using constant
temporary state, then clear the bits.

Replay exactly the same segments and
increments. With u and v the newly
updated fields for i, assign

```text
occurrence slots   [i+1+u−m, i+1+u)
target slot        i+v.
```

For the first segment u equals the
preceding bands' excess plus m−1.
Its start is therefore the total
preceding occurrence count. Likewise
the first target slot is the number
of preceding targets. Subsequent
updates advance the right ends by
m and one. This proves disjointness
and complete coverage even as bands
interleave. At completion the fields
are exactly Aᵢ and Dᵢ. During counting
they never exceed the final totals.
During replay they are prefixes plus
a partial local excess, again bounded
by those totals. All intermediate
values fit the [packed fields](../bench/vldb/unified/adaptive/packed/draft.rs)
without widening or relocating them.

Within a band, segments arrive in
object order and members in subject
rank order. Write the target rank and
vertical planes at the assigned slots.
In object order, append the object gap
and its inverse segment count prefix.
For each segment write its band and
low start bits directly to the next
[inverse tag](../bench/vldb/unified/adaptive/bands/inverse.rs).
The sample at a physical block end
is assigned by the unique segment
containing that slot. Terminal bits
and their prefix counts follow the
[same stream order](../bench/vldb/unified/adaptive/bands/stream.rs).
This proves byte equality for both
anchor and plain images, including
the framing and empty-width columns.

### Costs and controls

For M input positions, N distinct
triples, K predicates and nₚ edges
per predicate, two ordered map passes
take O(M log(K+1)) time. Local sorts
take O(sum nₚ log(nₚ+1)). Subsequent
work is linear in N for bounded b
plus the small width price search per
predicate. Indirect comparisons can
make two unrelated reads of the raw
source per comparison. Integer keys
avoid those reads after formation.
Direct packed increments require
one or two words per nonzero-width
field and can cause scattered writes.
The cost model counts actual key
capacities and the seen arrays. It
makes no assumption of cache hits.

For key width wₚ in bytes, slot space
is S = sum wₚ nₚ, bounded by 8N.
Source positions still occupy 24M
bytes. Subject gap arrays already
belong to the final image. While
constructing p in increasing predicate
order the explicit staging capacity is

```text
sum over j ≥ p of wⱼ nⱼ  +  8 ceil(Gₚ / 64).
```

The maximum may occur after the first
predicate. Completed slot vectors are
dropped before the next one starts.
The formula excludes the O(K) map and
part descriptors, the immutable input,
the final image in memory, sort stack
and allocator overhead. A large K can
overwhelm the slot savings. Timed worker
RSS includes all of them, loading and
serialization. No constructor opens a
scratch file. The driver retains one
reference plus the candidate during
each bytewise comparison.

The [comparison](../bench/vldb/unified/adaptive/assemble_panel.py)
runs Current, Ordinal, Wide, Fit, then
the same arms in reverse. Every arm
uses a fresh one-worker process on
the same input. It checks the files
byte for byte, records SHA-256, and
independently counts the supports,
segments, staging widths and peaks from
the raw source and stored band widths.
The [small checks](../bench/vldb/unified/adaptive/streamed/direct/tests.rs)
cover duplicate input, all 512 subsets
of a three-by-three relation, all
candidate band widths and both storage
policies. They reopen the images and
verify all six enumerations, including
maximal IDs and indirect sort keys.

### Evidence

All 232 workers across 29 case and
layout pairs produced byte-identical
images against the first Current
build of each pair. [Replay](../bench/vldb/unified/adaptive/test_assemble.py)
also matches the source and image
hashes of all 24 shared cases from
revision 55. That previous experiment
checked scan output. The additional
five construction fixtures here test
image equality and counts.

The table reports the maximum process
RSS across two launches, in bytes.
Staging is the maximum of the explicit
Fit capacity formula. Input, allocator
and part memory are included only in
process RSS. These workers use the
[panel loader](../bench/vldb/unified/adaptive/panel.rs)
which first reads the file and collects
decoded triples into a new vector. Both
24N-byte allocations can be live during
loading. This differs from streaming
the file into a pre-sized vector.

| Anchor input | Edges | Image B | Fit staging B | Current RSS B | Fit RSS B |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Mixture](../bench/vldb/unified/adaptive/evidence/assemble-mixture-anchors-v56.jsonl.gz) | 1,000,000 | 3,650,916 | 4,000,016 | 89,456,640 | 58,933,248 |
| [Citations](../bench/vldb/unified/adaptive/evidence/assemble-citations-anchors-v56.jsonl.gz) | 352,807 | 1,026,112 | 1,411,236 | 36,995,072 | 22,085,632 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/assemble-ontology-anchors-v56.jsonl.gz) | 71,496 | 345,976 | 285,992 | 9,011,200 | 6,799,360 |
| [Single subject](../bench/vldb/unified/adaptive/evidence/assemble-hub-anchors-v56.jsonl.gz) | 262,144 | 800,376 | 1,048,584 | 31,948,800 | 17,022,976 |
| [Diagonal](../bench/vldb/unified/adaptive/evidence/assemble-diagonal-anchors-v56.jsonl.gz) | 262,144 | 1,390,184 | 2,129,920 | 37,519,360 | 18,661,376 |
| [Sparse 64-bit IDs](../bench/vldb/unified/adaptive/evidence/assemble-span-anchors-v56.jsonl.gz) | 262,144 | 4,273,768 | 2,129,920 | 42,926,080 | 21,594,112 |
| [32,768 predicates](../bench/vldb/unified/adaptive/evidence/assemble-many-anchors-v56.jsonl.gz) | 65,536 | 3,591,396 | 131,080 | 32,800,768 | 40,894,464 |

All three new arms reduce RSS in both
passes on 28 of 29 pairs. They lose
on 32,768 two-edge predicates. The
131,080-byte Fit working arrays there
coexist with 32,768 pending records and
many tiny allocations. Counting only
the arrays would badly understate the
peak. In the [boundary fixture](../bench/vldb/unified/adaptive/evidence/assemble-boundary-anchors-v56.jsonl.gz)
Fit uses all four cases in a single
build, with 512 short keys and 1,024
each in the three other classes.

For the million-row mixture, the 128
predicates contain 400,000 subject and
138,970 object ranks, 446 bands and
518,524 segments in total. All keys
fit 32 bits. The following constructor
times exclude loading and serialization.
Process CPU includes both. These are
shared macOS host diagnostics.

| Plan | Staging B | Max RSS B | Constructor ms, two passes | Process CPU ms, two passes |
| --- | ---: | ---: | ---: | ---: |
| Current | unmetered | 89,456,640 | 158.98 / 113.35 | 159.73 / 134.49 |
| Ordinal | 8,000,016 | 62,914,560 | 222.94 / 161.52 | 202.60 / 185.95 |
| Wide | 8,000,016 | 62,783,488 | 134.60 / 104.92 | 146.43 / 128.55 |
| Fit | 4,000,016 | 58,933,248 | 143.31 / 107.99 | 143.58 / 133.26 |

Forcing indirect comparisons increases
constructor time in 40 of 58 paired
launches. Fit is slower in 17, including
both passes for [dense anchor](../bench/vldb/unified/adaptive/evidence/assemble-dense-anchors-v56.jsonl.gz)
and for four one-row layouts. The
million-row input favors Wide on time
and Fit on measured space. Neither
conclusion establishes an end-to-end
ingest rate at scale.

### Reproduction

The source pin is
`eff3cbdcd63f005b35632aa37eb4bfaeec60b81e`.
The macOS panel binary SHA-256 is
`4b2d5e0384852c8e80881683152176d73583783927eede5ce29cbfb137c1432b`.
Use the receipt revision to replay
and the source pin for new captures.
The registered training paths and
15 GiB free-space reserve are the same
as in revision 55.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_assemble.py
for ledger in "$d"/evidence/assemble-*-v56.jsonl.gz
do
    python3 -B "$d/assemble_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel57"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
for layout in anchors bands one wide
do
    case "$layout" in
        anchors) cases=(mixture ontology citations dense shared disjoint ragged overflow extreme many span hub diagonal boundary) ;;
        bands) cases=(ontology citations shared disjoint ragged) ;;
        one|wide) cases=(citations dense shared ragged overflow) ;;
    esac
    for name in "${cases[@]}"
    do
        file="$new/assemble-$name-$layout-v56.jsonl"
        nice -n 15 python3 -B "$d/assemble_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout"
        python3 -B "$d/assemble_panel.py" "$file" --replay
    done
done
```

## Revision 57. Delay a band's first read until its rank can win

The two queues in revision 55 reduce
many comparisons but require up to
two pushes per edge. A single queue
can merge successive wins in a batch.
That customary solution opens every
predicate at startup. Under a shared
budget, just one retained band per
predicate may already force refusals.
The experiment below holds the physical
relation fixed and tests whether the
queue can also control *when* a band
must exist.

```text
Before
  First endpoint ranks → outer heap → tied endpoints → tail heap
                             │
                             └─ retain each row buffer until its next use

Eager control
  First edge of every predicate → one queue of complete keys
                                 → emit until the next rival wins

Deferred and Released
  First endpoint only → one queue of lower bounds and exact keys
        ├─ uncontested → drain complete local ranks
        ├─ contested   → read next tail and compare with runner-up
        └─ done with rank
              ├─ expose only next endpoint
              └─ Released drops a finished row band immediately
```

Tournament and loser-tree merging are
established techniques. [Kuhrt et al.](https://www.wild-inter.net/publications/kuhrt-seeger-wild-graefe-2025.pdf#page=8)
describe the runner-up along a winner's
path. [ClickHouse](https://github.com/ClickHouse/ClickHouse/blob/master/src/Core/SortCursor.h#L707-L758)
detects batches by comparing against
the next eligible child. We use linear
per-row comparison as the eager control.
The experiment here combines withheld
endpoint tails, early release of completed
bands and an input-derived upper
bound on live allocations. It does not
rely on a new claim about batch merging.

### One queue for unknown and known tails

We compare five [plans](../bench/vldb/unified/adaptive/query/scan/broad.rs)
on the same image. Turns charges one
push per edge and Combined uses the
two queues, both from revision 55.
Batch, Deferred and Released use the
[new scheduler](../bench/vldb/unified/adaptive/query/scan/broad/runs.rs).
Only multi-predicate, endpoint-first
orders require such scheduling. For
one predicate, PSO and POS the new
arms retain Turns. All other fallback
conditions of revision 55 still apply.

Consider a complete scan of N edges.
The K predicate indices i increase
in predicate ID order. For a stream
whose next first endpoint is x and
whose next second endpoint is y, let
a *pending rank* be a queue key
(x, None, i). A ready tail has key
(x, Some(y), i), with None strictly
before any Some, including Some(0).
The distinction needs a tag, so every
64-bit RDF ID remains usable.

* For SPO and OPS, only pending ranks
  are needed. Order by (x,i). A winning
  rank can emit all its tails in order
  because the predicate already decides
  between equal first endpoints.
* For SOP and OSP, a pending rank is a
  strict lower bound on its next output.
  Remove the minimum key and remember
  the next queue key as a fixed bound.
  Open the winner's rank if pending.
  If another stream has the same x,
  compare each ready tail against that
  bound. Put a losing tail back as a
  ready key, without reading it again.
  Otherwise emit the tail immediately.
* At a rank boundary, continue on the
  same stream when its next pending
  key precedes the bound. Otherwise
  queue that key. With no competitor
  left, drain the stream. Released can
  also discard a completed row band
  at this boundary.

At each emission the candidate precedes
every competitor's lower bound, hence
every competitor's true key. When
two pending ranks tie on x, opening
one can lose immediately. Such a pop
counts as empty. Each turns a pending
rank into a ready tail. A popped ready
tail must emit, since all competitors
are bounded below by their queue keys.
Progress follows, including at maximal
IDs. A cancelled query returns before
looking up another row.

### Work bounds

Let R count maximal constant-predicate
runs in the **output**. Batch has a
complete candidate per active stream.
After removing its minimum, it emits
until that predicate would lose to
the fixed runner-up. Thus each pop is
exactly one maximal run and it pushes
exactly R times. All queues finish empty.

As in revision 55, U counts distinct
(predicate, first endpoint) pairs.
For SOP and OSP, C counts edges whose
first endpoint occurs in at least two
predicates. Set C = 0 for SPO and OPS.
In the two delayed arms a rank is queued
pending at most once and each contested
edge can be queued ready at most once.
Writing H for pushes, B for productive
pops and E for empty pops gives

```text
R ≤ B ≤ B + E = H ≤ U + C ≤ 2N.
```

This never exceeds Combined's pushes.
It can exceed Batch's or Turns' pushes
when predicates alternate. In the
four-predicate maximal-ID test every
queue can have the same first and
second endpoints. Discovering their
first tails takes four empty pops in
SOP and OSP even though only four
rows will be emitted. Every insertion,
including an unresolved rank, charges
one sorted and one buffered entry.
The additional scheduler work is
O(N + H log K) with O(K) state.

### Peak storage from intervals

Only Released enforces the following
bound, and only on the four competing
orders. For subject-major schedules,
assign each eligible band its closed
interval of subject IDs from the first
to the last rank in that band. The
weight is 4(m+h) bytes for m slots and
h subjects. Direct singletons and
oversized groups use zero weight.
For object-major schedules use the
whole predicate's closed interval
of object IDs. Its weight is 8 ceil(F/64)
for F boundary bits from revision 55.

Let L(x) sum the interval weights
covering ID x and let M be its maximum.
A band opens only after its first rank
wins the queue, or inside a run when
that rank is no larger than any rival.
In either case its first ID is globally
minimal among pending endpoints.
A retained band at that moment must
have started by x and must still have
an endpoint at least x. The latter
holds because the [cursor](../bench/vldb/unified/adaptive/bands/ordered.rs)
drops a forward buffer at the end of
its last rank and releases reverse
state at predicate exhaustion. Thus
every simultaneous allocation is
covered by L(x). A fresh buffer has
exact capacity, because none is grown
across a forward band boundary.

Consequently the peak charged array
space is at most min(M, budget).
A budget at least M must admit every
eligible allocation. The sufficient
bound need not be tight. Overlapping
closed endpoints, including multiple
predicates at one x, can drain in
sequence. A whole group may also
decline a link word exceeding 32 bits,
regardless of the budget. Neither
queue capacity nor allocator behavior
is included in M. Released pays an
additional width read per transition
between subject ranks and can allocate
many more bytes cumulatively.

The [independent model](../bench/vldb/unified/adaptive/frontier_check.py)
sorts raw triples in each competing
order to count R, and computes L by
adding positive weight at each first
ID and negative weight at the integer
after the last ID. Python integers
allow that successor even at the
largest RDF term. The [driver](../bench/vldb/unified/adaptive/frontier_panel.py)
uses the same packet, exact sorted
row oracle, fold, mirrored scheduling
and admission counters as revision 55.
[Small controls](../bench/vldb/unified/adaptive/query/scan/broad/tests.rs)
test cancellation, ties, all term
extremes and a 192-byte bound whose
eligible allocations all fail at 191.

### Evidence

The [replay test](../bench/vldb/unified/adaptive/test_frontier.py)
covers 44 case, layout and budget
combinations, 12,760 independently
checked queries and 25,520 timed calls.
For the 28 cases shared with revision
55 the images, raw inputs and packets
match exactly. All 3,248 prior Turns
and Combined query records also match
in every earlier deterministic field.
The five plans use a 16 MiB cap unless
a smaller budget is specified.

Of 124 complete orders requiring a
merge, Released pushes strictly fewer
keys than Combined in 70. It exceeds
Turns in 18. It lowers refusals against
Combined in exactly two, SPO and SOP
of the interleaved test at 16,384 bytes.
In this set no Released scan increased
refusals relative to Combined. Only
the absolute interval bound is proved.

For the [million-row mixture](../bench/vldb/unified/adaptive/evidence/frontier-mixture-anchors-v57.jsonl.gz),
the following values sum one visit of
each complete order. Times are totals
of the six timers, separately for
each mirrored pass. Cumulative bytes
count every band allocation over
the six calls. Only the three new
plans measure empty pops directly.

| Plan | Pushes | Empty pops | Sorted entries | Cumulative B | Pass 1 ms | Pass 2 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Turns | 4,000,000 | — | 7,000,000 | 3,193,560 | 453.46 | 421.55 |
| Combined | 2,327,917 | — | 5,327,917 | 3,193,560 | 286.39 | 276.52 |
| Batch | 1,287,635 | 0 | 4,287,635 | 3,193,560 | 320.18 | 321.34 |
| Deferred | 1,798,991 | 507,296 | 4,798,991 | 3,193,560 | 320.13 | 335.16 |
| Released | 1,798,991 | 507,296 | 4,798,991 | 12,281,048 | 318.63 | 320.56 |

Raw output order predicts exactly
1,287,635 predicate runs. The two
delayed arms split these runs into
1,291,695 productive pops. Peak band
capacity remains 1,056,256 bytes in
all five arms. Including cursor and
queue storage gives 1,103,360 bytes.
All but Released charge 784,764,030
logical reads plus scratch writes in
bytes. Released adds 799,744 width
reads. With [4 KiB](../bench/vldb/unified/adaptive/evidence/frontier-mixture-small-v57.jsonl.gz)
the two delayed arms and Combined
each refuse 1,513 allocations. Batch
refuses 1,561. The smaller queue counts
do not suffice to improve either local
time against Combined under either cap.

More concentrated pressure isolates
what the bound does buy. These counts
sum the six complete queries. Peaks
refer only to band buffers. Traffic
combines logical reads and writes.
The [apart input](../bench/vldb/unified/adaptive/evidence/frontier-apart-wide-v57.jsonl.gz)
has 64 predicates with disjoint support
intervals. The [interleaved input](../bench/vldb/unified/adaptive/evidence/frontier-stair-wide-v57.jsonl.gz)
has 16 predicates with overlapping
supports and 128 disjoint subject
bands. Both use forced width 10.

| Input and budget B | Plan | Pushes | Peak B | Refusals | Traffic B | Passes ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| [Apart 4096](../bench/vldb/unified/adaptive/evidence/frontier-apart-fit4-v57.jsonl.gz) | Combined | 131,072 | 4,096 | 0 | 42,624,576 | 12.97 / 16.94 |
| Apart 4096 | Batch | 256 | 4,096 | 126 | 53,642,268 | 19.15 / 19.27 |
| Apart 4096 | Deferred | 256 | 4,096 | 0 | 42,624,576 | 12.35 / 14.31 |
| [Interleaved 16384](../bench/vldb/unified/adaptive/evidence/frontier-stair-fit16-v57.jsonl.gz) | Combined | 459,520 | 16,384 | 210 | 785,144,466 | 225.45 / 231.07 |
| Interleaved 16384 | Batch | 512 | 16,384 | 240 | 852,365,856 | 281.51 / 249.29 |
| Interleaved 16384 | Deferred | 512 | 16,384 | 210 | 785,144,466 | 222.08 / 216.58 |
| Interleaved 16384 | Released | 512 | 16,384 | 0 | 314,649,248 | 75.30 / 72.51 |
| [Interleaved 16383](../bench/vldb/unified/adaptive/evidence/frontier-stair-short16-v57.jsonl.gz) | Released | 512 | 1,536 | 384 | 1,175,415,200 | 386.00 / 364.14 |

The one-byte difference straddles
the per-band size itself. All 128
bands fall back in each forward order.
For [apart without anchors](../bench/vldb/unified/adaptive/evidence/frontier-apart-raw96-v57.jsonl.gz)
the object-side bound is 96 bytes.
At that cap an OPS scan refuses 63
eager carry arrays but none under
Deferred. On the [ontology](../bench/vldb/unified/adaptive/evidence/frontier-ontology-anchors-v57.jsonl.gz)
Released reduces peak band capacity
from 57,344 to 32,444 bytes, with
higher cumulative allocation. On
[fully alternating predicates](../bench/vldb/unified/adaptive/evidence/frontier-weave-wide-v57.jsonl.gz),
Deferred's 65,536 empty pops erase
all queue savings against Combined.

These are local training controls.
Timing on this shared host illustrates
tradeoffs without establishing speed
at 100 million rows. Combined remains
a valuable control wherever allocation
pressure is low and predicates overlap.

### Reproduction

The source pin is
`afba669e96c227f10327b097f335d08bdb52a799`.
The macOS panel binary SHA-256 is
`1039aa62086ccca74c5e0e557ac81b224a2e399a047fb287b82f191ae4a3ae8b`.
Use the receipt revision for replay,
the source pin for new measurements
and the registered dumps of revision
52. Each run keeps a 15 GiB reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_frontier.py
for ledger in "$d"/evidence/frontier-*-v57.jsonl.gz
do
    python3 -B "$d/frontier_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel58"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
capture_frontier() {
    local label="$1" layout="$2" budget="$3" name file
    shift 3
    for name in "$@"
    do
        file="$new/frontier-$name-$label-v57.jsonl"
        nice -n 15 python3 -B "$d/frontier_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout" --budget "$budget"
        python3 -B "$d/frontier_panel.py" "$file" --replay
    done
}
capture_frontier anchors anchors 16777216 mixture ontology citations dense shared disjoint ragged overflow extreme
capture_frontier bands bands 16777216 ontology citations shared disjoint ragged
capture_frontier one one 16777216 citations dense shared ragged overflow
capture_frontier wide wide 16777216 citations dense shared ragged overflow apart stair weave stacks
capture_frontier zero anchors 0 citations shared ragged overflow
capture_frontier fit4 wide 4096 apart
capture_frontier short4 wide 4095 apart
capture_frontier fit16 wide 16384 stair
capture_frontier short16 wide 16383 stair
capture_frontier raw96 bands 96 apart
capture_frontier woven wide 4096 weave stacks
capture_frontier small anchors 4096 mixture ontology citations shared ragged
```

## Revision 58. Enumerate both sides of dense bands from the same image

The dense loss in revision 55 raises
a question about the interpretation of
one physical occurrence stream. Its
existing boundaries tell us how many
elements a segment contains. Can a
reader exploit that count to skip
rank probes and construct a smaller
transpose **without changing the image**?

```text
Before
  Ordered subject scan → one temporary link per occupied cell
  Ordered object scan  → one local rank probe per occupied cell

After
  Same occurrences, terminal words, directories and inverse tags
     ├─ subject band
     │    ├─ complete → emit every target in order
     │    ├─ few holes → link missing targets per subject
     │    └─ other → retain occupied links or stripe fallback
     └─ object segment and hole discovery
          ├─ complete → infer consecutive ranks
          ├─ probe bound wins → find successive rank gaps
          └─ other → read local ranks in sequence
```

A full chunk can be reconstructed
from its cardinality and universe in
[partitioned Elias–Fano](https://pages.di.unipi.it/rossano/assets/pdf/papers/SIGIR14.pdf#page=5).
Variants of the [k²-tree](https://users.dcc.uchile.cl/~gnavarro/ps/spire13.3.pdf#page=5)
encode regions full of ones. The
contribution tested here is narrower.
From a stationary format we derive
a per-segment probe bound that serves
both inverse enumeration and forward
scratch construction. No priority is
claimed for complements, closure by
cardinality, or gap search itself.

### A resettable gap count

Let h be the number of occupied subject
ranks in the band, accounting for a
short final band. Consider one target
with n sorted, distinct local ranks in
[0,h). Let d = h − n. The reader knows
h and n before probing any local ranks.
If d = 0, all ranks are implied. If

```text
0 < d ceil(log2(n+1)) < n
```

the Search plan uses the following
[transition](../bench/vldb/unified/adaptive/bands/ordered/gaps.rs).
Otherwise read each rank exactly once
and derive the intervening gaps by
subtraction. For h ≤ 1024 all costs
in this decision fit a machine word.

Maintain a suffix of m unconsumed
slots and its possible domain [r,h).
Initially m = n and r = 0. Write v[j]
for its j-th slot. The excess

```text
e[j] = v[j] − r − j,        0 ≤ j < m
e[m] = h − r − m
```

is nonnegative and nondecreasing by
strict order. The terminal value is
virtual. If it is zero, emit [r,h)
and finish. Otherwise find the first
positive excess j by binary search on
the m physical slots. Start with
v[m] = h and remember the last rank
that moved the upper bound. This
retains v[j] without another read.

Exactly [r,r+j) is present before the
first gap. Exactly [r+j,v[j]) is then
absent. Consume j slots and continue
at r = v[j]. Even j = 0 consumes at
least one absent rank. With j = m the
gap is a trailing one and all slots
have been consumed. This partitions
the whole domain, with both the present
and absent substreams in rank order.
The possibilities for a cut halve
up to rounding at each comparison,
so the number of local probes is at
most d ceil(log2(n+1)). The decision
above makes that strictly less than n.
A repeated probe of one slot is still
charged in full. The three regimes use
constant state for a suspended segment.

The proof assumes the same trusted
images as revision 55. A corrupted
producer that placed duplicate ranks
in a segment could falsify the
inference. The experiment needs valid
set-valued RDF and does not certify
such producers.

### Which direction uses which side?

The inverse [cursor](../bench/vldb/unified/adaptive/bands/ordered.rs)
keeps the carry logic of revision 55
and emits the present intervals. In
subject order the [transpose](../bench/vldb/unified/adaptive/bands/ordered/scatter.rs)
knows M slots and T distinct targets
for a complete band before visiting
any segment. It takes one of four paths.

* With h = 1, iterate targets directly.
* With D = hT − M = 0, all T targets
  are present in every row. Neither
  terminal words nor local ranks are
  needed to build links.
* If 0 < D < M, use D links for missing
  cells. Segment ends are found in
  descending physical order, reading
  each intersected terminal word once.
  For each target, prepend its ordinal
  to every absent row. No row contributes
  twice in the same target. Its resulting
  list therefore increases strictly.
  To emit a row, walk its T ordinals
  and skip each linked ordinal once.
* Otherwise build M occupied links as
  in revision 55.

For L links the head array and slots
cost 4(h+L) bytes. Link admission
requires both enough free capacity
and bit_length(L) + bit_length(T−1) ≤ 32.
Either failure leaves the original
stripe path available. When D < M,
the complemented walk visits hT = M+D
cells to produce M outputs. At most D
links are consumed. With a complete
scan and positive admission, substituting
D reduces logical link reads **and**
writes from 4(h+2M) to 4(h+2D) bytes
each. Inferring a complete band removes
all those transfers, plus the terminal
word reads. Each avoided local rank
probe saves 8b logical bytes for b bit
planes. Cache behavior and wall time
are separate questions.

These bounds compare groups admitted
in the same way. If only the smaller
representation fits, a scan can spend
more on scratch than the old stripe
fallback. Under partial budgets,
growing and retaining buffers across
groups also affects later admissions.
No per-query dominance is assumed.

### Fixed ablations and verification

The [four plans](../bench/vldb/unified/adaptive/query/scan/broad.rs)
keep the two queues of revision 55.
Combined retains occupied lists and
literal rank reads. Rectangles infers
complete bands and complete inverse
segments. Missing adds missing-cell
lists and skips complete segments
during hole discovery. Search adds
the gap transition in both directions.
All image construction, size and
ordinary prefix fallbacks are unchanged.
Extra cursor fields count toward queue
capacity even on the control. Logical
rank counters cover admitted dense and
sparse scans. Stripe fallback has its
own reads, outside those counters.

The [model](../bench/vldb/unified/adaptive/dense_check.py)
groups raw subject ranks by target.
It locates contiguous gaps by adjacent
differences and counts comparisons of
Python's bisect on the predicted cut
indices. This needs no rank decoder.
The model predicts both directions'
exact probe and link counts, forward
scratch writes and the change in read
traffic under equal fallback. The
[driver](../bench/vldb/unified/adaptive/dense_panel.py)
uses the same 58 queries, direct sorted
row comparisons and mirrored separate
timings as revision 55. Its caps are
zero and 16 MiB. At the local limit of
one million rows the latter covers
the allocation bound of revision 55.

The [small tests](../bench/vldb/unified/adaptive/bands/ordered/tests.rs)
cover all nonempty three-by-three
relations, every nonempty subset of
each height through twelve, every
band width, both codecs and unaligned
boundaries. One group of 16 subjects
and 32,768 objects omits one subject
per object. An occupied list needs
19 + 15 bits, a missing list 16 + 15.
At 131,136 bytes the latter fits
exactly. One byte less forces fallback.
Each optimized direction reads 131,072
local ranks for 491,520 edges.

### Evidence

The [replay](../bench/vldb/unified/adaptive/test_dense.py)
checks 48 combinations, 11,136 queries
checked row by row against sorted
triples, and 22,272 timed calls. On the 28
earlier combinations the images, raw
sources and trace hashes match.
Every earlier deterministic field of
the 1,624 Combined calls matches
revision 55 except control memory.
The larger cursor adds 32 bytes per
lane in the measured 64-bit build.
In the 128-predicate mixture the
largest queue and cursor allocation
is now 51,200 bytes, up from 47,104.

Each table entry sums logical reads
and band scratch writes, in bytes.
Each of the six orders contributes
one unbound scan. The hole patterns
use forced width 10. The other rows
use the original anchor policy.
All receive a 16 MiB band budget.

| Input | Combined | Rectangles | Missing | Search |
| --- | ---: | ---: | ---: | ---: |
| [Full](../bench/vldb/unified/adaptive/evidence/dense-dense-anchors-v58.jsonl.gz) | 50,077,485 | 18,564,909 | 18,564,909 | 18,564,909 |
| [Isolated holes](../bench/vldb/unified/adaptive/evidence/dense-pinhole-wide-v58.jsonl.gz) | 131,626,341 | 131,033,541 | 120,852,789 | 26,996,949 |
| [Streaks](../bench/vldb/unified/adaptive/evidence/dense-streak-wide-v58.jsonl.gz) | 123,395,988 | 122,837,508 | 113,885,892 | 26,012,292 |
| [Endpoint holes](../bench/vldb/unified/adaptive/evidence/dense-edges-wide-v58.jsonl.gz) | 131,451,243 | 121,744,923 | 102,476,187 | 27,743,067 |
| [Stripes](../bench/vldb/unified/adaptive/evidence/dense-striped-wide-v58.jsonl.gz) | 74,155,926 | 74,155,926 | 72,955,206 | 72,955,206 |
| [Threshold](../bench/vldb/unified/adaptive/evidence/dense-break-wide-v58.jsonl.gz) | 38,292,369 | 38,292,369 | 35,899,185 | 22,890,225 |
| [Overflow](../bench/vldb/unified/adaptive/evidence/dense-rescue-anchors-v58.jsonl.gz) | 136,091,721 | 136,091,721 | 166,971,609 | 97,765,593 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/dense-ontology-anchors-v58.jsonl.gz) | 61,929,510 | 61,929,510 | 61,929,510 | 61,929,510 |
| [Citations](../bench/vldb/unified/adaptive/evidence/dense-citations-anchors-v58.jsonl.gz) | 276,719,763 | 276,719,763 | 276,719,763 | 276,719,763 |
| [Mixture](../bench/vldb/unified/adaptive/evidence/dense-mixture-anchors-v58.jsonl.gz) | 784,764,030 | 784,764,030 | 784,764,030 | 784,764,030 |

Across all 288 unbound order and case
combinations, Search reduces probes
in 117, links in 45 and traffic in
108 against Combined. It increases
traffic in none of these controls.
Sixty-six scans improve on Missing
alone. A skipped rank lookup at zero
bit width saves no logical bytes,
which explains the ontology's 8,460
fewer probes with equal traffic.

On the full matrix one forward scan
falls from 9,851,799 bytes to 3,541,911.
This crosses the
[original stripe cost](../bench/vldb/unified/adaptive/evidence/sweep-dense-anchors-v55.jsonl.gz)
of 5,202,528. On the 199,945-edge
isolated-hole case Search infers
14,820 ranks from complete segments,
then uses 11,652 probes for 1,184,850
remaining ranks over the six orders.
Forward transposes need 588 links,
down from 599,835. At height 128,
the threshold case skips ranks with
15 holes, but uses direct decoding
at 16, where 16 × 7 = 112 is exactly
the segment length.

The next table reports peak band
capacity across six orders and the
sum of their six timers in milliseconds
for each mirrored pass. Both controls
share the same larger cursor.

| Input | Combined peak B | Search peak B | Combined ms | Search ms |
| --- | ---: | ---: | ---: | ---: |
| Full | 32,832 | 128 | 12.67 / 12.52 | 8.49 / 8.87 |
| Isolated holes | 793,852 | 4,868 | 25.28 / 24.32 | 14.20 / 13.86 |
| Streaks | 744,444 | 54,276 | 22.64 / 23.66 | 15.18 / 15.13 |
| Endpoint holes | 793,392 | 5,328 | 23.83 / 20.34 | 13.78 / 14.37 |
| Stripes | 448,768 | 349,952 | 12.75 / 12.28 | 14.14 / 13.62 |
| Threshold | 232,324 | 32,892 | 6.91 / 6.83 | 5.52 / 5.95 |
| Overflow | 480 | 131,136 | 47.50 / 57.88 | 49.95 / 52.67 |
| Ontology | 57,344 | 57,344 | 18.21 / 18.21 | 18.24 / 18.22 |
| Citations | 131,072 | 131,072 | 59.27 / 58.20 | 57.75 / 59.29 |
| Mixture | 1,056,256 | 1,056,256 | 233.87 / 224.49 | 242.66 / 228.07 |

On twelve scans Search avoids a
fallback. The [zero-budget full case](../bench/vldb/unified/adaptive/evidence/dense-dense-zero-v58.jsonl.gz)
uses no dynamic link storage. For
overflow under both anchor and
[forced width](../bench/vldb/unified/adaptive/evidence/dense-rescue-wide-v58.jsonl.gz)
layouts, six newly admissible
forward scans increase peak band
space. Missing without gap search
also raises traffic on these six.
The aggregate traffic advantage of
Search in that case does not establish
a latency advantage in both passes.

In the striped case the mask excludes
seven residues out of sixteen.
Search makes no fewer rank probes.
The smaller transpose still walks all
candidate targets, and both passes
are slower. Both real training sets
and the million-row mixture have
unchanged traffic. The technique
addresses a density-dependent loss
and gives no evidence of faster
sparse scans at larger scale.

### Reproduction

The source pin is
`79e1fbb6b79f2b282c1b0e51b4077236f9d80ba1`.
The macOS panel binary SHA-256 is
`459d1994a63a3ef5d17041a02905bd040acd54fb74c4a22d890562d4c2d91d9b`.
Use the receipt revision for replay,
the source pin for new measurements
and the registered dumps of revision
52. Each run keeps a 15 GiB reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_dense.py
for ledger in "$d"/evidence/dense-*-v58.jsonl.gz
do
    python3 -B "$d/dense_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel59"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
capture_dense() {
    local label="$1" layout="$2" budget="$3" name file
    shift 3
    for name in "$@"
    do
        file="$new/dense-$name-$label-v58.jsonl"
        nice -n 15 python3 -B "$d/dense_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout" --budget "$budget"
        python3 -B "$d/dense_panel.py" "$file" --replay
    done
}
capture_dense anchors anchors 16777216 mixture ontology citations dense shared disjoint ragged overflow extreme pinhole streak edges striped rescue break
capture_dense bands bands 16777216 ontology citations shared disjoint ragged pinhole striped
capture_dense one one 16777216 citations dense shared ragged overflow
capture_dense wide wide 16777216 citations dense shared ragged overflow pinhole streak edges striped rescue break
capture_dense zero anchors 0 citations shared ragged overflow dense pinhole rescue
capture_dense none wide 0 dense pinhole rescue
```

## Revision 59. Let a live predicate hold its competitors' mask

The previous dense shortcut changes
no logical bytes on the two training
graphs. In a sparse predicate, most
endpoint ranks may have very short
tails. Then even revision 55 can visit
a heap once per result. This experiment
changes the temporary representation
of the next ranks in a multi-predicate
scan. It keeps both compressed axes
and the single band payload intact.

```text
Before
  All next first endpoints → heap of (ID, predicate rank)
                             → emit ordered tails

After
  First ID or new ID interval → far heap ────────┐
  Same interval successor     → low-ID rows ────┤
       └─ nonempty group of up to 64 predicates   │
            ├─ direct mask or                     ├─ compare two minima
            └─ offset to one predicate's slot     │
  Minimum group → detach its 64-bit mask ────────┘
                    └─ emit ordered tails, reusing freed slots
```

[BitMat](https://ceur-ws.org/Vol-401/iswc2008pd_submission_16.pdf#page=1)
encodes RDF with bit matrices.
[TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf#page=6)
uses a blocked ID–predicate bitmap
to find the predicates of a given
subject or object. [Radix heaps](https://www.princeton.edu/~alaink/Orf467F11/AhujaRadixHeap.pdf#page=1)
exploit integer priorities,
[Eiffel](https://www.usenix.org/system/files/nsdi19spring_saeed_prepub.pdf#page=5)
tracks bucket occupancy with bitmaps,
and
[Lucene's BooleanScorer](https://github.com/apache/lucene/blob/main/lucene/core/src/java/org/apache/lucene/search/BooleanScorer.java)
batches matching lists by document
window and can collect through a bit
set. These are substantial precedents.
The narrower question here is whether
the **current live predicates** can hold
all masks of a temporary ID–predicate
relation, while an ordered scan frees
a mask before its first member needs
a new position.

### The two minima

Number K predicate streams in ID
order starting at zero. A lane i
offers one next endpoint x at a time.
For power-of-two W write q(x) = floor(x/W)
and r(x) = x mod W. Place each lane's
first rank in a heap ordered by (x,i).
After a rank drains, send its next
rank to that heap only on a quotient
change. Call a successor within the
same quotient a follower. Represent
it by bit i of temporary row r(x).

At all times every follower shares
one quotient. Initially none exists.
A quotient cannot be left until
every pending key in it has been
popped. When the last key in the
old quotient drains, every row is
free before any successor can enter
a new quotient as a follower. Hence
the low row number identifies its
endpoint within the active quotient,
even when IDs have arbitrarily large
gaps. The implementation uses no
successor beyond the largest u64.

Take the smaller of heap and temporary
minima. This yields the same next
(x,i) as the single outer heap of
revision 55. Predicate-middle order
drains that lane's whole tail.
Predicate-last order with a tie
first gathers all lanes for x and
then merges their tails in the same
inner queue as before. All new
first endpoints are strictly larger
than x. Induction therefore recovers
the same order, including ties and
the sequence of band admissions.
Predicate-first orders and isolated
predicates bypass both queues. The
[shared merge](../bench/vldb/unified/adaptive/query/scan/broad/merge.rs)
supports cancellation at any emitted
row and preserves the prefix and
range fallback of revision 55.

### Who owns a live mask?

Divide predicate ranks into groups
g = floor(i/64). Within low endpoint
row r and group g use one bit per
active follower. A group summary marks
each occupied (r,g). The direct arm
stores every possible 64-bit mask.
The [owner arm](../bench/vldb/unified/adaptive/query/scan/broad/window.rs)
allocates one such word per predicate.

On the first insertion into (r,g),
use the slot of that predicate i.
Store i mod 64 in a one-byte address
at (r,g). The high bits of the slot
number are already g. Further inserts
OR their bits into that slot. Distinct
live groups cannot share an owner.
The owner belongs to the group and
each predicate has just one offered
rank. An address need only be valid
while its occupancy bit is set.

The delicate case is reuse. A member
can win, advance and offer another
follower before the group's remaining
members have emitted anything. As soon
as the smallest temporary row x is
no larger than the heap's first ID,
detach its lowest group into one
held word and clear that group's
occupancy. From this moment no lane
can insert another key at x. All
earlier first IDs have drained and
the next support within each lane is
strictly increasing. Thus the held
word is final. Its owner may reuse
the old slot immediately upon winning.
The lowest bit still competes with
heap predicates of the same x. Once
all its bits drain, take the next
group, or the next row.

A premature detach can lose this
property. If a heap lane still at 10
can advance to 12, a temporary group
at 12 must accept it even if that
group is already smallest among
followers. [Tests](../bench/vldb/unified/adaptive/query/scan/broad/window.rs)
cover this order, reuse of an owner's
slot while the old group is held,
u64 boundaries and repeated transitions
across the 64 and 4,096 lane thresholds.

### Exact cost of the additional representation

Use G = ceil(K/64), Z = ceil(G/64)
and U = 1 if Z > 1, zero otherwise.
For each row keep Z group summary
words and, if U = 1, one summary of
those words. A row presence vector
and one scalar root identify the next
occupied low ID. The two alternatives
allocate the following **extra** bytes
beyond the original heap capacities.

```text
S = 8W(Z+U) + W/8
Direct = S + 8WG
Owner  = S + WG + 8K
```

The difference 7WG − 8K can be
negative with a short window and
many dense predicate groups. The
[driver](../bench/vldb/unified/adaptive/owner_panel.py)
compares Direct1024, Owner64,
Owner1024 and Owner4096 against
Combined. Each dynamic table has
its own limit of 1 MiB. Reject before
allocation when this is exceeded or
Z > 64. The fallback is Combined.
Even without the table the two
standard heaps, all live cursors
and their band arrays are charged.
For example the boundary for the
tested 4,096-row direct allocation
is 1,920 predicates. The next group
would require 1,049,088 bytes.
This direct width is a unit test,
outside the timed plans.

Let H count (x,i) pairs, T count
competing tails submitted to the
inner heap and R count distinct
(q(x),i) pairs. Exactly R head
positions reach the heap. The
remaining F = H − R positions use
the table. Combined submits H + T
positions to heaps. The new arms
submit R + T. Every placement counts
toward sorted and buffered work
in either case. Band links are
additional as before. With bounded
table depth, the new queue work is
O(H + (R+T) log K) after allocation.
This bound says nothing about the
benefit of the replacement when R
is close to H or ties dominate.

### Independent traffic check

Among followers count distinct (x,g)
cells C, distinct (x,floor(g/64))
pairs J and distinct rows X. Let A
count rows whose last group detaches
while a larger temporary row is live.
Let B be the extra allocation above,
and O equal 1 for the owner variant
and 0 for the direct variant. The
additional logical bytes are

```text
reads  = 8(2F + C + 2X + A + U(J+C)) + OF
writes = B + 8(F + 2C + 2X + 2UJ) + OC
```

Each occupied cell receives one
initial mask write. Further members
read and update, and detaching reads
the mask once. This gives F mask
reads and F writes. Compact addresses
add one byte read per mask read and
one byte write per new cell. The
group directory reads at each follower
insert and cell detach, writing twice
per cell. Each row sets and clears
one occupancy bit. A further read
finds the next occupied row exactly
A times. With multiple directory
words, their summary is read at J
first contacts and C detaches, and
written twice per occupied word.
B includes vector initialization.
Heap traffic retains its separate
event charge. These are logical
array accesses, without estimates of
hardware cache misses or register
and scalar traffic.

The [raw model](../bench/vldb/unified/adaptive/owner_check.py)
constructs same-quotient transitions
u → v between consecutive support
labels of each predicate. At x the
condition counted by A holds when
some transition has u < x < v.
There is one more possibility in
predicate-middle order. If x has
multiple follower groups, the scan
can already have advanced all lanes
up through the last member of the
penultimate group before detaching
the final one. Any such lane offering
another follower makes the condition
true. No later lane can do so by
the time of detachment. Predicate-last
order gathers all competing heads
before advancing any of them. An
[independent set simulation](../bench/vldb/unified/adaptive/test_owner.py)
checks this distinction directly.

### Evidence

The [replay](../bench/vldb/unified/adaptive/test_owner.py)
checks 43 input, layout and budget
combinations. Each of 12,470 reader
queries is verified against sorted
triples, followed by 24,940 separate
timed calls in two directions.
Thirty-two combinations share revision
57's exact input, image and packet
hashes. All 1,856 common Combined
records preserve earlier deterministic
counters, apart from the independently
checked 32-byte cursor increase in
revision 58.

Of 124 complete orders requiring a
merge, Owner1024 reduces heap pushes
in 116 and at least halves them in 65.
Owner64 reduces them in 116 and
Owner4096 in 112. Direct1024 and
Owner4096 each decline four scans
on the capacity fixture. Owner1024
fits all 124. It uses less dynamic
table space than Direct1024 in the
120 admitted by both, and reduces
logical traffic against it in 40.
Each admitted split adds 208 bytes
of fixed queue state in this build.
The single-predicate
[citations case](../bench/vldb/unified/adaptive/evidence/owner-citations-anchors-v59.jsonl.gz)
requires none of these queues.

The tables below sum the four
endpoint-first full scans with
the standard anchors and 16 MiB band
budget. Traffic combines logical
reads, band writes and mask writes.
Full logical ordering work remains
unchanged even when the number of heap
operations falls.

| Input | Combined pushes | Owner1024 pushes | Combined traffic B | Owner1024 traffic B |
| --- | ---: | ---: | ---: | ---: |
| [Mixture](../bench/vldb/unified/adaptive/evidence/owner-mixture-anchors-v59.jsonl.gz) | 2,327,917 | 1,269,305 | 523,176,020 | 562,234,054 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/owner-ontology-anchors-v59.jsonl.gz) | 209,857 | 58,711 | 41,286,340 | 52,145,746 |
| [Skew](../bench/vldb/unified/adaptive/evidence/owner-skew-anchors-v59.jsonl.gz) | 2,428,640 | 1,541,988 | 194,316,220 | 296,241,940 |
| [7,777 predicates](../bench/vldb/unified/adaptive/evidence/owner-many-anchors-v59.jsonl.gz) | 373,296 | 155,540 | 11,255,678 | 17,736,134 |
| [16,385 predicates](../bench/vldb/unified/adaptive/evidence/owner-capacity-anchors-v59.jsonl.gz) | 786,480 | 327,700 | 23,715,390 | 37,355,382 |
| [Distant IDs](../bench/vldb/unified/adaptive/evidence/owner-distant-anchors-v59.jsonl.gz) | 262,144 | 262,144 | 17,559,378 | 17,604,914 |
| [Shared](../bench/vldb/unified/adaptive/evidence/owner-shared-anchors-v59.jsonl.gz) | 622,976 | 393,472 | 93,473,728 | 99,455,154 |
| [Apart](../bench/vldb/unified/adaptive/evidence/owner-apart-anchors-v59.jsonl.gz) | 131,072 | 256 | 22,820,736 | 33,587,072 |
| [Alternating](../bench/vldb/unified/adaptive/evidence/owner-weave-anchors-v59.jsonl.gz) | 196,608 | 65,792 | 5,636,992 | 9,063,324 |

| Input | Extra dynamic B, Direct1024 / Owner1024 | Combined ms | Direct1024 ms | Owner1024 ms |
| --- | ---: | ---: | ---: | ---: |
| Mixture | 24,704 / 11,392 | 167.76 / 167.91 | 156.99 / 155.83 | 161.19 / 160.34 |
| Ontology | 16,512 / 9,384 | 12.90 / 12.92 | 13.85 / 13.93 | 13.46 / 14.08 |
| Skew | 1,024,128 / 211,848 | 216.12 / 259.90 | 240.70 / 238.53 | 190.47 / 261.84 |
| 7,777 predicates | 1,024,128 / 211,848 | 35.03 / 29.18 | 19.56 / 19.05 | 19.60 / 19.13 |
| 16,385 predicates | declined / 443,528 | 72.53 / 73.24 | 71.36 / 71.98 | 48.99 / 59.54 |
| Distant IDs | 24,704 / 11,384 | 16.12 / 15.94 | 16.79 / 17.41 | 17.16 / 17.08 |
| Shared | 16,512 / 9,856 | 27.23 / 27.18 | 24.92 / 25.07 | 24.44 / 25.30 |
| Apart | 16,512 / 9,856 | 11.18 / 12.10 | 10.57 / 11.34 | 11.71 / 11.81 |
| Alternating | 16,512 / 9,856 | 8.14 / 7.60 | 6.97 / 6.93 | 6.49 / 6.57 |

The two numbers in each timing column
are totals for the mirrored passes.
These local timers are diagnostic.
The capacity row's declined direct
allocation runs Combined. Skew places
one predicate at every subject and
one of 7,776 others at every second
subject. The other 7,777-predicate
case has just eight subjects shared
by all predicates. The different
behavior at equal predicate count
shows why K alone is inadequate.

In the skew case, all 886,652 followers
at width 1,024 occupy separate rows
and cells. Detaching one never finds
another temporary row already present.
The extra arrays touch 101,925,720
logical bytes, and Owner1024 is faster
in only one pass. In the ontology
both passes are slower despite a
large reduction in queue pushes.
Direct1024 also uses fewer logical
bytes and less time than Owner1024
in both passes of the mixture. The
more compact representation can cost
more traffic because of its owner
lookups. Distant IDs force one distinct
quotient per support label. They save
no heap operations and pay to initialize
the table anyway.

Thus the owner invariant addresses
table size and admission, without
establishing a general throughput
win. The next question is how to
avoid the table for singleton rows
while retaining its ordered ties.

### Reproduction

The source pin is
`8a3422206bacb53580e461edc2cc61e3c17846cb`.
The macOS panel binary SHA-256 is
`affd0969a2a4f6216561dcaff9fbf7683bfd10fc83c5873c09d4ba3f75236833`.
Use the receipt revision for replay,
the source pin for new measurements
and the registered dumps of revision
52. Each run keeps a 15 GiB reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_owner.py
for ledger in "$d"/evidence/owner-*-v59.jsonl.gz
do
    python3 -B "$d/owner_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel60"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
capture_owner() {
    local label="$1" layout="$2" budget="$3" name file
    shift 3
    for name in "$@"
    do
        file="$new/owner-$name-$label-v59.jsonl"
        nice -n 15 python3 -B "$d/owner_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout" --budget "$budget"
        python3 -B "$d/owner_panel.py" "$file" --replay
    done
}
capture_owner anchors anchors 16777216 mixture ontology citations dense shared disjoint ragged overflow extreme skew many capacity distant boundary apart stair weave stacks
capture_owner bands bands 16777216 ontology citations shared disjoint ragged
capture_owner one one 16777216 citations dense shared ragged overflow
capture_owner wide wide 16777216 citations dense shared ragged overflow apart stair weave stacks
capture_owner zero anchors 0 citations shared ragged overflow many boundary
```

## Revision 60. Order one endpoint row at a time

The skew control of revision 59 has
a striking property. Every temporary
row has one member, and no larger
row is pending when that member wins.
The full occupancy table is expensive
even when nearly empty. Can its cells
be replaced by links in existing
cursor state? Can the run of endpoints
itself certify when a single scalar
row will suffice?

```text
Before
  Follower → one occupied endpoint / predicate-group pair
           → mask stored at a live predicate slot

After
  Follower → attach to the row through an idle cursor field
             ├─ first open row → scalar head and tail
             └─ overlapping rows → low-ID descriptor array
  Winning row → detach before any of its lanes advances
                ├─ ordered → consume links in order
                └─ unordered → one shared set of predicate bits
  Next predicate → compete with the far heap as in revision 59
```

Bucket queues with occupancy summaries
are established, as in [Eiffel](https://www.usenix.org/system/files/nsdi19-saeed.pdf#page=5).
Intrusive lists, sorting selected buckets
and detecting ordered inputs are also
standard. The experiment concerns a
specific consequence of distinct RDF
supports. One position field per lane
suffices to link all future endpoint
rows. Exactly one ordering buffer can
be shared by all unordered rows, and
the raw endpoint transitions predict
which rows will bypass it and which
will avoid the descriptor array.

### Registering future ties

Keep the quotient and far heap of
revision 59. A [cursor](../bench/vldb/unified/adaptive/query/scan/broad.rs)
tracks the ordinal of its next support.
The [image](../bench/vldb/unified/adaptive/mod.rs)
and constructor limit a predicate to
2^32 − 1 slots. The one-past support
ordinal therefore fits u32. Split the
old 64-bit field into a u32 ordinal
and a checked optional u32 link.
Zero encodes no link. The stored lane
number is one-based and is bounded by
262,144. On the measured target this
does not enlarge the cursor.

A [pending row](../bench/vldb/unified/adaptive/query/scan/broad/chains.rs)
stores a 64-bit descriptor with head,
tail and a disorder flag. It holds one
member initially. For another lane i,
prepend if i precedes the head,
otherwise append. Mark disorder if the
append places i after a larger tail.
The lane cannot already be on the list.
Each insertion needs exactly one new
link from the prepended member or the
previous tail. The new tail has none.
The checked installation rejects an
occupied link. Following it consumes
and clears it. The cursor may then be
reused for another rank.

When x is minimal across both queues,
detach its **entire row** before deciding
the predicate tie with the heap.
Every rank inserted subsequently is
strictly greater than x. The relative
order of members already linked can
never change by later additions.
Induction shows that this order is
increasing exactly when no arrival
was interior to the range of earlier
arrivals. Any inversion persists and
a list with no inversions drains
directly. Before returning a member,
read and clear its link if one exists.

For disorder, first traverse the list
into one bit set indexed by predicate.
A two-level summary finds the lowest
remaining group. Reading and clearing
it yields up to 64 members for ordered
comparison with the heap. No other
row can detach before these members
drain. This makes the bit set reusable,
with no reset pass. Each predicate's
local order and the heap tie order are
identical to Combined. The same early
cancellation rule applies.

### When is a scalar enough?

One optional descriptor lives in
fixed queue state. Assign it to the
first follower arriving when no
pending row exists. Keep that row
there until it wins. Followers for
the same x join it. Every overlapping
row is stored in the array. The cached
one can lose to a later insertion.
Taking the minimum of both sources
accounts for that case. No migration
is needed.

Draw a transition u → v for every pair
of consecutive support labels in one
lane with the same quotient. At the
moment just before offering any
successor of u, the row for u, if
present, has detached. Another row
is pending exactly when some earlier
transition a → b has a < u < b. Thus
an empty state is equivalent to the
maximum destination of all earlier
transitions being at most u. The first
follower offered at such a u becomes
the scalar row, including if other
successors of u will follow. No other
event can take that slot until the
next empty state.

The order of transitions at a common
u is known independently. For predicate
middle, order by increasing predicate.
For predicate last, the inner heap
finishes a lane when it emits that
lane's last tail. These completions
sort by (largest tail, predicate).
These rules determine every arrival
order from raw triples. They also
determine which rows require sorting
and precisely when a spill row has
a larger pending spill on removal.
The latter condition uses the same
strict-crossing rule restricted to
transitions with spilled destinations.
The [model](../bench/vldb/unified/adaptive/chains_check.py)
uses these intervals. Its
[tests](../bench/vldb/unified/adaptive/test_chains.py)
instead simulate pending rows with
ordinary maps and lists.

### Bounds and charge

For K lanes and window width W let
G = ceil(K/64) and Z = ceil(G/64).
With W ≤ 4,096 and Z ≤ 64 the extra
dynamic allocation is

```text
B = 8W + W/8 + 8(G+Z) ≤ 66,560 bytes.
```

The descriptor array uses 8W bytes
and row occupancy W/8. The remaining
term covers the shared ordering set.
Its scalar root and the scalar row
are included in fixed queue control,
256 additional bytes in this build.
The earlier 1 MiB limit on these
arrays still applies. Unsupported
width or depth never silently discards
a row. Widths come from the fixed
plan list and excess depth selects
Combined. Heap capacities and the
band budget remain separate.

Let F count followers and X distinct
follower rows. Let S of those followers
and R of those rows use the descriptor
array. A counts spilled rows that
leave another spilled row pending
when they detach. D counts members
of rows rebuilt in the ordering set
and C their distinct (row, group)
pairs. The extra logical transfers are

```text
L = 8(S + 3R + D + 3C) + 8(F − X)
reads  = L + 8A
writes = L + B + 4K.
```

Each array follower reads and writes
one descriptor. Each spilled row adds
one detach and two occupancy updates.
A further read finds the next row
for each of A advances. Each replayed
member updates one word. First use
and release of each group update its
summary twice and the group word
is cleared upon release. Each of
F − X links incurs a four-byte read
and write on both checked installation
and consumption. B charges initialization
and 4K conservatively charges the
sibling slots even though the high
half was already zeroed in the old
ordinal. These logical bytes exclude
scalar operations and cache effects.

There are D extra positions charged
to both sorting and buffering, even
when a bit set performs that ordering.
D ≤ F. The time bound of revision 59
therefore still holds. The
[experiment](../bench/vldb/unified/adaptive/chains_panel.py)
retains Combined and Owner1024,
replays every row in Replay1024,
respects existing order in Chain1024
and adds the scalar row in Cached1024
and Cached4096. The first two chain
variants use the array for every
pending row.
### Evidence

The [replay](../bench/vldb/unified/adaptive/test_chains.py)
checks 46 combinations of input, layout
and budget. It covers 16,008 calls
checked against sorted triples and
32,016 separate timed calls. The 43
previous combinations preserve the
earlier image hashes and 4,988
deterministic Combined and Owner1024
records. The
[citations case](../bench/vldb/unified/adaptive/evidence/chains-citations-anchors-v60.jsonl.gz)
again needs no merge.

In all 136 full scans that merge
competing lanes, Cached1024 preserves
Owner1024's heap count and reduces
its dynamic table size. It adds 48
fixed bytes relative to Owner1024
on this build. Traffic falls in 103
scans and rises in 33. There are
126 scans with fewer pushes than
Combined. Exactly 126 use the scalar
row, including 92 in which it hosts
every follower. Only 53 rebuild
any row. Respecting natural order
reduces traffic in 108 scans against
forced replay. Adding the scalar
row then reduces traffic in 126.
Extending the window to 4,096
removes further pushes in 56 and
reduces traffic in none.

Here are four endpoint-first full
scans summed at the standard anchors
and 16 MiB band budget. Space is the
maximum dynamic table size in a
single call. Traffic includes logical
reads, band writes and queue writes.
Owner and Cached abbreviate the
1,024-wide variants.

| Input | Owner B | Cached B | Combined traffic B | Owner traffic B | Cached traffic B |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Skew](../bench/vldb/unified/adaptive/evidence/chains-skew-anchors-v60.jsonl.gz) | 211,848 | 9,312 | 194,316,220 | 296,241,940 | 194,477,900 |
| [Mixture](../bench/vldb/unified/adaptive/evidence/chains-mixture-anchors-v60.jsonl.gz) | 11,392 | 8,344 | 523,176,020 | 562,234,054 | 574,732,244 |
| [Ontology](../bench/vldb/unified/adaptive/evidence/chains-ontology-anchors-v60.jsonl.gz) | 9,384 | 8,336 | 41,286,340 | 52,145,746 | 50,041,540 |
| [7,777 predicates](../bench/vldb/unified/adaptive/evidence/chains-many-anchors-v60.jsonl.gz) | 211,848 | 9,312 | 11,255,678 | 17,736,134 | 18,869,470 |
| [16,385 predicates](../bench/vldb/unified/adaptive/evidence/chains-capacity-anchors-v60.jsonl.gz) | 443,528 | 10,416 | 23,715,390 | 37,355,382 | 39,718,414 |
| [Large gaps](../bench/vldb/unified/adaptive/evidence/chains-distant-anchors-v60.jsonl.gz) | 11,384 | 8,344 | 17,559,378 | 17,604,914 | 17,594,786 |

Skew illustrates the gain available
from recognizing a serial dependency.
All 886,652 followers avoid the heap
and use the scalar row. Extra reads
are zero. Initializing the arrays
and charging four bytes per lane adds
40,420 bytes of writes per order.
Traffic for Replay1024, Chain1024
and Cached1024 falls in turn from
307,969,356 to 251,223,628 and
194,477,900 bytes. At the other
extreme, large gaps produce zero
followers and still pay initialization.
The mixture rebuilds 791,065 members,
and even Cached1024 spends 12,498,190
bytes more than Owner1024.

The [unordered input](../bench/vldb/unified/adaptive/evidence/chains-unordered-anchors-v60.jsonl.gz)
further separates storage and order.
The scalar row receives all followers
in SPO and SOP. Of 131,327 members
per order, none require rebuilding
in SPO and all require it in SOP.
The [reverse input](../bench/vldb/unified/adaptive/evidence/chains-reverse-anchors-v60.jsonl.gz)
rebuilds none across all four orders.
The [crossing input](../bench/vldb/unified/adaptive/evidence/chains-crossing-anchors-v60.jsonl.gz)
uses the scalar row for only 128
of 32,896 followers despite rebuilding
none. These are independent decisions.

Time is a local diagnostic. The skew
pair was 233.95 / 255.56 ms for
Combined, 285.35 / 235.44 ms for
Owner1024 and 284.84 / 210.64 ms
for Cached1024. With 7,777 predicates
the same three pairs were 33.19 /
31.44, 21.41 / 21.04 and 24.06 /
23.90 ms. The 256-byte fixed queue
increase, preserved heap capacity
and extra ordering work remain costs.
No policy is selected for production.

### Reproduction

The source pin is
`98d8a8b930f1004c8874a3db8f351c9c18bd1f32`.
The macOS panel binary SHA-256 is
`2bf419eff1a91fc144fe003f6a208e5711672a36808397cd4ffe16d481d67985`.
Use the receipt revision for replay,
the source pin for new measurements
and the registered dumps of revision
52. Each run keeps a 15 GiB reserve.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_chains.py
for ledger in "$d"/evidence/chains-*-v60.jsonl.gz
do
    python3 -B "$d/chains_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel61"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
capture_chains() {
    local label="$1" layout="$2" budget="$3" name file
    shift 3
    for name in "$@"
    do
        file="$new/chains-$name-$label-v60.jsonl"
        nice -n 15 python3 -B "$d/chains_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --layout "$layout" --budget "$budget"
        python3 -B "$d/chains_panel.py" "$file" --replay
    done
}
capture_chains anchors anchors 16777216 mixture ontology citations dense shared disjoint ragged overflow extreme skew many capacity distant boundary apart stair weave stacks unordered reverse crossing
capture_chains bands bands 16777216 ontology citations shared disjoint ragged
capture_chains one one 16777216 citations dense shared ragged overflow
capture_chains wide wide 16777216 citations dense shared ragged overflow apart stair weave stacks
capture_chains zero anchors 0 citations shared ragged overflow many boundary
```

## Revision 61. Wait behind the first losing triple

The previous six revisions work within
one restored bidirectional relation.
Here the index is the external grid.
The [reader](../bench/vldb/unified/adaptive/paged/read/merge.rs)
can already read this image once per
full order. A strip with a single
late row can still reserve 24 bytes
for every row in the strip. The
number of waiting rows also understates
the cost when many partly consumed
buffers are live. This revision asks
how much of that allocation can be
recovered without changing a byte
of the file or predicting the workload.

```text
Before
  Heap of subtree descriptors and suspended strips
    └─ first losing key → reserve a full VecDeque of triples

After
  Heap of keys, file positions and stable cell numbers
    ├─ closed cell → span and upper corner
    └─ ready cell → one continuation starting after the heap key

  First key to lose
    ├─ determines the number of queued successors
    ├─ fixes the maximum reverse distance in the strip box
    └─ pays for exactly those successor codes
```

The [new scan](../bench/vldb/unified/adaptive/paged/read/residual.rs)
handles an unprojected TLGRID01
archive with multiple strips, no
prefix or range, ordinary local
traversal and a batch at least as
large as the strip cap. Empty or
single-strip inputs, source-ordered
pages, projected or screened archives,
smaller batches and filtered scans
use the existing reader. Logical
selection is independent of endpoint
storage inside a strip. No write,
new directory or persistent ordinal
is needed.

### Precedents and question

Order-preserving keys, common prefix
compression and merging based on
partial keys have a long history.
See [Kuhrt et al. on adaptive sorting](https://www.wild-inter.net/publications/kuhrt-seeger-wild-graefe-2025.pdf#page=5).
Subtracting an ordinal from a strictly
increasing integer sequence is also
standard, for example in
[Pibiri and Venturini on clustered Elias–Fano indexes](https://pages.di.unipi.it/pibiri/papers/TOIS17.pdf#page=10).
The question here is whether the
first local tuple that must wait
certifies one exact allocation for
every remaining position of that
strip. This is a forward-only suffix
with a known count. It does not
require indexed jumps inside the
packed buffer.

### Queue invariant

The priority is the query-order key
followed by file position. A closed
node contributes its componentwise
lower corner. An open strip contributes
its exact first waiting key. The
root starts at zero. Disjoint visible
subtrees have distinct positions, so
the arena slot is never needed to
break a tie. Expanding a directory
reveals precisely its children.
Each child corner bounds all descendant
keys from below.

Take a winning strip. Let T be
the minimum competing key, or three
maximum identifiers when no competitor
remains. Emit the longest initial run
with keys at most T. A key equal to
T is safe because the relation is
a set. Any competing equal bound
must be strict at its first actual
row. Any later local row exceeds T.
Within this visit, successive keys
are compared for strict increase and
checked against all containing digit
ranges of the leaf descriptor. The
first key above T becomes the new
heap key after this visit. This
gives exactly the original choices
and push count by induction, including
a leaf that retires immediately.

The first ontology smoke test caught a
smaller difference. A fully stalled
strip fills the legacy queue precisely
on its last key. The reference stops
the local visitor there. Letting it
finish naturally inspected 64 extra
logical bytes in SPO and 792 in SOP,
without changing any file read or
answer. The final reader matches
the stopping rule. The paired checks
include local read bytes as well as
all heap events.

### Suffix proof

Write the leaf box in requested
order as [l,h]. Let bᵢ = hᵢ − lᵢ + 1.
For the first blocked key k₀ and
its f successors k₁ through k_f use

```text
D(k) = ((h₀−k[0]) b₁ + h₁−k[1]) b₂ + h₂−k[2]
R(j) = D(kⱼ) − (f−j).
```

D reverses lexicographic order.
The maximum contribution from all
less significant digits is smaller
than a step in the first differing
digit. Therefore each successor
reduces D by at least one. By
induction D(kⱼ) ≥ f−j and
0 ≤ R(j+1) ≤ R(j) ≤ R(0).
The number f is known at the first
stall from the exact leaf count
and number already consumed. Charge
w = ceil(bit_length(R(0))/8) bytes
for each of the f followers.
A zero maximum needs no bytes.

Decoding adds back the number of
required later rows. Repeated division
by b₂ and b₁ recovers the digits,
which are subtracted from their
respective upper corners. A width
of zero still reconstructs all
followers. If b₁ and b₂ are rounded
up to powers of two the same monotone
proof holds with unused codes.
Shifts and masks then invert the map.
This padded bound can be much larger
than the original. Extents of 2⁶⁴
are represented by their last digit
or their bit count. If checked
calculation of the initial distance
exceeds 128 bits the entire suffix
uses 24-byte keys and counts the
fallback. A singleton never needs
this calculation. Late binding
can succeed even when the full
rectangle exceeds 128 bits.

### Bounds and controls

The old queue on this 64-bit build
uses a 144-byte heap item and reserves
24nᵢ bytes on a waiting strip of
nᵢ rows. Each ready cell now retains
its entire fᵢ wᵢ allocation until
the final key is consumed, including
parts that were already read. Free
cells carry their own free list
links. Heap and arena both reach
the same maximum number of slots.
For a prefix of the event history
let C be the common allocated
capacity, including vacant slots.
Let A be the set of waiting strips.
The exact queue sizes in this build
are

```text
old = 144 C + Σᵢ∈A 24 nᵢ
new = 128 C + Σᵢ∈A fᵢ wᵢ.
```

The new term comprises 40-byte tickets
and 88-byte cells. Maximum dynamic
queue size is the maximum of each
entire expression over time. Separate
maxima can occur at different events. Since
wᵢ ≤ 24 and fᵢ < nᵢ, the new queue
saves at least 16C + 24|A| bytes
at the same event on this build.
Separate meters report the 632 bytes
of fixed queue, staging and ticket
state, including diagnostics, and
the maximum temporary child list
of 80-byte entries. These formulas
exclude leaf restoration, file buffers,
allocator overhead and unmeasured
stack details. Process peak RSS is
recorded independently. Smaller queues
need not lower it.

If P is the number of pushes and H
the maximum live head count, the
extra order work beyond local scans
is O(P log(H+1) + N). Each follower
is encoded and decoded once. Both
directions are counted at their
actual width, separately from nominal
local index reads. Heap and arena
mutations are represented by events
and capacity, with no assumption
about cache traffic.

| Reader | Allocation bound |
| --- | --- |
| `disk` | Existing queue with full strip reservation |
| `disk_indexed` | New cells and raw 24-byte followers |
| `disk_rectangle` | D(l) |
| `disk_upper` | D(k₀) |
| `disk_slack` | D(k₀) − f |
| `disk_shift` | D(k₀) − f with padded strides |

The [independent model](../bench/vldb/unified/adaptive/residual_check.py)
repartitions the source outside the
timed process. It sorts all future
closed-node openings by lower corner,
first strip number and decreasing
height. An ancestor is never later
than a descendant in this list.
Thus this static sequence simulates
the closed part of the frontier.
Only previously stalled strips
need a separate heap. A binary
search over raw local keys finds
each cutoff. The model predicts
pushes, direct and staged counts,
the full width histogram, both
transfer totals and simultaneous
peaks. The [tests](../bench/vldb/unified/adaptive/test_residual.py)
compare it with a literal active set
on tied rectangles and partial
radix-64 subtrees, and with explicit
Cartesian products on small domains.
The [experiment](../bench/vldb/unified/adaptive/residual_panel.py)
checks those predictions and independently
sorted full-order digests. A forward
and reverse launch pair uses one
unchanged image. Each child runs in
a fresh process.
### Evidence

All 48 combinations passed, giving
288 complete orders and 3,456
timed child scans. Each comparison
uses the same verified image and
independent raw sort. The checks
match file reads and seeks, nominal
local bytes, output count and order
digest, staging, pushes, all width
buckets and simultaneous allocation
peaks. Exactly 276 orders stage rows.

Against the old queue, the slack
variant at least halves dynamic
queue bytes in 200 orders. Against
raw indexed followers, it improves
the peak in 246. Much of that
advantage already comes from the
rectangle control. Late binding to
the first blocked key lowers follower
writes in 88 cases and the peak in
24. Subtracting the mandatory later
rows lowers writes in 111
comparisons with the upper variant
and lowers the peak in 61. These
sets overlap. Across the two steps
combined, 72 peaks improve relative
to the rectangle. A zero-width
suffix occurs in 42 orders. At
least one raw fallback occurs in 47.
Padded shifts increase writes in
142 comparisons with exact slack.

Each peak in this table is the
largest single-call dynamic queue
across six orders. Total writes
are summed over one pass of those
six orders, with an equal number
of bytes read on consumption.

| Input and layout | Old peak B | Indexed peak B | Rectangle peak B | Slack peak B | Shift peak B |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Mixture, auto](../bench/vldb/unified/adaptive/evidence/residual-mixture-auto-v61.jsonl.gz) | 1,923,072 | 1,850,480 | 723,174 | 723,174 | 735,881 |
| [Ontology, auto](../bench/vldb/unified/adaptive/evidence/residual-ontology-auto-v61.jsonl.gz) | 368,640 | 358,840 | 112,382 | 112,382 | 112,634 |
| [Citations, auto](../bench/vldb/unified/adaptive/evidence/residual-citations-auto-v61.jsonl.gz) | 479,232 | 445,480 | 285,570 | 285,570 | 285,570 |
| [Skew, auto](../bench/vldb/unified/adaptive/evidence/residual-skew-auto-v61.jsonl.gz) | 1,425,408 | 1,401,416 | 395,727 | 395,727 | 395,727 |
| [Dense, auto](../bench/vldb/unified/adaptive/evidence/residual-dense-auto-v61.jsonl.gz) | 215,040 | 206,200 | 77,007 | 71,134 | 71,146 |
| [Unbroken, fixed](../bench/vldb/unified/adaptive/evidence/residual-unbroken-fixed-v61.jsonl.gz) | 135,168 | 130,304 | 36,832 | 32,768 | 32,768 |
| [Punctured, large](../bench/vldb/unified/adaptive/evidence/residual-punctured-large-v61.jsonl.gz) | 215,040 | 212,224 | 32,704 | 24,544 | 24,544 |
| [Scattered, online](../bench/vldb/unified/adaptive/evidence/residual-scattered-online-v61.jsonl.gz) | 264,192 | 260,224 | 260,224 | 260,224 | 260,224 |

| Input and layout | Indexed writes B | Rectangle writes B | Upper writes B | Slack writes B | Shift writes B |
| --- | ---: | ---: | ---: | ---: | ---: |
| Mixture, auto | 140,634,096 | 16,323,072 | 16,306,868 | 16,300,243 | 17,937,723 |
| Dense, auto | 17,853,696 | 1,477,200 | 880,044 | 604,776 | 733,296 |
| Unbroken, fixed | 4,681,728 | 195,072 | 195,072 | 0 | 0 |
| Punctured, large | 4,700,160 | 391,680 | 391,680 | 195,840 | 195,840 |
| Scattered, online | 3,492,744 | 3,492,744 | 3,492,744 | 3,492,744 | 3,492,744 |

The unbroken case has 195,072
followers implied by the first losing
triples. Introducing a hole every
thirteen subject IDs breaks that
inference. With the larger strips
the slack proof still halves the
payload. Scattered identifiers defeat
every bounded code here. The online
layout falls back on 574 strips
across the six orders.

On the million-row mixture the
5,777,056-byte image is read once
per order. The SPO peak alone falls
from 1,351,680 to 229,546 bytes
with exact slack. The six-order
maximum is higher because OPS
reaches 3,891 visible heads even
though its peak of 34,242 waiting
rows is below SPO's 51,899.
The new queue changes neither
the 3,729,675 pushes nor the
874,491,958 nominal local bytes
summed across orders.

Across the two launches of each
order, slack's larger process RSS
exceeds the old reader's larger RSS
in 11 of 288 comparisons. It takes
longer in both directions in 103.
On the mixture, the sums of reader
time across six launches were
1,172.34 / 1,184.85 ms for the old
queue, 1,139.39 / 1,107.73 ms
for indexed, 1,250.84 / 1,216.87 ms
for slack and 1,241.10 / 1,171.78 ms
for shifts. These local diagnostics
do not justify a universal speed
claim. Repeated selection among
overlapping active strips remains
unaddressed.

### Reproduction

The source pin is
`cc9b9df5ad4a98826e2c7d8618ec18f8d8e3fdc4`.
The local panel SHA-256 is
`1e25c586971f0af180f42278f5b54c22c3b3adae95d8e9a7e236326f928f4246`.
Use the receipt revision for replay
and the source pin for measurement.
Set the dump root as in revision 52
and use a fresh output directory.
The allocation checks explicitly
pin the 64-bit record sizes and
growth rules of this build.

```bash
d=bench/vldb/unified/adaptive
python3 -B -m unittest discover -s "$d" -p test_residual.py
for ledger in "$d"/evidence/residual-*-v61.jsonl.gz
do
    python3 -B "$d/residual_panel.py" "$ledger" --replay
done

exe="$scratch/l4-adaptive-panel62"
rustc +1.100.0 --edition=2021 -D warnings -O "$d/panel.rs" -o "$exe"
capture_grid() {
    local label="$1" mode="$2" cap="$3" factor="$4" name file
    shift 4
    for name in "$@"
    do
        file="$new/residual-$name-$label-v61.jsonl"
        nice -n 15 python3 -B "$d/residual_panel.py" "$file" --input "$registered_dumps" --binary "$exe" --case "$name" --mode "$mode" --cap "$cap" --factor "$factor"
        python3 -B "$d/residual_panel.py" "$file" --replay
    done
}
capture_grid auto auto 256 0 mixture ontology citations disjoint shared dense ragged skew many capacity distant boundary unbroken punctured scattered last
capture_grid monge monge 256 0 ontology citations shared skew punctured scattered
capture_grid online online 256 0 ontology citations shared skew punctured scattered
capture_grid rolling rolling 256 0 ontology citations shared skew punctured scattered
capture_grid fixed fixed 256 16 ontology citations shared skew unbroken punctured scattered last
capture_grid small fixed 8 4 extreme boundary last
capture_grid large fixed 512 8 unbroken punctured dense
```
