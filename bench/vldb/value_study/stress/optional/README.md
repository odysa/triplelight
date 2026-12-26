# OPTIONAL multiplicity and lexical ties

The [generator](probes.py) specifies 20 SELECTs and closed-form expected
answers on the [ten stress triples](../source.nt) plus [31 additional
triples](extra.nt). No engine measurements or observed answers are bundled.
The checker compares exact typed bags. Row order is ignored, while spelling,
datatype, unbound positions and duplicate occurrences are retained.

| Class | Cases | Expected behavior |
| --- | ---: | --- |
| `bag` | 13 | Exact projected witnesses, multiplicities, group keys and weighted counts |
| `encounter` | 5 | Legacy integer cancellation, binary64 fold and nested count traversal |
| `lexical` | 1 | TripleLight's lexical and datatype tie-break for MIN and MAX |
| `range` | 1 | The ordinary checked integer accumulator leaves a doubled maximum unbound |

Keep the last three classes separate when interpreting another engine.
An unbound sum, a different choice among equal-valued terms and a different
floating spelling are all strict differences. The checker never promotes a
numeric or order-dependent tie to a strict match.

## Controls

* Two optional leaves share a center. The smaller witness arm has two
  matches, the numeric arm has three and the larger witness arm has five.
  The short case has one seed and six rows. The long case has two identical
  seeds and 30 rows. Each has a separate projected bag and DISTINCT fold.
* A failed conjunction retains each original solution once, even when
  one leaf succeeds. Two copies of a matching seed and two misses give
  14 rows. The blank-key version has 12 rows across four keys. Two blank
  keys have identical unmatched groups. Only `?k` may contain blanks.
  The checker compares each key's entire multiset of other bindings and
  gives equal classes separate ranks. This permits consistent blank
  renaming within a response and detects merged or split groups.
* `+1`, `01` and `1` as xsd:integer and `1` as xsd:int give four RDF
  terms and one computed integer after adding zero. Each term occurs
  four times. The extrema control expects `+1` and `1` as xsd:integer.
* Six subjects have object values 1, 2, 2, 10, 10, 10. Grouping by value
  gives counts 1, 2 and 3. Their weighted sum must be 35 independently
  of encounter order. A separate outer expression maps legacy keys
  1, 10, 2 to the signed 64-bit maximum, −1, 1. The resulting checked
  sum fits. Interchanging the last two keys can overflow at the prefix.

## Offline checks and optional local collection

Use Python 3.11+ from the repository root. The checker without arm
directories prints the input count and manifest digest. Tests mock every
CLI invocation.

```bash
p=bench/vldb/value_study/stress/optional
python3 -B "$p/optional_check.py"
python3 -B -m unittest discover -s "$p" -p test_optional.py
```

Set `root` to a new private directory and supply an existing local CLI
and its full revision. These examples compare two layouts of one build.
Each collection creates and verifies a separate four-order store.
The [parent registration](../registration.json) supplies the common
build flags, threads and per-query deadline. The source layout enables
both source value IDs and stratified adaptive storage.

```bash
umask 077
python3 -B "$p/optional_check.py" --write-inputs "$root"
python3 -B "$p/capture.py" "$root" legacy --layout legacy --binary "$binary" --revision "$revision"
python3 -B "$p/capture.py" "$root" source --layout source --binary "$binary" --revision "$revision"
python3 -B "$p/optional_check.py" --arm legacy "$root/legacy" --arm source "$root/source" \
    --details --save "$root/report.json"
```

Each capture records the supplied revision, executable SHA-256 checked
before and after collection, input manifest digest, statuses and reply
digests. Keep the receipt digest separately. Replay validates consistency.
A supplied revision alone cannot prove how the binary was built.

For a separate ARQ arm use the [parent classpath check and Java
commands](../README.md) with these generated inputs, then append
`--arm jena "$root/jena"` to the comparison. Folders without receipts
are identified as unattested. The checker compares each arm both to
the fixed expectations and to the first arm. Missing, failed or invalid
replies are incomplete. Any incomplete or different strict result returns
a nonzero exit code after writing the requested report. Use a new output
filename for each report. Preserve the original directories for replay.
