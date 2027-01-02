Reuse the final binary and pinned 27 trees from embedded-link-pages-01.
Control short-only split 4096, static 256 short slots + 512 keys with
8192 reusable IDs and original 4096 short slots + the same pool.
Hypothesis: under the original 96 KiB table budget, replacing 3840
short entries with 88 KiB for longer postings preserves 137/138.
Check regressions on short-only keys, per-query reservations, throughput,
deadline tails and paired digests. Same 16 MiB request, 2s deadline,
three rotations. Per-query workspace can still increase on long hits.
