# Reproduction

From this directory compare the outputs of `python3 -B replay.py`
and `python3 -B census.py` with report.txt and census.txt. The checks
use the two prior sibling audits. They validate saved evidence, without
rebuilding the engine or downloading data.

## Private builds

Start each variant from 17d5a2585753788bcd3aa2fe0262f13b8f794562
with the [original embedded example and inputs](../embedded-projected-leaves-01/replay.md).
Use the [extra roster](../embedded-bridge-layout-01/replay.md) to
create extra.in and spec. Install the auxiliary files, 435.in and
151.in in each fresh run directory. Set DEGREE_DIR to the absolute
degree-store path. Set d to this result directory's absolute path
and variant to census, mask or sparse. Each patch starts from the
same revision. Use a separate target directory per checkout.

~~~sh
unzip -p "$d/source.zip" "$variant.patch" | git apply -
export CARGO_TARGET_DIR="$PWD/target-$variant" CARGO_INCREMENTAL=0
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

Copy the resulting bridge_ids executable to the corresponding run
directory as pages. In that directory, on macOS with BSD time, run

~~~sh
unzip -p "$d/source.zip" "$variant.sh" >page.sh
unzip -p "$d/source.zip" "$variant.py" >run.py
mkdir -p scratch
export SECS=120
~~~

For census run `python3 -B run.py census both-4096,fused-4096 1`.
The diagnostic patch uses an unbounded exact set, per-bridge timers and
thread-local counters for this single-client experiment only. It is
excluded from the runtime and memory comparisons. Its build reports
an unused doc comment on the diagnostic macro.

For mask run the following. The trace is untimed evidence of admission.
Both arms of the later sparse trial and all three mask arms omit
persisted guard masks. Other reader inputs are unchanged.

~~~sh
python3 -B run.py warm both-4096,reject-4096,mask-4096 6
sed 's/env -i TL_PICK/env -i TL_WORK=1 TL_PICK/' page.sh >trace.sh
sed 's/page.sh/trace.sh/' run.py >trace.py
python3 -B trace.py trace both-4096,reject-4096,mask-4096 2
~~~

For sparse set hdt to the absolute path of the same pinned HDT.
Run all panels serially. The reference scanner expects the exact
pinned little-endian HDT format and must have assertions enabled.

~~~sh
python3 -B "$d/derive.py"
cp "$d/../embedded-bridge-layout-01/oracle.cpp" .
cp "$d/../bridge-degree-residual-01/hdt.hpp" .
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -std=c++20 -O3 oracle.cpp -o oracle
/usr/bin/time -l ./oracle "$hdt" <family.spec >counts 2>oracle.err
bash "$d/audit.sh"
python3 -B run.py family both-4096,sparse-4096 2
SECS=2 python3 -B run.py deadline both-4096,sparse-4096 2
SLOTS=4096 bash trace.sh allfullsparse wide4off128 bindings-1024 <151.in >dense.tsv 2>dense.err
~~~

The scanner reads each original triple once, marks subjects satisfying
the guard, then enumerates each bridge's right neighbors in SPO order.
For each query compare sorted lexical rows with duplicates preserved.
For timed runs check row count and ordered SHA-256 of ID triples against
the corresponding decoded run. A different ordering requires a fresh
lexical audit. Partial results receive no success credit.

The [build ledger](builds.txt) gives variant, revision and measured
executable SHA-256. A rebuilt binary can differ with host and build path.

Run `python3 -B coverage.py "$repo/bench/vldb/wdbench" "$src"` with
the private pinned source root to reproduce coverage.txt. Only the
multiple_bgps category is parsed. Numeric labels in the derived panel
are outside this scan.

The census lines report mode, query, a tuple of distinct endpoints,
physical rows, outer centers, bridge visits, misses, negative hits,
singleton hits and multi-value hits, then the right-side percentage.
Panel summaries report label, method, completed, attempted, total ms,
completed requests per second, high-water process RSS in bytes and peak
query reservation in bytes.
