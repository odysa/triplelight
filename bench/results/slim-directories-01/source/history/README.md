# Failure record and architecture

Only the historical prototype and revision 5 supplied benchmark timings. [checks.tsv](checks.tsv) records 41 earlier checks, including nonzero exits, with SHA-256 commitments to the original logs. Blank test counts mean no parsed test census. [cases.tsv](cases.tsv) tracks individual focused Rust test outcomes. A blank cell means the test was absent. The source replay verifies the patches. It cannot re-execute a missing build or authenticate unpublished logs.

## Two independent layout changes

**On disk**, external dictionary-coded builds can choose a compact V5 directory. The selection requires compact scratch IDs, the ordinary V5 payload, four required orders, no quads or named graphs, no RDF 1.2 terms and no shared POS projection. The writer samples `TL_SLIM_V5` before spawning permutation workers. The reader determines the file format from its persisted magic.

| Writer | SPO, OSP, PSO | POS | Optional shortcut |
|---|---|---|---|
| unset | existing | existing | none |
| `literal` | TLSDIR01 | TLSDIR01 | none |
| `repeat` | TLSDIR01 | TLSDIR02 | none |
| `offsets` | TLSDIR01 | TLSDIR03 | `TL_SLIM_RANGES=1` at open |

**In the code**, the historical prototype added a sibling codec to an already wide directory, left parsing in the large index module and let the decoder mutate the offset table’s cells. Revision 5 places these responsibilities at the file-format boundary.

```mermaid
flowchart TB
  subgraph Historical
    H["disk_index/mod.rs"] --> HD["slim decoder"]
    HD --> HC["Offsets.cells"]
  end
  subgraph Revision5
    W["External permutation builder"] --> V["version / slim encoder"]
    D["version / directory reader"] --> S["version / slim decoder"]
    S --> O["Offsets"]
    I["DiskIndex"] --> D
    I --> HN["Hint holding generation reference"]
    A["Ordinary and packed fallback cursors"] --> HN
    R["Checked frame reader"] --> O
    O --> B["Same-generation endpoint marks"]
  end
```

`IndexDirectory::read` owns parsing and directory bounds, including a lower bound on payload length before directory allocation. The decoder hands completed cells to `Offsets`. The reader checks all decoded row IDs, checksums, fences and run counters. Validated endpoint marks belong to one cache generation. On a missing mark, a single fence or an ineligible pair, search falls back to ordinary lookup. A snapshot must remain immutable and should pass full verification. Marked endpoints alone cannot certify unvisited interior frames.

## From first failure to the measured revision

- **Initial formatting.** An early formatting check failed on module ordering. The measured historical snapshot passed formatting, compilation checks, Clippy and six focused cases. The original pre-format bytes have no bound source manifest here.
- **Historical structure check.** Three new findings blocked the prototype. `Offsets.cells` had two outside access sites, the disk-index directory had 17 children against a limit of 15 and `mod.rs` had 2,043 lines against a 2,000-line limit.
- **Revision 1.** Moving the codec and parsing under `version/` passed the structure check. The six original cases passed. The broader storage check passed 397 with seven ignored.
- **Regression control.** Adding three tests to revision 1 without changing production code gave six passes and three failures. The same nine-test source file persisted unchanged through revision 5.
- **Revision 2.** Guarding retained frames by cache generation and checking the interior ID domain fixed all three regressions. Clippy rejected a nested memo lookup as `collapsible_if`.
- **Revision 3.** The Clippy check passed. The structure check reported a cycle involving `Cursor`, `DiskIndex` and `Hint` across the index and tail modules.
- **Revision 4.** Passing the epoch down removed one coupling. The remaining `Cursor` and `DiskIndex` cycle still failed the check.
- **Revision 5.** The index constructs a retained hint with a borrowed atomic generation. The hint checks its stored generation before serving previously decoded rows. One-off hints carry no generation reference. Tail code no longer asks the index for its generation. The local structure check passed with one existing finding and no allowance change. All nine focused checks passed. The storage suite passed 400 with seven ignored.

### The three failing controls

| Control | Recorded failure on the regression snapshot | Revised behavior |
|---|---|---|
| Retained endpoint at EOF | A repeated count still returned 512, but the first endpoint lacked a fresh validation mark after clearing the cache. The test saw `None` instead of `Some(0..512)`. | Revalidate the retained endpoint before reusing its interval. |
| Ordinary cursor | `in_frame` returned `Some(true)` after a clear where it should return `None`. | Reject stale inline membership and next-row hints. Reacquire the frame on seek. |
| Interior ID | A rechecksummed image had a valid fence but an interior ordinal of `2^29`. Full validation accepted it. | Enforce the compact domain over all rows on checked decode. |

These test failures concern integrity and cache invalidation. They establish no specific wrong benchmark response.

### Other retained failures

The historical Linux unit attempt exited 101 because the offline dependency cache lacked `oxilangtag` 0.1.6. After dependencies were supplied, six historical and nine revision 5 focused Linux tests passed. The two recorded HDT test suites each passed 25 cases. No HDT performance numbers are inferred from those checks.

The first historical analysis produced an empty results file. Comparing the retained scripts shows that the replacement explicitly read and checked the six-column schedule header before comparing data rows. The released results use the corrected analysis. This is a postprocessing correction, separate from worker execution.

## Recreate a negative control

The five intermediate diffs are losslessly compressed together in [development.json.xz](development.json.xz). Each applies directly to #784. Valid development names are `revision1`, `regression`, `revision2`, `revision3` and `revision4`. The [verifier](../verify.py) checks all five tree IDs, confirms that the negative control only changes the test file and verifies the same test bytes through revision 5.

From the evidence root use a fresh directory, a local clone and the provisioned toolchain. The final command intentionally returns a failing test status for `regression`. Keep all output.

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
scratch=$(mktemp -d)
scratch=$(cd "$scratch" && pwd -P)
python3.12 -IBS -Werror source/verify.py --repository "$repo" --release . \
    --patch regression "$scratch/regression.diff"
git clone --local --no-checkout "$repo" "$scratch/control"
git -C "$scratch/control" checkout --detach 4e5f3b3b7d0338440f83c8d9bd400ecc7e965207
git -C "$scratch/control" apply --index "$scratch/regression.diff"
test "$(git -C "$scratch/control" write-tree)" = 35ce9a9cf1232aeee4e347a3728c8c9db56233a6
(
    cd "$scratch/control"
    cargo +1.100.0 test --offline --locked -p triplelight-storage --lib disk_index::version::slim::tests
)
```
