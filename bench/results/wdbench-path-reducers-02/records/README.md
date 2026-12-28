# Six WDBench cases on the merged path-reduction revisions

[Results](RESULTS.md) gives the decision, denominators and any supported
contrasts. [Experiment metadata](experiment.json) pins the merged commits
and trees. The six cases are a fixed, selected panel. Inference to the
full corpus, another data set or a default configuration requires other
evidence. All reducer settings remain opt-in.

## Reproduce the arithmetic

From the packet directory use Python 3.12 and the standard library. First
compare the SHA-256 of the manifest with a value obtained independently.
The contents of a packet cannot authenticate their own origin.

```sh
printf '%s  SHA256SUMS\n' "$PUBLIC_PIN" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --pin "$PUBLIC_PIN" --self-test
```

The reader reconstructs assignment order, checks calls and diagnostic
budgets, reconciles session outcomes and regenerates every table byte for
byte. Its self-test tries 21 alterations in memory. Exit 0 indicates a
verified complete panel, 2 a verified withheld panel and 1 an invalid
packet or failed write. Add `--output NEW_DIRECTORY` for expanded tables
in a fresh directory outside the packet. On a complete panel this also
writes full precision clocks, four primary comparisons and individual
pair, block and sensitivity records. Default operation makes no writes.

## What was compared

- **Main** used merged #765. **Unset**, **chain**, **group**, **power** and
  **all** used merged #766. The environment variable `TL_PATH_REDUCE` was
  absent on main and unset. The other settings pass the arm name in lower
  case. Main versus all includes any build effect. Main versus unset
  checks build differences with the flag absent. Unset versus all changes
  the flag within one build. The single-operator settings help separate
  their individual contributions.
- The three targets were costly common matches in earlier sweeps.
  `paths/216` tests a required first edge with chain, `c2rpqs/222` tests
  finite alternative multiplicity with power and `paths/213` tests repeated
  middle-key probes with group. The short controls were selected by
  structural class and seeded digest order among earlier verified cases.
  They are `multiple_bgps/677`, `paths/10` and `c2rpqs/117`. Selection by
  prior cost permits regression toward the mean. Control latencies may
  change through different preceding work in the same process.
- One Linux boot and one mapped store covered both builds. Six files held
  1,253,567,798 triples in 26,451,598,094 bytes. The workers saw eight
  logical CPUs and used four Rayon threads. They ran with a 12 GiB cgroup,
  swap disabled, a 6 GiB cache and a 1 GiB query budget. The query limit
  was 60 seconds with two seconds of supervisor grace. Startup had 300
  seconds. The result caps were 100,000 rows and 32 MiB.
- HTTP used `--disk --no-stats`. Embedded Rust used the mapped disk
  snapshot with raw IDs. Both APIs ran without planner statistics and
  with the wide options disabled. Statistics-ready configurations may
  select different plans.

## Reference scope and operator evidence

The frozen V3 reference covers 1,249 of 2,658 WDBench identities, leaving
1,409 without this check. All six panel cases are covered, four by direct
Jena results and two by supplementary results. There was no fresh Jena
run or competitor measurement. Reference checks compare typed result
bags including multiplicities and unbound cells. The same six expected
fingerprints agree with a record drawn from 22 prior sweeps. Agreement
with that record and V3 does not constitute two independent oracles.

The untimed diagnostic used six cases in each of twelve sessions. All
72 results matched. The three operators each admitted their designated
case under their own setting and under all, once per interface. These
12 admissions and the 60 no-event calls are checked in
`diagnostic.json.gz`. The diagnostic stores session durations and resource
charges. It has no native or wall query durations. The private review
reconstructs typed diagnostic bags from retained responses. For timing
it checks the recorded typed fingerprints. Per-request tracing was off
during timing. The requested flag alone cannot prove dispatch for an
individual timed call.

Both compressed ledgers are single gzip members containing canonical
JSON with session, call and activation arrays. They retain public case
labels, ordinal positions, counters, durations and categorical grades.
Query text, answer contents and fingerprints, absolute timestamps,
machine identifiers and private receipt digests are omitted. The public
reader checks the internal consistency of recorded decisions. Verifying
source data, rerunning queries and checking the result contents require
the original materials. Small per-case cells and public case labels can
still be linked to other observations. The projection gives no anonymity
guarantee.

## Assignment, clocks and failure accounting

[Order](schedule.json) contains twelve diagnostic and 72 timing sessions.
Two six-row Williams squares use the fixed seed `wd-path-reduce-152-r1`.
Each label occupies each position once and each ordered pair of distinct
labels appears once as neighbors across the six rows of each square.
Arm order and case order reverse for HTTP. The starting API alternates by
block. Each timing session starts a fresh worker, issues six cases and
immediately repeats that order. All slots remain in the ledger after a
failure or interruption.

The first pass is labelled `cold`. A zero resident-page check followed
eviction of the six store files before each session. Startup and earlier
requests can warm the first pass. Repeat reuses the same process with
no eviction. Neither label establishes per-query page residency.

Embedded Rust `ids` includes parsing, planning, execution and ID
visitation. Typed export is separate. Loopback `http` spans a fresh POST
through the last response byte. The surrounding wall duration measures
additional work. Keep APIs and passes separate.

[Denominators](tables/denominators.tsv) accounts for 864 timing assignments
across 144 cells with six blocks each. The frozen `issued` counter includes
every position except explicit `unissued`. A torn, rejected or unknown
record can count as issued without proving execution. Typed counts
completed typed results. Matched counts agreement with the expected
answer. Supported counts matches in a closed single-worker session,
including flagged sessions for eligibility accounting. Healthy counts
assignments in fully accepted sessions. [Exceptions](tables/exceptions.tsv)
keeps every call with a failed check, missing or zero duration, or unhealthy
session, including affected neighbors. [Totals](summary.json) retains all
status categories plus any phase-level stop stage and reason. Withheld panels keep this accounting but supply no
qualified performance estimates. An invalid input fails review entirely.

## Estimators on a complete panel

- The latency table reports nearest-rank p50, p95 and p99 over 36 calls
  per API, pass and setting. The p99 is the maximum. CPU charge is in
  microseconds. Native and wall durations are nanoseconds. The cases
  table gives the sum, minimum, nearest-rank p50 and maximum separately
  for each six-call cell. Here the third smallest value is p50.
- Throughput divides 72 matches by the sum of six session durations per
  API and setting across both passes. The inner interval includes startup,
  checking and teardown. The outer interval also covers supervision. Peak
  bytes are the largest worker cgroup high-water charge including file
  pages. They do not isolate operator heap use.
- For each block divide the baseline sum of native durations by the
  candidate sum on the same subset. The headline is the geometric mean
  of six block ratios. Above one favors the candidate. The four primary
  comparisons are main over all on the three targets by API and pass.
  Omission ranges drop one block at a time. Other rows omit one target,
  restrict to controls, use all six cases or show one case at a time.
  Position splits report the geometric mean when each arm ran first.
- The contrasts table contains 576 comparisons over twelve arm pairs,
  twelve case subsets, two APIs and two passes. Wins, ties and losses
  compare sums within blocks. Strict 1.5× flags compare individual calls
  by integer cross multiplication. Every positive candidate duration
  increase from 1,728 matched pairs is in the regressions table, across
  both APIs and passes. Calls recur across contrasts. The number of
  contrasts cannot be interpreted as independent sample size.
- The 48 expanded carry records bound order effects on targets using
  slot, previous arm and API including block boundaries, separable factors
  or their joint exposure. With unmatched count `w` and cap `c`, divide
  and multiply the observed ratio by `c^(w / 6)`. These are descriptive
  sensitivities under a multiplicative model. They provide no confidence
  level or causal identification.

## Comparing separate panels

An earlier diagnostic on different revisions passed eight of twelve
required admissions and blocked timing. Preserve that failure separately.
An earlier completed study used a different pair of pre-merge revisions.
For comparison, display each study's own main/all and unset/all ratios,
control regressions and completion denominators side by side, with its
revisions and API and pass labels. Keep the boots separate. Do not pair
by block number, pool calls or compute a cross-boot speedup. A change in
the sign of a short-control effect merits investigation within a fresh
controlled design.
