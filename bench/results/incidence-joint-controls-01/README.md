# Joint-degree controls and WDBench scope

A joint degree table can count some RDF joins exactly because each middle
edge contributes the product of its independent leaf choices. The first
practical question is how often real requests have that structure. In the
2,658 original WDBench requests, this conservative test found **zero
whole patterns needing the two-sided joint count** and one request
containing a suitable three-atom reduction. The original requests ask for
bindings. A scalar count alone cannot provide those answers.

The two TripleLight APIs separately passed **159 of 159 synthetic scalar
checks each**. This establishes that the stock workers can execute these
controls correctly on the specified tiny graph. It supplies no evidence of
a histogram operator executing or improving latency. These tests and the
syntax census answer different questions.

## Population and exclusions

| Disjoint class | Original requests | Meaning |
| --- | ---: | --- |
| Two-sided joint count | 0 | Changing only the projection to an aggregate would use both degrees |
| Single edge | 64 | A changed projection could count edges directly |
| One-sided star | 2 | A changed projection could use one degree distribution |
| Reduced joint window only | 1 | An isolated three-atom reduction fits, while the whole pattern fails |
| Other parsed plain patterns | 863 | No whole count or strict reduced joint window under this test |
| Unsupported by the recognizer | 1,728 | No classification inside the rejected syntax |
| **All requests** | **2,658** | **Zero original answers authorized by this scalar rule** |

The parser recognizes only a narrow plain BGP grammar with fixed absolute
predicate IRIs. Paths, OPTIONAL, FILTER, variable predicates and unsupported
syntax are excluded as whole requests. Only 930 requests were recognized
as plain patterns. A rejected request may contain a useful subpattern
outside the grammar. The counts are lower bounds for this recognizer.
The single reduced example provides no basis for a whole-query speedup.

The [case ledger](cases.tsv) uses suite and input line ID. It retains every
position and a commitment to its original `SELECT *` text. The
[scope table](population.tsv) separates the six classes by suite. The
[frontier](frontier.tsv) lists the 66 changed-projection opportunities
and the one reduced-only case. A count of the reduced subgraph ignores
any extra joins and correlations in the full request.

[Center counts](centers.tsv) describe windows around each tested middle
atom. [Motif counts](overlap.tsv) are per-case indicators and can overlap.
`fresh_same` uses distinct variable names at the four positions and one
shared predicate. `fresh_same_shared_leaf` also flags a leaf referenced
outside the window. The anchor, alias and mixed-predicate columns record
obstacles to using the formula. [Count candidates](count_candidates.tsv)
pin the changed scalar requests. [New workloads](new_workloads.tsv)
register a deliberately different q11 query per predicate with any oriented
three-atom window. These derivatives receive no WDBench coverage credit.

## The scalar experiment

The [source and oracle](../incidence-joint-controls-source-01/README.md)
restore an original synthetic graph of 191 distinct triples, including a
duplicate input record, twelve nonempty predicates and a thirteenth
deliberately absent predicate. `H[d,e]` counts distinct edges whose subject
has outgoing degree d and whose object has incoming degree e, for the same
fixed predicate. Under RDF set matching and SPARQL bag semantics, i fresh
outgoing and j fresh incoming leaves yield d^i e^j bindings per edge.

Of the 159 requests, 143 apply eleven controls to all thirteen predicates.
Four extra requests distinguish two graphs with identical ordinary scores
by testing a higher moment and a single occupied degree bin. Twelve
counterexample requests show how endpoint identity, cross-predicate
correlation, closure and projection can change answers even when the
histograms agree. The [derivation and witness pairs](../incidence-joint-controls-source-01/oracle/README.md)
give the formulas and examples. The standard integer controls include
empty results, degree inequalities, distinct degree pairs and an explicitly
zero-seeded maximum.

The collector built one stock disk snapshot with four index orders and
a dictionary. It launched the Rust IDs bridge and a read-only loopback
HTTP server, ran the same frozen order once on each API, and retained
every response. Separate readiness checks verified 191 triples. The
workers received no histogram. Client clocks include tracing and checks
and are excluded from the public comparison. There is no warm/cold
comparison or throughput estimate here.

* [Exchanges](exchanges.tsv) covers all 318 positions and reports typed
  scalar values. `carrier` means the announced row count for IDs or the
  HTTP status code. Only a single XSD integer binding equal to the
  independently enumerated answer passes.
* [Agreement](agreement.tsv) compares numeric lexical forms, original
  payload digests and projected strategy counts across both APIs.
  Different bytes can represent the same typed integer.
* [Mechanisms](mechanisms.tsv) counts query positions with observed BGP
  trace lines and the number of recorded strategy events. Missing trace
  lines give no affirmative evidence of a plan. Unknown strategies are
  grouped as `other`. `out_sum` may count several nested BGP outputs and
  cannot be interpreted as a final bag size or physical I/O.

The response encoding column records a reconstructible stock JSON format
when recognized. Its four symbols identify head or results first, the
permutation of type, value and datatype, compact or spaced separators, and
no newline or a final line feed. The replayer rebuilds those scalar bytes
and checks their digests. For `unmodeled` layouts only the checked lexical
integer and its normalized typed value are replayable. The `exact_bytes`
column gives the number with reconstructed bytes. No raw service log,
command line, machine identity or WDBench query text is distributed.

## Failed first census and corrected retry

The first census reached the final stdout formatter after writing and
hashing all five output files. A duplicate `files` argument raised a
[TypeError](original-error.txt). That run failed. The preserved error
line omits private traceback locations. The [history](history.json)
commits the holder's sanitized error file, the two census inventories,
the API evidence and the executable identities. The reporting-only fix
renamed that argument to `output_files`. Both census inventories and
all five artifact bytes agreed on retry. They are published once with
the original [census manifest](census.sha256). The collector still binds
the original query kit. It does not invoke the failed reporting command.

## Replaying the release

Keep this directory alongside the [source package](../incidence-joint-controls-source-01/README.md).
Use Python 3.12 or later and the standard library. The first command
checks synthetic fixtures. The second validates a staged release against
its externally retained manifest pin. Without `--pin` the check covers
internal consistency only.

```bash
python3.12 -IBS -Werror publish.py check
python3.12 -IBS -Werror publish.py verify --pin "$PACKAGE_SHA256"
```

Public replay checks the case census, denominator arithmetic, atom
positions, full-pattern conditions visible in the ledgers, overlapping
windows, derivative registration, both source versions, typed integer
oracle, response digests when reconstructible and all derived tables.
It cannot authenticate the bytes behind private commitments. Independent
syntax verification requires the pinned original pattern files. Follow
the source package instructions to rerun the corrected census and compare
its `SHA256SUMS` with `census.sha256`. Independent worker verification
requires the original private logs or a new acquisition.

## Holder-only extraction

Restore the three source kits to KITS. Supply the separately recorded
API evidence pin, executable commitments and both original census pins.
API names the private `evidence` folder, FIRST and RETRY are the two
separate census directories, and STDERR is the sanitized original failure
receipt. All output goes into a fresh directory under a private parent.
Keep it alongside a copy of the source package when verifying it later.

```bash
pins=(--ids-sha "$IDS_SHA" --http-sha "$HTTP_SHA")
if [[ -n "${BUILD_PIN:-}" ]]; then pins+=(--build-pin "$BUILD_PIN"); fi
python3.12 -IBS -Werror publish.py stage --kits "$KITS" "${pins[@]}" \
  --api "$API" --api-pin "$API_PIN" \
  --first "$FIRST" --first-pin "$FIRST_PIN" \
  --retry "$RETRY" --retry-pin "$RETRY_PIN" \
  --stderr "$STDERR" --stderr-pin "$STDERR_PIN" --out "$FRESH"
```

This command is scoped to this historical experiment. It runs the sealed
offline collector replay, checks the separate failure receipt and the
byte-identical census folders, reconstructs all report tables and verifies
the fresh directory. It rejects incompatible or missing evidence. Keep
future failed trials independently under their own pins. A successful
historical package cannot stand in for a later run.
