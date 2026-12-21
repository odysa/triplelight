# Loopback and embedded engine comparisons

Run from the checkout root on a dedicated Linux host with Python 3.10+, a
local Docker daemon, Java, the [generator dependencies](../../eval/datasets.sh)
and the packages below. Keep the host, thread count and input bytes fixed.
The observed run had four vCPUs. The runner uses installed tools and local
images only. It does not install packages, invoke sudo or pull images.

| Artifact | Observed version or SHA-256 |
|---|---|
| QLever | `adfreiburg/qlever@sha256:6482604498b7b084e7a831745ebbe5b688850ef236f8eb608708d7920018f8ce` |
| Virtuoso | `openlink/virtuoso-opensource-7@sha256:0dbe1ab4fa0cb7bbafc1f6c0c2b0a5d6f22d918dbd17672f2ddb24580aa6756a` |
| Oxigraph 0.5.14 executable | `0798be325c7dde0faa58392435653736b67bf4c7b897d39267feb20e4d740ae2` |
| Jena 6.4.0 `jena-core-6.4.0.jar` | `cdb59a9a2a1bd64e606b1f03753d78272c658331d8c67a72235f73c2ebb89a33` |
| Fuseki 6.4.0 `fuseki-server.jar` | `c1cb72b0594597271d45445b755d2753ff1abb142a301ac212cc22c92ce773da` |

The [six-server training panel](../system/peers.md) uses these same pins
with a separate schedule and per-request answer archive.

Images are pinned by digest. Native artifact hashes go into the run metadata
so local rebuilds can be distinguished. Use fresh scratch space for both the
generator and each run. The generator downloads source archives and builds
under `$TOOLS/gen`. Replace the example installation paths with local ones.

```sh
scratch=$(mktemp -d)
export DATA="$scratch/data" TOOLS="$scratch/tools"
mkdir "$TOOLS"
ln -s /path/to/apache-jena-6.4.0 "$TOOLS/apache-jena-6.4.0"
ln -s /path/to/apache-jena-fuseki-6.4.0 "$TOOLS/apache-jena-fuseki-6.4.0"
ln -s /path/to/oxigraph "$TOOLS/oxigraph"
RIOT_VERSION=6.4.0 JOBS=4 bash bench/eval/datasets.sh lubm:100 watdiv:100
python3 bench/vldb/engines/measure.py "$DATA/datasets" "$scratch/original" --qlever-cache both
python3 bench/vldb/engines/measure.py "$DATA/datasets" "$scratch/optimized" \
    --engines oxigraph fuseki --optimized
```

The generator records UBA 1.7 seed 0 and the WatDiv v0.6 seed patch
(20261112). Save `$DATA/receipts` and compare dataset hashes before pairing
results. WatDiv depends on the host word list. Existing receipts skip
generation, so changing the RIOT version requires a fresh data directory.
Pass the same N-Triples to [TripleLight's runner](../README.md) with statistics
enabled and the matching `bench/lubm` or `bench/watdiv` directory.

## Protocol

Each server runs alone on loopback. A fresh output directory holds indexes,
logs and results. Docker may leave root-owned index files there. Each
`<engine>-<dataset>.json` contains the raw samples and typed bag hashes.
Corresponding `info-` files record input and query hashes, boot ID, tool
identity and apparent index size in MiB when readable. Missing output, an
error entry or a nonzero exit means the run is incomplete. Check all answers across engines before comparing timings. A strict hash difference can reflect a datatype or term
encoding difference and requires investigation.

[run_queries.measure](../run_queries.py) sends two warm-ups and five measured
form POSTs per query in sorted filename order. Each timer ends after the
last SPARQL JSON byte. The 180 s client timeout applies to all engines.
Every distinct response is checked outside timing. OS caches may be warm.

* **QLever** uses six orders, parallel N-Triples parsing (`-p true`) and 12G
  for indexing. The recorded indexer reported revision `173d20c`, four threads
  and 13,879,970 LUBM triples parsed. Serving uses `-m 12G -s 150s -n true`.
  The original `pressure` setting adds `-c 1MB -e 1MB -E 1MB -k 0`.
  `--qlever-cache default` omits those limits for a separately labeled
  diagnostic. `both` starts each profile on the same index. Both issue
  `clear-cache-complete` before **every** request, including warm-ups, and
  require zero cache statistics. A failed check stops the run.
* **Oxigraph** uses `load` followed by `serve-read-only`. Only the separate
  optimized run calls `optimize` before serving.
* **Jena TDB2** uses `tdb2.tdbloader` and Fuseki with `JVM_ARGS=-Xmx12g`.
  Only the optimized run generates `Data-0001/stats.opt` via `tdb2.tdbstats`.
* **Virtuoso** loads each file into `http://bench/<dataset>` with four loader
  workers, checkpoints, checks the load and selects that graph with
  `default-graph-uri`. The same server handles loading and queries. It has
  1,000,000 buffers, 750,000 dirty buffers, 4G query memory, four threads per
  query, a configured two-million-row limit and a 300 s server timeout.

These engine-specific settings do not enforce equal memory limits. Keep the
two native tuning profiles and QLever cache profiles separate. For a local
orchestration test without services or downloads, run
`python3 -m unittest discover -s bench/vldb/engines`.

## Compare complete profiles

The default suites are `lubm100` and `watdiv-sf100`. Use `--suites bsbm-pc28500`
for the captured 10M BSBM SELECTs or `--suites bsbm100m` for the corresponding
100M SELECTs. Use `bsbm:28500` or `bsbm100m` with the dataset generator.
For every run record the input and manifest on the same boot. Set `A` and
`B` to the two release directories containing the server and embedded example
built with [these instructions](../README.md#compare-http-and-embedded-rust).
Only the bare base should occupy the snapshot directory.

```sh
suite=lubm100
queries=bench/lubm
input="$DATA/datasets/$suite.nt"
base="$scratch/base-$suite"
export RAYON_NUM_THREADS=4
"$A/triplelight" build-disk "$input" "$base" --build-external
"$A/triplelight" verify "$base"
python3 bench/vldb/engines/compare.py "$suite" "$scratch/receipt.json" --record "$input" "$base"
python3 bench/vldb/modes.py "$queries" "$base" "$scratch/reference.json" --baseline "$A" --release "$B"
python3 bench/vldb/engines/measure.py "$DATA/datasets" "$scratch/peers" --suites "$suite" \
    --optimized --qlever-cache all
python3 bench/vldb/engines/compare.py "$suite" "$scratch/receipt.json" --reference "$scratch/reference.json" \
    --http "$scratch/peers/qlever-default-$suite.json"
```

Use the same comparison command on each server file. `--qlever-cache all`
adds a fresh server with default cache sizes and no clearing. This
`qlever-replay` profile records cache statistics after each group of seven
requests. Use `--qlever-cache replay` to run it on its own. Cached entries
indicate retained results. They do not count cache hits. Keep this profile
separate from the cleared profiles.

For the [embedded comparator](../oxigraph/README.md), build the separate
Cargo project with `--release --locked`. Stop the Oxigraph server first.
Use the metadata for the actual load, even for the in-process measurement.

```sh
info="$scratch/peers/info-oxigraph-optimized-$suite.json"
python3 bench/vldb/oxigraph/run.py "$queries" "$scratch/peers/oxigraph-$suite/database" \
    "$scratch/owned.json" --reference "$scratch/reference.json" --load-info "$info"
python3 bench/vldb/engines/compare.py "$suite" "$scratch/receipt.json" --reference "$scratch/reference.json" \
    --owned "$scratch/owned.json" --load-info "$info"
```

The comparator checks both TripleLight starts per mode and version. It
reports the B version by default. Use `--label A` to report the other one.
A query mismatch or an engine error still produces a report, omits the
affected aggregate and returns a nonzero exit code. The distinct nonempty
view keeps the first occurrence of each query-text digest with a nonempty
reference answer. Input receipts bind the operator's selected source and
base. They cannot prove which source was passed to an earlier build.
