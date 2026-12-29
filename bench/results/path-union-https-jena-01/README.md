# A longer strict Jena check for HTTPS path results

All five stress queries completed at the extended budget. **Three newly completed SELECTs provided direct Jena evidence for 58 previously model-only calls.** The two budgets together cover all 14,062 successful calls in these five studies. The 82 native memory refusals remain failures.

| Acquisition | Assigned | Memory limit | Direct at 60 s | Added | Combined direct |
|---|---:|---:|---:|---:|---:|
| K/G | 2,208 | 18 | 2,180 | 10 | 2,190 |
| G/H | 2,984 | 16 | 2,956 | 12 | 2,968 |
| G/E | 2,984 | 16 | 2,956 | 12 | 2,968 |
| E/J | 2,984 | 16 | 2,956 | 12 | 2,968 |
| E/M3 | 2,984 | 16 | 2,956 | 12 | 2,968 |

The [five-case breakdown](cases.tsv) adds 34 calls to the initial 8,176 assignments and 12 to each probe study. `cap65535` and `wide40960` each confirm 20 calls. `cap65536` confirms 18 because K also refused that request on each API. The `star64` and `wide64` answers independently reconfirm 60 calls already covered.

There were no incorrect answers or remaining reference gaps among successes. Across all five studies, 80 unordered slices used another legal subset and 6,480 other unordered responses had the same bag in a different order. The newly confirmed stress answers matched the exact Jena sequence.

The [only driver changes](policy.py) raise the per-SELECT limit to 14,400 seconds and the process watchdog to 300 seconds plus 14,460 per scheduled query. These are budget settings. This check provides no performance comparison.

## What the supplement tests

These are correctness checks on five HTTPS stress queries over the same 184,852 triples. Each run used strict Jena 5.4.0, JDK 21, one active processor, a 768 MiB maximum heap and a 96 MiB stack. The [first study](../path-union-strict-01/README.md) capped each SELECT at 60 seconds. Its three incomplete 71-byte responses still count as timeouts.

Each graph and query digest, body digest, result length and status must match the sealed capture. The [ledger](ledger.tsv) includes the complete longer-budget assignment. Equal body hashes permit exact byte reuse from the first study. The verifier resolves each response by its observed hash and checks the full context commitment. It grants answer credit only on success. A shared singleton answer still requires a separate successful execution for every query digest.

On the four chain templates the selected edges ascend in rank or reach a sink, apart from the self-loop at `x065535`. Put the external source first and the sinks last. A nonempty return is then possible only at that self-loop. The two directions of the star witness returns at all 64 star vertices. All five SELECTs require exact ordered results.

## Counting rules

The [coverage ledger](coverage.tsv) contains one row per session and API. `prior_direct` counts successful calls with a strict reference at 60 seconds. `new_direct` counts only formerly model-only responses confirmed by the later run. The two counts sum to `combined_direct`. Reconfirmations, legal alternate slices and other unordered sequences are subsets. Rust ID row counts must match the complete typed export. The verifier checks named terms, multiplicities, blank-node occurrence counts and explicit order. On the two ordinary slices, LIMIT 2 OFFSET 1 without ORDER BY permits any two distinct values of the five-value domain. These differences have no bearing on the ordered stress queries.

Multiple native calls share each Jena reference. Native time and memory measurements stay in the original [HTTPS crossovers](../path-union-https-01/README.md) and [probe crossovers](../path-union-probes-01/README.md). No native study was rerun. The earlier timeouts remain recorded in their original study.

## Offline checks

Beside the two measurement packets above, keep [strict references](../path-union-strict-01/), the [Jena harness](../path-union-series-01/jena/) and the [stress generator](../path-union-gabow-01/kit/). Run from this directory with standard-library CPython 3.12 or 3.14.

```sh
PYTHON=python3.12 bash verify.sh
```

Use `--results DIR` to locate a different sibling root. A custodian may add `--original DIR` to check the original input and receipt files. Public replay checks the sealed projections. Hashes alone cannot establish execution or host state.

For a new execution, use `--restore KIT` with a fresh folder and a matching local JDK and Maven cache. Replay alone starts no JVM.

```sh
PYTHON=python3.12 bash verify.sh --restore KIT
python3.12 -IBS -Werror KIT/strict.py NEW_RUN --plan KIT/plan --profile stress \
  --mode direct --jdk-home "$JAVA_HOME" --repository "$HOME/.m2/repository"
```
