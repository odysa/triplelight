# Routing layout and exact byte accounting

## File envelope and keys

Each ledger is a stand-alone support sidecar. The pre-existing Coarse graph and dictionary are **not** included in its size. Add the file to the baseline when asking about total storage. An integrated implementation could reuse the predicate roster instead, but the census charges every copy. The numbers below describe exact wire lengths and metadata for this format. They exclude outer filesystem allocation, authenticity seals, transaction logs and decoded runtime caches.

All integers are unsigned little endian. Bit streams are packed least-significant bit first. Write w(z) for the number of significant bits in z, with w(0)=0. For positive z let γ(z)=2w(z)−1. Its code is w(z)−1 zeros, a one, then the lower w(z)−1 bits of z. Every named byte-aligned stream ends with zero padding.

* A 128-byte header begins with TLSUP001, then seven u64 values for role, plan, P predicates, active keys, pair count, pages and table bytes. The remaining 64 bytes are zero. Role and plan use the zero-based order in [codec.py](codec.py).
* The table begins with P records ordered by absolute predicate ID, each consisting of an ID as u64 and its frame cardinality n and number of distinct objects g as two u32. These 16P bytes suffice for deterministic ranks and offset widths. The book plan adds its separate slot directory and immutable entries.
* There is one page per 64 active keys, with a shorter final page. The page directory stores the first key and absolute byte offset as two u64 values per page, plus one terminal u64 file length. An empty role after dropping frequent predicates is legal and still pays the terminal word.
* Inside a page of length m, the first key is already known. If m>1 encode the m−1 nonnegative numbers next−previous−1. Use a single selector byte followed by either a fixed-width vector, whose selector 0 through 64 is its maximum significant width, or selector 65 and a sequence of unsigned LEB128 numbers. Pick the shorter byte representation, breaking ties toward fixed width. For m=1 no key payload is needed. The key sequence is strictly increasing, even on mixed or sparse tags.
* Split the page's variable support payload into segments of at most eight rows. For more than one segment, store one byte giving the maximum significant width of their bit lengths and use that width for all lengths except the final one. Pad this miniature directory to a byte. Its prefix lengths identify the exact bit offset of a segment. Then concatenate all support rows with a single end-of-page padding.
* Binary search on directory first keys, decode at most 63 key gaps, locate the requested segment by at most seven stored lengths and decode at most eight support rows. A wide support row can itself be costly. The page-local tile variant may need earlier rows in that page to recover locations.

For each ledger row the following identity holds.

    TOTAL_BYTES = 128 + DIR_BYTES + KEY_BYTES + MICRO_BYTES
                  + (PAYLOAD_BITS + PADDING_BITS) / 8 + TABLE_BYTES.

## Positive support lists

Only predicate **ordinals** are dense. The ordinal universe has P members, with B=w(P−1). A nonempty sorted list has length d. All options below use γ(d) bits before the body except the book reference. The simple fixed plan takes dB body bits. Gap takes Σγ(x_i−x_(i−1)), with x_(−1)=−1. Thus the first label pays γ(x_0+1) and a unit gap costs one bit.

Adaptive adds a three-bit selector and chooses the smallest body in the following order.

| Code | Body | Decoding |
|---:|---|---|
| 0 | dB bits | Read fixed ordinals |
| 1 | Positive gap codes | Add gaps to the previous ordinal |
| 2 | Positive gap to the start and γ(run length) per maximal run | Append consecutive labels until d are recovered |
| 3 | Elias–Fano | With l=floor(log₂(P/d)), read dl low bits then d+floor((P−1)/2^l) high bits. The i-th one is at i+floor(x_i/2^l) |
| 4 | γ(rank+1) per label | Use the role-specific skew permutation |
| 5 | One flag and three rank bits for a top-eight predicate, or one flag and an ordinary B-bit ordinal | Hot and cold labels stay in original order |
| 6 | P bits | Emit the set bits in ordinal order |
| 7 | Twelve-bit book slot, omitting the length code | Only in the book variant |

Subject ranks use decreasing n, object ranks decreasing g. Ties favor the lower predicate ordinal. Both are available before traversal, with no training pass or estimates of unknown key IDs.

The book variant considers only adaptive codes longer than 15 bits and lengths 2 through 16. The slot is the top 12 bits of a 32-bit recurrence starting at 0x811c9dc5. For each ordinal, XOR it into the state and multiply by 0x01000193 modulo 2^32. An empty slot takes its first candidate. A later collision must compare the complete list. A different list falls back to the adaptive code. First insertion and later exact hits both issue the reference. The table stores 4,096 u32 byte offsets relative to the start of this directory, zero for an unused slot, then byte-padded fixed list encodings of all admitted slots. The census includes all 16,384 directory bytes even if no pattern repeats. The resulting hit rate is neither exact distinct-list counting nor an optimal dictionary.

## Optional postings and join certificates

The degree plan attaches a complete vector of positive posting lengths to each adaptive list. One zero bit certifies that every length is one. Otherwise write one followed by a selector for either γ(length) at every position or γ(k) plus k exceptions. Each exception stores the positive gap in list positions from the preceding exception with a virtual position −1, then γ(length−1). This makes counting a root's star product possible before opening any matching leaf. For example, the unconstrained repeated-edge self join rooted at a key contributes d² for predicate degree d, including coincidences that would disappear under DISTINCT. This pricing neither changes query semantics nor proves an engine speedup.

The locator plan stores each initial PSO slot in w(n−1) bits for subject rows, or each object rank in w(g−1) bits for object rows. The object posting itself is obtained from E. An offset relative to a frame is always bounded by that frame's own cardinality. The graph's existing directory resolves its physical file extent.

Tile stores this locator only at a predicate's first appearance in each key page. The sequence of subjects for that predicate is already in PSO run order. Every next subject slot equals the prior slot plus its prior **whole-run** length. Tile therefore retains the degree payload for every subject entry. The object stream visits each label exactly once per predicate and can advance by one without a stored degree. This rule is valid only if all matching earlier entries in the page are consumed. Without the first locator each page would require a global prefix count. The test harness verifies every reconstructed offset.

Drop8 entirely omits the first eight role-ranked predicates, leaving the original ordinal universe for all other labels. It drops empty residual keys and pays the fixed roster. For arbitrary-key discovery even a key absent from the residual routing index can still have those predicates. Consult the min(8,P) corresponding frame axes, then merge positive results with the remaining ordinals. This yields exact coverage with a bounded number of **additional** predicate membership searches. It is deliberately not the same CPU contract as explicit support.

## Sharing roles

On the sorted union of keys, charge one key directory and one roster. Each row starts with two bits. The four states are subject only, object only, both explicit and both differential. The separate plan allows the first three and stores each required adaptive list. For a two-role key the edit candidate alternatively writes one selector for the cheaper base orientation, the base list, one bit for a nonempty difference and, if needed, the symmetric difference of the lists using subject ranks. XOR with the base recovers the other list, since each predicate occurs at most once per role and key. This coencoding concerns predicates alone. Different degrees remain distinguishable in the canonical wire. There is no implied saving from equating their multiplicities. The edit choice minimizes row bits and cannot increase the size of these pages, including micro lengths and final byte padding.
