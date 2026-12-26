# Two optional block codecs for triple IDs

An index writer picks a version once for each index. Readers choose only from the bytes in the file. Neither setting changes how the dictionary assigns terms or how the query engine compares them. Both are experimental and off by default.

| Writer choice | Index | Shared POS | Permitted additional lanes |
| --- | --- | --- | --- |
| unset | RDFIDX05 | RDFPOS01 | none |
| `TL_ADAPTIVE=all` | RDFIDX06 | RDFPOS02 | gaps with restarts and local dictionaries |
| `TL_ADAPTIVE=stratified` | RDFIDX17 | RDFPOS17 | tag partitions, optional exact strides |
| `TL_ADAPTIVE=lag` | RDFIDX18 | RDFPOS18 | recurring differences on non-leading lanes |

RDFIDX17 permits all version 6 encodings. RDFIDX18 permits all version 17 encodings. These writers retain the CRC-32C, directory and block geometry of version 5. Older binaries do not know the new magic. Rebuild into a separate directory to evaluate an encoding. Quad writers and legacy readers keep their existing formats.

Experimental identifiers 07 and 08 for ordinary indexes and 03 and 04 for POS have already been used with other meanings in historical benchmark branches. This reader rejects those identifiers. Replay those archives with the exact recorded build. Released snapshot and index readers remain available.

## Why test two more choices?

A subject-major frame can contain identifier domains far apart even when each domain has a small local span. Splitting by tag addresses this first problem. Within one tag, separate properties can occupy unrelated parts of the same numerical range. When properties recur across records, values L rows apart may differ in a small alphabet, even if the values themselves are distinct. L need not be the property count. In both cases a poor fit must lose to the existing representation.

```mermaid
flowchart LR
    F[At most 256 sorted triples] --> C[Column]
    C --> V[Baseline, gap or dictionary]
    C --> S[Tag and stride proposal]
    C --> L[Two proposed lags]
    L --> D[Exact counts and palette prices]
    V --> P[Keep smallest byte cost]
    S --> P
    D --> P
    P --> B[CRC and directory]
    B --> R[Read by index magic]
    R --> A[Logical IDs in original order]
```

### Tag partition

Flag 194 uses the eight-byte lane base as a nonempty 16-bit mask. The ordinal of a tag is its position among the set bits in ascending order. Store those ordinals in row order, then one substream per tag. A substream stores its minimum, width, an optional eight-byte scale, and packed quotients. The high bit of the width signals an explicit scale. Cardinalities are recovered from the ordinal stream.

The greatest common divisor of differences from a fixed observed value divides every difference from the minimum. Consequently `min + scale × quotient` recovers each ID exactly. The writer compares each scaled payload, including its scale, with the plain payload. The reader checks multiplication and addition and verifies each reconstructed tag. The global row order comes from consuming each substream in encounter order.

### Lagged differences

Flag 195 uses the ordinary lane base for row zero. The body stores three unsigned bytes L, m and e, followed by L−1 more eight-byte anchors, m eight-byte deltas, one packed ordinal per non-anchor and e eight-byte absolute exceptions in row order. Integers are little endian. Ordinals use low bits first and the last byte must have zero padding. A single symbol with no escapes uses no ordinal bytes.

For a selected lag let Δᵢ be `x[i] − x[i−L]` modulo 2⁶⁴. A palette hit writes a code from 0 through m−1. Any other difference writes code m and appends the absolute ID. The reader either restores the absolute value or adds the selected delta to its prior value L rows back, modulo 2⁶⁴. Induction on the row number gives exact logical IDs, including decreases and crossings between tag spaces. This arithmetic is entirely internal to the codec. It does not change numerical overflow rules for queries.

For n rows and a fixed lag, the body consumes

```text
b = ceil(log2(m + [e > 0]))
B = 3 + 8 × (L − 1 + m + e) + ceil((n − L) × b / 8)
```

For fixed L and m, exchanging a less frequent palette entry for a more frequent omitted delta cannot increase e. The ordinal width can only stay the same or fall as e falls. The highest frequencies therefore minimize this cost. The writer tries every prefix up to 15 entries, breaking frequency ties by the unsigned delta. With a budget of 15, even an escape fits a four-bit code. Lookup during decoding needs at most 32 previous values, all already available in the destination frame. Each frame is self-contained.

When the histogram has seen k distinct differences, every encoding needs at least k eight-byte words for differences and exceptions. With two or more distinct differences every non-anchor row also needs at least one bit. Both lower bounds are monotone, so the writer stops counting as soon as their cost cannot beat the incumbent.

The per-lag statement does not imply an optimal search over lags. The writer skips small lanes and low-cost incumbents and ranks at most 32 lag candidates using distinct buckets in a 24-transition sample plus an anchor penalty. It prices just the best two candidates fully. A sampling error can miss an opportunity. It cannot force a larger lane. Every candidate replaces the previous body only on a strict serialized byte reduction. Headers have equal length, so that guarantee extends to a fixed sequence of ordinary blocks. It excludes writer CPU, decoder CPU, shared POS decisions, build scratch, different row orders and changes to term assignment.

## Verification boundaries

The decoder checks dimensions, restart counts, palette uniqueness, ordinal range, unused entries, redundant escapes, absent tag minima, truncation, trailing bytes and padding. Existing directory, checksum and ordering checks still apply. A legal replacement delta can describe another legal sequence. The format checks alone cannot identify every payload modification.

One practical interaction is that a local frame with constant differences can cost only 38 bytes. A 22-byte reference can then save too little to justify another read. Prices use the actual local frame cost. Regression tests compare both choices with an identical logical input. Separate irregular inputs keep the multi-read and fragmented-scatter tests above their intended thresholds.

## Related techniques

Differencing at a lag has precedents. [Lemire, Boytsov and Kurz](https://arxiv.org/pdf/1401.6399#page=10) evaluate fixed strides including four for vectorized integer lists. [Sprintz](https://arxiv.org/abs/1808.02515) studies prediction and packing for multivariate integer time series. This experiment tests a bounded choice of lag with a local difference dictionary and absolute escapes, priced directly against the existing RDF lane formats. It makes no priority claim for differencing, dictionaries, exception coding or their general combination.

## Packed reader memory

The original packed reader charges 12 KiB of frame payload buffers, plus 22 KiB when POS also reads OSP. Decoded triples and the projected lane account for 6 KiB and 2 KiB. The remaining 4 KiB cover decoding and repacking. With 64-bit indices the tag decoder holds 256 eight-byte values and one array of 16 eight-byte cursors, or 2,176 bytes. It reuses lengths as offsets. This scratch is gone before the consumer repacks any lane. The direct gap path may overlap a 2 KiB repack with its own small tables and never holds that tag scratch. The same lifetimes apply while projecting a donor. This accounting bounds the named buffers, excluding general call frames, allocator overhead, caches and output.
