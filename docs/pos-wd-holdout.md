# Held-out POS reconstruction on 1,253,567,798 triples

All 4,896,750 frame completions in the reserved Linux
`derived-55-v1` journal passed the two independent readbacks.
Both the standalone Rust verifier and the Python reconstruction
matched **73 of 73 records**. Sharing all eligible POS payloads
would reduce the six-file snapshot from 21.10105 to 19.93448
bytes per triple under unchanged metadata. It would also add
87,466,444,676 requested bytes and 119,016,168 positional reads in
a modeled complete sweep of the nonempty predicate-object keys.

These are held-out placement and scheduling results under the
[pre-existing protocol](pos-frame-transfer-protocol.md). The Linux
audit checked a pre-existing immutable four-order V5 snapshot and
wrote an observation journal. The alternatives below are projections
on that completion order. No alternate POS file was emitted. A
physical build and a query benchmark would be separate experiments.

```mermaid
flowchart LR
    subgraph Development
        A[Six small journals] --> B[Freeze pricing, writers and verifier]
    end
    subgraph Holdout
        C[Immutable Linux snapshot] --> D[Read-only engine audit]
        D --> E[Bounded journal and receipt]
        E --> F[Independent Rust reader]
        E --> G[Independent Python reconstruction]
        E --> H[Writer forecasts and integer bounds]
        H --> I[Independent supporting prices]
        F --> J[Cross-check commitments and counters]
        G --> J
        I --> J
    end
```

## What was verified

The [audit](pos-buffer-audit.md) checked main-file identities,
directories and the registered snapshot signature. It verified
candidate projections against independent POS payloads and row
comparisons. The independent replay consumes only a bounded
`frames.gz` and the row count. It checks the rank permutation,
lengths, prefix continuations, strict descriptor comparisons and
complete scheduling and price transcript. It validates 24 price
and cost lines, 42 slot configurations, six choices and one final
geometry line. It cannot reestablish the original RDF values from
the journal. The separate private-envelope check binds all 16
transport archive members to their digests without extraction.

The audit admitted a 219,971,296 B operator reservation against
268,435,456 B. The earlier layout estimate was 650,885,296 B.
There were 8,604 predicates, 5,954 unfinished frames at peak,
10,948,984 PSO body bytes decoded, and zero reported transpose
staging or spills. Linux recorded 119,468,032 B peak process
RSS, below the logical reserve. This does not bound a full build.
The process took 187.194 s including verification and writing the
39,174,000 B raw trace. Compression took another 2.580 s and
produced 16,597,816 B. Offline replay used separate one-worker
runs on a shared Darwin arm64 host. No VM code was executed during
the independent replays. Elapsed times here measure only diagnostics.
Cache state was uncontrolled.

## Storage and modeled requests

Each of 369,686,747 nonempty `(P,O)` keys is scanned once. Read
complete overlapping POS frames in order at a 256 KiB request cap.
Each overlapping key pays separately for every donor request.
There is no reuse across key scans or sharing of a donor between
descriptors. The [objective](pos-ordered.md) with parameters `q,c`
prices `q` sweeps per thousand stored copies and values one call at
`c` byte equivalents. The six reference sets come from the original
engine, with **seven distinct placements** including inline. Each
shared rank costs 22 B. The inline control has 4,546,970,882 B of
POS payload, 26,451,598,094 B overall, 438,854,533,755 requested
bytes and 369,687,854 primary calls.

| Arm | q | c | Shared ranks | POS bytes saved | Whole B/triple | Extra requested B | Extra calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Inline | — | — | 0 | 0 | 21.10105 | 0 | 0 |
| Unpriced | 0 | 0 | 1,935,431 | 1,462,377,987 | 19.93448 | +87,466,444,676 | +119,016,168 |
| Light | 100 | 256 | 1,139,745 | 618,518,757 | 20.60764 | +1,211,727,049 | +1,705,244 |
| Heavy | 1,000 | 64 | 23,486 | 15,267,894 | 21.08887 | −42,368,493 | +292,262 |
| High call | 1,000 | 256 | 4,732 | 2,752,556 | 21.09886 | +422,607 | +5,348 |
| Light transfer | 100 | 0 | 1,172,740 | 651,320,564 | 20.58148 | +1,453,018,414 | +2,211,954 |
| Transfer | 1,000 | 0 | 74,004 | 44,796,452 | 21.06532 | −14,274,159 | +342,824 |

Unpriced sharing saves **32.1616% of the POS payload** and 5.5285%
of the six-file snapshot while increasing modeled scan bytes 19.9306%.
The whole-file estimates replace only the POS body size in the
existing file inventory. Both independent and shared files still
need their directories, headers and other permutations. They use
the same dictionary. The journal itself is excluded.

Heavy and transfer reduce both stored and requested bytes, but
every shared arm increases call count. None dominates inline on
all three axes. The improvements in requested bytes of these two
arms are 0.00965% and 0.00325% respectively. Even modest differences
in donor locality matter at that scale.

Ordered placement passes the declared score rule on all six
proposals. Scatter is vetoed on heavy and high call. It loses
4,078,045 and 171,077,027 byte equivalents respectively to the
independent control. Ordered heavy improves that control by
38,931,619 byte equivalents. High call improves it by only 960,861.
The [transfer bound](pos-stream.md) leaves at most 28 and 38
primary requests unpriced on these ordered proposals. That is at
most 1,792 and 9,728 byte equivalents of further improvement under
the same objective. The other four ordered scores have zero gap.
Tuning primary-boundary choices alone has limited headroom here.
Changing the donor access model could have a larger effect.

## A scheduling reversal

The original inline writer predicts 1,324,050 payload and directory
pairs. All seven equal-slot winners use eight slots. For the
[pooled controls](pos-admission-protocol.md) keep 496 pages of
512 B, 96 pending prefixes, separate payload and directory spans
and the 64-view dyadic gather limit. Each predicted call count
includes two final file writes. A scalar pair costs two calls.
A vector pair can require more calls depending on fragmentation.
Short writes and retries are outside this forecast.

| Placement | Equal calls | Pool size0 | Pool two1 | Pool step1 | Staged lower pairs | step1 pairs |
|---|---:|---:|---:|---:|---:|---:|
| Inline | 845,454 | 986,499 | 446,775 | 430,703 | 151,872 | 206,509 |
| Unpriced | 756,852 | 885,947 | 423,149 | 408,456 | 145,809 | 197,088 |
| Light | 808,830 | 947,153 | 434,125 | 418,323 | 146,395 | 201,180 |
| Heavy | 844,636 | 979,196 | 446,757 | 430,453 | 151,736 | 206,344 |
| High call | 845,342 | 980,492 | 446,792 | 430,579 | 151,845 | 206,465 |
| Light transfer | 806,800 | 941,441 | 433,369 | 417,847 | 146,274 | 201,012 |
| Transfer | 842,800 | 978,659 | 446,131 | 429,720 | 151,488 | 206,078 |

Largest-prefix eviction (`size0`) loses to equal slots in all
seven placements. Inline has 469,868 pressure splits across only
4,049 ascending chains. The [earlier registered
candidate](pos-admission-results.md) `two1` gains here despite
its earlier regressions. It examines 8,024,412 candidates, including
7,983,254 second steps, in inline alone. The one-step policy `step1`
wins all seven call comparisons among the twelve policies in this
study. That ranking is a hindsight result. Bypass itself contributes
little and sometimes hurts. Switching `two0` to `two1` saves 156
calls on inline and adds 171 on light.

Call savings also do not imply less data movement. The inline
equal-slot winner copies 4,575,693,707 B. Pool `size0` stages
4,716,989,057 B and `step1` stages 4,698,764,073 B. An in-place
gather with `size0` would add 8,386,365,440 B of moves. This study
provides no CPU or physical write advantage. Future work should test
the one-step policy across different completion orders before using
it in a writer.

The [page bound](pos-irregular-page-proof.md) uses the same
496-page budget and an independent neighboring-price check for
both terminal rules and both mass conventions. For inline the
prior byte bound is 148,828 pairs, the direct page bound 151,514
and the staged page bound 151,872. The directory-floor variant
loses at 149,970 staged pairs. In contrast to the six [development
journals](pos-frame-transfer-results.md), all seven placements
give a strictly stronger staged than direct certificate. These are
lower bounds on pairs. They do not establish optimality of a
schedule or a corresponding bound on time.

## Reproduction and retention

The [aggregate ledger](../bench/results/vldb-pos-wd-v1/holdout.json.gz)
contains the engine receipt, both independent verification reports
and all five worker transcripts. The [summary](../bench/results/vldb-pos-wd-v1/summary.json)
stores exact integers. Gains and score gaps are scaled by 1,000.
Each policy tuple is pairs, calls, bypasses and inserted bytes. Each
page tuple is capacity, inline-price and directory-floor bounds.
Resource counters belong to the corresponding diagnostic process.
All stages completed. The Rust `compared_baseline` field is false.
The independently reconstructed evidence is from the same Linux
journal. No separate first Linux audit is assumed.

```sh
p=bench/vldb/packed_study
python3 -B "$p/wd_holdout.py"
python3 -B -m unittest discover -s "$p" -p 'test_wd_holdout*.py'
```

The commands above need only the committed files. The complete
reread below requires authorized access to the original private
`receipt-journal` directory `s`. Preserve the received `journal.tgz`,
its inventory, extracted contents and transport receipts together.
Keep an immutable copy of the original capture. Preserve compressed
bytes exactly. Regenerating a gzip stream can change its hash. The
[envelope checker](../bench/vldb/packed_study/wd_journal_source.py)
binds the received archive and code commitments. Hash checks require
a trusted copy of the commitments.

| Object | SHA-256 |
|---|---|
| Returned archive | `c5c2a00d2140e16db638c325e64fab1a66c499ce9baa50f20779c9edd188c2e9` |
| Compressed frames | `6e0ff775d2b3f2fd2d1c0c5a932ac42da65f0cf956be155b573ccb123dedf883` |
| Inflated frames | `91cba3773042f2f14fdc8702a54ee7a28104040296ed592b35240e87d746ad0d` |
| Independent Python report | `f36226a740f1c00ac7fcec27df6d2d55c62678f24835011f4aa3f2d0cc2f4ecd` |

```sh
python3 -B "$p/wd_holdout.py" --source "$s"
```

The private check reconstructs all 73 lines using Python. To
recompute every other forecast, use a fresh directory and these
standalone workers. The measured binaries predate the holdout.
[The consolidated source](https://github.com/odysa/triplelight/commit/1707830155dda5c491e28b8be56ca1a5e46cedfd)
contains the worker modes used here. The historical source revisions
for [original verification](pos-buffer-audit.md), [writer](pos-forecast-results.md),
[byte pricing](pos-departure-results.md), [admission](pos-admission-results.md)
and [page pricing and support](pos-frame-transfer-results.md)
are preserved separately. Executable digests can vary across builds.
The final comparison checks logical counters, input digests and
the new worker dependency links independently of the timings.

```sh
set -eu
j="$s/journal"
r=$(mktemp -d)
rustc +1.100.0 --edition 2024 -O -D warnings "$p/buffer_replay.rs" -o "$r/replay"
rustc +1.100.0 --edition 2024 -O -D warnings -C overflow-checks=yes \
  "$p/page_verify.rs" -o "$r/support"
python3 -B "$p/frame_transfer.py" "$j/frames.gz" --rows 1253567798 \
  --receipt "$j/receipt.json" --record "$r/frames.json"
python3 -B "$p/buffer_audit.py" verify "$j" "$r/replay" > "$r/replica.json"
python3 -B "$p/writer_replay.py" "$r/replay" "$r/writer.json" --journal "$j"
python3 -B "$p/page_forecast.py" "$r/replay" "$r/writer.json" "$r/price.json" --journal "$j"
python3 -B "$p/page_support.py" "$r/support" "$r/price.json" "$r/support.json" --journal "$j/frames.gz"
python3 -B "$p/departure_replay.py" "$r/replay" "$r/writer.json" "$r/departure.json" --journal "$j"
python3 -B "$p/admission_replay.py" "$r/replay" "$r/admission.json" --journal "$j"
python3 -B "$p/wd_holdout.py" --compare "$r"
```
