# Translated IDs, relaxed trees and pending keys

All 30 images and 120 process stages completed. No refusals,
retries or changes to the [registration](../../study/fixtures/separable-followup.md)
were needed. The repeated greedy controls matched the earlier
image hashes and all eager counters exactly. Both readers
matched all six independent sorts and largest tails on each
image. In addition to the full wire and split checks, independent
sampling recomputed 960 exact base optima and 25,857 explicit
branch exchanges, each replayed in all six orders.

```text
Original     wide object deltas + full pending keys
Follow-up    per-role base and mask → fixed image → paired replay
                        ↑                      ↙           ↘
                 stronger or relaxed tree   eager         stable
```

The sources are the same four training inputs and deterministic
shuffled control. This is local logical work and correctness.
There is no timing, new-graph or production claim.

* Source `4880ffa27366b164874792391ad1f9f39bde23c5`.
* Registration `1bfda56ff0c483cceca5d72315b51cb3eaecad98`.
* Worker SHA-256
  `f9c40a2000564b8f68e8c834353ff5d0f2d4d95b67ffa345c09c439abfaa87e1`.
* [Ledger](followup.jsonl) SHA-256
  `9f9b2cc2be2215cacc2a8079f21c4b95229c2613f8748adfa176549020e667cb`.

```sh
python3 -B study/fixtures/separable_followup.py results/separable/followup.jsonl
```

## Storage and exact optimization

Image bytes include every mask. The first three columns retain
all six original order intervals. The last three require only
the three leading orders and use [adjacent exchanges](../../study/fixtures/separable-middle.md).

| Source | Greedy | Anchors | Optimal | Leading | Leading anchors | Leading optimal |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 290,698 | 290,485 | 290,416 | 291,998 | 291,791 | 291,723 |
| Citations | 1,101,401 | 1,101,385 | 1,101,369 | 1,101,401 | 1,101,385 | 1,101,369 |
| Compact | 2,687,676 | 1,444,683 | 1,443,716 | 2,688,794 | 1,445,697 | 1,444,731 |
| Expanded | 7,748,789 | 4,078,020 | 4,065,391 | 7,749,948 | 4,079,062 | 4,066,432 |
| Shuffled | 203,820 | 163,068 | 159,116 | 203,820 | 163,068 | 159,116 |

Over the four real training sources on the original trees,
masks save 4,927,672 bytes at the exact optimum. Just 13,681
of those are incremental over the two anchors. The exact
[translated-mask algorithm](../../study/fixtures/translated-mask.md)
performs the following additional work. Comparisons count
inspected integer carry conditions. Events count breakpoint
regions evaluated across all bit levels. The peak is a count
of retained segments on one level. Memory is provisioned for
the proved worst case regardless of that smaller observed peak.

| Source | Searched lanes | Carry tests | Events | Peak | Masks stored | Beyond anchors B |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 2,573 | 9,205,594 | 321,637 | 6 | 19 | 69 |
| Citations | 5,653 | 18,515,901 | 682,915 | 4 | 4 | 16 |
| Compact | 11,995 | 41,948,282 | 1,737,886 | 6 | 6,283 | 967 |
| Expanded | 24,172 | 80,624,396 | 3,603,584 | 7 | 15,177 | 12,629 |
| Shuffled | 384 | 509,945 | 34,919 | 3 | 127 | 3,952 |

Exact projected object bytes, including their masks, drop from
1,887,774 to 696,592 on compact and from 6,199,979 to 2,533,510
on expanded. The [earlier axial universal](../axial/check.jsonl)
whole images were 1,292,157 and 4,547,250 respectively.
Compact therefore remains a storage loss while expanded overtakes
that control. On ontology and citations the earlier small gains
over axial remain. For shuffled, **all** the savings are on
the deterministic increasing subject values. P and O each
remain at 65,536 delta bytes and use no masks. The deliberately
mixed-role control is still incompressible by run coalescing.

## Structural relaxation

Topology counts do not change between coding modes for a fixed
tree requirement. The S, P and O columns are partial rotations
at those respective primary roles. The last column counts the
total participating leaf positions with repetition over branches.

| Source | Original packets | Relaxed packets | S | P | O | Participations |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 18,818 | 16,428 | 5,974 | 6,150 | 321 | 33,245 |
| Citations | 20,342 | 20,342 | 0 | 0 | 0 | 0 |
| Compact | 45,874 | 45,103 | 1,533 | 329 | 16 | 9,257 |
| Expanded | 56,058 | 54,954 | 2,008 | 315 | 12 | 44,390 |
| Shuffled | 2,446 | 2,446 | 0 | 0 | 0 | 0 |

The relaxation achieves fewer packets on three sources. In
these three cases the whole image grows for every matched
coding policy. On ontology, for instance, 35,522 stored command
slots become 39,333. Active slots go from 35,136 to 38,669.
On these sources the relaxed segmentation is a structural
tradeoff. No claim of smaller images follows from the packet
count theorem.

## Work and asymmetric tails

Nominal read bytes sum over the six orders. The combined probe
groups include the largest-tail count, three seeks, three
membership checks and one self-intersection. These rows show
the registered exact arms. All five input graphs and all six
mode summaries are available via the review command above.

| Source | Full optimal | Full leading optimal | Tails optimal | Tails leading optimal | Probes optimal | Probes leading optimal |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 3,443,898 | 3,551,610 | 452,192 | 439,630 | 1,425,778 | 1,384,988 |
| Citations | 14,214,870 | 14,214,870 | 1,493,794 | 1,493,794 | 4,507,578 | 4,507,578 |
| Compact | 18,286,998 | 18,340,218 | 2,374,085 | 2,374,366 | 7,107,090 | 7,120,514 |
| Expanded | 50,356,062 | 50,382,900 | 4,772,654 | 4,780,081 | 13,970,703 | 14,027,216 |
| Shuffled | 1,048,284 | 1,048,284 | 28,288 | 28,288 | 120,176 | 120,176 |

Shrinking the image can increase work. Shuffled optimal uses
28,288 tail bytes versus 26,222 in greedy. On compact the
exact six-order tail reads are four bytes higher than those
of the two-anchor control. The mask and base envelope affect
page filtering and every visited page pays for its masks.

The subject order continues to dominate the price of a fixed
endpoint. On expanded, exact SPO and PSO largest tails read
4,550 and 4,562 bytes respectively. POS and OPS, which fix
predicate and object, read 2,235,118 and 2,521,671 bytes.
These are logical visits to different prefixes, with different
answer sizes. They motivate a symmetric storage experiment.
The numbers do not estimate physical random I/O.

## Pending keys under early stop

The [stable comparator](../../study/fixtures/separable-heads.md)
matches full-visit, tail, box and probe counters in every case.
Across the 540 short requests, 318 use strictly fewer read bytes
and 222 tie. No case uses more. Combined across the fixed matrix
with repetitions, eager decodes 7,833,186 triples and stable
decodes exactly the 3,420 outputs. Reads fall from 346,290,706
to 323,923,821 bytes. The following table isolates the exact
six-order arm. Each source contributes 18 limits.

| Source | Eager decodes | Stable decodes | Eager B | Stable B |
|---|---:|---:|---:|---:|
| Ontology | 175,748 | 114 | 3,119,132 | 2,720,977 |
| Citations | 174,601 | 126 | 6,749,400 | 6,545,347 |
| Compact | 462,857 | 126 | 13,883,802 | 12,485,247 |
| Expanded | 486,893 | 114 | 28,665,330 | 27,386,756 |
| Shuffled | 23,032 | 90 | 1,367,665 | 1,206,068 |

Each offered entry shrinks from 40 bytes to 32 or 24, while a
cached page descriptor remains 208. The number of queue offers
and retained header insertions is unchanged. Avoiding pending
full decodes still leaves most nominal image reads. Process
peaks through the full checker do not necessarily shrink.
On compact optimal, for example, 21,118,976 bytes eager becomes
25,411,584 stable. The maxima over all images were 2,539,520
bytes for build, 17,563,648 for reopening, 64,602,112 for the
whole eager checker and 61,243,392 for the whole stable checker.
The driver peaked at 55,541,760 bytes. The independent sorts
and reserialization checks are part of each checker peak.
