
# Positive-return microbenchmarks

A repeated endpoint asks which vertices can return to themselves by at least one labelled step. Searching each label separately misses cycles that mix labels. Computing every reachable pair can consume the budget even when the answer is empty. The opt-in union search first intersects subject and object domains and searches the induced graph. The packed layout keeps extra state to skip successors. Compact trades those skips for lower per-candidate memory.

This packet covers two completed, preregistered synthetic campaigns. The [pilot](captures/pilot/PLAN.md) used a short URN that triggered a RIOT warning. The [strict rerun](captures/strict/PLAN.md) replaced that namespace with `https://example.org/union/`. The two campaigns used the same binary digests, graph structure, query order and budgets. Longer terms change output size. Keep the pilot visible and use the strict run for this comparison. The external Jena check and patch provenance are separate from this replay.

## Results and limits

Four arms ran on each API. `S` denotes stock, `U` the patched executable with the switch unset, `P` the same executable with packed search, and `C` with compact search. Each number below is the geometric mean across twelve matched blocks of stock time divided by treatment time. A value above one favors treatment. The table uses the strict registration and each API's native clock. The [full summary](summary.tsv) also includes the pilot and the sham.

| Graph | API | First P | First C | Repeat P | Repeat C |
|---|---|---:|---:|---:|---:|
| 835 triples | Rust IDs | 3.719 | 3.618 | 5.564 | 5.504 |
| 835 triples | HTTP | 1.421 | 1.389 | 1.453 | 1.402 |
| 6,547 triples | Rust IDs | 7.351 | 6.923 | 8.882 | 8.235 |
| 6,547 triples | HTTP | 2.742 | 2.471 | 2.768 | 2.817 |

The larger graph repeats disconnected components eight times, keeping the small controls fixed. The numbers describe eleven selected, active shapes on one arm64 Mac with ten logical CPUs and one client. ID execution excludes exporting the answer. Including the Rust helper's full round trip reduces the larger graph's first packed ratio from 7.351 to 4.905. HTTP includes connecting, posting and draining the answer. Each measured worker runs a first traversal and an immediate repeat. File residency is uncontrolled. Import, verification and prior calls may already have touched the files.

The smaller memory layout can cost time. On the strict expanded dense case both searches returned 160 rows. Packed made 816 logical edge seeks and compact made 4,922. First-pass Rust ID time for packed divided by compact was 0.569, and repeat was 0.547. Compact was slower in all twelve blocks of both passes there. Against stock, compact's small HTTP first-pass ratio on `no_candidates` was 0.836. On expanded repeat HTTP, packed's `duplicate` ratio against stock was 0.827. The stock-to-sham ratio also varied, reaching 0.922 on small first-pass IDs. See [all negative case contrasts](regressions.tsv). These are descriptive observations from tiny, correlated probes. They do not establish default enablement, a billion-triple speedup, or cold-cache performance.

## Separate pressure experiment

The control and pressure profiles use the same 49,161 triples and the same eighteen diagnostic queries. Three queries select 32,768 acyclic candidates, or 32,769 including a single self-loop in either label order. Per campaign there are six such requests per arm across the two APIs. At 64 MiB, all four arms returned all six answers. At 1 MiB, compact still delivered six correct answers, including both one-row controls on each API. Stock, sham and packed each had six memory-limit failures. Packed explicitly declined the special search before filling the candidate array. The ordinary evaluator then hit its limit.

For 32,768 candidates, packed's 917,504 SCC bytes plus 262,144 ID bytes exceed 1 MiB. Compact needs 655,360 plus 262,144 bytes before other reservations. These are work arrays. Worker peak RSS also includes process startup, cache, allocator and other overhead. [Diagnostics](diagnostics.tsv) distinguish accepted searches, declined attempts, zero-row answers and failures. The traces come from separate diagnostic workers. No response caps were lowered and there is no pressure speed score.

## Audit offline

Run in this directory with CPython 3.12 or 3.14 and no installed packages. Verification reads the archives in memory. It runs no engine.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror verify.py --show summary
python3.12 -IBS -Werror test_replay.py -v
```

Each registration has 224 worker sessions. Each ordinary profile has 216 diagnostic and 2,112 measured calls. Control and pressure have 144 calls each. Every campaign therefore attempted 4,944 requests with 4,926 correct responses, 18 explicit refusals and zero blocked slots. The verifier checks both complete records independently, retaining 9,888 rows and 36 refusals across the two archives.

[verify.py](verify.py) reconstructs launches, expected schedules, graph and snapshot commitments, session boundaries, clocks, traces and failure accounting. [truth.py](truth.py) reads the archived synthetic triples and a fixed query grammar. It computes strongly connected components with two graph sweeps, independently of the acquisition kit's per-start searches. A singleton qualifies only with a self-loop. The checker also handles direction, alternatives, filtering, repeated bindings and identity. Every case and distinct response commitment gets a full typed bag check, including a global renaming of blank nodes for the unary projection. Original discovery order and the two slices are extra stock-compatibility checks. SPARQL itself permits other orders without ORDER BY.

[metrics.py](metrics.py) recomputes both clocks per request, totals and ratios per block, distributions and the worst regressions. It verifies the original reports and every TSV. `test_replay.py` regenerates the exact strict inputs, tests all 512 directed three-vertex graphs against transitive closure and exercises corrupt receipts, bodies and trace markers.

| File | Contents |
|---|---|
| [summary.tsv](summary.tsv) | Native ratios by campaign, scale, API and pass. XY means time X divided by time Y. |
| [arms.tsv](arms.tsv) | Native and observer clocks, count, sum, nearest-rank p50, p95 and p99 in ns, serial requests per service second, and maximum worker RSS. The same worker runs both passes. |
| [contrasts.tsv](contrasts.tsv) | All six matched contrasts for each clock, faster-block count, count of slower cases, and minimum case ratio. |
| [regressions.tsv](regressions.tsv) | Every case ratio below one, including sham and observer-clock comparisons. The rows overlap across comparisons. |
| [diagnostics.tsv](diagnostics.tsv) | All 1,440 diagnostic outcomes, trace counts, scratch payload and worker RSS. A dash means unavailable. |

Serial throughput divides successful requests by summed service times, excluding startup, answer checking and logging between requests. `wall_ns` is the observer's worker exchange. HTTP and ID clocks, first and repeat, graph sizes and campaigns are never pooled. The raw reports retain full precision and all per-block ratios.

## Archive format and commitments

Each `captures/*/observations.json.gz` is a canonical UTF-8 JSON object with a `files` map of relative names to text, a `redacted` digest map and a sequence number. It includes original plans with normalized locations, synthetic input, query bundles, all sample JSONL, typed responses by hash, process receipts, stderr traces, startup and verification logs, and the original reports. Inspect a particular worker with the standard library.

```sh
python3.12 -IBS -Werror - <<'PY'
import gzip, json
with gzip.open("captures/strict/observations.json.gz", "rt") as stream:
    files = json.load(stream)["files"]
print(files["trial/expanded/run/009/samples.jsonl"])
PY
```

The original registration manifest SHA-256 digests are `7f6d8ca04fb9e45c967ab29f7f980c2f0fabf9ad14266af82e092c41593f8cd1` for the pilot and `015095b7345b5f67387218a53f06551b090c51a229b866051179eac5d0489d72` for the strict run. [packet.py](packet.py) checks these and the two original replay manifests. Its conversion command accepts the complete original campaign directory and a fresh output directory. It checks every source byte before replacing machine-specific directory prefixes with an equal-width placeholder and device and mount names with generic labels. This leaves stderr byte offsets intact. Each campaign has 360 normalized records. Original private digests remain in the manifests. For normalized records the public checker verifies the replacement digest and the public packet seal. The original private bytes cannot be reconstructed from that seal.

The control graph is stored once for both pressure budgets. One copy of each report covers the byte-identical 3.12 and 3.14 replays. Snapshot binaries are omitted. Their sizes and hashes are checked against the original inventory and before/after manifests. The registration includes a shared boot commitment. The runtime's Darwin boot field is null. The non-overlapping monotonic intervals and recorded host settings are consistent with one boot, without independent boot attestation.

## Repeat with fresh binaries

Use the [strict acquisition kit](strictkit/README.md), including its source pins, worker framing helpers and license. The stock source is `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. Use matching release flags for stock and patched builds and preserve build provenance. The corrected kit is byte-identical to the second registration. Its manifest digest is `4dcbf4d13c4009b7b5751b20300533775ca769a5af19e7893e5b1815642150ae`. The [pilot manifest](pilotkit/SHA256SUMS) has digest `19f149d5743ca1bfe9241db241449bad09059c431a199e6112b08011cc577ef9`. To reconstruct the pilot kit in a fresh directory, copy strictkit and overlay the three files from pilotkit.

For the registered scale and repetition counts, freeze all four plans before collecting any. Use existing private directories `STOCK` and `PATCH` containing `triplelight` with the server feature and `wdbench-ids`, and an empty `WORK`. Run on an idle host. Use fresh outputs and preserve failures and process exits.

```sh
cd strictkit
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
for name in small expanded control pressure
do
    case "$name" in
        small)    set -- --scale 1 --cycles 3 ;;
        expanded) set -- --scale 8 --cycles 3 ;;
        control)  set -- --pressure 32768 --memory-mib 64 --cycles 0 ;;
        pressure) set -- --pressure 32768 --memory-mib 1 --cycles 0 ;;
    esac
    mkdir "$WORK/$name" || exit 1
    python3.12 -IBS -Werror runner.py freeze --stock-bin "$STOCK" --patch-bin "$PATCH" \
        --out "$WORK/$name/plan" "$@" > "$WORK/$name/pin" || exit 1
done
```

Record the pins externally. Then collect in the registered order and replay after collection. Use the kit's `report.py` for new runs. The archival verifier intentionally enforces the historical commitments and outcomes.

```sh
for step in run report
do
    for name in small expanded control pressure
    do
        d="$WORK/$name"
        set -- --plan "$d/plan" --pin "$(cat "$d/pin")" --output "$d/run"
        rc=0
        if test "$step" = run
        then
            python3.12 -IBS -Werror runner.py run "$@" > "$d/run.log" 2> "$d/run.err" || rc=$?
        else
            python3.12 -IBS -Werror report.py "$@" > "$d/report.json" 2> "$d/report.err" || rc=$?
        fi
        printf '%s\n' "$rc" > "$d/$step.rc"
    done
done
```
