# Independent replay of terminal refunds

The [signed controls](role-terminal-cases.md) fix two graph
families from their sorted edge sets. The [broad price tape](role-terminal.md)
freezes every activation, exhaustion and retirement charge on
46 inputs. The replay uses those sources, separate archive pins
and worker output. It imports no worker code.

```text
before    terminal search -> measured counters
after     signed edge families -> arithmetic refusal model -----+
          independent charges -> prior controller replay ------+-> compare
          measured receipts -> verify inputs and worker --------+
```

## The two boundaries

The archive contains 24 executions on the two constructions in both
physical orientations, with both retention policies. For each use
the registered cap, one fewer record and 2,048. All 12 expected
successes and 12 expected refusals match, including the state
already charged at the refusal. At 2,048 only Sealed completes.
The positive graph returns 254. There is no timing comparison.

Number the currently active row $i$ from one, and write $b=0,1$
for the two constructions. Before its first pair of deliveries
the meter holds

$$4(2n+b)+(i-1)r+6,$$

where $r$ is one under Sealed and $2m+2$ under Borrowed. Every
ordinary positive arrival consumes one literal record followed
by two jointly admitted records for discovery and enqueueing.
In the last forward arrival only, charge $b$ direct records first.
List ends reduce the meter. The last reverse discovery in the
last row therefore fails at the registered peak minus one.
The admitted literal remains charged and the joint two-record
reservation fails. The prior completed row can still set the
reported maximum.

At 2,048 the older policy fails in row two of both inputs.
The empty case pays 384 events on each tape. The positive case
charges 385 forward and 384 reverse. Earlier rows fold an
exhausted suffix exactly when its remaining length exceeds $1+b$,
which gives explicit pair counts including reuses on the partially
served row. On each completed pair of arrivals without a match
both new literal membership tests run. An interrupted pair adds
no such tests.

The [arithmetic observer](role_terminal_caps.py) derives these
partial lengths and the terminal, fold, rank, lookup, discovery
and selection charges. It models the placement of the logical
meter, including the order of the literal and continuation
reservations. It leaves physical compressed byte traffic in
the signed receipts. The [archive reader](role_terminal_width.py)
checks the complete file set including the four builds and their
images. The boundary archive is a canonical gzip JSON map from
each original basename to its base64 bytes.

## Hub widths

A second sweep covers twelve widths, both representations,
Forward and Reverse. All 48 pairs agree with the previous
[direction control](role-sides-replay.md) after checking each
arm's expected fields and stripping clocks and release-specific
labels. The final positive target arrives before exhaustion,
so these 96 attempts test the zero-refund case. They include
four sealed executions wide enough for ordinary registration.
For one simultaneously live cursor the compact occupied payload
is $336+24+H$, with $H$ the register width. Its reserved payload
is $336+3(24+H)$. At 129 owners the corresponding values are
424 and 1,272. These are modeled key-value and body capacities.
They exclude process and allocator overhead.

## Reproduce the small captures

Use the three raw directories for the first invocation. The
second also accepts the previously packaged direction controls.
The width archive uses the same canonical answer format as
[the first sweep](role-implicit-width.md).

```sh
python3 -B -m unittest docs.vldb.test_role_terminal_native
python3 -B -m docs.vldb.role_terminal_width "$WIDTH" "$ORDER" \
  --cases "$CASES" --pack "$WFILE" --pack-cases "$CFILE"
python3 -B -m docs.vldb.role_terminal_width "$WFILE" "$ORDER" --cases "$CFILE"
```

## Full paired audit

Run the [independent checker](role_terminal_native.py) against
the complete previous Borrowed sweep. Use manifest arguments
only for packed directories. A developing raw capture can use
`--partial` and omit its own manifest. This flag never certifies
a complete run.

```sh
python3 -B -m docs.vldb.role_terminal_native "$SEALED" "$BORROWED" \
  --manifest "$SEALED_INDEX" --reference-manifest "$BORROWED_INDEX" \
  --builds-file "$SUPPLEMENT_BUILD_ARCHIVE"
```

Each planned search first checks the committed terminal prices
and the whole traversal. The checker replaces only checked
predictions with the corresponding earlier prices to feed the
previous validation stack. It then compares both normalized
searches, recording differences in unordered meeting probes.
For the owner map, actual usable capacity can depend on earlier
removals. Any difference in boxed slots, growth or joint reserve
is reported by trial with forecast and observed values. Inspect
`exact_capacity` independently of `complete`. An occupied, record,
refund or discovery-table mismatch is an error. Counters ending
in `_after` are predictions and `_observed` uses the receipt.
Ties are the group size minus decreases and increases. A
comparison against stored cursor capacity uses the simultaneous
previous charge model. The earlier worker measured its discovery
peaks and had no terminal payload counter.
