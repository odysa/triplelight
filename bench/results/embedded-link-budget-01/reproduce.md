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
