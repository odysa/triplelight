# Settling scan counters at block boundaries

Follow-up to [the two nibble admission rounds](../reverse-nibble-01/README.md).
All three source variants are archived patches. **None is enabled.** The
initial block dispatch hurt both readers. Moving work accounting out of
the inner loop helped. The combined reader won eight paired packets on
a wider 100M panel, although a smaller head-to-head ablation gives only
weak evidence for the incremental value of pair decoding.

## Changes and measurements

Each patch applies separately to the specialized decoder from round two.
All retain the same serialized images and nominal charge convention.
The common test patch compares the unbounded scan with a bounded reader
whose end lies above every fixture value. It checks every stopping point,
including block boundaries, on ten step sizes and ten lengths. Each
variant passed all 22 reverse-list tests including this check.

* **third** dispatches once on 12- and 16-bit cases at block entry, in
  both readers. D-lists also regressed. Reject this version.
* **fourth** limits the change to D-nibble when lo is zero and there is
  no upper bound. A callback can still stop on any subject. After visiting
  m subjects of an n-subject block with n ≥ 3, charge min(m − 1, n − 2)
  interior cells. The first and last subjects are already in the fence.
  The first callback returning false counts as visited. A simpler loop
  is also possible because the step is one with no shift. This comparison
  does not separate loop simplification from counter placement.
* **fifth** adds a 12-bit loop to fourth. Each three-byte group supplies
  two values, with a two-byte tail for an odd number of interiors.
  Check for a stop after the first value before decoding its mate.
  Continue charging two nominal bytes per value even for a shared byte.
* **confirm** directly compares fourth to fifth. **wide** compares the
  second and fifth readers over 22 keys on the 100M projection.

| D-nibble on 100M | Keys | Median A ms | Median B ms | B wins / 8 | Median paired reduction |
|---|---:|---:|---:|---:|---:|
| second → third | 4 | 40.200 | 43.207 | 0 | −6.72% |
| second → fourth | 4 | 40.202 | 39.772 | 6 | 0.82% |
| second → fifth | 4 | 40.529 | 39.265 | 7 | 2.57% |
| fourth → fifth | 4 | 40.527 | 39.720 | 5 | 0.70% |
| second → fifth | 22 | 71.827 | 70.065 | 8 | 2.38% |

The [complete report](report.txt) lists variant, scale, reader, medians
A and B, B wins and median of 100 × (A − B) / A. It includes all D-lists
controls. Each binary opens the frozen images for a digest run then eight
timed passes. The first binary in each pair follows ABBA BAAB and the
reader order alternates. Sum operation nanoseconds within each packet,
excluding open. Checked proof SHA-256, counters, folds and scalars match
the previous study. Timed packets check all but SHA-256 and extra counters.
No ingestion comparison was made. These local M1 Max measurements have
uncontrolled cache state, repeated keys and exploratory selection. The
wide panel includes the four earlier keys. This measures reader overhead
under a metered callback and says little about an end-to-end query.

## Replay

From this directory on the study revision, run the following in Bash.
The previous archive check also verifies the reference proofs against the
independent census. The files named third, fourth and fifth correspond
to separate changes on top of the same baseline.

~~~sh
set -eo pipefail
(cd ../reverse-nibble-01 && python3 -B check.py | diff -u report.txt -)
python3 -B check.py | diff -u report.txt -
here=$PWD
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
unzip -q variants.zip -d "$work"
for v in second third fourth fifth; do
  git -C "$root" worktree add --detach "$work/$v" HEAD
  (
    cd "$work/$v"
    if test "$v" != second; then git apply "$work/$v.patch"; fi
    cd bench/vldb/unified/trial
    export CARGO_TARGET_DIR=$work/target
    cargo +1.100.0 build --locked --release
    cp "$CARGO_TARGET_DIR/release/relation-trial" "$work/$v-reader"
    git -C "$work/$v" apply "$work/prefix.patch"
    cargo +1.100.0 test --locked reverse_lists::
  )
done
~~~

Set images to the absolute replay directory from the preceding
[image generation](../reverse-nibble-01/reproduce.md) after expand.py.
Use both scales for the main panel. For the wider run link the expanded
files to the standard names in a separate directory.

~~~sh
mkdir "$work/wide-images"
for arm in D-lists D-nibble; do
  ln -s "$images/100m-$arm.expanded.img" "$work/wide-images/100m-$arm.img"
done
ln -s "$images/100m.expanded.json" "$work/wide-images/100m.json"
mkdir -p "$work/replay"
ln -s "$here/../reverse-nibble-01" "$work/reverse-nibble-01"
cp check.py "$work/replay"
cd "$work/replay"
for v in third fourth fifth confirm wide; do
  mkdir "$v"
  (
    cd "$v"
    case "$v" in
      confirm) a=fourth b=fifth ;;
      wide) cp "$here/wide/"*.sha256 .
        python3 -B "$here/dispatch.py" "$work/second-reader" "$work/fifth-reader" "$work/wide-images" --wide
        exit ;;
      *) a=second b=$v ;;
    esac
    python3 -B "$here/dispatch.py" "$work/$a-reader" "$work/$b-reader" "$images"
  )
done
python3 -B check.py
~~~
