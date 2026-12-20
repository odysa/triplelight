# WDBench gate answer coverage

Every run submitted all 30 frozen cases once. Only `ok` carries a complete typed bag.

| Outcome | Jena original | Jena mapped | wdoptional HTTP | wdoptional IDs | sweep4 HTTP | sweep4 IDs | sweep7 HTTP | sweep7 IDs |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `ok` | 13 | 13 | 13 | 13 | 13 | 13 | 13 | 13 |
| `syntax` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `unsupported` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `memory_limit` | 0 | 0 | 9 | 9 | 8 | 8 | 8 | 8 |
| `worker_oom` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `timeout` | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| `client_timeout` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 |
| `oversized_rows` | 8 | 8 | 2 | 8 | 2 | 9 | 2 | 9 |
| `oversized_bytes` | 6 | 6 | 6 | 0 | 7 | 0 | 7 | 0 |
| Submitted | 30 | 30 | 30 | 30 | 30 | 30 | 30 | 30 |
| Typed rows | 65,701 | 65,701 | 65,701 | 65,701 | 65,701 | 65,701 | 65,701 | 65,701 |
| Empty typed bags | 3 | 3 | 3 | 3 | 3 | 3 | 3 | 3 |
| Materialized ID results, minimum | — | — | — | 21 | — | 22 | — | 22 |
| Other ID attempts | — | — | — | 9 | — | 8 | — | 8 |

For Jena and embedded IDs, `syntax` marks a parse rejection before execution. HTTP also uses this label for other 400 responses. An unsupported feature or query budget refusal can occur at several stages. A worker OOM requires a separate kernel event.

For embedded IDs, typed, blank-node and capped outcomes all require a materialized ID result. The remaining attempts give no such guarantee. A capped HTTP or Jena stream can stop before evaluation ends.

Left only and right only count typed completion on one side. Empty counts matching empty bags. Covered and unknown refer only to the 55-object mapping. These columns partition the same cases as the family columns. Never sum across pairs.

## Same mapped graph

| Left | Right | Match | Mismatch | Left only | Right only | Neither | Matched rows | Empty |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena mapped | wdoptional HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena mapped | wdoptional IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena mapped | sweep4 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena mapped | sweep4 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena mapped | sweep7 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena mapped | sweep7 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| wdoptional HTTP | wdoptional IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| sweep4 HTTP | sweep4 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| sweep7 HTTP | sweep7 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| wdoptional HTTP | sweep4 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| wdoptional IDs | sweep4 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| wdoptional HTTP | sweep7 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| wdoptional IDs | sweep7 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |

Matching bags by subset, with selected counts in parentheses.

| Left | Right | Single BGP (6) | Multi BGP (6) | OPTIONAL (6) | Paths (6) | C2RPQ (6) | covered (30) | unknown (0) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena mapped | wdoptional HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena mapped | wdoptional IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena mapped | sweep4 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena mapped | sweep4 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena mapped | sweep7 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena mapped | sweep7 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| wdoptional HTTP | wdoptional IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| sweep4 HTTP | sweep4 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| sweep7 HTTP | sweep7 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| wdoptional HTTP | sweep4 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| wdoptional IDs | sweep4 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| wdoptional HTTP | sweep7 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| wdoptional IDs | sweep7 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |

## Original HDT against mapped graph

| Left | Right | Match | Mismatch | Left only | Right only | Neither | Matched rows | Empty |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena original | Jena mapped | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | wdoptional HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | wdoptional IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | sweep4 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | sweep4 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | sweep7 HTTP | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |
| Jena original | sweep7 IDs | 13 | 0 | 0 | 0 | 17 | 65,701 | 3 |

Matching bags by subset, with selected counts in parentheses.

| Left | Right | Single BGP (6) | Multi BGP (6) | OPTIONAL (6) | Paths (6) | C2RPQ (6) | covered (30) | unknown (0) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Jena original | Jena mapped | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | wdoptional HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | wdoptional IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | sweep4 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | sweep4 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | sweep7 HTTP | 3 | 2 | 2 | 3 | 3 | 13 | 0 |
| Jena original | sweep7 IDs | 3 | 2 | 2 | 3 | 3 | 13 | 0 |

## Earlier failure outcomes

| Prior | Prior status | Later | Cases | Typed | Capped | Budget | OOM | Deadline | Other |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| wdoptional HTTP | `memory_limit` | sweep4 HTTP | 9 | 0 | 1 | 8 | 0 | 0 | 0 |
| wdoptional IDs | `memory_limit` | sweep4 IDs | 9 | 0 | 1 | 8 | 0 | 0 | 0 |
| wdoptional HTTP | `memory_limit` | sweep7 HTTP | 9 | 0 | 1 | 8 | 0 | 0 | 0 |
| wdoptional IDs | `memory_limit` | sweep7 IDs | 9 | 0 | 1 | 8 | 0 | 0 | 0 |

## Inputs

Budgets are MiB of cache, query memory and worker cgroup, or Java heap. The last two columns show SHA-256 prefixes.

| Run | Budgets | Rayon threads | Pack | Worker |
| --- | --- | --- | --- | --- |
| Jena original | heap 1,536 | — | 1ba785839022 | 56071cc8869c |
| Jena mapped | heap 1,536 | — | 29c83a661e63 | 2ecc712baae4 |
| wdoptional HTTP | 6,144 / 1,024 / 12,288 | 4 | bd5aff7511de | 9ae2bd25fb45 |
| wdoptional IDs | 6,144 / 1,024 / 12,288 | 4 | bd5aff7511de | 2c2bdb5df8a0 |
| sweep4 HTTP | 6,144 / 1,024 / 12,288 | 4 | 88639db8517b | 24389a595e07 |
| sweep4 IDs | 6,144 / 1,024 / 12,288 | 4 | 88639db8517b | 1598bb3c3343 |
| sweep7 HTTP | 6,144 / 1,024 / 12,288 | 4 | 42a0b28f6759 | 5da3f075cc89 |
| sweep7 IDs | 6,144 / 1,024 / 12,288 | 4 | 42a0b28f6759 | f21f81172fb5 |

Scope SHA-256 `e6711f32c78f8d80119dce1f0ccd57d22b247b40771b1bdd6b72d066e6811986`.
