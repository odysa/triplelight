# When do block margins preserve every ordered join prefix?

[All coverage and price tables](TABLES.md) · [Exact counts](evidence/summary.tsv) · [Class census](evidence/census.tsv) · [Proof](PROOF.md) · [Byte model](PRICE.md)

A high fraction of known input positions can coexist with very little useful coverage of the output. At a 64-slot target, P279 as outer and P106 as inner has invariant blocks covering 80.04% of outer slots, 43.57% of positive slots and only **1.14% of the answer mass**. With P279 on both sides, 37.44% slot coverage accounts for 45.74% of the mass.

The increase over uniform weights and unique assignments is small. The largest extra gain for any single direction was 27,403 slots, about 0.32 percentage points. An implementation could test uniformity and uniqueness before paying for finer certification. This study measured coverage and exact model prices. It has no runtime result.

## What is known

The extraction contains 8,531,447 P106 and 3,127,958 P279 triples. Filtering the sorted numeric SPO file by predicate preserves physical PSO order. There are 6,468,378 and 2,528,793 subject runs respectively. Each row consists of one subject and its strictly increasing object keys. End a block before or after the first crossing of the target, choosing the closer boundary and breaking ties earlier. A row at least as wide as the target stands alone. No subject row is split.

The test knows the ordered subject run lengths and the frequency of each labeled object within the block. It also knows the ordered dictionary and exact inner degrees, zero for missing objects. A block passes if every binary incidence matrix with those margins gives the same ordered weight word after sorting each row by object ID. This is equivalent to invariance of every prefix sum. The test counts an entire block or none of it. Even a failed block has a known endpoint sum and may have other known cuts.

Answer mass is the sum of inner degrees across slots. The two directions of the cross join each have 368,869,491 answers. The self joins have 3,798,059,560,441 and 1,682,487,280,540. No product is expanded.

### At 64 slots

| Outer → inner | Certified blocks % | Certified slots % | Positive slots % | Answer mass % |
| --- | ---: | ---: | ---: | ---: |
| 106 → 106 | 3.259 | 3.265 | 3.265 | 9.148 |
| 106 → 279 | 3.505 | 3.511 | 3.564 | 4.121 |
| 279 → 106 | 80.018 | 80.041 | 43.569 | 1.136 |
| 279 → 279 | 37.415 | 37.444 | 37.444 | 45.737 |

Simultaneously preserving both inner degrees per slot leaves 4,354 of 133,582 P106 blocks and 18,303 of 48,919 P279 blocks. On P279 the 1,171,227 certified slots split into 407,098 uniform slots, 763,749 mixed slots with unique assignment, and only 380 mixed slots with several feasible assignments. At 1,024 slots no P106 blocks pass. P279 still certifies 298 blocks and 305,138 slots.

## Actual witnesses

Two real P106 blocks show why the order matters. Object labels below are renumbered locally in their original order. The separator marks a subject boundary.

* At PSO slot 4,305,450 the possibilities 01 | 02 and 02 | 01 have the same weight sequence. Key 0 is forced. The remaining keys share the degree pair (31,0).
* At slot 69,821 the possibilities 01 | 12 and 12 | 01 have the same row totals. Key 1 has weight (942,2), while 0 and 2 both weigh (4,0). Displacing the forced key changes the first prefix.

These come from a separate Python replay checking the target-4 block, row and slot totals on the raw extraction. It directly audited all 31,732 two-row blocks with degrees (2,2) and three active labels. It compared the only two possible assignments for each, including 57 displacement failures in this subset. [Witnesses and counts](evidence/witness.json)

## Sizing and limitations

The [model](PRICE.md) counts marginal IDs and frequencies, headers, block directory, final padding and either exact row choices or ordered weight exceptions. Taking the cheapest tested target per predicate, the lossless model needs 13,153,320 bytes. The earlier Huffman-shaped wavelet needed 12,145,348 bytes including rank/select support. For P279 alone the 64-slot model costs 2,219,253 bytes. That leaves **707,231 bytes, or 1.81 bits per P279 triple**, to add reverse navigation before reaching the 2,926,484-byte Huffman price. This is a useful budget for a follow-up.

The model preserves the original numeric axes and does not supply a random inverse index. The joint-weight variant recovers the ordered degree pairs without necessarily recovering label identities. These are calculated sizes, with no complete compressed file or query-serving implementation. The predicates cover about 0.93% of one graph in HDT order. The results do not estimate the entire graph or guarantee a SPARQL result order.

## Reproduction

Use Rust 1.100.0 on a 64-bit host, Python 3.12 or 3.14 and a fresh absolute directory. From this kit use the first command for offline checks or the second for complete replay with the original 279,825,720-byte little-endian SPO extraction. The input is omitted. Its SHA-256 is checked before and after.

~~~sh
bash verify.sh "$WORK"
bash verify.sh "$OTHER_WORK" "$RAW"
~~~

The Rust census uses two streaming passes. The 210 class and total records cover two outer predicates, five sizes, three profiles and seven categories. The summary checks class partitions, mass totals, simultaneous-profile bounds and bit accounting. The columns for both inner predicates report masses and positive-slot counts over the same set of blocks. The profile column says which degree or vector was used to classify that set.

An independent Python oracle enumerated 15,576 small binary matrices in 2,511 margin classes and compared 57,008 paired weight inputs to Rust. It used the possible and forced memberships over every feasible assignment to check the residual code lengths. Python 3.12 and 3.14 agreed byte-for-byte. See [finite results](evidence/oracle.json) and [source pins](evidence/RECORD.json).
