# Separating constant membership, row order and compressed access

These are source overlays for a controlled experiment. They reconstruct
the executables used in the study from one historical base. The engine
does not compile these files. The first overlay has a known semantic
error. The second passed the tests below but failed the structure check.
Neither one is a release candidate.

## What changed

A list of one to eight IRIs can affect three different stages of a SPARQL query.

1. Test membership on an existing stream. Resolve constant IRIs to
   dictionary identifiers, eliminate duplicate constants and retain
   SPARQL errors and the slow path for unsupported values. Membership
   alone never reorders the input.
2. Generate bindings from the object lists. With the requisite single
   triple pattern, constant predicate and filter on its object, collect
   the predicate–object–subject (POS) postings. Iterating one tail at
   a time saves work but can change the order of bindings. A second
   variant merges tails by subject and then object ID to restore the
   predicate–subject–object (PSO) order. Each distinct matching object
   still contributes a row, even when projection hides the object.
3. Use sorted subjects for a later merge. A local lower-bound prediction
   must pass a two-sided check. [The search bound](SEARCH.md) counts
   irregular steps within actual batches. A separate experiment uses
   the desired subjects to select compressed frames. A fast object
   extraction requires a checked dense subject sequence, the right
   predicate and validation of the selected block. Endpoint range
   alone is insufficient. Unsupported layouts use full decoding.

```text
Prior engine     PSO stream -> general expression -> downstream join
Experimental     PSO stream -> membership ----+-> downstream join
                 POS tails -> optional merge -+       |
                                       ordered subjects when eligible
                                                      |
                                   span / selected frames / extraction
```

All gates are process-local. Use a fresh process per setting and start
with all four variables absent. The base has no new gates. In both
overlays, leave them unset for the inactive control. The comparison
against an unmodified executable is separate.

| Variable | Values in this experiment | What the comparison can test |
|---|---|---|
| `TL_IRI_IN` | `ids`, `postings`, `ordered` | In-place membership, POS generation, restoring PSO order |
| `TL_MERGE_STEP` | `linear`, `gallop`, `checked` | Cursor search at a common consumer |
| `TL_MERGE_SIP` | `fence` | Existing fence-based range pruning |
| `TL_SUBJECT_ACCESS` | `span`, `decode`, `gather` | Same driver with span decoding, selected-frame decoding, or extraction. Second overlay only |

The fence setting disables the new subject reader. An environment
variable makes a path available. It does not establish actual dispatch.
The independent plans and the timed requests have separate jobs.

## A changed answer

The first candidate could move a pure membership test ahead of a
stateful conjunct. The test registers a function that accepts the
first subject it sees. Its query ends in `ORDER BY ?s`. Sorting cannot
restore the subject already rejected by a callback.

| Execution | Baseline call sequence | Experimental sequence | Retained subject |
|---|---|---|---|
| First, postings | s0, s1 | s1, s0 | **s1** |
| First, IDs or ordered | s0, s1 | s0, s1 | s0 |
| Guarded, all three | s0, s1 | s0, s1 | s0 |

[The eight observations](callback.tsv) record the variant, requested mode,
Cargo exit status and the two consecutive pairs of observed callback
arguments. The failing run exited 101. A pure companion query checks
that the posting mode really can change order. The repair uses the
whole pattern's existing `memo_safe` condition. If it fails, a request
for either posting mode becomes in-place membership. This conservative
guard repairs this witness. It does not prove the absence of other
observable order dependencies, particularly with slicing or extensions.

## Replay from files or local Git history

From this directory run `bash verify.sh` with Git and Python 3.12 or
3.14. Set `PYTHON` to select an interpreter. It restores the measured
patch bytes in memory, checks SHA-256, compares touched paths and line
counts, checks the callback table, and exercises the search argument
against a separately implemented reference. It tries 73,952 driver
and batch configurations including split ties. A matching family
attains the failure bound through 256 irregular steps. This bounded
check complements the proof and does not invoke the database.

For stronger verification, run `bash verify.sh --repo /path/to/triplelight`
with the base commit available locally. It builds both trees and both
callback checkpoints in temporary shared clones and verifies every
changed blob. It never switches branches in the supplied repository.
The before and after SHA-256 lists use literal paths. Each overlay has
its own base list because new source files have no earlier blob.

| Recipe from base `adb91d49fff6a42568c1b910b3c25a908b6ee5b0` | Expected Git tree |
|---|---|
| `first.diff` | `3f7d08f10e338dc409340c795df573444ca84173` |
| first, then `callback.diff` | `08580037d2404b51abf61fb0a391664df0e727a5` |
| preceding row, then `guard.diff` | `af22c4e96addaadd9b9e1ae35364ca8dec8dd27e` |
| `second.diff` alone | `c29b375ef80691f4dc96575d49edddee740dfe7e` |

For the reader's convenience, blank context lines in the second diff
omit the leading space. Git accepts both forms. Reinserting that space
restores the exact measured hash in [releases.tsv](releases.tsv).
The two intermediate overlays use zero context and require
`git apply --index --unidiff-zero` at the specified starting tree.

### Rebuild a measured variant

Start in this packet directory in a full clone. Substitute `first`
for `second` to obtain the earlier control. Allocate a fresh directory
and target for every build.

```sh
set -eu
packet=$PWD
out=$(mktemp -d)
git worktree add --detach "$out/src" adb91d49fff6a42568c1b910b3c25a908b6ee5b0
cd "$out/src"
git apply --index "$packet/second.diff"
git write-tree
export CARGO_TARGET_DIR="$out/target" CARGO_INCREMENTAL=0
cargo +1.100.0 build --locked --release --features server --bin triplelight
cargo +1.100.0 build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features owned --bin wdbench-ids --bin wdbench-owned
```

The release hashes identify the measured binaries on the original
machine. Different paths, toolchains or machines can change these
bytes. The trees are the portable source targets.

### Reproduce the callback failure

In a separate clean worktree at the base, with the same `packet`
variable, no experiment variables set and a fresh Cargo target, run

```sh
set -eu
git apply --index "$packet/first.diff"
for step in callback guard
do
    git apply --index --unidiff-zero "$packet/$step.diff"
    git write-tree
    for mode in off ids ordered postings
    do
        status=0
        TL_IRI_IN=$mode cargo +1.100.0 test --locked -p triplelight \
            --test iri_callback_order -- --nocapture --test-threads=1 || status=$?
        expected=0
        if [ "$step/$mode" = callback/postings ]; then expected=101; fi
        test "$status" = "$expected"
    done
done
```

Inspect the actual assertions and calls as well as the status. Other
Cargo failures can also return 101. The observed bad invocation passed
one test and failed the assertion on the chosen subject in the other.

## What failed, what passed

[checks.tsv](checks.tsv) lists the second overlay's workspace result
(1,792 passed, 31 ignored), focused tests (24 passed), and individual
callback and W3C checks. The final column identifies the underlying
log, W3C JSON, or focused log manifest. The 11 processes cover gates
unset, the three IRI modes, the three step modes with IDs, checked
fence with ordered generation, and the three access modes with ordered
generation. The SPARQL 1.1 suite retained its one existing `cast-decimal`
failure in every configuration. It does not demonstrate activation of
every requested path. Workspace Clippy and the RDF 1.2 feature check
passed. Test counts from different runs can overlap.

The experimental tree failed [the repository structure check](structure.txt).
Its new module coupled expression filtering to binding generation and
plan diagnostics, completing a cycle. Three directories also exceeded
the limit. The original diagnostic text retains the paths relative to
the source tree. No entry was added to the allow list. Shipping this
overlay would require a different module boundary and renewed checks.

The access experiment reserves 256 KiB of scratch per storage stream
plus headers, keys and range state. It checks cancellation and validates
accessed frames. A skipped frame need not have been read or checked.
The experiments neither implement a new persisted permutation nor
establish performance on arbitrary SPARQL or on a cold device.
These observations concern the named prototype revisions only.
