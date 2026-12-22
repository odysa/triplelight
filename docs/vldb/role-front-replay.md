# Independent replay of the shared list cut

The [worker registration](https://github.com/odysa/triplelight/blob/5d10c5591dbe5cbfaa2157643c04a623e057aab7/docs/vldb/role-borrowed-trial.md)
fixes the source and the [2,208 prices](role-front.md).
Compare each with the corresponding
[Implicit](role-implicit-replay.md) receipt. The [replay](role_front_native.py)
checks each against its own committed prices, then regenerates
the occupied and usable peaks from the earlier simultaneous cuts.
Only then does it remove those accounting differences for the
logical comparison. Apart from clocks, only unordered hash probes
at literal meetings may differ, within their recorded bounds.

```text
Earlier  cut profiles -> Implicit predictions -> Implicit receipts
Later    same profiles -> borrowed predictions -> borrowed receipts
                                        |             |
                          compare prices and all checked work
```

The report counts attempts with at least one alias read or
suppression separately. A covered event total cannot establish
the exact ordering of otherwise identical events. The independent
[list proof](role-front.md) and executable small-list tests address
that stronger property in the stipulated model. These charges
exclude the row layout and operating system allocation.

Use the archive index hashes for each release. An open worker
directory accepts `--partial` before the final seal and cannot
certify completion.

```sh
python3 -B -m unittest docs.vldb.test_role_front_native docs.vldb.test_role_implicit_native
python3 -B -m docs.vldb.role_front_native "$BORROWED" "$IMPLICIT" \
  --manifest "$BORROWED_INDEX" --reference-manifest "$IMPLICIT_INDEX"
```

## Separate width controls

All 96 answers from the twelve-width [hub family](role-implicit-width.md)
passed the [formulas](role_front_width.py). Both images, two
directions and both guards were checked at each width. These are
one-way searches without aliases. Each arm accounts for 520,896
answer occurrences summed over 48 trials and 34,368 summed
per-trial peak records. Each of 44 narrower pairs saved eight
register bytes and eight at each aligned peak. The four width-129
pairs retained the hash fallback. The selection-only peak tied
throughout because growing the selection arrays costs more than
appending either register. The opening of the ordinary rank table
and all other non-clock fields matched after the predicted changes.

```sh
python3 -B -m docs.vldb.role_front_width "$RAW" --pack borrowed-width.json.gz
python3 -B -m docs.vldb.role_front_width borrowed-width.json.gz
```

Pack only a new file. The checker compares every raw input triple and
request with the formula, seals a canonical mapping from basenames
to JSON answers including clock fields, then reopens and verifies
every answer. The answer digest is
`f52c1a3c315edfc413fe80c022069525f6601af12ac8c956179b612194f10e4e`.
The original deterministic gzip digest is
`92b5e3b4bf2eba772e61e58be89d35f7d930b47c68718351c7d58370670cfbbb`.
A different compressor can preserve the uncompressed digest.
