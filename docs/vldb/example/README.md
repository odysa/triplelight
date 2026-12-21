# From a weighted SPARQL query to individual verified events

This is the native permutation reader at
[`e2057861`](https://github.com/odysa/triplelight/tree/e20578610b791464a1dbba7b419ff9c5f35d0c80),
including the factor recognizer merged at `77d7e057`. The
[role-class reader](../role-prefixes.md) runs a separate
supplied-factor experiment. The two readers share a mathematical
question but have different event sequences.

```mermaid
flowchart TB
    subgraph old["Before · manual example"]
        G[Source triples] --> V[Enumerate witnesses]
        V --> N[Expected count]
    end
    subgraph current["After · observed native query"]
        B[Build and verify both layouts] --> C[Run SPARQL]
        C --> A[Access choice and acceptance]
        A --> F[Weighted endpoint keys]
        F --> P[Meeting on path predicate]
        C --> D[Explicit coupled pairs]
        D --> P
        P --> E[Count and proof traces]
    end
    N --> T[Compare typed count]
    E --> T
    G --> I[Independent tapes and offline minimum]
    I --> H[Check every event and final proof]
    E --> H
```

## What the three studies establish

The [first plan](registration.json) fixes queries, hashes of
enumerated witnesses, switches and layouts. We rebuilt the
[25-triple graph](graph.nt) and [39-triple alias variant](aliases.py)
with four orders, once with ordinary settings and once with
the compact build bundle. Calling the latter layout `shared`
names the requested bundle. On the two tiny examples, the
three-way decision saw **zero** donor references.

| Query shape | Original count | With aliases | Enabled path |
| --- | ---: | ---: | --- |
| [Private endpoint witnesses](weighted.rq) | 11 | 23 | Two weighted factors |
| Remove the two witnesses | 3 | 7 | Two unit factors |
| Also remove `b` and `c` | 4 | 8 | One unary restriction per factor |
| Join both endpoints through one `?via` | 4 | 12 | Explicit demands |

The coupled control replaces the two private arms with
`?s <urn:edge> ?via . ?via <urn:edge> ?t .` while retaining
the closure. An extra intermediate vertex creates another row
of this conjunction. Closure alone credits a pair once. The
[oracle](integrated.py) enumerates both kinds of witnesses.

Across two graphs, two layouts, four texts and three execution
policies, all 48 CLI invocations returned the right typed
integer. Sixteen ran without experimental switches. Of the 32
enabled counts, all 24 independent products dispatched and
the eight coupled controls used explicit demands. The requested
packed reader declined all eight three-list restrictions and
accepted 16 of 16 one-list restrictions. Only the list access
fell back. The product and its path proof still ran.

The [second plan](threshold.json), made **after** these declines,
inserts disjoint padding subjects in each of `a,b,c`. Their names
are private to one predicate, so none can join the three lists.
The shortest list takes each length 31, 32, 511, 512 and 513.
The input and posting length checks run before every collection.
Each of the 20 new verified images received the weighted query
under cursor, full packed and reduced-floor packed access.
All 60 typed results and product dispatches agreed. The default
posting floor of 512 admitted eight of 20 three-way requests.
At 32 the same count became 16 of 20.

The [event verifier](integrated_events.py) derives the ID order
from the fixture terms, regenerates each FIFO tape, checks every
position, neighbor and list end, verifies the stated proofs at
their cut depths and tests even the implicitly covered pairs
at the final cuts. On the enabled paths the two tests contain
1,784 events and 380 explicit decisions. Factor and decision
signatures agree for a fixed graph and query across layouts and
access switches. The weighted contact-recovery schedule uses
12 events on the original graph and 28 after aliasing. The same
fixed tapes have offline minima eight and 17. The plain paired
schedule in [the alias example](aliases.py) is a different run.

## Two passes on one snapshot

The [third plan](cache-plan.json) selected the original graph
padded to 512 as primary and the matching alias graph as secondary.
This is a diagnostic at a known decision boundary, chosen after
checking the CLI study. Each of the 24 images received eight
policies. Each policy opened a fresh process and snapshot, then
ran the same weighted query twice through `query_with`, returning
owned terms. Cache observation starts **after open**. First pass
does not imply a cold operating-system cache. A second complete
collection reproduced all non-clock fields.

The primary image has 1,555 triples. Both layouts use an
8,701-byte dictionary and 170-byte manifest. Four index files
shrink from 9,360 to 3,184 bytes. The corresponding complete
snapshots occupy 18,231 and 12,055 bytes. Every primary run
reads another 1,453 dictionary bytes on its first pass and
zero on repetition. The following amounts exclude that common
dictionary cost.

| Primary layout | Policy | First index bytes | Repeat index bytes | Query peak bytes | Rows at boundaries |
| --- | --- | ---: | ---: | ---: | ---: |
| Ordinary | Default | 2,259 | 0 | 2,176 | 37 |
| Ordinary | Weighted cursor | 2,394 | 0 | 11,728 | 3 |
| Ordinary | Weighted packed, retained | 4,493 | 0 | 11,728 | 3 |
| Ordinary | Weighted packed, streamed | 4,493 | 3,140 | 11,728 | 3 |
| Shared | Default | 832 | 0 | 2,176 | 37 |
| Shared | Weighted cursor | 805 | 0 | 7,168 | 3 |
| Shared | Weighted packed, retained | 1,511 | 0 | 7,168 | 3 |
| Shared | Weighted packed, streamed | 1,511 | 979 | 7,168 | 3 |

The [worker](cache_worker.rs) uses process-local differences in
[cache counters](https://github.com/odysa/triplelight/blob/e20578610b791464a1dbba7b419ff9c5f35d0c80/crates/triplelight-storage/src/disk_index/mod.rs)
over six index slots and two dictionary slots. These meter
application reads, including direct payload reads that bypass
the decoded cache. Physical device traffic may differ. The
[query budget](https://github.com/odysa/triplelight/blob/e20578610b791464a1dbba7b419ff9c5f35d0c80/crates/triplelight-exec/src/limits/accounting.rs)
tracks concurrent operator reservations and rows materialized
at completed graph-pattern boundaries. It excludes shared caches
and allocator overhead. A row may cross multiple boundaries.
The two execution passes have identical reservation peaks here.
There is no single scalar work measure.

All 384 typed answers were correct, with no query-budget refusal
or spill. The 336 enabled requests matched their CLI factor and
event signatures. Inspect the first pass in each of 24 image and
query combinations. The three-way request was accepted eight
times for full packed access and 16 times with the reduced floor.
The automatic access policy chose cursors 12 times, selected a
packed kernel which then declined four times, and successfully
ran packed on eight. All eight increased initial index bytes
relative to the weighted cursor. The product and path choices
were forced in the automatic **access** test.

On the primary shared image the accepted kernel fetched 711
donor bytes within its first 1,511 index bytes. Retaining three
postings gave three hits on repetition. The cursor already read
zero index bytes on repetition. The shared cursor is the only
undominated configuration on both registered 512 inputs when
minimizing index size, first and repeat index bytes. Adding
the separate reservation measure also favors the default plan
for its smaller peak. No throughput inference follows.

The 32 MiB cache setting also changed a gate. All 240 forced
one-list attempts across both passes declined the 1 MiB scratch
request and continued on the fallback path. The prior CLI study
used its ordinary cache sizing. The two admission rates therefore
have distinct denominators and settings. The 128 MiB query cap
does not determine the posting pool's available workspace.

## Replay

The [evidence directory](../../../bench/results/vldb-integrated-example)
holds both CLI studies and the two complete worker captures.
The CLI archive retains successful process status and stdout
plus structured logs. The two worker archives additionally
retain stderr with the packed-access traces, snapshot file
hashes and linked source, library, CLI and binary identifiers.
The second collection is a reproducibility check, outside the
384-answer denominator. The tests pin the compressed files.

```sh
python3 -B -m docs.vldb.example.integrated | cmp - docs/vldb/example/registration.json
python3 -B -m docs.vldb.example.threshold | cmp - docs/vldb/example/threshold.json
python3 -B -m docs.vldb.example.cache_plan | cmp - docs/vldb/example/cache-plan.json
python3 -B -m docs.vldb.example.integrated_audit \
  | cmp - bench/results/vldb-integrated-example/summary.json
python3 -B -m docs.vldb.example.cache_audit > /tmp/weighted-cache-report.json
python3 -B -m unittest docs.vldb.example.test_integrated docs.vldb.example.test_cache
```

The final report includes every layout and policy combination,
with all ties in the three-dimensional frontier for each graph.
No Rust build is needed for this offline check. The following
commands create new observations. Use a fresh working directory,
a checkout of the cited revision in `$ENGINE` and a Rust toolchain
with the locked dependencies available. Run the Python modules
from the checkout containing this note. The linker helper checks
the engine source and compiles with one job and no incrementals.
The examples use one Rayon thread. The named worker is local
to the replay. Executable hashes can vary with the checkout,
toolchain and platform.

```sh
RUN=$(mktemp -d)
export CARGO_TARGET_DIR="$RUN/target"
python3 -B -m docs.vldb.example.cache_build "$ENGINE" "$RUN/vldb-example-cache" \
  > "$RUN/link.json"
CLI="$CARGO_TARGET_DIR/debug/triplelight"
python3 -B -m docs.vldb.example.integrated_run "$CLI" "$RUN/tiny"
python3 -B -m docs.vldb.example.integrated_run "$CLI" "$RUN/padding" --threshold
python3 -B -m docs.vldb.example.integrated_audit "$RUN/tiny" "$RUN/padding" \
  "$RUN/commands.json.gz" | cmp - bench/results/vldb-integrated-example/summary.json
python3 -B -m docs.vldb.example.cache_run "$RUN/vldb-example-cache" \
  "$RUN/link.json" "$RUN/tiny" "$RUN/padding" "$RUN/cache"
python3 -B -m docs.vldb.example.cache_audit "$RUN/cache" "$RUN/cache.json.gz" \
  > "$RUN/report.json"
```
