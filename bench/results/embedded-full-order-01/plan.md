# Original-order embedded experiment

Use the pinned full 2,658 request roster from prepare.py, ordered by
SHA-256 of the category/number key. Run two independent persistent
readers of the same build, alternating first position for successive
requests. Keep OS file caches warm. No overlapping requests. Reader
initialization is excluded. No auxiliary saved guard mask. Query
budget 16 MiB with spilling and shared graph target 128 MiB per process.
Two-second request deadline including the ID consumer. Accept only ok.
A fresh process pair follows the smoke test.

Both arms stream 1,024-row star batches when supported and fall back to
general raw ID evaluation only on a decline before output. Materialized
fallback results, including their memory and time limits, stay in the
denominator. Numeric variable order. Ordered SHA-256 plus an additive
screen for order differences. Neither comparison replaces an independent
answer reference. Preserve all disagreements, timeouts and errors.
Record guard admission and use in the experimental arm. No automatic
retry for a slow query. All runtime commands local.
