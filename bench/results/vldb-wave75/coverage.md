# WDBench full answer coverage

Every run submitted all 2,658 frozen cases once. Only `ok` carries a complete typed bag.

| Outcome | Jena original | Jena mapped | wdoptional IDs | sweep7 IDs | sweep7 HTTP |
| --- | --- | --- | --- | --- | --- |
| `ok` | 1,065 | 1,065 | 1,142 | 1,211 | 1,211 |
| `syntax` | 0 | 0 | 0 | 0 | 0 |
| `unsupported` | 0 | 0 | 0 | 0 | 0 |
| `memory_limit` | 0 | 0 | 799 | 750 | 750 |
| `worker_oom` | 0 | 0 | 67 | 0 | 0 |
| `timeout` | 183 | 183 | 27 | 7 | 4 |
| `client_timeout` | 144 | 136 | 2 | 0 | 0 |
| `oversized_rows` | 810 | 816 | 577 | 645 | 116 |
| `oversized_bytes` | 427 | 429 | 1 | 1 | 533 |
| `unsupported_bnode` | 28 | 28 | 43 | 44 | 44 |
| `transport_error` | 1 | 1 | 0 | 0 | 0 |
| Submitted | 2,658 | 2,658 | 2,658 | 2,658 | 2,658 |
| Typed rows | 8,201,661 | 8,201,720 | 7,262,100 | 8,880,047 | 8,880,047 |
| Empty typed bags | 100 | 100 | 104 | 110 | 110 |
| Materialized ID results, minimum | — | — | 1,763 | 1,901 | — |
| Other ID attempts | — | — | 895 | 757 | — |

For Jena and embedded IDs, `syntax` marks a parse rejection before execution. HTTP also uses this label for other 400 responses. An unsupported feature or query budget refusal can occur at several stages. A worker OOM requires a separate kernel event.

For embedded IDs, typed, blank-node and capped outcomes all require a materialized ID result. The remaining attempts give no such guarantee. A capped HTTP or Jena stream can stop before evaluation ends.

Left only and right only count typed completion on one side. Empty counts matching empty bags. Covered and unknown refer only to the 55-object mapping. These columns partition the same cases as the family columns. Never sum across pairs.

## Same mapped graph

| Left | Right | Match | Mismatch | Left only | Right only | Neither | Matched rows | Empty |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena mapped | wdoptional IDs | 1,010 | 0 | 55 | 132 | 1,461 | 6,702,075 | 99 |
| Jena mapped | sweep7 IDs | 1,065 | 0 | 0 | 146 | 1,447 | 8,201,720 | 100 |
| Jena mapped | sweep7 HTTP | 1,065 | 0 | 0 | 146 | 1,447 | 8,201,720 | 100 |
| sweep7 HTTP | sweep7 IDs | 1,211 | 0 | 0 | 0 | 1,447 | 8,880,047 | 110 |
| wdoptional IDs | sweep7 IDs | 1,142 | 0 | 0 | 69 | 1,447 | 7,262,100 | 104 |

Matching bags by subset, with selected counts in parentheses.

| Left | Right | Single BGP (280) | Multi BGP (681) | OPTIONAL (498) | Paths (660) | C2RPQ (539) | covered (2,573) | unknown (85) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena mapped | wdoptional IDs | 203 | 162 | 100 | 390 | 155 | 980 | 30 |
| Jena mapped | sweep7 IDs | 203 | 162 | 100 | 400 | 200 | 1,035 | 30 |
| Jena mapped | sweep7 HTTP | 203 | 162 | 100 | 400 | 200 | 1,035 | 30 |
| sweep7 HTTP | sweep7 IDs | 203 | 165 | 101 | 408 | 334 | 1,178 | 33 |
| wdoptional IDs | sweep7 IDs | 203 | 162 | 100 | 397 | 280 | 1,109 | 33 |

## Original HDT against mapped graph

| Left | Right | Match | Mismatch | Left only | Right only | Neither | Matched rows | Empty |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena original | Jena mapped | 1,063 | 0 | 2 | 2 | 1,591 | 8,201,648 | 100 |
| Jena original | wdoptional IDs | 1,010 | 0 | 55 | 132 | 1,461 | 6,702,016 | 99 |
| Jena original | sweep7 IDs | 1,065 | 0 | 0 | 146 | 1,447 | 8,201,661 | 100 |
| Jena original | sweep7 HTTP | 1,065 | 0 | 0 | 146 | 1,447 | 8,201,661 | 100 |

Matching bags by subset, with selected counts in parentheses.

| Left | Right | Single BGP (280) | Multi BGP (681) | OPTIONAL (498) | Paths (660) | C2RPQ (539) | covered (2,573) | unknown (85) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena original | Jena mapped | 203 | 161 | 100 | 400 | 199 | 1,033 | 30 |
| Jena original | wdoptional IDs | 203 | 161 | 100 | 391 | 155 | 980 | 30 |
| Jena original | sweep7 IDs | 203 | 161 | 100 | 401 | 200 | 1,035 | 30 |
| Jena original | sweep7 HTTP | 203 | 161 | 100 | 401 | 200 | 1,035 | 30 |

## Earlier failure outcomes

| Prior | Prior status | Later | Cases | Typed | Capped | Budget | OOM | Deadline | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wdoptional IDs | `memory_limit` | sweep7 IDs | 799 | 57 | 58 | 684 | 0 | 0 | 0 |
| wdoptional IDs | `worker_oom` | sweep7 IDs | 67 | 7 | 5 | 54 | 0 | 1 | 0 |
| wdoptional IDs | `timeout` | sweep7 IDs | 27 | 5 | 10 | 9 | 0 | 2 | 1 |
| wdoptional IDs | `client_timeout` | sweep7 IDs | 2 | 0 | 0 | 2 | 0 | 0 | 0 |

## Inputs

Budgets are MiB of cache, query memory and worker cgroup, or Java heap. The last two columns show SHA-256 prefixes.

| Run | Budgets | Rayon threads | Pack | Worker |
| --- | --- | --- | --- | --- |
| Jena original | heap 1,536 | — | b5ead0fdf984 | 56071cc8869c |
| Jena mapped | heap 1,536 | — | e98c84dc0dfa | 2ecc712baae4 |
| wdoptional IDs | 6,144 / 1,024 / 12,288 | 4 | d9e85bcbaa77 | 2c2bdb5df8a0 |
| sweep7 IDs | 6,144 / 1,024 / 12,288 | 4 | e94e18de5e54 | f21f81172fb5 |
| sweep7 HTTP | 6,144 / 1,024 / 12,288 | 4 | 9e058f60dd31 | 5da3f075cc89 |

Scope SHA-256 `e6711f32c78f8d80119dce1f0ccd57d22b247b40771b1bdd6b72d066e6811986`.
