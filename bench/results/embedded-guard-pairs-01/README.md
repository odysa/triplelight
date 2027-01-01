# Reusing a guarded pair across different projections in WDBench

Can a query that returns two columns do useful work for a different
query that needs a third? In the pinned corpus we found three pairs of
original multiple_bgps requests where a two-pattern query supplies the
entire left side of an exact three-pattern chain.

| First request | Chain | Fixed term | Bridge | Pair rows | Chain rows |
|---|---|---|---|---:|---:|
| 344 | 354 | P31 Q3918 | P17 | 13,319 | 13,087 |
| 345 | 356 | P31 Q515 | P17 | 8,760 | 8,504 |
| 147 | 151 | P31 Q5 | P106 | 8,501,245 | 15,860,639 |

All six requests retain their original text. We scheduled the related
requests consecutively to test this opportunity. No claim is made about
the frequency of that order or the throughput of the entire corpus.

## Why the original keys miss

The two projections can present their arms in opposite orders. Each
stored row has just two fields, a compact center and a local ordinal
for the one free arm. Swapping that arm with the guard cannot change
the meaning of either field. The current request supplies the positions
of its own leaf and guard. Their exact predicate IDs, directions and
fixed terms must match. A different right predicate can consume the
same left stream. Neither the resulting bindings nor a join count is
stored.

~~~text
Before    [free, guard] → tape A        [guard, free] → tape B
After     [free, guard] ─┐
                          ├→ center + one free ordinal → current projection
          [guard, free] ─┘
~~~

The extra comparison is limited to one guard and one free arm on one
immutable reader. With multiple free arms the payload would require
a permutation. Only a completed scan publishes a record. The private
candidate is abandoned when its payload exceeds one 64 KiB block.
Charges also include the directory, signature and publication workspace.

## Ablation on the two smaller pairs

One embedded release binary, 1,253,567,798 edges, 1 MiB query budget,
128 MiB graph target, warm file caches. Each configuration uses the same
shared-suffix cache and lazy direct leaf reader. The [separate trace](trace.tsv)
records the first pass only. Four rotated [timed passes](small.tsv)
use a fresh process per arm at the beginning, then reuse each reader.

| Arm | Minimum driver size | Arm order | First-pass replays | Retained bytes | Four passes ms |
|---|---:|---|---:|---:|---:|
| both | disabled | — | 0 | 0 | 1,177.927 |
| sparse | 65,536 | exact | 0 | 0 | 1,183.271 |
| low | 8,192 | exact | 0 | 151,466 | 416.982 |
| either | 8,192 | either | 2 | 75,733 | 244.707 |

The lower threshold alone builds duplicate entries. It allows replay
on later passes but missed both opportunities within the first pass.
Allowing either order halved retained bytes and lowered the publication
peak from 219,522 to 143,789 bytes. The maximum tracked query reservation
was 103,008 bytes for all arms. Reader allocations are separate. Process
RSS was about 238–241 MB. No tracked spill occurred.

The 4.81× total-time ratio includes repeated requests and substantial
first-position variation. The first /344 took 222.215 ms in the control
and 56.389 ms with either order. Retain both observations. The follow-up
below provides a better check of reuse across **different** requests.

## Fresh-reader check in both directions

After observing that variation we started two new readers per trial.
Each request appears only once per reader. Repeat twice per direction,
swapping the order of the methods. Times below sum the two trials in ms.
Follower time includes the second request of each pair only. File caches
remain warm.

| Direction | Control total | Either total | Control followers | Either followers |
|---|---:|---:|---:|---:|
| Two columns then three | 460.180 | 260.762 | 234.502 | 58.305 |
| Three columns then two | 459.991 | 315.953 | 195.695 | 43.964 |

Both directions improved, including construction, by 1.76× and 1.46×.
Building first can still cost more. In reverse trial zero /356 took
100.397 ms with recording versus 55.880 ms without. This small selected
experiment is insufficient to estimate high percentiles.

## Dense case and correctness

In [one pass of the dense pair](large.tsv), /147 took 6.946 vs 6.794 s
and /151 took 9.282 vs 9.377 s. The small difference in totals (16.227
vs 16.171 s) gives no evidence of a material benefit. Both remain over
two seconds. An entry for millions of centers cannot fit here. A
separate audit showed zero retained entries for the dense pair query.

The [direct HDT scanner](oracle.cpp) produced 8,523,324 two-column rows.
All three sorted lexical bags agreed. We reused the independent lexical
audits for /151, /354 and /356. Each of the 116 requests across trace,
timed and follow-up panels reproduced its complete ordered ID digest.
No timed materialization of strings or HTTP transfer is included.
Keep admission and relaxed arm ordering opt-in. Before broadening this
policy, measure reuse distances and slot contention in corpus order.

[Metrics](report.txt) · [Reproduction](reproduce.md)
