# Point-only control and charged opening

[Registered source and proof](../../study/fixtures/slot-order.md)
`1cfbde18696809d7b206a94b00b978af30d104fd` completed 55/55
structural calls from 01:10:09 to 01:11:49 UTC on 2026-12-22.
All 44 previous fixed-price calls reproduced every prior structural
counter. Every call verified byte identity on direct reserialization,
the 90-operation probe packet and all six ordered streams. There were
no refusals or omissions. The [raw receipts](slots.jsonl) have SHA-256
`6104955553bba702a7752f4009563f58e4f149b7a30d72364a0e9544de553d58`.
Maximum process RSS was 199,983,104 bytes. This includes both
serial openings, reserialization, oracles, construction and scans.
These are shared-host structural comparisons on repeated training
data. There are no speed or independent prediction claims.

## The stronger control

Toll 0 in [the table](slots.txt) denotes the forced point-only
layout with no matching. Price 0 in the mathematical objective
would instead favor covering every cell with a path. The
point-only layout still pays 339 bytes for the image header and
the empty indexed path stream. Both live-coordinate bitmaps
become implicit because every stored coordinate occurs among
the points. This removes two searches during random projection.
The permutation and sampled inverse remain fully charged.

| Training input | Point bytes | Guarded F bytes | Point probe reads | Guarded F probe reads | Point scan reads, six orders | F scan reads, six orders |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 298,569 | 541,287 | 183,080 | 392,464 | 173,569,432 | 330,594,496 |
| Citations | 1,178,719 | 1,279,381 | 1,966,992 | 6,424,640 | 543,720,544 | 1,089,602,008 |
| YAGO compact | 2,582,425 | 3,760,719 | 610,304 | 886,968 | 906,749,856 | 1,632,263,864 |
| YAGO expanded | 11,965,409 | 14,522,367 | 4,643,728 | 4,664,792 | 3,763,446,808 | 4,801,632,024 |

Reads are nominal packed bytes including repeated reads. Guarded F
is the [reverse routing reference](panel.md) with the same term
layout. Expanded YAGO's packet reduction is only 0.45%. That case
pays 1.43×, 1.34× and 1.33× as many bytes for PSO, POS and OPS
respectively. All other 21 individual order comparisons favor
points. Across the four training inputs, only 3/16 mixed images
improve on the point-only image. They are expanded YAGO at prices
4, 8 and 16, saving at most 371,116 bytes. Two citations layouts
are identical to points. Of the 16 mixed packets, 14 read more
and two tie. No mixed training case has a lower combined charge
than direct point validation plus any positive repetition count.

The generated strip illustrates a genuine benefit from retained
paths, dropping from 89,303 to 23,903 image bytes and from 310,840
to 258,872 packet bytes. Repeated neighborhoods remain a poor fit.
Pure points take 64,623 bytes, mixed takes 18,143 and the older
run grammar takes 2,141. Across all 44 fixed-price comparisons
against pure points, image bytes fall in 23, tie in 10 and rise
in 11. Probe bytes fall only on the four strip calls, tie in 10
and rise in 30. Mirrored F reads fewer packet bytes on every real
training input and takes more image bytes. Modeled 32 KiB cache
misses on compact and expanded YAGO are also higher for pure
points than guarded F, despite lower nominal read counts.

## Startup and strict break-even

The direct order check lowered opening reads in all 39 calls with
nonempty residuals and left 16 unchanged. Each cell can be checked
without traversing its sampled inverse. The old projection check
remains independently available. Term columns, sampled predecessor
validation and the path checks are included in both charges.

| Point-only input | Projected opening | Direct opening | Guarded F opening | First packet below F, projected | First packet below F, direct |
|---|---:|---:|---:|---:|---:|
| Ontology | 80,747,504 | 9,953,232 | 16,161,376 | 309 | 1 |
| Citations | 245,638,848 | 33,435,344 | 39,158,520 | 47 | 1 |
| YAGO compact | 417,914,416 | 52,151,120 | 84,217,144 | 1,207 | 1 |
| YAGO expanded | 1,749,189,960 | 207,697,536 | 295,414,384 | 69,018 | 1 |

The table solves the strict inequality for opening plus q repeats
of the same packet. On real training data the earlier need for
thousands of packets disappears in the point-only arm. On mixed
ontology at price 8 the first such packet shifts from 1,541 to
140. At prices 2 and 4 on citations, 360 and 332 shift to 21
and 11 respectively. Both YAGO projections remain above F at
every positive count for every mixed price. On the synthetic
coupled graph, retained paths lead pure points for only the first
25 packets. The [full table](slots.txt) gives all such intervals.
The method assumes additive read accounting, with no changes to
caching, graph layout or packet composition. It cannot predict
wall-clock break-even.

## Recheck

```sh
HASH=95e25a05ab4c07d745779b2130151ec165be6ac0a70becc86d8474ce03c77a63
python3 -B study/fixtures/slots.py results/staircase/slots.jsonl \
    --sha256 "$HASH" | cmp - results/staircase/slots.txt
```
