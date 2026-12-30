# Exact bit counts for one proposed encoding

The census counts the bits of three alternative streams. These are deterministic model sizes. No full compressed candidate was emitted, no throughput was measured, and equal size does not imply equal access capabilities. The ordered subject stream S, sorted object keys O, global posting ends E, predicate mapping and active workload definitions are external. In the comparison with wave848 the existing 13,979,016 bytes of axes and container metadata remain charged to every whole-image total. This includes 199,416 bytes of posting ends. Both aligned predicates are present. A single-predicate deployment needing a different inner predicate would have to retain that predicate's object degrees and keys as well.

## Common marginals

Use one stream per outer predicate. Its fixed 64-byte header consists of eight 64-bit little-endian fields for version, predicate, target, total slots, alphabet size, block count, mode and payload bit length. Modes distinguish margins alone, lossless IDs and each of the three prescribed weight profiles. A sparse directory every 32 noninitial blocks, at zero-based ordinals 32, 64 and so on, stores a u32 PSO starting position and u64 payload bit offset packed into 12 bytes. The origin is implicit. This supports seeking to a nearby block and replaying up to 31 preceding blocks. Subject boundaries and lengths are taken from S. Finding those boundaries still incurs work.

Let G be the number of all object keys of this predicate, n the block width and m its distinct labels. Encode m with Elias gamma. Encode one flag and whichever sequence is shorter, breaking ties toward gaps.

* The m object ordinals each in ceil(log₂ G) bits.
* The first ordinal plus one followed by m−1 positive differences between successive ordinals, all gamma coded.

If n=m every count equals one. Otherwise store the first m−1 positive counts in object order with gamma and infer the final count. This costs 1 + 2 floor(log₂ k) bits per gamma-coded positive k. The stream is bit-packed across block boundaries. Its only byte padding is at the end.

## Alternatives for each row

Compute the tight bands from the decoded margins. At a tight degree no residual is needed. For a row d strictly inside a band (l,u], let b=u−l and r=d−l. Higher-frequency columns through rank l are forced. Later bands are absent. Within the active band a row has r selected labels.

**Lossless.** Encode the smaller of the selected subset or its complement, choosing the selected subset at a tie. Use increasing local object indices, each in ceil(log₂ b) bits. No count is needed because the choice size is known. The row residual length is

~~~text
I = min(r, b−r) ceil(log₂ b).
~~~

Merging the recovered selection with the forced labels and sorting by object ordinal restores the unique real PSO row. A nonunique block always has a positive ID cost, even if all weights agree.

**Weight profiles.** In object order consider the active band and the t earlier forced labels strictly between its two extreme keys. Let C be the number of distinct weight values or weight pairs on this support. A codebook in lexicographic weight order follows from the public labels and fixed degree profiles. Only the middle r+t chosen positions need symbols. Their order is the true physical row order. Earlier forced labels outside this span generate known weights before and after it. Choose the shorter of the ID code above and a sequence of weight-class symbols, with ties going to the ID code. The length is determined before reading any row bits.

~~~text
W = min(I, (r+t) ceil(log₂ C)).
~~~

This gives zero residual precisely for a certified row. A block with some ambiguous rows still receives zero cost for its certified rows. The alternative gives exact ordered weights for the specified workload. It need not recover which label carried a weight, and therefore cannot generally return a full binding or serve a different query. A changed inner predicate or dictionary invalidates the associated codebook. No per-label weight map is assumed in the wire count. Directly merging O and E streams or building a faster map both have costs.

The three total byte prices in the summary use the same formula with tail bits equal to zero, the sum of I, or the sum of W.

~~~text
64 + 12 floor((blocks−1)/32) + ceil((marginal_bits + tail_bits)/8)
~~~

The first stream alone can determine block-endpoint mass, and arbitrary interior cuts only in certified blocks. It cannot replace the other streams in general. The lossless stream lacks a random POS index, rank/select samples, cumulative mass directory and query-specific acceleration. Those would cost extra. The independent small oracle reconstructs possible and forced row members by exhaustively enumerating assignments. It checks the model lengths using explicit local digit strings. Its labels are dense in each small graph. The full extraction uses the actual global ordinals, so its gap costs include missing labels.

A separate comparative baseline is the wave848 report with SHA-256 37cc04752fc0768521ec8360ad3a6a8a261ac55d1a29041bd5ce00543ec1cde7. That experiment serialized and reloaded two Huffman-shaped wavelet replacements of 9,218,864 and 2,926,484 bytes, including rank/select support. Its access capabilities are stronger than the lossless residual model here.
