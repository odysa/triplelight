# Separate SELECT check for the three blank-node controls

The [independent count study](factor_hdt.md) kept three
blank-node cases as length controls. Its private HDT archive
contains all 72,963 rows for those three SELECTs. Eight
rows have blank nodes and there are seven distinct labels
summed over the three individual result scopes. Those rows
can support a stronger comparison on a fresh native run.
This supplement retains the earlier classification in every
previous study, including the 752 scalar trials.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Earlier native and Jena runs] --> B[Three matching lengths]
    end
    subgraph After
        C[Complete independent HDT SELECT bags] --> E[Canonical isolated labels]
        D[Three fresh native SELECT bags] --> E
        C --> F[Enumerate label bijections]
        D --> F
        E --> G{Both full comparisons agree?}
        F --> G
        G --> H[Report separately with all refusals]
    end
```

## Equality of these result bags

A blank-node label has meaning within a single SPARQL Results
JSON document. The spelling can change between documents.
Unbound variables are absent from an individual mapping.
See the [W3C result format, sections 3.2.1 and 3.2.2](https://www.w3.org/TR/sparql11-results-json/).
These queries have no ORDER BY. Compare all mappings with
multiplicity, keeping variable names, term kind, lexical
value, datatype, language and absent slots intact.

The [existing normalization](run.py) handles rows containing
at most one distinct blank node. It groups occurrences of one
node, including its repeated positions in a row. A label-free
multiset of the group's rows determines its signature. Under
a bijection the signature multiset stays fixed. Conversely,
equal signatures pair up the groups, and the row restriction
prevents any two groups from imposing conflicting assignments.
Equal signatures can be permuted freely.

The [second checker](factor_hdt_isomorphism.py) uses a
different algorithm. It compares the complete multiset of
ground rows first. It then enumerates bijections of the blank
labels and applies one consistent bijection to every affected
row. A successful multiset comparison witnesses equivalence.
If all candidates fail there is no such bijection. The two
algorithms share the JSON parser and duplicate-key rejection.
The permutation checker represents blank identities and named
term fields in disjoint types and compares them directly.

Limit the exhaustive check to eight labels per document and
two million bound positions across all permutations of the
affected reference rows. Both checks must finish and agree
to award a match. Keep a normalization exclusion, permutation
limit, mismatched bag, checker disagreement, malformed answer,
resource refusal or incomplete execution in the denominator.

The [unit tests](test_factor_hdt_blank.py) compare both
algorithms on all 7,056 ordered pairs of 84 bags containing at
most three occurrences of six partial mappings. Additional
cases include inconsistent global renaming, repeated labels
within a row, missing slots, duplicate rows, equal numeric
values with different lexical forms, language tags and
strict caps. The [13-triple fixture](factor_hdt_blank_fixture.py)
builds separate native and HDT stores and checks three queries
covering blank subjects, lexical variants, a failed grouped
OPTIONAL, repeated blank positions and identical anonymous
neighborhoods. The [fixture receipt](../../results/optional-hdt-blank/fixture.json)
contains no WDBench observations.

## Fixed fallback

The [registration](../../results/optional-hdt-blank/schedule.json)
uses all three controls in the earlier SELECT order. It fixes
the normalized HDT answer digest before opening the native
store. The native worker receives only the original SELECT
and resource settings. The independent archive is supplied
to registration and scoring only. The graph is the same
`derived-55-v1` snapshot and mapping as in the
[reference study](factor_hdt.md).

After the 752 planned scalar assignments finish, run this
separate fallback only with more than 450 seconds remaining
before the local cutoff. Before each launch require more
than 150 seconds per remaining attempt and 15 GiB free plus
64 MiB scratch and 32 MiB for the next JSON result.
Otherwise record the remaining assignments as skipped for
time or space. Run one fresh read-only embedded process per
query, one Rayon thread, no experimental operator flags,
64 MiB cache, a 1 GiB query budget and a 60-second timeout.
Keep the 100,000-row and 32 MiB uncompressed JSON caps.
The OS page cache remains shared. No elapsed comparison is
planned. Validate all completed resource records after the
worker exits. Raw answers, labels and traces stay private.

## Reproduction

Start with the [private HDT capture](factor_hdt.md), the
[runtime-probe worker recipe](factor_verified.md) at
`09689f67fdbb7281f0d06e391067beb90e9215e9` and the
[fixture loader](factor_hdt_transfer.md). Set `REFERENCE` to
the reference capture directory and `STORE` to the derived
native store. Use a fresh private output directory and a
dedicated read-only window. Set `STOP` in UTC with the
format `YYYY-MM-DDTHH:MM:SS`.

```sh
B=bench/vldb/wdbench
R=bench/results/vldb-wave75
P=bench/results/optional-hdt-blank
S="$B/factor_hdt_blank.py"
python3 -B -m unittest discover -s "$B" -p test_factor_hdt_blank.py
nice -n 10 python3 -B "$B/factor_hdt_blank_fixture.py" "$TOOL" "$LOADER" \
  "$WORKER" "$OUT/fixture.json"
cmp "$P/fixture.json" "$OUT/fixture.json"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/schedule.json" --hdt "$REFERENCE"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --worker "$WORKER" --store "$STORE" --private "$OUT/private" --stop "$STOP"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" \
  --hdt "$REFERENCE" --private "$OUT/private"
```

The typed digest is computed over the original query digests
and normalized SELECT bags in the frozen order. Compare it
with the registered reference digest. Separate archive and
binary hashes track the specific capture and can vary on
replay.

## First window

The [first report](../../results/optional-hdt-blank/report.json)
preserves three window skips. The preceding 752-attempt capture
closed at 22:41:57 UTC on December 21. Its two reductions finished
at 22:42:06. At that point the scheduled cutoff of 22:49:30 left
444 seconds, below the 450 seconds reserved for three attempts.
The supervisor recorded all three outcomes before opening either
the graph or a worker. The report's source is null and its typed
digest commits to three missing observations. There is no native
bag comparison in this window. The original three historical
length-only controls remain length-only.

A later run using these commands may capture actual results if it
has sufficient time. Keep its archive and report separate from
this first outcome.
