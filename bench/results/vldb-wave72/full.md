# WDBench full answer coverage

Every run submitted all 2,658 frozen cases once. Only `ok` carries a complete typed bag.

| Outcome | wdoptional IDs |
| --- | --- |
| `ok` | 1,142 |
| `syntax` | 0 |
| `unsupported` | 0 |
| `memory_limit` | 799 |
| `worker_oom` | 67 |
| `timeout` | 27 |
| `client_timeout` | 2 |
| `oversized_rows` | 577 |
| `oversized_bytes` | 1 |
| `unsupported_bnode` | 43 |
| Submitted | 2,658 |
| Typed rows | 7,262,100 |
| Empty typed bags | 104 |
| Materialized ID results, minimum | 1,763 |
| Other ID attempts | 895 |

For Jena and embedded IDs, `syntax` marks a parse rejection before execution. HTTP also uses this label for other 400 responses. An unsupported feature or query budget refusal can occur at several stages. A worker OOM requires a separate kernel event.

For embedded IDs, typed, blank-node and capped outcomes all require a materialized ID result. The remaining attempts give no such guarantee. A capped HTTP or Jena stream can stop before evaluation ends.

No second run was supplied for comparison.

## Inputs

Budgets are MiB of cache, query memory and worker cgroup, or Java heap. The last two columns show SHA-256 prefixes.

| Run | Budgets | Rayon threads | Pack | Worker |
| --- | --- | --- | --- | --- |
| wdoptional IDs | 6,144 / 1,024 / 12,288 | 4 | d9e85bcbaa77 | 2c2bdb5df8a0 |

Scope SHA-256 `e6711f32c78f8d80119dce1f0ccd57d22b247b40771b1bdd6b72d066e6811986`.
