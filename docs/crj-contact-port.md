# Weighted reachability on sorted and hashed frontiers

This integration starts from `b96c761af5e58ad24f9e5b5373e9580a730b05c0`.
It brings weighted factors, direction selection and first-contact plans
to the existing ordered-prefix frontier. Historical experiments use their
own pinned binaries. Nothing here assigns those clocks to this build.

## Select an experiment

The default planner keeps its existing intersection and reachability
choices. The following variables gate independent experiments.

| Control | Meaning |
|---|---|
| `TL_REPR_INTERSECT=cursor`, `packed` or `auto` | Choose the candidate operator for a unary list intersection. An unavailable direct kernel can decline to cursors. |
| `TL_FACTOR_COUNT=factor` | Select the separate bounded weighted COUNT producer on eligible expressions. |
| `TL_CRJ=meeting`, `TL_CRJ_FACTOR=contact-recover` and `TL_CRJ_SWEEP=row` | Request a weighted positive-length path count with delayed ownership and one active row. |
| `TL_CRJ_SWEEP=column` | Reverse both endpoint order and path orientation. |
| `TL_CRJ_FRAME=carry` with `TL_CRJ_FRONTIER=ordered` or `limited` | Keep increasing initial discoveries together and hash the remaining tail. |
| `TL_REPR_LOG`, `TL_CRJ_LOG` and `TL_CRJ_FACTOR_LOG` | Record the selected representation, traversal and factor receipts in separate files. |

The endpoint producer supports one global `COUNT(*)` over a joined
pair of positive endpoint factors and a supported closure. It
preserves multiplicities. A query with repeated endpoints, a nullable
path in the contact modes, an unsupported factor, a failed exact count
or an exhausted reservation can decline to the normal executor. An
empty or oversized intermediate cannot silently become a positive
path proof. The sparse staged cover and row replay controls keep their
own input, memory and ordering rules.

## Before

```mermaid
flowchart TD
    A[Simple endpoint lists] --> B[Count rectangle]
    R[Explicit candidate rows] --> S[Staged cover and row replay]
    B --> T[Private traversals]
    S --> T
    T --> F[Sorted initial discoveries and hashed remainder]
    T --> G[Checked adjacency probes]
```

## After

```mermaid
flowchart TD
    P[Bounded directory profile] -. optional estimates .-> X[Intersection selection]
    X --> B[Checked final lane or cursor fallback]
    B --> W[Keys and positive multiplicities]
    W --> D[Directed product]
    P -. optional estimates .-> D
    D --> C[Linked scan and optional owner replay]
    C --> T[Private traversals]
    A[Simple endpoint lists] --> T
    R[Explicit candidate rows] --> S[Staged cover and row replay]
    S --> T
    T --> F[Ordered interval and hashed remainder]
    F --> K[One stable arrival ordinal]
    K --> C
    T --> G[Checked adjacency probes]
```

Profile estimates select among semantically valid alternatives.
`planned_intersection` delegates to the existing storage method when
the selector is unset. A forced cursor plan or a declined packed scan
keeps the original logical cursor path. All storage errors still reach
the executor. The weighted planner borrows the endpoint arrays and
retains the producer's reservation while the product is live.

**Arrival identity.** The traversal appends a newly discovered
`(role, term)` once to an insertion-ordered array. Binary search in the
increasing prefix and lookup in the hashed tail return indices in that
same array. Appending a duplicate cannot change an earlier rank.
A one-based arrival watermark therefore has the same meaning across
the hash, ordered and limited controls. Rebuilding a row discards no
column ordinal. The ledger uses only column ordinals and graph IDs.

**Growth.** A prospective distinct arrival may break prefix order.
The reservation check allows the next full record buffer to coexist
with the previous one and considers hash expansion using only the
unsorted tail. The limited layout can try its smaller geometric step
on refusal. The guard uses the preferred size and can release an
optional index early. Reclaiming a row refunds only physically dropped
buffers. Existing small buffers retained for reuse remain charged.

## Reproduction boundaries

The weighted path implementation starts at `c5dd4244`. The opt-in
minimum-root schedule starts at `3b9d0075`. First contact starts at
`f8f9103d`. Owner replay, sorted factor lookup and the combined
control come from `96668d25`, `80e7c6b9` and `d139e502` respectively.
Each imported code commit retains its full source SHA. The integrated
frontier handoff adds ordinal lookup, growth accounting and tests.

Use the exact revision named in each study to reproduce its measurements,
including any historical projected-frame configurations. A current
binary may have different frame controls, memory bounds and optional
cost policies. Result verification reads archived typed answers,
digests, work and failures independently of the live worker.

## Diagnostic parity

The ordered control suite compares two executables under the same
`control` frame instrumentation. Native frontier selection retains
the hash layout for this comparison. The 461 paired records cover
160 linked admission diagnostics, 224 owner transfer cases, 24
row-lifetime cases, 16 combined controls and 37 pressure attempts.
All 437 completions and 24 budget refusals matched. We check every
shared non-clock field including the cutoff prefix of interrupted
attempts. The port adds seven separately hashed frontier counters.
These comparisons certify the retained controls only. The mixed-layout
unit tests exercise actual transitions from sorted to hashed storage.

| Build | Commit | Local unit-test binary SHA-256 |
|---|---|---|
| `codex/vldb-contact-recover-measured` | `d139e50295e7171e05a5462268c35a119cd2ab31` | `2b586fc744a00f6e9e6faf2286e7986d544347ef0730ba33783adc28371f7526` |
| `codex/vldb-contact-port-measured` | `6bb47efc5b28eb6ba40a6dda97b8ef000b791590` | `8e0e89342c50384d34118c6fa45dabdd3b51211748d3fff66dcb8044b2f874a4` |

The [complete paired records](../bench/results/crj-contact/port/controls.json.gz)
retain both sets of native timing counters, with archive SHA-256
`9497c5930391a36262d3613f329e2ca0db2db9ad2d015233610713379fae0790`.
Timing fields can differ across runs. Their values are excluded from
the shared and port hashes in the [checks](../bench/results/crj-contact/port/checks.json).
These unoptimized diagnostic records do not estimate throughput.

Run the following offline audit from the evidence checkout.

```sh
python3 -B bench/vldb/crj/contact_port.py | cmp - bench/results/crj-contact/port/checks.json
```

For fresh records, set `MEASURED` and `PORT` to clean checkouts of the
two pinned commits and `WORK` to an empty absolute directory. Run
in a clean shell on a 64-bit machine with Rust 1.100.0.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0
export RUST_TEST_THREADS=2 TL_CRJ_FRAME=control TL_CRJ_FRAME_ORDER=1
capture_contact() (
  cd "$1"
  cargo +1.100.0 test --locked -p triplelight-exec --lib -- \
    path::crj::rectangle::tests::contact::window:: \
    path::crj::rectangle::tests::contact::transfer:: \
    path::crj::rectangle::tests::contact::rent:: --nocapture
)
capture_contact "$MEASURED" > "$WORK/original.log"
capture_contact "$PORT" > "$WORK/port.log"
python3 -B bench/vldb/crj/contact_port.py --logs "$WORK/original.log" "$WORK/port.log" \
  --save "$WORK/paired.json.gz" | cmp - bench/results/crj-contact/port/checks.json
```

The archive records the raw dispatch payload of each diagnostic.
The checker groups those payloads by scenario and policy before
comparison so parallel test completion order does not affect replay.
Repeated diagnostics for any one key retain their original order.
