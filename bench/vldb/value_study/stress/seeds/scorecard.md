# Retrospective seed scorecard

The [90 seed probes](README.md) distinguish exact row bags, paired
witnesses, checked arithmetic, comparisons against legacy folds and
unordered slices. Each arm has an exact revision and executable digest
in `receipt.json`. The name `main` refers to the frozen revision
`e7110ab72614d89283e0318f4a3519232be670b6`. That binary supports only
the legacy image. The other arms each contribute a legacy and a source
layout. Seven runs give 630 answers, or 810 with the optional V10 pair.

## Reading the archive

The [collector and checker](scorecard.py) use the 76 explicit
expectations of the generator. For the twelve ambiguous folds they
check the known structural constraints and compare each remaining
typed result against main's legacy output. This common baseline lets
both new and recovered divergences stay visible. An agreement on
these folds is evidence of parity for the given inputs. It does not
establish a required aggregate traversal order.

`scorecard.tsv` contains one line per SELECT with its class, every
run's verdict and every named transition. `report.json` includes the
counts and per-case bag signatures. Each signature covers sorted full
row encodings with repetitions. The query fixes the projected variables
and the checker validates the result header. An absent binding stays
absent. No numeric tolerance or lexical normalization applies.

| Transition | Meaning |
| --- | --- |
| retained | Both answers satisfy their applicable checks |
| recovered | A differing answer now satisfies its checks |
| new | A previously accepted answer now differs |
| unchanged_defect | Both differ and the typed bag is unchanged |
| changed_defect | Both differ and the typed bag changed |
| inconclusive | At least one result is a valid unordered LIMIT selection |
| incomplete | At least one reply is absent after a failed call, timed out or malformed |

The last two labels take precedence, with incomplete first. A valid
unordered slice always remains inconclusive, even when both selections
coincide. A **defect** here is a difference under the stated check.
Use the case class and its raw answer to distinguish an arithmetic
order effect from a changed row bag. Keep each transition's denominator
at 90. Different transitions revisit the same SELECTs.

The prior V8/V9 report under `initial/` used V8 legacy as its baseline.
The combined scorecard recomputes verdicts relative to main while
retaining the parent answers, pins and original classifications.
The optional V10 extension reconstructs and verifies the previous
combined report before accepting the new scores.

## Verify without a database

Use Python 3.11+ and the independently retained archive SHA-256.
Run these commands from this directory in a trusted checkout. The
verification command reads the archive as data. It launches no
engine and executes no code from the archive.

```bash
python3 -B seed_bundle.py "$archive" --check "$archive_pin"
python3 -B -m unittest discover -s . -p 'test*.py'
```

An archive also carries the exact verification sources and tests
under `seed-scorecard/`. If using those copies, first compare an
independently computed hash of the archive with the trusted pin,
then extract into a fresh directory and run the same commands there.

The archive contains the graph, query bytes, input manifest, both
receipts and reports, and all distinct stdout bodies under
`responses/<sha256>`. Each receipt's `wires` maps case IDs to status
and full response digest. Equal replies share bytes while retaining
each occurrence and status. Original image files were checked at
export. Only their digest inventory is portable. Executables and
machine paths are excluded. The source revision is a supplied label
and does not authenticate compilation. A successful archive check
affirms reproducibility of the evidence, including all negative outcomes.

## Collect and export locally

Use an existing checked V8/V9 directory and fresh output directories.
The following control is the frozen parent report SHA-256.

```bash
parent_pin=e4db37d47572997b085d9ea2582fc901483bdcfc1699fd003844508e2e073bf2
python3 -B scorecard.py "$combined" --extend "$initial" "$parent_pin" \
    --arm main "$main" e7110ab72614d89283e0318f4a3519232be670b6 --legacy-only main \
    --arm V9a "$bin9a" "$rev9a"
python3 -B scorecard.py "$combined" --check "$combined_pin"
python3 -B seed_bundle.py "$archive" --pack "$combined" "$initial" "$combined_pin"
```

Keep each printed SHA separately. The scorecard returns 1 after
printing a valid report with differences or incomplete cases. A
verification exception indicates an invalid capture or pin. The
[portable exporter](seed_bundle.py) rechecks every original file
and reconstructs the scores from the archived stdout bytes before
writing the ZIP. It refuses to overwrite an existing file.

To append V10, retain the original captures and the combined pin.

```bash
python3 -B scorecard.py "$next" --extend "$combined" "$combined_pin" --arm V10 "$bin10" "$rev10"
python3 -B seed_bundle.py "$next_archive" --pack "$next" "$initial" "$next_pin"
```
