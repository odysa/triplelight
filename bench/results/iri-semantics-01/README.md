# IRI membership and PSO merge correctness

**A change in seed order changed the join route on eight cases.** The
candidate retrieves subjects from predicate–object–subject (POS) lists
and joins them to predicate–subject–object (PSO) payloads. Both seed
variants chose object postings in 17 of 36 completed EXPLAIN calls. Reading
one object at a time left 6 of the 15 payload joins on merge. Combining
postings in subject order left 14 on merge, the same count as the unset
candidate. Every CLI SELECT that returned an answer matched the independent
ordered, typed reference. This panel provides no latency or speedup estimate.

## What completed

One synthetic default graph has 99,004 distinct triples. The 37 SELECTs
exercise membership, fallback conditions, multiplicity, ordered slicing
and long subject runs. All arms used the same query bytes. See the
[case manifest](evidence/cases.tsv), [per-arm counts](evidence/coverage.tsv)
and [every SELECT outcome](evidence/select.tsv).

| Experiment | Exact SELECTs | Other outcomes |
|---|---:|---|
| Oxigraph 0.5.14 CLI | 37/37 | None |
| TripleLight stock disk CLI | 36/37 | GRAPH unsupported |
| TripleLight candidate disk CLI, 11 configurations | 396/407 | GRAPH unsupported in all 11 |
| **Primary CLI matrix** | **469/481** | **12 unsupported, zero additional differences** |
| Separate N-Quads diagnostic, 2 datasets × 5 configurations | 10/10 | Different interface and inputs |
| Initial Jena 5.4.0 strict invocation | 29/37 | 8 wrong bags |
| Five Jena treatments, including a separate strict run | 161/185 | 24 wrong bags |

The [disk diagnostic](evidence/graph-error.txt) is explicit. For `in_graph`
every TripleLight disk process returned code 1 and no answer bytes.
The JSON grader reports invalid output and the ledger labels the cause
`unsupported_graph`. The N-Quads check exercised a separate dataset path.
It contributes **zero** successes to the primary matrix.

## What activated

[Each EXPLAIN](evidence/explain.tsv) was a separate command on the candidate.
Of 407 attempts, 396 completed and 11 hit the same unsupported GRAPH case.
There were no EXPLAIN calls for stock or Oxigraph. Ordinary SELECTs carry
no execution traces in this experiment.

| Candidate configuration | ID filters | POS seeds | P merge | P cursor | Direct jump plans |
|---|---:|---:|---:|---:|---:|
| Unset | 0 | 0 | 14 | 1 | 0 |
| IDs | 27 | 0 | 14 | 1 | 0 |
| Postings | 10 | 17 | 6 | 9 | 0 |
| Ordered | 10 | 17 | 14 | 1 | 0 |
| IDs with fence only | 27 | 0 | 14 | 1 | 0 |
| IDs with linear, gallop or checked, each with and without fence | 27 | 0 | 14 | 1 | 10 per arm |

The 14 payload merges include four with repeated driver keys. Those four
and the 4,095-row cursor control stayed outside the direct path. Each
checked arm reported 73,660 proved ranks in 73,686 jumps across ten
plans. The other 26 needed a fallback search. This is a deliberately
regular synthetic key distribution. Every fence arm reported 31 declined
morsels and zero accepted across 14 plans. There is no evidence for
accepted-fence execution here. Ordered seeding and the jump variants
were tested separately. The matrix leaves their combination unmeasured.

## Verify offline

Run in this directory with standard-library Python 3.12 or 3.14. No
database, Java, network, native build or external Python package is needed.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
```

To inspect exact outputs, choose a new directory outside this packet.
The optional `--patch` checks the separately distributed prototype.

```sh
work=$(mktemp -d)
sh verify.sh --extract "$work/replay" --patch ../iri-lanes-01/first.diff
python3.12 -IBS -Werror suite.py grade "$work/replay/fixture" "$work/replay/cli/ox/answer"
```

The verifier regenerates the graph, queries and oracle, runs independent
graph scans and rejection tests, reconstructs all 713 SELECT and 407
EXPLAIN outputs, regrades the bindings and checks the original receipt
digests. A successful verification **includes** the recorded failures.
`suite.py grade` returns 1 on any bad or missing result. In particular the
disk arms should return 1. See [method and discrepancies](METHOD.md) and
[reproduction instructions](REPLAY.md).
