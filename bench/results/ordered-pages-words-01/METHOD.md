# Measurement and verification

## Population and admission

Each of 40 actions has four equivalent request forms. Each form returns a deterministic ordered bag of fixed-width IRIs. Before pagination, one form per action accounts for 587,273 positive rows in total. At width 32 this gives 586,033 legal full-page starts. The three panels share the same graph and request forms. The chosen offsets and number of draws vary.

| Panel | Requests per sweep | Diagnostic calls | Timed calls | Failures | Unlaunched | Slower pairs |
|---|---:|---:|---:|---:|---:|---:|
| Random | 320 | 6,400 | 64,000 | 0 | 0 | 25,630 |
| Stress | 160 | 3,200 | 32,000 | 0 | 0 | 13,553 |
| Deep | 160 | 3,200 | 32,000 | 0 | 0 | 12,067 |

An independent verifier admitted each panel separately. The original enrollment fixed the build, the six store files, the host boot, the harness, the order and the request roster. The verifier checked executable and store digests, controller and session receipts, process exits, diagnostics, deadlines and every response. It rejected substitutions, missing calls and incomplete frames. Each panel passed with all requests present.

The public [admission summary](measurements/admission.json) records those findings and the SHA-256 of the candidate’s combined source patch. The normalized packet retains the experimental factors and relative durations needed to score the study. It omits machine and process identities, absolute clocks, local paths, raw logs, database identifiers and response bodies. Replay checks consistency against the recorded evidence. It cannot independently recover the original system state or establish custody of a private binary.

## Answer boundary

The original verifier reconstructed the complete positive tuples from fixed inputs and checked all 160 complete-query typed commitments against archived Jena ARQ 5.4.0 results. It derived pages by slicing the complete ordered answers. The paginated references were checked against the request texts and transport fixtures. No new ARQ execution of the sliced queries is claimed.

Every returned page had exactly 32 rows and 6,373 JSON bytes. Validation required the same variable order, bound URI values, row order and multiplicities. The native interface also had to report 32 rows. HTTP had to return status 200 and `application/sparql-results+json`. Exact response-byte equality was an additional transport check. The public replay verifies the two SHA-256 commitments for the ordered term stream and the complete response bytes, the lengths, the row counts and the appropriate transport fields. It does not infer equivalence from result cardinality alone.

The extraction joined each archived sample with the prescribed panel, API, arm, block, sweep and ordinal. It verified sample-file digests against the admitted phase indexes and checked the exact order, success fields, clock bounds, body sizes and answer digests. It retained one reference per call into a dictionary of identical transport receipts. All calls for a given public request had to agree before forming the [answer table](measurements/answers.tsv). There are 159 distinct page answers and 318 transport receipts across 640 assignments. Equivalent forms repeat, and random draw two for action 37 is also the last complete page.

The retained answer table agrees byte for byte with the independently derived table from the source packet. The same check covers selected offsets and modeled remap counts.

| Commitment | SHA-256 |
|---|---|
| Ordered page answers | `eb1706e9cfbf84868875c5ca95741dad1a31bc2b392d8a74df77c7ec1c1d7792` |
| Selection and work | `f3b38690b1e9411d5a187099bd50c6b860c8105d460c582f7594e3c346c9dbe5` |

## Intervention and activation

One candidate executable per API served every arm and panel. Each process used the one-thread Rayon setting, a fresh copy of the same store and the 128 MiB benchmark cache setting. A had all experimental selectors absent. C, W, D and S used `TL_BRIDGE=bits-few` and `TL_ORDERED_PROJECT=1`. Their `TL_GROUP_PROJECT` settings were `page-clip`, `page-wire`, `page-word` and `page-clip`, respectively. The sham label S never selected an engine implementation.

Separate diagnostic sessions ran in the original order, twice through each roster. Each expected marker sequence and its counts had to agree with the fixed geometry. The verifier checked input orientation, slot and group counts, direction, matching cells, positive rows, visits, active prefixes, encoded terms, page rows and opened runs. For the two word modes it also checked the entire goal span, including zero words. When deferral activated, the mapped count was the total length of every complete event prefix touching the page. A prefix contributing one row could require ordering many bits.

| Arm | Required observation on these inputs |
|---|---|
| A | No optimization marker |
| C and S | Bridge followed by clip |
| W | Bridge, wire and clip |
| D, 39 direct actions | Bridge, word, defer and clip |
| D, transposed action 25 | Bridge, word and clip with goal span 122 |

A complete bridge alone would have counted as nonactivation and stayed in the denominator. A missing bridge, partial consumer sequence, incorrect count or unmatched sham refusal would have invalidated the comparison. All diagnostic requests produced the complete expected sequence. The public records retain these outcomes. The actual traces were disabled for timed requests. Neither the branch taken on a timed call nor cache hit rates are observable from its receipt.


## Assignment and clocks

The request roster for each diagnostic sweep is sorted by ordinal. Each timed session uses the same permutation twice. The first sweep has index 0, the repeat has index 1. Each session starts a fresh process. A single controller runs sessions serially on one macOS boot, with Rust leading each even block and HTTP each odd block.

| Block | Rust order | HTTP order |
|---:|---|---|
| 0 | ACSWD | DWSCA |
| 1 | DWSCA | ACSWD |
| 2 | CWADS | SDAWC |
| 3 | SDAWC | CWADS |
| 4 | WDCSA | ASCDW |
| 5 | ASCDW | WDCSA |
| 6 | DSWAC | CAWSD |
| 7 | CAWSD | DSWAC |
| 8 | SADCW | WCDAS |
| 9 | WCDAS | SADCW |

This Williams design has five adjacent reversal pairs. Each treatment occupies each position twice per API, once with each leading API. Each ordered within-API predecessor edge occurs twice. The last arm of the leading API starts the following API. These marginal balances leave room for interactions among time, preceding work and order. In particular the leading API changes with the reversal.

For an assigned ordinal, the action is `(ordinal % 160) // 4` and the form is `"tirs"[ordinal % 4]`. Random ordinals 0–159 use draw one and 160–319 use draw two. Other panels have just one set of 160. For mirror pair `j = block // 2`, rotate the 40 frozen schedule ranks left by `8*j`. For original rank `i`, choose the form order from `tisr, irts, rsit, stri` by `(i+j) % 4`. In the random panel, order the draws by `(i+j+half) % 2` for half 0 then half 1. A mirror pair shares this complete roster across all arms and both APIs.

* **Embedded Rust** uses the native ID interface in passes mode with a fresh database at base 0. Its query clock excludes result destruction, export and validation. We report destruction cost separately and repeat each full comparison with that duration included.
* **HTTP** uses serial form-encoded POST requests to `/sparql` on loopback. The clock begins before creating each fresh connection and ends after reading the complete response body. Closing and validation happen afterward. The TCP readiness check sends no query. The server uses a disk-mode store.
* **Session** wall time includes scratch copy, setup, readiness, export, checks and teardown. The outer dispatch wrapper has its own clock. The logged readiness duration comes from the engine and excludes time before it starts. Peak resident bytes are the Darwin `wait4` high-water mark for the engine process. Normal completion requires a zero native exit or deliberate HTTP shutdown following all responses.
* **Guards** include deadline and boot checks, at least eight billion free bytes before each launch, a 32 MiB body limit, 60 seconds to HTTP readiness, a 120-second HTTP socket timeout, 150 seconds per session step and up to 1,800 seconds per worker. Neither the launch checks nor the assigned order guarantee processor isolation. Verifying and copying the store can warm the OS cache before the first query.

## Comparison rules

Use one panel, API and sweep at a time. W/C, D/W and D/C are the principal contrasts. S/C compares identical implementations. W/S and D/S use the alternative clip label. C/A, S/A, W/A and D/A compare with the ordinary configuration. No sham duration is subtracted.

For each ordered pair X/Y and block, sum the clocks of X for each action over its four forms and assigned starts. Divide by the corresponding sum for Y. Take the geometric mean of these action ratios, then the geometric mean over all ten blocks. This equal-action estimate gives a small action as much weight as a large one. The suite estimate takes the ratio of total clocks within each block, then the geometric mean across blocks. Pooled service throughput uses the total number of requests divided by their total query seconds.

For each quantile, sort the arm's query clocks and take rank `ceil(q*n)`, counting from one. The geometric mean of within-block ratios and the ratio of two pooled quantiles can diverge when tail events cluster in time. Keep both. Peak and wall medians instead use the arithmetic mean of the two center observations across ten sessions.

Retain the full cohort, the 39 directly eligible actions and the one transposed action separately. Eligibility is fixed by input orientation before timing. Reversal contrasts use the geometric mean for adjacent blocks. Omitting a pair averages the eight remaining blocks. Sensitivities also split by treatment order, API lead, early and late blocks, form, draw and Rust result destruction. Exclusion checks remove the first call or first four calls per sweep across every arm. None of these changes the primary assignment.

For W and D, the sham envelope lets each block use C or S as its denominator. Pointwise minima and maxima give the extremes over all 1,024 assignments. For exactly five S labels, add the five smallest or largest changes in log ratio to the all-C log sum. This covers all 252 balanced assignments. Recompute the unrestricted envelope after omitting each mirror pair. These are sensitivity bounds on fixed observations. They give no confidence interval and supply no independent observations. The treatment-order split with A between the compared arms, and the action-size groups, are exploratory.

## Reading the data

The root `SHA256SUMS` seals the timing release. The replay also pins and verifies the separate [measurement manifest](measurements/SHA256SUMS). The [measurements](measurements/) tables use tab-separated columns with a header. All public indices are zero-based. Times are integer nanoseconds unless a rate or ratio is indicated. Blank fields represent inapplicable quantities. Each arm label prefixes its own time and receipt fields. The schedule determines execution order independently of column order.

| Input | Unit and content |
|---|---|
| `requests.tsv` | 640 ordinal assignments with offsets, fixed work, eligibility and rank |
| `answers.tsv` | One agreed response commitment per assignment |
| `receipts.tsv` | 318 unique API-specific transport and answer commitments |
| `diagnostics.tsv` | 2,560 vectors of five receipt references and observed branch categories |
| `timings.tsv` | 25,600 matched vectors of five receipts, query times and drop times |
| `sessions.tsv` | 300 timed sessions with treatment position, counts, duration components and memory |
| `reference_*.tsv` | Five sets of original audit-derived numerical and regression checks |
| `admission.json` | Stage totals, shared conditions and source patch digest |

The replay compares endpoint, effect, control, sham and loss tables to the recorded references. Integer and string comparisons are exact. Floating estimates use a relative tolerance of 1e−10. The full replay yields 360 effects from 12 panel/API/sweep cells, ten ordered pairs and three cohorts. Equivalent forms share an answer, so answer equality alone cannot establish a form's identity. The replay also checks the request schedule and all assigned ordinals.

The optional export includes those five tables and seven more. `activation.tsv` gives diagnostic counts. `processes.tsv` aggregates session clocks and peaks. `blocks.tsv`, `mirrors.tsv`, `actions.tsv` and `draws.tsv` recover the corresponding breakdowns. `slower_calls.tsv` expands each strict loss with the assigned action, demand and predicted D behavior. The predicted branch and work come from the fixed inputs.

A strict loss occurs when X takes more query nanoseconds than Y on the same assigned call. Ties remain separate. For each panel, API, sweep and ordered pair, the loss seal hashes the ordered ASCII rows of `block, position, ordinal, x_ns, y_ns, extra_ns` with tab separators, a trailing line feed per row and no header. Rows are ordered by block then position. An empty loss list hashes the empty byte string. Replay checks the count, summed excess, maximum excess and SHA-256 for every list. All comparisons use the same five sets of calls, so one clock can contribute to several losses.
