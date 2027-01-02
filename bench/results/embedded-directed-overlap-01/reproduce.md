# Replaying directed overlap

From this directory on Python 3.11+ run

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

The report lists rank and sweep times in seconds, predicate pairs with
zero-based slots and reverse requests, then reader peak RSS in bytes.
Each panel summary starts with its first key and policy, attempts,
successes, completions/s including timeout costs, mean and maximum
tracked query peak bytes and nearest-rank p50/p95/p99 milliseconds
including censored attempts. Paired states compare the named control
to directed. Per-key lines count timed successes in normal, parity,
directed order. Replay checks archived evidence. It does not run the
large graph on CI.

## Fresh runs

Use macOS, Bash, little-endian hardware and the pinned input from the
[previous experiment](../embedded-bridge-volume-01/reproduce.md).
Follow that guide through the parity build (5d214f49ba2e1361312e5873f2f6c3ab7364748b),
including its graph and auxiliary inputs. Set E to this directory,
PREV to the previous unpacked run directory and TREE to the resulting
private engine checkout. Use absolute paths. Export HDT and DEGREE_DIR
as before. In a new empty directory run

~~~sh
set -eo pipefail
test "$(shasum -a 256 "$HDT" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
unzip "$E/source.zip"
git -C "$TREE" apply "$PWD/directed.patch"
clang++ -std=c++20 -O3 -I"$E/../bridge-degree-residual-01" "$E/build/matrix.cpp" -o matrix
bash "$E/build/run"
python3 -B "$E/build/pack.py"
shasum -a 256 -c "$E/build/artifacts.txt"
for name in counts overlap; do
  clang++ -std=c++20 -O3 -I"$E/../bridge-degree-residual-01" "$E/transfer/$name.cpp" -o "$name"
  "./$name" "$HDT" | diff -u "$E/transfer/$name.tsv" -
done
~~~

Use the same clean release build command as for parity after applying
the patch (private revision 0e02c264b6ad36c4b19655537dddfdcad00635ad).
Place the resulting executable here as pages. Keep LIMIT, TRACE and
DUMP unset. Run the studies serially.

~~~sh
cp "$PREV/parity/full.in" full.in
python3 -B "$E/transfer/grid.py" >transfer/full.in
for f in eager.txt trusted.txt support.bin traineagerproduce.edges; do
  ln -s "$PREV/parity/$f" "$f"
done
for f in eager.txt trusted.txt support.bin traineagerproduce.edges pages page.sh directed.bin; do
  ln -s "../$f" "transfer/$f"
done
bash launch
(cd transfer && bash launch)
~~~

Build logs include ranking in both arms. Only one copy of the identical
matrix and predicate list is archived. Fresh elapsed times, binary
hashes and process peaks depend on the build and system.
