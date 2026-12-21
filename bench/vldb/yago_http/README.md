# Positive YAGO operations over SPARQL HTTP

This is a local, single-client diagnostic on a shared host. The graph,
ID operation, RDF answer and HTTP response are checked at different layers.

```mermaid
flowchart LR
  subgraph Before
    C[Native coded rows] --> I[Unified ID packet and folded answer]
    G[YAGO graph] --> P[Path and language suite]
  end
  subgraph After
    N[Canonical YAGO triples] --> R[Reconstruct every sorted u64 row]
    I --> R
    R --> F[Project all slots to typed SELECT or COUNT]
    P --> F
    F --> A[Separate ARQ and Oxigraph reference runs]
    F --> S[One frozen HTTP schedule]
    S --> T[One store at a time and fresh server per arm]
    T --> B[Bounded client and complete bodies]
    B --> V[Two independent canonicalizers]
    A --> L[Outcome ledger]
    V --> L
  end
```

## Registration

Use the [two pinned YAGO 4.5.0.2 subsets](../yago/README.md) from the YAGO
team at Télécom Paris. These projections share a biased prefix, typed
values, language tags and taxonomy. Both the source and the adapted
YAGO data in this packet are under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The original source and complete RDF graphs stay outside the checkout.

[The translator](positive_packets.py) reconstructs the numerical input
of the frozen positive suite at `eb1ddff2ed296c3f36eed0e2a2fcb300b2926926`.
For these exact canonical files only, sort all distinct serialized terms
together in byte order. Use a zero-based ordinal and tag the high nibble
1 for an IRI or 3 for a literal. Sort the triples and feed their little-endian
u64 serialization into SHA-256. Require both original row-file hashes.
The projection fails closed on a different assignment.

Answer intersections by sets of posting tails. Evaluate the proper-witness
join by range lookups in the sorted relation. Require the exact row count,
ordered digest, fold, and scalar of every one of the 106 original slots on
each graph. Turn each pair into full enumeration and COUNT(*) with no
DISTINCT. Keep both variables in a triangle even when two witnesses
share the same endpoint. Compare HTTP rows as unordered RDF bags.

Append the 74 published compact [v2](../../results/system-yago-v2/)
and [v3](../../results/system-yago-v3/) probes and 12 fixed
[v1 controls](../../results/system-yago-v1/) per graph including
predicate counts, duplicate and cyclic witnesses, labels and literals.
Assign every query separately to Jena ARQ 5.4.0 and PyOxigraph 0.5.13
for independent reference checks under the [existing protocol](../yago/yago_reference.py).
Require agreement between the direct answer and at least one reference.
Keep both original journals, including all failures.

## Local experiment contract

* Build each subject once per graph. Reverse subject and candidate-arm
  order for expanded. Run one server at a time. Use fresh connections
  for every request, with no `Connection` directive or retry. Require
  explicit Content-Length or valid chunking and a complete JSON body.
  The deliberate [transport check](../../results/system-yago-v5/framing/)
  retains an earlier Fuseki framing failure on a synthetic 40-row graph.
* Time one `id-000` on the new process, then check default-graph cardinality
  and run the entire suite forwards once. Time three further passes
  in reverse, forward and reverse order. The first request measures
  process opening effects after server startup. Prior file reads and
  builds can warm the operating system. The first pass can warm shared
  lists within that pass. There is no page-cache eviction and no claim
  of a device-cold run. QLever clears and checks its result cache
  outside each service timer, including the first request.
* The clock covers loopback form POST through the final body byte. The
  transport deadline is 30 s with a 32 MiB bound. The engine deadline
  is set to 8 s. A client deadline or cache reset failure blocks
  further requests to that process. Log all assigned slots, including
  blocked work, failed launches and answer errors. Confirm strict typed
  answers including duplicates, lexical spellings and language tags.
  Report `xsd:int` with an equal nonnegative COUNT as a representation
  mismatch. Never include it as a strict success.
* One worker is requested where possible. Native TripleLight uses
  `6970eab1` with default build and query settings. The integrated
  `b936ea84` uses [compact storage and three query policies](policy.json)
  from `7767067d`. Each reads that store with no builder switches.
  The external sort budget is 256 MiB. The per-server cache and per-query
  budget are each 128 MiB, with startup statistics disabled.
  Fuseki uses a sequential TDB2 loader, statistics, one advertised JVM
  processor and a 1,536 MiB heap. QLever is a local ARM64 container with
  one CPU, a 1,536 MiB cgroup limit and 512 MB engine setting.
  These are different memory controls. Thread counts, container overhead
  and host contention prevent a hardware-normalized ranking.
* Time fresh builds and the separate statistics step. Measure physical
  store allocations and logical lengths, including sparse files. Sample
  total workspace and dedicated temporary allocations every 50 ms.
  Count each regular inode once per snapshot. Include index growth in
  the total workspace high-water mark. Short peaks, unlinked files and
  container-internal scratch can be missed. Use `wait4` peak RSS per
  native process, and cgroup peak including cache for QLever. The Docker
  client RSS is separate. Admit a build only above the 15 GiB reserve
  plus 1.5 GiB. Stop on observed free space below reserve plus 512 MiB.
  Sampling cannot bound unrelated host activity.
* For warm estimates, require an exact first pass and three exact
  subsequent responses per label. Require the store's graph count and
  predicate histogram by numeric value as guards. Report their strict
  representation status separately. Use a median of three per label,
  matched per-query ratios and their geometric mean on each common set.
  Show gains and losses for every paired cohort and report excluded
  observations. Report nearest-rank service quantiles and sequential
  service QPS over exact eligible requests. No independent-trial
  uncertainty or concurrency claims follow from this schedule.

## Replay

The [outcome report](../../results/system-yago-v5/) includes the registration
and server journals. A local ledger replay uses Python 3.11 or newer and
requires no extra software or network access. The synthetic HTTP check opens
only ephemeral loopback sockets.

```sh
suite=bench/vldb/yago_http
evidence=bench/results/system-yago-v5
python3 -B -m unittest discover -s "$suite"
python3 -B "$suite/analyze.py" "$evidence/ledger.json.gz" "$evidence/summary.json"
python3 -B "$suite/http_sensitivity.py" check \
  "$evidence/sensitivity.json.gz" "$evidence/sensitivity.json"
```

To regenerate inputs, follow the [YAGO preparation instructions](../yago/README.md)
to create `$YAGO_WORK/panel`. Point `$WORK` at a private empty directory.
Obtain the pinned [positive operation packets](https://github.com/odysa/triplelight/commit/eb1ddff2ed296c3f36eed0e2a2fcb300b2926926)
from the original commit. A subsequent squash can preserve their file bytes.
Each SHA-pinned manifest binds both its request and its expected-result file.

```sh
positive=eb1ddff2ed296c3f36eed0e2a2fcb300b2926926
mkdir "$WORK/positive"
git archive "$positive" bench/vldb/unified/panels/yago | tar -xf - -C "$WORK/positive"
packets=$WORK/positive/bench/vldb/unified/panels/yago
uv run --isolated --with pyoxigraph==0.5.13 python -B \
  "$suite/compile_panel.py" "$YAGO_WORK/panel" "$evidence" --packets "$packets" --check
```

For new external references use a JDK 21 install, Maven and the same
SP²Bench helper as the earlier YAGO suites. External timing and the list
of disagreements can vary. Require at least one exact independent reference
per query and archive all journals, including any expired requests.

```sh
mkdir "$WORK/java"
mvn -q -f bench/vldb/sp2/pom.xml dependency:build-classpath \
    "-Dmdep.outputFile=$WORK/java/cp"
javac -cp "$(cat "$WORK/java/cp")" -d "$WORK/java" bench/vldb/sp2/Sp2Reference.java
uv run --isolated --with pyoxigraph==0.5.13 python -B \
  "$suite/compile_panel.py" "$YAGO_WORK/panel" "$WORK/registration" \
  --packets "$packets" --java "$WORK/java"
for scale in compact expanded
do
  cmp "$WORK/registration/$scale/manifest.json" "$evidence/$scale/manifest.json"
  cmp "$WORK/registration/$scale/queries.json" "$evidence/$scale/queries.json"
done
```

## Local collector

The local replay expects an installed Docker image for Linux ARM64
[QLever](https://github.com/ad-freiburg/qlever) at digest
`sha256:d7ecda47b4d0132c190b4a73279761fd1c614f24cba4e894ca1ba8117cef6727`
with readable cgroup v2 `memory.peak`, a Unix socket, and the Jena
5.4.0 classpath defined by [the POM](pom.xml). The POM pins Jetty
12.0.23. The local Maven cache lacked the default 12.0.19 artifacts.
The command below uses the existing installation. No collector step
pulls an image, changes a shared store or flushes a host cache.

For each release, create a clean checkout at its exact revision and
run the following build in it. Use an independent target directory
and a fresh `$DEST` for each build. The native revision is
`6970eab1b94a4c56be38da709698a2d6f0930c3f`. The integrated revision is
`b936ea84ab187a3485b9511a9ea9c31664bff52d`. No extra profile or Rust
flags were used. The collector records the actual executable hashes.

```sh
mkdir "$DEST"
git rev-parse HEAD > "$DEST/revision"
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_TARGET_DIR="$DEST/target" \
  cargo +1.100.0 build --release --locked --features server --bin triplelight
cp "$DEST/target/release/triplelight" "$DEST/"
(cd "$DEST" && shasum -a 256 triplelight revision > checksums)
```

Return to the checkout containing this collector. Set `$NATIVE` and
`$CANDIDATE` to the two output directories.

```sh
mvn -q -o -f "$suite/pom.xml" dependency:build-classpath "-Dmdep.outputFile=$WORK/cp"
nice -n 10 python3 -B "$suite/collect.py" --driver "$(git rev-parse HEAD)" \
  --panel "$YAGO_WORK/panel" --native "$NATIVE" --candidate "$CANDIDATE" \
  --classpath "$WORK/cp" --output "$WORK/measured"
python3 -B "$suite/analyze.py" "$WORK/measured" "$WORK/report.json" \
  --pack "$WORK/ledger.json.gz"
python3 -B "$suite/analyze.py" "$WORK/ledger.json.gz" "$WORK/report.json"
```

The ledger includes all fully framed response bytes, including errors.
Inspect private responses before any publication. Server logs and local
paths remain outside the public ledger. The output must be new. A run
interrupted before its completion marker cannot be pooled into a later run.

## Post-hoc order sensitivity

The expanded first run had large warm spikes on tiny intersections.
Build one fresh copy of the compact representation of the expanded
graph and require the six original file digests. Keep the original
protocol and the same query text for all 106 positive operations.
Include the predicate histogram and both initial probes as guards.
Use eight new processes, one at a time, in ABBA BAAB order. A is the
integrated executable with default query settings. B uses the auto
policy. Compare the four adjacent pairs and the median over twelve
warm times per label per policy, requiring all four exact passes on
every contributing process. Count requests over 10 ms as a descriptive
diagnostic only. Retain them in all estimates.

```sh
nice -n 10 python3 -B "$suite/http_sensitivity.py" run \
  "$YAGO_WORK/panel" "$CANDIDATE" "$WORK/order"
python3 -B "$suite/http_sensitivity.py" check "$WORK/order" \
  "$WORK/sensitivity.json" --pack "$WORK/sensitivity.json.gz"
```

## Separate Linux transfer protocol

Treat the Linux campaign as a separate registration. The local ARM64
image, dependency pins, cache state and resource meters are specific to
this run. Transfer the four immutable query and manifest files and the
policy by SHA-256. Pin the YAGO byte sizes, N-Triples and row-stream
digests, collector commit, binary digests and Linux build commands before
timing. Regenerate the two subsets and verify every ID proof or transfer
the immutable projected files and recheck their hashes and the ID proofs.
Keep the reference journals for both engines accessible for verification.

Use the [Linux peer launcher](../system/peers.md) for the resource and
container boundaries, with Linux-specific pins. Check the boot, CPU
set, memory, swap and scratch headroom separately before each subject.
Keep the identical SPARQL bytes, explicit framing, engine-specific cache
controls and failure accounting. Register page-cache handling separately
if required. Avoid any overlapping timed campaign. Transfer the immutable
raw journal and complete bodies back by checksum and reverify every slot
before cleaning only that campaign's disposable stores. This document
does not report a Linux run of this panel.
