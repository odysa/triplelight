# Strict references for positive-return path queries

**Strict Jena rejected the original fan and nested graphs before query execution.** Their one-letter URN namespaces triggered RIOT code 61 on the first triple. Separate HTTPS runs answered all 50 translated queries correctly. The translated results support the original answers through a reversible term mapping. They cannot establish strict acceptance of the original bytes.

Apache Jena 5.4.0 ran with strict ARQ and warning-fatal N-Triples checking. The driver supplied graph and query bytes only. Each JVM used JDK 21, one active processor, a 768 MiB maximum heap, a 96 MiB stack and a 60-second execution timeout per SELECT. The process watchdog allowed 120 seconds plus 90 seconds per scheduled query. These are correctness controls. The records provide no speed comparison.

| Capture | Input | Triples | Matches | Blocked | Timed out | Returned rows |
|---|---|---:|---:|---:|---:|---:|
| fan01 | Original URNs | 663,220 | 0 | 8 | 0 | — |
| nested01 | Original URNs | 799,930 | 0 | 42 | 0 | — |
| ordinary01 | Original HTTPS | 6,547 | 27 | 0 | 0 | 6,921 |
| fan02 | Translated HTTPS | 663,220 | 8 | 0 | 0 | 3,392 |
| nested02 | Translated HTTPS | 799,930 | 42 | 0 | 0 | 6,120 |
| stress01 | Original HTTPS | 184,852 | 2 | 0 | 3 | 65 |

The [case ledger](cases.tsv) preserves every assignment. RIOT rejected `<urn:u:0032:v0000>` and `<urn:a:a>`. In stress01, `star64` and `wide64` passed. Jena cancelled `cap65535`, `cap65536` and `wide40960`. The three 71-byte partial bodies receive no answer credit. The six captures include **79 successful SELECTs** on 82 executed queries and 50 blocked assignments.

## What matches

The [independent model](fixtures.py) evaluates the captured templates from triples. For fan, nested and the stress star it builds a Boolean transitive closure from edges without seeding the diagonal. In the four chain queries every selected edge ascends or stays fixed when the external source comes first. Only self-loops can then witness a positive return. The [ordinary model](../path-union-series-01/jena/model.py) handles zero length, inverse and sequence arms, VALUES duplicates, blank nodes and join multiplicity separately. These checks cover only the pinned templates.

Each response projects one RDF term per row. Named terms require exact type and spelling. For unordered unary results, a blank-node bijection exists exactly when incidence counts match as a multiset. The blank join returns one named term and blank counts **[1, 1, 2]**. Ordered comparison renames blanks by first occurrence within a single response.

The ledger separates SPARQL semantics from the stronger registered engine order. All 27 ordinary Jena results were legal. Twelve returned the expected bag in another sequence. Two more returned another valid slice. Without ORDER BY, LIMIT 2 OFFSET 1 permits any two distinct members of the five-element unsliced answer here. Explicit ORDER BY still requires the exact sequence.

## Native answer audit

Each session below keeps its own assignment counts. Direct coverage uses the original HTTPS graph and query. Translated coverage maps both graph and query to HTTPS. Model-only coverage counts successful engine calls whose Jena query timed out. The final column retains every engine refusal.

| Session | Assigned | Direct coverage | Translated | Model only | Memory limit |
|---|---:|---:|---:|---:|---:|
| [K/G](../path-union-gabow-01/README.md) | 2,208 | 1,636 | 544 | 10 | 18 |
| [G/H](../path-union-age-01/GH/RESULTS.md) | 2,984 | 1,636 | 1,320 | 12 | 16 |
| [G/E](../path-union-age-01/GE/RESULTS.md) | 2,984 | 1,636 | 1,320 | 12 | 16 |

All **8,126 successful native calls** matched the independent model and registered engine contract. Across repeated calls, 3,888 nonslice answers had another legal sequence than Jena and 48 slices had another legal bag. Each engine was graded against the unsliced domain for those slices. The [summary](summary.json) splits results by interface and profile. Matching a shared reference repeatedly does not add independent Jena executions.

For fan, the mapping replaces the initial `urn:u:` with `https://example.org/arm/u/`. Nested uses corresponding a and b prefixes. The suffix, including later colons, stays unchanged. Replay checks inversion on every graph chunk and the complete cases file. It also verifies that the translated graphs, cases and answer counts match the three [planned registrations](planned.json). Their projected seals are input commitments only. This packet supplies no native outcomes for those new registrations.

## Offline replay

Keep [the original Jena harness](../path-union-series-01/jena/README.md), [K/G](../path-union-gabow-01/README.md), [the age trials](../path-union-age-trial-01/README.md) and [age results](../path-union-age-01/README.md) beside this study. Run from this directory using standard-library CPython 3.12 or 3.14.

```sh
PYTHON=python3.12 bash verify.sh
```

The four sibling locations can be overridden with `--jena`, `--kg`, `--trial` and `--age`. Replay regenerates all fixtures, verifies original captures by digest, checks exact runtime settings and the inventory of 39 pinned jars, reconstructs every expected answer and rechecks native bodies. JDK launcher pins cannot attest the whole host or prove that an execution occurred.

Use `--emit NEW` to expand the [raw receipts](receipts.json.xz) and [references](references.json.xz) into a fresh directory. These retain exact ledgers, stderr, preflight records, exit statuses, all SRJ bytes and typed reference sequences. A custodian can add `--originals DIR` to recheck retained graph and query files.

For a separate fresh run, restore the driver with `python3.12 -IBS -Werror replay.py --restore KIT --fixture fan`. Then use a matching JDK and local Maven cache.

```sh
python3.12 -IBS -Werror KIT/strict.py NEW_RUN --plan KIT/plan --profile fan \
  --mode mapped --jdk-home "$JAVA_HOME" --repository "$HOME/.m2/repository"
```

Use direct mode for ordinary, stress and the original rejection controls. Use mapped mode only for fan or nested. Fresh execution can differ in order and timeout behavior.

## Compare a separate native response

[reference.py](reference.py) and `references.json.xz` are sufficient for the lookup API. Run from this directory with the raw SPARQL Results JSON body in `body`.

```python
from reference import compare

result = compare("fan", "fan0032", body, mapped=True, id_rows=32)
assert result["semantic"] and result["registered"]
```

Use `mapped=False` for original inputs. Omit `id_rows` for HTTP. The result reports blank multiplicities, order policy, external evidence and agreement with the recorded Jena bag and sequence. A malformed response raises an exception. For model-only cases Jena agreement is null. The expanded JSON is keyed by profile and case, with normalized original terms, query digests, expected and observed sequences, and the full domain for slices.
