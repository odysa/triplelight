# A prospective within-build crossover for paths/10

**Frozen proposal, unrun.** This is a follow-up chosen after inspecting the selected six-case panel. It cannot revise that panel's registered decision. The only input available here was the public merged packet. No existing worker, binary, supervisor or original registration has been changed or exercised. The schedule and projected-ledger scorer are ready for a runner that can vary the primer and repeat just the two probes.

## Question

Does enabling the merged reducers increase the cost of the first `paths/10` call more when the preceding request is `c2rpqs/222` than when the preceding request is `c2rpqs/117`? Hold the probe at **request two** in every process. The earlier six-case study placed every probe with a preceding `c2rpqs/222` in positions 4 through 6. Each different prefix occurred only once per API.

Use merged #766 only. The binary within each API is fixed. Cross three flag settings (absent, `power`, `all`) with two preceding requests in a fresh worker. P denotes `c2rpqs/222`, where power was admitted in the prior diagnostic. R denotes the short `c2rpqs/117`, with no admission there. R is an active control. It can warm data too. The two primers can differ in footprint, work and duration. The trial can test dependence on this prior request. It cannot establish a particular page-cache, allocator, CPU-state or layout mechanism. It excludes #765 and makes no between-build estimate.

## Sessions and acceptance

- Reuse the merged study's flags, APIs, disk and no-statistics options, store, typed bag and historical references, result caps, cgroup and thread limits, startup and query deadlines, and independent supervision checks. See the numeric settings in `frozen/registration.json`. Bind actual binary, store, references and runner hashes in the execution record before starting. The public packet omits those private identities.
- Keep one machine and boot. Evict the same six store files and verify zero resident pages before each fresh worker. No eviction, restart or unrecorded request may occur within a session. Check every response, including primers. Keep the native definitions separate for embedded IDs and loopback HTTP.
- First run six traced gate sessions, once per arm and API, each issuing P, R, `paths/10` and `multiple_bgps/677` in that order. All 24 answers must agree. Require one power admission on P under each of `power` and `all` per API, with matching counters and event budgets, four admissions total. Require zero events elsewhere. No query clocks enter the gate.
- Turn tracing off for timing. Run the exact order in `frozen/schedule.json`. In each of 72 sessions the first pass is **assigned primer, paths/10, multiple_bgps/677**. The second pass is **paths/10, multiple_bgps/677** in that same worker. There are five calls per session. The primer is paid once, and one intervening control separates the two probes. A second P call would change this experiment.
- Keep the existing session and call field vocabulary. Map each schedule row's `cases` to its first pass and `repeat_cases` to its second. The continuous index in `frozen/assignments.tsv` disambiguates the within-pass ordinal reset. The original six-case schedule reader would reject this new design. Its public packet does not certify variable-length pass support. If the controller cannot send exactly these lists, an adapter and new external execution audit are needed before any measurements.
- Preserve all 24 gate and 360 timing assignments, including unissued calls, failures and affected neighbors. The 360 timing calls comprise 72 primers and 144 calls apiece to the two probes. An unhealthy session, wrong answer, broken admission gate, missing or nonpositive primary clock, restart, order violation or incomplete phase withholds **all** estimates. A failed gate stops timing. No outcome-based replacement, extra blocks, outlier removal or selective API reporting.

## Ordering

The seed is `coldpath204-v1`. The six arm and primer combinations are treatments. Six blocks per API use a Williams square with base row 0, 1, 5, 2, 4, 3 and cyclic shifts. A fixed digest order chooses the first column labeling covering all four combinations of baseline-first and candidate-first order across the two primer pairs, for each candidate. The selection uses only labels. The order of APIs alternates by block, with the treatment sequence reversed for HTTP.

Each treatment occurs once in every within-API position, three times in each half of the twelve-session block, and once before each other treatment as an adjacent predecessor within API rows. Each pair has three blocks in each temporal order. Cross-block predecessors and elapsed time are still relevant. The two APIs share this schedule and require separate estimates.

## Frozen arithmetic

For one API and one block, let U be time with the flag absent and A time with `all`. The subscript denotes the preceding primer. The two primary estimates are the six-block geometric means of the following first-probe interaction, one estimate per API.

```text
D_b = (A_P / U_P) / (A_R / U_R)
    = (A_P × U_R) / (U_P × A_R)
```

A geometric mean above one indicates a larger relative cost of enabling `all` after P. Also report the geometric means of U_P / A_P and U_R / A_R. A penalty after P requires U_P / A_P below one. The interaction alone can increase if the flag helps after R. Count exact ties using cross-products. Keep all six block values, signed nanosecond differences, the mean of (A_P − U_P) − (A_R − U_R), omission ranges and three-versus-three order splits within each primer. Retain every loss and the strict flag 2 × candidate > 3 × baseline. No significance, equivalence, default-policy or release test is implied.

Repeat the calculation descriptively for `power` in place of `all`, the second pass and the other control. Give CPU and surrounding wall ratios as supporting measurements, and retain total primer clocks per condition. The gate establishes that admission is possible on these inputs. Individual timing calls remain untraced.

## Replay and scale

The [workload proxy](tables/budget_proxy.tsv) reweights prior timing calls. Each mode and flag keeps one copy of the six old first-pass P and R wall clocks, two copies of the old cold and repeat clocks of both probes, and twice the original six startup and residual outer intervals. This gives 852.09 seconds of historical costs for the **timing phase only**, about 14.2 minutes, with 12 unreduced P assignments and no other expensive unreduced target. Eviction, fresh auditing, gates, changed prefixes and new platform behavior can change the cost. This is planning arithmetic.

From the checkpoint directory, verify the manifest first and use the independent registration digest supplied with the checkpoint.

```sh
nice -n 18 python3.12 -IBS -Werror freeze.py check frozen
nice -n 18 python3.12 -IBS -Werror score.py --self-test
```

A future execution can project its closed phase ledgers as canonical gzip JSON in the same public session, call and activation vocabulary. For that new schedule only, the offline reader is invoked with `score.py frozen REGISTRATION_SHA256 PROJECTED_PHASE_DIRECTORY`. It expects `diagnostic.json.gz` and `timing.json.gz` and writes estimates to standard output only on complete acceptance. It checks projected evidence and cannot authenticate the host, upstream typed answers, configuration or provenance. Retain the untouched execution ledgers and assignment failures independently. The self-test uses synthetic integers only.
