# Six-order checks of the axial grammar

All 20 frozen policy–graph cases passed, with no omissions, retries
or refusals. Source `eb7c0abff55192e4e0f967a8fbcdae5b07be26ea`,
[registration](../../study/fixtures/axial-training.md)
`2e5a24bfc1da46f97e5d18673c00330f2815c62e`, [raw ledger](check.jsonl)
SHA-256 `565cc3dff873068a648d83e06422de3db26d55f3e6372a2cae1c09308baf8fe7`.
The checks ran on 2026-12-22 between 04:42:02 and 04:42:28 UTC.
These are shared-host structural checks on training inputs.
They do not answer the 100M deadline question.

The 120 ordered traversals matched every reference row, as did
the longest-tail comparisons, three lower-bound probes per selected
tail, counts, memberships and self-intersections. Reopening and
reserializing gave identical bytes. Independent parsing and sorting
of every image reproduced the exact source SPO stream. The worker
reports separate opening RSS including the complete file buffer,
and a higher verification RSS including the source row sort.
The separate Python decoder peaked at 338,984,960 resident bytes.

```text
Historical control   two ordered feeds → packed points → six stream proofs

New panel             one ordered feed → axial pages   → six stream proofs
                                           ↓
                               independent parse and SPO comparison
```

## Storage and memory

These are index bytes excluding the external dictionary, with page
endpoint copies charged as replicas. Compare [the earlier point
worker](../staircase/point-transfer.md) on identical dumps. That
worker reads two ordered feeds and streams a bounded build. The new
worker uses an in-memory source and one packed scatter buffer. The
extra build RSS matters even when the resulting image is smaller.

| Graph | Rows | Point B | Universal B | B per row | Build RSS B | Open RSS B | Check RSS B |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 298,569 | 291,684 | 4.080 | 7,749,632 | 2,670,592 | 7,471,104 |
| Citations | 352,807 | 1,178,719 | 1,152,441 | 3.266 | 24,608,768 | 4,407,296 | 30,572,544 |
| Compact | 299,694 | 2,582,425 | 1,292,157 | 4.312 | 21,954,560 | 4,669,440 | 33,046,528 |
| Expanded | 1,001,790 | 11,965,409 | 4,547,250 | 4.539 | 64,798,720 | 11,190,272 | 121,438,208 |

Most of the storage benefit can already be obtained by choosing
one axis per page. Compared with posting alone, single reduces the
expanded image by 1,046,856 B. Allowing several axes within a page
then saves only another 7,523 B. On citations the cut method saves
just 156 B at a cost of 1,185 flow networks. Moreover, the richer
orders can destroy an existing low-coordinate order. On citations
they raise the number of records submitted to grouping passes across
the six scans from 3,528,070 to 5,644,912. These results argue for
testing the single-axis control separately.

| Graph | Literal B | Posting B | Single B | Extra B saved by universal over single | Networks | Common-order mode pages / total |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 433,272 | 292,080 | 292,080 | 396 | 204 | 76 / 280 |
| Citations | 2,137,623 | 1,152,597 | 1,152,597 | 156 | 1,185 | 43 / 1,379 |
| Compact | 1,815,986 | 1,349,957 | 1,299,227 | 7,070 | 643 | 441 / 1,174 |
| Expanded | 6,069,707 | 5,601,629 | 4,554,773 | 7,523 | 816 | 2,348 / 3,917 |

The common-order mode includes single non-S axes as well as genuinely
mixed pages. The scheduled and universal images matched byte for
byte on each input. No improving candidate triggered a precedence
cycle. The [six-point counterexample](../../study/fixtures/axial.md)
remains a synthetic diagnostic. No sparse fallback occurred. High
tile counts were only 1, 1, 8 and 8, so these scans offer limited
evidence on high-coordinate lookups.

## Logical work

The reader consults fewer nominal index bytes on every full order
than the earlier point replay. This comes with many more transient
writes and grouping passes. See [the counter definitions](../../study/fixtures/axial.md#traversal-counters)
and [the complete table](check.txt). No throughput comparison follows.
The historical comparator is the point replay, distinct from the
previous scale trial's default and runs-reverse grammars.

| Graph | Six point scans B | Six universal scans B | Universal sorted inputs | Universal buffered writes | Six longest-tail visits B |
|---|---:|---:|---:|---:|---:|
| Ontology | 203,722,120 | 8,603,640 | 1,429,920 | 2,144,880 | 811,426 |
| Citations | 846,020,056 | 40,734,474 | 5,644,912 | 7,761,754 | 2,808,154 |
| Compact | 982,130,136 | 36,482,190 | 5,925,119 | 8,853,386 | 1,220,663 |
| Expanded | 3,735,258,768 | 123,315,216 | 20,034,418 | 30,051,024 | 1,647,305 |

The six full scans use 16 extra nominal bytes per emitted row to
recover high B and C. The dense length-two prefixes avoid grouping
altogether, yet the fences are POS-specific. The largest tail
length in this panel was 3,814. The old timed-out 2,975,397-ID
request remains outside this diagnostic.

To replay the recorded metadata and arithmetic from the radical directory,

```sh
python3 -B study/fixtures/axial_panel.py results/axial/check.jsonl | cmp - results/axial/check.txt
```
