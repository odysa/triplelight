# Reproducing the bridge budget experiments

Use Python 3.11+ and enable assertions. Replay recorded results from
this directory with the following command.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

For fresh timings follow the [previous study](../embedded-link-pages-01/reproduce.md)
through the retain revision 0064ed8b33b5287a6fdbcaa9c5e4c1536f98d9db.
This requires the private embedded research checkout and the pinned
graph. Unpack source.zip in a fresh run directory. Place that revision's
pages executable in share/. Its hash matches the prior final control.
Apply demand.patch on that revision in an isolated checkout to reproduce
8a748a62a47c1ce79baa78a11a1fca10f36177ea. Rebuild bridge_ids as before
and copy that executable into demand/. Use clean targets for each build.

For both panels use the same auxiliary files and full.in from the prior
study. Export DEGREE_DIR as the absolute graph path and INPUT as the
absolute directory with those five files. Leave DUMP and TRACE unset.
From the unpacked run directory on macOS run the following.

~~~sh
set -eu
for d in share demand; do
  (
    cd "$d"
    ln -s ../page.sh .
    for f in full.in eager.txt trusted.txt support.bin traineagerproduce.edges; do
      ln -s "$INPUT/$f" "$f"
    done
    passes=3
    if [ "$d" = demand ]; then passes=5; fi
    for ((i=0;i<passes;i++)); do python3 -B run.py "run$i" "$i"; done
  )
done
~~~

The process launch order rotates by pass. Within a pass, the first
reader rotates by query. Only one reader executes a request at a time.
Inputs and cache histories remain correlated. No cold-cache inference
is possible. Avoid comparing absolute times across panels.

The checker verifies the input order, graph identity, rotations,
request log keys, deadlines by state, count bounds, zero reported spill
and the ordered and bag digests of completed bindings. It uses the
previous lexical audit for queries 137 and 138 and earlier digest
references elsewhere. Independent HDT counts cover the full panel.
CI checks the saved evidence. It cannot replay private timings.

Summary rows list arm, attempts, successes, timeouts, total seconds,
completions per second, mean and maximum tracked peak bytes, maximum
reported spill and nearest-rank p50/p95/p99 milliseconds including
timeouts. Process RSS is separate. Paired rows give candidate then
control, state counts in control/candidate order, peak savings in bytes,
median candidate/control time for common successes and median rows
ratio for common timeouts with positive control rows. Per-key negative
entries denote incomplete delivered row counts. Consult the raw state
for zeros. Interrupts are cooperative.

## Guarded extension

Apply guard.patch to the demand revision to obtain
2bf41a1d8a5db98308e959ab63c4094d47ad2149. Run guard/focus from that
checkout with G set to an absolute log directory. This explicitly
enables the opt-in path and checks both positions of the guard, a
proved absence, complete answers and early termination on replay.
Build again. In guard/ place the resulting pages executable, the same
four auxiliary files and a restricted full.in in the original order.

~~~sh
grep -E '^multiple_bgps/(167|168|212)[[:space:]]' "$INPUT/full.in" >full.in
unset LIMIT
bash launch
~~~

For each query the four arms rotate across the four positions.
Normal uses the planner's direction. Reverse forces the other direction.
Both use delayed narrow storage where originally eligible. Guard uses
the opposite direction and permits proved misses and short-list replay
when a single free list is accompanied by fixed predicates. Guardpool
also permits delayed narrow posting storage on that side. In the
separate relaxed run all arms get 180 seconds per request. Each
summary reports successful attempts out of four, median delivered
rows, median observed milliseconds and maximum tracked peak bytes.
Do not compare sequence digests across reversals. Within one direction
compare both digests, and across directions check the same bag and
the independent counts.

## Selective reversal

Apply route.patch on top of the guarded revision to obtain
75832e9848bc2c3845f12eeac3fd239c83f9a2c1. Run route/focus from the
checkout with T set to an absolute log directory. Build into a fresh
target directory. Use the same original full.in and four auxiliary
files under route/ with the new pages executable. Run bash launch
there. The three rotations use the original 27 queries. Base is the
4,096-slot split table. Demand and route both enable 1,024 compact
short slots and the delayed narrow pool. Only route enables guarded
reuse and direction selection. The checker expects 168 on route to
match the relaxed reverse digest and the normal bag. Every other
completed request must match both original digests. The replay
commands for the two evidence files are given below.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
python3 -B -W error guard/check.py | diff -u guard/report.txt -
~~~

## Four-column binding audit

Apply lexical/dump.patch to the selective reversal checkout and
rebuild the example to record bindings and resolve each distinct
term once. From a new directory containing the resulting pages,
the four auxiliary files and original full.in, export HDT as the
absolute path to the same pinned SPO file and DEGREE_DIR as before.
Run bash on the absolute path to lexical/replay.sh. The audit uses
additional memory and disk outside the query budget. Allow several
GiB of workspace. Its elapsed time is excluded from all panel results.

The independent reader joins P1082 and P17 on the subject. It keeps
P17 objects in the shared HDT dictionary and joins them to P463
under P31 Q6256. The comparison maps serialized terms to subject
and object ordinals separately. It brackets bare HTTP IRIs and
preserves literal spellings. The first comparator rejected four
blank nodes because it assumed only IRIs and literals. The corrected
version requires exact blank labels on this pinned graph. This check
does not handle arbitrary blank node renaming across datasets.
It sorts both four-column streams without deduplication.

The initial demand implementation failed the structure gate because
the caller inspected an internal table. The revised interface returns
a charged replay or a probe with optional staging. No baseline entry
was added. The final research checkout passed 890 execution library
tests with 15 ignored, including a separate opt-in run of the new
route case. The guarded test also ran with its feature switches on
the guarded revision. Clippy and ci/deslop.sh passed. The initial
storage suite passed 126 degree bridge tests. The extensions change
execution only. Local compiler warnings included the existing manifest
and macOS linker warnings.

## Output-loop follow-up

Apply linear.patch directly to the route revision (without the audit
sink) to obtain 5141c51fc44ca04dacb1728134990299d75ee8b6. Rebuild
and place pages and the four auxiliary files in linear/. From there
run the following commands.

~~~sh
grep -E '^multiple_bgps/(126|137|138|144|151|167|168|212|357|435|638)[[:space:]]' "$INPUT/full.in" >full.in
bash launch
bash balance
~~~

The first pass starts generic, the second linear, the third and
fourth generic and the fifth and sixth linear. Each new query in
a pass switches which reader runs first. The balance script is the
post-hoc correction. From the saved evidence's linear directory run
`python3 -B check.py | diff -u report.txt -` with pipefail.
Per-query columns give completions, median rows delivered, median
observed ms including timeouts and median digest consumer ms.
The consumer time is already included in the observed time.
