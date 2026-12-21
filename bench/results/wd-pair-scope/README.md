# Does the paired POS and OSP experiment transfer to WDBench?

**Zero of 2,658 queries request both written prefixes.** The YAGO V10
experiment starts with a variable subject lookup `?x P O` in POS and a
variable predicate lookup `S ?q T` in OSP. Only three WDBench queries
have the second shape. All three are single triples. This rules out
attributing any full-corpus result to direct matches for the complete
`?x P O . S ?q T . ?x ?q ?v` pattern. A join can bind a new constant
during execution. This screen cannot count such dynamic probes.

The [aggregate receipt](scope.json) preserves the zeros, the sizes of
the broader cohorts and the historical outcomes for each. The
[private source](../../vldb/wdbench/README.md) is frozen at
`6767ee2612ad0cde510c3e2791f4ad7acf7794ab`. All five source checksums,
the generated full manifest and the four historical receipts are pinned.

```mermaid
flowchart LR
  subgraph Before
    Y[Constructed paired requests] --> R[Native and mapped read prices]
    W[WDBench] --> A[Per-query outcomes]
  end
  subgraph After
    Q[Five frozen files] --> P[Written triples and opaque paths]
    P --> M[Mandatory only]
    P --> U[Pool all OPTIONAL arms]
    M --> C[Overlapping cohorts]
    U --> C
    H[Historical HTTP, IDs and Jena] --> C
    C --> D[Aggregate statuses and digests]
  end
```

## Written access patterns

Uppercase letters denote IRI constants. Each row below counts queries
at most once. Rows can overlap. The mandatory column uses direct triples
outside all OPTIONAL arms. The anywhere column pools the written triples
of all nested arms even if no execution would access them together.

| Probe condition | Mandatory | Anywhere |
|---|---:|---:|
| `?x P O` | 1,394 | 1,395 |
| `S ?q T` | 3 | 3 |
| Both | 0 | 0 |
| Both with the linked third triple | 0 | 0 |
| `?x P O` and `?y ?q T` | 6 | 6 |
| Previous row with `?x = ?y` as written | 5 | 5 |
| At least two `?x P O` occurrences | 489 | 501 |
| At least two different `(P,O)` keys | 471 | 480 |
| Shared subject variable across different object constants | 295 | 300 |
| Same object constant with different predicates | 8 | 8 |

The 1,394 mandatory queries touch 731 distinct written POS keys on 653
objects. Each key can in principle also be read by filtering the OSP
list for that object. A cost comparison must charge the entire alternate
list and account for shared native reads. It cannot treat the 471 queries
with multiple keys as 471 activations or speedups.

The [census](../../vldb/wdbench/paired_scope.py) reuses the frozen BGP and
OPTIONAL parser. In the two path files it segments complete terms at
triple boundaries and leaves all 1,308 property paths opaque, including
inverse paths. It neither rewrites paths nor expands candidate bindings.
In `atoms`, `V` denotes a variable and `I` a constant IRI in subject,
predicate, object order. `repeated_pos` counts occurrences, including
duplicate keys and unrelated variables. `distinct_pos` deduplicates keys
within a query. This is a syntax analysis only.

## Historical answer scope

On the 471 mandatory multiple-key queries, [Wave 75](../../../docs/perf-vldb-wave75.md)
has complete typed SELECT bags for 124 embedded ID attempts and 124
HTTP attempts on the same derived graph. All 124 match between those
interfaces. Apache Jena has 117 complete bags and matches both on all
117. The two TripleLight workers share code. Only the Jena comparison
is independent. These are prior executions with existing plans.

| Outcome | IDs | HTTP | Jena mapped |
|---|---:|---:|---:|
| Complete bag | 124 | 124 | 117 |
| Memory refusal | 284 | 284 | 0 |
| Row cap | 59 | 12 | 180 |
| Byte cap | 0 | 47 | 152 |
| Timeout | 0 | 0 | 12 |
| Client timeout | 0 | 0 | 6 |
| Unsupported blank comparison | 4 | 4 | 4 |

`known_counts` includes embedded cardinalities beyond the typed comparison
caps. `rows` sums those known counts only. Each `cohort` is the SHA-256
of the sorted concatenation of binary SHA-256 digests of the frozen
SELECT bytes, retaining duplicates. No terms, result bindings or query
identifiers are exported here.

## Reproduce from the repository root

Use Python 3.10+ and set `WDBENCH` to the private checkout containing
`Queries/`, following the [source procedure](../../vldb/wdbench/README.md).

```sh
w=bench/vldb/wdbench
python3 -B -m unittest discover -s "$w" -p 'test_paired_scope.py'
python3 -B "$w/paired_scope.py" "$WDBENCH" bench/results/vldb-wave75 \
  | cmp - bench/results/wd-pair-scope/scope.json
```
