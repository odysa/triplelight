# Higher workspace allowance for the same 10M commitments

Registered 2026-12-21 22:24 UTC, **after** the 256 MiB attempts and
before any attempt at the higher allowance. This is a follow-up to
two explicit refusals. Both remain in the original denominator.
Run only on the same archived synthetic 10M image, same weighted
17×17 packet and same raw SPO input. There is no transfer claim.

```text
Before    256 MiB, all original schedules → two reverse refusals
After    1536 MiB, all original schedules → retained original results
                                             + new independent ledger
```

## Diagnosis

The immutable image has 530,219 heads. The target side has 16
classes and 19,231 seed visits. Every cursor can independently expand
to a large fraction of the same heads. The total allocation admission
charges superseded capacities. The [queue](../../../reach/ordered/paired/cursor.rs)
uses sixteen bytes per visit and another sixteen for its optional
parent record. A single saturated queue can charge all powers of two
from two through 1,048,576, for 2,097,150 entries across its growth.
For sixteen saturated traced queues this would be 1,073,740,800 bytes.
The [position tables](../../../reach/ordered/paired/positions.rs)
can additionally charge 33 outer elements, 33×128 middle elements
and 4,143 pages of 128 words per cursor. At 24 bytes per directory
element and eight per word, this gives another 69,513,600 bytes.
Other state remains chargeable, including initial signatures, passive
cursors and returned rectangles. This scenario explains why a
256 MiB refusal is possible. It does not determine the actual peak.

The reverse scalar stopped when its cumulative request reached
271,375,104, after 3,249,640,632 nominal packed bytes. The reverse
product stopped at 268,436,384 after 1,496,286,704 nominal bytes.
These are partial costs. The richer operation can reach the cap
earlier because it retains parent records. Neither published an
answer. The eight other 10M calls succeeded under the original cap.

## Decision

Use 1,536 MiB = 1,610,612,736 bytes as a common query allowance.
It exceeds the one-sided saturation example and leaves space for
other query state inside the existing 2 GiB child RSS ceiling. Both
sides saturating could still exceed it. Do not escalate again.
Repeat forward, reverse and paired on their exact original first
executable, then credit and sliced on their exact original second
executable. Scalar cache instrumentation precedes proof enumeration
in each schedule. Preserve all ten calls and their failures. Require
identical counters, witness chains and answers to every earlier
successful call. Use the earlier independent reverse-BFS executable
on the full source first, and compare every witness edge to raw SPO
afterward. The archive records inputs, interpreter script digest,
per-child peaks, times of day and the unchanged timeout of 180 seconds.
No wall-time conclusion is intended.

The supplemental credit run at the original cap invoked the registered
`campaign.run` directly, preserving all checks on its own results. The
default cross-ledger preflight required a completely successful primary,
which could no longer hold. The two parent digests in
[larger.py](larger.py) bind the actual outcomes. Preserve these original
files unchanged. From this directory use

```sh
nice -n19 python3 -B larger.py "$OUT/larger.jsonl" "$OUT/primary.jsonl" "$OUT/extra.jsonl" \
    --fixed "$FIXED" --adaptive "$ADAPTIVE" --oracle "$ORACLE" \
    --sources "$SOURCE" --image "$ARCHIVED"
python3 -B larger.py "$OUT/larger.jsonl" "$OUT/primary.jsonl" "$OUT/extra.jsonl"
```

Separate processes pay their own opening cost. Any remaining refusal
must have a bound greater than the new cap and no output. A failure
does not license replacing a result with an estimate. The funded policy
has its own [transfer registration](transfer.md).
