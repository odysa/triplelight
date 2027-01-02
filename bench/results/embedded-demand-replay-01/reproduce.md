# Reproduction and audit

From this directory run Python 3.11+ with assertions enabled.

~~~sh
python3 -B -W error check.py
~~~

The checker verifies archived hashes and reruns each report from raw
timings. Completed runs must match directed ordered SHA-256 and bag
digests and the previous counts. The two-second trials preserve
partial rows on timeouts. No timed-out prefix is counted as an answer.
The comparison uses [previous directed controls](../embedded-directed-overlap-01/).
The original 168 control is its successful run0. CI replays logs,
without building the experimental patches or processing Wikidata.

## Raw runs on macOS

Follow the [physical projection guide](../embedded-merge-projection-01/reproduce.md)
through the corrected engine tree edaf1a371c1ec0f4f5613a21a3a7edf8050aea7b.
Use the same authenticated TLTYPE03 graph, dictionary, directed table,
auxiliary files and compiler. Export DEGREE_DIR and an absolute
CARGO_TARGET_DIR. Unpack source.zip in a fresh directory. The only
machine path in the launching scripts was parameterized by DEGREE_DIR.
Unset LIMIT, DUMP and TRACE. Use clean copies of the above engine tree
and apply the following patches from the archive using git apply.
Run bash with the absolute path of the archive's build script from
each engine root. Copy release/examples/bridge_ids from the target
directory to pages inside the named destinations.

| Patches | Destinations | Purpose |
| --- | --- | --- |
| pilot.patch only | archive root | Initial single lane |
| learn.patch only | bands, panel, split, actual | 32ad3090543af6909bc54d3ea7954778f5c28fc8 |
| learn.patch then limit.patch | cap | d610aa0899d949ccbc36ae04929ba8c71f0a4ace |

Link directed.bin, eager.txt, trusted.txt, support.bin and
traineagerproduce.edges from the directed study into every destination.
Copy panel/full.in to full.in at archive root and inside bands.
Each full.in must preserve its original order. Run serially from the
archive root, keeping the same host idle during timings.

~~~sh
set -eo pipefail
bash probe
bash warm
(cd bands && bash ../probe && bash ../warm)
(cd panel && bash launch)
(cd split && bash launch)
(cd actual && python3 -B run.py run0 0)
(cd cap && bash launch)
~~~

The pilots in pilots/ and pilots/bands/ are four consecutive
two-second trials and three trials with a new
reader and a 30-second per-request limit. Repetitions within one
process share state. The first pilot used a deprecated atomic method
name. The later version uses try_update.

Run the storage tests on the final patched tree.

~~~sh
TL_MERGE_ROWS=1 cargo +1.100.0 test --locked --offline -p triplelight-storage --lib --features degree-bridge
cargo +1.100.0 clippy --locked --offline -p triplelight-storage --lib --features degree-bridge --no-deps -- -D warnings
bash ci/deslop.sh
~~~

## Reports

For panel and split, the summary lines give cumulative passes, arm,
successes, attempts, request seconds, incremental eager build seconds,
completions/s excluding and including this build. All request costs
include timeouts. Reader lines give launch, policy, eager build ns
and process peak RSS in bytes. Usage lines list replay heap bytes and
claimed value slots. Reserved lines in split include the graph charge
and projection vector allowance. Pass lines show target milliseconds
or partial row count, maximum tracked request peak bytes and nearest
rank p50/p95/p99 ms across all attempts in the pass including timeouts.

The mixed actual and cap trials have a 30-second deadline. Actual
lists charged bytes and predicate ordinals admitted, then query times
in ms. Cap lists claimed value slots and ordinal/directory-block pairs,
then query times in ms and the median of the last three. Directory
identifiers are graph-local. The cap limits one predicate's directory
only. It sets no per-predicate bound on shared value slots.
