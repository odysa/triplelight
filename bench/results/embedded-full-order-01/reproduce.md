# Replaying the full roster

Public check in this directory, using Python 3.10 or later with pipefail enabled

~~~sh
python3 -B verify_order.py | diff -u report.txt -
python3 -B crosscheck.py | diff -u checks.txt -
~~~

These commands check saved evidence. Rerunning timings requires the
private engine snapshot, the same auxiliary files and graph as in the
[reader setup](../embedded-projected-leaves-01/replay.md), macOS time -l
and the [pinned original corpus](../../vldb/wdbench/README.md). Use
absolute paths for repo, src (corpus), hdt and d (this result).
Use a fresh working directory. Export DEGREE_DIR pointing to the
authenticated degree store. Start with no TRACE or DUMP setting.

## Recreate the request stream and independent reference

~~~sh
unzip "$d/source.zip"
python3 -B order.py "$repo/bench/vldb/wdbench" "$src"
mkdir single
cd single
python3 -B "$d/single/spec.py" ../full.in >spec
python3 -B "$d/single/endpoint.py" <spec | diff -u "$d/single/endpoint.sha" -
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -std=c++20 -O3 -I "$d/../bridge-degree-residual-01" "$d/single/counts.cpp" -o counts
/usr/bin/time -l ./counts "$hdt" <spec >reference.txt 2>scan.err
diff -u "$d/single/reference.txt" reference.txt
cd ..
~~~

The scanner is limited to that trusted, little-endian HDT and the precise
single-pattern grammar in spec.py. Keep assertions enabled. It counts
in SPO order, including predicate variables and the shared-dictionary
self-loop case. It uses no TripleLight IDs. For paths/446 it only proves
the endpoint is absent from subject and object dictionaries. The expected
one-binding digest comes separately from the query constant.
The independent scan originally ran after the full pair, before diagnostics.

## Engine rebuild and timings

In two clean worktrees at private 17d5a2585753788bcd3aa2fe0262f13b8f794562
including its bridge_ids example, set variant to order or repair and run

~~~sh
unzip -p "$d/source.zip" "$variant.patch" | git apply -
export CARGO_TARGET_DIR="$PWD/target-$variant" CARGO_INCREMENTAL=0
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

Copy each release/examples/bridge_ids to pages in the run directory
(order) or repair/pages (repair). Provide eager.txt, trusted.txt,
traineagerproduce.edges and support.bin in both directories. Run

~~~sh
python3 -B run.py smoke
python3 -B run.py full
cd repair
python3 -B "$d/repair/select.py"
for mib in 16 64; do
  MIB=$mib SLOTS=4096 SECS=2 bash page.sh allfullboth wide4off128 bindings-1024 \
    <sample.in >"$mib.tsv" 2>"$mib.err"
done
~~~

The sample is a deterministic function of the actual control outcomes.
New timings can change inclusion near a deadline. For an identical
diagnostic roster use the published selection.tsv keys to extract lines
from full.in in request order. Never substitute diagnostic successes
into full.tsv. The saved ledgers contain request keys, no query texts.

## Additional absent-endpoint check

A second invalid response appeared late in the run. From the single
directory after checking the same HDT digest, repeat the strict grammar
check with that key and probe the dictionaries without rescanning edges.

~~~sh
sed 's@paths/446@paths/431@g' "$d/single/spec.py" >second.py
python3 -B second.py ../full.in >spec2
python3 -B "$d/single/endpoint.py" <spec2 | diff -u "$d/single/second.sha" -
clang++ -std=c++20 -O3 -I "$d/../bridge-degree-residual-01" "$d/single/absence.cpp" -o absence
head -1 spec2 | ./absence "$hdt" | diff -u "$d/single/second.txt" -
~~~
