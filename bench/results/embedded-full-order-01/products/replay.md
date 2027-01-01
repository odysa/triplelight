# Independent product check

Saved checks in this directory with pipefail enabled

~~~sh
python3 -B verify_products.py ../full.tsv | diff -u report.txt -
python3 -B compare.py | diff -u derived.txt -
~~~

Follow the [pinned setup](../reproduce.md) for the private input,
trusted HDT digest, assertions and auxiliary files. In a fresh directory
set d to the absolute published products directory. Recreate full.in
using order.py. No private spec or query text is bundled.

~~~sh
python3 -B "$d/classify.py" full.in "$d/../full.tsv" >classes.tsv
diff -u "$d/classes.tsv" classes.tsv
python3 -B "$d/products.py" full.in >spec
diff -u "$d/factors.tsv" factors.tsv
python3 -B "$d/scanner.py" "$d/../single/counts.cpp" >products.cpp
clang++ -std=c++20 -O3 -I "$d/../../bridge-degree-residual-01" products.cpp -o scan
test "$(shasum -a256 "$hdt" | cut -d' ' -f1)" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f
/usr/bin/time -l ./scan "$hdt" <spec >atoms.txt 2>scan.err
diff -u "$d/atoms.txt" atoms.txt
python3 -B "$d/derive.py" full.in >derived.in
~~~

For the derived counts use the repair build from the parent experiment
as pages here, and build the cumulative diagonal.patch from product.zip
against the same private base as new/pages. Place the same auxiliary
files in both directories. Extract page.sh from product.zip here.
Set DEGREE_DIR, leave TRACE and DUMP unset and run sequentially.

~~~sh
for mode in wide off; do
  PRODUCT=$mode MIB=16 SLOTS=4096 SECS=2 bash page.sh allfullboth wide4off128 bindings-1024 <derived.in >"$mode.tsv" 2>"$mode.err"
done
cp page.sh new/
cd new
for mode in off wide diagonal; do
  PRODUCT=$mode MIB=16 SLOTS=4096 SECS=2 bash page.sh allfullboth wide4off128 bindings-1024 <../derived.in >"$mode.tsv" 2>"$mode.err"
done
~~~

## Compressed role follow-up

Run `python3 -B compare.py roles | diff -u roles/report.txt -` in the
published products directory. Loop lines give state, ns and tracked
peak bytes. For a private rerun use another fresh worktree and the
cumulative roles.patch in roles/source.zip with the same release build.
In a fresh run directory use that archive's page.sh, the new executable
named pages, the same auxiliary files and the derived.in created above.

~~~sh
for name in batch0 roles0 roles1 batch1; do
  case "$name" in batch*) flag=0 ;; roles*) flag=1 ;; esac
  ROLES=$flag PRODUCT=diagonal MIB=16 SLOTS=4096 SECS=2 \
    bash page.sh allfullboth wide4off128 bindings-1024 <derived.in >"$name.tsv" 2>"$name.err"
done
~~~
