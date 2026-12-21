# Ordered obligations under deletion

The [guarded bridge](crj-guarded-bridge.md) detects shared positive witnesses on
both sides of a weighted reachability query. A witness can prove almost the
entire row. When the witness arrives on a lagging reverse tape we need to
remove that tape's remaining demand positions, including any promoted
representative, from a traversal already in progress.

This note isolates the storage and traversal cost of those gaps. The Python
reference exposes `Mask(n, m, ordered)`, iteration, live cardinality and
`erase(rank)`. Jobs have one increasing initial list of `m` distinct ranks in
`[0,n)`. Erasures are permanent. A caller may erase arbitrary positions between
two outputs of a walk. One walk per mask may be suspended at a time.

```mermaid
flowchart LR
    A[One or two missing classes] --> B[Decode representatives per row]
    C[Ordered missing slots] --> D{Minimum payload}
    D --> E[Packed keys]
    D --> F[Dense bits]
    D --> G[Elias–Fano keys]
    E --> H[Live words]
    F --> H
    G --> H
    I[Arrival or terminal retirement] --> J[Find original position]
    J --> H
    H --> K[Resume at next surviving rank]
```

## Guarantee

Use a word RAM with `W`-bit words, popcount and least-set-bit operations,
`n < 2^(W−2)`, and packed fields crossing at most two words. For `m>0`, space
in bits is

```text
m log₂(n/m) + O(m + W).
```

Construction and **all** subsequent erasures cost `O(n)` word operations in
aggregate, including a pass over the universe if needed to list the initial
gaps. Walks additionally cost `O(1)` per start and output, even with the
permitted interleaved erasures. A single inverse lookup can be expensive.
The bound relies on each original ordinal being removed at most once.
An empty mask has zero word payload. Its control fields still cost `O(1)` words.

An isolated representation distinguishing every possible initial gap list of
size `m` requires at least `log₂ binom(n,m) ≥ m log₂(n/m)` bits by counting
possible first complete walks. This denominator assumes no other input reads
during decoding. Restricting to role-induced lists or examining the graph
again can invalidate it. The guarantee concerns the initial cardinality,
with no shrinking in the byte bound.

## Permanent keys and live words

For a dense mask a rank is its own bit position. `flat` stores at most `W`
keys in `⌈log₂ n⌉` bits each and uses a separate live word. A binary search
locates a key. For the general `ef` representation define

```text
ℓ = ⌈log₂(n/m)⌉,  B = 2^ℓ,  K = ⌈n/B⌉ ≤ m.
```

Store the low `ℓ` bits of every key. In an immutable string of `m+K` bits
mark `i + floor(x_i/B)` for the zero-based `i`th key. Each high bucket ends
with a zero. Store the number of preceding ones once per word. Given a set
position `z`, the prefix count and one masked popcount give its ordinal `i`.
The high part is `z−i`, and the packed low field completes the original key.
All positions use zero-based ranks.

A mutable copy marks surviving positions. Dense mode uses just this mutable
string. Keep its nonempty words in increasing order with forward and backward
links, omitting links when a single word suffices. Deleting the last bit of
a word unlinks it while preserving its old forward link. After yielding a
key, reload that word above the bit just emitted. When it empties, its
successor at unlink time either survives or has its own saved successor.
The walk therefore cannot skip a survivor. Any stale word traversed in this
way was removed after the current walk began. Each erased word pays for at
most one such extra step because subsequent walks start on the live chain.
The [interruption test](../bench/vldb/crj/rectangle_proof/guarded_mask_checks.py)
erases two adjacent linked words while the iterator is suspended in the first.

## Inverse rule for erasures

Deleting a known rank needs its original bit position. An extra word for every
high bucket could dominate the low fields. Instead use groups of
`p=max(1,ℓ)` consecutive buckets. The group count fits in
`d=bit_length(min(m,pB))=O(p)` bits. For each block of `W` groups store one
preceding count and pack the block's counts by bit plane. The final block uses
only its actual width. With `G=⌈K/p⌉` groups these planes consume `Gd=O(m+W)`
bits. Compute the total preceding a group by adding its block base and the
weighted popcounts of the relevant plane prefixes. This takes `O(d)` operations.

Start at that count plus the number of preceding bucket separators. Skip the
required zero delimiters within the group, skipping whole words by popcount and
selecting among remaining zeros with at most `p` low-bit steps. At most `pB`
distinct keys occupy a group. After locating both bucket boundaries, a binary
search over at most `B` sorted low fields identifies the original position.
The inverse cost is bounded by

```text
O(1 + p + pB/W + log₂ B) = O(B).
```

Summing over erasures gives `O(mB)=O(n)`. The low fields cost `mℓ` bits and
all other arrays together cost `O(m+W)`. Automatic selection uses the
smallest payload among the available choices. Dense mode gives linear
work directly. If flat wins and `n>W`, comparison with dense implies
`m⌈log₂ n⌉ ≤ 3(n+W)`, so even the sum of binary search costs stays linear.
At `n≤W` dense wins ties. Forcing flat in a test is a separate control.

The monotone code follows the Elias–Fano family, including the posting-list
layout described by [Vigna](https://vigna.di.unimi.it/ftp/papers/QuasiSuccinctIndices.pdf).
[Pibiri and Venturini](https://arxiv.org/abs/2003.11835) address dynamic
ordered sets with random access. Here the original keys never change. A
second bit string, deletion by known rank and a resumable ordered scan suffice.
The accounting applies to this restricted workload.

## Independent checks and prices

From the repository root on CPython 3.14, write to a fresh scratch directory
and compare with the committed [checks](../bench/results/crj-rectangle-proof/window-mask-checks.json)
and [profiles](../bench/results/crj-rectangle-proof/window-mask-series.jsonl).

```sh
work=$(mktemp -d)
module=bench.vldb.crj.rectangle_proof.guarded_mask_checks
python3 -B -m "$module" > "$work/checks.json"
python3 -B -m "$module" --profiles > "$work/series.jsonl"
cmp "$work/checks.json" bench/results/crj-rectangle-proof/window-mask-checks.json
cmp "$work/series.jsonl" bench/results/crj-rectangle-proof/window-mask-series.jsonl
```

The checker enumerates every subset and deletion order through seven slots,
covering 48,200 representations and 328,784 cuts. A separate 861 walks mutate
both current and pending positions at word boundaries and larger sizes.
Further cases cover a forced stale link, 28 sparse walks above 2⁶¹ and 12
invalid inputs. The profiles cover 58 clustered and scattered inputs. Erasure
orders are identical across the compared representations for each input.

For 32,768 slots and scattered gaps, byte counts below include every allocated
64-bit array word. `dense` includes both link arrays. A bare bitmap occupies
4,096 bytes, and a bare sorted u32 list takes `4m` bytes. Neither baseline
figure includes an index to skip cleared words. A read in this table is one
array element read across initialization, walks, validation and all erasures.

| Initial gaps | Chosen | Chosen bytes | Linked dense bytes | Chosen reads | Linked dense reads |
|---:|---|---:|---:|---:|---:|
| 8 | flat | 24 | 12,288 | 93 | 594 |
| 64 | flat | 128 | 12,288 | 822 | 1,078 |
| 512 | ef | 1,144 | 12,288 | 12,417 | 4,059 |
| 2,048 | ef | 4,096 | 12,288 | 45,081 | 10,935 |
| 8,192 | dense | 12,288 | 12,288 | 33,677 | 33,677 |

At 512 clustered gaps the same packed representation costs 16,819 reads
against 2,401 linked dense reads. Byte minimization can increase the work
even when storage falls. The receipts include array writes separately,
with initial zero fills priced by `allocated_words`. They exclude Python
object headers, scalar state, allocator metadata and graph tapes. These
counts establish neither a runtime improvement nor a process-memory figure.
