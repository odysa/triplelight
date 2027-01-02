# Reproduction

From the evidence directory with pipefail enabled run
`python3 -B check.py | diff -u report.txt -`. The checker verifies the
rotated schedules, all 729 observations, count bounds, completed
digests, and log key order. CI replays those ledgers only. Plans were
written in sequence for the [regular](plan.md), [fixed tight](tight/plan.md)
and [adaptive](fit/plan.md) panels.

Fresh timing requires the private research tree through the test patch of
[the driver experiment](../embedded-driver-rows-01/reproduce.md), revision
8e036cfb9e29c0ba93946b3d725fcc3cadc509be. Extract source.zip into a new run
directory. Provide the previous experiment's auxiliary files and DEGREE_DIR,
and put its 240-line input at original.in. Set RESULTS to the absolute
bench/results directory in the public checkout. Use Python 3.11+.

Apply measured.patch for revision b52ddb82a8987e1266dbd530e2f023b76820a5d9.
Build bridge_ids as in the prior experiment, copy it to pages and use the
same binary in tight/. The second binary comes from applying tests.patch
through 66cb1ff936eed2c8ec50aff35b2475745eea3dda and fit.patch through
08a5ae30962518f741f90eaad46703961284d544, in order on top of measured.patch.
Place that build at fit/pages. The final fit-tests.patch adds the memory
boundary tests at 3b7d95defae2188a177357c3dce9cb9578c49bd6.
The local hashes are recorded in binary.txt and fit/binary.txt.
The canonical tight/page.sh is also used for fit.

~~~sh
set -eu
python3 -B select.py "$RESULTS" original.in >full.in
ln -s ../pages tight/pages
ln -s ../tight/page.sh fit/page.sh
for d in tight fit; do
  for f in full.in eager.txt trusted.txt support.bin traineagerproduce.edges; do
    ln -s "../$f" "$d/$f"
  done
done
for d in . tight fit; do
  (cd "$d" && for i in 0 1 2; do python3 -B run.py "run$i" "$i" || exit 1; done)
done
~~~

Leave TRACE and DUMP unset. All panels disable driver word and borrowed
digits. The IDs are materialized into the same binding sink with the same
two-second interrupt. Each pass uses three persistent local readers, one
active request at a time. The first request rotates with the process launch
order. The slot setting can also affect other users of TL_LINK_MEMO.
This is a local macOS study with uncontrolled filesystem caches and
background activity. It does not measure remote cold starts, HTTP or
storage cost. Throughput divides successes by all elapsed request seconds
including timeouts. Startup time is excluded. Mean peak reservation is
over all requests including failures. Reader cache and RSS are separate.
