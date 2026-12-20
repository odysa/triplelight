# Which query patterns can see the 55 object replacements?

**1,582 of 2,658 patterns are insensitive to this mapping under the
assumptions below.** The [aggregate receipt](../../results/wdbench-sensitivity/support.json)
covers only the effect of the [specified mapping](variant.json) on the
pinned Zenodo HDT. Equivalence with other dataset releases and successful
query execution require separate evidence. Keep all execution results
and graph-variant labels separate.

## What can be concluded before execution

```mermaid
flowchart TD
  subgraph Before
    A[Original and transformed graph] --> B[Compare complete answers per query]
  end
  subgraph After
    C[Mapped HDT IDs] --> D[Verify all reverse and forward incidences]
    D --> E[Predicates on changed triples]
    F[Pinned patterns] --> G[Compare two independent syntax trees]
    G --> H[Fixed predicates on supported patterns]
    E --> I{Disjoint predicate sets}
    H --> I
    I -->|Yes| J[Insensitive to this object mapping]
    I -->|No| K[Unknown effect]
    G -->|Outside the accepted grammar| K
    J --> L[Still check complete answers]
    K --> L
  end
```

## Scope of the argument

Treat the source as a finite triple relation using the original HDT term
identities. Some source terms fail strict RDF validation. Assume only the
specified object replacements in 56 triples, with all other triples and
terms unchanged. The argument does not cover unrelated normalization,
a loader omitting data, or differences in SPARQL semantics between engines.

Let D contain every predicate of those 56 triples. For any predicate
outside D, the relation of subject-object pairs is unchanged. Every
accepted path consumes at least one edge. Inversion, sequencing,
alternatives and one-or-more closure over these unchanged relations give
the same endpoint solutions on both graphs. They cannot introduce a node
merely because it occurs elsewhere in the graph. Any prescribed duplicate
handling acts on identical inputs. The same reasoning applies under each
assignment to fixed endpoints or repeated variables. Group joins,
OPTIONAL left joins and SELECT * therefore preserve equality of answer bags.

The check rejects a whole case if any predicate can vary or belongs to D.
It also rejects every `*` or `?` path modifier, even inside a non-nullable
sequence, and every negated or unrecognized operator. With two variable
endpoints, a zero-length path can observe the graph's node set even when
its predicate is unchanged. The accepted grammar uses only absolute
HTTP(S) IRIs from a restricted character set, numbered variables,
groups, triple patterns, positive paths and OPTIONAL. All other syntax
is excluded. **Exclusion leaves the effect unknown.**

## Counts

The 55 distinct object-only IDs have 56 distinct occurrences under eight
predicates. Both parsers produced identical trees on 1,609 admitted
patterns with 366 distinct fixed predicates. Four of those predicates
appear in D, excluding 27 patterns. The fixed 30-case gate has 20
structurally disjoint patterns.

| Category | Selected | Disjoint | Nullable operator | Other variable predicate | Affected fixed predicate |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single BGP | 280 | 261 | 0 | 19 | 0 |
| Multiple BGP | 681 | 662 | 0 | 12 | 7 |
| OPTIONAL | 498 | 476 | 0 | 2 | 20 |
| Path | 660 | 130 | 530 | 0 | 0 |
| C2RPQ | 539 | 53 | 486 | 0 | 0 |
| All | 2,658 | 1,582 | 1,016 | 33 | 27 |

The counts partition the cases. A nullable operator takes precedence over
a variable predicate. The affected fixed predicate check applies only
after both parsers admit a case. No case moves into verified coverage
because of this diagnostic.

## Reproduction

Follow the [main instructions](README.md) to prepare the pinned query
checkout, HDT, Java tool and private FOQ reverse index. Compile all Java
sources including [HdtSensitivity.java](jena/HdtSensitivity.java).
Set `w=bench/vldb/wdbench` and use a fresh output directory.

```sh
WDBENCH_REFERENCE="$tool" python3 "$w/test_sensitivity.py" -v

python3 "$w/sensitivity.py" "$src" "$hdt" "$work/sensitivity" \
    --tool "$tool" --index "$work/foq" --heap-mb 1536

cmp "$work/sensitivity/support.json" bench/results/wdbench-sensitivity/support.json
```

The diagnostic rechecks the source and index checksums. The Java helper
enumerates reverse hits, checks every hit against the forward SPO index,
and round-trips each touched predicate ID through the dictionary.
It hashes the predicate bytes without printing terms. The pinned Apache
Jena ARQ parser and a separate Python recursive-descent parser process
the full wrapped query text. Their tree hashes cover variables, constants,
grouping, operator order and path nesting. Any disagreement aborts the
run. Pattern inspection does not execute SPARQL.

Keep `environment.json` with local artifact hashes and `cases.json` with
the labels in frozen query order. The aggregate binds the manifest,
mapping, index, admitted tree hashes and case labels to this check.
The test command separately evaluates 25 invented queries on two tiny
explicit graphs. It also checks the equivalent read-only dictionary
view. All 14 disjoint controls have equal typed bags and the other 11
controls illustrate possible changes.

## Optional analysis of nullable paths

Pass `--anchored` with newly compiled Java classes to apply the
[mandatory path analysis](../../../docs/perf-vldb-wave64.md). It extends
the scope to 2,573 patterns, with the same assumptions about the mapped
objects. The default command retains the original grammar and receipt.
