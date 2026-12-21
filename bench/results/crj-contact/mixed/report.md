# Retiring a live column with a mixture of proofs

One native revision `697161c99190a53fdffb76368cc56731a2d75eb4`. All clocks include diagnostic overhead.

| Archive | SHA-256 |
| --- | --- |
| units.json.gz | 9653ce23c51ff4629484e886de7cc4834f79f973ca1a97f810105afa9635db05 |
| weighted.json.gz | ef3806175e4816fbf2e53e43cfc1c184204a4d41d1d1a9d0232d2b6c57637e45 |
| classes.json.gz | d5628346e574aed0cfe6f8f2d5f10415f1547030971f92817eb4ee2740db23b7 |
| degree-128.json.gz | 00ed07024cd8d0c2e2498f3d6bd4ffbb3e191380fe9e56a343992cf23066fa0d |
| degree-64.json.gz | 5dc1189d3e900204f8d48958c118b29b7dd4f81834bd777c7daffb3e8f95c020 |

## Synthetic coverage and exact costs

All 217 full tapes and 53 interrupted prefixes passed independent replay.
OPT counts private meeting events. Charge is the peak path reservation in bytes.
Live is the modelled high-water mark of reverse discoveries that still have
a consumer. Physical capacity can exceed this number. Direct and Group count
successful suffix tests. Miss means an unresolved position and Future counts
global credits before any whole-row corrections. Column means transposed.

| Directory | Shape | n | Sweep | Plan | OPT | Events | Visits | Charge | Live | Direct | Group | Miss | Future |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| control | expired | 3 | row | trim | 9 | 14 | 3 | 4404 | 3 | 0 | 0 | 0 | 0 |
| control | expired | 3 | row | saturate | 9 | 14 | 2 | 4404 | 3 | 1 | 0 | 1 | 0 |
| control | expired | 3 | row | points | 9 | 14 | 2 | 4404 | 3 | 1 | 0 | 1 | 1 |
| control | expired | 3 | row | labels | 9 | 14 | 3 | 4404 | 3 | 0 | 0 | 2 | 0 |
| control | expired | 3 | row | mixed | 9 | 14 | 2 | 4404 | 3 | 1 | 0 | 1 | 1 |
| control | replace | 2 | row | trim | 10 | 20 | 4 | 4292 | 7 | 0 | 0 | 0 | 0 |
| control | replace | 2 | row | saturate | 10 | 20 | 4 | 4300 | 7 | 0 | 0 | 2 | 0 |
| control | replace | 2 | row | points | 10 | 20 | 4 | 4300 | 7 | 0 | 0 | 2 | 0 |
| control | replace | 2 | row | labels | 10 | 20 | 3 | 4212 | 4 | 0 | 1 | 1 | 1 |
| control | replace | 2 | row | mixed | 10 | 20 | 3 | 4212 | 4 | 0 | 1 | 1 | 1 |
| control | dense | 5 | row | trim | 32 | 50 | 19 | 5780 | 25 | 0 | 0 | 0 | 0 |
| control | dense | 5 | row | saturate | 32 | 50 | 19 | 5800 | 25 | 0 | 0 | 14 | 0 |
| control | dense | 5 | row | points | 32 | 50 | 19 | 5800 | 25 | 0 | 0 | 14 | 0 |
| control | dense | 5 | row | labels | 32 | 50 | 13 | 5800 | 20 | 0 | 6 | 8 | 8 |
| control | dense | 5 | row | mixed | 32 | 50 | 5 | 5288 | 9 | 8 | 6 | 0 | 20 |
| control | dense | 5 | column | trim | 32 | 50 | 19 | 5324 | 9 | 0 | 0 | 0 | 0 |
| control | dense | 5 | column | saturate | 32 | 50 | 19 | 5344 | 9 | 0 | 0 | 15 | 0 |
| control | dense | 5 | column | points | 32 | 50 | 19 | 5344 | 9 | 0 | 0 | 15 | 0 |
| control | dense | 5 | column | labels | 32 | 50 | 19 | 5344 | 9 | 0 | 0 | 15 | 0 |
| control | dense | 5 | column | mixed | 32 | 50 | 19 | 5344 | 9 | 0 | 0 | 15 | 0 |
| control | dense | 17 | row | trim | 314 | 578 | 265 | 23300 | 289 | 0 | 0 | 0 | 0 |
| control | dense | 17 | row | saturate | 314 | 578 | 265 | 23368 | 289 | 0 | 0 | 248 | 0 |
| control | dense | 17 | row | points | 314 | 578 | 265 | 23368 | 289 | 0 | 0 | 248 | 0 |
| control | dense | 17 | row | labels | 314 | 578 | 241 | 23368 | 272 | 0 | 18 | 224 | 32 |
| control | dense | 17 | row | mixed | 314 | 578 | 17 | 10568 | 33 | 128 | 18 | 0 | 272 |
| control | dense | 17 | column | trim | 314 | 578 | 265 | 10556 | 33 | 0 | 0 | 0 | 0 |
| control | dense | 17 | column | saturate | 314 | 578 | 265 | 10624 | 33 | 0 | 0 | 249 | 0 |
| control | dense | 17 | column | points | 314 | 578 | 265 | 10624 | 33 | 0 | 0 | 249 | 0 |
| control | dense | 17 | column | labels | 314 | 578 | 265 | 10624 | 33 | 0 | 0 | 249 | 0 |
| control | dense | 17 | column | mixed | 314 | 578 | 265 | 10624 | 33 | 0 | 0 | 249 | 0 |
| control | dense | 127 | row | trim | 16319 | 32258 | 15940 | 497212 | 16129 | 0 | 0 | 0 | 0 |
| control | dense | 127 | row | saturate | 16319 | 32258 | 15940 | 497720 | 16129 | 0 | 0 | 15813 | 0 |
| control | dense | 127 | row | points | 16319 | 32258 | 15940 | 497720 | 16129 | 0 | 0 | 15813 | 0 |
| control | dense | 127 | row | labels | 16319 | 32258 | 15751 | 497720 | 16002 | 0 | 128 | 15624 | 252 |
| control | dense | 127 | row | mixed | 16319 | 32258 | 127 | 45624 | 253 | 7938 | 128 | 0 | 16002 |
| control | dense | 127 | column | trim | 16319 | 32258 | 15940 | 45172 | 253 | 0 | 0 | 0 | 0 |
| control | dense | 127 | column | saturate | 16319 | 32258 | 15940 | 45680 | 253 | 0 | 0 | 15814 | 0 |
| control | dense | 127 | column | points | 16319 | 32258 | 15940 | 45680 | 253 | 0 | 0 | 15814 | 0 |
| control | dense | 127 | column | labels | 16319 | 32258 | 15940 | 45680 | 253 | 0 | 0 | 15814 | 0 |
| control | dense | 127 | column | mixed | 16319 | 32258 | 15940 | 45680 | 253 | 0 | 0 | 15814 | 0 |
| control | sparse | 4 | row | trim | 22 | 32 | 15 | 5168 | 16 | 0 | 0 | 0 | 0 |
| control | sparse | 4 | row | saturate | 22 | 32 | 12 | 5184 | 16 | 4 | 0 | 8 | 0 |
| control | sparse | 4 | row | points | 22 | 32 | 12 | 5184 | 16 | 4 | 0 | 8 | 4 |
| control | sparse | 4 | row | labels | 22 | 32 | 13 | 5120 | 12 | 0 | 2 | 9 | 3 |
| control | sparse | 4 | row | mixed | 22 | 32 | 4 | 4992 | 7 | 3 | 5 | 0 | 12 |
| control | sparse | 4 | column | trim | 22 | 32 | 15 | 4936 | 16 | 0 | 0 | 0 | 0 |
| control | sparse | 4 | column | saturate | 22 | 32 | 15 | 4952 | 16 | 0 | 0 | 11 | 0 |
| control | sparse | 4 | column | points | 22 | 32 | 15 | 4952 | 16 | 0 | 0 | 11 | 0 |
| control | sparse | 4 | column | labels | 22 | 32 | 15 | 4952 | 16 | 0 | 0 | 11 | 0 |
| control | sparse | 4 | column | mixed | 22 | 32 | 15 | 4952 | 16 | 0 | 0 | 11 | 0 |
| control | sparse | 9 | row | trim | 47 | 72 | 80 | 8356 | 36 | 0 | 0 | 0 | 0 |
| control | sparse | 9 | row | saturate | 47 | 72 | 72 | 8392 | 36 | 9 | 0 | 63 | 0 |
| control | sparse | 9 | row | points | 47 | 72 | 72 | 8392 | 36 | 9 | 0 | 63 | 9 |
| control | sparse | 9 | row | labels | 47 | 72 | 73 | 7624 | 32 | 0 | 2 | 64 | 8 |
| control | sparse | 9 | row | mixed | 47 | 72 | 9 | 7176 | 12 | 8 | 10 | 0 | 72 |
| control | sparse | 9 | column | trim | 47 | 72 | 80 | 7868 | 36 | 0 | 0 | 0 | 0 |
| control | sparse | 9 | column | saturate | 47 | 72 | 80 | 7904 | 36 | 0 | 0 | 71 | 0 |
| control | sparse | 9 | column | points | 47 | 72 | 80 | 7904 | 36 | 0 | 0 | 71 | 0 |
| control | sparse | 9 | column | labels | 47 | 72 | 80 | 7904 | 36 | 0 | 0 | 71 | 0 |
| control | sparse | 9 | column | mixed | 47 | 72 | 80 | 7904 | 36 | 0 | 0 | 71 | 0 |
| control | sparse | 127 | row | trim | 637 | 1016 | 16128 | 59964 | 508 | 0 | 0 | 0 | 0 |
| control | sparse | 127 | row | saturate | 637 | 1016 | 16002 | 60472 | 508 | 127 | 0 | 15875 | 0 |
| control | sparse | 127 | row | points | 637 | 1016 | 16002 | 60472 | 508 | 127 | 0 | 15875 | 127 |
| control | sparse | 127 | row | labels | 637 | 1016 | 16003 | 60472 | 504 | 0 | 2 | 15876 | 126 |
| control | sparse | 127 | row | mixed | 637 | 1016 | 127 | 55352 | 130 | 126 | 128 | 0 | 16002 |
| control | sparse | 127 | column | trim | 637 | 1016 | 16128 | 49876 | 508 | 0 | 0 | 0 | 0 |
| control | sparse | 127 | column | saturate | 637 | 1016 | 16128 | 50384 | 508 | 0 | 0 | 16001 | 0 |
| control | sparse | 127 | column | points | 637 | 1016 | 16128 | 50384 | 508 | 0 | 0 | 16001 | 0 |
| control | sparse | 127 | column | labels | 637 | 1016 | 16128 | 50384 | 508 | 0 | 0 | 16001 | 0 |
| control | sparse | 127 | column | mixed | 637 | 1016 | 16128 | 50384 | 508 | 0 | 0 | 16001 | 0 |
| limited | dense | 127 | row | trim | 16319 | 32258 | 15940 | 496188 | 16129 | 0 | 0 | 0 | 0 |
| limited | dense | 127 | row | saturate | 16319 | 32258 | 15940 | 496696 | 16129 | 0 | 0 | 15813 | 0 |
| limited | dense | 127 | row | points | 16319 | 32258 | 15940 | 496696 | 16129 | 0 | 0 | 15813 | 0 |
| limited | dense | 127 | row | labels | 16319 | 32258 | 15751 | 496696 | 16002 | 0 | 128 | 15624 | 252 |
| limited | dense | 127 | row | mixed | 16319 | 32258 | 127 | 43576 | 253 | 7938 | 128 | 0 | 16002 |
| limited | dense | 127 | column | trim | 16319 | 32258 | 15940 | 43124 | 253 | 0 | 0 | 0 | 0 |
| limited | dense | 127 | column | saturate | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| limited | dense | 127 | column | points | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| limited | dense | 127 | column | labels | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| limited | dense | 127 | column | mixed | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| limited | sparse | 127 | row | trim | 637 | 1016 | 16128 | 57916 | 508 | 0 | 0 | 0 | 0 |
| limited | sparse | 127 | row | saturate | 637 | 1016 | 16002 | 58424 | 508 | 127 | 0 | 15875 | 0 |
| limited | sparse | 127 | row | points | 637 | 1016 | 16002 | 58424 | 508 | 127 | 0 | 15875 | 127 |
| limited | sparse | 127 | row | labels | 637 | 1016 | 16003 | 58424 | 504 | 0 | 2 | 15876 | 126 |
| limited | sparse | 127 | row | mixed | 637 | 1016 | 127 | 52536 | 130 | 126 | 128 | 0 | 16002 |
| limited | sparse | 127 | column | trim | 637 | 1016 | 16128 | 48820 | 508 | 0 | 0 | 0 | 0 |
| limited | sparse | 127 | column | saturate | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| limited | sparse | 127 | column | points | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| limited | sparse | 127 | column | labels | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| limited | sparse | 127 | column | mixed | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| ordered | dense | 127 | row | trim | 16319 | 32258 | 15940 | 496188 | 16129 | 0 | 0 | 0 | 0 |
| ordered | dense | 127 | row | saturate | 16319 | 32258 | 15940 | 496696 | 16129 | 0 | 0 | 15813 | 0 |
| ordered | dense | 127 | row | points | 16319 | 32258 | 15940 | 496696 | 16129 | 0 | 0 | 15813 | 0 |
| ordered | dense | 127 | row | labels | 16319 | 32258 | 15751 | 496696 | 16002 | 0 | 128 | 15624 | 252 |
| ordered | dense | 127 | row | mixed | 16319 | 32258 | 127 | 43576 | 253 | 7938 | 128 | 0 | 16002 |
| ordered | dense | 127 | column | trim | 16319 | 32258 | 15940 | 43124 | 253 | 0 | 0 | 0 | 0 |
| ordered | dense | 127 | column | saturate | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| ordered | dense | 127 | column | points | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| ordered | dense | 127 | column | labels | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| ordered | dense | 127 | column | mixed | 16319 | 32258 | 15940 | 43632 | 253 | 0 | 0 | 15814 | 0 |
| ordered | sparse | 127 | row | trim | 637 | 1016 | 16128 | 57916 | 508 | 0 | 0 | 0 | 0 |
| ordered | sparse | 127 | row | saturate | 637 | 1016 | 16002 | 58424 | 508 | 127 | 0 | 15875 | 0 |
| ordered | sparse | 127 | row | points | 637 | 1016 | 16002 | 58424 | 508 | 127 | 0 | 15875 | 127 |
| ordered | sparse | 127 | row | labels | 637 | 1016 | 16003 | 58424 | 504 | 0 | 2 | 15876 | 126 |
| ordered | sparse | 127 | row | mixed | 637 | 1016 | 127 | 52536 | 130 | 126 | 128 | 0 | 16002 |
| ordered | sparse | 127 | column | trim | 637 | 1016 | 16128 | 48820 | 508 | 0 | 0 | 0 | 0 |
| ordered | sparse | 127 | column | saturate | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| ordered | sparse | 127 | column | points | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| ordered | sparse | 127 | column | labels | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |
| ordered | sparse | 127 | column | mixed | 637 | 1016 | 16128 | 49328 | 508 | 0 | 0 | 16001 | 0 |

### Both sides of the observed peak

The two caps are the unbounded Mixed peak and one byte below that observation.
Visits count complete decisions only. Partial payment data stays in the archive.

| Directory | Shape | Cap | Plan | Status | Charge | Events | Visits |
| --- | --- | --- | --- | --- | --- | --- | --- |
| control | dense | 45624 | trim | refused | 45116 | 513 | 1 |
| control | dense | 45624 | saturate | refused | 45624 | 513 | 1 |
| control | dense | 45624 | points | refused | 45624 | 513 | 1 |
| control | dense | 45624 | labels | refused | 45624 | 767 | 2 |
| control | dense | 45624 | mixed | complete | 45624 | 32258 | 127 |
| control | dense | 45623 | trim | refused | 45116 | 513 | 1 |
| control | dense | 45623 | saturate | refused | 44600 | 385 | 0 |
| control | dense | 45623 | points | refused | 44600 | 385 | 0 |
| control | dense | 45623 | labels | refused | 44600 | 385 | 0 |
| control | dense | 45623 | mixed | refused | 44600 | 385 | 0 |
| control | sparse | 55352 | trim | refused | 54844 | 766 | 85 |
| control | sparse | 55352 | saturate | refused | 55352 | 766 | 85 |
| control | sparse | 55352 | points | refused | 55352 | 766 | 85 |
| control | sparse | 55352 | labels | refused | 55352 | 766 | 85 |
| control | sparse | 55352 | mixed | complete | 55352 | 1016 | 127 |
| control | sparse | 55351 | trim | refused | 54844 | 766 | 85 |
| control | sparse | 55351 | saturate | refused | 49208 | 513 | 43 |
| control | sparse | 55351 | points | refused | 49208 | 513 | 43 |
| control | sparse | 55351 | labels | refused | 49208 | 513 | 43 |
| control | sparse | 55351 | mixed | refused | 48184 | 766 | 85 |
| limited | dense | 43576 | trim | refused | 43068 | 513 | 1 |
| limited | dense | 43576 | saturate | refused | 43576 | 513 | 1 |
| limited | dense | 43576 | points | refused | 43576 | 513 | 1 |
| limited | dense | 43576 | labels | refused | 43576 | 767 | 2 |
| limited | dense | 43576 | mixed | complete | 43576 | 32258 | 127 |
| limited | dense | 43575 | trim | refused | 43068 | 513 | 1 |
| limited | dense | 43575 | saturate | refused | 43064 | 446 | 0 |
| limited | dense | 43575 | points | refused | 43064 | 446 | 0 |
| limited | dense | 43575 | labels | refused | 43064 | 446 | 0 |
| limited | dense | 43575 | mixed | refused | 43064 | 446 | 0 |
| limited | sparse | 52536 | trim | refused | 50748 | 766 | 85 |
| limited | sparse | 52536 | saturate | refused | 51256 | 766 | 85 |
| limited | sparse | 52536 | points | refused | 51256 | 766 | 85 |
| limited | sparse | 52536 | labels | refused | 51256 | 766 | 85 |
| limited | sparse | 52536 | mixed | complete | 52536 | 1016 | 127 |
| limited | sparse | 52535 | trim | refused | 50748 | 766 | 85 |
| limited | sparse | 52535 | saturate | refused | 51256 | 766 | 85 |
| limited | sparse | 52535 | points | refused | 51256 | 766 | 85 |
| limited | sparse | 52535 | labels | refused | 51256 | 766 | 85 |
| limited | sparse | 52535 | mixed | complete | 50488 | 1016 | 127 |
| ordered | dense | 43576 | trim | refused | 43068 | 513 | 1 |
| ordered | dense | 43576 | saturate | refused | 43576 | 513 | 1 |
| ordered | dense | 43576 | points | refused | 43576 | 513 | 1 |
| ordered | dense | 43576 | labels | refused | 43576 | 767 | 2 |
| ordered | dense | 43576 | mixed | complete | 43576 | 32258 | 127 |
| ordered | dense | 43575 | trim | refused | 43068 | 513 | 1 |
| ordered | dense | 43575 | saturate | refused | 42136 | 382 | 0 |
| ordered | dense | 43575 | points | refused | 42136 | 382 | 0 |
| ordered | dense | 43575 | labels | refused | 42136 | 382 | 0 |
| ordered | dense | 43575 | mixed | refused | 42136 | 382 | 0 |
| ordered | sparse | 52536 | trim | refused | 46652 | 513 | 43 |
| ordered | sparse | 52536 | saturate | refused | 47160 | 513 | 43 |
| ordered | sparse | 52536 | points | refused | 47160 | 513 | 43 |
| ordered | sparse | 52536 | labels | refused | 47160 | 513 | 43 |
| ordered | sparse | 52536 | mixed | complete | 52536 | 1016 | 127 |
| ordered | sparse | 52535 | trim | refused | 46652 | 513 | 43 |
| ordered | sparse | 52535 | saturate | refused | 47160 | 513 | 43 |
| ordered | sparse | 52535 | points | refused | 47160 | 513 | 43 |
| ordered | sparse | 52535 | labels | refused | 47160 | 513 | 43 |
| ordered | sparse | 52535 | mixed | refused | 46392 | 766 | 85 |

### Weighted queries

Every plan has the same 204-event sum of private meeting optima. Omitted
counts positive explicit decisions removed from Trim. Early counts early closures.
Future counts new addressed or grouped credits before row replacement.

| Plan | cases | events | omitted | early | future |
| --- | --- | --- | --- | --- | --- |
| contact-labels | 28 | 316 | 16 | 20 | 22 |
| contact-mixed | 28 | 316 | 16 | 20 | 22 |
| contact-points | 28 | 316 | 0 | 12 | 6 |
| contact-saturate | 28 | 316 | 0 | 6 | 6 |
| contact-trim | 28 | 316 | 0 | 0 | 0 |

## Compact YAGO with 299,694 triples

Each attempt is one invocation over embedded Rust or HTTP. Class failures
are retained including the nullable fallback. A success requires the typed count.

| Scope | Plan | OK | Invocations | Memory | Timeouts |
| --- | --- | --- | --- | --- | --- |
| classes | contact-trim | 728 | 736 | 8 | 0 |
| classes | contact-saturate | 728 | 736 | 8 | 0 |
| classes | contact-points | 728 | 736 | 8 | 0 |
| classes | contact-labels | 728 | 736 | 8 | 0 |
| classes | contact-mixed | 728 | 736 | 8 | 0 |
| 128 | contact-trim | 64 | 64 | 0 | 0 |
| 128 | contact-saturate | 64 | 64 | 0 | 0 |
| 128 | contact-points | 64 | 64 | 0 | 0 |
| 128 | contact-labels | 64 | 64 | 0 | 0 |
| 128 | contact-mixed | 64 | 64 | 0 | 0 |
| 64 | contact-trim | 64 | 64 | 0 | 0 |
| 64 | contact-saturate | 64 | 64 | 0 | 0 |
| 64 | contact-points | 64 | 64 | 0 | 0 |
| 64 | contact-labels | 64 | 64 | 0 | 0 |
| 64 | contact-mixed | 64 | 64 | 0 | 0 |

### Matched active classes

Use the first embedded attempt only. Changed counts labels with fewer
visits than Trim. Saved totals those visits. Byte ratios divide Trim
by the candidate. Losses are ratios below one.

| Sweep | Plan | Matched | Changed | Saved | Median | Losses | Worst | Early | Direct | Group | Miss |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| row | trim | 81 | 0 | 0 | 1.0000 | 0 | 1.0000 | 0 | 0 | 0 | 0 |
| row | saturate | 81 | 1 | 3 | 0.9998 | 53 | 0.9932 | 1 | 23 | 0 | 36481 |
| row | points | 81 | 1 | 3 | 0.9998 | 53 | 0.9932 | 29 | 29 | 0 | 36453 |
| row | labels | 81 | 36 | 7305 | 0.9998 | 51 | 0.9932 | 76 | 0 | 63 | 29141 |
| row | mixed | 81 | 36 | 7309 | 0.9998 | 51 | 0.9932 | 76 | 19 | 66 | 29137 |
| column | trim | 81 | 0 | 0 | 1.0000 | 0 | 1.0000 | 0 | 0 | 0 | 0 |
| column | saturate | 81 | 1 | 3 | 0.9998 | 53 | 0.9891 | 1 | 22 | 0 | 36946 |
| column | points | 81 | 2 | 4 | 0.9998 | 53 | 0.9891 | 18 | 35 | 0 | 36928 |
| column | labels | 81 | 37 | 7306 | 0.9998 | 51 | 0.9891 | 64 | 0 | 67 | 29617 |
| column | mixed | 81 | 37 | 7310 | 0.9998 | 51 | 0.9891 | 64 | 20 | 69 | 29613 |

### Degree products, 128 MiB

Each plan column gives the number of explicit visits. Two charge columns
are peak bytes. Early, Direct, Group and Miss describe Mixed only.

| Label | Sweep | Events | trim | saturate | points | labels | mixed | Trim-B | Mixed-B | Early | Direct | Group | Miss |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| neighbors-in-in | column | 55602 | 4967 | 4967 | 4967 | 4967 | 4967 | 2202912 | 2202912 | 0 | 0 | 0 | 4325 |
| neighbors-in-in | row | 55602 | 4962 | 4962 | 4962 | 4962 | 4962 | 2489932 | 2520848 | 1 | 0 | 0 | 531 |
| neighbors-in-out | column | 11556 | 642 | 642 | 642 | 642 | 642 | 918736 | 918736 | 0 | 0 | 0 | 0 |
| neighbors-in-out | row | 11556 | 642 | 642 | 642 | 642 | 642 | 918736 | 918736 | 0 | 0 | 0 | 0 |
| neighbors-out-in | column | 66828 | 7179 | 7179 | 7179 | 7179 | 7179 | 1062516 | 1062516 | 0 | 0 | 1 | 5355 |
| neighbors-out-in | row | 66828 | 7179 | 7179 | 7179 | 7179 | 7179 | 1062516 | 1062516 | 0 | 0 | 1 | 5355 |
| neighbors-out-out | column | 11556 | 855 | 855 | 855 | 855 | 855 | 639004 | 646300 | 0 | 0 | 0 | 603 |
| neighbors-out-out | row | 11556 | 866 | 866 | 866 | 866 | 866 | 559384 | 559384 | 0 | 0 | 0 | 224 |
| subClassOf-in-in | column | 2411736 | 78138 | 78138 | 78138 | 78138 | 78138 | 18133732 | 18296652 | 0 | 0 | 0 | 37409 |
| subClassOf-in-in | row | 2411736 | 81634 | 81634 | 81634 | 81634 | 81634 | 19752008 | 19914928 | 0 | 0 | 2 | 74837 |
| subClassOf-in-out | column | 2411736 | 53478 | 53478 | 53478 | 53478 | 53478 | 21983244 | 22146164 | 0 | 0 | 0 | 12749 |
| subClassOf-in-out | row | 2411736 | 53478 | 53478 | 53478 | 53478 | 53478 | 21983244 | 22146164 | 0 | 0 | 0 | 12749 |
| subClassOf-out-in | column | 7394258 | 294535 | 294496 | 294496 | 294341 | 294341 | 24912752 | 25075672 | 1 | 0 | 145 | 253611 |
| subClassOf-out-in | row | 7394258 | 294535 | 294496 | 294496 | 294341 | 294341 | 24912752 | 25075672 | 1 | 0 | 145 | 253611 |
| subClassOf-out-out | column | 7103362 | 165024 | 165024 | 165024 | 165024 | 165024 | 49651512 | 49651512 | 0 | 0 | 0 | 43694 |
| subClassOf-out-out | row | 7103362 | 165228 | 165228 | 165228 | 165228 | 165228 | 47816504 | 47816504 | 0 | 0 | 7 | 124499 |

### Resource measurements for the degree panel

RSS is the per-worker child maximum in bytes. Charge is the highest
admitted path reservation, including interrupted attempts. Rate is
verified requests per wall second over all attempts. The three
quantiles in milliseconds compare only attempts successful in every
arm within the same sweep, surface and budget. They include first requests
and share the filesystem cache. See the protocol for limitations.

| MiB | Mode | Sweep | Plan | OK | Attempts | Memory | Timeouts | RSS | Charge | Matched | Rate | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 128 | ids | row | contact-trim | 16 | 16 | 0 | 0 | 73285632 | 47816504 | 16 | 1.303 | 25.698 | 2394.939 | 2394.939 |
| 128 | http | row | contact-trim | 16 | 16 | 0 | 0 | 73367552 | 47816504 | 16 | 1.349 | 23.345 | 2328.503 | 2328.503 |
| 128 | http | column | contact-trim | 16 | 16 | 0 | 0 | 73744384 | 49651512 | 16 | 1.369 | 17.277 | 2416.291 | 2416.291 |
| 128 | ids | column | contact-trim | 16 | 16 | 0 | 0 | 68354048 | 49651512 | 16 | 1.368 | 21.531 | 2316.387 | 2316.387 |
| 128 | ids | row | contact-saturate | 16 | 16 | 0 | 0 | 68550656 | 47816504 | 16 | 1.221 | 31.084 | 2700.575 | 2700.575 |
| 128 | http | row | contact-saturate | 16 | 16 | 0 | 0 | 80232448 | 47816504 | 16 | 1.190 | 26.112 | 2582.050 | 2582.050 |
| 128 | http | column | contact-saturate | 16 | 16 | 0 | 0 | 76398592 | 49651512 | 16 | 1.044 | 20.801 | 3281.020 | 3281.020 |
| 128 | ids | column | contact-saturate | 16 | 16 | 0 | 0 | 72286208 | 49651512 | 16 | 1.211 | 25.492 | 2567.087 | 2567.087 |
| 128 | ids | row | contact-points | 16 | 16 | 0 | 0 | 70123520 | 47816504 | 16 | 1.261 | 21.945 | 2725.759 | 2725.759 |
| 128 | http | row | contact-points | 16 | 16 | 0 | 0 | 70139904 | 47816504 | 16 | 1.373 | 19.025 | 2376.057 | 2376.057 |
| 128 | http | column | contact-points | 16 | 16 | 0 | 0 | 70615040 | 49651512 | 16 | 1.377 | 21.842 | 2219.495 | 2219.495 |
| 128 | ids | column | contact-points | 16 | 16 | 0 | 0 | 73760768 | 49651512 | 16 | 0.858 | 26.805 | 4596.858 | 4596.858 |
| 128 | ids | row | contact-labels | 16 | 16 | 0 | 0 | 72433664 | 47816504 | 16 | 1.341 | 20.074 | 2302.284 | 2302.284 |
| 128 | http | row | contact-labels | 16 | 16 | 0 | 0 | 67960832 | 47816504 | 16 | 1.392 | 19.821 | 2422.950 | 2422.950 |
| 128 | http | column | contact-labels | 16 | 16 | 0 | 0 | 73613312 | 49651512 | 16 | 1.304 | 20.521 | 2657.088 | 2657.088 |
| 128 | ids | column | contact-labels | 16 | 16 | 0 | 0 | 70942720 | 49651512 | 16 | 1.292 | 20.056 | 2325.454 | 2325.454 |
| 128 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 70385664 | 47816504 | 16 | 1.475 | 19.730 | 2101.575 | 2101.575 |
| 128 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 71188480 | 47816504 | 16 | 1.338 | 28.449 | 2343.699 | 2343.699 |
| 128 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 73744384 | 49651512 | 16 | 1.179 | 27.180 | 2857.125 | 2857.125 |
| 128 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 74579968 | 49651512 | 16 | 1.222 | 19.760 | 2675.072 | 2675.072 |
| 64 | ids | row | contact-trim | 16 | 16 | 0 | 0 | 72810496 | 47816504 | 16 | 0.962 | 51.434 | 3318.593 | 3318.593 |
| 64 | http | row | contact-trim | 16 | 16 | 0 | 0 | 74596352 | 47816504 | 16 | 1.134 | 39.535 | 2829.040 | 2829.040 |
| 64 | http | column | contact-trim | 16 | 16 | 0 | 0 | 74989568 | 49651512 | 16 | 1.208 | 25.054 | 2597.837 | 2597.837 |
| 64 | ids | column | contact-trim | 16 | 16 | 0 | 0 | 69468160 | 49651512 | 16 | 1.090 | 29.444 | 2966.247 | 2966.247 |
| 64 | ids | row | contact-saturate | 16 | 16 | 0 | 0 | 65732608 | 47816504 | 16 | 1.033 | 20.857 | 3252.616 | 3252.616 |
| 64 | http | row | contact-saturate | 16 | 16 | 0 | 0 | 77086720 | 47816504 | 16 | 1.212 | 22.430 | 2767.663 | 2767.663 |
| 64 | http | column | contact-saturate | 16 | 16 | 0 | 0 | 71270400 | 49651512 | 16 | 1.231 | 42.581 | 2444.476 | 2444.476 |
| 64 | ids | column | contact-saturate | 16 | 16 | 0 | 0 | 71106560 | 49651512 | 16 | 1.311 | 21.029 | 2415.511 | 2415.511 |
| 64 | ids | row | contact-points | 16 | 16 | 0 | 0 | 71548928 | 47816504 | 16 | 1.255 | 23.988 | 2520.736 | 2520.736 |
| 64 | http | row | contact-points | 16 | 16 | 0 | 0 | 73351168 | 47816504 | 16 | 1.309 | 25.379 | 2434.398 | 2434.398 |
| 64 | http | column | contact-points | 16 | 16 | 0 | 0 | 74645504 | 49651512 | 16 | 1.219 | 21.027 | 2579.485 | 2579.485 |
| 64 | ids | column | contact-points | 16 | 16 | 0 | 0 | 70107136 | 49651512 | 16 | 1.385 | 19.883 | 2184.165 | 2184.165 |
| 64 | ids | row | contact-labels | 16 | 16 | 0 | 0 | 60932096 | 47816504 | 16 | 1.458 | 17.870 | 2177.072 | 2177.072 |
| 64 | http | row | contact-labels | 16 | 16 | 0 | 0 | 66256896 | 47816504 | 16 | 1.319 | 21.050 | 2404.040 | 2404.040 |
| 64 | http | column | contact-labels | 16 | 16 | 0 | 0 | 71073792 | 49651512 | 16 | 1.343 | 27.639 | 2433.364 | 2433.364 |
| 64 | ids | column | contact-labels | 16 | 16 | 0 | 0 | 69025792 | 49651512 | 16 | 1.210 | 26.170 | 2614.411 | 2614.411 |
| 64 | ids | row | contact-mixed | 16 | 16 | 0 | 0 | 65699840 | 47816504 | 16 | 1.467 | 16.938 | 2310.480 | 2310.480 |
| 64 | http | row | contact-mixed | 16 | 16 | 0 | 0 | 72777728 | 47816504 | 16 | 1.373 | 44.811 | 2416.214 | 2416.214 |
| 64 | http | column | contact-mixed | 16 | 16 | 0 | 0 | 73433088 | 49651512 | 16 | 1.162 | 25.070 | 2782.904 | 2782.904 |
| 64 | ids | column | contact-mixed | 16 | 16 | 0 | 0 | 70123520 | 49651512 | 16 | 1.251 | 22.281 | 2492.122 | 2492.122 |
