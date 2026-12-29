# Does a faster input scan improve the complete join?

A supplier query selects products, joins them to makers and groups the answer by country. A cheaper first step can change the next join. An inexpensive skip can also cost more than the work it avoids. These controlled synthetic panels compare whole requests and retain every registered control, refusal, regression and failure reported by the acquisition protocol.

**[Start with the measured results](RESULTS.md)**, [panel coverage](panels.tsv) and [answer commitments](answers.tsv). Each listed panel has a summary with separate tables for Rust IDs, Rust owned and HTTP. Each ratio compares the same API, query and pass in a matched block. Values below one favor the numerator. All comparisons are exploratory. The optimization remains opt-in.

## What changed

| Panel | Cases | Same-binary comparisons |
|---|---|---|
| A | types4, types3, feature7 | Candidate unset, ID membership, postings seed and ordered seed. Compare candidate unset with a separate stock binary to measure drift. Feature7 contains no IN expression. |
| B | types4, feature7, feature3 | ID membership policy fixed. Cross legacy, linear, galloping and checked batch steps with fence absent or requested. Linear switches to the batch interface as well. |

The [panel index](panels.tsv) identifies the sessions actually included. The normalizer checks that A finished before B started, on the same boot, snapshot and candidate build. The public packet omits the machine identifier and absolute clocks. Both sessions used one candidate binary per API. Its build manifest records tree `3f7d08f10e338dc409340c795df573444ca84173` and intake diff SHA-256 `af8dc3f833f31ec1c85ea3f32a1279ca4b5d0be09810895a8e8ce255e01a501c`. The stock control uses tree `6ba4520e290aed681c2b696625ed3139e69e8577`. The [implementation packet](../iri-lanes-01/) gives source context.

Read the exact process settings under `controls` in each registration. The `ids` policy name means ID membership on the filter. It can run with all three APIs. The Rust IDs API itself returns ID solutions. An omitted `TL_*` key is absent. No per-request policy switch, trace, optimizer statistics or warmup query is mixed into the measured exchanges. A fresh HTTP server must answer an untimed graph count first. An independent trace is necessary to establish activation and any change in join order or access path. The settings and elapsed times alone cannot show whether a route was selected or refused. This package verifies assignment, responses, accounting and arithmetic. It cannot attribute time to a particular operator.

## Separate routing evidence

The release with both original A and B sessions includes [operator selections](routes.tsv) from a separate command-line diagnostic. The launcher started a fresh CLI process for each query and explain operation with only the assigned controls and a common minimal environment. No measured request had tracing enabled. The verification reconstructs the original 39-row control, grade and physical-marker ledger with SHA-256 `495140f5f00b856d7a6e4237fd560a19d9ae0601c26368e4878fa722f8c7c8c5`. Raw traces include unrelated clock fields and stay private. The ledger commits to their digests. Producer access and row counts are checked from those traces at normalization and checked against the published classification on replay. The ledger alone cannot establish their extraction anew. It also lacks independent executable hashes for the diagnostics.

The **proved** field counts jumps whose guessed rank passed adjacent-key checks. **skipped_rows** includes subject positions passed inside or across batches. **skipped_blocks** counts logical block visits suppressed by the fence filter. A declined request can have zero recorded considered blocks while a full scan still runs. These counters have different units.

## Workload and independent answers

These four queries are synthetic controls on a generated scale-11 BI graph with 101,277,080 triples. Types4 selects 44,000 products in clusters. Types3 selects 33,000. Features 7 and 3 select respectively 44,000 and 66,000 dispersed products. The logical density and grouping change across the cases. Only comparisons within each case hold the query fixed.

The Python verifier enumerates the selected products from the generator's formulas. Each product p has type floor(p / 1,000) modulo 80, maker (7p + 1) modulo 11,000 and a set of at most three features. Product selection for feature 7 uses residues 7 and 12 modulo 40. Feature 3 uses residues 0, 3 and 24. Product and distinct-maker counts must agree with the closed form for each country.

For each case, the verifier constructs the typed, ordered result independently. It reconstructs two exact byte streams from these rows. One matches the preregistered Apache Jena ARQ 5.4.0 answer digest. The other matches every successful response's length and SHA-256, including guards. The Java run used a 4,477,080-triple projection retaining all four fixed predicates. That projection is sufficient under simple graph matching for these queries. The independent results cover these answers, with no implication for other graph patterns. The verifier checks projection order, every RDF term, lexical integer, duplicate multiplicity and output ordering. The [Java capture inventory](jena-capture.sha256) binds the [ledger](jena-ledger.tsv), exact answer lengths and answer hashes. Its file names refer to the upstream capture. This packet contains the commitments and the ledger. The reconstructed answers let replay check the answer digests without including response dumps. Replaying this packet does not rescan the graph or rerun Java.

The normalizer reads the private closed session, checks its original plan, controls, processes, startup evidence, raw response bodies, ledger and independently supplied audit digest, then omits local paths, machine identities, port numbers, executable files and request text. Worker and call times are offsets. Private plan, close, executable and receipt digests are commitments. A public replay cannot reconstruct omitted host fields or establish the chronology of a local seal. It does regenerate the entire original ledger hash and audit report hash for every qualifying session. Free-form error messages in failed sessions are replaced by commitments. When this changes a digest, the public and original commitments are recorded separately.

## How to read the tables

A process receives the same query twice. First means a newly opened worker. Repeat follows immediately in the same worker. OS pages may already be warm. No cold-cache or saturated-server inference applies. Each measured block visits every policy in each API-by-case group. Its paired block reverses the complete order. This balances mean position and relative precedence, without guaranteeing identical immediate predecessors. Mirrored guards bracket the measured sequence. Any failed answer, invalid worker, changed input, lost slot, timeout or unclosed session prevents timing comparisons. Every worker gets a 256 MiB engine cache, 1,024 MiB query budget and 10 s query timeout. One Rayon thread is requested. The two pipe workers accept at most 128 result rows. All three front ends cap accepted response bodies at 65,536 bytes in the driver. These settings do not cap process RSS.

* **calls.tsv** and **workers.tsv** retain every assignment and both dispatches including unissued calls. Start is relative to session start. Open and call boundaries are relative to worker start. The graph proof and unique launch digests are checked for every verified worker. Mode clocks remain separate. IDs include query execution and ID consumption. Owned includes RDF term materialization and consumption. Both exclude JSON export. HTTP includes each loopback POST through full body consumption on a fresh connection. Wall measures the client exchange. The graph count and process setup are outside these request clocks.
* **latency.tsv** reports nanoseconds, nearest-rank and interpolated quantiles, request and wall QPS. A sum adds one measurement from each of the three queries within a block before computing a percentile. For QPS the numerator counts individual requests. These serial rates do not estimate saturated throughput. **processes.tsv** reports nearest-rank startup and lifetime, peak RSS in bytes, CPU microseconds and lifetime QPS including both calls and teardown.
* **effects.tsv** retains every pairwise trial/control duration ratio summary by case and for the sum. The primary GM is the geometric mean of paired ratios. Pooled divides trial duration summed over blocks by the corresponding control duration. The control case share is weight_pp. Its contribution saving_pp equals 100 × (control case time − trial case time) / total control time. A fast query can have a large relative loss and little effect on a duration-weighted sum. Compare per-case losses and the total. The largest observed ratio and largest signed time difference can occur in different blocks. Blocks are zero-based. Mirror and omit_pair give paired and leave-one-pair-out estimates.
* **repeat.tsv** compares repeat with first in the same workers. In B, **interactions.tsv** divides the step/legacy ratio under fence by the step/legacy ratio without fence. These derived views are descriptive. The scripts report nearest-rank and interpolated quantiles of the paired ratios directly, avoiding the ratio of two marginal percentiles. Numerical summaries use exact integer durations, rational ratios and deterministic final rounding. Rank selects the ceiling of nq at one-based positions. Linear interpolates at (n−1)q from zero. With four to eight blocks, nearest-rank P95 and P99 both equal the observed maximum.
* **coverage.tsv** counts matching answers independently of whole-session eligibility. No unmatched sample, failure or guard gets timing credit. The sample is small, serial, local to one macOS boot per panel and subject to uncontrolled OS activity. Inspect even small losses alongside the binary drift control and mirror sensitivity.

## Offline verification

From this directory, set PIN to the independently retained SHA-256 of SHA256SUMS. Python 3.12 and 3.14 use only the standard library. The optional output paths must be new directories outside this packet.

```sh
test "$(shasum -a 256 SHA256SUMS | awk '{print $1}')" = "$PIN"
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
python3.12 -IBS -Werror replay.py --pin "$PIN" --out "$REPLAY312"
python3.14 -IBS -Werror replay.py --pin "$PIN" --out "$REPLAY314"
diff -r "$REPLAY312" "$REPLAY314"
```

## Recreating a packet

The following command is for custodians of a private archive. Use a new output folder. Each --add takes the closed acquisition directory, retained plan digest, retained close digest, audited directory containing report.json and retained report digest. Repeat --add to include additional distinct panels. An interrupted attempt has no close seal and must be preserved separately. The assembler never launches a worker. To reproduce the original A/B release include the activation archive and both panels. Omit the activation argument for a single panel or a new registration. Every output uses a new manifest. The A/B interpretation is restricted to the two closed report hashes. The generic assembler also supports a separate panel C registration for plain, fence, span, decode and gather. No C run contributes to this A/B comparison.

```sh
python3.12 -IBS -Werror assemble.py "$OUT" --activation "$DIAGNOSTICS" \
  --add "$RAW_A" "$PLAN_A" "$CLOSE_A" "$AUDIT_A" "$REPORT_A" \
  --add "$RAW_B" "$PLAN_B" "$CLOSE_B" "$AUDIT_B" "$REPORT_B"
```
