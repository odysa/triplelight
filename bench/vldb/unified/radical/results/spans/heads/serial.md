# One active clock over the archived 10M graph

[The frozen design](../../../study/fixtures/head_pairs/serial.md)
enumerates two directions and two output contracts against both
[prior controls](paged.md). Its revision is
`a12424878b10b1decb8edca130d17fa317e4ae5d`.
The [new receipt](serial.jsonl) has SHA-256
`191470e79770e063fea76679e14845f33557c47b35e2780a6eed9a1a2c437df4`. Four calls ran on 2026-12-22 from 00:07 through 00:07:40 UTC.
This is a structural check on the already observed synthetic graph,
predicate and endpoint weights. The historical reverse refusals
under the original cap remain part of the [primary ledger](primary.jsonl).
No wall-time or held-out performance conclusion follows.

```text
Earlier   16 active clocks × 16 passive signatures → pooled histories
Serial    one active clock × 16 passive signatures → needed ancestry → reuse
          trusted raw SPO → independent reverse search and path edge checks
```

## All four calls completed

Every call returned weighted mass 1,504 over 289 positive occurrence
pairs and 256 positive signature rectangles. Each axis grouped 17
entries into 16 distinct terms and 16 distinct classes. Raw reverse
BFS reproduced all 289 distances. Each proof exported 1,482 IDs
including 904 interior steps. All ordered paths, contacts and
distances matched the prior arrays and pages for the same direction.
Every one of the 775 distinct edges emitted across both proofs passed
the raw SPO scan. The earlier 900-edge figure pools five schedules.
Only the two one-sided schedules are eligible here.

| Direction | Output | Array B | Page B | Serial B | Frozen upper B | Page RSS B | Serial RSS B |
|---|---|---:|---:|---:|---:|---:|---:|
| Forward | Scalar | 4,213,568 | 2,325,664 | 949,224 | 12,277,000 | 54,837,248 | 53,657,600 |
| Forward | Proof | 6,749,296 | 3,046,152 | 1,352,160 | 132,031,384 | 54,476,800 | 52,690,944 |
| Reverse | Scalar | 338,483,968 | 134,786,624 | 9,565,768 | 9,704,200 | 181,501,952 | 61,718,528 |
| Reverse | Proof | 606,965,744 | 224,239,112 | 16,107,232 | 125,656,984 | 274,415,616 | 68,354,048 |

Array values are completed controls under the separate 1,536 MiB
allowance. Pages and serial use the original 256 MiB. These first
three charges include superseded allocations. Serial includes 65,536
fixed bytes, the requested capacities including page tails, the ordered
output, input arrays and 64 bytes per allocation. This is an accounting
rule. RSS also includes the checked image and process overhead. Each
call opened 42,515,517 bytes, charging 182,925,384 nominal decode bytes
and 744,732,000 validation bytes separately. Child footprints ranged
from 51,872,224 to 67,535,328 bytes. With 5–73 observations per query,
peak observed process-group RSS was 69,435,392 bytes and virtual sizes
ranged from 500,551,794,688 to 500,552,269,824 bytes including shared
reservations. The independent oracle peaked at 72,384,512 RSS bytes.
The 2 GiB resident check does not constrain address-space reservations.

## Predicted and observed survival

| Direction | Active discovered | Longest | Reset writes | Nonseed interval | Kept | Roots | Export probes |
|---|---:|---:|---:|---:|---:|---:|---:|
| Forward | 30,477 | 2,573 | 27,904 | 608–744 | 647 | 16 | 903 |
| Reverse | 7,248,919 | 518,734 | 6,893,926 | 615–760 | 723 | 16 | 979 |

Reset clears earlier clocks only. The last clock simply drops at
return. Each proof retained exactly 16 compact pages. Live queue
pages including passive seeds were 95 and 2,043, with a matching
number of live predecessor pages. Their total with compact pages was
535,552 and 10,509,312 bytes respectively. Occupied bytes were 444,036
and 10,384,188. The cost of preserving the witness includes a final
56-byte path buffer in either direction. On these requests the largest
single reverse queue approached the entire graph's 530,219 heads, yet
the retained ancestors occupied very few additional records. A
[single cycle can lose](../../../study/fixtures/head_pairs/serial.md#bounds-and-counterexample)
when almost every predecessor survives.

## Work that remains

Direction determines nominal packed reads, unchanged in all three
implementations. Forward took 303,257,528 bytes, reverse 7,040,437,936.
Both include 7,283,744 bytes of endpoint signatures. The 8,013
forward and 2,409,505 reverse expansions probed 31,713 and 5,138,005
ranks. Serial retirement avoids keeping successive queues live together.
It does not reduce these probes.

| Direction | Output | Page buffered | Serial buffered | Page sorted | Serial sorted |
|---|---|---:|---:|---:|---:|
| Forward | Scalar | 262,960 | 133,821 | 19,296 | 19,296 |
| Forward | Proof | 367,183 | 213,654 | 19,296 | 19,296 |
| Reverse | Scalar | 23,104,154 | 15,221,834 | 19,296 | 19,296 |
| Reverse | Proof | 37,636,259 | 23,001,698 | 19,296 | 19,552 |

The reverse proof restores row-major order by sorting all 256
positive rectangles. Reordering also changes the scalar cache trace.
Forward simulated misses stayed at 4,092,832 and 1,734,422 for the
32 KiB and 2 MiB models. Reverse misses rose from 91,694,234 to
91,694,386 at 32 KiB and fell from 10,154,511 to 10,153,376 at
2 MiB. These are initially empty eight-way LRU simulations over
64-byte image lines. Hardware performance was not measured.

## Offline verification

From the radical directory use the archived hash explicitly.

```sh
cd study/fixtures/head_pairs
HASH=2658fbbef8ee415f621721987090263ec3aa56ac7bcd301122adb510be6d1cef
python3 -B serial.py ../../../results/spans/heads/serial.jsonl --exe-sha256 "$HASH"
```

This checks parent digests, every recorded child and its memory,
both prior comparisons, the weighted product, shortest distances,
ordered traces and returned edge-set digest. Rebuilding the raw
oracle or rereading the source edges requires the original artifacts
and [execution recipe](../../../study/fixtures/head_pairs/serial.md).
