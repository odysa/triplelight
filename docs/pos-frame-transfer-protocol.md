# Holdout protocol for a single compressed POS journal

The six local control journals and earlier generated schedules are
development inputs. Keep the incoming Linux `derived-55-v1` capture
unseen until the independent verifier and pricing worker are frozen.
The expected input has 1,253,567,798 rows, 4,896,750 logical frames,
39,174,000 inflated bytes, 8,604 predicates and four orders. The
snapshot identity is pinned in [pos_stream.py](../bench/vldb/packed_study/pos_stream.py).

## Admission and verification

Use a single previous [binary journal](pos-buffer-audit.md) and row
count. Require bounded inflation, exact record count, a full rank
permutation, compatible final-frame widths, key counts and every
strict descriptor decision. Record compressed and uncompressed
lengths and hashes. Independently recover the 24 price and transfer
records, 48 bounded schedule records and one geometry record. Compare
to the original capture and previous standalone Rust verifier when
available. Keep any failed checks and distinguish capture integrity
from validation of the actual graph content.

The main result is a counterfactual analysis of **the observed
completion permutation**. Measure independent inline POS, unpriced
shared placement and all five priced proposals. Include stored bytes,
primary transfer, donor transfer, requests, separate logical and
physical extents, admission, pair counts, calls, copy volume and
lower bounds under the explicit models. Retain vetoes. A forecast
is neither an emitted file nor a measured storage or latency gain.

## Page pricing

Charge the same 496 pages of 512 bytes as the earlier
[physical model](pos-page-prices.md). For a positive pending prefix
bound its occupied bytes below by one of two affine formulas.

* **Inline accounting** sums each encoded payload and 36-byte entry.
* **Directory floor** sums the payloads plus 512 bytes per active run.

Each formula is safe by separate page rounding. Analyze both staged
and direct terminals. Singletons always avoid the pool. A staged
nonsingleton must fit its final append. Preserve the strongest lower
bound for each terminal rule including the per-run page capacity
bound. Compare all four combinations on all placements regardless
of the earlier forecasts. Compare with earlier byte bounds only when
the terminal debit and workspace assumptions are compatible.

Use finite integer arithmetic. Verify all small development scores
against a separate direct interval computation. At scale retain the
selected multiplier, the supporting objective and the complete
counter transcript. Refuse any bound above a verified feasible
witness under matching assumptions. Retain negative results when
a nominally tighter model has a weaker certificate. Relating these
results to checkpoint, query or input ordering choices requires
additional experiments.
