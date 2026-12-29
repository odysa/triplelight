# Two ways to avoid work in a positive-return search

These are separate crossovers against the same E executable. J changes how
older active ranks are located. M changes which predicates must be probed.
Neither treatment includes the other. The [measurements](../path-union-probes-01/)
use the original driver label **M** for the third source revision, M3.

| Pair | Change from E | Registered comparison |
|---|---|---|
| E/J | Derive the rank of active slot `i` arithmetically while the prefix satisfies `rank[i] = tree_root + i`. Only the suffix needs directory entries. | Physical seeks and answers should agree. The peak number of comparisons within a bucket may fall. |
| E/M | For one subject, remember which alternatives returned no remaining edge. Descending into a child saves that mask in the high byte of a stack link. | Edge seeks may fall. The other diagnostic counters and answers should agree. |

A finite losing successor can still be relevant after a retry. M marks only actual
exhaustion. The mask fits when there are one to eight arms and at most 2²⁴
admitted slots. Otherwise the wide-link path keeps probing normally. J can pay
for checking alignment even when little of the stack is aligned. Marker totals
cannot establish a complete sequence of physical requests or a latency gain.

## What the archive preserves

* Both treatments start from [revised E](../path-union-age-source-01/) at stock
  commit `56228c321436fb82d59cb467b9b6cee4ba511db8`. J changes `membership/sparse.rs`.
  M changes that file and `membership.rs`. Executable selection distinguishes
  the policies. Enabled processes set `TL_PATH_UNION=sparse` before launch.
  U and W use the E and treatment binaries respectively with the selector unset.
* Both use the [HTTPS G/E](../path-union-https-trial-01/) graph and case bytes,
  assignments, memory limits, API rotation and first/repeat order. Each pair
  assigns 2,984 calls to 116 processes across pressure, nested and ordinary
  profiles. These acquisitions have fresh registrations, snapshots and reports.
* J registers 42 nested forecasts. M registers every profile, including cases
  expected to have no marker. Both models distinguish exhausted endpoint
  iterators from a finite rank beyond the last vertex. This incorporates the
  [earlier endpoint analysis](../path-union-age-trial-01/endpoint/) prospectively.
  The older missed predictions remain in their original study.
* [Identity records](identity.json) bind executable hashes, original and portable
  plan digests, source inventories, calibration, registration, acquisition and
  report digests. Portable plans replace the executable paths with relative names.
  Stored build and gate receipts contain checksum lists. The original logs,
  executable files, machine data and private plans stay local. These commitments
  cannot prove what a compiler executed.

## Preserve rejected revisions

| Revision | Local gate | Next change |
|---|---|---|
| M1 | Clippy stopped with Rust E0053. The test probe used an immutable receiver for `count`. | M2 uses the trait's mutable receiver. |
| M2 | The structural check rejected a `field-leak` involving `Entry::rank`. | M3 keeps the tagged rank and self-loop operations inside `Entry`. |
| M3 | Formatting, Clippy, structural, 55 focused and two backend tests passed. | Registered as M. |

Neither rejected revision was measured. J passed the same gates with 52 focused
and two backend tests. The test counts come from the original logs. Replay checks
the exit-code commitments and both repair patches against independent direct
patches from E. The exported `M.diff` is the measured **cumulative** M3 patch.
Use `E-to-M.diff` for its registered increment.

## Offline checks

From this directory use CPython 3.12 or 3.14 and the standard library.
The verifier reads the HTTPS trial driver, age sources and their frozen sibling
packets in the same results directory. Pass `--results DIR` for a staged set.
If the measurement packet is present, its record pins must also match.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh --tests
```

The first command verifies the directed edits in both directions and checks the
20 changed files and 642 selected input hashes for each revision. It restores the
drivers, regenerates all six portable plans and checks the registered forecasts.
Substituting the G/E version, driver, binary descriptors and two program labels
must recover the exact G/E portable plans. The second command also runs the
original Python test suites. These checks do not execute the engine.

## Export or measure independently

```sh
work=$(mktemp -d)
python3.12 -IBS -Werror restore.py --out "$work/kits"
python3.12 -IBS -Werror source.py --patches "$work/patches"
```

For complete build inputs, use a full local clone containing the two revisions
in the [original source archive](../path-union-source-01/). The history reader
disables lazy fetching. Export destinations must be new.

```sh
for v in E J M; do
    python3.12 -IBS -Werror source.py --history "$CLONE" \
        --variant "$v" --out "$work/$v" || exit 1
done
```

Build each `tree/` separately with the [E build recipe](../path-union-age-source-01/).
Follow the restored `EJ/README.md` or `EM/README.md` using separate work paths.
Use `E-to-J.diff` or `E-to-M.diff` as the increment, `E.diff` and the corresponding
`J.diff` or `M.diff` as cumulative histories. Keep every new registration,
receipt, failure and timing sample. For archival inspection only, `--variant M1`
and `--variant M2` also export the rejected trees.
