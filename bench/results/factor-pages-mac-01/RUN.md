# Replay and acquisition

## Offline replay

Use Python 3.12 or 3.14, the standard library and a POSIX shell. Start in
this directory. Verification uses temporary files outside the sealed kit.

```sh
PYTHON=python3.12 ./verify.sh
python3.12 -IBS -Werror replay.py "$WORK/new-results"
diff -r results "$WORK/new-results"
```

The optional last two commands require an existing writable `WORK` with no
`new-results` child. They preserve the supplied tables.

| File | Evidence or computation |
|---|---|
| [pins.json](pins.json) | Historical plan, assignment, diagnostic, timing, report, source tree, executable and build SHA anchors |
| [measure/previous.json](measure/previous.json) | Independent prior roster, graph and snapshot hashes. No prior timings enter the estimates |
| [data/cases.csv](data/cases.csv) | Per-panel workloads, expected cardinalities and observed bag / sequence SHA-256 per case |
| [data/slots.csv](data/slots.csv) | All 3,495 assigned worker slots, status, CPU, RSS, scratch, startup and elapsed clocks. A pipe separates request durations in order |
| [data/diagnostics.csv](data/diagnostics.csv) | Every trace including inactive and refused arms. Missing counters are blank |
| [data/witnesses.csv](data/witnesses.csv) | Repeated-star joint witnesses by API, arm and family, with the count of covered leaf ranks |
| [results/arms.csv](results/arms.csv), [cases.csv](results/cases.csv) | Aggregate and individual timed outcomes including blocked assignments |
| [results/refusals.csv](results/refusals.csv) | Refused diagnostic worker resources and maximum failure wall time, outside all latency comparisons |
| [results/work.csv](results/work.csv) | Activation and work totals by panel, API, cohort and enabled arm |
| [results/matched.csv](results/matched.csv), [small_strata.csv](results/small_strata.csv), [contrasts.csv](results/contrasts.csv) | All ten arm pairs on full cells, small-case eligibility splits and individual contrasts |

The historical audit was rerun on every retained response before export.
It checked launch arguments, build and input pins, typed IRI bindings,
unbound positions, projected multiplicities and page length. Successful
arms agreed on both bag and sequence. The three API pairs yielded 13,533
comparable response pairs with zero differences. Unordered SPARQL may
allow multiple pages. Agreement is a stronger experimental check.

For one-center repeated stars exposing both leaves, dividing each logical
position by degree gives the two leaf ranks. For each proposed outer role,
the checker enforces consistent rank-to-value and value-to-rank mappings
across observed positions. It checks each answer and a joint permutation
over successful diagnostic slices of the family per API and arm. A trace
selecting an incompatible outer role fails. A membership check alone gives
no such guarantee. No result rows, binaries, service addresses or machine
identifiers are included.

Offline replay reconstructs the exact roster, checks schedule and gate
coverage, regenerates fixture metadata and reference pages, checks complete
bag and exact order digests where applicable, validates the published
witness counts and recomputes the timing tables. Rechecking observed
membership, the leaf mappings and the original response parsing requires
the private bodies or a new acquisition. `extract.py ORIGINAL_ROOT NEW_DIR`
is the historical export recipe for holders of all four original audits.
It accepts only their exact seals, cross-checks the arm statistics and
every full paired estimate, and omits all 54 historical partial contrasts.

### Timing and limits

The Mac ran Darwin 27.0.0 on arm64 with ten logical CPUs under Python 3.12.12.
All panels shared a boot. The first three used one 144,629-triple V5
snapshot and the fourth used its own V5 snapshot. The driver scheduled
one diagnostic worker per case, arm and API, then one fresh untraced worker
per admitted block. Block −1 is diagnostic. The pilot had two blocks of
two calls. Other panels had six blocks of five calls. Reversals balance
pair precedence. Repeated calls share a worker. Blocks are few and all
requests on a boot share OS state. First-call and repeat series measure
process reuse, with no OS cache flush or verified cold state.

API times exclude serialization for embedded Rust. HTTP times a fresh
loopback POST through body consumption. The outer wall clock covers the
client call, including framing and serialization. Readiness precedes both.
HTTP readiness includes a COUNT query. Exit −15 denotes intentional server
shutdown after requests. Nearest-rank latency percentiles use individual
calls. For paired ratios the median averages the two middle block ratios.
Nearest-rank p50 instead uses the lower middle value. Ratio p95 and p99
are both maxima with so few blocks. No concurrency scaling is measured.

Workers request one Rayon thread, 256 MiB cache and a 1,024 MiB query
memory budget. The internal budget does not cap process RSS. RSS comes
from `wait4`. Scratch counts linked private allocation sampled every 10 ms.
Every sample reported zero bytes. Unlinked files and short peaks can
escape sampling. Calls have 10 seconds plus 3 seconds of client grace.
Startup allows 30 seconds and shutdown 5. Response limits are 65,536 bytes
and 128 rows for native workers. Each phase has a 3,600-second admission
window and 512 MiB evidence budget, with 1 GiB free space required.

## New measurements

These steps run real processes. Use a dedicated macOS or Linux host,
one boot and absolute paths. Keep logs and raw receipts private. Set
`STOCK` and `CANDIDATE` to separate local Git checkout roots and `WORK`
to a new empty directory outside both checkouts and this kit. Engine
sources are separate. Use stock commit
`e2bd37c96d01721388d3878f0d349fba43295bdf` and the restored candidate
with the exact staged trees below. The helper verifies trees and uses
Rust 1.100.0, locked offline dependencies, server and owned features.
Preload dependencies for the root and wdbench manifests.

```sh
set -eu
umask 077
PY=python3.12
KIT=292e038c622fc610c4e2bd94b271381dedc239b5ca03f9faf4ce3ef4e25f3a19
PYTHON="$PY" ./verify.sh
"$PY" -IBS -Werror measure/build.py "$STOCK" "$WORK/stock" \
    --tree 6ba4520e290aed681c2b696625ed3139e69e8577
"$PY" -IBS -Werror measure/build.py "$CANDIDATE" "$WORK/candidate" \
    --tree 126831f36e8d0a4270d7655b2222a1c2f5d69f72
```

Save the printed `build_sha` values independently as `STOCK_PIN` and
`CANDIDATE_PIN`. Local hashes can differ because the manifests include
logs. The portable wrapper accepts the new stock receipt while checking
its exact source tree. It also verifies the candidate tree. The portable
audit suppresses partial ratios at source. These changes and the included
build and fixture helpers give `measure/` a new seal. The original harness
digest is recorded in `pins.json`.

```sh
DATA="$WORK/datasets"
mkdir "$DATA" "$DATA/small" "$DATA/trillion" "$WORK/panels"
"$PY" -IBS -Werror measure/make.py "$DATA/small/fixture"
"$PY" -IBS -Werror measure/make.py --verify "$DATA/small/fixture"
"$PY" -IBS -Werror measure/make.py --trillion "$DATA/trillion/fixture"
"$PY" -IBS -Werror measure/make.py --trillion --verify "$DATA/trillion/fixture"
ENGINE="$WORK/candidate/target/release/triplelight"
for D in "$DATA/small" "$DATA/trillion"
do
    mkdir "$D/scratch"
    "$ENGINE" build-disk "$D/fixture/data.nt" "$D/store" \
        --parallel-load=1 --build-external --orders=4 >"$D/build.log" 2>&1
    "$ENGINE" verify "$D/store" --scratch="$D/scratch" >"$D/verify.log" 2>&1
done
```

A byte-different V5 snapshot fails the historical registration check.
Inspect the construction logs and file hashes before timing. A separately
registered dataset would constitute a different study. Reserve the host
exclusively and review the pilot before proceeding. The advisory lock only
coordinates this copy of the harness.

```sh
for PANEL in pilot01 small01 stress01 trillion01
do
    RC=0
    "$PY" -IBS -Werror measure/trial.py "$WORK/panels" "$PANEL" \
        --datasets "$DATA" --stock "$WORK/stock" --stock-pin "$STOCK_PIN" \
        --candidate "$WORK/candidate" --candidate-pin "$CANDIDATE_PIN" \
        --kit "$KIT" --exclusive || RC=$?
    if [ "$RC" -ne 0 ] && [ "$RC" -ne 2 ]; then exit "$RC"; fi
    test -s "$WORK/panels/$PANEL.pins"
    cat "$WORK/panels/$PANEL.report/qa.json"
    if [ "$PANEL" = pilot01 ] && [ "$RC" -ne 0 ]; then exit "$RC"; fi
done
```

The driver seals assignments, audits diagnostics before timing and replays
both closed phases afterward. Keep the four stage digests separately.
A closed run with exit 2 is incomplete. A missing seal is a failed stage.
Preserve every log, refusal and blocked call. Use the fresh `.report` files
for a new analysis. The public historical replay intentionally fixes its
slots and outcomes to the original observations.
