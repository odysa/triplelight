# Which reader did the Linux trial exercise?

The 161,792 calls use six executables. Two stock programs opened the original V5 image. Two revision 5 programs opened the compact image. One additional pair opened those **same compact files** under six selector settings. The measured cumulative source digest begins `8f8ec409`. The later guarded source begins `cb7cbbf5` and has **no timing result here**.

## Verify offline

From `bench/results/slim-reader-modes-01`, the basic check needs only Python and the adjacent published packets. It neither builds software nor launches a query. The [acquisition replay](../acquisition/README.md) checks outcomes and clocks separately.

```sh
(cd source && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror source/verify.py
python3.12 -IBS -Werror source/tests.py -v
python3.12 -IBS -Werror acquisition/verify.py --prior ../slim-wd-queries-01
```

The first two Python commands work on a shallow checkout. For detached packets, both accept `--acquisition DIR` for the current timing packet, `--prior DIR` for [slim-wd-queries-01/source](../../slim-wd-queries-01/source/README.md) and `--base DIR` for [slim-directories-01/source](../../slim-directories-01/source/README.md).

With a full local clone, `--repository` checks the original Git trees and selections used by the prior study. If a separate checkout contains the exact 13 files in the later guarded revision, `--guard-tree` checks all their bytes, selector cases and common line spans. A newer checkout can have unrelated changes outside those files.

```sh
python3.12 -IBS -Werror source/verify.py --repository "$REPO"
python3.12 -IBS -Werror source/verify.py --guard-tree "$GUARDED_TREE"
```

## Source chain

[Lineage](lineage.json) records the archived kit commitments and selected file hashes. [Campaign](campaign.json) records the measured programs, stage versions, executable hashes, selector mapping and launch commitments. Both original server hashes and the two no-statistics owned Rust example hashes match the prior study. The [owned example](../../slim-wd-queries-01/source/build/owned.rs) uses the read-only snapshot. The earlier [writable stock startup failure](../../slim-wd-queries-01/startup/README.md) remains separate.

The historical experimental patch applies to `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207`. The alternative composition is the exact previous revision 5 followed by the reader-only changes to four Rust files and the persistence guide. The compact writer and directory format stay fixed. Starting from the sibling build inventories, the verifier updates the four storage hashes and recomputes both 738-file candidate selections, one with the original example and one with the owned replacement. These are reconstructed input selections. The original release identifies the executable pair independently. This packet has no compiler attestation linking each individual binary to all its inputs.

| Mode | Executable pair | Image | `TL_SLIM_READ` |
|---|---|---|---|
| S stock | stock | V5 | unset |
| O offsets | patch | compact | unset |
| D scalar | fast | compact | unset |
| H sham | fast | compact | `scalar` |
| F fold | fast | compact | `fold` |
| G group | fast | compact | `group` |
| C cuts | fast | compact | `cuts` |
| B both | fast | compact | `both` |

The sham token falls through to scalar validation. The four recognized tokens select order and domain folding, folding with prefix specialization, endpoint checks, or grouped folding with endpoint checks. Range reuse, diagnostic and instrumentation selectors were absent. A selector records a request. It cannot show how often a branch executed.

## Launch binding

The driver was CPython 3.12.3 on Linux x86-64. The sealed release package has SHA-256 `f1349cce9c137b8e4351514c6fcb60a3189754cb07c739e4716ad84e107bcd1b`. This digest covers the collector and protocol manifests through the package root. In particular, the released `inventory.json` and `release.json` carry the measured candidate digests. The empty staging templates do not qualify.

The [launch checker](launch.py) reconstructs the ordered job list from the 16 enrolled manifests. Each of the 128 services has four workers. The leading API runs first cold and then reopened, followed by the other API in the same order. Each process performs fresh and repeat sweeps. Service limits were 12 GiB, no swap, 3,780 seconds and group shutdown. The child configuration used four Rayon threads and a 1,024 MiB cache. The server ran in disk mode with statistics disabled, a 1,024 MiB query memory limit and a 60 second query deadline. The Rust worker selected owned terms and exported answers after timing.

The public verifier joins the service, phase and worker receipts, checks every expected assignment and hashes the ordered projection including the launch, plan, worker and executable commitments. This validates the correspondence of disclosed receipts. Independently reading original arguments and the observed executable identities requires restricted launch records.

## What changed after the measurement?

The later `guard02.diff` is based on `b840fb9610c4c8e338247feb3867924a025bf6fc`. Its affected base files match the earlier base. Four production files differ from the trial version. The packed predicate and direct word readers gained a shared compact-frame eligibility check. It requires a preceding fence, a common leading pair and a common final ID tag for direct compact delivery. Other frames take the regular validation path. Frame sizing now derives header and lane sizes from codec constants. The remaining edits update tests and documentation.

| File group | Lines removed | Lines added |
|---|---:|---:|
| `disk_index/frame.rs` | 1 | 3 |
| `disk_index/reader.rs` | 0 | 1 |
| `disk_index/version/directory.rs` | 8 | 2 |
| `disk_index/version/slim.rs` | 4 | 38 |
| Storage tests | 0 | 134 |
| CLI tests and registration | 0 | 227 |
| Persistence guide | 6 | 29 |

The exact line inventory in `lineage.json` uses zero-based tuples `[measured_start, removed, guarded_start, added]` from minimal zero-context diffs. Each file records both endpoint digests and the SHA-256 of unchanged lines concatenated in order, with line endings. Five storage files match exactly. The superseded implementation and its patch are omitted.

## Negative checks and limits

Local qualification first recorded a formatting failure. The subsequent archived checks returned 21 zero exit codes. Five disk-test configurations each recorded 157 passes and three ignored tests. Each W3C run recorded 352 passes and the same `cast/cast-decimal` failure among 353 cases. A passing floor of 352 therefore cannot establish full conformance.

During subsequent guard development, three focused packed-path tests failed before the correction. The next focused run recorded 15 passes. The first CLI fixture used the wrong dictionary filename and recorded two passes and one failure. The corrected fixture recorded three passes. These stage receipts describe individual development checks, without certifying the later tree as a whole.

A custodian with independently retained artifacts can check further bindings. All arguments below are optional. No private material is exported.

```sh
python3.12 -IBS -Werror source/verify.py --repository "$REPO" \
    --experiment "$EXPERIMENT_KIT" --guard-diff "$GUARD_DIFF"
python3.12 -IBS -Werror source/verify.py --collector "$RELEASE_PACKAGE" \
    --capture "$CAPTURE" --qa "$LOCAL_CHECKS"
```

`--experiment` verifies the supplied kit, compares cumulative and two-step application byte for byte in memory and checks both reconstructed tree IDs. `--guard-diff` checks the later changes against the common file preimages. `--collector` authenticates all released program manifests and reads the version and selector constants without importing the collector. `--capture` verifies the original service arguments, precise worker environments and the admitted executable identities for all 512 workers. `--qa` checks the archived local test summaries. Without those inputs the public replay verifies the committed inventories and launch mapping only. No executable, superseded patch, private dataset or original environment is distributed.
