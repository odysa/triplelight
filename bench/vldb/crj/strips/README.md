# Replaying a bounded product

Use this checker only on private synthetic fixtures. It expands up to
65,536 distinct cells and 500,000 offline events. The online trace limit
is 4,096 pivots and 65,536 events. A skipped batch remains in the report.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/strips -t .
python3 -B -m bench.vldb.crj.strips graph.json traces.jsonl --factors independent.jsonl
```

The graph contains `nodes`, directed `edges` in the stored orientation and
`predicate_known=true`. Each independent input fixture contains the original
ordered, distinct `source_ids` and `target_ids`. Optional `source_weights`
and `target_weights` default to one. An optional integer `count` must be the
weighted number of matching pairs. Derive these fields independently from
the source graph. The operator's own factor log cannot establish that the
correct IDs were requested.

The positive-closure trace keeps the version 1 pivot, decision and event
fields and adds `v=2`, `slots`, `transposed` and `strips`. Each strip record
is the cumulative number of rounds, cumulative number of pivots and the
count contributed by that strip. The original inverse flag and transposition
flag compose by exclusive or. All event and pivot keys use execution roles.
The verifier reconstructs every paid round, including second events and
repeated work, with fresh reference cursors per strip. It checks that every
omitted cell has a valid one-sided or permitted exterior certificate under
those paid prefixes. The original endpoint union stays fixed.

The whole-product cut gives `opt`. The sum of exact separate strip cuts is
`strip_opt`. For every role and root, let $u_v$ be its global cut length.
The sum of $\min(u_v, x)$ over all final residency lengths $x$ is
`truncated`. Each paired round spends at least one still-needed increment
of some $u_v$ on that residency. Every occurrence is charged again on
replay. Therefore $W\le2\min(\text{strip_opt},\text{truncated})$.
The report also checks the orientation-dependent upper bound
$2(U_c+q U_r)$ for $q$ strips, streamed optimum $U_r$ and kept-side
optimum $U_c$. With no purchased events the ratio is null.

This checks the existence of a legal schedule using the recorded pivots
and declared number of root slots. Physical allocation peaks, processor
time and the producer's internal order of bulk additions require separate
measurements. Publication reports should include coverage alongside any
finite competitive ratios. Never publish graph exports, query text or raw
traces from a private dataset.

## Generate and verify worker transcripts

Run these Bash commands from a driver checkout containing this checker.
Use a separate candidate worktree because the measured revisions predate
the independent graph exporter. The revision field is provided by the builder.
The hashes identify the executable files. These are instrumented correctness
checks. The compiler profile can change the hashes.

```sh
git fetch origin codex/crj-retire-v1
candidate=$(mktemp -d)/worker
git worktree add --detach "$candidate" f5f6ebc03baa6686228497eafa385842e70bbe59
export CARGO_TARGET_DIR="$(mktemp -d)"
cargo build --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin crj-graph
release="$CARGO_TARGET_DIR/debug"
build_worker() {
  (cd "$candidate" &&
    cargo build --locked --features server --bin triplelight &&
    cargo build --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids)
}
build_worker
revision=$(git -C "$candidate" rev-parse HEAD)
private=$(mktemp -d)
driver=bench/vldb/crj/replay_products.py
python3 -B "$driver" "$private/labels" labels.json --release "$release" --exporter "$release/crj-graph" --revision "$revision" \
  --families common decoy --sizes 16 128 4096 --policies two_matched
python3 -B "$driver" "$private/small" small.json --release "$release" --exporter "$release/crj-graph" --revision "$revision" \
  --families common decoy split negative inverse diagonal skew transposed replay \
  --sizes 16 --policies retire hub matching two two_matched
python3 -B "$driver" "$private/strip4" strip4.json --release "$release" --exporter "$release/crj-graph" --revision "$revision" \
  --families common decoy split negative inverse diagonal skew transposed replay \
  --sizes 13 --strip 4 --policies retire hub two
git -C "$candidate" switch --detach a26b5d53539ffef63c1755adf1945eb862224341
build_worker
revision=$(git -C "$candidate" rev-parse HEAD)
run_four_slots() {
  python3 -B "$driver" "$private/$1" "$1.json" --release "$release" \
    --exporter "$release/crj-graph" --revision "$revision" \
    --families common decoy split negative inverse diagonal skew transposed replay \
    --sizes 13 --strip 4 --policies retire hub two "${@:2}"
}
run_four_slots restart
run_four_slots retirement --strip-retire
```

Each generated store contains exactly one marked product. The graph
exporter reads the link predicate and the two independent axes separately.
The driver checks the unmodified snapshot manifest, compares the candidate
factor fixture with both exported axes, and checks the full typed count
against the generated answer. It replays both HTTP and embedded workers,
with a new process per arm. The transposed case swaps the path endpoints
and inverts the predicate in the skew fixture. For size $n$, the replay
fixture has $n$ empty rows and $n-1$ columns, each with $n$ incoming edges
from other vertices. Size 13 reproduces the four-strip, 104-event loss.

The summary and the private scratch directory must both be new paths.
The latter contains all input and worker data, including exceptions.
Only the summary is intended for publication. The driver exits nonzero
for any unverified arm, even if the answer was correct but the trace was
omitted or the oracle hit a resource cap.

## Retirement across strip boundaries

Pass `--strip-retire` together with `--strip 4` to evaluate early discharge.
The verifier identifies completed rows by comparing the paid length to
the full independent BFS. A completed row's current band follows the
ordinary coverage test. The checker also requires a forward-only proof
for its entire unvisited suffix and adds exactly the positive suffix
weight to that band's account. Only then is the row removed from later
products. Trailing strips may be omitted only when every row is gone.
The original endpoint union stays unchanged.

Here `strips` counts planned bands, `completed_strips` counts executed
bands and `skipped_strips` counts a fully certified suffix.
`strip_opt` sums cuts on the active product of each executed band.
`active_copy` charges the global cut's row and column lengths on each
such product. Even when early completion eliminates work, the checker
requires $\mathrm{OPT}\le W\le 2\min(\text{strip_opt},\text{truncated})$
and $\max(\text{strip_opt},\text{truncated})\le\text{active_copy}$.

Run `python3 -B -m bench.vldb.crj.strips.retention` for the independent
finite check on fixed-order schedules. It compares 2,000 one-cell
transitions in the mixed prefix order, then checks each of the 160,000
monotone two-by-two matrices under nine choices of the two row boundary
maps. The only choices are restart, remember exhaustion, and carry the
exact prefix. Each directed adjacent comparison increases the retained
prefix rule of exactly one row by one level. Adaptive reordering is outside
this check.
