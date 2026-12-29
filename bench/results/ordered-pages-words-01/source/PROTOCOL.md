# What the ordered page comparisons measure

The same pair of release binaries serves every arm. A is a within-build baseline. The study does not compare a separately compiled main branch. All treatments are experimental.

| Arm | TL_GROUP_PROJECT | Work after reachability |
|---|---|---|
| A | unset | Ordinary execution with experimental selectors absent |
| C | page-clip | Rebuild matching endpoint pairs and clip the ordered result |
| W | page-wire | Pass final words directly and remap eagerly |
| D | page-word | Pass final words and remap only intersecting prefixes where eligible |
| S | page-clip | Repeat C unchanged to observe drift |

C, W, D and S use the same bridge and ordered projection. `design.py` defines the complete worker environment. W/C measures the delivery change, including allocation and accounting. D/W adds deferred remapping, including eligibility and validation. D/C combines both changes. S/C quantifies same-code variation. W/S and D/S show sensitivity to the control. C/A, S/A, W/A and D/A provide the ordinary reference.

For each API, a fresh diagnostic worker per arm runs two sweeps in ascending request order with tracing enabled. `design.audit` checks producer and consumer sequence, orientation, endpoint counts, complete positive row count, row encoding work and 32 opened runs. For 39 actions the expected deferred work sums the full event lengths touching the page, even when its boundary cuts through an event. In action 25 the smaller side flips. D uses the transpose path with a 122-word span including the empty final column. Keep this action in the denominator.

A producer with no consumer markers is recorded as unconfirmed. Missing consumer output and refusal are indistinguishable. Fresh replay writes their assigned API, arm, sweep and request ordinals to `unconfirmed.json`. Retain these calls. An incomplete consumer sequence, an invalid marker or a C/S discrepancy fails verification. The timed runs have tracing disabled, so diagnostic activation alone cannot certify the path taken in every timed call.

## Acquisition and accounting

| Panel | Keys per sweep | Diagnostic calls | Timed calls |
|---|---:|---:|---:|
| Random | 320 | 6,400 | 64,000 |
| Stress | 160 | 3,200 | 32,000 |
| Deep | 160 | 3,200 | 32,000 |

Random is primary. Each panel uses ten timing blocks with five pairs of reversed orders. Both APIs visit each arm twice per position. Each directed within-API adjacency occurs twice. The leading API alternates. Mirrored blocks retain request order. `design.roster` regenerates the bands and spelling permutations.

Each fresh worker copies the pinned store, uses a 128 MiB cache and one Rayon thread, and makes two serial sweeps. The copy and verification warm system caches. Neither sweep establishes cold-cache performance. Host isolation remains an operator responsibility. The driver limits readiness to 60 seconds, HTTP socket operations to 120 seconds, steps to 150 seconds and each full worker to 1,800 seconds or remaining dispatch budget.

* Embedded Rust measures the native IDs query. Framed serialization and comparison are outside its clock. Destructor time is retained separately.
* HTTP measures a loopback POST from connection creation through reading the response. Each request uses a fresh connection. Validation and closing follow the clock.
* The engine peak RSS from `wait4` covers the full process and both sweeps. Bytes on Darwin and KiB on Linux are normalized to bytes. HTTP termination by the driver uses SIGTERM after the last response.

`driver.py replay` accepts only complete phases. It checks receipt sequence, body hashes, typed ordered answers, diagnostic observations, clock containment and ancestry. Record printed plan and phase SHA-256 values externally. Local hashes establish consistency and cannot authenticate a rewritten package. On failure retain all partial outputs and account for unlaunched requests using the registered plan.

Report each panel, API and sweep separately. For each matched block sum query nanoseconds across forms and starts within each action. Take the geometric mean of the 40 action ratios and then across blocks. Ratios below one favor the numerator. The four spellings and two starts share work and are dependent. `summarize.py` retains first-call and first-quartet exclusions, ordering and early/late splits, leave-one-pair-out ranges, individual losses, ties and control sensitivity. The envelope over 1,024 blockwise C/S choices is descriptive. Serial requests per second use summed query clocks. Keep this separate from worker elapsed time or concurrent service throughput.

## Optional independent engine

Set `JAVA_HOME` to JDK 21 and `JARS` to a flat directory with the [39 pinned jars](../../ordered-groups-01/source/arq-classpath.sha256). Run after the graph export in [README.md](README.md). The loop preserves failures and requires complete agreement on all three panels.

```sh
cp_arq=$(python3.12 -IBS -Werror "$whole/source/generate.py" classpath "$JARS")
failed=0
for panel in random stress deep
do
    arq="$run/arq-$panel"
    rc=0
    "$JAVA_HOME/bin/java" -Xms64m -Xmx2g -Xss4m -XX:ActiveProcessorCount=1 \
        -cp "$cp_arq" PageReplay.java "$run/words/$panel" "$graph" "$arq" \
        > "$arq.log" 2> "$arq.err" || rc=$?
    echo "$rc" > "$arq.exit"
    if test "$rc" != 0 || ! python3.12 -IBS -Werror verify.py --arq "$panel" "$arq"
    then
        failed=1
    fi
done
test "$failed" = 0
```

The public whole-query reference completed 160 strict Apache Jena ARQ 5.4.0 queries. In the initial seven-process reference attempts, the enrolled subset had nine cancellations. Random ordinals 81, 85, 93, 105, 109, 241 and 245 and deep ordinals 109 and 113 lacked direct comparisons. All 160 stress requests matched. Those attempts covered additional controls outside this study and cannot establish reference latency. Later retries of the affected shards covered 230 random, 114 stress and 115 deep queries, including the nine cancellations. They agreed on all 450 repeated successes. Combining those retries with the successful original shards gives direct matches for 640 of 640 ordered answers. This required multiple attempts. The Java source here offers a fresh check with a 180-second per-query timeout.

The packaged verifier pins the SHA-256 of each dense ordered status table, after checking every historical joined row against the public graph commitments during packaging. It exports those tables as `expected-status.tsv`. Raw historical logs are excluded. Use the fresh independent check above to validate the queries directly.

## Provenance and scope

`patch.py` pins the exact decompressed combined, operator and instrumentation diffs and generated-graph oracle. Historical executable SHA-256 commitments are `b1473391b052052e44fa0c85bfd0cf6971f71f8f881754e25496708fc365ddb0` for embedded and `bffb423ed920b7ab42683f9f8d2772dd244212daea21aaf2ac3fc1432c266a4d` for the CLI. Rebuilding identical source on another toolchain can yield different hashes.

The workload, graph check and Java launcher adapt earlier TripleLight ordered-page sources to dense ordinals and the three enrolled panels. The driver preserves the worker protocol with a new portable ledger. Original source SHA-256 commitments follow for provenance. All reproduction code is included here or in the public whole-query package.

| Original component | SHA-256 |
|---|---|
| Page generator | `6ccd81cfb67b90053745b30664523ac065c464a7e79d38a485be0028821d8a57` |
| Ordered derivation | `c5ba98d6cdf3334c7cb49ddf2ade28a3e7406cc9d39bb6409d5d29be59b553f7` |
| Geometry | `b9a9000849f6b8876e61a1e0c015887e7303cfbefb13d04337abacc2b96fb3f5` |
| ARQ page launcher | `9b75fb710bba1a15ee27862564e06af8c1bc77dc94593ebc8340ffc9583e34c9` |

Offline checks covered graph replay, source reconstruction, all 330 worker assignments, all 12,800 diagnostic replies, 2,560 selected timed replies and 20 simulated sessions. The fresh reducer also reproduced all 120 historical equal-action and total-time comparisons from the recorded clocks. Packaging did not run a fresh Rust build, live collection or Java execution. The graph, order shape, fixed page size and 128-root eligibility limit the scope of any speed claim.
