# From adaptive gaps to word masks

The optional kernel reads a local V6 frame with two fixed leading keys.
It consumes the final bit-packed gap stream and its absolute restarts.
The direct mask path requires no additional disk representation.
A single 64-bit accumulation word feeds the existing intersection,
filtering, population count and ordered ID consumers.

```mermaid
flowchart LR
  subgraph Lane
    A[Checked compressed frame] --> B[Decode up to 256 IDs]
    B --> C[Form word masks]
  end
  subgraph Direct
    D[Checked local V6 frame] --> E[Fixed prefix and legal gap width]
    E --> F[Lookup cumulative offsets]
    E --> G[Absolute restarts and boundary fields]
    E --> H[One-bit consecutive run]
    F & G --> I[Shift into the current aligned word]
    H & I --> J[Nonempty masks and final fence check]
    J --> K[Intersect, stream or count]
  end
```

## Preconditions and prior work

Use `TL_PACKED_TAIL=stream TL_PACKED_LAYOUT=adaptive TL_PACKED_SOURCE=all`.
For the [checked one-lane control](packed_access.md) leave
`TL_PACKED_GAPS` unset. Add `TL_PACKED_GAPS=words` for direct masks.
Enable `TL_PACKED_TRACE=1` only in separate diagnostics. No flag changes
the file format. Old formats, borrowed frames, mixed key ranges and
unsupported widths retain their existing readers. Under this control
a sparse retained FOR posting expands one frame of IDs to repack offsets.
Measure this possible regression separately from dense sinks.

Compressed postings, bitmaps and fused decoding have substantial prior
work. [Wu, Otoo and Shoshani](https://sdm.lbl.gov/fastbit/compression.html)
describe word-aligned compressed bitmap operations.
[Lemire, Boytsov and Kurz](https://arxiv.org/abs/1401.6399) combine
efficient integer decoding with optimized list intersections.
[TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf) uses bit
matrices in compact RDF indexing and query execution. The specific
mechanism evaluated here is a transition from checked short gap groups
with absolute restarts into aligned masks under an existing RDF frame
layout. A table of small code groups is a standard implementation
technique. These references do not establish priority for this variant.

## Transition and invariant

Let x be the last ID already processed. A packed group contains k
positive gaps g₁ through gₖ, each encoded in w bits, least significant
field first. For the four supported widths use these group sizes.

| w | k | table entries | largest cumulative gap |
| --- | --- | --- | --- |
| 1 | 8 | 256 | 8 |
| 2 | 4 | 256 | 12 |
| 3 | 4 | 4096 | 28 |
| 4 | 2 | 256 | 30 |

For each input code the corresponding 32-bit table value has a set bit
at each nonempty prefix sum. A zero table value marks an illegal group
containing a zero gap. The total table payload is 19,456 bytes. Every
legal group has k distinct set bits. Since all gaps are positive, the
highest set bit h equals the total advance. All new IDs lie strictly
above x and at most 30 positions from it.

Maintain all emitted words in increasing index order and a pending word
at index floor(x/64). Its bits are exactly the already processed IDs in
that word. The base ID initializes this invariant. Shift the table value
by x mod 64 and OR the low part into the pending word. If x+h remains
in the same word the invariant holds immediately. Otherwise all future
IDs are above the old word. Emit it and retain the high part at the
next word. A transition cannot cross two boundaries. Checked addition
rejects overflow. This proves the invariant by induction.

Absolute restart rows have a zero packed value, a unique increasing row
position, and an absolute ID strictly greater than x. End each group
before the restart. For any unaligned remainder, apply the one-field
transition. At a restart, flush the pending word if the absolute ID
changes its index, then set that ID's bit. This also handles a jump
over arbitrarily many empty words. The final ID must equal the index
fence. Concatenating ordered frames preserves the stream. When a word
straddles a frame boundary each piece contains distinct bits.

An anchor-free one-bit stream has a unique valid payload after the
initial zero. Validate its bytes, padding and end fence and emit the
consecutive range in whole or partial words. For all paths check the
frame CRC, nonzero keys, previous fence, lengths and padding. Frame
failure invalidates any speculative output. A cache must wait for full
validation before publishing a frame or posting.

## Work and limits

For n rows and a absolute restarts, processing uses at most floor(n/k)
table groups and fewer than 2k scalar fields per restart-delimited
segment. Including emitted words m gives O(n/k + k(a+1) + m) operations
in the fixed-width model. Every payload byte is still read for CRC.
This is a bound on table and word operations, with fixed k, and gives
no asymptotic improvement in bytes read. Irregular restart patterns,
table lookup cost, short frames and sparse repacking may outweigh
the benefit. General shared OSP donors use the one-lane adapter.

```sh
cargo test --locked -p triplelight-storage --lib block_codec::gap_mask
TL_PACKED_SOURCE=all TL_PACKED_GAPS=words TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib packed -- --nocapture
```

The tests compare every table entry with independent scalar sums.
An independent writer covers every row count, every starting word
offset and restart seams. Single-bit changes in packed values,
padding and restart metadata are checked against the ordinary V6 decoder
plus strict order and fence validation. Diagnostic `packed_gap_mask`
lines report rows, restart counts and frame counts by bit width.
Their row counts are already included in `packed_access.mask_rows`.
