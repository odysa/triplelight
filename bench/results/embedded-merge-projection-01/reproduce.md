# Reproduction

Run in this directory using Python 3.11 or later with assertions enabled.

~~~sh
set -eo pipefail
python3 -B -W error audit.py | diff -u report.txt -
~~~

Replay validates the evidence manifest, the completed query digests
against the [directed run](../embedded-directed-overlap-01/transfer/)
and its independent HDT counts, request order, timeouts and memory.
The diagnostic variants deliberately discard results. Their zero-row
records never count as completed answers. CI does not reload Wikidata.

## Building the variants

On macOS follow the [previous guide](../embedded-directed-overlap-01/reproduce.md)
through the directed build at 0e02c264b6ad36c4b19655537dddfdcad00635ad.
Use the identical authenticated graph and dictionary. Export DEGREE_DIR.
Frame numbers below are zero-based local ordinals in that particular
graph. Re-resolve them before trying another graph. The prototype accepts
physical ordinals directly to avoid altering the optimizer or catalog.

Unpack source.zip to a clean run directory RUN. For each line below
start from the directed sources in a clean engine tree. Apply patches
in order from RUN with git apply, then run bash "$RUN/build" from
the engine root with an absolute CARGO_TARGET_DIR. Copy the resulting
release/examples/bridge_ids to the given run subdirectory as pages.
The diagnostic builds are for stage isolation only. Never deploy them.

| Destination | Patches relative to RUN | Command from destination |
| --- | --- | --- |
| . | none | bash probe then bash np |
| diag | diag/stages.patch | bash run |
| diag in a separate copy | diag/trace.patch | bash trace |
| packed | packed/packed.patch | bash pilot |
| trace | packed/packed.patch then packed/diag.patch | bash run |
| merge | packed/packed.patch then merge.patch | bash pilot |
| rotations in a separate copy | packed/packed.patch then merge.patch | bash launch |
| rotations | packed/packed.patch then merge.patch then size.patch | bash launch |

In every destination link directed.bin, eager.txt, trusted.txt,
support.bin and traineagerproduce.edges from the preceding study.
Link one.in from RUN into diag and trace. Leave LIMIT, TRACE and
DUMP unset. Run serially. The archive parameterizes the local graph
path via DEGREE_DIR. The optional profile script samples a separate
baseline invocation on macOS. Only its query log and answer are kept,
since process profiles contain host information.

The first rotations are in initial/. The second are at the root.
Run the storage checks on the corrected tree with

~~~sh
TL_MERGE_ROWS=1 cargo +1.100.0 test --locked --offline -p triplelight-storage --lib --features degree-bridge
cargo +1.100.0 clippy --locked --offline -p triplelight-storage --lib --features degree-bridge --no-deps -- -D warnings
bash ci/deslop.sh
~~~

## Reading the logs

For each build the report starts with process peak RSS bytes and
projection construction nanoseconds from stderr. Per-policy lines
list completions out of 24, completions per second of request time
including timed-out attempts, mean and maximum tracked request peak
bytes and nearest-rank p50, p95 and p99 in milliseconds including
censored attempts. Per-case lines end in the separate 240-second
control time in milliseconds. Readers persist through a pass. Each
pass starts fresh processes. OS caches were uncontrolled.

The logs/ tree preserves single-pass diagnostics outside the rotations.

- Files named by slot count vary the direct-mapped leaf cache. np1024
  also disables singleton read-ahead and requests a 32-hit lease.
- diag/1 stops after widths, 2 consumes bridge ranks, 3 consumes
  matched list ranks without the full output product, 0 delivers
  results. tr1 records physical layout. Differences between these
  separate runs are not additive operator costs.
- packed/ tries projections before changing merge. trace/ counts
  hits on that build. The zero on snapshot replacement and the zero
  on final drop are both recorded.
- merge/ isolates the two predicates on two queries, including
  separate bridge and value runs. Fixed order, no statistical claim.

For the separate reuse trial, use the corrected rotations setup in
another clean directory. Replace run.py by reuse/run.py from this
evidence directory. Run only the three timed rotations from launch,
omitting the relaxed pass. The same reader now receives 24 requests.
Replay from the archived reuse directory with

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

Summary columns in reuse/report.txt are cumulative passes per reader,
arm, successful and total attempts, request and incremental build
seconds, then completions/s before and after including build cost.
