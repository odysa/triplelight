# An ordered page after a word overflows

A small page can depend on thousands of witnesses. The earlier selector assigned a bit to each inner occurrence. With 129 occurrences the selector could finish computing reachability, then fall back to the ordinary join and sort. This experiment asks whether the same endpoint matches can supply the requested page.

The recovery path assigns a bit to a **source endpoint group**. A group can contain many occurrences. At a given order prefix a surviving source occurrence contributes the number of surviving goal witnesses in adjacent groups. A goal-owned sort field uses the symmetric count. Histograms locate the two boundary keys. Equal complete keys project identically under the eligibility checks, so the implementation clips the tied runs by multiplicity and sorts only the strict interior.

```mermaid
flowchart TD
    A[Terminal ORDER BY with page] --> B{Eligible factorized join}
    B -->|No| F[Ordinary bounded ordering]
    B -->|Yes| C{Inner occurrences fit 128 bits}
    C -->|Yes| D[Count by occurrence]
    C -->|No, page-rank| F
    C -->|No, page-recover| E[Count by endpoint group]
    D --> G[Locate boundary keys]
    E --> G
    E -->|Decline| F
    G --> H[Clip tied runs and sort strict interior]
    H --> I[Emit projected page]
    H -->|Invalid mass or layout| F
```

This remains an opt-in experiment. The producer still bounds source groups to 128. It needs a compatible raw-ID plan over a plain default graph, a covered order with at most four IRI fields, no active query memory budget, at most 2²⁰ complete rows and a limit from 1 through 4,096. Histograms can rescan factor bags. Rejected work adds cost. None of these guards establishes a benefit for a general SPARQL workload.

## Offline replay

Run in this `source` directory. The first two commands use only the local files and CPython 3.12 or 3.14 with its standard library. The third checks the full Git history and the companion packets. Omit `--repository` in a shallow clone. These commands need no compiler or Java installation and launch no benchmark.

```bash
set -euo pipefail
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror test_replay.py -v
python3.12 -IBS -Werror verify.py --repository "$(git rev-parse --show-toplevel)" \
  --panel ../panel --guarded ../../ordered-groups-05/guarded/source
```

[revision.py](revision.py) recomputes the Git tree and source manifest from a compressed inventory, the six original edited files and the [cumulative patch](recovery.patch.gz). It checks hunk coordinates, context, modes and blob digests. The standalone check relies on stored SHA-256 commitments for untouched files. With `--repository` it reads all 612 base inputs directly from Git, validates the separate spill-test fixture and compares the reconstructed inventory with the archive. The panel check binds the source, executable, kit, order, stage and Jena digests to [the measurements](../panel/README.md).

## Build history and retained failures

Apply **only this patch** to commit `a32935266b2dd45a19705d61f82cba5309238ea2`. It includes the earlier page work. The base tree is `3a5ba839e708ac9701dbf78977c2f8cae34792a5`. The two new files are `page.rs` and `page/recover.rs`. The [revision ledger](revisions.json) lists all eight postimages.

| Identity | Value |
|---|---|
| Uncompressed patch | 136,399 bytes, SHA-256 `b8aebd825945bb6c503ca01c94ff01b3d877140ddfa46fa2faec5ac3c26adf6f` |
| Reconstructed Git tree | `2a458a7a232414eb62ddea3db292ab7d81fa30ab` |
| Measured inputs | 614 files, SHA-256 of canonical inventory `a5212af797b8097f63066fa6e9b0a007bec42067774f1a9faa409d33f1359c77` |

The retained records cover two test series and a single source intake.

* In the first series 11 focused tests passed. Clippy exited 101 because the spill test could not include `bench/results/runtime-accounting/stream/scope-plan.tsv`. The [diagnostic excerpt](history/clippy-excerpt.txt) preserves the failure. The full base contains this fixture. Its SHA-256 is `54fa31f7c138d3e8c1e87dcee2b0ddec6c07169b3fc2028b0aef12f5103c0fa6`. It lies outside the release build selection. Use a full checkout for workspace checks.
* With the fixture present, the 11 focused tests passed again. The recorded Clippy, RDF and structure checks exited zero. The structure check reported one known finding. Build logs also contained manifest warnings. Of 799 executor tests, 784 passed and 15 were ignored. The focused cases overlap that suite.
* All five W3C configurations recorded 352 passes out of 353. **Every configuration failed `cast/cast-decimal`.** The 352-pass floor succeeded in each case. The labels base, mask, binned, page-rank and page-recover describe QA configurations. They provide no per-request evidence of route activation.

[Checks](history/checks.tsv), [Rust cases](history/rust.tsv) and [W3C cases](history/w3c.tsv) preserve outcomes. [checks.py](checks.py) reconstructs the retained QA and release manifests from statuses and [hashes](history/other-hashes.json). At packaging, the registered [build command](history/build01.cmd), source ZIP, individual input files, binaries and their staged copies, and build log were checked against the [receipt](history/receipt.json). The release omits program binaries, private host logs and duplicate source files. A source fingerprint cannot establish compilation provenance. The fresh workflow is in the [driver guide](driver/README.md).

## Fresh Jena run independent of TripleLight

JDK 21 and the [39 local jars](jena/arq-classpath.sha256) suffice. Set `JAVA_HOME` to that JDK and `PG339_LIB` to a flat directory of those jars. Use a fresh private directory outside the packet. No previous store or Jena results are required.

```bash
umask 077
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
export JAVA_HOME PG339_LIB PG339_PYTHON=python3.12
python3.12 -IBS -Werror verify.py
bash driver/arq.sh "$work/direct"
python3.12 -IBS -Werror driver/arq.py verify "$work/direct"
```

The [adapter](driver/arq.py) restores the synthetic 73,976-triple graph and all 68 original page texts. It checks their combined source inventory, every jar and the [exact Java launcher](jena/RankReplay.java). The launcher uses one active processor, a 1 GiB heap and Apache Jena ARQ 5.4.0. It checks the ARQ code source, strict settings, local ordered SELECT syntax, graph and request hashes, and a 180-second timeout per query. The grader validates the ordered variable list, exact IRI terms, multiplicities and row order against [frozen commitments](history/cases.json). Retain partial output on failure.

The historical direct check matched **68 pages and 14,925 rows**. It emitted an [SLF4J provider warning](jena/java.err). The [status ledger](jena/status.tsv) and [completion marker](jena/complete) commit those original response bytes. The offline verifier checks the [Jena records](jena/original.sha256) and request inputs. Byte-level answer reconstruction is in the companion panel. The older twelve full Jena answers, two independent RDF expansions and stable sorts used for deriving pages have [separate provenance](history/provenance.json). The direct Jena run actually executed every new page text.

## What the controls identify

| Arm | Selector in the shared patched build | Interpretation |
|---|---|---|
| A | All experimental selectors unset | Ordinary route within this build |
| R | `page-rank` | Narrow rank pages with ordinary fallback on overflow |
| C | `page-recover` | Recovery on wide occurrence bags |
| S | `page-recover` | Independent repeat of C with identical settings |

R, C and S also set `TL_BRIDGE=bits-few` and `TL_ORDERED_PROJECT=1`. C/R isolates the selector change. C/A includes the bridge. S/C measures variation between identical settings. **No separately compiled main executable entered this trial.** See the [intent](driver/intent.json) for the primary twelve fresh pages, transposed controls and deliberately repeated windows.

The eight traced processes made 1,088 calls. They observed 272 ordinary, 360 narrow, 272 recovered, 148 fallback and 36 inactive calls. Only this phase checked dispatch markers. Timed routes are predictions. The 96 untraced processes made 9,216 calls across 12 mirrored blocks. Each worker ran 48 pages twice in the same order. The embedded clock measures raw IDs and traversal, excluding export and destruction. HTTP includes a new loopback connection and the full JSON body. Sweep zero follows startup and sweep one reuses the process. File-cache residency was uncontrolled. These synthetic pages provide no estimate of workload frequency or cold-cache latency.
