# Candidate order and compressed access

**[Read the results](RESULTS.md)** or inspect the [API comparison](ratios.svg). This packet covers 4,860 assigned requests on a generated scale-11 BI graph. It keeps the guards, controls and slow observations. Every result matched. The experimental implementation remained opt-in and **failed the structure check**.

The main question is whether making product IDs available in subject order helps the next join. A second question is whether selectively extracting packed object values helps when every block must still be read.

## Four panels, one candidate build

| Panel | Cases | Comparison | Calls including guards |
|---|---|---|---:|
| [A](A/RESULTS.md) | types4, types3, feature7 | Stock, candidate unset, ID membership, postings seed, ordered seed | 900 |
| [B](B/RESULTS.md) | types4, feature7, feature3 | ID membership fixed. Legacy, linear, galloping or checked steps crossed with the fence request absent or present | 1,440 |
| [C](C/RESULTS.md) | types4, feature7, feature3 | ID membership fixed. Plain, existing fence, full-span decode, selected-frame decode, selective gather | 900 |
| [D](D/RESULTS.md) | types4, types3, feature7 | Three seeds crossed with legacy access, checked steps and gather | 1,620 |

ID membership tests the original stream. Postings concatenates the matching predicate–object lists. Ordered interleaves them by subject ID. These policy names are independent of the API. A Rust IDs request can use any policy, as can a Rust owned or HTTP request. Each registration records the exact environment switches under `controls`. An omitted switch is absent in that worker. No per-request override or trace is mixed into the timing.

A and B revisit the [earlier experiment](../iri-times-01/) after adding a guard for observable evaluation order. In this build, if the query fails the memoization safety check, a requested postings or ordered seed falls back to ID membership. D was motivated by the earlier observations. It is exploratory. A and D share queries and a machine. They cannot establish a general performance threshold.

The [implementation packet](../iri-lanes-01/) covers the raw candidate changes. The recorded tree is `c29b375ef80691f4dc96575d49edddee740dfe7e` with intake SHA-256 `ad0d7ae7151994e23e642ab4003bd3469a60d6803e92a757c55274fe059f07fc`. The stock control uses tree `6ba4520e290aed681c2b696625ed3139e69e8577`. The candidate failed the structure gate with one module cycle and three wide directories. This is evidence about an experimental build. See the separate [semantic checks](../iri-semantics-01/) and [verification evidence](../iri-verified-01/) for work beyond these four queries.

## Workload and answer verification

The graph contains 101,277,080 triples. Each supplier query selects products, joins through makers to countries and reports a product count and a distinct-maker count per country. Types4 selects 44,000 clustered products. Types3 selects 33,000. Features 7 and 3 select 44,000 and 66,000 dispersed products respectively. Between-query comparisons change more than locality. Only within-query comparisons hold the text constant.

[protocol.py](protocol.py) independently enumerates selected product IDs. Product p has type floor(p / 1,000) modulo 80 and maker (7p + 1) modulo 11,000. Feature 7 selects residues 7 and 12 modulo 40. Feature 3 selects residues 0, 3 and 24. Matching two source formulas for one feature on a product contributes one RDF edge. Product and maker counts must agree with the closed form for each country.

The [capture manifest](jena-capture.sha256) binds the [Java ledger](jena-ledger.tsv), the exact flattened query digests and four answer digests. The file names in the capture manifest refer to the upstream study. Apache Jena ARQ 5.4.0 on Java 21 used a 4,477,080-triple projection that retains every pattern predicate in these queries. The verifier regenerates both exact Jena and TripleLight byte streams from the independent counts. Every successful response length and digest must agree, including guards. Projection, ordering, RDF terms, integer lexical forms and bag multiplicity are checked. [Answer commitments](answers.tsv) are sufficient for this fixed schema. Replay needs no private graph, engine, Java runtime or response dump.

## Separate CLI diagnostics

[routes.tsv](routes.tsv) contains 81 policy and query combinations. A separate CLI query checked the answer and a separate EXPLAIN observed the plan for each. They use separate CLI entry points and default execution limits. Their clocks never enter the timing tables. The verifier reconstructs the original 81-row ledger, including controls, grades, physical markers and trace digests. Its SHA-256 is `2b53603e92a9f28d66ab5a4691a5b225bb70db70758e9848617716efbe5ca02f`. The raw diagnostic inventory had SHA-256 `0bf414281a072265902ea2588ea0dfef3091d181db3ab2b26c1c4db6cf8d97ba`.

* **Requested and active.** A process setting requests a path. An observed method and work counters provide stronger evidence for that CLI invocation. The ledger omits executable hashes for diagnostics. It cannot prove which route a separately timed API took.
* **Inactive.** Types3 reached a cursor throughout D. Object-major postings on types4 also reached a cursor. A gather request without a subject-access marker here is inactive. Feature7 has no IN expression, so the seed setting should have no work to do.
* **Declined.** The original fence reader can decline a batch before consuming rows. Its zero considered counter on those declines does not imply zero scan work. These requests still complete through the ordinary reader.
* **Fallback within an admitted stream.** Gather checks frame shape, consecutive subjects, boundary keys, object encoding and checksums. When it cannot project a selected frame it uses checked full decoding. On this fixture two frames per observed gather request took that path. A full-frame fallback is distinct from a batch refusal.

The **proved** counter measures successful predictions verified against adjacent keys. **skipped_rows** counts subject positions passed in the batch walk. **skipped_blocks** counts logical block visits suppressed by the original fence filter. **selected_blocks**, **frames**, **read_calls** and **read_bytes** describe the subject stream. They can include repeated visits and are not measurements of device traffic. The **allowance** column is the planned byte reservation. RSS is measured separately.

At normalization, the full CLI traces are checked and the producer lookup method and cardinality are extracted. Public verification checks these classifications, the typed answer hashes and the original physical-marker ledger. The raw traces include host-specific details and are omitted. The producer classifications alone cannot regenerate the raw traces.

## Measurement boundaries

The four panels ran in sequence on one macOS boot with the same candidate, snapshot and launcher settings. The frozen schedule has eight measured blocks plus one guard before and one after. A new worker runs the same query twice. First follows setup. Repeat follows the first request in the same worker. An HTTP worker performs a graph count outside the request clock. A pipe worker announces graph size on readiness. OS pages and background load were uncontrolled.

Each block visits all policies within each API and query group. The next block in a mirror pair reverses the complete order. This equalizes mean position and relative precedence. Immediate predecessors can still differ. Small samples and shared hardware preclude population tail or independence claims. Timing comparisons require complete matching responses and admissible workers in both guards and all measured blocks.

One Rayon thread was requested. The engine cache setting was 256 MiB with a 1,024 MiB query budget, 10 s deadline and 3 s transport grace. These bounds do not cap process RSS. The driver accepts at most 65,536 bytes and the two pipe workers also cap accepted results at 128 rows. There were no timeouts, answer errors or unissued slots in the four sessions. The controls are a common synthetic workload. They do not measure cold OS caches, concurrent throughput or competitor performance.

* **calls.tsv** preserves every request and response commitment. API clocks stay separate. IDs include query execution and ID consumption. Owned includes RDF term materialization and row consumption. Both exclude JSON export. HTTP covers a fresh loopback POST through complete body consumption. Wall covers the worker exchange.
* **workers.tsv** retains receipt, launch and startup commitments, relative times, statuses, CPU, load and memory. Start is relative to session start. Call boundaries are relative to worker start. **processes.tsv** reports startup, lifetime, macOS peak RSS in bytes, CPU microseconds and QPS including both requests and teardown.
* **latency.tsv** gives API quantiles in nanoseconds and serial QPS. Sum adds one measurement from each of three queries within a block. QPS counts individual requests. **repeat.tsv** compares repeat with first.
* **effects.tsv** covers each pair of policies. GM uses paired ratios. Pooled divides summed trial duration by summed control duration. The control case share is weight_pp. Its contribution saving_pp equals 100 × (case control time − case trial time) / total control time. Largest ratio and largest time difference can occur in different blocks. Blocks start at zero.
* **interactions.tsv** in B divides the step/legacy multiplier under fence by the multiplier without fence. D divides an access multiplier under each seed by its counterpart under ID membership. Both retain every paired ratio. For readability, D's effects table puts ordered above postings in ratios involving both. It recomputes reciprocals from individual times before quantiles and aggregation. The archived report retains its original orientation.
* **feature7-spread.tsv** in D holds access fixed and reports the largest divided by the smallest time among three seed settings in each block. **coverage.tsv** separates guards, scored assignments and failures.

Nearest rank takes position ceil(nq) from one. Linear interpolation uses (n−1)q from zero. Both apply directly to paired ratios. With eight observations, nearest-rank P95 and P99 equal the observed maximum. The scripts compute ratios from integer clocks before rounding. The independent tests recompute geometric means, quantiles, contributions, interactions and control spreads using separate arithmetic.

## Replaying the packet

Use the standard library in Python 3.12 or 3.14. Set PIN to the independently retained SHA-256 of SHA256SUMS. Run inside this folder. The optional output locations must be new directories outside the packet.

```sh
test "$(shasum -a 256 SHA256SUMS | awk '{print $1}')" = "$PIN"
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.14 -IBS -Werror tests.py
python3.12 -IBS -Werror replay.py --pin "$PIN" --out "$REPLAY312"
python3.14 -IBS -Werror replay.py --pin "$PIN" --out "$REPLAY314"
diff -r "$REPLAY312" "$REPLAY314"
```

Replay regenerates the four audit reports, their ledger hashes, the derived tables and the chart. The [panel index](panels.tsv) binds the original plan, close and audit digests. Local machine identities, absolute times, launch paths, port numbers, query text, logs and executable files are omitted. Their digests are commitments. Public replay cannot re-establish those private fields or the chronology of the original seals.

Custodians can recreate this exact release with [assemble.py](assemble.py). Supply the original diagnostic directory via `--activation` and repeat `--add RAW PLAN_SHA CLOSE_SHA AUDIT_DIR REPORT_SHA` for each registered panel, using the digests in the panel index. The command checks the original records, normalizes the evidence and writes a new directory. It launches no workers. A, B and C used acquisition kit `faa8804f1573c7b3b3b5bb612d2fdbfd7849ff716102f78ace24708e9208cdeb`. D used its interaction extension `e4a5b03242dd1d2e88c6517808e1d2cb3ee21c97da5a54a5c224f0851c03fc85`.
