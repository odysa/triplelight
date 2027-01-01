# Single-edge and accounting replay

In this result directory use Python 3.10+ and a shell with pipefail.

~~~sh
python3 -B replay.py | diff -u routing.txt -
python3 -B cohort.py | diff -u singles/cohort.txt -
python3 -B fit_check.py | diff -u fit/report.txt -
~~~

For a private rerun follow the [full setup](reproduce.md), using
followup.zip for the three cumulative patches named singles, elastic
and fit. Apply each to a fresh worktree at the same private base.
Repeat the same release build, placing each executable as pages in
its corresponding subdirectory after extracting the archive. Supply
the four auxiliary files in each directory. Set DEGREE_DIR as before.
The full.in file is the original input from order.py. Use a fresh
working directory, separate from these published results.

~~~sh
for dir in singles elastic; do
  cp full.in "$dir/"
  (cd "$dir" && python3 -B run.py singles)
done
awk 'NR==FNR { wanted[$1]=1; next } $1 in wanted' "$d/repair/selection.tsv" full.in >fit/sample.in
cd fit
for mib in 16 64; do
  MIB=$mib SLOTS=4096 SECS=2 bash page.sh allfullboth wide4off128 bindings-1024 \
    <sample.in >"$mib.tsv" 2>"$mib.err"
done
~~~

The original fit replay ran between the two routing passes. No
benchmarks overlapped. The saved comparisons use the same roster for
both fit caps. A new run can change status near a deadline. The
saved-data checks do not predict that timing will reproduce exactly.
