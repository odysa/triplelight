# When to pay for paths and where the points dominate

The [fixed price panel](../../study/fixtures/mixed.md) at
`65967c77abe2f37c30da46e3f7b75e85df5114ed` completed 44/44
structural calls from 00:57:17 to 00:58:39 UTC on 2026-12-22.
No refusals or omissions. All 90 checks per call and six complete
ordered streams matched their row oracles. The 44 calls repeat
eleven graphs at four prices. Only four inputs are training
projections of real datasets, including two related YAGO panels.
There is no claim about elapsed time, unseen queries or workloads
beyond the short registered packet.

[Raw receipts](mixed.jsonl), SHA-256
`0510e905974cd6569777e0a55b8e8c7dd96fde2f9db87cb10b2ab02e97ec083b`,
and [all fields](mixed.txt) include serialized bytes and model
read bytes. In the flattened table image = terms + paths +
routing + directory. Replicas is the sampled predecessor subset
of routing, already included. Paths includes the 16-byte image
header. Host peak RSS includes the whole process and reached
193,822,720 bytes. The 2 GiB limit and 15 GiB disk reserve held.

## Full storage comparison

| Training input | Guarded F | All paths, Sweep | Toll 2 | Toll 4 | Toll 8 | Toll 16 |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 541,287 | 1,431,081 | 464,365 | 313,013 | 306,645 | 307,325 |
| Citations | 1,279,381 | 8,938,503 | 1,349,323 | 1,186,563 | 1,178,719 | 1,178,719 |
| YAGO compact | 3,760,719 | 8,927,073 | 2,924,157 | 2,639,341 | 2,615,005 | 2,618,613 |
| YAGO expanded | 14,522,367 | 28,165,617 | 12,847,301 | 11,741,837 | 11,594,293 | 11,608,949 |

Mixed prices give 15/16 smaller training images relative to the
[guarded reference](panel.md) and 16/16 relative to all paths.
With generated inputs included, corresponding counts are 27/44
and 28/44. Exact Sweep matches mixed bytes on eight and is smaller
on eight, including every square and repeated-block call. The
square example at price 16 uses 120 paths and 64 points. Its 6,931
bytes exceed all-path Sweep at 2,191 and guarded F at 581. Even
covers with the same K and R need not produce the same physical
layout. The coupled family has two long paths in both solutions
but takes 34,599 and 34,647 bytes under the different augmentations.

## Fixed probe packet

| Training input | Guarded F | All paths, Sweep | Toll 2 | Toll 4 | Toll 8 | Toll 16 |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 392,464 | 619,184 | 429,616 | 336,672 | 324,392 | 312,840 |
| Citations | 6,424,640 | 10,143,368 | 5,411,584 | 5,359,984 | 1,966,992 | 1,966,992 |
| YAGO compact | 886,968 | 1,595,960 | 1,188,312 | 1,201,400 | 1,197,528 | 1,186,960 |
| YAGO expanded | 4,664,792 | 7,490,952 | 6,134,576 | 6,591,088 | 7,304,984 | 8,196,336 |

Lower packet read bytes than guarded F occur on 7/16 training
calls and 15/44 overall. Simultaneously smaller images and fewer
packet bytes occur on 6/16 and 6/44. Every training mixed layout
has more packet reads than mirrored F. Expanded YAGO at price 16
even exceeds all-path Sweep. Its 32 KiB cache simulation records
184,498 misses against 115,766 for guarded F. The 2 MiB simulation
reverses this ordering with 24,343 and 27,971. Both are model
outputs on packed accesses, independent of actual hardware caches.

## Separating incidence, access and startup

| Training input at price 8 | K | R | Path bytes | Permutation and samples | Of which replicas | Point directories |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 115 | 69,993 | 2,739 | 168,644 | 9,304 | 31,608 |
| Citations | 0 | 352,807 | 339 | 944,828 | 52,392 | 108,964 |
| YAGO compact | 681 | 289,579 | 17,691 | 775,500 | 42,992 | 138,408 |
| YAGO expanded | 8,798 | 735,577 | 303,035 | 2,068,908 | 114,952 | 399,784 |

Price 8 is the observed best or tied image among the four prices on
each training projection. This comparison is retrospective. On
citations none of the gains at that price can be attributed to a
retained path. A point-only ablation is required to isolate the value
of splitting. On expanded YAGO the residual alone takes 2,468,692
bytes. Its shared catalog takes another 8,822,566 bytes. These
components dominate the path stream.

| Training input at price 8 | Opening bytes | Opening / F | SPO / F | POS / F | All six scans / F |
|---|---:|---:|---:|---:|---:|
| Ontology | 121,019,432 | 7.49 | 0.65 | 1.55 | 0.89 |
| Citations | 245,638,848 | 6.27 | 0.66 | 0.31 | 0.50 |
| YAGO compact | 638,408,936 | 7.58 | 0.68 | 1.83 | 0.99 |
| YAGO expanded | 2,043,784,632 | 6.92 | 0.69 | 2.88 | 1.43 |

Each ratio divides total nominal packed reads by guarded F on the
same operation. Reopening costs more than guarded F in all 16
training calls. The new checks include cycle reconstruction,
two ordered residual projections, collision barriers and event
regeneration. The raw byte counts are unsuitable as time or
physical-I/O estimates. The six-order total weights each complete
scan once. Independent first-result demands can differ substantially.

## Recheck

```sh
HASH=5701bb95091c743280a5cbd1d2282abe383192c955e7940046a77bc2d86fc99c
python3 -B study/fixtures/mixed.py results/staircase/mixed.jsonl \
    --sha256 "$HASH" | cmp - results/staircase/mixed.txt
```
