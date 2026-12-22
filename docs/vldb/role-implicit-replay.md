# Checking the two-mask guard against both ordered controls

The [independent replay](role_implicit_native.py) uses three
separate archives. It joins the same path form, partition,
weighted input, schedule and projection across all three.
The request and packet must match the earlier active-graph
contract, including the selected star terms.

```text
Before   raw cuts -> Small prediction -> Small vs Finger
After    raw cuts -> frozen Implicit packet -> match each Implicit row
         older prices + Small -----------> pair with the same Implicit row
         older prices + Finger ----------> pair with the same Implicit row
```

First check the digest and all job keys of the [forecast](role-implicit.md).
Compare every received width, header charge, selection peak and joint
peak to the committed values. Reconstruct those values again from
the earlier [cut envelopes](role-small.md). Validate each Small
request using its original thresholds. Compare all three to the
Finger lookup journal, which covers the same minimum ID probes and
the same leader exclusions. The reference and successor receipts
must independently pass their request, result and schedule checks.

The only unplanned difference admitted after these validations
is the number of unordered Meeting membership probes. Each
observation must stay in the independent witness interval.
The report keeps all three counts in order Finger, Small,
Implicit whenever either comparison differs. State prices for
each paired comparison count their own denominator. No runtime
comparison or hash-seed inference follows from the report.

```sh
python3 -B -m unittest docs.vldb.test_role_implicit_native
python3 -B -m docs.vldb.role_implicit_native "$IMPLICIT" "$FINGER" "$SMALL" \
  --manifest "$IMPLICIT_INDEX_SHA256" \
  --reference-manifest "$FINGER_INDEX_SHA256" \
  --small-manifest "$SMALL_INDEX_SHA256"
```

Early diagnostics use `--partial` with a private copy of the
active Implicit root and both complete controls. In this mode
omit only the Implicit manifest. Each completed job is mandatory
once its verdict appears. A partial report never certifies the
complete denominator.
