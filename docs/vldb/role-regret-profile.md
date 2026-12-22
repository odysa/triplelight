# Arrival frequencies and the cost of protecting dynamic search

This is a **forecast** over previously registered inputs. It uses
[the raw observer](role_regret_calls.py) and the byte-exact [Safe
table](role-regret.md#reconstructing-safe). The Clipped contract
comes from revision `c064d93759eee6afca801d9645ad3b6d979e4704`.
The observer reads no Clipped or Safe worker results. Its shapes
are derived from actual invocations on the original 46 inputs.
These are development cases. The timing and peak resident memory
of either worker are outside this experiment.

```text
before    frozen tapes -> Dynamic and Finger totals
after     same tapes -> compressed call frequencies -> paired comparison totals
                       immutable Safe schedule ------> node and root fetches
```

## Two ways to weight a comparison bound

For every leader arrival, charge one comparison per access to an
owner key. Dynamic uses the whole unseen span. Finger uses the
current list's surviving suffix. Clipped tests Finger's boundaries
and removes out-of-span probes from the Dynamic interior. Safe
uses the published subtree table when at least three candidates
remain and Finger otherwise. The pointwise minimum of Dynamic
and Finger is a reference value. A new tree may beat it.

The [shape census](role-regret.md#finite-cross-check) counts each
possible span pair once. Here each **invocation** counts once.
Wide hash fallbacks have no such invocations. Neither the answer
multiplicity nor the weight of a demand replicates a paid
traversal. Each input has two path operators, four schedules and
six projections. The independent observer reuses the Marks tape
for Stream because the two expose identical logical positions.
The summary charges both. There are 26 ordinary inputs and 20
additional ones. Sixteen of the 960 additional requests fall
back to the wide map.

| Input and schedule | Invocations | Dynamic | Finger | Clipped | Safe | Pointwise minimum |
|---|---:|---:|---:|---:|---:|---:|
| Ordinary forward | 63,664,180 | 231,603,306 | 64,754,018 | 63,869,572 | 65,459,138 | 64,745,506 |
| Ordinary reverse | 635,162,772 | 2,134,897,674 | 561,946,970 | 559,880,718 | 643,061,352 | 561,911,938 |
| Ordinary paired | 66,146,502 | 285,177,870 | 82,733,558 | 80,722,672 | 88,730,946 | 82,715,496 |
| Ordinary meeting | 14,237,378 | 80,684,352 | 22,820,190 | 21,950,766 | 24,374,944 | 22,816,998 |
| Ordinary total | 779,210,832 | 2,732,363,202 | 732,254,736 | 726,423,728 | 821,626,380 | 732,189,938 |
| Additional total | 8,505,894 | 9,713,520 | 6,156,084 | 6,156,084 | 6,156,084 | 6,156,084 |

On ordinary inputs Safe improves on Clipped for 521,026
invocations, ties on 682,848,548 and loses on 95,841,258.
Aggregated by request that becomes 424 fewer, 104 tied and
720 more. Forward shows why both units matter. Safe improves
236 of its 312 requests, yet the sum rises by 1,589,566.
The largest request-independent additive loss to Finger on
the observed invocations is three for Clipped and one for
Safe. The corresponding analytic maxima through width 128
are six and two. The additional requests tie one by one.

The ordinary Safe tree also reads 332,100,076 two-byte roots
and 524,475,806 five-byte nodes, totaling 3,286,579,182 logical
bytes from one 88,977-byte table. Additional inputs require
42,521,000 logical bytes. This prices the exact fields read
by a straightforward table decoder. It excludes iteration
overhead and makes no prediction of cache lines or elapsed time.
The same roster setup applies to all schedules. Clipped's
pruned interior probes contribute 72,929,796 of its ordinary
comparisons. Its remaining boundary charge equals Finger's.

## Reproduction and distinct controls

The [observer](role_regret_calls.rs) records one six-integer
tuple per distinct call shape on each old job. The fields hold

1. the full physical span $n$ and the surviving physical span $m$,
2. a position $y$, with physical rank $i$ at $2i+1$ and gap
   positions on even indices,
3. the observed Dynamic and Finger comparison counts,
4. the number of arrivals in that bucket.

For at most two surviving keys it stores $n=0$, $m$ equal to
the number of candidates and $y=0$. Otherwise the position
determines Finger's and Clipped's costs, even if the exact key
was already known. The old lower gap can contain many covered
keys. Preserve the original Dynamic price there. The profile
checks every other Dynamic price by its rank. Every old cursor
and comparison line must agree byte for byte before the
histogram is accepted.

The [profile](role_regret_profile.py) reads the actual Safe
bytes. It verifies both pointwise ceilings, the two original
comparison totals and the number of leader probes on each job.
The [report](../../bench/results/role-prefix-panels/regret-profile.json)
includes a concrete maximum-loss case per direction and family.
Each witness gives the signed difference, case, projection,
schedule, star flag and the first five bucket fields. The
[frequency archive](../../bench/results/role-prefix-panels/regret-calls.json.gz)
contains only the shapes, counts and source pins.

```sh
python3 -B -m unittest docs.vldb.test_role_regret_profile
python3 -B -m docs.vldb.role_regret_profile | cmp - bench/results/role-prefix-panels/regret-profile.json
python3 -B -m docs.vldb.role_regret_calls "$INPUTS" >regret-calls.json
gzip -dc bench/results/role-prefix-panels/regret-calls.json.gz | cmp - regret-calls.json
```

The first two checks use only released files. The last two also
need the frozen raw input directories from the
[ordered search study](role-threshold.md). The decompressed
frequency SHA-256 is
`56af0952dcb14580acf7a306fb4ecd7b9be595868ec1ed7cc9e48368d3e2b0f0`.
No packed table or native executable is required in the repository.
