# Weighted reachability on compact YAGO

The original `typed-targets` query completed at 128 MiB under all ten
forced factor plans. Default execution reached its memory limit on both
interfaces. The factorization was already sufficient to recover this
case. More elaborate rank structures reduced the number of explicitly
handled pairs, but often increased latency on the original questions.

The [full report](../bench/results/crj-contact/yago/report.md) covers
all 92 labels and every failed request. The [diagnostic
ledger](../bench/results/crj-contact/yago/ledger.json.gz) and
[mirrored timings](../bench/results/crj-contact/yago/times.json.gz)
retain the original receipts. No production setting changes.

## What the experiment measures

The graph is the **299,694-triple compact subset** from the YAGO v1
protocol. We kept the 34 and 20 questions of the two YAGO v2 families
and all 20 new sibling questions from YAGO v3 byte-identical. The
surveyed queries and graph were available during development. We
separately added 18 diagnostic cases. We used the same worker revision
as the [adversarial folded-mask study](crj-contact-mask.md), on the
local Darwin arm64 host. The four-index image used 9,270,738 bytes in
total, including the dictionary and manifest. Shared POS and adaptive
encoding were off. This worker study makes no claim about ingestion,
billion-scale storage, the frequency of eligible queries, or cold reads.

```mermaid
flowchart LR
  subgraph Before
    A[Generated positive-length counts] --> C[Five forced plans]
    C --> D[Event and decision checks]
  end
  subgraph After
    Y[Compact YAGO and 74 frozen texts] --> Q[92 labels]
    B[18 multiplicity and direction controls] --> Q
    B --> E[Direct bag counts plus two external engines]
    Q --> F[Default and five plans in both sweeps]
    F --> V[Typed answers and complete failed attempts]
    E --> V
    V --> T[81 factorized labels in fresh mirrored runs]
  end
```

The original target hashes come from each family's direct equations.
For a new positive-length control we traverse from every source,
initializing its queue with outgoing neighbors. Reaching the source
again requires a nonempty cycle. A star also credits identity, since
both endpoints in these controls have active graph witnesses.

For independent witness variables the contribution of a reachable
pair `(s,t)` is the product of its endpoints' outgoing degrees on the
selected predicate. Sharing the witness changes this to the size of
their neighbor intersection. Swapping endpoint order and applying
inverse closure must preserve the count. Four base templates yield
16 controls across these variations. For a triangle pair of controls,
choose the subject with the largest direct triangle bag and break ties
by IRI. Count every first-witness and target combination joined by an
edge, then by a positive path. This catches accidental duplicate removal.

| Probe | Distinct positive pairs or targets | Bag COUNT |
|---|---:|---:|
| `zone-01-bag` | 845 | 33,814 |
| `zone-01-shared` | 801 | 2,765 |
| `members-01-bag` | 14 | 965 |
| `class-01-parent-bag` | 3,826 | 15,440 |
| `class-02-grand-bag` | 1,049 | 1,150 |
| `triangles-edge` | 11 | 12 |
| `triangles-closure` | 27 | 162 |

An independent [PyOxigraph 0.5.13 run](../bench/results/crj-contact/yago/ox.jsonl)
matched all 18 additional targets. [Jena ARQ 5.4.0](../bench/results/crj-contact/yago/arq.jsonl)
agreed on 15, with eight-second expiries for `zone-01-bag`,
`zone-01-inverse` and `zone-01-star`. All three expired again at
[60 seconds](../bench/results/crj-contact/yago/late.jsonl). These
external calls check correctness. Their JVM, cache and resource budgets
differ from the native study.

## Controls, failures and verification

Each diagnostic arm used a fresh process per surface and two requests
per label. The query cap was 128 MiB, the cache budget 32 MiB, the
timeout five seconds, the response bound eight rows and 64 KiB.
The Rust worker used the embedded ID interface. HTTP used the local
server. Both used one Rayon thread. Default execution had no CRJ,
factor or frame override. Forced arms used `TL_CRJ_FRAME=carry` and
each requested sweep, row and column. Paired `retire` is an earlier
factor implementation. The four `contact-` arms use meeting with
retirement, packed rank bits, folded proofs or a switch triggered by
a nonterminal rank/local alternation. The contact machinery can itself
transpose a rectangular problem. The sweep label records the requested
orientation, and the receipts retain the realized orientation.

Across 4,048 diagnostic requests, 3,984 agreed with the complete typed
COUNT target. There were 56 memory failures and eight timeouts. Default
execution failed on `typed-targets` and three zone controls due to memory,
and timed out on `class-01-parent-inverse` and `class-02-grand-inverse`.
All forced plans completed the 74 original questions. Each failed
`zone-01-star` on memory, including both repetitions and interfaces.
The inactive cases were the two original typed reorderings, star and
shared-witness controls, and the direct triangle. These remain in the
diagnostic denominator. The positive contact operator claims no star
or equality-witness acceleration.

The first local checker rejected the `located-count` record because it
mistook the number of opened roles in the search for the full factor
cardinality. The corrected verifier adds unopened roles on the realized
row side before comparing against the factors. It checks every request
position and status, verifies the typed integer, verifies separate
factor and search records, and compares successful repetitions and
surfaces after removing only clock fields. It requires identical event,
edge and round counts for the four contact strategies within each
requested sweep. The three rank variants must additionally agree on the
number of explicit cells and the ordered demand digest. The original
sample remained unchanged.

## Where the work went

The `typed-targets` factors contain 2,724 and 465 distinct endpoints.
They imply 1,266,660 distinct cells and 5,066,640 expanded occurrences.
All ten factor plans produced 34,862. The following counts are for the
requested row sweep. Peak is charged operator memory in bytes, distinct
from process RSS.

| Arm | Scanned | Paid events | Edge visits | Peak |
|---|---:|---:|---:|---:|
| `retire` | 37,362 | 119,312 | 65,678 | 2,853,904 |
| `contact-retire` | 3,175 | 119,312 | 66,361 | 2,810,932 |
| `contact-bits` | 2,918 | 119,312 | 66,361 | 4,128,372 |

Across the **72 active original labels**, row-sweep factor scans fell
from 129,031 to 35,373 to 11,862 in the same sequence. Paid events fell
from 446,196 to 377,378 and then remained constant. The first change
also changes the underlying search strategy. The latter comparison
isolates the work of the ranked structure over retained cursors.
No request promoted more than two witnesses or recorded a rank/local
alternation. Across these labels forced folding reduced ordinal checks
by only 29, from 19,703 to 19,674. Switching never triggered in either
sweep. The alternating synthetic obstruction was absent from this set.

## Warm results and limits

We observed considerable clock variation during the serial diagnostic
pass. A new run disabled diagnostics and used only the 81 labels that
entered the factor operator. Each of two blocks placed each plan at
complementary early and late positions on each surface and sweep.
The second block reversed query order. A fresh worker took one warmup
pass and two timed passes. All **19,440 requests** returned verified
typed results, including 6,480 warmups. This selected timing panel
cannot estimate end-to-end completion on the original population.

The row-sweep results for the original 72 labels below contain 576
timed attempts per arm on each surface. Rates include request wall
time. Percentiles use native request clocks in milliseconds. The
report includes p95, the other sweep, the extra cases and slower
label-blocks for each contrast.

| Interface | Arm | Requests/s | p50 | p99 |
|---|---|---:|---:|---:|
| IDs | `retire` | 439.7 | 0.646 | 21.274 |
| IDs | `contact-retire` | 542.0 | 0.539 | 24.370 |
| IDs | `contact-bits` | 417.3 | 0.645 | 34.280 |
| HTTP | `retire` | 352.1 | 1.708 | 28.524 |
| HTTP | `contact-retire` | 327.4 | 1.713 | 31.339 |
| HTTP | `contact-bits` | 300.2 | 1.790 | 36.428 |

For each label and block, divide the left median by the right median
across the four timed calls per plan. Packed bits lost to contact
retirement on 108 of 144 embedded label-blocks and 91 of 144 HTTP
label-blocks. The geometric mean ratios for contact retirement over
packed bits were 0.948 and 0.844 on IDs and 0.853 and 1.010 on HTTP.
The column sweep also had a majority of losses on both surfaces. Index
construction and maintenance are plausible costs. These observations
alone cannot separate them from host load and timing variability.
The shared host provided neither CPU isolation nor a controlled GCP A/B
comparison, so a latency ranking would be premature.

## Reproduction

The compact subset derives from [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5),
distributed by the YAGO team at Télécom Paris under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The original subset protocol extracts and filters selected source ranges.
The extra controls operate on that unchanged graph. This repository
contains the probes, generators and receipts. Keep downloaded graph files
private and preserve attribution and share-alike terms for derivatives.

For an offline audit from this repository root with Python 3.11 or newer,
run the following.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/yago
python3 -B -m unittest discover -s "$c" -p test_contact_yago.py
python3 -B "$c/contact_yago_report.py" "$p" | cmp - "$p/report.md"
```

To rebuild the base independently, set `REF` to a checkout of
`ffaaafa3414772d9ef7bddfd60ad743deda231f7`. Use its
`bench/vldb/yago/README.md` dependencies and run
`bash "$REF/bench/vldb/yago/replay_family.sh" "$FRESH"` with an unused
absolute path. That procedure builds the native V5 store with
`6970eab1b94a4c56be38da709698a2d6f0930c3f` and one external worker.
Set `WORK` to a separate new private directory. The preparation step
copies the compact graph and storage files, checks every byte digest
against the published descriptor and recomputes the 92 target records.
The optional external replay requires JDK 21, Maven and uv.

```sh
mkdir -m 700 "$WORK"
python3 -B "$c/contact_yago_inputs.py" "$REF" "$FRESH/base" "$WORK/inputs"
uv run --isolated --with pyoxigraph==0.5.13 python -B "$c/contact_yago_external.py" \
  "$WORK/inputs" "$FRESH/panel" "$FRESH/java" "$WORK/reference" "$REF"
```

Set `SRC` to a clean checkout of worker
`67eead45adb5a4482c6566ae59696064952eee7d`, held at
`codex/vldb-contact-fold-measured`. In a clean shell, with `WORK` absolute,
build the matching executables and retain their provenance.

```sh
release="$WORK/release"
mkdir "$release"
(
  cd "$SRC"
  git rev-parse HEAD > "$release/revision"
  git rev-parse 'HEAD^{tree}' > "$release/tree"
  rustc +1.100.0 -Vv > "$release/toolchain"
  export CARGO_TARGET_DIR="$WORK/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
  export CARGO_PROFILE_RELEASE_LTO=false CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16
  cargo +1.100.0 build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features spool --bin crj-graph --bin wdbench-ids
  cargo +1.100.0 build --release --locked --features server --bin triplelight
  cp "$CARGO_TARGET_DIR/release/wdbench-ids" "$CARGO_TARGET_DIR/release/triplelight" "$release/"
)
python3 -B "$c/contact_yago.py" capture "$release" "$WORK/inputs" "$WORK/diagnostic"
python3 -B "$c/contact_yago.py" pack "$WORK/diagnostic" "$WORK/local.json.gz"
python3 -B "$c/contact_yago_timing.py" "$WORK/local.json.gz" capture "$release" "$WORK/inputs" "$WORK/times"
python3 -B "$c/contact_yago_timing.py" "$WORK/local.json.gz" pack "$WORK/times" "$WORK/warm.json.gz"
```

New measurements retain their own failures and clocks. The published
report checks the original archive digests and cannot silently substitute
a rerun.
