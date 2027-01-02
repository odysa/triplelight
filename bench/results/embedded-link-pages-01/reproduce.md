# Replaying the posting cache study

Use Python 3.11+ from this directory with assertions enabled.

~~~sh
set -eo pipefail
python3 -B -W error check.py | diff -u report.txt -
~~~

This rechecks saved observations. Fresh timings require the private
embedded reader, the graph and the auxiliary files described in
[the prior study](../embedded-link-compact-01/reproduce.md). Follow
that recipe through fit-tests.patch at
3b7d95defae2188a177357c3dce9cb9578c49bd6. Reuse its full.in, eager.txt,
trusted.txt, support.bin and traineagerproduce.edges in each run
directory. Export DEGREE_DIR as the absolute path of the same graph.
Unpack source.zip in a fresh directory. Leave TRACE and DUMP unset.

Apply the first three patches cumulatively in the research checkout.
Apply ways.patch and arena.patch separately on top of tests.patch.
Apply retain.patch on top of arena.patch.
Use a separate Cargo target directory per worktree or force a clean
rebuild. Check for the collision and wrap tests in the respective logs. Build from the
checkout after each indicated revision. Copy the resulting executable
to the indicated directory as pages. Local hashes are in binary.txt
in each panel. The test script expects J to name an absolute log
directory and a populated offline dependency cache.

| Patch | Revision | Build destination |
| --- | --- | --- |
| slots.patch | d807810045a1cea1b39323c7c8f173f7bb875051 | cap |
| pages.patch | d484317c48540d9675193459b3b558786c892af9 | span |
| tests.patch | fa7024fbdcb8aa486a259ecf96f2f6b1237f32ef | tests only |
| ways.patch | 22e87848b5ab015d5706a1a90bc4fb56ae061f25 | ways |
| arena.patch | 8e46e0a18db5290779c16fdc8ca97a7518f0d1e4 | arena |
| retain.patch | 0064ed8b33b5287a6fdbcaa9c5e4c1536f98d9db | retain and final |

~~~sh
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

From the unpacked directory on macOS run the following, without any
concurrent timings. The reference uses the earlier cap executable.

~~~sh
set -eu
for d in cap span ways arena retain final; do
  (cd "$d" && for i in 0 1 2; do python3 -B run.py "run$i" "$i" || exit 1; done)
  if [ "$d" = span ]; then (cd span && bash reference); fi
done
~~~

Each pass opens three persistent readers, sends one request at a time
and rotates the first arm by query and pass. Each two-second interrupt
is cooperative. Startup is excluded from query time. File caches are
uncontrolled. Compare arms within panels. The recorded sha256 and bag
cover emitted ID bindings. Only complete responses can be compared as
answers. The reference uses a 120-second limit and is excluded from
throughput and latency calculations.

## Verification record

The final private build passed 126 storage degree-bridge tests, 49
focused arm tests (a subset of execution tests), and 886 execution
library tests with 15 ignored. Clippy with warnings denied on the
selected crates and ci/deslop.sh passed with one existing structural
finding. The first placement test invocation reused an older debug
artifact and did not run the new collision test. We discarded that
test invocation, rebuilt, and checked for the specific test by name.
The placement release build compiled the changed crate and the run
ledgers record its observed allocations. The arena and retain test
runs likewise checked for the added wrap and capacity tests by name.
Each of the six patch applications was checked against the resulting
research revision tree. GitHub CI checks the evidence ledger. It
does not have the private data or rebuild the private engine.
