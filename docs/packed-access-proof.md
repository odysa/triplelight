# What a shared RDF frame can guarantee

The [grouped reader](packed-donor-runs.md) converts a selected POS
interval into bounded, checked OSP requests. This note identifies the
prior work and strengthens the request-count result for native layouts.
The bound is about successful positional requests inside one checked
scan. Payloads returned from the OS page cache count in full.

## Prior art and scope

- **Cross-permutation compression.** Perego, Pibiri and Venturini
  [section 3.2](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=6)
  describe encoding POS children as positions in OSP subtrees. They
  [report an approximately threefold slowdown](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=10)
  on `?PO` retrieval from per-match remapping. This is a direct
  precedent for both the permutation pair and the access penalty.
  [WebGraph](https://vigna.di.unimi.it/ftp/papers/WebGraphI.pdf#page=4)
  also represents adjacency by copying parts of another list.
- **Compressed execution.** [BitMat](https://www.cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf#page=4)
  prunes RDF candidates in compressed bit matrices.
  [k²-triples](https://arxiv.org/abs/1310.4954) supports compressed RDF
  access and joins. [Ring](https://doi.org/10.1145/3448016.3457256)
  supports worst-case optimal graph joins with compact indexing.
  [RDFCSA](https://arxiv.org/abs/2009.10045) uses circular suffix
  sorting to support triple patterns and joins. This study establishes
  no comparable complexity bound for arbitrary graph patterns.
- **Postings and read grouping.** [Roaring](https://arxiv.org/pdf/1603.06549#page=9)
  combines bitmap and other containers. [Pibiri, section 3.1](https://pages.di.unipi.it/pibiri/papers/Slicing.pdf#page=5)
  represents full and empty universe chunks implicitly. Coalescing
  nearby column reads has also been studied in
  [columnar stores](https://guodongjin.com/paper/pixels-edbt.pdf#page=3).
  Neither compact set intersection nor an implicit full chunk is a new
  primitive here.

A narrower question is whether a reader can recover a *contiguous*
cross-permutation slice within a fixed byte budget while retaining
checksums and order checks. The code distinguishes a previously checked
subject suffix, a raw byte overlap that still needs validation, and a
previously decoded prefix endpoint. The third mechanism is measured in
[the endpoint experiment](packed-boundaries.md). Each mechanism has a
separate switch and separate work counters. The following result covers
only the first two mechanisms after determining which complete ranks to read.

## Ordered two-donor partition theorem

Fix one physical POS read and a contiguous selected chain of $m$ full
POS blocks for the same predicate and object. Each block is a two-donor
reference to native V5 or V6 OSP data. Each adjacent pair agrees on the
overlapping donor's offset, length, checksum and skip $s$, with
$0<s<256$. All rows, references and directories are valid and immutable.
The selection, physical POS boundaries and any incoming lane proof are
fixed. The reader uses its existing fallback on a mixed donor. A raw
read can cover at most 16 descriptors and 12,342 bytes. Raw bytes cannot
persist across groups. A validated subject suffix can.

**Claim.** Among partitions preserving these conditions, longest feasible
prefix grouping attains both minima, for number of OSP requests and for
bytes requested from OSP.

**Proof.** Write the physical donor sequence as $D_0,\ldots,D_m$ with
byte lengths $d_i$. Descriptor $i$ uses the suffix $[s,256)$ of $D_{i-1}$
and the prefix $[0,s)$ of $D_i$ for $1\le i\le m$. Write $c_i=1$ if
a previously verified subject lane can replace that first donor. This
flag is independent of the raw grouping. A group's raw cost is

$$L(i,j)=(1-c_i)d_{i-1}+\sum_{k=i}^j d_k.$$

Appending a descriptor strictly increases this length. Dropping the
first descriptor cannot increase it. The same monotonicity holds for
the rank cap. Given an optimal partition, extend its first group to
the longest feasible prefix and discard any now-covered groups. The
uncovered suffix of the last touched group is feasible, so the exchange
adds no group. Induction proves request optimality.

Each interior $D_i$ appears as two complementary slices of neighboring
POS blocks. Together these slices cover every row. Thus the *entire*
donor has the same object and predicate, with strictly increasing
subjects. Both native writers use zero-width fields for these two
constants. The distinct subjects fit the checked ordered-lane reader.
The V6 dictionary cannot encode 256 different subjects with at most
128 symbols. Consequently every descriptor with two interior donors
projects successfully. In particular $c_i=1$ for all $i\ge3$.

Summing group costs gives the unavoidable first-group input
$(1-c_1)d_0+\sum_{k=1}^m d_k$, plus charges for any later group starts.
Only a cut before descriptor 2 can add bytes. Greedy avoids that cut
whenever the first two fit. Otherwise it is mandatory for every feasible
partition. The mixed fallback adds the same full donor pair for each
failed projection in every partition. This proves both minima.

For $m\ge3$, the first two descriptors always fit. Each interior
donor needs at most $27+8\cdot256=2075$ bytes, since only the subject
column varies and V6 admits no expansion over V5. Even allowing a
maximal first donor, $6171+2\cdot2075=10321<12342$. In such chains
each required raw byte is fetched once before fallback.

**Limit.** Relaxing the interior projection property breaks the byte
claim. Take 17 descriptors with 18 donors of 100 bytes, no incoming
lane and successful projections only for descriptors 1 through 15.
The 16-rank greedy cut leaves descriptor 17 without a lane and costs
1,900 bytes. Cutting after descriptor 1 leaves a valid lane for
descriptor 2 and costs 1,800 bytes. Each plan issues two raw requests.
This abstract sequence violates the canonical interior property. The
result says nothing about arbitrary encoders, changing the selection,
grouping across gaps, cancelling partway, sharing validated data across
queries, replacing fallback, cache behavior or latency.

## Independent checks

[The partition checker](../bench/vldb/packed_study/donor_theorem.py)
constructs a DAG of feasible cuts and minimizes requests and bytes
separately. Its scaled exhaustive cases cover lengths 1 through 6,
donor sizes 1 through 3, both incoming states, every allowed exterior
success pattern, a three-rank cap and a six-unit budget. All 26,172
instances agree. A separate check preserves the relaxed counterexample.

An independent reader extracted 24 chains from the paired SP² fixture
after clipped endpoints were removed. The longest has 335 descriptors.
The two minima are 69 primary requests and 60,762 bytes over 861 full
references. Of these, 855 projected directly. Six mixed retries
added 1,172 bytes. The trace agrees on both passes of count and ordered
streaming. This total excludes the earlier POS prefix lookup, POS
descriptors, inline blocks and all other slots. The full read totals
are in [the experiment report](packed-boundaries.md).
