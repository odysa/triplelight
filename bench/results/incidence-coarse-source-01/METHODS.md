# What one residual can recover

Fix a predicate with `n` distinct subject–object pairs. PSO enumerates pairs by subject, then object. Number these slots from zero. POS visits the same pairs ordered by object, then subject. The original SEG represents both a mapping from PSO slot to object ordinal and the inverse posting positions. The question is how much of both directions can be recovered from **coarse counts plus one local ordering**.

```text
Before   SEG predicate
         subjects S ── forward labels F ── posting ends E ── inverse V ── objects O

After    Coarse predicate
         subjects S ── posting ends E ── objects O
                    ├─ block counts and group offsets
                    └─ one residual chosen from F, H or I with its samples

Build    SEG + plan ── pack ── close file ── hash and inspect extents
Reopen   coarse file alone ── audit ── framed POS and PSO ── supervisor
                                                                │
                                     prior ordered digests ─────┘
```

The [encoder](core/native/pack.rs) uses the source inverse while it is available. The [auditor](core/native/audit.rs) opens only the output. The two share a checked packed-axis reader, file geometry constants and elementary I/O. The auditor independently traverses the navigation streams. The [supervisor](core/driver.py) alone has the ordered reference. The [Python point reader](core/access/access.py) uses a third implementation of the addressing arithmetic.

## Wire and byte accounting

All fixed numbers are unsigned little-endian 64-bit values. Packed bits are least significant first. The final 32-byte footer contains `TLCRS001`, predicate count, row count and directory offset. Each 32-byte directory record is predicate ID, rows, frame offset and length. Predicates increase strictly and frames tile the preceding bytes.

| Offset in frame | Content |
|---|---|
| 0 | 56-byte header `(TLRECT02, 1, n, predicate, n, g, COARSE01)` for `g` objects |
| 56 | 64-byte descriptor `(TLBLK001, mode ASCII, b, R, h0, h1, h2, histogram_bits)` |
| 120 | Three complete packed SEG columns for PSO subjects `S`, exclusive posting ends `E` and sorted object IDs `O` |
| 120 + axes | 72-byte singleton `(g,0,u,g,1,u,0,0,0)` with `u=65` for `g>1` and zero otherwise |
| 192 + axes | Histogram, walk offsets, samples, main and tail |

Use blocks of `B=2^b` slots, `q=ceil(n/B)`, and `r=floor((g−1)/R)` interior group boundaries. The choices satisfy `9≤b≤19`, `q≤1024` and `q=1` only for `b=9`. Group size `R` is a power of two from 64 to 4,096. Modes F and H require 64. Choose the three largest postings by degree, preferring smaller ordinals on ties. Store these ordinals sorted and pad missing entries with the largest u64. Their combined degree is `hot`.

Let `W(z)=8 ceil(z/64)` bytes and `w(x)=bit_length(x)`, including `w(0)=0`. Each navigation array receives its own final zero padding. The walk contains one 64-bit histogram bit offset per interior group boundary. The descriptor stores the exact histogram bit count `L`. Hence the complete frame occupies

```text
192 + axes + W(L) + 8r + W(samples) + W(main) + W(tail) bytes.
```

| Mode | Sample bits | Main bits | Tail bits |
|---|---:|---:|---:|
| F | 0 | `n w(g−1)` | 0 |
| H, only for `g>3` | `32(q−1)` | `2n` | `(n−hot) w(g−4)` |
| I | `(b+1) q r` | `bn` | 0 |

No per-object or per-block padding is charged. Full blocks in I start on word boundaries. Include an additional `32(P+1)` bytes per file with `P` predicates. For the recorded acquisition the [component report](../incidence-coarse-01/evidence/storage.json) includes 699,635,800 histogram bytes, 1,504,336 walk bytes and 151,944,232 sample bytes. These are material navigation costs even though no full second permutation remains on disk.

## Counting and inversion

For object ordinal `x` let `d>0` be the difference of consecutive posting ends and `C(j)` its occurrence count strictly before slot `jB`. Thus `C(0)=0` and `C(q)=d`. For `d<q`, store the sorted sequence of block numbers for the `d` occurrences. Counting numbers below `j` gives `C(j)`. Otherwise store the `q−1` internal prefix counts. Both choices determine exactly how many occurrences belong to each block, including zero counts.

These monotone sequences use an Elias–Fano representation. Put `m=min(d,q−1)`, `M=max(d,q−1)`. When `m=0` write no record. Otherwise choose `l=floor(log₂(M/m))`. Store `m` low parts of `l` bits followed by a vector of `m+floor(M/2^l)` bits. Put ones at `i+floor(value[i]/2^l)`. These positions strictly increase even when values repeat. Subtracting the zero-based one index recovers each high part. Concatenating records is unambiguous because each length follows from the degree and block count. Walk offsets bound the records visited to one group on an individual search.

**F and H.** F stores direct object ordinals. H stores a tag 1 through 3 for the corresponding hot ordinal. A zero tag consumes the next ordinal in the remaining alphabet. Reinsert the omitted hot ordinals in ascending order to invert that map. A sample gives the number of cold tags before a block. Counting local zeros then addresses a cold symbol without decoding preceding blocks. For either mode, occurrence `k` of `x` lies in the unique block satisfying `C(j)≤k<C(j+1)`. Scan the block for match number `k−C(j)`. A slot rank follows from `C(j)` plus earlier local matches.

**I.** Within each block, arrange local PSO slots by object and then local slot. Store each local slot exactly once. At object boundary `tR`, sample `(t−1)q+j` counts preceding entries in block `j`. It needs `b+1` bits because all `B` entries can precede a boundary. Add that sample or zero, the group-local counts before `x`, and `k−C(j)` to find the local slot entry. Adding `jB` returns the PSO position. Conversely, find the target slot in its block and take the last group start at or before that entry. Equal samples skip empty groups. Summing group counts identifies the owner. Slots for that owner increase strictly, so binary search gives the local rank.

These formulas prove the two directions on a valid frame. Posting ends determine the object and local occurrence at a POS ordinal. Shared subjects and object IDs reconstruct the triple. In the complete audit, F/H enumerate labels into a stable temporary inverse and check every reconstructed posting against the histogram. I scatters labels into a temporary PSO array while rejecting repeated or out-of-range positions. Per-block and per-object totals exclude missing entries. Both orders must increase strictly. This proof depends on the validity checks. A point probe cannot certify untouched entries.

**Fixed-center join.** For a known object ID, rank subtraction counts outer matches in a specified PSO interval. Multiplying by the second predicate's degree gives the incoming-star bag count. Divide an in-range answer ordinal by the inner degree. Quotient and remainder select the outer and inner occurrence, respectively. A self-join includes diagonal rows. This does not locate an unknown center across an arbitrary join. See the [point-reader controls](core/access/README.md) for physical limits.

## Why public metadata suffices for the plan

The exact histogram size depends on individual degrees. The frozen plan instead uses an **upper bound** calculated before encoding. Write `h(a,b)` for the bit length above with arguments `a,b` and the shorter orientation. It is zero if either argument is zero. Otherwise it equals the minimum of

```text
a(1+l) + floor(b/2^l)
```

over nonnegative integer `l` and both orientations. The smaller first argument never costs more at a fixed width. For that orientation the cost difference from increasing the width by one is `m−ceil(floor(M/2^l)/2)`. The chosen width minimizes the expression, allowing ties.

Sum the costs over objects, using one common orientation and width as an upper bound for their individual minima. The sum of floors is at most the floor of the sum. Minimizing the aggregate expression now bounds `L` by `h(n,g(q−1))`. For `g>3` tighten this by taking the smaller of this bound and the sum for the three hot objects and the rest separately. The latter is `h(hot,3(q−1))+h(n−hot,(g−3)(q−1))`. The existing ledger has all four counts. Padding once gives the histogram allowance.

[plan.py](plan.py) enumerates the allowed blocks and groups. For each frame and choice it computes size `s` from the upper bound and a modeled foreground cost `c` for one group plus one residual block. For `a=min(R,g)` an individual group has at most `n−g+a` edges. Charge the smaller of the full histogram allowance and `W(h(n−g+a,a(q−1)))+8`. Charge one full block or the remaining frame if shorter. In H charge both the tag and cold blocks, capped by their symbol counts, with eight additional bytes for alignment of the cold stream. This model omits sample probes, axis lookups, metadata, page boundaries and CPU costs.

[optimize.py](optimize.py) forms each lower convex chain of `(s,nc)`, starts with the cheapest variant and orders improvements by decreasing exact benefit per added byte. It skips unaffordable upgrades and unmet prerequisites. The capacity after the directory is **5,013,995,832 bytes**. The resulting complete envelope is **5,014,271,192 bytes**, exactly four bytes per edge. The realized file is 199,331,264 bytes below that conservative ceiling.

For any nonnegative price `λ` and frame capacity `A`, every feasible selection has cost at least `sum_i min_j(n_i c_ij + λs_ij) − λA`. This follows by substituting the selected choices into each minimum and using the capacity inequality. The replay checks this lower bound over **all** candidates at `λ=4784920828024/3481203`. The chosen objective is 656,771,600,210,904, at most 916 parts per million above that bound. This certificate concerns the discrete proxy on this input. It implies no bound on observed query or scan time.

## Audit, memory and remaining risks

The worker emits POS first, then PSO within each predicate. A 24-byte prefix contains predicate, count and role, with 1 for POS and 0 for PSO. Bodies contain physical-order triples of little-endian u64 values. The supervisor excludes framing from hashes, checks each predicate against [prior order digests](../incidence-reversible-01/evidence/digests.tsv) and checks complete streams. A one-bit subject change can preserve valid geometry and strict ordering. The fixture suite demonstrates why the separate semantic comparison is necessary.

The encoder holds one packed SEG frame and streams its replacement. Mode I can use up to 1,024 positional output lanes, each buffered at 16 KiB. The conservative frame charge is source frame size plus 192 MiB. The decoder charges one output frame plus `4n+4g` bytes and 192 MiB. Its one transient u32 permutation can be large. These checks cap each charge at 2,560 MiB. The supervisor additionally caps each child's address space at 3,072 MiB on Linux and rejects a combined upper estimate above 3,584 MiB using its own peak RSS plus the larger child peak. Filesystem caches, allocation granularity, the retained source and build products are separate.

A point lookup in I can inspect 524,288 local positions. F/H may scan a block for each selection. Repeated fetches of the same group and binary searches of samples can dominate highly selective requests. The experiment establishes file extent and two-order reconstruction. A production decision still needs controlled measurements of access, ingestion, memory and join behavior.
