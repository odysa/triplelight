# Balanced external builds on synthetic BI

**Shared POS gave the smallest store and the slowest builds.** On
9,207,080 distinct triples, `lag-shared` used **41.95% fewer bytes**
than the pinned baseline and its median paired build took **12.06%
longer**. It reduced peak build RSS by 16.47% while sampled scratch
grew 3.18%. All 65 builds and 65 structural checks completed. There
were zero failures, timeouts, replacements or omitted starts.

This is a single-machine follow-up to a two-trial observation.
It covers one synthetic scale-1 graph. It contains no query measurements,
strict answer checks or evidence for changing defaults.

## Replay offline

From the repository root with Python 3.11 or newer, run

```sh
b=bench/vldb/value_study
python3 -IB -W error "$b/balanced_builds.py" \
  --sha256 a86bc95f7a57fcd364c942fafa64fbf28691a47660609de332516f622ec9cd37
python3 -IB -W error "$b/test_balanced_builds.py"
```

The [verifier](../../vldb/value_study/balanced_builds.py) pins the decoded
[records](records.json.gz), checks the assignment, inventories, process
outcomes and relative clocks, reconstructs the 325-entry sidecar ledger
and regenerates all four tables byte for byte. No database is required.

## Writer costs

Each row covers eight scored builds. Rate is distinct triples divided by
median build wall time. RSS and scratch are maxima across those starts.
The last column is median verification time, measured separately.

| Writer | Store bytes | B/triple | Million triples/s | Build RSS MiB | Scratch MiB | Verify s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| main | 122,944,421 | 13.353 | 4.6720 | 630.9 | 330.4 | 0.815 |
| plain | 122,944,421 | 13.353 | 4.6159 | 632.0 | 330.4 | 0.819 |
| stratified | 86,697,814 | 9.416 | 4.6724 | 632.2 | 330.4 | 0.846 |
| lag | 78,737,938 | 8.552 | 4.5328 | 630.5 | 330.4 | 0.849 |
| source | 175,609,548 | 19.073 | 4.5032 | 632.7 | 341.1 | 0.987 |
| stratified-source | 89,362,272 | 9.706 | 4.4864 | 633.8 | 338.3 | 0.984 |
| lag-source | 79,044,442 | 8.585 | 4.4108 | 632.6 | 341.1 | 0.973 |
| lag-shared | 71,366,788 | 7.751 | 4.1690 | 527.0 | 340.9 | 1.053 |

[All starts](builds.tsv) include the unscored `main` warmup, with
a 2.086 s build and a 0.869 s check. The [writer table](writers.tsv)
includes every component's logical byte length, the manifest SHA-256,
wall-time extrema and verification RSS. Each writer produced a consistent
inventory and manifest across its starts. `main` and `plain` matched on
both. The recorded magic bytes cover the manifest, SPO and POS headers.

* On V24, switching `lag-source` to `lag-shared` reduced POS from
  13,590,543 to 5,912,889 bytes. Other component lengths stayed fixed.
  This saved 9.71% of total bytes and cost 5.48% in paired build time.
  The switch changes both the POS construction path and its storage.
  Peak RSS fell in every paired block, by a median of 109,871,104 bytes.
  The maximum sampled scratch across starts fell by 224,101 bytes, yet
  the within-block change ranged from −34,988,601 to +29,440,053 bytes
  and had a median of +6,315,614 bytes. Four blocks used more scratch.
  The slower shared build had a median of two extra sampling opportunities.
  These samples do not establish a reduction in peak scratch.
* `source` alone grew the baseline store by 42.84%. Its SPO grew from
  36,362,483 to 77,663,667 bytes. With lag coding, the source layout still
  cost 306,504 bytes more than `lag` on dictionary IDs.
* `stratified` cut bytes by 29.48% versus `plain`. It built faster in
  seven blocks, with a median time reduction of only 0.81%. The small
  rate lead over `main` was 0.009%. That exploratory comparison favored
  `stratified` in five of eight blocks.

## Design and uncertainty

The controller sampled one permutation of the eight writer labels and one
permutation of the eight row shifts with `SystemRandom` before running.
Each Williams row adds its shift modulo eight to `0 1 7 2 6 3 5 4`.
The realized shifts were `1 6 7 3 5 0 4 2`. Each writer occupied each
position once. Each of the 56 possible ordered pairs of different writers
appeared once as adjacent starts **within** a block. Each writer came
before each other writer in four blocks and after it in four.

For each contrast, divide right build time by left build time within
each of the eight blocks. A ratio above one means the right writer took
longer. The recorded descriptive rule required all eight pairs, at least
seven changes in one direction and a median strictly below 0.95 or above
1.05. Of **11 planned contrasts**, three met the slower rule and eight
were inconclusive. None met the faster rule.

| Left → right | Slower blocks | Median increase | Observed range | Median omitting one block |
| --- | ---: | ---: | ---: | ---: |
| lag-source → lag-shared | 8/8 | 5.484% | 0.499–8.168% | 5.041–5.927% |
| main → lag-source | 8/8 | 6.780% | 1.545–11.118% | 6.504–7.056% |
| main → lag-shared | 8/8 | 12.064% | 5.815–14.937% | 11.983–12.146% |

[All ratios](pairs.tsv) include the 11 planned comparisons and 17
additional exploratory pairs, with the rule left blank as `-` for the
latter. `median` uses paired ratios. `arm_ratio` divides the two arm
medians. Taking the reciprocal of `arm_ratio` gives the rate ratio.
The two summaries can differ.

Two exploratory checks test sensitivity to order. The last column above
ranges over eight medians, each omitting one block. The `mirror_*` columns
pair blocks with exactly reversed schedules (1/5, 2/8, 3/4, 6/7). For
each pair, take the geometric mean of its two time ratios. If log time
has a common linear slope by slot within the pair, the equal and opposite
position gaps cancel that slope. Comparing `lag-shared` with `main`,
all four mirrored estimates were higher by 8.93% to 13.45%. Isolating
sharing on V24, the range was +2.37% to +6.59%.

The eight orientations were constrained by two shared random permutations.
An independent sign test across blocks would assume extra randomization.
There are no confidence levels or multiplicity-adjusted decisions here.
Each structural check ran between builds. The preceding writer can affect
cache state both directly and through verification. Carryover between
blocks, longer histories, temperature and nonlinear drift may still affect
the result. No system cache eviction occurred.

## Why repeat the builds

The [earlier panel](earlier.tsv) ran ten arms twice in opposite orders,
including query stages between builds. Its two `main` builds took 2.777
and 2.029 seconds. Dividing arm medians, `lag-source` and `lag-shared`
had appeared faster than `main` at 0.921 and 0.935. The balanced
follow-up yielded **1.059 and 1.121**. Six of ten planned contrasts
with preceding observations changed direction, using either summary.
`source` had no preceding observation. The data cannot isolate the cause of these
reversals.

All 20 earlier builds and checks succeeded and remain separate. The
earlier reader variants `lag-scalar` and `lag-spans` used the `lag-source`
writer, while `stratified-spans` used `stratified-source`. The earlier
`lag-spans` arm had its own ratio of 0.943 versus `main` by arm medians.
Each variant keeps its original trial and slot. These starts never
augment a writer's eight scored builds. Only build and verification fields from the earlier
panel appear here.

## Reproduction boundary

The [input fixture](../../vldb/value_study/SOURCES.md) is `bsbm` from
the synthetic BI generator. Its 1,256,488,391-byte N-Triples file has
SHA-256 `f3459878d3f887ceb86927ad48e75ab3cdffd3525f9196cc1c9ff91872a822f9`.
The registered line count and Jena distinct count are both 9,207,080.

The public generator previously rejected the `scale` argument passed
by the preparation script. Both registered inputs now regenerate byte
for byte in fresh directories. The following commands reproduce this
check against the recorded sizes and hashes.

```sh
DATA=$(mktemp -d)
for suite in bsbm bi11; do
  python3 -B bench/vldb/value_study/prep.py "$suite" --stage source --data "$DATA"
  wc -lc "$DATA/$suite.nt"
  shasum -a 256 "$DATA/$suite.nt"
done
```

The second input, `bi11`, has 101,277,080 lines and 13,974,446,481 bytes
with SHA-256 `9f39847f0d8dd263991e47b8147121fe54b6a67e2aad1cc6f7a925b59fd23ca9`.
Its only role here is checking the scale parameter. Every timed start
in this archive used `bsbm`.

| Program | Source revision | CLI SHA-256 |
| --- | --- | --- |
| Main80 | `ed2117194466b8811761daee16da93db38980bb7` | `26e9dc9a542657cf5437076c2600b5800f8d96e5ae5ae5fb7af81a9169658307` |
| V24 | `39904eba86bfe5a52b8207f2c33987fbae8da584` | `ed9fdb3bec801c1b0c9c3a1017e94caf7bd5d996a7058bb670fe9d165d860167` |

`main` means the frozen control above. Every other writer used V24.
**V24 is experimental.** The associated study notes report 17 CLI test
failures expecting the previous RDFIDX07 marker and two storage trace
tests requiring count updates. The test-only revision
`6648ff7033187d7fd795b19955c47a8c3f606677` was never measured here.
These build receipts do not resolve the test failures or establish
query correctness.

The host was one 10-core Apple M1 Max with 64 GiB RAM on a single macOS
boot, Python 3.12.12 and Rust 1.100.0 for `aarch64-apple-darwin`.
A new measurement needs access to both source snapshots. In separate
clean target directories build each revision with the release command
below. Prepare the graph once from the study harness.

```sh
cargo +1.100.0 build --release --locked --features server \
  --bin triplelight --example embedded_bench
python3 -B bench/vldb/value_study/prep.py bsbm --stage source --data "$DATA"
```

Run serially in [recorded order](builds.tsv). For each slot create a
fresh scratch directory and an absent image path beneath it. Before
each child clear `TRIPLELIGHT_*`, `TL_*`, `RAYON_*` and `BENCH_*`,
then set `RAYON_NUM_THREADS=4`. Apply only the following writer overrides
during the build. A dash means unset.

| Writer | TL_VALUE_IDS | TL_ADAPTIVE | TL_SHARED_POS | SPO / POS version |
| --- | --- | --- | --- | --- |
| main, plain | - | - | - | IDX05 / IDX05 |
| stratified | - | stratified | - | IDX17 / IDX17 |
| lag | - | lag | - | IDX18 / IDX18 |
| source | source | - | - | IDX05 / IDX05 |
| stratified-source | source | stratified | - | IDX17 / IDX17 |
| lag-source | source | lag | - | IDX18 / IDX18 |
| lag-shared | source | lag | share | IDX18 / POS18 |

`source` requests source ordering and inline value IDs together.
The manifest is RDFSNAP8 for this layout and RDFSNAP6 otherwise.
Header version 17 permits tag-separated packing. Version 18 also
permits lagged differences. The headers do not count selected frames.

```sh
"$WRITER" build-disk "$DATA/bsbm.nt" "$IMAGE" \
  --build-external --orders=4 --parallel-load=4 --build-memory-mb=4096
# After a successful build, start a fresh V24 child without writer overrides.
"$V24" verify "$IMAGE" --cache-mb=256 --scratch="$SCRATCH"
```

The [measurement helper](../../vldb/value_study/process.py) at capture
had SHA-256 `4c45e4664943fc5aca604ba30f3504ba89ed4294df1303c9eb2e1cd7e2850c50`.
It measured child launch through `wait4` with a 1,800-second watchdog
per child.
The 4,096 MiB build budget is advisory. Peak RSS is the child's
`ru_maxrss`. During construction a sampler walked the image tree with
50 ms waits between scans. Scratch is the largest observed sum of file
lengths under dot-prefixed components. Its peak equalled the peak for
all visible files in every build. It can include staged final data and
miss unlinked or short-lived files. Allocated blocks, host-wide memory
and verification scratch were unmeasured. V24 verified every image,
including Main80's. Its structural checks compare permutations and
references internally. They do not compare the stored RDF graph to a
separate parser.

## Archive provenance

The schedule SHA-256 is `d259a2eaaea168fcb5197105284e5ca5390eb47966d30dfebb9695af31c0719d`.
The original ledger hash is `477fcaab7d823c8b7a9f5dad0181cc70a2fd29ec9cb9a5be4ccb311c8e59730b`.
The decoded public data hash is `6df67b9b9cf4586b3c4b386ce64f44e5fcbf656ac74526f852bde911bb6ac48f`.

Custodians of the original receipt tree can regenerate the compressed
record and TSV files in a new directory.

```sh
python3 -IB -W error bench/vldb/value_study/balanced_builds_pack.py \
  "$RECEIPT_ROOT" "$NEW_OUTPUT"
```

The [exporter](../../vldb/value_study/balanced_builds_pack.py) checks
the frozen plan, manifests, per-slot records, 325 sidecars, prior panel,
original summary and independent fraction review. The redacted archive
includes process counters, relative times, file inventories, code and
receipt digests. It omits boot identifiers, absolute clocks, private paths,
raw logs and query results. Four log digests per slot can be rebuilt from
the observed fixed messages and component sizes. The fifth commits to the
private result record. Public replay cannot rederive that private hash,
authenticate the machine or prove execution of a particular binary. The
programs, full snapshots and 1.26 GB input are external to this archive.
