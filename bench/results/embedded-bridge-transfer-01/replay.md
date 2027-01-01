# Reproduction scope

## Verification without a database

From the public repository root run

```sh
python3 -B bench/results/embedded-bridge-transfer-01/check.py
```

The replay checks the fixed roster, process rotation, graph identity,
observed layouts, logged decisions, decoder row counts, tracked budgets,
zero reported query spill and ordered result hashes. The output is the
basis of the tables in README.md. The public CI check does not rebuild
the graph or execute the private engine.

## Independent answer generation

Supply an absolute path to the original WDBench HDT and a nonexistent
output directory on a little-endian Unix host with Bash, Python,
Clang C++20, shasum and sort supporting -S. Use only the pinned trusted
input. The script checks its SHA-256 before reading it.

```sh
d=bench/results/embedded-bridge-transfer-01
bash "$d/rebuild.sh" /absolute/path/to/wdbench.hdt /tmp/transfer-replay
```

The reference uses the previous HDT primitives and IRI decoder from
[the bridge kernel](../bridge-degree-residual-01), independent of the
engine. HDT object and subject IDs coincide only in the shared range.
Guard equality is tested directly in the object dictionary's numbering.
For each B edge whose object belongs to that shared range, add its
R degree to the subject's total. Emit the group only for a matching
guard and a nonzero count. Keep the actual group file in increasing
HDT subject order before decoding it. Compare bytewise sorted IRI,
tab, decimal count, newline records with separately sorted engine
output. Empty files must also match. This oracle is specific to these
two-edge grouped chains with a fixed outgoing guard.

## Engine rerun

The engine source base ef509bf964c476213a7c7d62b74a8a8d6692cb27 is
local research history. It, the authenticated degree store, dictionary,
auxiliary inputs and toolchain dependencies are not included. The
archive carries the crate patches, consumer and macOS launcher.
On a clean checkout of that base apply transfer.patch, then copy
bridge_ids.rs to bench/vldb/bridge/bridge_ids.rs. Build the example.

```sh
CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --offline --locked \
  -p triplelight --features server,incidence,degree-bridge --example bridge_ids
```

Save the example as pages-choose (pages in builds.txt). Apply
pilot.patch on top and rebuild to obtain pages-pilot, revision
9f4b917395bde877ea2bdf999518fca8aff9405c.
Apply access.patch next and rebuild pages-io (48e6df86cc50acfdfae4dd1bbbebd81f6926a706).
Create a fresh run directory with all three binaries, support.bin, traineagerproduce.edges and
their corresponding trusted.txt and eager.txt inputs. Set DEGREE_DIR
to the absolute directory of the authenticated store. From that
directory run the public script by its absolute path.

```sh
bash "$REPO/bench/results/embedded-bridge-transfer-01/run-engine.sh"
```

The launcher opens one resident process per mode. Process start order
is fixed within an experiment. Requests run one at a time. First mode
rotates by case and trial so each mode occupies each position once.
Each timed experiment follows its own separate 60 s file-output audit.
The harness also gives each timed request 60 s. It does not time HTTP.
Warm filesystem state, uncontrolled background activity and CPU
scheduling preclude a cold-cache or causal speedup claim. There is no
concurrent benchmark or build during either timed sweep.

Elapsed times include ordered ID/count hashing, decimal formatting
and parsing, IRI materialization and callback costs. Decoder work
overlaps production. The ledger excludes the 128 MiB graph target,
shared dictionary, retained weights and process runtime. Process RSS
includes startup. Query spill is separate from the independent
reference, audit and sort files. The additional build-inclusive rates
charge the logged two support constructions once per process. They
exclude graph opening and do not estimate ingestion throughput.

## Single-client graph counters

The final diagnostic runs one request at a time, with one persistent
process per mode. Set TL_GUARD_IO=1 via counters.sh. For each walk,
subtract the cumulative degree-reader snapshot immediately before it
from the one immediately after it. Sum both pilot walks and the final
walk for sampled cases. Exclude construction, planning and dictionary
traffic. The checker also validates path order and answer digests.
The processes have independent graph caches. File reads can hit the
OS cache. These are neither device measurements nor distinct pages.
The diagnostic overlapped other local checks. Ignore its timestamps.
