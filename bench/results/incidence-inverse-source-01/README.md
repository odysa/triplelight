# Reproduce local inverse lookups on TripleLight's shared relation

How much navigation data does it take to bound reverse lookups when one edge order has been removed? The [coarse relation](../incidence-coarse-01/README.md) stores one payload per predicate. In an object-ordered block that payload is a permutation of local subject-order slots. Reading it by ordinal is cheap. Finding an ordinal from a slot can require scanning the block. The experiment retains the original bytes and adds a small file of cycle shortcuts.

The [recorded full runs](../incidence-inverse-01/README.md) cover all **937,257,820 slots** in 30,673 object-ordered blocks of the 1,253,567,798-triple graph. Each row below uses the same 4,814,939,928-byte numeric base. The auxiliary files are separate alternatives.

| Construction | Extra bytes | Combined numeric bytes | Numeric B/triple | Worst checked fields per inverse |
|---|---:|---:|---:|---:|
| Weave long cycles at stride 14 | 198,513,992 | 5,013,453,920 | 3.99935 | 14 |
| Adaptive separate cycles with weaving fallback | 192,675,000 | 5,007,614,928 | 3.99469 | 14 |

The maximum counts **packed permutation fields**. A complete lookup also needs shortcut metadata, block counts and label decoding. The 3,086,177,252-byte dictionary brings the two layouts to 6.4613 and 6.4566 B/triple respectively. The worker consumes complete blocks for correctness checks. It does not measure sparse I/O, latency, ingestion, Rust embedding or HTTP. Some lanes lose even in the residual-only page model. The [proof, references and limitations](METHODS.md) distinguish observed bytes from projected work.


## Small checks with no compiler or graph

Run from this directory on a 64-bit Unix host with standard CPython 3.12 or 3.14. The first command is self-contained. The second also uses the sibling evidence directories.

~~~sh
export PYTHON=python3.12
bash verify.sh
bash verify.sh --coarse ../incidence-coarse-01/evidence \
  --history ../incidence-inverse-01/evidence
~~~

[verify.py](verify.py) checks the source roster, historical [native test records](native.json), deterministic byte ledger, 23,652 small permutation and stride combinations and an independent [grouped-inversion oracle](proof/segments.py). The latter covers 2,683 lanes and 13,166 target subsets. It uses a different matching search and a separate representation for predecessor ranks. See the [explicit witnesses](proof/direct.json).

The optional evidence check reconstructs the lane frequencies from the public coarse packing ledger and verifies both original result commitments. Eight mutation controls reject wrong counters, mode swaps, stale worker identity and altered receipt bytes. These checks cannot establish the contents of a file that has been omitted. The release includes no graph, sidecar or binary.

## Build the exact recorded sources

Use an installed Rust 1.100.0 compiler. All paths created by this procedure belong outside the checkout. Use private trusted immutable inputs, keep failed directories and choose a fresh path for each retry.

~~~sh
set -euo pipefail
umask 077
ulimit -c 0
export PYTHON=python3.12
work=$(mktemp -d)
bash build.sh "$work/build"
~~~

[build.sh](build.sh) restores [core](core/) into the fresh directory, checks its original SHA-256 manifest, builds with warnings denied and overflow checks, runs all seven Rust tests and checks the worker against an independent Python encoder on 25 synthetic lanes and 71 point lookups per mode. It also requires a deliberately corrupt pointer stream to be rejected. To restore only the recorded files use `bash verify.sh --stage "$work/restored"`. To recheck an existing build use `bash verify.sh --native "$work/build"`.


## Rebuild both auxiliary files

First follow [the base acquisition instructions](../incidence-coarse-source-01/README.md) through the complete PSO and POS checks. Set `COARSE` to that verified output directory, including its immutable `image.coarse`, and `SEAL` to the separately retained hash of that run's `verified.json`. The historical ledger directory alone has no image. The new receipt may differ from the archived one because the base worker and memory observations can change. Reserve at least 220 MiB of additional free disk per mode beyond the base and build. Run sequentially.

~~~sh
bash verify.sh --coarse "$COARSE" --seal "$SEAL"
for mode in weave adaptive; do
    "$PYTHON" -IBS -Werror replay.py "$COARSE" "$work/build" \
      "$mode" "$work/${mode}01" --seal "$SEAL"
done
~~~

[replay.py](replay.py) runs the unmodified supervisor and worker, then checks the exact sidecar length, complete SHA-256, empty diagnostics and all receipt bytes. On a different host the locally verified worker hash can differ. For comparison only, the wrapper substitutes the historical worker hash in memory and requires the original receipt digest. The recorded files stay unchanged. Keep the run, build and externally saved seal together.

The following commands rehash one completed sidecar and test a single inverse lookup. The first reads the base metadata only. The second hashes the entire base and auxiliary file before checking a raw field. Frame, lane and slot numbers are zero based. The returned posting position is local to that lane.

~~~sh
"$PYTHON" -IBS -Werror replay.py "$COARSE" "$work/build" adaptive \
  "$work/adaptive01" --seal "$SEAL" --check
"$PYTHON" -IBS -Werror "$work/build/core/point.py" "$COARSE" \
  "$work/build/worker" "$work/adaptive01" 1749 0 220000 "$work/point.err"
~~~


## Commitments

| Artifact | SHA-256 |
|---|---|
| [Acquisition package](core/SHA256SUMS) | `2fec102aa6ad45a7ffa17d7b651ce40c1b832dbb527350a3d4ceebf1d5a742a2` |
| Historical worker | `190e10aa01dacd6cddc8e62736e3e70b10830907700819bcf56af3233f59b25b` |
| TLCRS001 image | `61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50` |
| Weave TLSKP001 | `729a15cabda12a316a3c2f97ce290b9432fab014637c9b7ca778aa9ceb569e24` |
| Adaptive TLSKP001 | `797d25b16e12e3d7ec171671e41ff8db464a20c4095a8ecb8dfdaef577ab3cd0` |

The [outer manifest](SHA256SUMS) covers the public distribution. [release.py](release.py) restores all 16 acquisition inputs byte for byte without substitutions. The historical worker, source list, test status and negative diagnostics are bound to the original manifests inside [native.json](native.json). The source-only checks replay the stored commitments without running historical binaries. The original [instructions](core/README.md) and [design note](core/THEORY.md) remain part of the exact historical input.
