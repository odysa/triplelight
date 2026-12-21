# Page pricing and single-file transfer verification

Six existing journals contain 17,696 frames in total. The seven
placements per journal give 42 reports, with 30 distinct placements
after grouping by the exact set of selected descriptor ranks. Across
those 30, the [irregular page bound](pos-irregular-page-proof.md)
certifies at least **679 pairs**, compared with 674 using the prior
[byte departure](pos-departure-proof.md) rule. The fixed feasible
pooled schedules use 774 pairs. The new lower bound closes the
gap on 10 placements. The improvements are small and concern the
certificate. They cause no change to the schedules.

The [protocol](pos-frame-transfer-protocol.md) reserved the Linux
capture for separate evaluation. The generated pressure schedule
below has the same frame count as the expected holdout and no RDF
terms. All computations in this report ran on a shared Darwin arm64
host. Raw observations include CPU time, wall duration, peak resident
memory, process counters, executable hashes and input hashes. These
measure replay overhead. They establish no latency, throughput,
physical write, ingestion or storage gains.

## From one gzip file to independently checked measurements

The [Python verifier](../bench/vldb/packed_study/frame_transfer.py)
reads one `frames.gz` and the row count. It bounds the compressed
file at 41 MiB and inflation at 40 MiB. It validates every rank and
strict per-descriptor decision, reconstructs logical and physical
extents under the 256 KiB request cap and simulates the bounded
admission rule using a sorted deadline list. It compares **438 of
438** reconstructed records with the original capture, including
all decisions, negative comparisons and schedule choices. The
working arrays contain 14 bytes per frame. Python interpreter and
object overhead are additional.

A journal gives rank order, lengths, key counts, continuation flags,
selected masks and candidate donor lengths. It lacks the graph and
projected RDF values. The check establishes consistency with a
capture and its digests. It cannot prove that the original extractor
observed the right RDF terms. See the earlier [physical output
checks](pos-pool-results.md) for separate byte and query verification.

```mermaid
flowchart LR
    subgraph Before
        A[Capture] --> B[Replay masks and bounded schedules in Rust]
        A --> C[Pooled schedules and byte bounds]
    end
    subgraph After
        J[Single compressed journal] --> D[Independent Python census]
        J --> E[Affine page prices]
        J --> F[Discrete neighboring support]
        E --> F
        B --> G[Verify transcript and upper witnesses]
        C --> G
        D --> G
        F --> G
    end
```

## Registered controls

Each row sums all seven proposed placements for one journal.
A placement rejected by the earlier price rule remains available for
counterfactual analysis. The 33 admitted reports and the 9 vetoes
include repeated placements and should not be interpreted as
independent samples. Each feasible count uses the same 496-page,
96-slot staged pool. It also serves as a direct upper bound since
direct service can skip terminal staging.

| Input | Admitted | Distinct | Physical cap | Prior bytes | Inline price | Directory floor | Feasible |
|---|---:|---:|---:|---:|---:|---:|---:|
| Synthetic V5 | 7 | 6 | 88 | 172 | 175 | 140 | 218 |
| Synthetic V6 | 4 | 3 | 70 | 77 | 77 | 70 | 111 |
| SP² V6 | 6 | 6 | 319 | 335 | 335 | 321 | 382 |
| Citations V6 | 7 | 6 | 16 | 14 | 16 | 16 | 16 |
| Ontology V6 | 4 | 4 | 35 | 35 | 35 | 35 | 35 |
| Compact V6 | 5 | 5 | 238 | 244 | 244 | 238 | 252 |
| All 42 | 33 | 30 | 766 | 877 | 882 | 820 | 1,014 |

The two terminal rules give identical integer bounds on **all 42**
placements, despite different real support values. The directory
floor loses to inline pricing 27 times and ties 15 times. Three
synthetic V5 rows gain one pair over the previous byte certificate.
For inline and high-call citations, the separate page capacity
already raises the lower bound from three to four. Summing only
admitted rows gives 716 lower versus 823 feasible, up from 711.

The prior comparator is the largest of three capped byte departure
bounds. Its 256 KiB capacity also covers direct page schedules in
this experiment. A physical prefix occupies at most 253,952 bytes.
Even an additional maximum-width frame and entry cost at most
6,207 bytes. Thus every direct run is below 262,144 bytes. This
argument would need rechecking after a change to frame width or
workspace. The equal-slot writer can use bytes differently and
its pair count cannot serve as a witness for this page lower bound.

## Generated stress case

The generated trace interleaves 96 chains of 512-byte bodies. All
seven placements are equivalent. It has 4,896,750 records, with
no selected descriptors and no dictionary. This is an additional
engineering control.

| Certificate or schedule | Direct | Staged |
|---|---:|---:|
| Per-run physical capacity | 10,560 | 10,656 |
| General inline price | 464,969 | 465,886 |
| General directory floor | 517,913 | 518,581 |
| [Specialized stationary certificate](pos-page-prices.md) | 519,318 | 520,415 |
| [Periodic feasible witness](pos-page-prices.md) | 521,016 | 526,182 |

Here the directory floor wins because many short concurrent runs each
need a directory page. Its bound remains below the specialized one
by 1,405 direct pairs and 1,834 staged pairs. The general worker
peaked at 131,301,376 resident bytes. The independent verifier peaked
at 124,043,264. Each process also consumed an input stream of
39,174,000 raw bytes. The 256 KiB refers to the simulated writer's
output buffer. It does not include these offline processes.

## Reproduction

The [archive](../bench/results/vldb-pos-frame-transfer-v1) contains
one compressed record per input plus a [summary](../bench/results/vldb-pos-frame-transfer-v1/summary.json).
The summary arrays are, in order, the physical per-run bound, the
inline-account bound and the directory-floor bound. The archive pins
the price worker to `ea5be3fb48e39e0a72a80f570ddc10da2ddcb34f` and
the second worker to `0a50491f3f0f1fd59404eb3b9f56f69011047a03`.
Both use standalone Rust without the storage engine.

```sh
set -eu
p=bench/vldb/packed_study
r=bench/results
t=$(mktemp -d)
rustc +1.100.0 --edition 2024 -O -D warnings "$p/buffer_replay.rs" -o "$t/replay"
rustc +1.100.0 --edition 2024 -O -D warnings -C overflow-checks=yes \
  "$p/page_verify.rs" -o "$t/check"
python3 -B "$p/test_page_interval.py" "$t/replay"
python3 -B -m unittest discover -s "$p" -p 'test_page*.py'
python3 -B "$p/check_page_transfer.py" "$r/vldb-pos-frame-transfer-v1" \
  --replay "$t/replay" "$t/check"
```

The direct differential suite covers 280 models. The small simultaneous
tests cover 116,640 combinations of permutation, payload widths, account
and terminal rule. Full replay recomputes the original 438 transfer
lines and all 196 page bounds, including neighboring integer support.
Resource counters can vary across reruns. Raw numerical transcripts
must agree exactly.

For a single input, reconstruction requires only the compressed file
and the exact row count. The optional receipt binds the reconstruction
to the original worker.

```sh
g="$r/vldb-pos-journal-v1/sp2-v6"
python3 -B "$p/frame_transfer.py" "$g/frames.gz" --rows 1000206 \
  --receipt "$g/receipt.json" --record "$t/reconstructed.json"
```
