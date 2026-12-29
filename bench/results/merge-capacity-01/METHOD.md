# Measurement protocol, lineage and replay

## Design

The unit of assignment is one freshly opened read-only Rust ID worker. It receives three consecutive frames over standard input. A frame contains an explicit O or F, a tab and a single-line SELECT, followed by a newline. The [worker source](../merge-crossover-01/acquire/native/src/main.rs) belongs to the preceding crossover experiment. The same previously built executable served every assignment. The trial controls the physical PSO merge reader on each frame. It does not use the older `--sip` switch.

| Panel | Prior | Target and repeat | Purpose |
|---|---|---|---|
| Active | [types4](acquire/queries/types4.rq) | [Feature7](acquire/queries/feature7.rq) | Primary contrast with an eligible prior |
| Bypass | [types3](acquire/queries/types3.rq) | Feature7 | Request a filter on a prior without this merge |
| Held out | types4 | [Feature3](acquire/queries/feature3.rq) | Change the selected products, keeping the same eligible prior |

OO sends O, O, O. FO sends F, O, O. Every request waits for its predecessor's complete response. The process shares its snapshot and local caches across these three requests. Within each panel and cache target, the two arms have identical target and repeat frames. The controller verifies the command, isolated environment and startup proof on each launch. It rejects ambient `TL_MERGE_SIP`, `TL_PHYSICAL` and the plan, merge and block tracing switches. It records each frame digest without the final pipe newline.

The [earlier 454 experiment](../merge-crossover-01/README.md) crossed both prior and current policies at 256 MiB and collected separate diagnostics at 128 and 384 MiB. Its main effect averages over two current policies. This follow-up fixes the current policy to Off. The three previously unmeasured capacities were chosen from a model screen on the same physical image. In that calibrated model 162, 163 and 164 MiB of aggregate cache correspond to 216, 217 and 218 entries per PSO shard. These settings are neither total process-memory limits nor measured residency.

**Order.** The [assignment](acquire/protocol.py) first runs 18 diagnostic workers across the three panels, three capacities and two arms. It then runs 16 timed blocks of 18 workers and finishes with the exact reverse diagnostic sequence. Each timed block interleaves all nine panel/capacity pairs. The two arms in a pair launch adjacently. Consecutive timed pairs always change both panel and capacity, including at block boundaries.

The [tests](acquire/tests.py) check all positions. Each panel/capacity pair appears once or twice in each of nine pair positions. Repeated positions reverse the arm order. Each arm of each pair occupies 16 different positions out of 18. Each arm leads eight times within a pair, twice per contiguous group of four blocks. This balances order without assuming random sampling or independence.

### Estimands fixed before collection

Let `R(b,c)` be FO ID nanoseconds divided by OO ID nanoseconds for a given panel and clock in block `b` at cache target `c`. For a sum, first add the designated ID times within one process. Report the geometric mean of 16 ratios, their median and extrema, the ratio of total times, wins below one, ties and losses above one. The [five clocks](contrasts.tsv) cover prior, first target, immediate repeat, prior plus first target, and all three. These overlap. Do not add or pool their sample counts.

The [primary comparison](hypotheses.tsv) uses the active first target. The prediction was that the geometric mean of `R(b,164) / R(b,162)` would exceed one. The two endpoint predictions were below one at 162 and above one at 164. No direction was fixed at 163. Clock and count predictions never gate admission. The [reducer](acquire/metrics.py) compares exact rational products to one for directions and ties. All estimates are descriptive.

* [Pairs](pairs.tsv) preserves all 720 paired observations, the first arm, both launch slots, signed FO minus OO differences and FO/OO ratios. [Targets](targets.tsv) adds the two absolute geometric means and ordinary sample medians.
* [Crossings](crossings.tsv) gives the 164/162 ratio of ratios for all 15 panel/clock combinations. [Controls](controls.tsv) gives six adjacent-capacity interactions and six same-capacity panel contrasts. For interactions a loss means the numerator ratio was larger. An increasing interaction can agree with a forecast while counting as a loss.
* [Sensitivity](sensitivity.tsv) joins to each table by `effect`. It gives one row per block including the result after omitting just that block. Four-block means and cycle omissions repeat within each cycle. These ranges measure sensitivity to deletion and carry no confidence level. The separate first-arm estimates in [contrasts](contrasts.tsv) each use eight pairs.

## Answers

The generator is the scale-11 synthetic supplier workload. The four queries are derived templates. All group products and distinct makers by country and order by country. [The oracle](acquire/protocol.py) enumerates qualifying products from the generator formulas without querying TripleLight and checks independent closed forms. For each of 880,000 products `i`, the maker is `(7i+1) mod 11000`. The maker's residue modulo ten selects the country.

* The prior type number is `floor(i/1000) mod 80`. The sets {0, 20, 40} and {0, 20, 40, 60} select 33,000 and 44,000 products. The answers have [3,300](evidence/answers/types3.json) or [4,400](evidence/answers/types4.json) products per country and 1,100 makers in each of ten countries.
* The feature set contains the distinct residues of `i`, `7i+3` and `13i+11` modulo 40. [Feature7](evidence/answers/feature7.json) selects residues 7 and 12, in CA and US. [Feature3](evidence/answers/feature3.json) selects 0, 3 and 24, in CH, DE and GB. Each residue supplies 22,000 products. Advancing by 40 advances the maker index by 280, visiting 275 makers in a single country. The two targets use disjoint products. The larger Feature3 input can change downstream operator choices.
* Every successful response must have exactly the registered variable set, ground RDF terms, integer datatype and lexical spellings, row count, bag multiplicities and complete ordered sequence. No external SPARQL engine contributed the reference. [Answers](answers.tsv) binds original query bytes, flattened requests, observed JSON bytes and canonical bag and sequence commitments. The four synthetic response bodies are retained byte for byte and deduplicated by SHA-256.

## Execution and clocks

This single 144.482-second session used an arm64 Mac with ten logical CPUs, 64 GiB RAM, Darwin 27.0.0 and CPython 3.12.12. Each worker requested one Rayon thread, no optimizer statistics, a 1,024 MiB query budget, a 10-second engine timeout and a three-second transport allowance. Startup had a 30-second bound and teardown a five-second guard. Response limits were 128 rows and 65,536 bytes. Every opening checked the registered count of 101,277,080 triples.

**Interference.** The coordinator reserved the host for this experiment. Other activity remained. The two boundary samples recorded approximately 96% then 78% of one core for file-event handling and 72% then 58% for display services. The top 27 processes summed to 233.5% and 199.6% of one core. The [registration](evidence/registration.json) retains those figures and source commitments. These snapshots cannot assign an outlier to a particular service. CPU placement, temperature and OS cache state were uncontrolled. Fresh worker openings reset process state only.

| Evidence | Interpretation |
|---|---|
| [Calls](calls.tsv) | Join by worker `slot` and zero-based `pos`. `ns` covers native ID execution and consumption, stopping before typed export. `wall_ns` covers the pipe exchange including export. `begin_ns` and `end_ns` are the enclosing caller ticks. Only timed calls have `credit_ns`. Blank trace cells indicate no observation. |
| [Workers](workers.tsv) | Launch, ready and finish ticks, load averages, macOS wait4 RSS in bytes, user and kernel CPU in microseconds, exits and commitments. The before and after sweeps use block labels −1 and 16. Timed blocks run from 0 to 15. |
| [Profiles](profiles.tsv) | Nanosecond nearest-rank p50, p95 and p99 over 16 processes per cell. P50 selects rank 8, while both tails select rank 16. Service QPS divides the number of included calls by summed ID seconds. |
| [Processes](processes.tsv) | Opening tails, peak worker RSS and QPS across full worker lifetimes including startup, answer export and teardown. The denominator excludes gaps between workers. |
| [Routes](routes.tsv) and [caches](caches.tsv) | Two separate trace sweeps, all 108 diagnostic calls, all nine cache slots per call. Instrumentation is absent on all 864 timed calls. |
| [Diagnostics](diagnostics.tsv) | Original 450 PSO rows, including before and after sweeps, each request, both sums and signed deltas. The sibling forecast comparison can consume these exact bytes. |

The filter uses join keys and block bounds to avoid unnecessary visits. The merge reader admits a candidate batch when its span covers 4 to 4,096 blocks and it selects at most half. On each traced types4 request with Fence the reader admitted six batches in one merge, considered 3,443 logical visits, selected 1,091 and skipped 2,352. Visits can repeat. A single completed merge can generate several offers. For each traced Fence request the checker requires completed PSO merges no greater than accepted plus declined offers. Positive PSO merges require a positive sum of PSO hits and misses. The known types4, types3 and Feature7 routes are checked. Feature3 has no placement or invocation-count gate.

The two sweeps observed 12 accepted, 12 absent and 84 Off routes overall. The absent routes include six Fence requests on types3. A requested setting on that bypass is insufficient evidence of an active filter. The diagnostic worker buffers output until its merge and cache records reach standard error. It measures deltas around execution **and** export. Each cache records hits, misses, read calls, bytes and evictions. PSO is slot 2. Thread-local memo hits may avoid shared-cache traffic. Read calls do not establish physical storage reads. These aggregate counters cannot identify specific victims or establish a per-timed-call trace.

The [count commitments](acquire/forecasts/registered.tsv) were frozen separately from the timing predictions. Two sweeps × three capacities × three panels × three individual requests × two arms × four metrics give 432 primitive counts. The four metrics are hits, misses, read calls and evictions. Counts, differences, repeated sums and sweeps are correlated. Byte counts have no forecast. This packet retains the fixed inputs and [original scorer](acquire/score.py) required to rebind the acquisition. It reconstructs the score commitment without storing another scored table.

## Admission and public evidence

The [controller](acquire/run.py) stops further launches on the first invalid worker or incoherent known route. It retains failures and blocked slots, forbids restarts, reserves 120 seconds of a 900-second session, and limits receipts plus stderr to 24 MiB. A missing or invalid close, budget failure or identity drift removes all timing credit. The recorded acquisition completed all 324 assignments. No worker failed, restarted or timed out. Both diagnostic sweeps completed. All 972 responses passed.

| Historical object | SHA-256 |
|---|---|
| [Enrolled acquisition manifest](evidence/registered.sha256) | `0293aa4aee86941f80bd38db970529e9721510a8ef95a5f73e315a96e0ffeddb` |
| Plan | `64edf5c5ee131ef8b0a48b69586dde37e67047a4b6d1fcd5c765421f1e68b452` |
| Close | `11d3c01403e10eb0696544addfe326af06f650997ddc667b623d00d9a2c96ae0` |
| [Audit](evidence/report.json.xz), decompressed | `f021ad74b281d2f52ff033b9dc2920c60f6a4e651702016071b4cf3edb4cf295` |
| Score receipt | `80d13e38e2ad0cd4d9321d7d013013b6443dc6187bde5ef5f2ac064441c9281d` |
| [Diagnostic ledger](diagnostics.tsv) | `62e601af6c272c26a82e461f96fb7ea08d2da4d1870205ebc7fe019ba258da03` |
| [Worker build inventory](acquire/build454.sha256) | `508902762bd7f66ff1eedc4787e12391b4fc3e2353a4e353431d0a2b17dbbc4b` |
| Rust ID executable | `01da8b6ce1799d6e1a6ce5dd24872b3edc724618b62e6d128b58a33bcd724f01` |

Before export, the original [audit](acquire/audit.py) verified the plan and close, boot, index, all worker digests, clock boundaries, diagnostic stderr, actual launch controls and answers. The public [sessions](evidence/sessions.jsonl.xz) preserve the original index entries and stderr, use relative path roles, replace repeated bodies with references and translate all monotonic timestamps by the same session origin. Absolute dates, host and boot identifiers, machine paths, executable stamps and device-specific file stamps are omitted. Store file sizes remain. The registration's `graph` field hashes the sanitized store descriptor. The original receipt byte counts and opaque commitments remain for provenance.

[Verification](verify.py) regenerates the assignment, regrades every normalized worker, reconstructs the original index, report, score commitment and all tables, and checks the figure. A [second calculation](check_effects.py) starts from the three individual clocks and checks every pair, order stratum, effect, interaction and omission. It uses integer products and 50-digit decimal roots independently of the original floating logarithms. The original calls ledger is the first 24 columns of the public call table. The public table adds the caller ticks, stderr boundary and frame digest. The uncompressed pair and diagnostic tables retain their original bytes. The archived report checksum is exact. Only recomputed floating summaries allow a 2 × 10⁻¹⁴ relative tolerance for math-library variation. Display tables are always generated from the checked archived values. The original private plan, close and pre-redaction worker bytes cannot be recovered or independently authenticated from these normalized records. Local hashes do not provide an external timestamp or compiler attestation.

The public [acquisition kit](acquire) omits its private README, resets local stamps to zero apart from file sizes, omits the unavailable stamp comparison in `pins.py` and removes one trailing blank line in each of `run.py` and `evidence.py`. The replay restores these code differences in memory and checks all retained sources against the original manifest. The public kit has its own [inventory](acquire/SHA256SUMS). It is for offline verification. Fresh acquisition restores the stamp check. Files named `SHA256SUMS` describe the public files in their directories. Historical `.sha256` files record the enrolled source and build inventories, which can refer to inputs retained separately.

## Reproduce

### Offline

Run from this directory. The first two commands are standalone. The optional third command additionally checks the neighboring [454 packet](../merge-crossover-01/README.md). The optional render writes regenerated tables, figure and full results to a new directory and leaves the archive untouched.

```sh
PYTHON=python3.12 ./verify.sh
PYTHON=python3.14 ./verify.sh
python3.12 -IBS -Werror verify.py --tests --crossover ../merge-crossover-01
D=$(mktemp -d)
python3.12 -IBS -Werror verify.py --render "$D/views"
```

The checks include sixteen corrupted-session challenges and sixteen protocol tests, including synthetic failure, timeout, identity, order, count, direction and signed residual cases. The preserved records support offline replay on a shallow checkout with Python's standard library. No graph, compiler, build or network is required for this step.

### Fresh acquisition on a separate Mac

Use a separate scratch directory, an offline checkout containing #795, Rust 1.100.0, cached locked dependencies and room for the fixture and external sort. The [454 method](../merge-crossover-01/METHOD.md#recreate-the-earlier-engine) is the worker reproduction recipe. Follow its **Recreate the earlier engine**, **Rebuild or supply the fixture** and **Bind, build and reserve the host** steps through creation of the release manifest. Stop before running its own studies. Keep the scratch directory `D` and independently retain the new worker manifest digest `COMMIT`.

The initial revision for that procedure is `e2bd37c96d01721388d3878f0d349fba43295bdf`. The experimental engine tree is `c18545bd32a30713290de4ab548d7df7ead49fb6`. The [source inventory](../merge-crossover-01/source/engine.json.gz) covers 539 Rust, TOML and lock files. The separate worker uses a [per-frame policy patch](../merge-crossover-01/acquire/native.patch.gz). The four-order [fixture reference](../merge-crossover-01/source/graph.json) binds the scale-11 generator, N-Triples and physical files. Historical enrollment checked private file stamps, manifest, header and sampled PSO directory entries. It did not rehash the entire snapshot on each launch.

Return to this packet. [Preparation](prepare.py) checks the source receipt, test and build exits, staged parent manifest and full physical image. It writes a new acquisition directory containing the restored registered programs, local snapshot metadata and the new predecessor, release and executable pins. Only those three constants in the restored source change. The earlier results remain separate even when a rebuild happens to match the original executable. We checked rebinding with synthetic file and build receipts. No second native measurement is claimed.

```sh
set -eu
umask 077
python3.12 -IBS -Werror prepare.py "$D" --build "$COMMIT" > "$D/capacity.kit"
KIT=$(cat "$D/capacity.kit")
K="$D/checkpoints/capacity468"
B="$D/sipcross454-build01"
R="$D/capacity468-primary01"
python3.12 -IBS -Werror "$K/tests.py"
python3.12 -IBS -Werror "$K/run.py" freeze "$R" --build "$B" --kit "$KIT" > "$D/capacity.plan"
PIN=$(cat "$D/capacity.plan")
```

Preserve the printed plan pin separately before launching. Reserve a quiet machine on the same boot with no other experiment or build. Avoid manual cache clearing. The launch uses the same physical image and assigned cache targets throughout.

```sh
python3.12 -IBS -Werror "$K/run.py" acquire "$R" --pin "$PIN" --exclusive > "$D/capacity.log"
CLOSE=$(awk '/^close SHA-256 / {print $3}' "$D/capacity.log")
python3.12 -IBS -Werror "$K/audit.py" "$R" --pin "$PIN" --close "$CLOSE" --out "$D/audit"
python3.12 -IBS -Werror "$K/score.py" "$R" --pin "$PIN" --close "$CLOSE" --out "$D/score"
```

Keep the printed close commitment independently. Preserve every failed attempt under its own root. If no close receipt exists, the audit can recover observations without timing credit by omitting `--close`. Never resume or combine runs. Raw acquisitions contain machine-specific information. Apply separate disclosure review before sharing them.
