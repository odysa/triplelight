# Evidence for the positive path diagonal

On the mapped 1,253,567,798-triple graph, a separate HDT scanner found
**235 distinct returning vertices** for the two-relation target T. Each
of the two explicit modes delivered that complete answer on all 16 timed
attempts. Stock and the same patched programs with their selector unset
hit the query memory limit on all 16 attempts each. This establishes a
completion difference on T. There is no matched stock latency for T.

## Public checks

Run from the result root with CPython 3.12 or 3.14 and its standard library.

```sh
python3.12 -IBS -Werror source/verify.py
python3.12 -IBS -Werror source/tests.py
```

The verifier checks the declared files, reconstructs both source inventories,
joins the four executable pins to their build receipts, validates service
order and phase totals and checks the public cardinalities and joint answer
commitment. It automatically checks all 290 calls and report fields shared
with [the acquisition](../acquisition/README.md) when that sibling exists.
Use `--acquisition PATH` to require this check in a staged layout. The
acquisition verifier owns the clocks, statistics and full phase report replay.

The synthetic check runs without a database or compiler. It tries all
262,144 assignments of two independent edge sets on three vertices, including
loops and overlaps. It compares positive transitive closure with a projection
and component certificate for both colors separately and together. In
**19,494** assignments the union of the two individual diagonal answers misses
at least one vertex. An arc of one color can return along the other color.
These exhaustive counts describe the tiny model only. The tests also feed
a synthetic transcript to the archived Python decoder on POSIX and reject
altered labels, counters, typed cells, missing outcomes, selectors and patches.

The public packet cannot regenerate or inspect the private result bodies.
Its hashes bind the original records and make later comparisons possible.
They do not attest that a command ran, certify a source-to-binary build, or
prove that the measured database matches the HDT. The checks below give
custodians a way to examine those records in more depth.

## What ran

[The machine-readable record](evidence.json) links baseline commit
`c70db09a0247c7dffbc7c144d10b157cda04bc6e` to the original source archive,
the historical experiment patch, the study manifest, qualification logs,
binary digests, frozen graph record, registration and phase receipts.
The patch SHA-256 is
`2ca841ad481aeef0ebdb3b84ae215b4c60916b2bbfa3983eba4d335fe58fdbf7`.
Its two edits and two additions all fall under the executor's path module.
[The baseline inventory](stock.sha.xz) lists 632 selected source inputs.
Replacing the four recorded entries yields the 634-file experimental
inventory. Both also reproduce the study's narrower source commitments.
The historical patch and binaries are omitted. A later revision needs
its own measurements.

The Linux release builds used Rust and Cargo 1.100.0. The archived executor
library tests recorded 758 passes on stock and 764 on the patch, each with
15 ignored and zero failures. Eight study tests passed. The four program
digests in `compiled.builds` identify separate stock and patch builds of the
Rust IDs helper and the HTTP server. All jobs used the stock disk layout
without statistics. The additional offset layout participated only in the
historical snapshot checks.

| Arm | Executables | `TL_PATH_UNION` | Timed T matches |
|---|---|---|---|
| S | stock | absent | 0/16 |
| U | patch | absent | 0/16 |
| P | patch | `packed` | 16/16 |
| C | patch | `compact` | 16/16 |

[Command receipts](commands.tsv) pin both complete launch files, including
their original argument and environment records, for each of 162 services.
The table uses phase-local ordinals. The two pilot services ran C on T.
The next 32 services covered both interfaces, four arms and four cases
with tracing. The pilot also traced. Six target markers identified accepted
opt-in execution. The 128 timed services disabled tracing. A timed selector
identifies an assignment, with no per-request proof of internal activation.

Timed blocks use the four arm orders `SUCP`, `UPSC`, `PCUS`, `CSPU` for IDs
and the reverse orders for HTTP. Substituting `TABD` for `SUPC` determines
case order. The leading interface alternates by block and case position.
Each fresh timed service made a cold request and an immediate repeat.
Cold refers to zero observed resident pages in the watched files **before
startup**. Readiness and the first request can populate caches. The study
set a 1 GiB query budget, 6 GiB cache, 12 GiB service memory limit,
zero swap, four Rayon threads, a 60 s query timeout, a 100,000-row limit
and a 32 MiB response limit. Worker RSS and service memory cover more than
the query budget.

Of 290 calls, 254 matched and 36 received a memory limit, including four
diagnostic and 32 timed failures. The diagnostic and timed audit exits of
3 record these outcomes. Both phases finished without missing assignments.
All 192 timed control calls matched. See the paired losses in the acquisition
before drawing conclusions about performance.

## Why the independent scanner works

The [archived scanner](oracle/oracle.cpp) reads the trusted four-section SPO
HDT directly without any TripleLight query code, index, or result count as
input to the search. Its private plan supplies the relation selection, graph
mapping, two predicate count checks and three historical control commitments.

1. Authenticate the open input before and after scanning. Check the dictionary,
   boundaries, header checksums, ordering, mapping and total triple count.
   Payload checksums are skipped under the whole-input digest. The 55 mapped
   objects affect 56 triples. All are object-only. The new IRI prefix is absent
   from the entire subject dictionary and the changed literal stays a literal.
   A renamed term cannot create a return edge under these assumptions.
2. A vertex on a cycle must occur both as a subject and an object. Collect
   shared objects reached from shared subjects on any selected label, including
   controls. Every vertex of a tested cycle survives by its incoming edge.
   Shared dictionary identity prevents accidentally equating unshared codes.
   Two additional scans of the shared-subject prefix count and fill forward
   and reverse edges on this domain.
3. For each mask, Kosaraju's algorithm proposes strongly connected components.
   Within each component, breadth-first searches from one representative in
   each direction must cover every member. Each edge crossing components must
   increase the component number. The first test proves mutual reachability.
   The second rules out splitting a cycle across different components.
4. Mark sources of internal edges. Each such edge has a return path, possibly
   of length zero after the edge. Conversely the first edge of a nonempty
   return walk must be internal. An isolated singleton contributes nothing,
   a self-loop contributes one endpoint, and multiple witnesses do not
   multiply the result.

[Answer counts](answers.tsv) use public aliases in order T, A, B, D. The
[joint SHA-256](answers.sha256) commits to a restricted UTF-8 TSV with LF,
header `case`, `rows`, `typed_sha256` and all four rows in that order. The
inner digests cover a JSON array of column names followed by LF-prefixed,
byte-sorted JSON rows of complete RDF terms. Keys are sorted and compact,
with non-ASCII characters escaped. The public [checker](answers.py) rejects
duplicates, missing columns and non-IRI terms for this all-IRI panel. It
does not infer order or general blank-node equivalence. No individual query
or answer digests are disclosed.

## Additional checks for custodians

Each switch is independent. Use read-only copies of the indicated original
inputs. The combined run compares typed bodies directly across the scanner,
trial bundle and both interfaces. The program reads no live database.

```sh
python3.12 -IBS -Werror source/verify.py --history "$BASELINE"
python3.12 -IBS -Werror source/verify.py --bundle "$BUNDLE" \
  --oracle "$SCANNER_RUN" --capture "$TRIAL" --acquisition acquisition
```

* `--history` accepts the original uncompressed Git archive or a checkout.
  The archive also has a pinned byte digest and commit header. A directory
  check covers only selected file contents and the absence of both additions.
* `--bundle` checks the restricted kit, applies the original patch in memory
  against exact context, checks all four outputs and binds the four query
  inputs to their complete references.
* `--oracle` takes the historical scanner run containing `capture/`. It checks
  qualification receipts, scanner transcript, counts, inclusion, four complete
  responses and the joint digest. Rechecking that transcript cannot rederive
  the original partition.
* `--capture` takes the trial directory containing `OBSERVATIONS`. It hashes
  all 3,456 registered files, checks source and program receipts, service
  commands, boot, admission, observed program identities, recorded outcomes,
  trace counters and every successful typed response. It reconstructs the
  disclosed calls byte for byte. These checks do not restrict unrelated files
  outside the registered inventory or reproduce the kernel's observations.

A separate scanner run requires the authorized source HDT, sealed oracle
plan and a new private output directory. This command sequence uses the
exact macOS collector from the answer-only run. The collector creates
`$NEW_CAPTURE` itself. Its child has a file-size ceiling and an internal
array bound. The 2 GiB peak RSS check runs **after** execution. This is
separate from the Linux delivery budget.

```sh
umask 077
c++ -std=c++17 -D_FILE_OFFSET_BITS=64 -O2 -Wall -Wextra -Werror -pedantic \
  source/oracle/oracle.cpp -o "$NEW_BINARY"
PIN=$(shasum -a 256 "$NEW_BINARY" | cut -d' ' -f1)
python3.12 -IBS -Werror source/oracle/collect.py collect \
  --binary "$NEW_BINARY" --binary-sha256 "$PIN" --plan "$ORACLE_PLAN" \
  --hdt "$HDT" --output "$NEW_CAPTURE" --timeout 2400
python3.12 -IBS -Werror source/verify.py --bodies "$NEW_CAPTURE"
```

`--bodies` compares only the four result bags, in scanner file order
`0.srj` through `3.srj` for A, B, D, T. It authenticates no new executable or
execution history. Keep plans, logs, traces, bodies, query material and
identity records restricted. Public verification never launches the scanner.
