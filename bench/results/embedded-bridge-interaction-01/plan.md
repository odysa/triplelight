# Endpoint memo × fixed-leaf lookup

Use the original /151 and /435 requests. Compare the same release binary
in four independently initialized configurations. Reserve 4,096 endpoint
slots in all four. Fix the 1 MiB query budget, 128 MiB graph target, and
full ID consumer from the independent reference audit. Use warm local
filesystem state, one request at a time and four rotated passes so each
mode occupies each position once per query. No weight precomputation.
The cases have already informed both designs.

- one uses one value per key and ordinary star lookup
- split shares complete suffixes and uses ordinary star lookup
- point keeps one value per key and uses the single-leaf operator
- both combines the two experimental features

Check every full ordered digest against the lexical audit, report peak
tracked memory, RSS, spills, first response, completion and elapsed time.
Count timeouts as failures and include time in throughput. Estimate the
multiplicative interaction per query as t_both*t_one/(t_point*t_split)
using median completed times only if all four methods always complete.
A ratio above one indicates overlapping savings. Also retain a two
second panel to measure progress and count fully completed answers.

Repeat the four-way 120 s rotation on the remaining eight exact chains,
including all three P17/P297 cases with previous regressions. Use the same
four passes and report each query even if it returns zero results.
