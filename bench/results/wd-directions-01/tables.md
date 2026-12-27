# WDBench direction controls

Replay lock `799976c7848178173d8e31ad53779499723186735d036c7e604e8ccb90923008`.

37,212 of 37,212 requests attempted. Each sweep has 1,249 isolated V3 references.

## All assignments

| Slot | Scheduled | memory_limit | no_reference | oversized_bytes | oversized_rows | timeout | unsupported_bnode | verified_match |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| meeting-http | 2658 | 754 | 16 | 531 | 116 | 2 | 3 | 1236 |
| forward-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| independent-http | 2658 | 753 | 16 | 531 | 116 | 3 | 3 | 1236 |
| reverse-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| paired-http | 2658 | 753 | 16 | 531 | 116 | 3 | 3 | 1236 |
| heuristic-ids | 2658 | 753 | 16 | 1 | 645 | 4 | 3 | 1236 |
| heuristic-http | 2658 | 753 | 16 | 531 | 116 | 3 | 3 | 1236 |
| paired-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| reverse-http | 2658 | 754 | 16 | 531 | 116 | 2 | 3 | 1236 |
| independent-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| forward-http | 2658 | 753 | 16 | 531 | 116 | 3 | 3 | 1236 |
| meeting-ids | 2658 | 752 | 16 | 1 | 645 | 5 | 3 | 1236 |
| baseline-http | 2658 | 753 | 16 | 530 | 116 | 4 | 3 | 1236 |

## IDS common verified requests

Native clocks use the same 1236 cases across all seven arms. Losses and gains relative to baseline use the entire schedule.

| Slot | p50 ns | p95 ns | p99 ns | Lost | Gained | p95 Δ ns | >1.5× | Zero pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline-ids | 3023184 | 855943043 | 6334872623 | — | — | — | — | — |
| forward-ids | 2953025 | 705685925 | 3992809995 | 0 | 0 | 16810609 | 95 | 0 |
| reverse-ids | 2935738 | 709237884 | 4121085916 | 0 | 0 | 23713333 | 95 | 0 |
| heuristic-ids | 2948364 | 731286366 | 4005897134 | 0 | 0 | 17738505 | 87 | 0 |
| independent-ids | 2957011 | 694629328 | 3903351855 | 0 | 0 | 20306940 | 94 | 0 |
| paired-ids | 2921704 | 695152383 | 3945242062 | 0 | 0 | 19646719 | 103 | 0 |
| meeting-ids | 3065033 | 722878616 | 3895812434 | 0 | 0 | 22994565 | 119 | 0 |

## HTTP common verified requests

Native clocks use the same 1236 cases across all seven arms. Losses and gains relative to baseline use the entire schedule.

| Slot | p50 ns | p95 ns | p99 ns | Lost | Gained | p95 Δ ns | >1.5× | Zero pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| baseline-http | 13770742 | 579305528 | 4451897272 | — | — | — | — | — |
| forward-http | 13188643 | 593512110 | 2907935496 | 0 | 0 | 29375445 | 21 | 0 |
| reverse-http | 14264737 | 581528440 | 2769426063 | 0 | 0 | 25682189 | 37 | 0 |
| heuristic-http | 13858647 | 587740868 | 2900381000 | 0 | 0 | 29478870 | 29 | 0 |
| independent-http | 13905990 | 579328914 | 2736806346 | 0 | 0 | 30856616 | 25 | 0 |
| paired-http | 14093465 | 566308257 | 2888478987 | 0 | 0 | 29898305 | 36 | 0 |
| meeting-http | 13816628 | 588881912 | 3190234667 | 0 | 0 | 35978694 | 35 | 0 |

## Path screens

Each row counts unique cases. Screens overlap. Eligibility comes from the historical observer. The timing campaign has no dispatch traces.

| Screen | Cases | Primary V3 | IDs common | HTTP common | Both common |
| --- | ---: | ---: | ---: | ---: | ---: |
| All | 2658 | 1249 | 1236 | 1236 | 1236 |
| paths | 660 | 414 | 412 | 412 | 412 |
| c2rpqs | 539 | 343 | 334 | 334 | 334 |
| prefix_product | 13 | 12 | 10 | 10 | 10 |
| anchor_product | 8 | 1 | 0 | 0 | 0 |
| reverse_star | 182 | 89 | 89 | 89 | 89 |
| forced_reverse_star | 10 | 0 | 0 | 0 | 0 |
| historical_crj | 10 | 10 | 9 | 9 | 9 |
| diagonal | 12 | 8 | 7 | 7 | 7 |
| dual_bound | 385 | 279 | 272 | 272 | 272 |
| single_bound | 763 | 480 | 475 | 475 | 475 |
| unbound | 63 | 2 | 2 | 2 | 2 |

The difference Δ is right minus baseline for each case. The threshold tests 2 × right > 3 × baseline on integer nanoseconds. One sweep per slot cannot separate policy effects from order, cache or worker restarts.
