# Reciprocal projection improves the storage objective and can worsen reads

Allowing either POS or OSP to borrow native frames of the other
order saves **6,616 to 17,518 additional stored bytes** over the
better one-way optimum on three measured images. Of 69 paired
scenarios, joint placement beats the better one-way choice 35 times
under strict bounded service. In 20 of those cells a request actually
touches projected frames in both roles. The cold-read lower bound
rules out a simultaneous read improvement for any touched strict
placement under the stated access rules.

These are exact **model** results over measured frame sizes.
There is no new on-disk format, reverse reader, query benchmark or
deployment change. [Proofs and diagram](../../../docs/pos-reciprocal.md)
specify the assumptions. [Reproduction](../../vldb/yago_duplex/README.md)
covers the [physical geometry](profile.json.gz), [414 comparisons](summary.csv),
[all selections](scores.json.gz), [initial gaps and later bounds](certificates.csv),
[bound witnesses](certificates.json.gz) and [cold read certificates](calls.json).

## Geometry

The two biased [YAGO subsets](../system-yago-v6/) and generated
[SP²Bench 1M graph](../system-sp2-v1/donors.md) are unchanged from
the [one-way study](../system-yago-v8/). All triplets in both orders
were replayed with every eligible substitution separately against
its native source. Both complete reconstructions matched. Every
chosen mixed placement excludes a descriptor at each required donor.
This proves logical row preservation for the modeled substitutions.
It gives no crash, wire-format or execution-time evidence.

| Graph | POS offers | OSP offers | Conflicts | Paths | Longest path |
|---|---:|---:|---:|---:|---:|
| Compact | 114 | 113 | 181 | 46 | 50 |
| Expanded | 1,074 | 1,072 | 2,016 | 130 | 96 |
| SP²Bench | 1,748 | 1,757 | 3,253 | 252 | 809 |

The YAGO team at Télécom Paris publishes YAGO under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/),
including the adapted YAGO data in this study. Please cite
[Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The [Freiburg benchmark](https://arxiv.org/abs/0806.4627) is synthetic.

## Storage alone

Charge 22 bytes per projected frame, equal directory costs and
zero demand. All methods agree on the mixed optimum's stored
length. Ties can choose different ranks. The following counts are
from the bounded solver with carry. Savings are versus storing
both adaptive orders inline.

| Graph | POS only B | OSP only B | Mixed B | Extra B | POS / OSP chosen |
|---|---:|---:|---:|---:|---:|
| Compact | 61,041 | 60,995 | 67,657 | 6,616 | 91 / 33 |
| Expanded | 642,614 | 641,358 | 656,250 | 13,636 | 891 / 206 |
| SP²Bench | 246,737 | 251,438 | 268,956 | 17,518 | 1,142 / 661 |

The independently selected one-way optima cannot simply be combined.
They conflict at every listed edge under this storage-only control.
A larger or bidirectionally tagged descriptor, new metadata, alignment
or additional validation could erase these modest gains.

## Trading reads for stored bytes

The four shapes use a complete scan, each first-column key, each
two-column key, or a mapped operation pair from the YAGO packets.
Both directions receive separate weights. The [schedule](../../vldb/yago_duplex/README.md#request-schedule)
specifies all 69 cells including the three storage controls. For the
following full scans charge one visit per side and 64 byte-equivalents
per call. Each cell combines one stored byte at unit weight with read
bytes and call charges. A positive gain is better. The table prices
strict projection with carry before primary overflows. Repricing
primary boundaries preserves these three gains.

| Graph | POS only | OSP only | Mixed | Lift | Added read cost | POS / OSP chosen |
|---|---:|---:|---:|---:|---:|---:|
| Compact | 4,679 | 570 | 5,249 | 570 | 3,582 | 20 / 3 |
| Expanded | 4,726 | 134 | 4,753 | 27 | 3,689 | 21 / 1 |
| SP²Bench | 14,704 | 792 | 14,868 | 164 | 26,115 | 841 / 5 |

For a visit per two-column key at this price, the reverse choice
disappears in all three optima. The strict joint gains revert to
4,471, 4,227 and 13,570. For the YAGO packet at the same price,
the solver saves 67,010 and 655,656 stored bytes. Both choices place
**all** projected ranks outside the mapped demand. Neither provides
evidence about faster query execution.

## Service sensitivity

The first column uses each service's own two one-way comparators.
The second counts cells where independently combining those one-way
decisions creates at least one conflict. The last column charges the
same joint selection under strict bounded service, with gains
measured against all inline. All 69 cells are represented per row.

| Service | Joint lifts | Conflicting unions | Losses if served strictly |
|---|---:|---:|---:|
| Separate fetches | 35 | 39 | 0 |
| Strict fresh batches | 35 | 39 | 0 |
| Strict carry | 35 | 39 | 0 |
| Adjacent complete rotation | 44 | 51 | 15 |
| Native-only overreads | 44 | 51 | 16 |
| Raw overreads | 44 | 51 | 16 |

Fresh grouping improves the joint objective over separate reads in
48 cells. Carry adds a gain in another paired comparison on 13 cells.
The hypothetical adjacent rotation wins over strict carry in 54.
For the expanded full scan above it predicts 546,118, but the selected
layout costs **114,555 more than inline** when repriced strictly.
Treating raw access as cheap and then executing only strict
continuations also reverses the sign on all three high-demand
full scans. An optimized layout is only as useful as its reader.

## Two unresolved searches and a complementary certificate

The native-only cut allows overreads through unselected frames. A raw
read can also pass through a shorter descriptor without interpreting
it. The optimal raw score exceeds native-only in nine cells, by at
most 394.2 byte-equivalents. The first search used at most 31
conditional cuts per cell, plus the separate native-only comparator.
Of the 69 cells, 54 closed at the first cut, 10 used three, one used
five, one used seven and three used 31. Initial total was 189.
Two SP²Bench cells remained open.

| SP²Bench shape | POS / OSP weight | Price | Best feasible | Initial upper | Later upper |
|---|---:|---:|---:|---:|---:|
| Full scan | 100 / 1,000 | 64 | 230,718.8 | 230,727.2 | 230,718.8 |
| First-column keys | 100 / 1,000 | 64 | 230,618.6 | 230,627.0 | 230,618.6 |

The second audit charges disputed ranks at native width and credits
the greatest possible benefit of shortening each gap. It closes both
8.4-unit gaps without changing either incumbent. Among 15 disputed
roots this one additional cut proves 13 optima directly. At 1,000
per side and 256 per call the SP²Bench full-scan credit bound remains
176 above the optimum, and the first-column bound remains 374 above.
The latter is 312 worse than the original optimistic root. The
original branch searches already closed those two. The combined
certificates give zero residual gap for all 69 pre-overflow objectives.

## Equal primary and equal total budgets

Every measurement below concerns **one nonempty active selection in
a cold request**. Positive certified differences mean extra read
cost. All quantities are conditional bounds, independent of which
workload weights the optimizer used.

| Graph | Role | Strict minimum payload ratio | Unlimited minimum ratio | Equal primary threshold | Equal workspace lower bound at 64 |
|---|---|---:|---:|---:|---:|
| Compact | POS | 3801/3293 | 15875/14736 | 1232/3 | 350.36 |
| Compact | OSP | 241/183 | 1325/1226 | 370 | 235.15 |
| Expanded | POS | 4835/4139 | 15224/14429 | 3499/9 | 292.38 |
| Expanded | OSP | 103/61 | 46309/44008 | 1489/4 | 295.64 |
| SP²Bench | POS | 1115/858 | 77/81 | Fails at zero | 33.06 |
| SP²Bench | OSP | 251/183 | 8746/8125 | 30176/367 | 145.64 |

With equal 249,802-byte primary caps, the unrestricted short-fragment
bound is strictly positive below each listed price threshold. Blocking
descriptors at both ends of conflicting pairs leaves mandatory donor
widths intact. The threshold is for this sufficient certificate.
Higher prices do not automatically imply a win. For strict service
alone the separate bounded-batch argument covers all prices.

With a shared 256 KiB total read allowance, the grouped primary cap
is 249,802 and native inline is allowed 262,144. An extra inline call
requires at least 12,343 displaced bytes per added group. The
workspace-adjusted bound is positive on both roles and all graphs
throughout $32\le c\le256$, even allowing unrestricted reuse within
one request. It requires the grouped primary reservation.

A constructed SP²Bench POS interval illustrates the limit. Ranks
$[822,1238)$ occupy 249,912 inline bytes. Replacing ranks 1,235
and 1,236 leaves 249,345 primary bytes and requires 539 donor bytes.
The hypothetical adjacent reader can fetch those donors together.
With equal primary caps, two calls become one primary and one donor,
saving 28 payload bytes. With equal total read space inline fits in
one call. At price 64 the projection now **loses 36**. The search
retains all three positive adjacent subpaths, including both 6-byte
variants. These are synthetic requests on measured frame geometry.

## Verification scope

A structural sweep checks 138,699 small permutation and block-width
combinations through eight rows. Independent exhaustive scoring
covers 873 small and 160 shifted cases with 8,151 legal joint
placements. Further tests enumerate every active subset on 120
small layouts, check the fractional threshold and replay 100
restoration schedules. The same graph profiles and all output
artifacts were reconstructed and compared. No query path, ingestion
speed or memory performance can be inferred from these model checks.
