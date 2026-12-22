# Clipped target masks transfer between requests

The [registered experiment and ownership proof](packed-clipped-protocol.md)
tested whether an earlier reader can safely supply complete target
fragments to a differently clipped request. All 1,280 workers finished.
Every one of 3,072 physical calls and 30,720 separately timed calls
matched the independent ordered answer and count. The timed route,
number of seeks and number of scalar probes matched the corresponding
physical observation throughout. All 192 overlapping controls agreed
with the [previous archive](packed-overlap-evaluation.md).

**Immediate retention sharply reduced direct rereads.** At 64 MiB,
repeating the same 24 conjunctions after their first pass read 21,618 B
with clipped coverage, 662,378 B with clipping alone and zero bytes via
the scalar cursor. Over four calls per sequence the clipped combination
barely beat the scalar total. A majority of individual sequences read
more than the cursor. The option remains off by default.

A [separate offline study](packed-source-pricing.md) prices retaining
the remaining source reads and gives two counterexamples where an
irrevocable capture would deny workspace to a later request.

## Physical work

Each panel contains 24 fresh snapshots and 96 calls in A, B, A, B
order. In the same panel A equals B. Cross uses 12 distinct pairs in
both directions. These are generated conjunctions on the same 371,162
triple graph. Figures count logical POS bytes and read calls issued by
the application. They exclude the dictionary, snapshot open and OS
page-cache effects.

| MiB | Panel | Arm | First A bytes | Next B bytes | Return A bytes | Last B bytes | Total B | Read calls |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 64 | Same | Cursor | 787,169 | 0 | 0 | 0 | 787,169 | 2,565 |
| 64 | Same | Words | 717,625 | 662,378 | 662,378 | 662,378 | 2,704,759 | 265 |
| 64 | Same | Progressive | 790,395 | 34,524 | 34,524 | 34,524 | 893,967 | 214 |
| 64 | Same | Combined | 718,920 | 21,618 | 21,618 | 21,618 | 783,774 | 196 |
| 64 | Cross | Cursor | 462,260 | 413,732 | 0 | 0 | 875,992 | 2,888 |
| 64 | Cross | Words | 438,244 | 403,428 | 380,140 | 380,140 | 1,601,952 | 364 |
| 64 | Cross | Progressive | 464,827 | 414,473 | 22,720 | 22,720 | 924,740 | 298 |
| 64 | Cross | Combined | 440,245 | 392,785 | 17,980 | 17,980 | 868,990 | 292 |
| 11 | Same | Cursor | 791,070 | 550,944 | 550,469 | 550,944 | 2,443,427 | 8,097 |
| 11 | Same | Words | 766,681 | 675,007 | 674,532 | 675,007 | 2,791,227 | 7,667 |
| 11 | Same | Progressive | 795,737 | 551,227 | 550,752 | 551,227 | 2,448,943 | 8,117 |
| 11 | Same | Combined | 768,857 | 559,555 | 559,080 | 559,555 | 2,447,047 | 7,642 |
| 11 | Cross | Cursor | 463,973 | 421,221 | 271,050 | 271,050 | 1,427,294 | 4,762 |
| 11 | Cross | Words | 440,619 | 406,608 | 382,139 | 382,139 | 1,611,505 | 4,012 |
| 11 | Cross | Progressive | 466,257 | 423,158 | 271,648 | 271,648 | 1,432,711 | 4,781 |
| 11 | Cross | Combined | 442,871 | 400,589 | 283,148 | 283,463 | 1,410,071 | 3,960 |

The combined 64 MiB reader accepted 23 of 24 same requests and all
24 crossed requests on each pass. Across the four calls, same sequences
had 4 smaller, 5 tied and **15 larger** byte totals than the cursor.
Crossed sequences had 4 smaller, 2 tied and **18 larger**. The largest
increases were 9,975 B and 4,174 B. The largest reductions were
35,730 B and 19,254 B. A fifth unchanged same request would erase the
3,395 B aggregate margin if the last repeat costs persisted. No fifth
call was measured.

At 11 MiB the combined reader admitted 15 same requests and 20 crossed
requests per pass. Against the cursor, four-call byte totals were larger
on 14 same and 17 crossed sequences. The aggregate same total increased
by 3,620 B while cross fell by 17,223 B. The limited cache can evict
decoded blocks under repeated broad scalar probes. Many narrow queries
pay a different price for retained data. Against words alone, the
combination increased two same sequences by up to 245 B, consistent
with fetching a full target endpoint at admission.

## Ablations at 64 MiB

Credit is the sum of the largest charged balance at each separate
call. It includes temporary workspace and live target entries, excluding
the existing cache directory and decoded blocks. Reused counts
requests for ranks that were already known, including repeated ranks
in the same query. They are not necessarily distinct.

| Panel | Arm | Four-call bytes | Reused ranks | Summed credit B |
|---|---|---:|---:|---:|
| Same | Words | 2,704,759 | 0 | 6,531,504 |
| Same | Feedback | 2,704,759 | 0 | 6,531,504 |
| Same | Carry | 2,696,323 | 28 | 6,531,504 |
| Same | Progressive | 893,967 | 7,328 | 15,383,284 |
| Same | Combined | 783,774 | 6,670 | 7,585,072 |
| Same | Second | 1,424,534 | 4,449 | 7,321,680 |
| Same | Rank | 1,424,534 | 4,449 | 7,321,680 |
| Cross | Words | 1,601,952 | 0 | 5,648,080 |
| Cross | Feedback | 1,601,952 | 0 | 5,648,080 |
| Cross | Carry | 1,597,296 | 16 | 5,648,080 |
| Cross | Progressive | 924,740 | 2,776 | 16,047,452 |
| Cross | Combined | 868,990 | 2,606 | 7,451,496 |
| Cross | Second | 1,317,625 | 1,016 | 6,755,896 |
| Cross | Rank | 1,387,633 | 778 | 6,379,624 |

Feedback did not reorder targets in this panel. Last-rank carry
removed a small number of duplicate reads within a single call. Delaying
mask allocation reduced credit and increased reads. Of the 2,606 reused
cross ranks in combined mode only 44 came on the first B. Returns to
A and B accounted for 1,279 each. Most reuse here therefore came from
the later return to an earlier conjunction. The first B reduced reads
by 10,643 B compared with clipped streaming. Reuse counts alone include
within-call overlap and cannot establish that an entire rank was saved
by cross-query transfer.

At 64 MiB combined mode retained a total of 263,392 B across the 24
separate same snapshots and 478,048 B across the cross snapshots after
the fourth call. At 11 MiB those totals were 130,064 B and 394,688 B.
This is additional persistent credit relative to words. It must be
counted even when a warm target emits no new read.

## Processing observations

These are **shared-host exploratory** values on Darwin arm64 with one
optimized worker at a time. There was no VM isolation or OS cache
control. Each time below is the nearest-rank p50 / p95 / p99 in
microseconds for 192 calls at a fixed phase in the four-call stage.
Rate divides 768 calls by their summed timed intervals. Each interval
includes prefix counts, the kernel or refusal plus fallback, ordering
checks and SHA-256. It excludes open, term lookup and response
formatting. CPU is the median of eight whole four-call-stage workers,
in milliseconds, including process startup, 24 opens and all 96 calls.
These storage measurements do not establish HTTP or end-to-end SPARQL
latency.

| MiB | Panel | Arm | First A µs | Next B µs | Calls/s | Child CPU ms |
|---:|---|---|---:|---:|---:|---:|
| 64 | Same | Cursor | 391 / 2169 / 3334 | 289 / 931 / 1235 | 2,377 | 56.661 |
| 64 | Same | Words | 36 / 252 / 506 | 13 / 215 / 1111 | 16,879 | 21.948 |
| 64 | Same | Progressive | 37 / 248 / 442 | 13 / 76 / 94 | 25,455 | 21.983 |
| 64 | Same | Combined | 36 / 246 / 360 | 12 / 68 / 74 | 30,449 | 20.669 |
| 64 | Cross | Cursor | 350 / 1580 / 1808 | 339 / 1462 / 1828 | 2,738 | 52.175 |
| 64 | Cross | Words | 30 / 150 / 206 | 21 / 154 / 209 | 31,125 | 18.986 |
| 64 | Cross | Progressive | 34 / 174 / 371 | 22 / 157 / 217 | 32,804 | 19.890 |
| 64 | Cross | Combined | 37 / 185 / 266 | 24 / 168 / 325 | 31,030 | 20.827 |
| 11 | Same | Cursor | 398 / 1809 / 3376 | 293 / 1671 / 2004 | 1,873 | 66.057 |
| 11 | Same | Combined | 54 / 1802 / 3041 | 20 / 1782 / 2447 | 2,681 | 49.470 |
| 11 | Cross | Cursor | 354 / 1657 / 2204 | 334 / 1532 / 2513 | 2,489 | 56.469 |
| 11 | Cross | Combined | 35 / 1547 / 1859 | 29 / 1521 / 2285 | 5,538 | 34.482 |

The 64 MiB cross panel saw higher combined CPU than words and
progressive, despite fewer bytes. The second-phase p99 also exceeded
both. At 11 MiB the same panel's combined second-phase p99 exceeded the
cursor's. The separate first-only worker stage observed 17.576 ms
combined versus 29.528 ms cursor on same at 64 MiB and 20.196 ms versus
28.976 ms on cross. No independent phase CPU estimate can be obtained
by subtracting the medians. The eight repetitions per cell and shared
machine leave uncertainty about small timing differences.

## Forecast errors

The precommitted model predicted every byte, read call, miss, eviction,
admission and credit count. Six shared-hit counters differed on the
64 MiB sequence `near,even,lower` then `touch,even,all`. The original
progressive hit errors were predicted/observed 2/1, 5/2 and 3/2.
The combined errors were 0/2 and 0/1. Second demand had 1/0.

In rolling execution the source reader hints a cached trailing frame
before processing earlier frames. An intervening target can reorder
the eight-entry thread memo. On returning, the source checks the hinted
frame again. The frozen model omitted that second promotion. A separate
post hoc simulator inserts the recheck at the last frame boundary and
recovers all 3,072 sets of hits, misses, bytes, read calls and evictions.
The original six differences remain in the primary report.

## Reproduction

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-clipped
python3 -B "$p/clip_release.py" "$z" > clipped-report.json
python3 -B "$p/clip_return.py" "$z"
shasum -a 256 "$z"/*.gz clipped-report.json
python3 -B -m unittest discover -s "$p" -p 'test_clip*.py'
```

The [physical archive](../bench/results/vldb-packed-clipped/physical.json.gz)
and [processing archive](../bench/results/vldb-packed-clipped/processing.json.gz)
retain every assignment. `test_clip_receipts.py` pins both files, the
measured executable and the report digest
`c67dcdb472fc37f5ed15aadfeec9469785f3ed4f9a05f194348d371e209040fc`.
The [protocol](packed-clipped-protocol.md) pins the physical predictions.

To recollect, fetch `codex/vldb-packed-clipped-worker` and
`codex/vldb-lease-preflight` and use the
[endpoint build commands](packed-overlap-evaluation.md#reproduction)
through the worker checksum with the following substitutions. Set
`pin=ec523bc2e6b10ee84bd203e3b141fd171cef9182`, add `--release` to the
storage example build, and copy `release/examples/overlap_probe`.
Use a separate temporary output and then run the following commands
instead of the endpoint collection.

```sh
p=$src/bench/vldb/packed_study
nice -n 15 python3 -B "$p/clip_collect.py" "$tmp/fixture" "$tmp/loader" \
  "$tmp/worker" "$tmp/private" "$tmp/new" --revision "$pin"
python3 -B "$p/clip_release.py" "$tmp/new" > "$tmp/new-report.json"
python3 -B "$p/clip_return.py" "$tmp/new"
```

The 15 GiB free-space guard covers collection. Compare timings separately
on each host. New binaries and timing samples need independent hashes.
