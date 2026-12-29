# Input-route control for graph comparability

**On this Oxigraph CLI 0.5.14 build, all six stdin loads preserved graph identity.** The file routes each preserved three of six graphs. Both file routes failed the two ordinary synthetic graphs and the 32,768-byte separated control. Use a graph-verified input route before comparing engines. Triple counts alone would have accepted every store.

Each cell shows exact graph matches among four exports of one fresh store. The observations share that store. They comprise a direct SPARQL JSON export and a default-graph N-Triples dump before and after `optimize`. Every cell was internally consistent.

| Graph | Input bytes | Triples | File by extension | File, explicit NT | Stdin, explicit NT |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary small | 94,468 | 835 | 0/4 | 0/4 | 4/4 |
| Ordinary expanded | 745,244 | 6,547 | 0/4 | 0/4 | 4/4 |
| Two edges | 139 | 2 | 4/4 | 4/4 | 4/4 |
| Separated, below threshold | 32,767 | 2 | 4/4 | 4/4 | 4/4 |
| Separated, at threshold | 32,768 | 2 | 0/4 | 0/4 | 4/4 |
| Adjacent, at threshold | 32,768 | 2 | 4/4 | 4/4 | 4/4 |

All commands completed. Of 72 exports from 18 stores, 48 matched and 24 failed. Every failure preserved the named-triple multiset and total row count, with one extra blank node. On ordinary graphs the object of triple 2 lost its shared identity with four occurrences near the end of the document. The miniature failures separated the two occurrences of one blank node. A unique hypothetical merge in each case recovers the input. All such cases remain failures.

## Scope and design

A preliminary HTTP graph mismatch prompted this direct CLI control. Its plan was fixed before the direct runs. [The unchanged probe kit](kit/README.md) gives the exact commands, graph bytes, version and binary digest. [The source-based prediction](kit/MECHANISM.md) concerns how a parallel file reader might partition repeated blank labels. The two 32,768-byte controls differ only in the placement of a comment. The observed contrast is consistent with that prediction. No internal parser counts or rename maps were observed.

These results concern six synthetic inputs, one build and one execution per cell. They establish no speed ranking, HTTP behavior, version-wide failure rate or backend-independent cause. The procedure accepts only the lexical subset used by these graphs. Recheck graph equivalence for every new build or route.

## Offline replay

Use CPython 3.12 or 3.14 and the standard library from this directory. No native executable, service or network is needed. Leave this directory unchanged and redirect generated files elsewhere.

```sh
python3.12 -IBS -Werror replay.py --help
python3.12 -IBS -Werror replay.py verify
python3.14 -IBS -Werror replay.py report
```

`verify` returns 0 when the historical record, **including its failures**, replays exactly. The original acquisition and private audit each returned 3 for complete evidence with mismatches. `report` emits the reconstructed original JSON. The sealed [kit](kit/README.md) retains its own native replication instructions. A new execution has its own receipt.

### What is retained

* [Canonical observations](evidence/observations.json) index all 72 exports by planned store and step. Each records the original stream digest and a reference to one of six observed graph representations. The representations contain the sorted named-triple multiset digest and size plus the complete blank-involving edge multiset. The latter is the lexicographically least sorted list across all blank-label permutations. Export order and generated blank labels are discarded.
* The verifier checks named bags against the supplied graph bytes before recovering those rows. It compares independently canonicalized graphs and repeats the probe's full blank-node bijection check. It recovers every witness, reproduces the historical report, and reconstructs the original stream and command digest inventory. The original successful process statuses, empty streams and common load warning digest are checked against that inventory. [The outer receipt](evidence/CHECK) binds the original plan, report, inner manifest and acquisition and audit transcripts by hash.
* The published projection supports semantic replay. Digests alone cannot prove how original bytes became a canonical graph. A custodian retaining the original sealed `first/` directory can run `python3.12 -IBS -Werror replay.py verify --raw "$FIRST"` to reparse every stream and check the projection byte for byte. `extract --raw "$FIRST"` emits that projection. These commands are bound to this execution. No raw database, machine-specific directory, generated blank identifier or process log is required for public replay.
