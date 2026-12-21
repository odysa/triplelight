# Does replay change the search?

The original [ordinal](crj-ordinal-replay.md),
[reversible](crj-reversible-replay.md) and
[linked](crj-linked-replay.md) studies retain their measured revisions,
failed attempts and controls. This integration checks the interaction
with minimum root cover in both orientations and matching-first search.
These are structural tests on the integrated code. They add no claims
about end-to-end speed, competitive ratios or unmeasured WDBench arms.

## Structure

```text
Before
  bound rows -> group distinct pairs -> staged search -> hash pairs again -> stable output

After
  bound rows -> record demand and register pair -> same staged search
                         |                              |
                         v                              v
          row ordinals or borrowed cells       directory of verdicts
                         |                              |
                         +----------- stable replay ----+
                                          |
                        refusal before commit restores input
```

The register step records each original pair before interning or
overwriting a cell. It gives the scheduler one entry per distinct pair
in first-occurrence order. An immutable tape stores row ordinals outside
the bag. A loan stores them in the owned bag and restores the original
endpoints from the pair directory. An incomplete verdict cannot be used
as a negative proof. The matching planner may fail partway through its
own allocations. At that point the directory remains available to the
loan's destructor for an allocation-free restoration.

`TL_CRJ=cover`, `cover-reverse` and `matched` retain hash replay by
default. Prefix one of these names with `plain-`, `suffix-`, `slot-`,
`slotbits-`, `linked-` or `minority-` to select an alternative for
materialized input. For example, `linked-cover-reverse` uses the reverse
cover control and marks positive occurrence chains. The row layout does
not apply to producer-specific factorized inputs. An absent `TL_CRJ`
and the default benchmark comparison are unchanged.

The first integration put three materialized-row filters directly under
`crj`. The structural check on `0c8a3e5a` identified 17 entries in that
directory against the limit of 15. The
[row module](../crates/triplelight-exec/src/path/crj/rows/mod.rs)
now owns eligibility, reservation, selection and the commit boundary.
The first refactor exposed the observer's private field shape across
that boundary. Telemetry now owns the independent forecast. It receives
a sorted index view while the replay code knows nothing about the
resulting counters. The original allowlist is unchanged.

```text
Before                                 After
crj                                    crj
  paired and staged search               paired and staged search
  fan, rectangle producers               fan, rectangle producers
  row policy, mutable filter             rows
  returns, replay, slot                    policy, commit or restore
  telemetry -> replay forecast             returns, replay, slot
                                          telemetry <- sorted indices
```

## Checks

Two integration revisions failed to compile before a diagnostic worker
could run. Revision `118fb6d3` retained a renamed fan timer call.
Revision `725c3175` still omitted the demand meter in one cancellation
test. The fixes keep fan reporting separate from ordinal row counts and
exercise cancellation with the production grouping interface.

The exhaustive Rust test crosses all 512 directed three-node graphs,
both orientations, positive and nullable closure, 29 staged schedules
and seven row layouts. It compares all 415,744 results with the closure
and stable bag expected for that graph. A separate test runs the three
matching controls and all seven layouts through capacity refusal,
commit, missing predicates and unsupported streaming calls.

The [worker receipt](../bench/results/crj-posting-oracle/links/cover.json)
covers the six planted bags from the linked study. For each of 18
schedule and case pairs, the hash layout is the control. Each of the
six alternatives must preserve rows, pair count, events, edges, rounds,
seeks, and the ordered digest of recorded demands, probe events and
proofs. A separate digest checks complete response bytes across *all*
policies for a case. A typed multiset from the planted graph supplies
the independent answer, including duplicates. These checks are scoped
to the fields instrumented and to sufficient memory for admission.
A smaller replay representation can make a previously refused request
admissible.

All 126 requests on the 25,519-triple fixture completed and passed the
independent bag check. They returned 133,434 rows including repeated
policies and schedules. The 108 alternative runs matched their controls
on the ordered records and all six counters. The complete response digest
also agreed across schedules. This validates composition on the fixture.
A performance comparison would require separate timed runs.

## Reproduction

Use an isolated debug worker and builder from the pinned source. The
capture enables the untimed `control` frame diagnostic with order logging
and verifies the query-local memory records. Raw diagnostics remain
in the new private directory. The worker has two Rayon threads,
a 128 MiB query budget and a 1 GiB decoded cache.

```sh
source_rev=32372b8107fb753e8219e932005d55ac26904b66
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/src" "$source_rev"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/src/Cargo.toml"
cargo +1.100.0 build --locked --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"
python3 -B -m bench.vldb.crj.postings.cover_replay capture \
    "$tmp/target/debug/triplelight" "$tmp/target/debug/wdbench-ids" \
    "$tmp/private" --revision "$source_rev"
```

The committed projection is replayable without a database.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_cover_replay
python3 -B -m bench.vldb.crj.postings.cover_replay report \
    | cmp - bench/results/crj-posting-oracle/links/cover-report.json
```
