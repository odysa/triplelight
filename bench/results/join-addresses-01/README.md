# Exact address coverage from complete-subject margins

[Rank sweep](PROOF.md) · [Prefix intervals](INTERVALS.md) · [Single-rank proof](RANK.md) · [All twenty cells](TABLES.md) · [Counts](evidence/census.tsv) · [Replay receipts](evidence/receipts.tsv) · [Source pins](evidence/RECORD.json)

The strongest improvement occurs in **P279 → P279 with a four-slot target**. Whole-block certainty locates 56.784% of the answer mass. Checking each rank raises this to 65.835%, an extra 152,277,067,979 addresses. Only 3,359,685,338 of those additional addresses also have a fixed object. Requiring a known key gives 56.984% total coverage.

**A cheap first test explains most of that improvement.** In blocks failing the whole test, the minimum degree of any block label is a safe lower bound on the first slot's weight. This alone gives 148,889,221,634 additional addresses, 97.775% of the available gain. Computing the exact possible first labels raises this to 148,919,968,089, or 97.795%. On the opposite cross direction P279 → P106, the block minimum captures 14.72% of a much smaller 856,684-address gain at target four. The exact first-slot test captures 86.17%.

At a 64-slot target the ceiling is much lower. P279 → P106 gains just 750 addresses with zero additional known keys. P106 → P106 gains 6,503,500,685, of which 5,555,514,285 begin later subjects and 5,976,241,788 also identify their object. This is an increase of 0.171 percentage points. The best coverage increase among all directions at target 64 is 0.435 points for P279 → P279.

On 171 in-range control requests at each of five targets, 164 of the 855 request-target combinations already had a whole-block certificate. The stronger criterion adds 17. Sixteen of these gain a first-slot address with unknown key. One gains a later subject start with known key. The remaining 674 still require refinement. The controls repeat across targets and should not be pooled as independent observations.

A practical evaluation should try the minimum already available while summing block degrees, then measure the cost of one real slot lookup for each unresolved first key. The extra state for finer certification should be justified direction by direction. These coverage results alone give no reason to enable a new default.

## What an address gives

The physical product iterates the outer predicate in PSO order and emits all inner subjects at the same object in POS order. Its rank k has address (outer PSO slot, ordinal inside that object's inner subject list). At a slot x, let W(x) count answers emitted before that slot. After deleting row-to-object assignments but retaining ordered row lengths and per-key counts, the address is guaranteed exactly for

    W(x) ≤ k < W(x) + μ(x), provided W(x) is invariant,
    μ(x) = minimum inner degree of any possible object at x.

A slot can thus have a guaranteed **partial** interval. At a cut where W first becomes uncertain, the exact positive portion is obtained from the minimum endpoint weight of newly violated equality tests. The proof and algorithm extend the whole-block census by evaluating all cuts individually and computing those minima. At each block start W(0)=0 locally, so a second method solves only the first-slot problem by a single sort-order scheduling pass over frequency-derived deadlines. Both methods agree on every block.

An address without a key requires a real outer slot lookup before the inner list can be addressed. Even with the key, decoding subjects needs the appropriate index. A query returning many rows needs coverage or decoding for the other requested ranks too. The fixed-key column includes only mass with both a universal address and a universal object. Ranking here is internal physical order. No user-visible result order, cache behavior, throughput, RSS or latency benefit follows from this census.

## Source and protocol

The source has 11,659,405 numeric SPO triples for P106 and P279 from the complete predicate tables of WDBench derived-55-v1, registered under multiple_bgps/158. See [graph metadata](data/registration.json), [input counts](data/receipt.json) and [the earlier independent raw replay](data/replay.json). The two predicate counts are 8,531,447 and 3,127,958, with 6,468,378 and 2,528,793 complete subject runs. These are about 0.93% of a 1,253,567,798-triple graph by triple count. Subject and object IDs are physical numeric IDs. P106 and P279 in the input predicate field are the numbers 106 and 279. The common object ID space permits exact alignment. An absent inner ID contributes zero. Each raw triple occupies 24 bytes in little-endian u64 subject, predicate, object order without a header. The file must be strictly increasing. Filtering on the predicate gives each outer stream its PSO order.

A first pass counts global degrees. A second pass groups consecutive subject runs separately for each predicate at target sizes 4, 16, 64, 256 and 1,024. At the first crossing take the nearer boundary and break ties earlier. A row as long as the target or longer stands alone. No subject is split. The solver receives only ordered row lengths and one record per active object containing its key, block frequency and both aligned global inner degrees. It never receives the physical assignment or requested ranks. Verification separately keeps the actual block's stream, checking every known cut, lower bound and fixed key directly and comparing total masses before advancing. No real product is materialized.

The [prior all-cuts reference](data/all-cuts.tsv) is the original [block census](../join-prefix-coverage-01/README.md). This implementation checks the original exact block, slot and answer masses for all twenty cells and the joint mass requiring both complete weight sequences. The [179 requests](data/ranks.tsv) are all owner lines from the wave848 paired Huffman run, which was checked against direct SPO replay. They include 171 in-range ranks and eight end sentinels, repeated for all five targets. Every disclosed address is checked against its expected PSO slot and ordinal. Every disclosed key is also checked against the source key. Requests marked ambiguous are declined by the margin-only solver. They require refinement or actual source access. The requests are deterministic boundary and interior controls. They cannot estimate average latency or production hit rates. Counts over every answer rank come instead from exact interval sums.

## Reading the evidence

[The report](evidence/report.json) preserves counts and derived percentages in addition to every raw counter.

* Each row names an outer predicate, target slot count and inner predicate. The mass denominator is the full physical product length. With equal predicates the diagonal is included. The two cross directions share the same total and may have very different coverage.
* The all_ fields concern only blocks in which every cut is certain. The cuts counter includes the certain start of each slot, counting no final cut. Positive_intervals counts the nonempty guaranteed answer intervals. Covered is their total length. Identified restricts this sum to fixed keys. Fixed_keys counts invariant physical key positions regardless of rank and weight.
* Ambiguity_runs counts maximal consecutive stretches of uncertain cuts. Entry_mass counts the guaranteed partial intervals ending at the first uncertain cut of each stretch. It is the gain over accepting just slots with both surrounding cuts certain. Entry_intervals counts nonempty such intervals. The field entry_min gives the conservative total obtained by using the minimum over all labels in each block for every such entry.
* Outside whole-certified blocks, first, row_starts and interior partition the added answer mass by slot position. First_runs is the overlap of first and entry_mass. First_min is the conservative block-minimum alternative to the exact first-slot computation. First_width sums all active-key counts over those blocks. First_labels limits that sum to the number of feasible first keys. First_pruned_blocks counts strict support reductions and first_improved_blocks counts strict weight-minimum improvements. First_ambiguous counts blocks whose first ending cut is uncertain. First_singleton counts those with only one feasible first key.
* Joint_cover requires a common certain starting cut across both degree profiles, then uses the named coordinate's minimum weight. It answers a different question from using the same numeric answer rank in two queries. Joint_identified further requires the key to be fixed.
* Stored prices for μ are hypothetical **incremental** bytes, given a directory that already enumerates all ambiguity runs or all blocks failing the whole test. One scalar field per named policy and direction has a 32-byte header. For k entries, z positives and width b bits of the maximum, dense price is 32 + 8 ceil(kb/64). Sparse price is 32 + 8 ceil(k/64) + 4 ceil(k/512) + 8 ceil(zb/64), using a bitmap, a u32 rank prefix every 512 entries and packed positive values. Place the u32 array last. All-zero data needs only the header. The table reports the smaller price. This excludes directories, routing, margins, all other weights and key storage. The implementation computes these fields in memory. There is no serialized index here.

## Independent finite checks

[The full oracle](oracle.py) enumerates binary matrices with ordered, positive row and column sums for all dimensions from 1×1 through 4×4, plus 2×5, 5×2, 3×5 and 5×3. For every feasible margin pair it tests every binary coloring in one weight coordinate and a deterministic four-valued coloring in the other, including ties and zeros. It expands the tiny products and examines every rank and the end position. Comparisons include every invariant prefix, the minimum at each certain cut, key rigidity, all rank outcomes and the first-support count and least key. The tiny inputs are given to the solver as margins only. The oracle checked 78,956 matrices, 14,913 margin pairs, 256,564 paired objectives and 4,783,336 rank probes, including 70,060 fixed addresses with uncertain ending cuts. It also found 207,039 cases with an invariant owner and a varying ordinal. [Outputs and counterexamples](evidence/oracle.json)

The [unweighted support check](support.py) independently verifies the support-interval theorem for 139,834 slot positions. Of these, 2,294 have gaps in the original key order. Filtering out labels that cannot occur in a row before taking the interval is necessary. [Counts and a minimal example](evidence/support.json)

[A separate boundary suite](edges.py) covers 361 requests, including requests at and around 2³², just before 2⁶³, at the largest u64, and near feasible prefix endpoints with weight up to 300,000,000. It constructs possible words by enumeration and queries each word by prefix search. [Results](evidence/edges.json)

## Reproduction

Use a 64-bit host, Rust 1.100.0 with rustfmt, Python 3.12 or 3.14 and a fresh absolute scratch directory. The second command also requires the original extraction, omitted here. These are separate invocations with separate destinations.

~~~sh
bash verify.sh "$WORK"
PYTHON=python3.14 bash verify.sh "$OTHER_WORK" "$RAW"
~~~

Offline verification checks file pins, the original all-cuts controls, receipt completeness, all table derivations, formatting and the Rust build, then reproduces all finite tests. The raw variant also checks the 279,825,720-byte extraction by SHA-256 before and after the census, requiring exact equality of census and receipt files. All outputs are deterministic. The evidence records the compiler and observed binary digest for provenance. Identical machine code is not required on other hosts.

The Rust entry point has two modes. The raw mode takes an SPO file and a fresh receipt path and emits the aggregate census on stdout. The tiny mode reads one space-separated case per line, giving row count, key count, the ordered row lengths, triples of count and two weights per key, then optional pairs of objective index and rank. It emits the two totals, first-support size and least key, then each slot's known key or dash and each coordinate's known start or dash and guaranteed length. Query results are a comma-separated slot, ordinal and optional key, or a question mark for ambiguity, or end. These are offline tools for trusted, bounded research inputs.

## Source of the observations

For the exact input ordering and extraction procedure, see [the complete-subject census](../join-prefix-coverage-01/README.md). The two studies use the same 279,825,720-byte numeric stream. This release packages the interval and rank proofs alongside the experiment. The Rust sources, tables and observations retain their acquisition digests. The distributed checks omit a trailing blank line in three Python scripts. Verification restores it in memory when checking the original acquisition hashes.
