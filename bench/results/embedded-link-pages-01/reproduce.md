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

Apply patches cumulatively in the research checkout. Build from the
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

~~~sh
cargo +1.100.0 build --release --offline --locked -p triplelight \
  --features server,incidence,degree-bridge --example bridge_ids
~~~

From the unpacked directory on macOS run the following, without any
concurrent timings. The reference uses the earlier cap executable.

~~~sh
set -eu
for d in cap span ways; do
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
