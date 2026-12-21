# Suspending one unresolved row in a reachability column

All captures come from `f894bd7a21d6c33810a32afcbbc031cb77f84fec`.

| Archive | SHA-256 |
| --- | --- |
| units.json.gz | c3c7b27de3055332dfcbd7000de7154d0a183361aa96cb4fd111b968746ec09b |
| weighted.json.gz | ab852c2d9f3bbc2f20a3281d173bd9d0945df9a64a1a4f412b9f9f16ac762d6c |
| classes.json.gz | 7556d0650ea95d10f17d7ee2da11e1707b3237c013fb4826bc516f9473b9fb27 |
| degree-64.json.gz | d4d3263e74b9c00304a8a2ce15c5cbb4f4c9ffdb722fcacc8e24968bd708d349 |
| degree-128.json.gz | 2229bcab21a482c3b5c5f72e6f9fc896c204474f096bf0e403fc8edaaa50b810 |
| repeat-64.json.gz | 2d948388ef5e4080f50e4c3903d82cd9234ba64da0e170a37e8332451ffa114b |

## Full deterministic controls

Independent replay passed 304 complete runs and 56 interrupted ones.
The ordinary hash directory is shown below. Charge is the peak path reservation in
bytes. Live counts reverse discoveries in tapes still needed by the logical model.
Future and Replaced refer to prepaid cells. Due means a suspended obligation.
Resumed counts visits when due. Negative is a subset of those. Skipped means
the exhausted forward row supplied the exact subtotal before that column was due.

| Family | n | Sweep | Plan | Count | OPT | Events | Visits | Charge | Live | Future | Replaced | Due | Resumed | Negative | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| missing | 7 | row | mixed | 216 | 32 | 46 | 43 | 6392 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 7 | row | park | 216 | 32 | 46 | 8 | 6504 | 21 | 35 | 0 | 7 | 1 | 1 | 6 |
| missing | 7 | column | mixed | 216 | 32 | 46 | 43 | 6224 | 20 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 7 | column | park | 216 | 32 | 46 | 43 | 6336 | 20 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | row | mixed | 234 | 32 | 46 | 49 | 6392 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | row | park | 234 | 32 | 46 | 14 | 6504 | 21 | 35 | 0 | 7 | 7 | 0 | 0 |
| deep | 7 | column | mixed | 234 | 32 | 46 | 49 | 6224 | 22 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 7 | column | park | 234 | 32 | 46 | 49 | 6336 | 22 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | row | mixed | 216 | 31 | 46 | 36 | 6448 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | row | park | 216 | 31 | 46 | 8 | 6560 | 21 | 35 | 0 | 7 | 1 | 1 | 6 |
| alias | 7 | column | mixed | 216 | 31 | 46 | 36 | 6224 | 19 | 1 | 0 | 0 | 0 | 0 | 0 |
| alias | 7 | column | park | 216 | 31 | 46 | 36 | 6336 | 19 | 2 | 0 | 2 | 2 | 0 | 0 |
| alias-deep | 7 | row | mixed | 234 | 31 | 46 | 42 | 6448 | 21 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 7 | row | park | 234 | 31 | 46 | 14 | 6560 | 21 | 35 | 0 | 7 | 7 | 0 | 0 |
| alias-deep | 7 | column | mixed | 234 | 31 | 46 | 42 | 6224 | 21 | 1 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 7 | column | park | 234 | 31 | 46 | 42 | 6336 | 21 | 2 | 0 | 2 | 2 | 0 | 0 |
| missing | 127 | row | mixed | 95256 | 512 | 766 | 16003 | 55352 | 381 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 127 | row | park | 95256 | 512 | 766 | 128 | 57384 | 381 | 15875 | 0 | 127 | 1 | 1 | 126 |
| missing | 127 | column | mixed | 95256 | 512 | 766 | 16003 | 50384 | 380 | 0 | 0 | 0 | 0 | 0 | 0 |
| missing | 127 | column | park | 95256 | 512 | 766 | 16003 | 52416 | 380 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | row | mixed | 95634 | 512 | 766 | 16129 | 55352 | 381 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | row | park | 95634 | 512 | 766 | 254 | 57384 | 381 | 15875 | 0 | 127 | 127 | 0 | 0 |
| deep | 127 | column | mixed | 95634 | 512 | 766 | 16129 | 50384 | 382 | 0 | 0 | 0 | 0 | 0 | 0 |
| deep | 127 | column | park | 95634 | 512 | 766 | 16129 | 52416 | 382 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | row | mixed | 95256 | 511 | 766 | 15876 | 55408 | 381 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | row | park | 95256 | 511 | 766 | 128 | 57440 | 381 | 15875 | 0 | 127 | 1 | 1 | 126 |
| alias | 127 | column | mixed | 95256 | 511 | 766 | 15876 | 50384 | 379 | 1 | 0 | 0 | 0 | 0 | 0 |
| alias | 127 | column | park | 95256 | 511 | 766 | 15876 | 52416 | 379 | 2 | 0 | 2 | 2 | 0 | 0 |
| alias-deep | 127 | row | mixed | 95634 | 511 | 766 | 16002 | 55408 | 381 | 0 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 127 | row | park | 95634 | 511 | 766 | 254 | 57440 | 381 | 15875 | 0 | 127 | 127 | 0 | 0 |
| alias-deep | 127 | column | mixed | 95634 | 511 | 766 | 16002 | 50384 | 381 | 1 | 0 | 0 | 0 | 0 | 0 |
| alias-deep | 127 | column | park | 95634 | 511 | 766 | 16002 | 52416 | 381 | 2 | 0 | 2 | 2 | 0 | 0 |
| braid | 12 | row | mixed | 792 | 80 | 128 | 111 | 9944 | 50 | 33 | 0 | 0 | 0 | 0 | 0 |
| braid | 12 | row | park | 792 | 80 | 128 | 51 | 10136 | 50 | 93 | 0 | 6 | 6 | 0 | 0 |
| braid | 12 | column | mixed | 792 | 80 | 128 | 144 | 8596 | 62 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 12 | column | park | 792 | 80 | 128 | 144 | 8788 | 62 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | row | mixed | 86400 | 728 | 1208 | 10830 | 75512 | 455 | 3570 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | row | park | 86400 | 728 | 1208 | 3750 | 77432 | 455 | 10650 | 0 | 60 | 60 | 0 | 0 |
| braid | 120 | column | mixed | 86400 | 728 | 1208 | 14400 | 63412 | 602 | 0 | 0 | 0 | 0 | 0 | 0 |
| braid | 120 | column | park | 86400 | 728 | 1208 | 14400 | 65332 | 602 | 0 | 0 | 0 | 0 | 0 | 0 |
| cross | 8 | row | mixed | 297 | 44 | 68 | 31 | 6996 | 19 | 28 | 4 | 0 | 0 | 0 | 0 |
| cross | 8 | row | park | 297 | 44 | 68 | 9 | 7124 | 19 | 52 | 4 | 4 | 1 | 1 | 3 |
| cross | 8 | column | mixed | 297 | 44 | 68 | 55 | 6648 | 23 | 4 | 0 | 0 | 0 | 0 | 0 |
| cross | 8 | column | park | 297 | 44 | 68 | 55 | 6776 | 23 | 4 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | row | mixed | 315 | 38 | 56 | 34 | 6996 | 18 | 28 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | row | park | 315 | 38 | 56 | 12 | 7124 | 18 | 52 | 0 | 4 | 4 | 0 | 0 |
| cross-deep | 8 | column | mixed | 315 | 38 | 56 | 58 | 6488 | 23 | 2 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 8 | column | park | 315 | 38 | 56 | 58 | 6616 | 23 | 2 | 0 | 1 | 1 | 0 | 0 |
| cross | 120 | row | mixed | 85860 | 604 | 964 | 7171 | 54036 | 299 | 7140 | 60 | 0 | 0 | 0 | 0 |
| cross | 120 | row | park | 85860 | 604 | 964 | 121 | 55956 | 299 | 14220 | 60 | 60 | 1 | 1 | 59 |
| cross | 120 | column | mixed | 85860 | 604 | 964 | 14251 | 51960 | 359 | 60 | 0 | 0 | 0 | 0 | 0 |
| cross | 120 | column | park | 85860 | 604 | 964 | 14251 | 53880 | 359 | 60 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | row | mixed | 86400 | 514 | 784 | 7230 | 54036 | 242 | 7140 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | row | park | 86400 | 514 | 784 | 180 | 55956 | 242 | 14220 | 0 | 60 | 60 | 0 | 0 |
| cross-deep | 120 | column | mixed | 86400 | 514 | 784 | 14310 | 50168 | 387 | 2 | 0 | 0 | 0 | 0 | 0 |
| cross-deep | 120 | column | park | 86400 | 514 | 784 | 14310 | 52088 | 387 | 2 | 0 | 1 | 1 | 0 | 0 |
| expire | 4 | row | mixed | 4 | 11 | 16 | 3 | 4624 | 3 | 1 | 0 | 0 | 0 | 0 | 0 |
| expire | 4 | row | park | 4 | 11 | 16 | 3 | 4624 | 3 | 1 | 0 | 1 | 1 | 1 | 0 |
| expire | 4 | column | mixed | 4 | 11 | 16 | 3 | 4680 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| expire | 4 | column | park | 4 | 11 | 16 | 3 | 4680 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | row | mixed | 7 | 11 | 14 | 2 | 4624 | 4 | 2 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | row | park | 7 | 11 | 14 | 2 | 4624 | 4 | 2 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | column | mixed | 7 | 11 | 14 | 4 | 4680 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |
| release | 4 | column | park | 7 | 11 | 14 | 4 | 4680 | 4 | 0 | 0 | 0 | 0 | 0 | 0 |

## Weighted SPARQL

Tiny counts prior reference fixtures and Events sums those payments.
Shared counts the extra four-bucket controls. Due sums their obligations.

| Plan | Tiny | Events | Shared | Due |
| --- | --- | --- | --- | --- |
| contact-mixed | 28 | 316 | 4 | 0 |
| contact-park | 28 | 316 | 4 | 16 |

| Plan | Case | Count | Events | Visits | Charge | Future | Replaced |
| --- | --- | --- | --- | --- | --- | --- | --- |
| contact-mixed | cross | 297 | 68 | 31 | 18516 | 28 | 4 |
| contact-mixed | cross | 297 | 68 | 31 | 18516 | 28 | 4 |
| contact-mixed | cross-deep | 315 | 56 | 34 | 13396 | 28 | 0 |
| contact-mixed | cross-deep | 315 | 56 | 34 | 13396 | 28 | 0 |
| contact-park | cross | 297 | 68 | 9 | 17876 | 52 | 4 |
| contact-park | cross | 297 | 68 | 9 | 17876 | 52 | 4 |
| contact-park | cross-deep | 315 | 56 | 12 | 11796 | 52 | 0 |
| contact-park | cross-deep | 315 | 56 | 12 | 11796 | 52 | 0 |

## Compact YAGO

Every attempt on both APIs contributes to the following denominators.
A success requires the reference integer and datatype.
R64 reverses the policy order. Successful degree calls reproduce all 128 MiB dispatch fields except clocks.

| Scope | Plan | OK | Invocations | Memory | Timeouts |
| --- | --- | --- | --- | --- | --- |
| classes | contact-mixed | 728 | 736 | 8 | 0 |
| classes | contact-park | 728 | 736 | 8 | 0 |
| 64 | contact-mixed | 64 | 64 | 0 | 0 |
| 64 | contact-park | 59 | 64 | 0 | 5 |
| 128 | contact-mixed | 64 | 64 | 0 | 0 |
| 128 | contact-park | 64 | 64 | 0 | 0 |
| R64 | contact-mixed | 64 | 64 | 0 | 0 |
| R64 | contact-park | 64 | 64 | 0 | 0 |

### Matched active labels

Take the first embedded attempt only. Mixed and Park count explicit visits.
Fewer counts labels where Park saved visits. Higher and Lower count changes
in the peak charge. Tentative, Released and Expired track unresolved cells
before suspension. A tentative candidate may never become due.

| Scope | Sweep | Matched | Events | Mixed | Park | Fewer | Higher | Lower | Tentative | Released | Expired | Due | Resumed | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | row | 81 | 453686 | 31074 | 30223 | 22 | 57 | 0 | 701 | 18 | 27 | 34 | 34 | 0 |
| classes | column | 81 | 453686 | 31093 | 30177 | 23 | 58 | 0 | 706 | 21 | 9 | 39 | 39 | 0 |
| 64 | row | 8 | 19466634 | 608330 | 608325 | 2 | 5 | 0 | 35280 | 15 | 0 | 2 | 2 | 0 |
| 64 | column | 8 | 19466634 | 604624 | 604623 | 1 | 5 | 0 | 64784 | 8 | 0 | 1 | 1 | 0 |
| 128 | row | 8 | 19466634 | 608330 | 608325 | 2 | 5 | 0 | 35280 | 15 | 0 | 2 | 2 | 0 |
| 128 | column | 8 | 19466634 | 604624 | 604623 | 1 | 5 | 0 | 64784 | 8 | 0 | 1 | 1 | 0 |
| R64 | row | 8 | 19466634 | 608330 | 608325 | 2 | 5 | 0 | 35280 | 15 | 0 | 2 | 2 | 0 |
| R64 | column | 8 | 19466634 | 604624 | 604623 | 1 | 5 | 0 | 64784 | 8 | 0 | 1 | 1 | 0 |

All class labels with a suspended obligation and every 128 MiB degree product follow.
Bytes are the charged peaks followed by the additional scheduler allocation.
Peak is the greatest concurrent obligation count.

| Scope | Label | Sweep | Events | Mixed | Park | Mixed-B | Park-B | Extra-B | Due | Peak | Resumed | Negative | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| classes | class-01-grand | column | 16410 | 7029 | 6757 | 274912 | 275152 | 240 | 2 | 2 | 2 | 0 | 0 |
| classes | class-01-grand | row | 16410 | 7029 | 6757 | 274912 | 275152 | 240 | 2 | 2 | 2 | 0 | 0 |
| classes | class-01-parent | column | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-01-parent | row | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-01-parent-bag | column | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-01-parent-bag | row | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-01-parent-inverse | column | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-01-parent-inverse | row | 4635 | 36 | 36 | 235172 | 235172 | 208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-02-parent | column | 1869 | 8 | 6 | 93316 | 93348 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | class-02-parent | row | 1869 | 8 | 6 | 93316 | 93348 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | class-04-grand | column | 1652 | 962 | 896 | 77700 | 77736 | 368 | 1 | 1 | 1 | 0 | 0 |
| classes | class-04-grand | row | 1652 | 962 | 896 | 77700 | 77736 | 368 | 1 | 1 | 1 | 0 | 0 |
| classes | class-04-parent | column | 26858 | 926 | 926 | 213728 | 216256 | 2528 | 1 | 1 | 1 | 0 | 0 |
| classes | class-04-parent | row | 26858 | 926 | 926 | 213728 | 216256 | 2528 | 1 | 1 | 1 | 0 | 0 |
| classes | class-07-parent | column | 8184 | 231 | 231 | 81292 | 83500 | 2208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-07-parent | row | 8184 | 231 | 231 | 81292 | 83500 | 2208 | 1 | 1 | 1 | 0 | 0 |
| classes | class-08-grand | column | 840 | 211 | 153 | 40632 | 40668 | 368 | 1 | 1 | 1 | 0 | 0 |
| classes | class-08-grand | row | 840 | 211 | 153 | 40632 | 40668 | 368 | 1 | 1 | 1 | 0 | 0 |
| classes | class-08-parent | column | 5540 | 209 | 209 | 69736 | 70536 | 800 | 1 | 1 | 1 | 0 | 0 |
| classes | class-08-parent | row | 5540 | 209 | 209 | 69736 | 70536 | 800 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-01 | column | 4428 | 3484 | 3348 | 232388 | 232388 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-01 | row | 4428 | 3484 | 3348 | 232388 | 232388 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-03 | column | 1158 | 953 | 887 | 67444 | 67444 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-03 | row | 1158 | 953 | 887 | 67444 | 67444 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-06 | column | 469 | 203 | 145 | 31684 | 31684 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-06 | row | 469 | 203 | 145 | 31684 | 31684 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-09 | column | 952 | 290 | 283 | 33500 | 33532 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-09 | row | 952 | 290 | 283 | 33500 | 33532 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-10 | column | 498 | 277 | 276 | 31240 | 31272 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-10 | row | 498 | 277 | 276 | 31240 | 31272 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-11 | column | 1797 | 505 | 505 | 52204 | 52236 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-11 | row | 1797 | 505 | 505 | 52204 | 52236 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-14 | column | 305 | 249 | 248 | 24204 | 24236 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-14 | row | 305 | 249 | 248 | 24204 | 24236 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-16 | column | 368 | 243 | 232 | 24036 | 24068 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-16 | row | 368 | 243 | 232 | 24036 | 24068 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-17 | column | 4164 | 308 | 307 | 79316 | 79348 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-17 | row | 4164 | 308 | 307 | 79316 | 79348 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-18 | column | 606 | 236 | 235 | 26844 | 26844 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-18 | row | 606 | 236 | 235 | 26844 | 26844 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-20 | column | 1356 | 213 | 213 | 49348 | 49380 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-20 | row | 1356 | 213 | 213 | 49348 | 49380 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-22 | column | 644 | 123 | 88 | 23372 | 23404 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-22 | row | 644 | 123 | 88 | 23372 | 23404 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-23 | column | 2179 | 206 | 181 | 36804 | 36836 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-23 | row | 2179 | 206 | 181 | 36804 | 36836 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-26 | column | 5517 | 401 | 400 | 77404 | 77436 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-26 | row | 5517 | 401 | 400 | 77404 | 77436 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-28 | column | 589 | 154 | 149 | 23280 | 23312 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-28 | row | 589 | 154 | 149 | 23280 | 23312 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-29 | column | 306 | 177 | 177 | 23028 | 23060 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-29 | row | 306 | 177 | 177 | 23028 | 23060 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-30 | column | 2339 | 210 | 199 | 49500 | 49532 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-30 | row | 2339 | 210 | 199 | 49500 | 49532 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-37 | column | 353 | 71 | 26 | 19260 | 19292 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-37 | row | 353 | 71 | 26 | 19260 | 19292 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-38 | column | 593 | 117 | 92 | 21020 | 21052 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-38 | row | 593 | 117 | 92 | 21020 | 21052 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-39 | column | 594 | 151 | 132 | 31380 | 31412 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-39 | row | 594 | 151 | 132 | 31380 | 31412 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-40 | column | 228 | 118 | 113 | 18472 | 18472 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | sibling-40 | row | 228 | 118 | 113 | 18472 | 18472 | 32 | 1 | 1 | 1 | 0 | 0 |
| classes | triangles-closure | column | 82 | 134 | 69 | 16276 | 16708 | 432 | 6 | 6 | 6 | 0 | 0 |
| classes | triangles-closure | row | 82 | 134 | 134 | 17116 | 17548 | 432 | 2 | 2 | 2 | 0 | 0 |
| classes | zone-03 | column | 1362 | 87 | 87 | 116076 | 121132 | 5056 | 1 | 1 | 1 | 1 | 0 |
| 128 | neighbors-in-in | column | 55602 | 4967 | 4967 | 2202912 | 2202912 | 123664 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-in-in | row | 55602 | 4962 | 4962 | 2520848 | 2644512 | 123664 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-in-out | column | 11556 | 642 | 642 | 918736 | 918736 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-in-out | row | 11556 | 642 | 642 | 918736 | 918736 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-out-in | column | 66828 | 7179 | 7179 | 1062516 | 1062516 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-out-in | row | 66828 | 7179 | 7179 | 1062516 | 1062516 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-out-out | column | 11556 | 855 | 855 | 646300 | 675484 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | neighbors-out-out | row | 11556 | 866 | 866 | 559384 | 560568 | 29184 | 0 | 0 | 0 | 0 | 0 |
| 128 | subClassOf-in-in | column | 2411736 | 78138 | 78138 | 18296652 | 18948332 | 651680 | 0 | 0 | 0 | 0 | 0 |
| 128 | subClassOf-in-in | row | 2411736 | 81634 | 81630 | 19914928 | 20566608 | 651680 | 1 | 1 | 1 | 0 | 0 |
| 128 | subClassOf-in-out | column | 2411736 | 53478 | 53478 | 22146164 | 22797844 | 651680 | 0 | 0 | 0 | 0 | 0 |
| 128 | subClassOf-in-out | row | 2411736 | 53478 | 53478 | 22146164 | 22797844 | 651680 | 0 | 0 | 0 | 0 | 0 |
| 128 | subClassOf-out-in | column | 7394258 | 294341 | 294340 | 25075672 | 25727352 | 651680 | 1 | 1 | 1 | 0 | 0 |
| 128 | subClassOf-out-in | row | 7394258 | 294341 | 294340 | 25075672 | 25727352 | 651680 | 1 | 1 | 1 | 0 | 0 |
| 128 | subClassOf-out-out | column | 7103362 | 165024 | 165024 | 49651512 | 50384248 | 2126032 | 0 | 0 | 0 | 0 | 0 |
| 128 | subClassOf-out-out | row | 7103362 | 165228 | 165228 | 47816504 | 47816504 | 2126032 | 0 | 0 | 0 | 0 | 0 |

### Degree panel diagnostics

RSS is the per-worker child maximum in bytes. Charge is the largest admitted
path reservation in bytes, including interrupted attempts. Rate counts verified
answers per wall second over all attempts. Nearest-rank quantiles in milliseconds
use only matched successful calls and include first requests. Cache state was uncontrolled.

| MiB | Mode | Sweep | Plan | OK | Attempts | Memory | Timeouts | RSS | Charge | Matched | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 64 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 65028096 | 47816504 | 16 | 1.809 | 14.557 | 1696.193 | 1696.193 |
| 64 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 72269824 | 47816504 | 15 | 1.750 | 28.128 | 1717.085 | 1717.085 |
| 64 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 70713344 | 49651512 | 12 | 1.729 | 12.432 | 556.637 | 556.637 |
| 64 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 66928640 | 49651512 | 16 | 1.791 | 14.692 | 1743.705 | 1743.705 |
| 64 | ids | row | contact-park | 16 | 16 | 0 | 0 | 65994752 | 47816504 | 16 | 1.822 | 20.841 | 1711.781 | 1711.781 |
| 64 | http | row | contact-park | 15 | 16 | 0 | 1 | 69074944 | 47816504 | 15 | 0.910 | 544.524 | 1841.441 | 1841.441 |
| 64 | http | column | contact-park | 12 | 16 | 0 | 4 | 71614464 | 22797844 | 12 | 0.470 | 15.295 | 2933.997 | 2933.997 |
| 64 | ids | column | contact-park | 16 | 16 | 0 | 0 | 63488000 | 50384248 | 16 | 1.547 | 18.742 | 1987.267 | 1987.267 |
| 128 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 68173824 | 47816504 | 16 | 1.327 | 20.013 | 2358.746 | 2358.746 |
| 128 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 67977216 | 47816504 | 16 | 1.480 | 16.955 | 2298.502 | 2298.502 |
| 128 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 71221248 | 49651512 | 16 | 1.526 | 17.299 | 2017.476 | 2017.476 |
| 128 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 69926912 | 49651512 | 16 | 1.534 | 16.206 | 2116.506 | 2116.506 |
| 128 | ids | row | contact-park | 16 | 16 | 0 | 0 | 74481664 | 47816504 | 16 | 1.545 | 18.214 | 2173.951 | 2173.951 |
| 128 | http | row | contact-park | 16 | 16 | 0 | 0 | 74776576 | 47816504 | 16 | 1.192 | 58.550 | 2714.230 | 2714.230 |
| 128 | http | column | contact-park | 16 | 16 | 0 | 0 | 79855616 | 50384248 | 16 | 1.255 | 27.140 | 2406.740 | 2406.740 |
| 128 | ids | column | contact-park | 16 | 16 | 0 | 0 | 72892416 | 50384248 | 16 | 1.403 | 17.912 | 2429.488 | 2429.488 |
| R64 | ids | row | contact-park | 16 | 16 | 0 | 0 | 70352896 | 47816504 | 16 | 1.806 | 14.682 | 1682.728 | 1682.728 |
| R64 | http | row | contact-park | 16 | 16 | 0 | 0 | 70057984 | 47816504 | 16 | 1.805 | 15.681 | 1734.092 | 1734.092 |
| R64 | http | column | contact-park | 16 | 16 | 0 | 0 | 71483392 | 50384248 | 16 | 1.783 | 15.297 | 1712.254 | 1712.254 |
| R64 | ids | column | contact-park | 16 | 16 | 0 | 0 | 66093056 | 50384248 | 16 | 1.767 | 16.103 | 1740.437 | 1740.437 |
| R64 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 60227584 | 47816504 | 16 | 1.806 | 14.649 | 1744.508 | 1744.508 |
| R64 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 72056832 | 47816504 | 16 | 1.849 | 14.387 | 1691.761 | 1691.761 |
| R64 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 71630848 | 49651512 | 16 | 1.768 | 15.359 | 1761.393 | 1761.393 |
| R64 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 59457536 | 49651512 | 16 | 1.763 | 14.537 | 1755.470 | 1755.470 |

## All synthetic pressure attempts

For each plan use each observed peak and one byte below it, including the
other plan's two limits. Visits count fully settled cells. An interrupted
prefix cannot publish a count and may leave outstanding obligations.

| Directory | Family | Cap | Plan | Status | Charge | Events | Visits | Due | Resumed | Skipped |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | missing | 55351 | mixed | refused | 49208 | 513 | 64 | 0 | 0 | 0 |
| control | missing | 55351 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | missing | 55352 | mixed | complete | 55352 | 766 | 16003 | 0 | 0 | 0 |
| control | missing | 55352 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | missing | 57383 | mixed | complete | 55352 | 766 | 16003 | 0 | 0 | 0 |
| control | missing | 57383 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | missing | 57384 | mixed | complete | 55352 | 766 | 16003 | 0 | 0 | 0 |
| control | missing | 57384 | park | complete | 57384 | 766 | 128 | 127 | 1 | 126 |
| control | deep | 55351 | mixed | refused | 49208 | 513 | 64 | 0 | 0 | 0 |
| control | deep | 55351 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | deep | 55352 | mixed | complete | 55352 | 766 | 16129 | 0 | 0 | 0 |
| control | deep | 55352 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | deep | 57383 | mixed | complete | 55352 | 766 | 16129 | 0 | 0 | 0 |
| control | deep | 57383 | park | refused | 51240 | 513 | 64 | 64 | 0 | 0 |
| control | deep | 57384 | mixed | complete | 55352 | 766 | 16129 | 0 | 0 | 0 |
| control | deep | 57384 | park | complete | 57384 | 766 | 254 | 127 | 127 | 0 |
| control | alias | 55407 | mixed | refused | 49264 | 513 | 64 | 0 | 0 | 0 |
| control | alias | 55407 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias | 55408 | mixed | complete | 55408 | 766 | 15876 | 0 | 0 | 0 |
| control | alias | 55408 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias | 57439 | mixed | complete | 55408 | 766 | 15876 | 0 | 0 | 0 |
| control | alias | 57439 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias | 57440 | mixed | complete | 55408 | 766 | 15876 | 0 | 0 | 0 |
| control | alias | 57440 | park | complete | 57440 | 766 | 128 | 127 | 1 | 126 |
| control | alias-deep | 55407 | mixed | refused | 49264 | 513 | 64 | 0 | 0 | 0 |
| control | alias-deep | 55407 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias-deep | 55408 | mixed | complete | 55408 | 766 | 16002 | 0 | 0 | 0 |
| control | alias-deep | 55408 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias-deep | 57439 | mixed | complete | 55408 | 766 | 16002 | 0 | 0 | 0 |
| control | alias-deep | 57439 | park | refused | 51296 | 513 | 64 | 64 | 0 | 0 |
| control | alias-deep | 57440 | mixed | complete | 55408 | 766 | 16002 | 0 | 0 | 0 |
| control | alias-deep | 57440 | park | complete | 57440 | 766 | 254 | 127 | 127 | 0 |
| control | braid | 75511 | mixed | refused | 61176 | 1025 | 98 | 0 | 0 | 0 |
| control | braid | 75511 | park | refused | 63096 | 1025 | 98 | 49 | 0 | 0 |
| control | braid | 75512 | mixed | complete | 75512 | 1208 | 10830 | 0 | 0 | 0 |
| control | braid | 75512 | park | refused | 63096 | 1025 | 98 | 49 | 0 | 0 |
| control | braid | 77431 | mixed | complete | 75512 | 1208 | 10830 | 0 | 0 | 0 |
| control | braid | 77431 | park | refused | 63096 | 1025 | 98 | 49 | 0 | 0 |
| control | braid | 77432 | mixed | complete | 75512 | 1208 | 10830 | 0 | 0 | 0 |
| control | braid | 77432 | park | complete | 77432 | 1208 | 3750 | 60 | 60 | 0 |
| control | cross | 54035 | mixed | refused | 47892 | 513 | 68 | 0 | 0 | 0 |
| control | cross | 54035 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross | 54036 | mixed | complete | 54036 | 964 | 7171 | 0 | 0 | 0 |
| control | cross | 54036 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross | 55955 | mixed | complete | 54036 | 964 | 7171 | 0 | 0 | 0 |
| control | cross | 55955 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross | 55956 | mixed | complete | 54036 | 964 | 7171 | 0 | 0 | 0 |
| control | cross | 55956 | park | complete | 55956 | 964 | 121 | 60 | 1 | 59 |
| control | cross-deep | 54035 | mixed | refused | 47892 | 513 | 68 | 0 | 0 | 0 |
| control | cross-deep | 54035 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross-deep | 54036 | mixed | complete | 54036 | 784 | 7230 | 0 | 0 | 0 |
| control | cross-deep | 54036 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross-deep | 55955 | mixed | complete | 54036 | 784 | 7230 | 0 | 0 | 0 |
| control | cross-deep | 55955 | park | refused | 49812 | 513 | 68 | 60 | 0 | 0 |
| control | cross-deep | 55956 | mixed | complete | 54036 | 784 | 7230 | 0 | 0 | 0 |
| control | cross-deep | 55956 | park | complete | 55956 | 784 | 180 | 60 | 60 | 0 |
| limited | missing | 53303 | mixed | complete | 51256 | 766 | 16003 | 0 | 0 | 0 |
| limited | missing | 53303 | park | complete | 53288 | 766 | 128 | 127 | 1 | 126 |
| limited | missing | 53304 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| limited | missing | 53304 | park | complete | 53288 | 766 | 128 | 127 | 1 | 126 |
| limited | missing | 55335 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| limited | missing | 55335 | park | complete | 53288 | 766 | 128 | 127 | 1 | 126 |
| limited | missing | 55336 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| limited | missing | 55336 | park | complete | 55336 | 766 | 128 | 127 | 1 | 126 |
| limited | deep | 53303 | mixed | complete | 51256 | 766 | 16129 | 0 | 0 | 0 |
| limited | deep | 53303 | park | complete | 53288 | 766 | 254 | 127 | 127 | 0 |
| limited | deep | 53304 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| limited | deep | 53304 | park | complete | 53288 | 766 | 254 | 127 | 127 | 0 |
| limited | deep | 55335 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| limited | deep | 55335 | park | complete | 53288 | 766 | 254 | 127 | 127 | 0 |
| limited | deep | 55336 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| limited | deep | 55336 | park | complete | 55336 | 766 | 254 | 127 | 127 | 0 |
| limited | alias | 53359 | mixed | complete | 51312 | 766 | 15876 | 0 | 0 | 0 |
| limited | alias | 53359 | park | complete | 53344 | 766 | 128 | 127 | 1 | 126 |
| limited | alias | 53360 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| limited | alias | 53360 | park | complete | 53344 | 766 | 128 | 127 | 1 | 126 |
| limited | alias | 55391 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| limited | alias | 55391 | park | complete | 53344 | 766 | 128 | 127 | 1 | 126 |
| limited | alias | 55392 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| limited | alias | 55392 | park | complete | 55392 | 766 | 128 | 127 | 1 | 126 |
| limited | alias-deep | 53359 | mixed | complete | 51312 | 766 | 16002 | 0 | 0 | 0 |
| limited | alias-deep | 53359 | park | complete | 53344 | 766 | 254 | 127 | 127 | 0 |
| limited | alias-deep | 53360 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| limited | alias-deep | 53360 | park | complete | 53344 | 766 | 254 | 127 | 127 | 0 |
| limited | alias-deep | 55391 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| limited | alias-deep | 55391 | park | complete | 53344 | 766 | 254 | 127 | 127 | 0 |
| limited | alias-deep | 55392 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| limited | alias-deep | 55392 | park | complete | 55392 | 766 | 254 | 127 | 127 | 0 |
| limited | braid | 71415 | mixed | complete | 67320 | 1208 | 10830 | 0 | 0 | 0 |
| limited | braid | 71415 | park | complete | 69240 | 1208 | 3750 | 60 | 60 | 0 |
| limited | braid | 71416 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| limited | braid | 71416 | park | complete | 69240 | 1208 | 3750 | 60 | 60 | 0 |
| limited | braid | 73335 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| limited | braid | 73335 | park | complete | 69240 | 1208 | 3750 | 60 | 60 | 0 |
| limited | braid | 73336 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| limited | braid | 73336 | park | complete | 73336 | 1208 | 3750 | 60 | 60 | 0 |
| limited | cross | 51987 | mixed | complete | 49940 | 964 | 7171 | 0 | 0 | 0 |
| limited | cross | 51987 | park | complete | 51860 | 964 | 121 | 60 | 1 | 59 |
| limited | cross | 51988 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| limited | cross | 51988 | park | complete | 51860 | 964 | 121 | 60 | 1 | 59 |
| limited | cross | 53907 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| limited | cross | 53907 | park | complete | 51860 | 964 | 121 | 60 | 1 | 59 |
| limited | cross | 53908 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| limited | cross | 53908 | park | complete | 53908 | 964 | 121 | 60 | 1 | 59 |
| limited | cross-deep | 51987 | mixed | complete | 49940 | 784 | 7230 | 0 | 0 | 0 |
| limited | cross-deep | 51987 | park | complete | 51860 | 784 | 180 | 60 | 60 | 0 |
| limited | cross-deep | 51988 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| limited | cross-deep | 51988 | park | complete | 51860 | 784 | 180 | 60 | 60 | 0 |
| limited | cross-deep | 53907 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| limited | cross-deep | 53907 | park | complete | 51860 | 784 | 180 | 60 | 60 | 0 |
| limited | cross-deep | 53908 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| limited | cross-deep | 53908 | park | complete | 53908 | 784 | 180 | 60 | 60 | 0 |
| ordered | missing | 53303 | mixed | refused | 47160 | 513 | 64 | 0 | 0 | 0 |
| ordered | missing | 53303 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | missing | 53304 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| ordered | missing | 53304 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | missing | 55335 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| ordered | missing | 55335 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | missing | 55336 | mixed | complete | 53304 | 766 | 16003 | 0 | 0 | 0 |
| ordered | missing | 55336 | park | complete | 55336 | 766 | 128 | 127 | 1 | 126 |
| ordered | deep | 53303 | mixed | refused | 47160 | 513 | 64 | 0 | 0 | 0 |
| ordered | deep | 53303 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | deep | 53304 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| ordered | deep | 53304 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | deep | 55335 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| ordered | deep | 55335 | park | refused | 49192 | 513 | 64 | 64 | 0 | 0 |
| ordered | deep | 55336 | mixed | complete | 53304 | 766 | 16129 | 0 | 0 | 0 |
| ordered | deep | 55336 | park | complete | 55336 | 766 | 254 | 127 | 127 | 0 |
| ordered | alias | 53359 | mixed | refused | 47216 | 513 | 64 | 0 | 0 | 0 |
| ordered | alias | 53359 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias | 53360 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| ordered | alias | 53360 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias | 55391 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| ordered | alias | 55391 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias | 55392 | mixed | complete | 53360 | 766 | 15876 | 0 | 0 | 0 |
| ordered | alias | 55392 | park | complete | 55392 | 766 | 128 | 127 | 1 | 126 |
| ordered | alias-deep | 53359 | mixed | refused | 47216 | 513 | 64 | 0 | 0 | 0 |
| ordered | alias-deep | 53359 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias-deep | 53360 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| ordered | alias-deep | 53360 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias-deep | 55391 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| ordered | alias-deep | 55391 | park | refused | 49248 | 513 | 64 | 64 | 0 | 0 |
| ordered | alias-deep | 55392 | mixed | complete | 53360 | 766 | 16002 | 0 | 0 | 0 |
| ordered | alias-deep | 55392 | park | complete | 55392 | 766 | 254 | 127 | 127 | 0 |
| ordered | braid | 71415 | mixed | refused | 57080 | 1025 | 98 | 0 | 0 | 0 |
| ordered | braid | 71415 | park | refused | 59000 | 1025 | 98 | 49 | 0 | 0 |
| ordered | braid | 71416 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| ordered | braid | 71416 | park | refused | 59000 | 1025 | 98 | 49 | 0 | 0 |
| ordered | braid | 73335 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| ordered | braid | 73335 | park | refused | 59000 | 1025 | 98 | 49 | 0 | 0 |
| ordered | braid | 73336 | mixed | complete | 71416 | 1208 | 10830 | 0 | 0 | 0 |
| ordered | braid | 73336 | park | complete | 73336 | 1208 | 3750 | 60 | 60 | 0 |
| ordered | cross | 51987 | mixed | refused | 45844 | 513 | 68 | 0 | 0 | 0 |
| ordered | cross | 51987 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross | 51988 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| ordered | cross | 51988 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross | 53907 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| ordered | cross | 53907 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross | 53908 | mixed | complete | 51988 | 964 | 7171 | 0 | 0 | 0 |
| ordered | cross | 53908 | park | complete | 53908 | 964 | 121 | 60 | 1 | 59 |
| ordered | cross-deep | 51987 | mixed | refused | 45844 | 513 | 68 | 0 | 0 | 0 |
| ordered | cross-deep | 51987 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross-deep | 51988 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| ordered | cross-deep | 51988 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross-deep | 53907 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| ordered | cross-deep | 53907 | park | refused | 47764 | 513 | 68 | 60 | 0 | 0 |
| ordered | cross-deep | 53908 | mixed | complete | 51988 | 784 | 7230 | 0 | 0 | 0 |
| ordered | cross-deep | 53908 | park | complete | 53908 | 784 | 180 | 60 | 60 | 0 |
