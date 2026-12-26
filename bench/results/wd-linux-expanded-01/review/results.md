# WDBench expanded policy comparison

The four ordered runs cover 2,658 scheduled IDs each and 10,632 assignments in total. The isolated V3 reference covers 1,249 IDs and leaves 1,409 ungraded. The four runs share 1,239 verified IDs.

**IDs.** P completed 1,255 typed answers and X completed 1,262. V3 matches went from 1,239 to 1,246, with 7 gains and 0 losses. On 1,239 shared V3 matches the median paired native change was -5,021 ns (X minus P). X took over 1.5 times as long as P on 144 of those cases.

**HTTP.** P completed 1,255 typed answers and X completed 1,262. V3 matches went from 1,239 to 1,246, with 7 gains and 0 losses. On 1,239 shared V3 matches the median paired native change was -30,457 ns (X minus P). X took over 1.5 times as long as P on 60 of those cases.

The order was P-ids, X-ids, X-http, P-http. P requested paid pivots, anchor product, automatic SIP, frontier handoff and meeting CRJ. X added bit support and bridge, component closure, bound selection, both path factors and the star guard alone. Both ran the same worker per interface. Timing mode records requests without proof traces.

The query budget was 1 GiB with a 6 GiB cache and 12 GiB worker limit. Each request had 60 seconds plus 2 seconds of grace and output caps of 100,000 rows and 32 MiB. The cold indicator describes the start of the sweep. Later requests can reuse cached pages. A single ordered block cannot separate order, run variance or individual option effects.

## Outcomes

Typed completions include matches, mismatches and complete bags without a primary reference. A row count alone earns no typed credit. A failed attempt produced no complete typed bag. Memory and output limits describe this protocol. They provide no direct measure of language support.

| Run | Assigned | Attempted | Unattempted | Typed | V3 match | Failed attempts | Cold start | Peak worker bytes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P-ids | 2658 | 2658 | 0 | 1255 | 1239 | 1403 | Yes | 12884901888 |
| X-ids | 2658 | 2658 | 0 | 1262 | 1246 | 1396 | Yes | 12884901888 |
| X-http | 2658 | 2658 | 0 | 1262 | 1246 | 1396 | Yes | 10941255680 |
| P-http | 2658 | 2658 | 0 | 1255 | 1239 | 1403 | Yes | 10743926784 |

| Raw disposition | P-ids | X-ids | X-http | P-http |
| --- | --- | --- | --- | --- |
| client_timeout | 0 | 0 | 0 | 0 |
| invalid_answer | 0 | 0 | 0 | 0 |
| memory_limit | 747 | 739 | 739 | 748 |
| mismatch | 0 | 0 | 0 | 0 |
| no_reference | 16 | 16 | 16 | 16 |
| oversized_bytes | 1 | 1 | 535 | 533 |
| oversized_rows | 647 | 650 | 116 | 116 |
| timeout | 5 | 3 | 3 | 3 |
| transport_error | 0 | 0 | 0 | 0 |
| unattempted | 0 | 0 | 0 | 0 |
| unsupported | 0 | 0 | 0 | 0 |
| unsupported_bnode | 3 | 3 | 3 | 3 |
| verified_match | 1239 | 1246 | 1246 | 1239 |
| worker_oom | 0 | 0 | 0 | 0 |

Across all six pairs, 0 distinct IDs had different typed answers and 0 had count disputes. Primary audit flags total 0.

## Changes on the same case IDs

A gain appears only under X and a loss only under P. Net is gains minus losses. Both, gained, lost and neither partition the scheduled IDs in each row.

| Interface | Criterion | Both | Gained | Lost | Net | Neither |
| --- | --- | --- | --- | --- | --- | --- |
| IDs | Typed completion | 1255 | 7 | 0 | +7 | 1396 |
| IDs | V3 match | 1239 | 7 | 0 | +7 | 1412 |
| HTTP | Typed completion | 1255 | 7 | 0 | +7 | 1396 |
| HTTP | V3 match | 1239 | 7 | 0 | +7 | 1412 |

The following rows show every changed disposition, including changes between refusal reasons.

| P outcome | X outcome | IDs | HTTP |
| --- | --- | --- | --- |
| memory_limit | oversized_bytes | 0 | 2 |
| memory_limit | oversized_rows | 2 | 0 |
| memory_limit | timeout | 0 | 1 |
| memory_limit | verified_match | 7 | 7 |
| timeout | memory_limit | 1 | 1 |
| timeout | oversized_rows | 1 | 0 |

IDs gained V3 matches on multiple_bgps/171, c2rpqs/273, paths/201, c2rpqs/6, c2rpqs/217, c2rpqs/464 and 1 more.

HTTP gained V3 matches on multiple_bgps/171, c2rpqs/273, paths/201, c2rpqs/6, c2rpqs/217, c2rpqs/464 and 1 more.

## Matched latency

Each figure is an integer number of nanoseconds. Each pair uses the same IDs with matching primary answers in both arms on that interface. The four-way view restricts both interfaces to the same verified IDs. The native IDs clock ends before serialization. HTTP includes transfer. Request wall time is a separate measurement. No clocks are added together.

For each signed difference, subtract P from X on that ID before taking the nearest rank at p50, p95 or p99. A positive difference means X took longer. Timeouts, output caps, memory refusals and other missing verified answers have no imputed latency.

| Interface | Support and clock | N | Series | p50 | p95 | p99 | Sum |
| --- | --- | --- | --- | --- | --- | --- | --- |
| IDs | Pair native | 1239 | P | 2807544 | 769193055 | 3900339242 | 361911677820 |
| IDs | Pair native | 1239 | X | 3036662 | 690960646 | 4003373088 | 323733797251 |
| IDs | Pair native | 1239 | X − P | -5021 | 37144165 | 532723475 | -38177880569 |
| IDs | Pair wall | 1239 | P | 26615081 | 951347786 | 3937700727 | 454758283752 |
| IDs | Pair wall | 1239 | X | 27672353 | 847836268 | 4078974652 | 415903268369 |
| IDs | Pair wall | 1239 | X − P | 911 | 65725367 | 532818743 | -38855015383 |
| IDs | Four-way native | 1239 | P | 2807544 | 769193055 | 3900339242 | 361911677820 |
| IDs | Four-way native | 1239 | X | 3036662 | 690960646 | 4003373088 | 323733797251 |
| IDs | Four-way native | 1239 | X − P | -5021 | 37144165 | 532723475 | -38177880569 |
| HTTP | Pair native | 1239 | P | 13899933 | 629991388 | 3342656602 | 333706802983 |
| HTTP | Pair native | 1239 | X | 15481042 | 573512241 | 3634903333 | 301016652100 |
| HTTP | Pair native | 1239 | X − P | -30457 | 31957319 | 444513910 | -32690150883 |
| HTTP | Pair wall | 1239 | P | 14028315 | 630116653 | 3342792898 | 333850512941 |
| HTTP | Pair wall | 1239 | X | 15561023 | 573659948 | 3635075396 | 301160108987 |
| HTTP | Pair wall | 1239 | X − P | -27652 | 31957892 | 444524859 | -32690403954 |
| HTTP | Four-way native | 1239 | P | 13899933 | 629991388 | 3342656602 | 333706802983 |
| HTTP | Four-way native | 1239 | X | 15481042 | 573512241 | 3634903333 | 301016652100 |
| HTTP | Four-way native | 1239 | X − P | -30457 | 31957319 | 444513910 | -32690150883 |

| Interface | Support and clock | N | X faster | Ties | X slower | X > 1.5 × P |
| --- | --- | --- | --- | --- | --- | --- |
| IDs | Pair native | 1239 | 636 | 0 | 603 | 144 |
| IDs | Pair wall | 1239 | 619 | 0 | 620 | 104 |
| IDs | Four-way native | 1239 | 636 | 0 | 603 | 144 |
| HTTP | Pair native | 1239 | 642 | 0 | 597 | 60 |
| HTTP | Pair wall | 1239 | 638 | 0 | 601 | 59 |
| HTTP | Four-way native | 1239 | 642 | 0 | 597 | 60 |

### Sensitivity to the slowest pairs

For this diagnostic only, remove the slowest 1% of paired matches, rounded up. Rank pairs by their larger native latency, breaking ties by ID. The last two columns give the range of total changes when omitting just one pair from the original sample.

| Interface | Omitted | Kept | Kept X − P (ns) | Min (ns) | Max (ns) |
| --- | --- | --- | --- | --- | --- |
| IDs | 13 | 1226 | -869538970 | -40420305639 | -16478602308 |
| HTTP | 13 | 1226 | -335464117 | -34860842011 | -10880343888 |

### Largest additional native latencies

Up to five positive delays per interface appear below, ranked by signed delay with public ID as the tie breaker. Each is one paired observation. The JSON includes the other two views.

| Interface | Public ID | Answer rows | P (ns) | X (ns) | X − P (ns) |
| --- | --- | --- | --- | --- | --- |
| IDs | c2rpqs/286 | 296 | 3249238679 | 5491663749 | 2242425070 |
| IDs | c2rpqs/287 | 412 | 3248596200 | 5348552005 | 2099955805 |
| IDs | paths/216 | 149 | 53101366409 | 54845273973 | 1743907564 |
| IDs | c2rpqs/214 | 39 | 2764532558 | 3855616342 | 1091083784 |
| IDs | c2rpqs/233 | 14 | 1197816051 | 2245628313 | 1047812262 |
| HTTP | c2rpqs/286 | 296 | 2580616039 | 4751307167 | 2170691128 |
| HTTP | c2rpqs/287 | 412 | 2526719206 | 4436849320 | 1910130114 |
| HTTP | c2rpqs/214 | 39 | 2390629549 | 3837791676 | 1447162127 |
| HTTP | c2rpqs/533 | 39 | 7515368 | 869305674 | 861790306 |
| HTTP | c2rpqs/470 | 28 | 297371692 | 1068308850 | 770937158 |

## W4 outcomes on the W5 diagnostic IDs

These 11 cases were selected after stock IDs memory refusals. Each is already included in the full denominator above. W5 traced proof activity under other configurations. W4 gives outcomes only and cannot establish which proof ran.

| Public ID | P-ids | X-ids | X-http | P-http |
| --- | --- | --- | --- | --- |
| multiple_bgps/171 | memory_limit | verified_match | verified_match | memory_limit |
| c2rpqs/273 | memory_limit | verified_match | verified_match | memory_limit |
| paths/201 | memory_limit | verified_match | verified_match | memory_limit |
| multiple_bgps/139 | memory_limit | memory_limit | memory_limit | memory_limit |
| c2rpqs/6 | memory_limit | verified_match | verified_match | memory_limit |
| c2rpqs/462 | verified_match | verified_match | verified_match | verified_match |
| c2rpqs/217 | memory_limit | verified_match | verified_match | memory_limit |
| paths/128 | verified_match | verified_match | verified_match | verified_match |
| c2rpqs/464 | memory_limit | verified_match | verified_match | memory_limit |
| c2rpqs/176 | verified_match | verified_match | verified_match | verified_match |
| c2rpqs/152 | memory_limit | verified_match | verified_match | memory_limit |

## Supplemental HDT checks

These later commitments cannot change the V3 denominator, labels or timing cohorts. The oversized oracle at c2rpqs/469 is excluded. The audit flagged 0 run and group combinations.

| Run | Group | Selected | Attempted | Unattempted | Typed | Agreed | Disagreements | Count disputes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P-ids | pairs | 2 | 2 | 0 | 2 | 2 | 0 | 0 |
| P-ids | witness | 14 | 14 | 0 | 14 | 14 | 0 | 0 |
| X-ids | pairs | 2 | 2 | 0 | 2 | 2 | 0 | 0 |
| X-ids | witness | 14 | 14 | 0 | 14 | 14 | 0 | 0 |
| X-http | pairs | 2 | 2 | 0 | 2 | 2 | 0 | 0 |
| X-http | witness | 14 | 14 | 0 | 14 | 14 | 0 | 0 |
| P-http | pairs | 2 | 2 | 0 | 2 | 2 | 0 | 0 |
| P-http | witness | 14 | 14 | 0 | 14 | 14 | 0 | 0 |

[The machine-readable summary](summary.json) includes every gain and loss, transitions across all six pairs, refusal counts by reference availability and timeout bounds. When the audit permits timing, it also lists all IDs over the 1.5× threshold.

Source roster SHA-256 2b2d424935a607008f7fc2326065ab51841d16f385f1e0c6059b7b3a779cd004

Worker revision 83eafe4243f60b9a3620b5d4ee3261bd68a6db89
