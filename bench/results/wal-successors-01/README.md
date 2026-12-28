# When the update history dominates COUNT

Two stores can contain the same visible triples and answer the same query at very different
costs. In the upper and lower fixtures, only the location of the deleted base keys changes.
At width 1,024, the original reader spent a median 1,510 ms on six repeated object queries
in upper and 5.57 ms in lower. Bounding the search brought the two to 5.57 and 5.40 ms,
respectively, in the [initial grouped study](grouped/README.md).

## Why this happens

A read-only snapshot merges an immutable index with visible insertions and deletions from
the write-ahead log (WAL). Given a sorted prefix and a lower bound, the original search
proves the existence of the first surviving base group before checking the next insertion.
When all n high base groups were deleted and n lower groups inserted, each request for a
lower value can scan the same n hidden groups. A full walk can take quadratic work in n.

The [experimental search](../../../crates/triplelight-storage/src/store/successor.rs) first
finds the smallest eligible insertion `a`. Once the next base value `v` is at least `a`, the answer
is `a`. Even if every base triple at `a` was deleted, the insertion itself witnesses the group.
For `v` below `a`, seek supplies a base witness. No deletion means it survives. A deleted full
key has no second witness in an RDF set. Only a shorter prefix with deletions can require
a count. If no insertion qualifies, continue to the first survivor or exhaustion. Advancing
past the maximum ID terminates safely. These rules require sorted, disjoint, deduplicated
edits with insertions absent from the base and deletions present.

Both default and stored named graphs use this rule when enabled. Unedited prefixes still
call the base directly. The initial seek and all attempted reads propagate errors. An error on
a count or a later page that the new search skips can cease to surface on that query. A seek
over a derived order may still have to read an entire group. This is no integrity check.

Set `TL_WAL_SEEK=bounded` before starting a fresh process to opt in. The first touched
prefix fixes the choice for that process. The default and every other value keep the
original algorithm. No format, writer, recovery or query semantics change is intended.

## Experiments

Arm names are local to each study. Ratios below use elapsed time, with smaller better.

| Study | Design | Observed outcome |
|---|---|---|
| [Storage operator](operator/SUMMARY.md) | 30 builds, 120 instrumented checks, 1,440 timed readers. A original, B stack scratch, C also limits search, D also removes needless counts | Warm central D/A was 0.001799 on upper-1024 and 0.621127 on sparse-1024. C/B on upper-1024 was 0.002094. |
| [Initial grouped queries](grouped/README.md) | A original, D unguarded prototype. 720 qualification and 8,640 measured calls | Warm median D/A on upper-1024 objects was 0.003697. D lost 359 of 2,880 warm pairs. First-pass subject controls increased 5.85% by geometric mean (GM). |
| [Opt-in replication](confirmation/README.md) | A original, O current candidate unset, B same binary enabled. 1,080 qualification and 12,960 measured calls | Warm median B/O was 0.003669 for upper-1024 objects but 0.958931 for lower-1024. B lost 409 of 2,880 warm pairs and 223 of 1,440 first-pass pairs. |

For the replication, sum time per block before dividing. Across all 30 cases, warm
B/O was 0.015057 by median. Upper, zip and tie accounted for 99.09% of O's warm time.
Excluding them after inspection gives 0.914904. Pristine cases had GM 1.010453.
The worst single case–query warm GM was 1.050905. Peak process RSS had paired
GM 1.026 for B/O. The corresponding all-case warm time O/A GM was 1.0023.
All registered thresholds passed. The switch stays off pending representative workloads.

The grouped studies used a 64 GiB Apple M1 Max with a normal desktop workload, Rust
1.100.0 locked release builds and one reader worker. Each block rotated snapshot and
query order identically across its processes. Times cover native calls with parsing and
result production. Encoding, opening, whole-process time and RSS are separate. Each
process ran a first pass and two warm passes per snapshot. The operating system cache
was uncontrolled. These selected synthetic inputs cannot estimate the prevalence of a
history, cold-device latency, ingestion, HTTP serving or performance against competitors.

Each grouped answer was compared to ordered typed terms from Apache Jena ARQ 5.4.0
and an independent fixture model. The [fixtures](fixture/README.md) include graph,
WAL and answer checks. The public records retain commitments to repeated native answers
and the Jena results by distinct digest. Replay checks the records and cannot attest the
host or certify the original execution.

### Development observations

- An earlier 120-query diagnostic took a different execution path and never invoked the
  target hook. Those calls have no weight in these comparisons.
- A separate lexical-identity control disagreed in ten cases with the initial Jena model.
  The same-term model preserved lexical forms and matched all 120 COUNT jobs and 12
  lexical controls. The 12 are outside the performance panel.
- A reader type error and an invocation from the wrong build directory failed before
  measurement. The first guarded implementation also exceeded the file-length policy.
  The successor algorithms now share one private module. Another structural check
  overlapped removal of a temporary example and was repeated on the stable tree.
  The prior build's qualification outputs were excluded and qualification repeated.
  No failed timed observation was replaced.

## Replay without a database

From the repository root, run the following with Python 3.12 and its standard library.

```sh
PYTHON=python3.12 bash bench/results/wal-successors-01/check.sh
```

The check verifies each manifest, recreates the 120 visible inputs and expected answers,
checks the four shared queries, replays the three reports and exercises rejection tests.
See [operator](operator/README.md), [grouped](grouped/README.md) and
[confirmation](confirmation/README.md) for definitions, encodings, controls and losses.

## Reacquire grouped observations

Use fresh, disposable source trees with the standard release target directory. Start
from the revision introducing this experiment. The original commit must be available
locally. Choose an empty path for each output. Unset any Cargo target override.
Use Python 3.12 for the commands below.

```sh
set -eu
unset CARGO_TARGET_DIR TL_WAL_SEEK
packet="$PWD/bench/results/wal-successors-01"
original=19b3b16bfd7e13cc62edf822c01cf08ec595f51b
work=$(mktemp -d)
git worktree add --detach "$work/A" "$original"
git worktree add --detach "$work/B" HEAD
git worktree add --detach "$work/D" "$original"
git -C "$work/D" apply --unidiff-zero "$packet/early.patch"
for arm in A B D; do
  (
    cd "$work/$arm"
    mkdir -p examples
    test ! -e examples/count.rs
    cp "$packet/fixture/count.rs" examples/count.rs
    cargo build --release --locked -p triplelight --example count
  )
done
(
  cd "$work/A"
  cp -R "$packet/fixture" fixture
  mkdir -p crates/triplelight-storage/examples
  test ! -e crates/triplelight-storage/examples/wal_fixture.rs
  cp fixture/wal_fixture.rs crates/triplelight-storage/examples/
  cargo build --release --locked -p triplelight-storage --example wal_fixture
  python3.12 -IBS fixture/verify.py prepare "$work/inputs"
  RAYON_NUM_THREADS=1 target/release/examples/wal_fixture "$work/images" > "$work/build.tsv"
)
reader=target/release/examples/count
python3.12 -IBS "$packet/repeat.py" grouped "$work/A/$reader" "$work/D/$reader" \
  "$work/inputs" "$work/images" "$work/initial"
python3.12 -IBS "$packet/repeat.py" confirmation "$work/A/$reader" "$work/B/$reader" \
  "$work/inputs" "$work/images" "$work/recheck"
```

The [single-reader recipe](fixture/README.md) assumes the folder copied as `fixture`
above. The early patch applies only to A. Use the unmodified experiment revision for B
and O. The helper clears inherited flags and sets `TL_WAL_SEEK=bounded` only on B.
It runs the recorded orders in fresh processes with a 180-second timeout using macOS
time or GNU time at `/usr/bin/time`. The helper saves status, call TSVs, JSON answers
and process logs and validates each stage. Process RSS units depend on the host. Keep
fresh measurements separate from the released replays. The operator packet replays
historical observations only.
