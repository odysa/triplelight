# When fewer candidate probes reduce compressed bytes

## Observation

The resident-edge filter cut cold mandatory read calls from 427 to 91
on the 13 generated OPTIONAL counts. It cut the bytes from 137,261 to
128,456. One changed target order accounts for the entire 8,805-byte
saving. On the 24 registered transfer questions, the same filter cut
calls from 554 to 241. Two reordered triples saved bytes, two posting
pairs cost bytes, and twenty cases tied. After one immediate repeat,
both panels spent more bytes than the cursor.

The [primary registration](packed-payload-protocol.md) and
[transfer registration](packed-payload-transfer.md) preceded all these
measurements. See the [replay guide](packed-payload-replay.md), the
[raw logical and host receipts](../bench/results/vldb-packed-payload)
and the [separate model-only census](packed-payload-census.md).
These observations apply to embedded ID queries on one generated
38,497-triple graph. They offer no time, HTTP or billion-row result.
All controls remain opt-in.

## Measurements

Every pair used a fresh process followed by one immediate repeat in the
same process. Each table entry totals one pass of the indicated panel.
Calls and bytes are physical slot counters for SPO and POS around
`query_with`. They include planning. OS cache contents were uncontrolled.
Every accepted or declined route contributes, including empty answers.
The primary table uses an 11 MiB cache. Except for the cursor, it enables
`TL_PACKED_GUARD=owners`. A span applies the optional clipped selective
target buffer. A partial boundary uses only the thread memo for clipped
blocks. Edges consult the memo and shared cache for both complete and
clipped boundary blocks.

| Primary control | Accepted / 13 | Base probes | Cold B | Calls | Repeat B | Calls |
|---|---:|---:|---:|---:|---:|---:|
| Cursor | 0 | 15,147 | 137,261 | 427 | 0 | 0 |
| Full raw | 3 | 4,390 | 144,711 | 309 | 0 | 0 |
| Full partial | 3 | 4,390 | 137,544 | 309 | 0 | 0 |
| Full edges | 3 | 4,390 | 137,261 | 309 | 0 | 0 |
| Hybrid raw | 8 | 1,761 | 158,666 | 179 | 5,920 | 5 |
| Hybrid span raw | 12 | 93 | 156,371 | 94 | 31,269 | 14 |
| Hybrid span partial | 12 | 93 | 137,363 | 89 | 21,963 | 9 |
| Hybrid span edges | 12 | 93 | 132,984 | 86 | 19,282 | 6 |
| Fence raw | 3 | 4,390 | 144,711 | 309 | 44,329 | 7 |
| Fence span raw | 12 | 93 | 150,149 | 98 | 117,524 | 31 |
| Fence span partial | 12 | 93 | 131,451 | 92 | 98,826 | 25 |
| Fence span edges | 12 | 93 | 128,456 | 91 | 95,831 | 24 |

At 11 MiB, all four hybrid and fence controls without the owners option
took the cursor route on all 13 questions, including controls with
clipped spans. Their costs match the cursor. At 12 MiB the PSO pool
exists. Both policies then matched their 11 MiB owner-enabled raw
controls, with and without span clipping. These nine omitted rows,
including the second cursor, are retained in the summary.

The fence edge arm processed 83,712 mask rows in 329 direct frames per
pass. It fetched 95,831 direct bytes in 24 calls and reused 39 boundary
frames worth 21,693 bytes. Cold discovery added 32,625 bytes in
67 calls. The unmodified OPTIONAL and dictionary slots added 174,401
bytes in 459 cold calls. Thus the all-slot costs were 311,662 B in 886
calls for the cursor and 302,857 B in 550 calls for the fence arm.

| Transfer control at 11 MiB | Accepted / 24 | Base probes | Cold B | Calls | Repeat B | Calls |
|---|---:|---:|---:|---:|---:|---:|
| Cursor | 0 | 45,981 | 192,278 | 554 | 0 | 0 |
| Hybrid span edges | 17 | 601 | 183,200 | 241 | 22,125 | 30 |
| Fence span edges | 17 | 601 | 183,200 | 241 | 96,034 | 45 |

Both compressed arms admitted nine empty intersections, six posting
routes and eleven selective routes among their seventeen admissions.
They declined the other seven. Relative to cursor, each used fewer
cold calls in ten cases, tied thirteen and used more in one. All-slot
cold totals were 330,386 B in 904 calls for cursor and 321,308 B in
591 calls for both compressed arms. The direct byte counts differ by
173 B even though mandatory totals agree.

## Where the bytes changed

The following list includes every cold nonzero mandatory byte change
for the two span and edge controls. Signed differences use the matched
cursor baseline, with zero-based registration indices.

| Panel | Index | Mandatory restrictions in input order | Policy | Δ bytes | Δ calls |
|---|---:|---|---|---:|---:|
| Primary | 2 | all, minimum | Hybrid | +4,528 | −14 |
| Primary | 9 | rare, all, odd | Both | −8,805 | −45 |
| Transfer | 6 | last, odd | Both | +4,095 | −1 |
| Transfer | 7 | last, near | Both | +443 | +1 |
| Transfer | 9 | reverse, all, near | Both | −4,811 | −24 |
| Transfer | 22 | edge, rare, odd | Both | −8,805 | −45 |

Dense target or complete posting construction wastes work when a scalar
lookup would skip target interiors. In particular, transfer 7 eliminates
1,025 scalar probes while increasing **both** bytes and calls. The
savings occur on triples where a smaller target can eliminate candidates
before another larger target. In the [matched-order counterfactual](packed-payload-census.md)
all 615 selective triples have the same predicted cold bytes as an
equally ordered scalar implementation. The independent advantage of
grouping there is fewer calls. The counterfactual is a calculation over
the physical layout. No equally ordered scalar execution was measured.

## A cost for repeated execution

The cursor's ordinary cache served every immediate repeat without a file
read. Hybrid and fence paid extra on four and eleven primary questions,
respectively, and on eight and fifteen transfer questions. Consider a
lifecycle with one fresh question and at most one immediate repeat.
Let the repeat probability be $p$, equal for each question in a panel.
If the cold saving is $S$ bytes and the repeat premium is $W$, the
expected saving across that panel is $S-pW$.

| Panel | Policy | S | W | Break-even p | Excess B at p = 1 |
|---|---|---:|---:|---:|---:|
| Primary | Hybrid | 4,277 | 19,282 | 22.18% | 15,005 |
| Primary | Fence | 8,805 | 95,831 | 9.19% | 87,026 |
| Transfer | Hybrid | 9,078 | 22,125 | 41.03% | 13,047 |
| Transfer | Fence | 9,078 | 96,034 | 9.45% | 86,956 |

This sensitivity calculation assumes the measured cache lifecycle.
Here $p$ is the chance of one repeat after a fresh question. It is
different from the fraction of warm queries. The signs change under
other question weights, intervening accesses or cache eviction. The
table supplies no generally valid admission threshold.

## Verification, counterexamples and limits

All 546 primary and 144 transfer requests returned the exact typed
integer COUNT from the independent generated-domain oracle. There were
254 and 68 packed admissions respectively, including 48 and 36 empty
intersections. Every reservation and callback balance replayed.
The summed live shared credits observed at 176,286 primary and 53,436
transfer root callbacks were 2,012,564,352 and 415,915,792 byte-observations.
Repeated observations of a held charge contribute repeatedly. Neither
number measures allocation traffic. There was no query spill.

The deliberately tight `last,edge,all` triple received 97,452 B and
held it through emission. The 98,304 B POS pool paid a 776 B directory,
leaving 76 B after the reservation. A directory of 852 B would fit
exactly and 853 B would force refusal under the same owner and borrowing
conditions. The largest transfer envelope was 99,972 B, including three
pool directories and up to 192 B of separately reported query reservations.
This envelope excludes the ordinary cache, stack and allocator overhead.
The margin depends on the physical layout, binary and ABI.

Every forecast for routes, admissions, base probes, frames and requested
bytes held. Two POS call forecasts failed. On primary question 6,
`near,all`, fence span partial used 7 calls cold and 3 warm. The
predicted counts were 6 and 2. The source reused two clipped frames.
The target still read all 33 frames. An early trailing memo hint can
split the target into a 32-frame request and a one-frame fallback if
nested callback work displaces the memo before its second lookup.
This is consistent with the extra call in each observation. The
aggregate traces cannot distinguish such a retry from a partial file
read. The original forecasts and both errors remain in the replay.

The serial worker ran on a shared Apple arm64 Darwin host. All 690
process-meter endpoint pairs were observed. The largest sampled RSS
was 5,816,320 B. No disk bytes or page-ins were reported by this meter.
CPU deltas include tracing and the worker's pipe exchange. On transfer
the cold sums were 31,665,456 ns for cursor, 42,134,666 ns for hybrid
and 41,471,879 ns for fence. These diagnostics are higher on both
compressed arms. The evidence does not establish lower CPU, latency or
memory footprint.

## Source and replay pins

* Worker `d6920b4dbf7aa929c262112a81eac01c50e86b69`, instrumented revision.
* Fixture `cf750de224ce0d6e8a247a8ba2ee5eea54ba96da` and loader `6970eab1b94a4c56be38da709698a2d6f0930c3f`.
* Capture and original replay `1d1a261ddd4207e3ead9a07e08d59c0401915f5b`. The same scripts are included with these receipts.
* The [receipt tests](../bench/vldb/packed_study/test_role_payload_receipts.py) pin all four archives, both binary hashes and both replay digests.
* Primary replay including host `86df701902fceb6411ae7b7a5a83e82ee91ffb05755b9e013a296a8e9f5d76b2`.
* Transfer replay including host `c7c535430b177ac19a7ff1b64e7cd42080281a69b06c66ab33518ce0fd686c52`.
