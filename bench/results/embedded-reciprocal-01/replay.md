# Reproduction

From this directory run `python3 -B verify.py | diff -u report.txt -`
with pipefail enabled. This checks stored row digests, process and
query ledgers, matched lexical receipts and deadlines. It cannot
independently regenerate a bag from a digest.

Use the [full setup](../embedded-full-order-01/reproduce.md) to recreate
full.in and to locate the private graph, trusted HDT and read-only
auxiliary files. Keep assertions enabled. Let d denote this published
result directory. Use absolute paths. In a fresh run directory

~~~sh
python3 -B "$d/prepare_cases.py" full.in
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
clang++ -std=c++20 -O3 -I "$d/../bridge-degree-residual-01" "$d/reciprocal.cpp" -o scan
/usr/bin/time -l ./scan "$hdt" <predicate >ref 2>scan.err
shasum -a256 ref
unzip "$d/source.zip"
~~~

The scanner uses the shared HDT dictionary only. Every reciprocal
endpoint must occur as both subject and object. It retains all such
edges for this predicate, verifies their order and searches for the
reverse edge. Its memory is separate from the engine measurements.
This reference serializes the named nodes of this pinned request.

Use the private base and release build instructions from the full setup.
For each of short, dense and ranked, apply the corresponding cumulative
patch to a fresh worktree. Use a separate working directory per variant.
Copy q.in, cases.in, ref and the verifier lexical.py there. Place
the corresponding page.sh, the executable as pages and auxiliary files
in a subdirectory new. Export DEGREE_DIR, leave DUMP and TRACE unset
and set variant to the variant name. Then run

~~~sh
case "$variant" in
  short) order="off0 on0 on1 off1" ;;
  dense) order="on0 dense0 dense1 on1" ;;
  ranked) order="dense0 ranked0 ranked1 dense1" ;;
esac
cd new
for mode in $order; do
  flag=1
  case "$mode" in off*) flag=0 ;; esac
  MAP=${mode%?} MUTUAL=$flag MIB=16 SLOTS=4096 SECS=2 \
    bash page.sh allfullboth wide4off128 bindings-1024 <../q.in >"$mode.tsv" 2>"$mode.err"
done
MAP=$variant MUTUAL=1 DUMP=1 MIB=16 SLOTS=4096 SECS=45 \
  bash page.sh allfullboth wide4off128 bindings-1024 <../cases.in >audit.tsv 2>audit.err
cd ..
python3 -B lexical.py >answers.txt
~~~

Run the loop in Bash. The short launcher ignores MAP. In the dense
pass only MAP=dense activates translation. The audit serializes
bindings only for the streaming path and normalizes variable order.
lexical.py first compares all sorted rows including multiplicities and
then emits the three digests. Only its redacted audit.err is public.
