# Layout, verification and limits

## The reversible relation

Consider one predicate with `n` edges and `g` distinct object IDs. The [segmented reader](src/base.rs) verifies sorted, duplicate-free subject/object pairs and a shared incidence relation. The source stores five relevant columns in frame order.

| Column | Meaning |
|---|---|
| S | Subject IDs in PSO order |
| F | The corresponding object ordinals |
| E | Exclusive posting ends by object ordinal |
| V | PSO slot of each POS rank, implicit for identity |
| O | Sorted distinct object IDs |

Given F and E, V is the stable permutation that orders F. Each group already has increasing subjects because PSO is strict. Explicitly storing both F and V buys direct access in each direction. This experiment uses a sequence of reversible stable partitions to share their information. It retains S, E and O byte for byte.

1. From differences in E, choose up to three groups of largest degree, breaking ties toward smaller ordinals. Sort those hot ordinals. Each PSO slot gets a two-bit root digit, 1 through 3 for a hot group, 0 for a cold group. The reader rederives this choice from E.
2. Remove the hot groups from the alphabet. The remaining `c` cold positions stay in PSO order. Their dense ordinals occupy `w = bit_length(max(g − 4, 0))` bits. A single cold group needs zero bits beyond the root.
3. Store successive digits of the cold ordinals from least to most significant. Each pass stores up to two bits per cold position, then stably partitions the sequence by that digit. An odd final bit gives a binary last pass. After each pass the sequence is sorted by its processed low bits. At the end it is sorted by cold ordinal, with equal ordinals in PSO order.
4. Store an event for each 64-slot root block that contains a hot occurrence preceded by another hot occurrence of the same subject. Its ID encodes the block number and incoming hot mask. A 64-bit mask records subject starts. The audit checks these events and includes all their bytes, without evaluating any join.

[radix.rs](src/radix.rs) builds the sequence. For each [digit level](src/radix/level.rs), write `rank(t,x)` for the count of digit `t` strictly before position `x`, and `start(t)` for its bucket start. Stable partition sends a position carrying `t` to `start(t) + rank(t,x)`. Selecting the corresponding occurrence of `t` reverses this map. To look up a cold posting from POS, subtract the total degrees of earlier hot groups from its original posting start in E. Walk the known cold digits backwards by select and finally select a zero at the root. Hot positions need only root select. Forward label lookup follows the digits in the other direction by rank. Propagating a prefix boundary along the digits for a fixed label yields its occurrence rank relative to the final bucket start.

Each level rank reads an internal prefix count and up to four 64-lane masks. Select searches the internal cuts before refining one block. For depth `D`, these are up to `O(D)` rank steps or `O(D log(2+n))` select work. The accepted frames contain 13,481,151,950 digit positions across all levels, **10.90 per accepted edge** on average, with maximum depth 14. This count describes how many digit entries are stored. Smaller storage can still increase query work.

## Byte rule and evidence fields

At a level of length `x` and digit width `d`, each group of 64 positions contributes `d` little-endian 64-bit words. The internal cuts occur at multiples of 256 strictly inside the sequence. Each cut stores a count for every digit, with `b = 2` bytes if `x ≤ 65,536`, otherwise `b = 4`. The final count is derived, so a narrow stored count always fits. Let `align8` round up to a multiple of eight.

```text
planes(x,d) = 8 d ceil(x/64)
cuts(x,d)   = align8(b 2^d floor((x−1)/256))
packet      = 16 + sum over levels of (planes + cuts) + align8(12 active)
```

The root has length `n`, width 2. Each remaining level has length `c`. The 16-byte packet header includes a magic word, root width and active event count. The [frame writer](src/base/whole.rs) adopts a packet only when its complete length is strictly smaller than the two replaced columns including their headers. Its frame mode becomes `(packet_length << 8) | 0xa7`. The other frames copy unchanged. Recomputing 32-byte directory records and replacing the 32-byte footer preserves their lengths. Per-frame nonexpansion therefore implies whole-file nonexpansion.

The [ledger](evidence/frames.tsv) records zero-based frame number `i`, predicate ID `p`, dimensions `n` and `g`, stock extent `original`, retained `axes` and replaced `fwd` and `inv` bytes. Each frame has an additional 56-byte header and 72 bytes for singleton columns. The packet's `header`, `root`, `rank`, `events` and `tail` fields sum to `wire`. This is the encoded length for accepted packets and the exact component price of the in-memory candidate for ties and losses. Rejected packets are never written. `hot` counts hot positions, `active` counts events, `depth` counts levels, and `edge_levels` sums their lengths. `matrix_ram` counts the matrix descriptor and vector capacities, excluding source and builder scratch. `decision` determines retained `output`. `bound` and `charged` are memory estimates. `legacy` indicates whether the frame would satisfy the older row cap. The [Python accounting](ledger.py) independently rebuilds all byte totals and the acceptance decision from these columns.

## Ordered reconstruction

The [audit decoder](src/radix/unpack.rs) starts with the sorted cold ordinals and their multiplicities from E. For each level in reverse, it reads the next ordinal in the bucket specified by the stored digit and verifies the corresponding bits of that ordinal. It verifies each 256-position cut and each bucket length. Stable placement consumes every bucket once in order. Induction therefore recovers the sequence before every pass. The root rejoins hot and cold positions, with all event masks independently recomputed.

Scatter recovered PSO positions in increasing order into posting intervals defined by E. Check each final posting cursor. Both orders then follow by reading S and O. The verifier checks strictly increasing tuples, directory order, coverage, and exact stream lengths. Every adopted frame through 65,536 edges also checks label, rank and select at every edge. Larger frames check positions at stride `ceil(n/128)` and the last edge. This sampling applies only to scalar API cross-checks. Both stream digests cover **every** triple.

[The emitter](src/census.rs) prefixes each per-predicate payload with three little-endian `u64` values `(predicate, rows, role)`. Role 0 denotes PSO, 1 denotes POS. The payload is `rows` consecutive triples of little-endian `u64` values in the named physical order. The driver consumes all framing in directory order. A comparison to previous V5 digests is independent of this decoder. It is weaker than a fresh bytewise lockstep comparison to V5. It establishes neither arbitrary lookup correctness nor SPARQL semantics.

## Admission

The root width is fixed at two. At the 300,000,000-row cap, every position, degree and cumulative count fits in `u32`. A root event has at most three hot flags beneath the block number, so `8 ceil(n/64)` fits too. Cold ordinals need at most 29 bits. The planner estimates each predicate before constructing a candidate. In bytes, with original extent `S0` and `D = 1 + ceil(w/2)`, it uses

```text
W = 16 + D (16 ceil(n/64) + 16 ceil(n/256))
A = 12 ceil(n/64) + 64
bound = 160 MiB + S0 + 4096 + max(10n + W + 3A, 2W + 4A, 8n + 4g)
```

`W` prices all levels as full-length two-bit passes with wide cuts. `A` allows an event per root block. The three terms allow stable partition buffers, serialization, or verification. The latter deliberately expands a single predicate into two transient `u32` arrays and a cursor per group. It releases those before the next predicate. Thus the file saves persistent duplication while the audit still uses a transient inverse.

The planner falls back when the candidate exceeds 7,168 MiB and rejects a source frame that cannot fit by itself with the reserve. The largest admitted estimate was 5,814,226,894 bytes for 252,406,041 edges. The recorded [verification receipt](evidence/audit/verified.json) gives 3,472,932,864 bytes as the parent peak RSS plus the larger child peak RSS. The planner is an allocation estimate. Neither this estimate nor RSS bounds total machine memory or file cache. The replay checks the sum against 8 GiB and additionally caps child address space at 7,680 MiB on Linux. It assumes an immutable, authenticated input. Structural checks and assertions are intended for these trusted artifacts.

## Chain of evidence

- [Registration](evidence/registration.json) fixes the source, expected independent streams, caps and historical program fingerprints. The source was checked against [the earlier conversion](../incidence-billion-01/pins.json) and [its bytewise comparisons](../incidence-billion-01/expected/matches.csv).
- [Encoding](evidence/encoded.json) binds the registration, frame ledger, per-predicate packet digest list, storage report and alternate image. [Verification](evidence/audit/verified.json) binds that encoding receipt, the alternate image, per-predicate stream digest list and [complete stream hashes](evidence/audit/orders.json).
- [digests.tsv](evidence/digests.tsv) stores the two lists in one table by frame number. A dash means no packet. [audit.py](audit.py) joins the predicate and length columns from the frame ledger to recover the original SHA-256 of each list including its header and final newline.
- The replay requires exact SHA-256 equality for `frames.tsv`, `packets.tsv`, `storage.json`, `image.held`, `streams.tsv` and `orders.json`. [commitment.sha256](evidence/commitment.sha256) is the original four-file seal. The outer `SHA256SUMS` covers the publication package. Historical binary, build manifest and process-log hashes are provenance only. Those objects are omitted.
- This standalone source extraction retains the original codec, admission, frame handling and verification paths. Unrelated benchmark and query entry points are omitted. The compiled binary fingerprint can therefore differ. The [synthetic cross-build check](test.py) compares the same six artifacts with a run of the historical program on its generated fixture.
